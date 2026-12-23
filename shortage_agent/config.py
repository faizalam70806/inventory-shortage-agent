"""Settings that more than one module needs."""
from datetime import date
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"

# Fixed on purpose, so the results never change. Same date as the vendor project.
TODAY = date(2026, 12, 18)

# Today is day 1, so the last projected day is 2027-01-16.
HORIZON_DAYS = 30

# AI mode. Change MODEL here to switch, for example to "claude-haiku-5-5".
MODEL = "claude-opus-5-6"
EFFORT = "medium"
MAX_TOKENS = 16000

# Requests per item, the retry included. A normal item needs about five.
MAX_TOOL_ROUNDS = 10
