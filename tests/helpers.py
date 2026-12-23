"""Shared by the tests: a fresh database file in a temporary folder."""
import tempfile
import unittest
from pathlib import Path

from shortage_agent.database import load_data, open_database, open_read_only


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.db = open_database(self.folder / "agent.db")
        self.addCleanup(self.db.close)
        load_data(self.db)
        self.read_db = open_read_only(self.folder / "agent.db")
        self.addCleanup(self.read_db.close)


def good_expedite(**changes):
    """A correct proposal for SEAL-45 in USMF: 60 open, stock runs short on 2027-01-02."""
    proposal = {
        "action": "expedite", "company": "USMF", "po": "PO-51001", "line": 2,
        "quantity": "60", "needed_by": "2027-01-02",
        "reason": "{po} is late.",
        "message": "Please deliver {quantity} of {item} on {po} by {needed_by}.",
    }
    return {**proposal, **changes}
