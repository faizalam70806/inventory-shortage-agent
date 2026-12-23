"""Quantities are stored as whole thousandths: 9.75 kg is 9750.

Whole numbers add up exactly. With floats, 8.25 kg used at 0.275 kg a day ends
slightly below zero after 30 days, which would look like a shortage.
"""
from decimal import Decimal, InvalidOperation


def to_thousandths(text):
    """Turn a quantity such as "9.75" into 9750."""
    try:
        value = Decimal(str(text)) * 1000
    except InvalidOperation:
        raise ValueError(f"Not a quantity: {text!r}") from None
    if not value.is_finite():
        raise ValueError(f"Not a quantity: {text!r}")
    if value != int(value):
        raise ValueError(f"More than three decimals: {text!r}")
    return int(value)


def to_text(thousandths):
    """Turn 9750 back into "9.75"."""
    sign = "-" if thousandths < 0 else ""
    whole, part = divmod(abs(thousandths), 1000)
    decimals = f"{part:03d}".rstrip("0")
    return f"{sign}{whole}.{decimals}" if decimals else f"{sign}{whole}"
