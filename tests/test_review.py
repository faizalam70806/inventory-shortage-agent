"""Review decisions, the outbox and the decision log."""
import contextlib
import io
import sqlite3
import unittest
from unittest import mock

from shortage_agent import demo
from shortage_agent.__main__ import main
from shortage_agent.agent import run_agent
from shortage_agent.offline_planner import OfflinePlanner
from shortage_agent.records import decision_log, waiting_proposals
from shortage_agent.review import decide, review_all, save_decision

from .helpers import DatabaseTest


def scripted(*answers):
    answers = iter(answers)
    return lambda question: next(answers)


def silent(text):
    pass


class ReviewTest(DatabaseTest):
    def setUp(self):
        super().setUp()
        self.outbox = self.folder / "outbox"
        run_agent(self.db, self.read_db, OfflinePlanner())

    def proposal(self, item, company="USMF"):
        return next(p for p in waiting_proposals(self.db)
                    if (p["company"], p["item"]) == (company, item))

    def decide(self, item, *answers, company="USMF"):
        proposal = self.proposal(item, company)
        decide(self.db, self.outbox, "Asha", proposal, scripted(*answers), silent)
        return proposal

    def files(self):
        return sorted(self.outbox.glob("*")) if self.outbox.exists() else []

    def test_approve_writes_the_file_and_a_log_row(self):
        proposal = self.decide("SEAL-45", "a")
        [file] = self.files()
        text = file.read_text()
        self.assertIn("To: vendor V-014", text)
        self.assertIn("Approved by: Asha", text)
        self.assertIn("We need 60 ea of SEAL-45 from order PO-51001, line 2, by 2027-01-02.", text)
        [row] = decision_log(self.db)
        self.assertEqual((row["reviewer"], row["proposal_id"], row["decision"], row["model"]),
                         ("Asha", proposal["proposal_id"], "approved", "offline rules"))
        self.assertEqual((row["input_tokens"], row["output_tokens"]), (0, 0))
        self.assertTrue(row["time"])

    def test_reject_writes_only_a_log_row(self):
        self.decide("SEAL-45", "r", "", "Vendor already confirmed")  # empty reason: asked again
        self.assertEqual(self.files(), [])
        [row] = decision_log(self.db)
        self.assertEqual((row["decision"], row["reason"], row["message"]),
                         ("rejected", "Vendor already confirmed", None))

    def test_edit_saves_the_new_text_and_the_reason(self):
        proposal = self.decide("SEAL-45", "e", "Please call me.", ".", "y", "Shorter")
        [file] = self.files()
        self.assertTrue(file.read_text().endswith("\n\nPlease call me.\n"))
        [row] = decision_log(self.db)
        self.assertEqual((row["decision"], row["reason"], row["message"]),
                         ("edited", "Shorter", "Please call me."))
        self.assertIn("We need 60 ea", proposal["message"])  # the original draft is kept

    def test_edit_can_be_dropped(self):
        self.decide("SEAL-45", "e", "Oops", ".", "n", "s")
        self.assertEqual((self.files(), decision_log(self.db)), ([], []))

    def test_approved_escalation_has_no_message_to_save(self):
        self.decide("BELT-10", "e", "a")  # there is no draft to edit, so "e" is ignored
        self.assertEqual(self.files(), [])
        self.assertEqual(decision_log(self.db)[0]["decision"], "approved")

    def test_a_decided_proposal_leaves_the_list(self):
        self.assertEqual(len(waiting_proposals(self.db)), 8)
        self.decide("SEAL-45", "a")
        self.decide("OIL-20", "s")
        self.assertEqual(len(waiting_proposals(self.db)), 7)

    def test_log_rows_cannot_be_changed_or_deleted(self):
        self.decide("SEAL-45", "a")
        for command in ("UPDATE decisions SET decision = 'rejected', reason = 'x'",
                        "DELETE FROM decisions", "DELETE FROM proposals", "DELETE FROM steps"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(command)

    def test_no_reason_no_second_decision_and_no_overwrite(self):
        proposal = self.proposal("SEAL-45")
        with self.assertRaises(sqlite3.IntegrityError):
            save_decision(self.db, self.outbox, "Asha", proposal, "rejected", " ", None)
        self.decide("SEAL-45", "a")
        with self.assertRaises(sqlite3.IntegrityError):
            save_decision(self.db, self.outbox, "Asha", proposal, "approved", "", "Again")
        self.assertIn("We need 60 ea", self.files()[0].read_text())

    def test_no_log_row_if_the_file_cannot_be_written(self):
        proposal = self.proposal("SEAL-45")
        self.outbox.mkdir()
        (self.outbox / f"{proposal['proposal_id']:04d}-USMF-PO-51001-2.txt").write_text("old")
        with self.assertRaises(FileExistsError):
            self.decide("SEAL-45", "a")
        self.assertEqual(decision_log(self.db), [])

    def test_review_shows_figures_reason_and_draft(self):
        shown = []
        review_all(self.db, self.outbox, "Asha", scripted(*"ssssssss"), shown.append)
        text = "\n".join(shown)
        self.assertIn("On hand       45 ea, uses 3 ea a day", text)
        self.assertIn("Runs short    2027-01-02, lowest -45 ea on 2027-01-16", text)
        self.assertIn("If it works   lowest stock is 0 ea on 2027-01-01", text)
        self.assertIn("Reason        SEAL-45 runs out on 2027-01-02.", text)
        self.assertIn("Draft to vendor V-014", text)


class CommandTest(DatabaseTest):
    def run_command(self, *arguments):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main(list(arguments), folder=self.folder)
        return output.getvalue()

    def test_demo(self):
        with mock.patch.object(demo, "DEMO_DIR", self.folder / "demo_output"):
            output = self.run_command("demo")
        self.assertIn("offline mode, no AI used", output)
        self.assertIn("Score: 8 of 8", output)
        # Of the 5 expedite proposals: 3 approved or edited, 1 rejected, 1 skipped.
        self.assertEqual(len(list((self.folder / "demo_output/outbox").iterdir())), 3)

    def test_plan_then_score(self):
        self.assertIn("offline mode, no AI used", self.run_command("plan"))
        self.assertIn("Score: 8 of 8", self.run_command("score"))


if __name__ == "__main__":
    unittest.main()
