"""A person approves, edits or rejects each proposal. Nothing is ever sent."""
import re
from datetime import date

from .quantities import to_text
from .records import now, waiting_proposals
from .stock import Move, find_open_line, project_item


def review_all(db, outbox, reviewer, ask=input, show=print):
    """Go through the waiting proposals. "ask" and "show" are replaced in tests."""
    proposals = waiting_proposals(db)
    show(f"{len(proposals)} proposals to review.")
    for proposal in proposals:
        show("\n" + "=" * 72)
        show(describe_proposal(db, proposal))
        show("-" * 72)
        show(decide(db, outbox, reviewer, proposal, ask, show))


def describe_proposal(db, proposal):
    """The figures come from the database, not from the planner's text."""
    company, item = proposal["company"], proposal["item"]
    before = project_item(db, company, item)
    unit = before.unit
    lines = [
        f"Proposal {proposal['proposal_id']}: {proposal['action'].upper()} {item} in {company}",
        f"  On hand       {to_text(before.on_hand)} {unit}, "
        f"uses {to_text(before.daily_usage)} {unit} a day",
        f"  Runs short    {before.shortage_date}, "
        f"lowest {to_text(before.lowest[1])} {unit} on {before.lowest[0]}",
    ]
    if proposal["action"] == "expedite":
        lines += describe_order(db, proposal, unit)
    lines.append(f"  Reason        {proposal['reason']}")
    if proposal["message"]:
        lines.append(f"\nDraft to vendor {proposal['vendor']}:\n\n{proposal['message']}")
    return "\n".join(lines)


def describe_order(db, proposal, unit):
    order = find_open_line(db, proposal["company"], proposal["po"], proposal["line"])
    move = Move(proposal["po"], proposal["line"], date.fromisoformat(proposal["needed_by"]),
                proposal["quantity"])
    after = project_item(db, proposal["company"], proposal["item"], move)
    return [
        f"  Order         {order['po']} line {order['line']}, "
        f"{to_text(order['open_quantity'])} {unit} open, {describe_due_date(order)}",
        f"  Ask vendor    {to_text(proposal['quantity'])} {unit} by {proposal['needed_by']}",
        f"  If it works   lowest stock is {to_text(after.lowest[1])} {unit} on {after.lowest[0]}",
    ]


def describe_due_date(order):
    if order["date_status"] == "missing":
        return "no due date, so not counted"
    if order["date_status"] == "overdue":
        return f"was due {order['due_date']}, so not counted"
    return f"due {order['due_date']}"


def decide(db, outbox, reviewer, proposal, ask, show):
    """Ask until the person makes a valid choice. Returns a line that says what was done."""
    can_edit = proposal["message"] is not None
    question = "[a]pprove, [e]dit, [r]eject or [s]kip? " if can_edit \
        else "[a]pprove, [r]eject or [s]kip? "
    while True:
        choice = ask(question).strip().lower()
        if choice == "a":
            return save_decision(db, outbox, reviewer, proposal, "approved",
                                 "", proposal["message"])
        if choice == "r":
            return save_decision(db, outbox, reviewer, proposal, "rejected",
                                 ask_reason(ask), None)
        if choice == "e" and can_edit:
            message = ask_message(ask, show)
            show(f"\nYour text:\n\n{message}\n")
            if message and ask("Save this text? [y/n] ").strip().lower() == "y":
                return save_decision(db, outbox, reviewer, proposal, "edited",
                                     ask_reason(ask), message)
        if choice == "s":
            return "Skipped. It stays in the review list."


def ask_reason(ask):
    reason = ""
    while not reason:
        reason = ask("Reason: ").strip()
    return reason


def ask_message(ask, show):
    show("Type the full new text. Finish with a line that has only a dot.")
    lines = []
    while (line := ask("")) != ".":
        lines.append(line)
    return "\n".join(lines).strip()


def save_decision(db, outbox, reviewer, proposal, decision, reason, message):
    """Add the log row, and write the file if there is a message.

    The file is written inside the transaction: if it fails, there is no log row.
    """
    with db:
        db.execute(
            "INSERT INTO decisions (time, reviewer, proposal_id, decision, reason, message, "
            "model, input_tokens, output_tokens) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (now(), reviewer, proposal["proposal_id"], decision, reason, message,
             proposal["model"], proposal["input_tokens"], proposal["output_tokens"]))
        if message is None:
            return f"Logged as {decision}. No file written."
        path = write_message(outbox, reviewer, proposal, message)
    return f"Logged as {decision}. Saved to {path.parent.name}/{path.name}. Nothing was sent."


def write_message(outbox, reviewer, proposal, message):
    outbox.mkdir(parents=True, exist_ok=True)
    name = f"{proposal['proposal_id']:04d}-{proposal['company']}-{proposal['po']}-{proposal['line']}"
    path = outbox / (re.sub(r"[^\w-]", "_", name) + ".txt")
    header = (f"To: vendor {proposal['vendor']}\n"
              f"Order: {proposal['company']} {proposal['po']} line {proposal['line']}\n"
              f"Approved by: {reviewer}\n\n")
    with open(path, "x", encoding="utf-8") as file:  # "x" never overwrites a file
        file.write(header + message + "\n")
    return path
