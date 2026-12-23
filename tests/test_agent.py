"""Tools, the offline planner, and the propose-check-retry flow."""
import sqlite3
import unittest

from shortage_agent.agent import PlannerError, plan_item, run_agent
from shortage_agent.config import DATA_DIR
from shortage_agent.database import read_csv
from shortage_agent.offline_planner import OfflinePlanner
from shortage_agent.records import run_proposals, start_run
from shortage_agent.tools import ToolBox, ToolError

from .helpers import DatabaseTest, good_expedite


class ScriptedPlanner:
    """Gives prepared proposals, so a test can try a bad one first."""
    mode, model, input_tokens, output_tokens = "test", "scripted", 0, 0

    def __init__(self, *proposals):
        self.proposals = list(proposals)
        self.errors_seen = []

    def propose(self, company, item, tools):
        return self.proposals.pop(0)

    def fix(self, errors):
        self.errors_seen.append(errors)
        return self.proposals.pop(0)


class ToolTest(DatabaseTest):
    def setUp(self):
        super().setUp()
        self.tools = ToolBox(self.read_db, lambda kind, detail: None)

    def test_tools_cannot_write(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.read_db.execute("DELETE FROM stock")

    def test_open_orders_reports_date_status(self):
        orders = self.tools.call("open_orders", {"company": "USMF", "item": "MTR-3PH"})["orders"]
        self.assertEqual([(o["po"], o["open_quantity"], o["date_status"]) for o in orders],
                         [("PO-51004", "80", "overdue"), ("PO-51010", "10", "usable")])

    def test_what_if_with_part_of_an_order(self):
        arguments = {"company": "USMF", "po": "PO-51009", "line": 1,
                     "arrival_date": "2027-01-01", "quantity": "35"}
        result = self.tools.call("what_if", arguments)
        self.assertEqual((result["prevents_shortage"], result["lowest_stock"]), (True, "0"))
        result = self.tools.call("what_if", {**arguments, "quantity": "34"})
        self.assertEqual((result["prevents_shortage"], result["lowest_stock"]), (False, "-1"))

    def test_bad_calls_give_a_tool_error(self):
        for name, arguments in (
            ("send_message", {}),
            ("open_orders", {"company": "USMF"}),
            ("stock_projection", {"company": "USMF", "item": "FILTER-02"}),
            ("what_if", {"company": "USMF", "po": "PO-51005", "line": 1,
                         "arrival_date": "2027-01-01", "quantity": "1"}),
        ):
            with self.assertRaises(ToolError):
                self.tools.call(name, arguments)


class AgentTest(DatabaseTest):
    def plan_seal(self, planner):
        run_id = start_run(self.db, planner)
        plan_item(self.db, self.read_db, planner, run_id, "USMF", "SEAL-45")
        return run_proposals(self.db, run_id)[0]

    def test_offline_planner_gives_the_expected_answers(self):
        run_id = run_agent(self.db, self.read_db, OfflinePlanner())
        found = [(p["company"], p["item"], p["action"], p["po"] or "", str(p["line"] or ""))
                 for p in run_proposals(self.db, run_id)]
        expected = [(e["company"], e["item"], e["action"], e["po"], e["line"])
                    for e in read_csv(DATA_DIR / "expected_answers.csv")]
        self.assertEqual(len(expected), 8)
        self.assertEqual(found, expected)

    def test_placeholders_are_filled_by_code(self):
        saved = self.plan_seal(ScriptedPlanner(good_expedite()))
        self.assertEqual(saved["message"],
                         "Please deliver 60 ea of SEAL-45 on PO-51001 by 2027-01-02.")
        self.assertEqual(saved["reason"], "PO-51001 is late.")
        self.assertEqual((saved["vendor"], saved["quantity"]), ("V-014", 60_000))

    def test_one_retry_with_the_errors(self):
        planner = ScriptedPlanner(good_expedite(quantity="100"), good_expedite())
        saved = self.plan_seal(planner)
        self.assertEqual((saved["action"], saved["attempts"]), ("expedite", 2))
        self.assertIn("Only 60 ea", planner.errors_seen[0][0])

    def test_two_failures_mean_manual_work(self):
        saved = self.plan_seal(ScriptedPlanner(good_expedite(quantity="100"),
                                               good_expedite(needed_by="2027-01-03")))
        self.assertEqual((saved["action"], saved["attempts"]), ("manual", 2))
        self.assertIn("do not prevent the shortage", saved["reason"])
        self.assertIsNone(saved["message"])

    def test_planner_that_gives_up_means_manual_work(self):
        class StuckPlanner(ScriptedPlanner):
            def propose(self, company, item, tools):
                raise PlannerError("No proposal after all tool rounds")
        self.assertEqual(self.plan_seal(StuckPlanner())["action"], "manual")

    def test_every_step_is_logged(self):
        self.plan_seal(OfflinePlanner())
        kinds = [row["kind"] for row in self.db.execute("SELECT kind FROM steps ORDER BY step_id")]
        self.assertEqual(kinds, ["tool_call", "tool_result"] * 3 + ["proposal"])


if __name__ == "__main__":
    unittest.main()
