"""Format the local interface's dates and financial amounts."""

from datetime import date
from decimal import Decimal

from portfolio_tracker.i18n import is_english


def date_label(day: date | None) -> str:
    """Format a valuation date for the selected language."""
    if day is None:
        return "—"
    return day.isoformat() if is_english() else day.strftime("%d.%m.%Y")


def decimal_text(amount: Decimal | None) -> str:
    """Show exact decimal text or a marker for missing values."""
    if amount is None:
        return "—"
    text = format(amount, "f")
    return text if is_english() else text.replace(".", ",")


def pln_text(amount: Decimal | None) -> str:
    """Display a PLN value to two decimal places."""
    if amount is None:
        return "—"
    text = f"{amount:,.2f}"
    return text if is_english() else text.translate(str.maketrans(",.", "\u202f,"))


def wrapper_label(wrapper: str | None) -> str:
    """Return the stable application label for a wrapper code."""
    return {"ordinary": "Zwykłe", "none": "Bez osłony", None: "Brak oznaczenia"}.get(
        wrapper, wrapper or "Brak oznaczenia"
    )
