"""The read-only tools. Both planners, offline and AI, use exactly these."""
import inspect
from datetime import date

from .config import TODAY
from .quantities import to_text, to_thousandths
from .stock import Move, find_open_line, find_open_lines, project_item


class ToolError(ValueError):
    """The tool was called with something it cannot use."""


def stock_projection(db, company, item):
    projection = project_item(db, company, item)
    if projection is None:
        raise ToolError(f"No stock record for {item} in {company}")
    return {
        "company": company,
        "item": item,
        "unit": projection.unit,
        "today": TODAY.isoformat(),
        "on_hand": to_text(projection.on_hand),
        "daily_usage": to_text(projection.daily_usage),
        **describe_shortage(projection),
    }


def open_orders(db, company, item):
    """Overdue lines and lines without a date are listed but not counted as stock."""
    return {"orders": [
        {
            "company": line["company"],
            "po": line["po"],
            "line": line["line"],
            "vendor": line["vendor"],
            "open_quantity": to_text(line["open_quantity"]),
            "due_date": line["due_date"],
            "date_status": line["date_status"],
        }
        for line in find_open_lines(db, company, item)
    ]}


def what_if(db, company, po, line, arrival_date, quantity):
    """Rerun the projection with this quantity of the line on another date."""
    order = find_open_line(db, company, po, line)
    if order is None:
        raise ToolError(f"{po} line {line} is not an open order line in {company}")
    move = Move(po, line, read_date(arrival_date), read_quantity(quantity, order))
    projection = project_item(db, company, order["item"], move)
    return {"item": order["item"],
            "prevents_shortage": projection.shortage_date is None,
            **describe_shortage(projection)}


def describe_shortage(projection):
    day, projected = projection.lowest
    return {"shortage_date": projection.shortage_date,
            "lowest_stock": to_text(projected), "lowest_stock_date": day}


def read_date(text):
    try:
        day = date.fromisoformat(text)
    except (TypeError, ValueError):
        raise ToolError(f"Not a date like 2026-12-31: {text!r}") from None
    if day < TODAY:
        raise ToolError(f"{day} is in the past. Today is {TODAY}")
    return day


def read_quantity(text, order):
    try:
        quantity = to_thousandths(text)
    except ValueError as error:
        raise ToolError(str(error)) from None
    if quantity <= 0:
        raise ToolError("The quantity must be more than zero")
    if quantity > order["open_quantity"]:
        raise ToolError(f"Only {to_text(order['open_quantity'])} {order['unit']} is still open "
                        f"on {order['po']} line {order['line']}, not {to_text(quantity)}")
    return quantity


TOOLS = {"stock_projection": stock_projection, "open_orders": open_orders, "what_if": what_if}


class ToolBox:
    """Runs a tool by name and logs the call and its result."""

    def __init__(self, db, log):
        self.db = db
        self.log = log

    def call(self, name, arguments):
        self.log("tool_call", {"tool": name, "arguments": arguments})
        try:
            result = self.run(name, arguments)
        except ToolError as error:
            self.log("tool_error", {"tool": name, "error": str(error)})
            raise
        self.log("tool_result", {"tool": name, "result": result})
        return result

    def run(self, name, arguments):
        if name not in TOOLS:
            raise ToolError(f"There is no tool called {name}")
        try:
            inspect.signature(TOOLS[name]).bind(self.db, **arguments)
        except TypeError as error:
            raise ToolError(f"Wrong arguments for {name}: {error}") from None
        return TOOLS[name](self.db, **arguments)
