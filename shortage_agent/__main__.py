"""Commands: demo, stock, plan, review, log, score."""
import argparse
import sys

from .agent import run_agent
from .ai_planner import AiPlanner
from .config import HORIZON_DAYS, MODEL, PROJECT_DIR, TODAY
from .database import load_data, open_database, open_read_only
from .demo import fresh_demo_dir, scripted_ask
from .offline_planner import OfflinePlanner
from .quantities import to_text
from .records import decision_log, latest_run, run_proposals
from .review import review_all
from .scoring import score
from .stock import find_flagged_lines, project_all

OFFLINE_NOTE = "offline mode, no AI used"


def show_stock(db):
    print(f"Stock for {HORIZON_DAYS} days from {TODAY}\n")
    print(f"{'Company':8} {'Item':10} {'On hand':>10} {'Per day':>10} {'Lowest':>10}  Runs short")
    for p in project_all(db):
        print(f"{p.company:8} {p.item:10} {to_text(p.on_hand) + ' ' + p.unit:>10} "
              f"{to_text(p.daily_usage):>10} {to_text(p.lowest[1]):>10}  {p.shortage_date or '-'}")
    print("\nOpen orders not counted as incoming stock:")
    for line in find_flagged_lines(db):
        due = f"was due {line['due_date']}" if line["due_date"] else "has no due date"
        print(f"  {line['company']} {line['po']} line {line['line']}: "
              f"{to_text(line['open_quantity'])} {line['unit']} of {line['item']} {due}")


def show_run(db):
    run = latest_run(db)
    print(OFFLINE_NOTE if run["mode"] == "offline" else f"AI mode, model {run['model']}")
    for p in run_proposals(db, run["run_id"]):
        order = f" {p['po']} line {p['line']} by {p['needed_by']}" if p["po"] else ""
        print(f"  {p['proposal_id']:3} {p['company']} {p['item']:10} {p['action']}{order}")
        if p["action"] == "manual":
            print(f"      needs manual work: {p['reason']}")


def show_log(db):
    print("Decision log")
    for d in decision_log(db):
        order = f" {d['po']} line {d['line']}" if d["po"] else ""
        print(f"  {d['time']} | {d['reviewer']} | proposal {d['proposal_id']}: {d['action']} "
              f"{d['company']} {d['item']}{order} | {d['decision']} | {d['reason'] or '-'} | "
              f"{d['model']} | {d['input_tokens']} + {d['output_tokens']} tokens")


def show_score(db):
    run = latest_run(db)
    proposals = run_proposals(db, run["run_id"])
    rows, right = score(proposals)
    print(f"{run['model']} | started {run['started_at']}")
    for company, item, want, got, is_right in rows:
        print(f"  {'right' if is_right else 'WRONG'}  {company} {item:10} "
              f"expected {want}" + ("" if is_right else f", got {got}"))
    print(f"Score: {right} of {len(rows)} | "
          f"passed the checks on the first try: {count_first_try(proposals)} | "
          f"tokens: {sum(p['input_tokens'] for p in proposals)} in, "
          f"{sum(p['output_tokens'] for p in proposals)} out")


def count_first_try(proposals):
    return sum(p["action"] != "manual" and p["attempts"] == 1 for p in proposals)


def make_plan(db, folder, planner):
    load_data(db)
    read_db = open_read_only(folder / "agent.db")
    try:
        run_agent(db, read_db, planner)
    finally:
        read_db.close()


def make_ai_plan(db, folder):
    """Calls the paid API, so it asks first. An API error stops the run."""
    try:
        import anthropic  # only needed here, so offline mode runs without it
    except ImportError:
        sys.exit("AI mode needs the Anthropic SDK: pip install -r requirements-ai.txt")
    client = anthropic.Anthropic()
    if not (client.api_key or client.auth_token or client.credentials):
        sys.exit("No API sign-in or key found. See the README, AI mode. No API call was made.")
    answer = input(f"This calls the paid Claude API ({MODEL}) for every at-risk item. "
                   "Continue? [y/n] ")
    if answer.strip().lower() != "y":
        sys.exit("Stopped. No API call was made.")
    try:
        make_plan(db, folder, AiPlanner(client))
    except anthropic.AuthenticationError:
        sys.exit("The API did not accept your sign-in or key. See the README, AI mode.")
    except anthropic.RateLimitError:
        sys.exit("Rate limit reached. Try again later.")
    except anthropic.APIStatusError as error:
        sys.exit(f"The API returned an error ({error.status_code}): {error.message}")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach the API. Check the internet connection.")


def run_demo():
    folder = fresh_demo_dir()
    db = open_database(folder / "agent.db")
    load_data(db)
    show_stock(db)
    print("\nPlan:", end=" ")
    make_plan(db, folder, OfflinePlanner())
    show_run(db)
    print("\nReview. The answers here come from a script, so the demo needs no typing.")
    review_all(db, folder / "outbox", "demo script", ask=scripted_ask())
    print()
    show_log(db)
    print("\nCompared with the answers worked out by hand:")
    show_score(db)
    db.close()
    print(f"\n{OFFLINE_NOTE}. Files are in {folder.name}/. Nothing was sent.")


def read_arguments(argv):
    parser = argparse.ArgumentParser(prog="python3 -m shortage_agent", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="run the whole offline flow with scripted answers")
    commands.add_parser("stock", help="show projected stock and flagged orders")
    plan = commands.add_parser("plan", help="make one proposal for each at-risk item")
    plan.add_argument("--ai", action="store_true", help="use Claude (paid) instead of the rules")
    review = commands.add_parser("review", help="approve, edit or reject the proposals")
    review.add_argument("--reviewer", help="your name for the decision log")
    commands.add_parser("log", help="show the decision log")
    commands.add_parser("score", help="compare the latest plan with the expected answers")
    return parser.parse_args(argv)


def main(argv=None, folder=PROJECT_DIR):
    arguments = read_arguments(argv)
    if arguments.command == "demo":
        return run_demo()
    if arguments.command == "stock":
        db = open_database(":memory:")
        load_data(db)
        return show_stock(db)

    db = open_database(folder / "agent.db")
    if arguments.command == "plan":
        if arguments.ai:
            make_ai_plan(db, folder)
        else:
            make_plan(db, folder, OfflinePlanner())
        return show_run(db)
    if latest_run(db) is None:
        sys.exit("There is no plan yet. Run: python3 -m shortage_agent plan")
    if arguments.command == "log":
        return show_log(db)
    if arguments.command == "score":
        return show_score(db)
    reviewer = (arguments.reviewer or input("Your name: ")).strip()
    if not reviewer:
        sys.exit("A reviewer name is needed for the decision log.")
    return review_all(db, folder / "outbox", reviewer)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped. Decisions made so far are saved.")
    except FileExistsError as error:
        sys.exit(f"{error.filename} already exists and is never overwritten. "
                 "Move it away and review again. This decision was not logged.")
