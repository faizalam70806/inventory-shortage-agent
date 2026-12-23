"""Settings that more than one module needs."""
from datetime import date
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"

# Fixed on purpose, so the results never change. Same date as the vendor project.
TODAY = date(2026, 12, 18)

# Today is day 1, so the last projected day is 2027-01-16.
HORIZON_DAYS = 30
