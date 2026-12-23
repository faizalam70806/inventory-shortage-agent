"""Stock calculation tests.

Every expected value was worked out by hand from data/stock.csv and
data/order_lines.csv. The sum is written next to each check.
Day 1 is 2026-12-18, day 14 is 2026-12-31, day 30 is 2027-01-16.
"""
import tempfile
import unittest
from datetime import date
from pathlib import Path

from shortage_agent.database import load_data, open_database
from shortage_agent.quantities import to_text, to_thousandths
from shortage_agent.stock import Move, find_at_risk, find_flagged_lines, project_item


class StockTest(unittest.TestCase):
    def setUp(self):
        self.db = open_database(":memory:")
        self.addCleanup(self.db.close)
        load_data(self.db)

    def stock_on(self, projection, day):
        return dict(projection.days)[day]

    def test_enough_stock(self):
        p = project_item(self.db, "USMF", "BRG-6203")
        self.assertEqual(len(p.days), 30)
        self.assertEqual(p.days[0], ("2026-12-18", 390_000))   # 400 - 10
        self.assertEqual(p.days[-1], ("2027-01-16", 100_000))  # 400 - 30 * 10
        self.assertIsNone(p.shortage_date)

    def test_order_in_time(self):
        p = project_item(self.db, "USMF", "FRAME-9")
        self.assertEqual(self.stock_on(p, "2026-12-22"), 35_000)   # 60 - 5 * 5
        self.assertEqual(self.stock_on(p, "2026-12-23"), 130_000)  # 60 - 6 * 5 + 100
        self.assertEqual(self.stock_on(p, "2027-01-16"), 10_000)   # 60 - 30 * 5 + 100
        self.assertIsNone(p.shortage_date)

    def test_order_on_the_exact_day_stock_would_run_out(self):
        p = project_item(self.db, "USMF", "VALVE-7")
        self.assertEqual(self.stock_on(p, "2026-12-27"), 0)       # 40 - 10 * 4
        self.assertEqual(self.stock_on(p, "2026-12-28"), 86_000)  # 40 - 11 * 4 + 90
        self.assertIsNone(p.shortage_date)

    def test_order_due_today_is_not_late(self):
        p = project_item(self.db, "USMF", "GEAR-12")
        self.assertEqual(self.stock_on(p, "2026-12-18"), 29_000)  # 26 - 1 + 4
        self.assertEqual(self.stock_on(p, "2027-01-16"), 0)       # 26 - 30 + 4
        self.assertIsNone(p.shortage_date)

    def test_order_too_late(self):
        p = project_item(self.db, "USMF", "PUMP-3")
        self.assertEqual(self.stock_on(p, "2026-12-31"), 0)       # 70 - 14 * 5
        self.assertEqual(p.shortage_date, "2027-01-01")           # 70 - 15 * 5 = -5
        self.assertEqual(p.lowest, ("2027-01-07", -35_000))       # 70 - 21 * 5
        self.assertEqual(self.stock_on(p, "2027-01-08"), 80_000)  # 70 - 22 * 5 + 120

    def test_overdue_order_does_not_count_and_is_flagged(self):
        p = project_item(self.db, "USMF", "SEAL-45")
        self.assertEqual(self.stock_on(p, "2027-01-01"), 0)     # 45 - 15 * 3
        self.assertEqual(p.shortage_date, "2027-01-02")         # 45 - 16 * 3 = -3
        self.assertEqual(p.lowest, ("2027-01-16", -45_000))     # 45 - 30 * 3
        flagged = {(f["company"], f["po"], f["line"]): f["date_status"]
                   for f in find_flagged_lines(self.db)}
        self.assertEqual(flagged, {
            ("USMF", "PO-51001", 2): "overdue",
            ("USMF", "PO-51002", 1): "overdue",
            ("USMF", "PO-51004", 1): "overdue",
            ("USMF", "PO-51006", 1): "overdue",
            ("USMF", "PO-51007", 1): "missing",
            ("DEMF", "PO-51001", 2): "overdue",
        })

    def test_order_without_a_date_does_not_count(self):
        p = project_item(self.db, "USMF", "OIL-20")
        self.assertEqual(p.shortage_date, "2027-01-03")  # 64 - 17 * 4 = -4

    def test_no_open_order(self):
        p = project_item(self.db, "USMF", "BELT-10")  # its only order is canceled
        self.assertEqual(p.shortage_date, "2026-12-30")  # 12 - 13 * 1 = -1

    def test_two_open_orders_where_only_one_prevents_the_shortage(self):
        p = project_item(self.db, "USMF", "MTR-3PH")
        self.assertEqual(p.shortage_date, "2027-01-05")  # 36 - 19 * 2 = -2
        needed = date(2027, 1, 5)
        big = project_item(self.db, "USMF", "MTR-3PH", Move("PO-51004", 1, needed, 80_000))
        self.assertIsNone(big.shortage_date)
        self.assertEqual(big.days[-1][1], 66_000)  # 36 - 60 + 80 + 10
        small = project_item(self.db, "USMF", "MTR-3PH", Move("PO-51010", 1, needed, 10_000))
        self.assertEqual(small.shortage_date, "2027-01-10")  # 36 + 10 - 24 * 2 = -2

    def test_same_po_number_in_two_companies(self):
        # PO-51001 line 2 is 60 SEAL-45 in USMF and 6 FILTER-02 in DEMF.
        needed = date(2026, 12, 26)
        german = project_item(self.db, "DEMF", "FILTER-02", Move("PO-51001", 2, needed, 6_000))
        self.assertEqual(german.shortage_date, "2027-01-07")  # 4 + 6 - 21 * 0.5 = -0.5
        # DEMF also uses SEAL-45. The USMF order for it must not help DEMF.
        p = project_item(self.db, "DEMF", "SEAL-45", Move("PO-51001", 2, needed, 60_000))
        self.assertEqual(p.shortage_date, "2027-01-02")  # 30 - 16 * 2 = -2

    def test_fractional_stock_that_lands_exactly_on_zero(self):
        p = project_item(self.db, "USMF", "GLUE-2")
        self.assertEqual(p.days[-1], ("2027-01-16", 0))  # 8.25 - 30 * 0.275
        self.assertIsNone(p.shortage_date)

    def test_part_of_an_order_can_arrive_early(self):
        # 70 - 21 * 5 = -35 on the day before the order, so 35 early is just enough.
        needed = date(2027, 1, 1)
        enough = project_item(self.db, "USMF", "PUMP-3", Move("PO-51009", 1, needed, 35_000))
        self.assertIsNone(enough.shortage_date)
        self.assertEqual(self.stock_on(enough, "2027-01-07"), 0)
        self.assertEqual(self.stock_on(enough, "2027-01-08"), 80_000)  # the rest arrives
        short = project_item(self.db, "USMF", "PUMP-3", Move("PO-51009", 1, needed, 34_000))
        self.assertEqual(short.shortage_date, "2027-01-07")

    def test_at_risk_items_most_urgent_first(self):
        found = [(p.shortage_date, p.company, p.item) for p in find_at_risk(self.db)]
        self.assertEqual(found, [
            ("2026-12-26", "DEMF", "FILTER-02"),  # 4 - 9 * 0.5 = -0.5
            ("2026-12-28", "USMF", "ADH-11"),     # 22.5 - 11 * 2.25 = -2.25
            ("2026-12-30", "USMF", "BELT-10"),
            ("2027-01-01", "USMF", "PUMP-3"),
            ("2027-01-02", "DEMF", "SEAL-45"),
            ("2027-01-02", "USMF", "SEAL-45"),
            ("2027-01-03", "USMF", "OIL-20"),
            ("2027-01-05", "USMF", "MTR-3PH"),
        ])


class DataTest(unittest.TestCase):
    def test_quantities_are_whole_thousandths(self):
        self.assertEqual(to_thousandths("9.75"), 9750)
        self.assertEqual(to_text(9750), "9.75")
        self.assertEqual(to_text(-500), "-0.5")
        self.assertEqual(to_text(60_000), "60")
        for bad in ("0.0001", "ten", "", "NaN", "Infinity"):
            with self.assertRaises(ValueError):
                to_thousandths(bad)

    def test_order_line_in_another_unit_is_refused(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        (data / "stock.csv").write_text(
            "company,item,unit,on_hand,daily_usage\nUSMF,OIL-20,l,64,4\n")
        (data / "order_lines.csv").write_text(
            "company,source,po,line,vendor,item,unit,ordered,received,requested,confirmed,status\n"
            "USMF,1,PO-1,1,V-1,OIL-20,ml,100,0,,,Backorder\n")
        db = open_database(":memory:")
        self.addCleanup(db.close)
        with self.assertRaises(ValueError):
            load_data(db, data)


if __name__ == "__main__":
    unittest.main()
