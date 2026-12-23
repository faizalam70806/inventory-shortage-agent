"""Code checks every proposal before a person sees it.

A proposal is a dictionary:
    {"action": "expedite", "company", "po", "line", "quantity", "needed_by",
     "reason", "message"}
    {"action": "escalate", "reason"}
"""
from .placeholders import REQUIRED_IN_MESSAGE, check_text, item_values, order_values
from .stock import Move, find_lines_that_prevent, find_open_line, project_item
from .tools import ToolError, read_date, read_quantity


def check_proposal(db, company, item, proposal):
    """Return a list of errors. An empty list means the proposal is fine."""
    action = proposal.get("action")
    if action == "expedite":
        return check_expedite(db, company, item, proposal)
    if action == "escalate":
        return check_escalate(db, company, item, proposal)
    return [f"The action must be expedite or escalate, not {action!r}"]


def check_expedite(db, company, item, proposal):
    errors = check_order_line(db, company, item, proposal)
    if errors:
        return errors
    try:
        move = read_move(db, proposal)
    except ToolError as error:
        return [str(error)]

    shortage_date = project_item(db, company, item, move).shortage_date
    if shortage_date:
        errors.append("This date and quantity do not prevent the shortage: "
                      f"stock still falls below zero on {shortage_date}")
    values = order_values(db, company, item, move)
    errors += check_text("reason", proposal.get("reason"), values)
    errors += check_text("message", proposal.get("message"), values, REQUIRED_IN_MESSAGE)
    return errors


def check_order_line(db, company, item, proposal):
    if proposal.get("company") != company:
        return [f"Wrong company: the shortage is in {company}, "
                f"the order line is in {proposal.get('company')}"]
    po, line = proposal.get("po"), proposal.get("line")
    order = find_open_line(db, company, po, line)
    if order is None:
        return [f"{po} line {line} is not an open order line in {company}"]
    if order["item"] != item:
        return [f"{po} line {line} is for {order['item']}, not {item}"]
    return []


def check_escalate(db, company, item, proposal):
    errors = [
        f"Escalate is not needed: {line['po']} line {line['line']} can still prevent the shortage"
        for line in find_lines_that_prevent(db, company, item)
    ]
    return errors + check_text("reason", proposal.get("reason"),
                               item_values(db, company, item))


def read_move(db, proposal):
    """The order line, quantity and date of an expedite proposal."""
    order = find_open_line(db, proposal["company"], proposal["po"], proposal["line"])
    return Move(order["po"], order["line"], read_date(proposal.get("needed_by")),
                read_quantity(proposal.get("quantity"), order))
