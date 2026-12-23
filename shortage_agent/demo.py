"""The whole offline flow in one command, with scripted review answers."""
import shutil

from .config import PROJECT_DIR

DEMO_DIR = PROJECT_DIR / "demo_output"

# One group per proposal, in the order they are shown.
ANSWERS = [
    ["a"],
    ["a"],
    ["a"],
    ["e",
     "Hello,",
     "",
     "Could you send part of PO-51009 early? 35 ea by 2027-01-01 is enough.",
     "The rest can come on 2027-01-08 as planned.",
     ".",
     "y",
     "A part delivery is easier for this vendor"],
    ["a"],
    ["a"],
    ["r", "The vendor gave a new date by phone"],
    ["s"],
]


def scripted_ask():
    """Works like input(), but takes the next answer from the list and prints it."""
    answers = iter([answer for group in ANSWERS for answer in group])

    def ask(question):
        answer = next(answers)
        print(f"{question}{answer}")
        return answer
    return ask


def fresh_demo_dir():
    """The demo has its own database and outbox, so it never touches the real ones."""
    if DEMO_DIR.exists():
        shutil.rmtree(DEMO_DIR)
    DEMO_DIR.mkdir()
    return DEMO_DIR
