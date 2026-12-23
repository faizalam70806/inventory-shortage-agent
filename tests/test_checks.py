"""Each bad proposal below must be refused, for the right reason."""
import unittest

from shortage_agent.checks import check_proposal

from .helpers import DatabaseTest, good_expedite


class CheckTest(DatabaseTest):
    def check(self, proposal, company="USMF", item="SEAL-45"):
        return check_proposal(self.read_db, company, item, proposal)

    def assertRefused(self, errors, expected):
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(expected, errors[0])

    def test_good_proposals_pass(self):
        self.assertEqual(self.check(good_expedite()), [])
        self.assertEqual(self.check({"action": "escalate", "reason": "No order for {item}."},
                                    item="BELT-10"), [])

    def test_wrong_company(self):
        # DEMF is short of SEAL-45 too, but this order belongs to USMF.
        self.assertRefused(self.check(good_expedite(), company="DEMF"), "Wrong company")

    def test_same_po_in_the_right_company_but_for_another_item(self):
        errors = self.check(good_expedite(company="DEMF", quantity="6"), company="DEMF")
        self.assertRefused(errors, "is for FILTER-02")

    def test_order_that_is_not_open(self):
        errors = self.check(good_expedite(po="PO-51005", line=1), item="BELT-10")
        self.assertRefused(errors, "not an open order line")

    def test_too_much_quantity(self):
        # 100 ordered, 40 received, so 60 is open.
        self.assertEqual(self.check(good_expedite(quantity="60")), [])
        self.assertRefused(self.check(good_expedite(quantity="60.001")), "Only 60 ea")
        self.assertRefused(self.check(good_expedite(quantity="100")), "Only 60 ea")
        self.assertRefused(self.check(good_expedite(quantity="0")), "more than zero")

    def test_date_that_does_not_help(self):
        # Stock is 45 - 16 * 3 = -3 on 2027-01-02, so 2027-01-03 is one day too late.
        errors = self.check(good_expedite(needed_by="2027-01-03"))
        self.assertRefused(errors, "do not prevent the shortage")
        self.assertRefused(self.check(good_expedite(needed_by="2026-12-17")), "in the past")
        self.assertRefused(self.check(good_expedite(needed_by="soon")), "Not a date")

    def test_quantity_that_does_not_help(self):
        # 45 on hand and 90 needed, so 45 is just enough and 44 is not.
        self.assertEqual(self.check(good_expedite(quantity="45")), [])
        self.assertRefused(self.check(good_expedite(quantity="44")),
                           "do not prevent the shortage")

    def test_typed_figure(self):
        message = good_expedite()["message"]
        self.assertRefused(self.check(good_expedite(message=message + " We need 60.")),
                           "The message contains a typed figure")
        self.assertRefused(self.check(good_expedite(reason="Late since 2026-12-10.")),
                           "The reason contains a typed figure")

    def test_unknown_or_missing_placeholder(self):
        message = good_expedite()["message"]
        self.assertRefused(self.check(good_expedite(message=message + " {price}")),
                           "unknown placeholders: price")
        self.assertRefused(self.check(good_expedite(message=message + " {po.x}")),
                           "stray curly bracket")
        self.assertRefused(self.check(good_expedite(message="Please deliver {item} on {po}.")),
                           "must use {quantity}, {needed_by}")

    def test_needless_escalate(self):
        errors = self.check({"action": "escalate", "reason": "Nothing can be done."})
        self.assertRefused(errors, "PO-51001 line 2 can still prevent the shortage")

    def test_malformed_proposals_are_refused_and_do_not_crash(self):
        for proposal in ({}, {"action": "send"}, {"action": "expedite"}, {"action": "escalate"},
                         good_expedite(quantity=None), good_expedite(needed_by=None),
                         good_expedite(message=None), good_expedite(line="two")):
            self.assertTrue(self.check(proposal), proposal)


if __name__ == "__main__":
    unittest.main()
