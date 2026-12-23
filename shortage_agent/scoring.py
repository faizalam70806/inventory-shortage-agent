"""Compares the latest run with data/expected_answers.csv, worked out by hand."""
from .config import DATA_DIR
from .database import read_csv


def score(proposals, expected_path=DATA_DIR / "expected_answers.csv"):
    """Return (rows, right). An answer is right if the action and order line match."""
    answers = {(p["company"], p["item"]): p for p in proposals}
    rows = []
    for expected in read_csv(expected_path):
        proposal = answers.get((expected["company"], expected["item"]))
        want = answer_text(expected)
        got = answer_text(proposal) if proposal else "nothing"
        rows.append((expected["company"], expected["item"], want, got, want == got))
    return rows, sum(row[-1] for row in rows)


def answer_text(row):
    return f"expedite {row['po']} / {row['line']}" if row["action"] == "expedite" \
        else row["action"]
