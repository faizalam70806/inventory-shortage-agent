"""Works through the at-risk items: propose, check, retry once, save."""
from .checks import check_proposal, read_move
from .placeholders import fill, item_values, order_values
from .records import save_proposal, save_step, start_run
from .stock import find_at_risk, find_open_line
from .tools import ToolBox


class PlannerError(Exception):
    """The planner could not finish an item, for example it ran out of tool rounds."""


def run_agent(db, read_db, planner):
    """Make one proposal per at-risk item. The planner only ever gets read_db."""
    run_id = start_run(db, planner)
    for shortage in find_at_risk(read_db):
        plan_item(db, read_db, planner, run_id, shortage.company, shortage.item)
    return run_id


def plan_item(db, read_db, planner, run_id, company, item):
    def log(kind, detail):
        save_step(db, run_id, company, item, kind, detail)

    try:
        proposal, errors, attempts = propose_and_check(planner, read_db, company, item, log)
    except PlannerError as error:
        log("planner_error", str(error))
        proposal, errors, attempts = None, [str(error)], 1

    details = describe(read_db, company, item, proposal) if proposal else {
        "action": "manual", "reason": "; ".join(errors)}
    save_proposal(db, run_id=run_id, company=company, item=item, attempts=attempts,
                  input_tokens=planner.input_tokens, output_tokens=planner.output_tokens,
                  **details)


def propose_and_check(planner, read_db, company, item, log):
    """Return (proposal, errors, attempts). The proposal is None if both tries fail."""
    proposal = planner.propose(company, item, ToolBox(read_db, log))
    log("proposal", proposal)
    errors = check_proposal(read_db, company, item, proposal)
    if not errors:
        return proposal, [], 1
    log("check_failed", errors)

    second = planner.fix(errors)
    if second is None:
        return None, errors, 1
    log("proposal", second)
    errors = check_proposal(read_db, company, item, second)
    if not errors:
        return second, [], 2
    log("check_failed", errors)
    return None, errors, 2


def describe(db, company, item, proposal):
    """Turn a checked proposal into columns, with the placeholders filled in."""
    if proposal["action"] == "escalate":
        return {"action": "escalate",
                "reason": fill(proposal["reason"], item_values(db, company, item))}
    move = read_move(db, proposal)
    values = order_values(db, company, item, move)
    return {
        "action": "expedite",
        "vendor": find_open_line(db, company, move.po, move.line)["vendor"],
        "po": move.po,
        "line": move.line,
        "quantity": move.quantity,
        "needed_by": move.new_date.isoformat(),
        "reason": fill(proposal["reason"], values),
        "message": fill(proposal["message"], values),
    }
