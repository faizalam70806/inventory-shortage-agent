"""Saves runs, steps and proposals."""
import json
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def start_run(db, planner):
    with db:
        return db.execute("INSERT INTO runs (started_at, mode, model) VALUES (?, ?, ?)",
                          (now(), planner.mode, planner.model)).lastrowid


def save_step(db, run_id, company, item, kind, detail):
    with db:
        db.execute("INSERT INTO steps (run_id, company, item, time, kind, detail) "
                   "VALUES (?, ?, ?, ?, ?, ?)",
                   (run_id, company, item, now(), kind, json.dumps(detail)))


def save_proposal(db, **columns):
    """The column names come from agent.py, never from the AI."""
    names = ", ".join(columns)
    marks = ", ".join(f":{name}" for name in columns)
    with db:
        return db.execute(f"INSERT INTO proposals ({names}) VALUES ({marks})", columns).lastrowid


def latest_run(db):
    return db.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()


def run_proposals(db, run_id):
    return db.execute("SELECT * FROM proposals WHERE run_id = ? ORDER BY proposal_id",
                      (run_id,)).fetchall()
