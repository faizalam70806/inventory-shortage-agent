"""Creates the SQLite database and loads the CSV files into it."""
import csv
import sqlite3
from pathlib import Path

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

-- One row each time the agent works through all at-risk items.
CREATE TABLE IF NOT EXISTS runs (
    run_id      INTEGER PRIMARY KEY,
    started_at  TEXT NOT NULL,
    mode        TEXT NOT NULL,      -- offline or ai
    model       TEXT NOT NULL
);

-- Every tool call, tool result, proposal and failed check, in order.
CREATE TABLE IF NOT EXISTS steps (
    step_id  INTEGER PRIMARY KEY,
    run_id   INTEGER NOT NULL REFERENCES runs (run_id),
    company  TEXT NOT NULL,
    item     TEXT NOT NULL,
    time     TEXT NOT NULL,
    kind     TEXT NOT NULL,
    detail   TEXT NOT NULL          -- JSON
);

CREATE TABLE IF NOT EXISTS proposals (
    proposal_id    INTEGER PRIMARY KEY,
    run_id         INTEGER NOT NULL REFERENCES runs (run_id),
    company        TEXT NOT NULL,
    item           TEXT NOT NULL,
    action         TEXT NOT NULL CHECK (action IN ('expedite', 'escalate', 'manual')),
    attempts       INTEGER NOT NULL,
    vendor         TEXT,
    po             TEXT,
    line           INTEGER,
    quantity       INTEGER,         -- thousandths
    needed_by      TEXT,
    reason         TEXT NOT NULL,
    message        TEXT,
    input_tokens   INTEGER NOT NULL,
    output_tokens  INTEGER NOT NULL
);

-- The decision log. One decision per proposal.
CREATE TABLE IF NOT EXISTS decisions (
    decision_id    INTEGER PRIMARY KEY,
    time           TEXT NOT NULL,
    reviewer       TEXT NOT NULL CHECK (TRIM(reviewer) <> ''),
    proposal_id    INTEGER NOT NULL UNIQUE REFERENCES proposals (proposal_id),
    decision       TEXT NOT NULL CHECK (decision IN ('approved', 'edited', 'rejected')),
    reason         TEXT NOT NULL,
    message        TEXT,            -- the text as saved in the outbox, if any
    model          TEXT NOT NULL,
    input_tokens   INTEGER NOT NULL,
    output_tokens  INTEGER NOT NULL,
    CHECK (decision = 'approved' OR TRIM(reason) <> '')
);
"""

# These tables only get new rows. SQLite itself refuses to change or delete one.
APPEND_ONLY_TABLES = ("runs", "steps", "proposals", "decisions")

APPEND_ONLY_TRIGGER = """
CREATE TRIGGER IF NOT EXISTS {table}_no_{action} BEFORE {action} ON {table}
BEGIN SELECT RAISE(ABORT, '{table} only gets new rows'); END;
"""


def open_database(path):
    """Open the database for reading and writing, and create missing tables."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    for table in APPEND_ONLY_TABLES:
        for action in ("update", "delete"):
            db.executescript(APPEND_ONLY_TRIGGER.format(table=table, action=action))
    return db


def open_read_only(path):
    """A second connection for the agent. SQLite refuses every write on it."""
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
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
