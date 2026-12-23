"""Stock calculation. SQL and Python only, never the AI."""
from dataclasses import dataclass
from datetime import date

from .config import HORIZON_DAYS, TODAY

# One row per day for one item. Each day adds the deliveries and takes off the
# usage, and the window function keeps the running total.
#
# The last two parts of "deliveries" are the what-if: they take the moved
# quantity off its current date and put it on the new date. For the normal
# projection :po is NULL, so they match no rows.
PROJECTION_SQL = """
WITH RECURSIVE calendar(day) AS (
    SELECT :today
    UNION ALL
    SELECT date(day, '+1 day') FROM calendar WHERE day < :last_day
),
item_lines AS (
    SELECT * FROM open_lines WHERE company = :company AND item = :item
),
deliveries AS (
    SELECT due_date AS day, open_quantity AS quantity
    FROM item_lines WHERE due_date >= :today
    UNION ALL
    SELECT due_date, -:moved_quantity
    FROM item_lines WHERE due_date >= :today AND po = :po AND line = :line
    UNION ALL
    SELECT :new_date, :moved_quantity
    FROM item_lines WHERE po = :po AND line = :line
),
daily_deliveries AS (
    SELECT day, SUM(quantity) AS quantity FROM deliveries GROUP BY day
)
SELECT calendar.day,
       stock.on_hand + SUM(COALESCE(daily_deliveries.quantity, 0) - stock.daily_usage)
           OVER (ORDER BY calendar.day) AS projected
FROM stock
CROSS JOIN calendar
LEFT JOIN daily_deliveries ON daily_deliveries.day = calendar.day
WHERE stock.company = :company AND stock.item = :item
ORDER BY calendar.day
"""


@dataclass
class Projection:
    company: str
    item: str
    unit: str
    on_hand: int
    daily_usage: int
    days: list  # (day, projected stock at the end of that day)

    @property
    def shortage_date(self):
        """First day the stock falls below zero, or None. Exactly zero is fine."""
        return next((day for day, projected in self.days if projected < 0), None)

    @property
    def lowest(self):
        """(day, projected stock) on the day with the least stock."""
        return min(self.days, key=lambda entry: entry[1])


@dataclass
class Move:
    """A what-if: this quantity of an order line arrives on another date."""
    po: str
    line: int
    new_date: date
    quantity: int


def project_item(db, company, item, move=None):
    """Project one item for the whole horizon. Returns None for an unknown item."""
    stock = db.execute("SELECT * FROM stock WHERE company = ? AND item = ?",
                       (company, item)).fetchone()
    if stock is None:
        return None
    last_day = date.fromordinal(TODAY.toordinal() + HORIZON_DAYS - 1)
    rows = db.execute(PROJECTION_SQL, {
        "today": TODAY.isoformat(),
        "last_day": last_day.isoformat(),
        "company": company,
        "item": item,
        "po": move.po if move else None,
        "line": move.line if move else None,
        "new_date": move.new_date.isoformat() if move else None,
        "moved_quantity": move.quantity if move else 0,
    })
    return Projection(company, item, stock["unit"], stock["on_hand"], stock["daily_usage"],
                      [(row["day"], row["projected"]) for row in rows])


def project_all(db):
    keys = db.execute("SELECT company, item FROM stock ORDER BY company, item").fetchall()
    return [project_item(db, key["company"], key["item"]) for key in keys]


def find_at_risk(db):
    """Items whose projected stock falls below zero, the most urgent first."""
    at_risk = [p for p in project_all(db) if p.shortage_date]
    return sorted(at_risk, key=lambda p: (p.shortage_date, p.company, p.item))


def date_status(due_date):
    """Only a "usable" line counts as incoming stock. The others are flagged."""
    if due_date is None:
        return "missing"
    return "overdue" if due_date < TODAY.isoformat() else "usable"


def find_open_lines(db, company, item):
    """Open order lines for one item, the oldest due date first."""
    rows = db.execute("""
        SELECT * FROM open_lines WHERE company = ? AND item = ?
        ORDER BY due_date IS NULL, due_date, po, line
    """, (company, item))
    return [dict(row, date_status=date_status(row["due_date"])) for row in rows]


def find_flagged_lines(db):
    """Open lines left out of incoming stock: due date missing or already past."""
    rows = db.execute("""
        SELECT * FROM open_lines WHERE due_date IS NULL OR due_date < ?
        ORDER BY company, po, line
    """, (TODAY.isoformat(),))
    return [dict(row, date_status=date_status(row["due_date"])) for row in rows]


def find_open_line(db, company, po, line):
    """One open order line, or None."""
    row = db.execute("SELECT * FROM open_lines WHERE company = ? AND po = ? AND line = ?",
                     (company, po, line)).fetchone()
    return dict(row, date_status=date_status(row["due_date"])) if row else None


def find_lines_that_prevent(db, company, item):
    """Open lines that would prevent the shortage on their own.

    Each line is tried in full on the first day stock runs short. No other date
    or quantity can do better: an earlier arrival changes only days that are
    already fine, and a later or smaller one leaves less stock.
    """
    needed_by = date.fromisoformat(project_item(db, company, item).shortage_date)
    return [
        line for line in find_open_lines(db, company, item)
        if project_item(db, company, item, Move(line["po"], line["line"], needed_by,
                                                line["open_quantity"])).shortage_date is None
    ]
