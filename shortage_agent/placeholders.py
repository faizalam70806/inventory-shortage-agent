"""The planner writes {po}, {item} and so on. Code fills in the real values."""
import re

from .quantities import to_text
from .stock import find_open_line, project_item

PLACEHOLDER = re.compile(r"\{(\w+)\}")
REQUIRED_IN_MESSAGE = ("po", "item", "quantity", "needed_by")


def item_values(db, company, item):
    """Placeholders that any reason may use."""
    projection = project_item(db, company, item)
    return {
        "company": company,
        "item": item,
        "on_hand": f"{to_text(projection.on_hand)} {projection.unit}",
        "daily_usage": f"{to_text(projection.daily_usage)} {projection.unit}",
        "shortage_date": projection.shortage_date,
    }


def order_values(db, company, item, move):
    """Placeholders for an expedite proposal, on top of the item ones."""
    order = find_open_line(db, company, move.po, move.line)
    values = item_values(db, company, item)
    values.update({
        "vendor": order["vendor"],
        "po": move.po,
        "line": str(move.line),
        "quantity": f"{to_text(move.quantity)} {order['unit']}",
        "needed_by": move.new_date.isoformat(),
    })
    if order["due_date"]:
        values["current_due"] = order["due_date"]
    return values


def check_text(name, text, values, required=()):
    """Return what is wrong with a text, as a list of messages."""
    if not isinstance(text, str) or not text.strip():
        return [f"The {name} is empty"]
    errors = []
    if any(character.isnumeric() for character in text):
        errors.append(f"The {name} contains a typed figure. Use placeholders instead")
    used = PLACEHOLDER.findall(text)
    unknown = sorted(set(used) - set(values))
    if unknown:
        errors.append(f"The {name} uses unknown placeholders: {', '.join(unknown)}. "
                      f"Allowed: {', '.join(values)}")
    if re.search(r"[{}]", PLACEHOLDER.sub("", text)):
        errors.append(f"The {name} has a stray curly bracket")
    missing = [f"{{{key}}}" for key in required if key not in used]
    if missing:
        errors.append(f"The {name} must use {', '.join(missing)}")
    return errors


def fill(text, values):
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], text)
