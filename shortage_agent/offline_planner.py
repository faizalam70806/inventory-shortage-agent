"""Rule-based planner. It uses the same tools and proposal format as the AI."""

WHY_THIS_ORDER = {
    "overdue": "was due on {current_due} and has no new date",
    "missing": "has no delivery date",
    "usable": "is due on {current_due}, after stock runs out",
}

VENDOR_NOTE = {
    "overdue": "It was due on {current_due} and we have no new date for it.",
    "missing": "We have no delivery date for it.",
    "usable": "It is due on {current_due}, which is too late for us.",
}

MESSAGE = """Hello,

We need {quantity} of {item} from order {po}, line {line}, by {needed_by}. NOTE

Can you deliver by {needed_by}? If not, please send us the earliest date you can confirm.

Thank you"""


class OfflinePlanner:
    mode = "offline"
    model = "offline rules"
    input_tokens = 0
    output_tokens = 0

    def propose(self, company, item, tools):
        """Ask for the first open order that prevents the shortage on its own."""
        stock = tools.call("stock_projection", {"company": company, "item": item})
        orders = tools.call("open_orders", {"company": company, "item": item})["orders"]
        for order in orders:
            result = tools.call("what_if", {
                "company": company, "po": order["po"], "line": order["line"],
                "arrival_date": stock["shortage_date"], "quantity": order["open_quantity"]})
            if result["prevents_shortage"]:
                return expedite(order, stock["shortage_date"])
        return escalate(orders)

    def fix(self, errors):
        """The rules would give the same answer again, so there is no second try."""
        return None


def expedite(order, needed_by):
    status = order["date_status"]
    return {
        "action": "expedite",
        "company": order["company"],
        "po": order["po"],
        "line": order["line"],
        "quantity": order["open_quantity"],
        "needed_by": needed_by,
        "reason": f"{{item}} runs out on {{shortage_date}}. "
                  f"Order {{po}} line {{line}} {WHY_THIS_ORDER[status]}.",
        "message": MESSAGE.replace("NOTE", VENDOR_NOTE[status]),
    }


def escalate(orders):
    cause = ("No open order is large enough to prevent it." if orders
             else "There is no open order for it in {company}.")
    return {"action": "escalate", "reason": "{item} runs out on {shortage_date}. " + cause}
