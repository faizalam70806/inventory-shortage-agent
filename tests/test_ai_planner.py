"""AI mode with a scripted fake client: no network, no SDK and no API key."""
import copy
import json
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from shortage_agent.__main__ import main
from shortage_agent.agent import plan_item
from shortage_agent.ai_planner import SYSTEM_PROMPT, TOOL_DEFINITIONS, AiPlanner
from shortage_agent.config import MAX_TOOL_ROUNDS, MODEL
from shortage_agent.placeholders import PLACEHOLDER, order_values
from shortage_agent.records import run_proposals, start_run
from shortage_agent.stock import Move
from shortage_agent.tools import TOOLS, read_date

from .helpers import DatabaseTest, good_expedite

SEAL = {"company": "USMF", "item": "SEAL-45"}


def reply(*blocks, stop_reason="tool_use"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop_reason,
                           usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


def text(words):
    return SimpleNamespace(type="text", text=words)


def tool_call(name, arguments, call_id="call"):
    return SimpleNamespace(type="tool_use", id=call_id, name=name, input=arguments)


def submit(call_id="submit", **changes):
    proposal = good_expedite(**changes)
    del proposal["action"]
    return reply(tool_call("submit_expedite", proposal, call_id))


class FakeClient:
    """Stands in for anthropic.Anthropic() and plays back prepared replies."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.requests.append(copy.deepcopy(request))
        return self.replies.pop(0)


class AiPlannerTest(DatabaseTest):
    def plan(self, *replies, item="SEAL-45"):
        self.client = FakeClient(*replies)
        planner = AiPlanner(self.client)
        run_id = start_run(self.db, planner)
        plan_item(self.db, self.read_db, planner, run_id, "USMF", item)
        return run_proposals(self.db, run_id)[0]

    def last_tool_result(self, request_number):
        return self.client.requests[request_number]["messages"][-1]["content"][0]

    def test_investigate_then_submit(self):
        saved = self.plan(
            reply(text("Checking."), tool_call("stock_projection", SEAL, "one")),
            reply(tool_call("open_orders", SEAL, "two")),
            reply(tool_call("what_if", {"company": "USMF", "po": "PO-51001", "line": 2,
                                        "arrival_date": "2027-01-02", "quantity": "60"}, "three")),
            submit(),
        )
        self.assertEqual((saved["action"], saved["attempts"], saved["po"]),
                         ("expedite", 1, "PO-51001"))
        self.assertEqual(saved["message"],
                         "Please deliver 60 ea of SEAL-45 on PO-51001 by 2027-01-02.")
        self.assertEqual((saved["input_tokens"], saved["output_tokens"]), (4000, 400))

        result = self.last_tool_result(1)
        self.assertEqual((result["tool_use_id"], result["is_error"]), ("one", False))
        self.assertEqual(json.loads(result["content"])["shortage_date"], "2027-01-02")
        self.assertTrue(json.loads(self.last_tool_result(3)["content"])["prevents_shortage"])
        self.assertEqual(self.client.requests[0]["model"], MODEL)

        kinds = [row["kind"] for row in self.db.execute("SELECT kind FROM steps ORDER BY step_id")]
        self.assertEqual(kinds, ["ai_reply", "tool_call", "tool_result"] * 3
                         + ["ai_reply", "proposal"])

    def test_history_is_only_ever_added_to(self):
        self.plan(reply(tool_call("stock_projection", SEAL)), submit(quantity="100"), submit())
        for earlier, later in zip(self.client.requests, self.client.requests[1:]):
            count = len(earlier["messages"])
            self.assertEqual(later["messages"][:count], earlier["messages"])

    def test_refused_proposal_gets_the_error_and_one_retry(self):
        saved = self.plan(submit("first", quantity="100"), submit("second"))
        self.assertEqual((saved["action"], saved["attempts"]), ("expedite", 2))
        result = self.last_tool_result(1)
        self.assertEqual((result["tool_use_id"], result["is_error"]), ("first", True))
        self.assertIn("Only 60 ea is still open", result["content"])

    def test_two_refused_proposals_mean_manual_work(self):
        saved = self.plan(submit(message="Send 60 now"),
                          reply(tool_call("submit_escalate", {"reason": "No idea."})))
        self.assertEqual((saved["action"], saved["attempts"]), ("manual", 2))
        self.assertIn("Escalate is not needed", saved["reason"])
        self.assertEqual(len(self.client.requests), 2)

    def test_tool_error_goes_back_to_the_ai(self):
        self.plan(reply(tool_call("stock_projection", {"company": "USMF", "item": "NOPE"})),
                  submit())
        self.assertTrue(self.last_tool_result(1)["is_error"])

    def test_tool_rounds_are_limited(self):
        saved = self.plan(*[reply(tool_call("open_orders", SEAL))] * (MAX_TOOL_ROUNDS + 5))
        self.assertEqual(saved["action"], "manual")
        self.assertEqual(len(self.client.requests), MAX_TOOL_ROUNDS)
        self.assertEqual(saved["input_tokens"], 1000 * MAX_TOOL_ROUNDS)

    def test_refusal_or_cut_off_reply_means_manual_work(self):
        for stop_reason in ("refusal", "max_tokens"):
            saved = self.plan(reply(tool_call("open_orders", SEAL), stop_reason=stop_reason))
            self.assertEqual(saved["action"], "manual")
            self.assertIn(stop_reason, saved["reason"])

    def test_reply_that_breaks_the_schema_is_dropped(self):
        broken = reply(tool_call("submit_expedite", {}), stop_reason="schema_enforcement_failed")
        saved = self.plan(broken, submit())
        self.assertEqual((saved["action"], saved["attempts"]), ("expedite", 1))
        self.assertEqual(len(self.client.requests[1]["messages"]), 1)

    def test_reply_without_a_tool_call_gets_a_reminder(self):
        saved = self.plan(reply(text("I would expedite."), stop_reason="end_turn"), submit())
        self.assertEqual(saved["action"], "expedite")
        self.assertIn("submit_expedite", self.client.requests[1]["messages"][-1]["content"])

    def test_without_a_sign_in_nothing_starts(self):
        client = SimpleNamespace(api_key=None, auth_token=None, credentials=None)
        fake_sdk = SimpleNamespace(Anthropic=lambda: client)
        with mock.patch.dict(sys.modules, anthropic=fake_sdk):
            with self.assertRaisesRegex(SystemExit, "No API sign-in"):
                main(["plan", "--ai"], folder=self.folder)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 0)

    def test_prompt_and_tools_match_the_code(self):
        # PUMP-3 has a due date, so every placeholder is available for it.
        values = order_values(self.read_db, "USMF", "PUMP-3",
                              Move("PO-51009", 1, read_date("2027-01-01"), 35_000))
        self.assertEqual(set(PLACEHOLDER.findall(SYSTEM_PROMPT)), set(values))
        names = {tool["name"] for tool in TOOL_DEFINITIONS}
        self.assertEqual(names, set(TOOLS) | {"submit_expedite", "submit_escalate"})


if __name__ == "__main__":
    unittest.main()
