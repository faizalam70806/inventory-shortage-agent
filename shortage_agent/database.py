"""Creates the SQLite database and loads the CSV files into it."""
import csv
import sqlite3

from .config import DATA_DIR
from .quantities import to_thousandths

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock (
    company      TEXT NOT NULL,
    item         TEXT NOT NULL,
    unit         TEXT NOT NULL,
    on_hand      INTEGER NOT NULL,  -- thousandths, at the start of today
    daily_usage  INTEGER NOT NULL,  -- thousandths
    PRIMARY KEY (company, item)
);

CREATE TABLE IF NOT EXISTS order_lines (
    company    TEXT NOT NULL,
    source     TEXT NOT NULL,       -- line id from the vendor project
    po         TEXT NOT NULL,
    line       INTEGER NOT NULL,
    vendor     TEXT NOT NULL,
    item       TEXT NOT NULL,
    unit       TEXT NOT NULL,
    ordered    INTEGER NOT NULL,    -- thousandths
    received   INTEGER NOT NULL,    -- thousandths
    requested  TEXT,
    confirmed  TEXT,
    status     TEXT NOT NULL,
    PRIMARY KEY (company, source),
    UNIQUE (company, po, line)      -- a PO number can repeat in another company
);

-- Same rules as demo.py in the vendor project: a line is open when its status
-- is Backorder and something is left to receive. The confirmed date wins over
-- the requested date.
CREATE VIEW IF NOT EXISTS open_lines AS
SELECT company, po, line, vendor, item, unit,
       ordered - received AS open_quantity,
       COALESCE(confirmed, requested) AS due_date
FROM order_lines
WHERE status = 'Backorder' AND ordered > received;
"""


def open_database(path):
    """Open the database for reading and writing, and create missing tables."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


def load_data(db, data_dir=DATA_DIR):
    """Replace the stock and order lines with the content of the CSV files."""
    stock = [
        (row["company"], row["item"], row["unit"],
         to_thousandths(row["on_hand"]), to_thousandths(row["daily_usage"]))
        for row in read_csv(data_dir / "stock.csv")
    ]
    lines = [
        (row["company"], row["source"], row["po"], int(row["line"]), row["vendor"],
         row["item"], row["unit"], to_thousandths(row["ordered"]),
         to_thousandths(row["received"]), row["requested"] or None,
         row["confirmed"] or None, row["status"])
        for row in read_csv(data_dir / "order_lines.csv")
    ]
    with db:
        db.execute("DELETE FROM stock")
        db.execute("DELETE FROM order_lines")
        db.executemany("INSERT INTO stock VALUES (?, ?, ?, ?, ?)", stock)
        db.executemany(
            "INSERT INTO order_lines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", lines)
        stop_on_unmatched_lines(db)


def stop_on_unmatched_lines(db):
    """An order line without a stock row, or in another unit, would be missed."""
    row = db.execute("""
        SELECT o.company, o.po, o.line FROM order_lines o
        LEFT JOIN stock s
          ON s.company = o.company AND s.item = o.item AND s.unit = o.unit
        WHERE s.item IS NULL
    """).fetchone()
    if row:
        raise ValueError(
            f"No stock row in the same unit for {row['company']} {row['po']} / {row['line']}")
