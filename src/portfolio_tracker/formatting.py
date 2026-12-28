"""Format the local interface's dates and financial amounts."""

from datetime import date
from decimal import Decimal


def date_label(day: date | None) -> str:
    """Format the valuation date for the Polish interface."""
    return day.strftime("%d.%m.%Y") if day is not None else "—"


def decimal_text(amount: Decimal | None) -> str:
    """Show exact decimal text or a marker for missing values."""
    return "—" if amount is None else format(amount, "f").replace(".", ",")


def pln_text(amount: Decimal | None) -> str:
    """Display a PLN value to two decimal places."""
    if amount is None:
        return "—"
    return f"{amount:,.2f}".translate(str.maketrans(",.", "\u202f,"))
