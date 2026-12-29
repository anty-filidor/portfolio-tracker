"""Format the local interface's dates and financial amounts."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal

import pandas as pd  # type: ignore[import-untyped]
from pandas.io.formats.style import Styler  # type: ignore[import-untyped]

from portfolio_tracker.config import CONFIG
from portfolio_tracker.ui.i18n import is_english, tr


def date_label(day: date | None) -> str:
    """Format a valuation date for the selected language."""
    if day is None:
        return "—"
    return day.isoformat() if is_english() else day.strftime("%d.%m.%Y")


def month_label(year_month: str) -> str:
    """Format a validated year and month with the localised month name."""
    months = (
        "styczeń",
        "luty",
        "marzec",
        "kwiecień",
        "maj",
        "czerwiec",
        "lipiec",
        "sierpień",
        "wrzesień",
        "październik",
        "listopad",
        "grudzień",
    )
    year, month = year_month.split("-")
    return f"{tr(months[int(month) - 1])} {year}"


def decimal_text(amount: Decimal | None) -> str:
    """Show exact decimal text or a marker for missing values."""
    if amount is None:
        return "—"
    text = format(amount, "f")
    return text if is_english() else text.replace(".", ",")


def pln_text(amount: Decimal | None) -> str:
    """Display a monetary amount with the configured precision."""
    if amount is None:
        return "—"
    text = f"{amount:,.{CONFIG.display.money_fraction_digits}f}"
    return text if is_english() else text.translate(str.maketrans(",.", "\u202f,"))


def percent_text(share: Decimal, *, signed: bool = False) -> str:
    """
    Display a fraction as a localised percentage.

    :param share: The fraction where one represents 100 percent.
    :param signed: Whether to prefix a positive percentage with a plus sign.

    :returns: The percentage at the configured display precision.
    """
    sign = "+" if signed and share > 0 else ""
    text = f"{sign}{share * 100:.{CONFIG.display.chart_percent_fraction_digits}f}%"
    return text if is_english() else text.replace(".", ",")


def table_date_format() -> str:
    """Display table dates in the selected language without converting them to text."""
    return "YYYY-MM-DD" if is_english() else "DD.MM.YYYY"


def financial_table(
    rows: Sequence[Mapping[str, object]],
    *,
    decimals: Sequence[str] = (),
    pln: Sequence[str] = (),
    currencies: Mapping[str, Sequence[str | None]] | None = None,
) -> Styler:
    """
    Format financial cells for display while preserving the original values for sorting.

    :param rows: Table records containing numeric amounts and dates.
    :param decimals: Columns that display the full decimal precision.
    :param pln: Columns that display money with the configured precision.
    :param currencies: Currency codes by row for amount columns with mixed currencies.

    :returns: The formatted dataframe as a Styler.
    """
    formats = {name: decimal_text for name in decimals} | {name: pln_text for name in pln}
    styler = pd.DataFrame(rows).style.format(formats, na_rep="—")
    for column, codes in (currencies or {}).items():
        by_currency: dict[str, list[int]] = defaultdict(list)
        for index, code in enumerate(codes):
            if code is not None:
                by_currency[code].append(index)
        for currency, indices in by_currency.items():
            styler.format(
                lambda value, code=currency: f"{decimal_text(value)} {code}",
                subset=(indices, [column]),
                na_rep="—",
            )
    return styler


def wrapper_label(wrapper: str | None) -> str:
    """Return the stable application label for a wrapper code."""
    return {"ordinary": "Zwykłe", "none": "Bez osłony", None: "Brak oznaczenia"}.get(
        wrapper, wrapper or "Brak oznaczenia"
    )


def exposure_label(exposure: str | None) -> str:
    """Translate a primary exposure code for the securities views."""
    if exposure is None:
        return tr("Nieokreślona")
    return tr(
        {
            "bond": "Obligacje",
            "equity": "Akcje",
            "gold": "Kruszce · złoto",
            "silver": "Kruszce · srebro",
            "precious_metals": "Kruszce",
            "developed_markets": "Rynki rozwinięte",
            "emerging_markets": "Rynki wschodzące",
            "global_equities": "Akcje globalne",
            "us_equities": "Akcje USA",
            "technology": "Technologia",
            "financials": "Finanse",
            "industrials": "Przemysł",
            "health_care": "Ochrona zdrowia",
            "consumer_discretionary": "Dobra uznaniowe",
            "consumer_staples": "Dobra podstawowe",
            "communication_services": "Komunikacja",
            "energy": "Energia",
            "materials": "Materiały",
            "metals_mining": "Metale i górnictwo",
            "automotive": "Motoryzacja",
            "utilities": "Usługi komunalne",
            "real_estate": "Nieruchomości",
        }.get(exposure, exposure)
    )
