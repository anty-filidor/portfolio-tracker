"""Render physical precious metal purchases and their valuation."""

import streamlit as st

from portfolio_tracker.assets import AssetDetails
from portfolio_tracker.ui.formatting import date_label, financial_table
from portfolio_tracker.ui.i18n import tr
from portfolio_tracker.ui.reporting import ReportingCurrency
from portfolio_tracker.ui.valuation import show_valuation_metrics
from portfolio_tracker.valuation import physical_metal_totals

_METAL_LABELS = {
    "gold": "Złoto",
    "silver": "Srebro",
    "platinum": "Platyna",
    "palladium": "Pallad",
}
_KIND_LABELS = {"bar": "Sztabka", "coin": "Moneta"}


def show_physical_metals(details: AssetDetails, reporting: ReportingCurrency) -> None:
    """
    Show the physical metals reported for the selected portfolio valuation.

    :param details: Saved details for the selected date.
    :param reporting: The reporting currency and rate for this valuation.
    """
    holdings = details.physical_metals
    if holdings is None:
        st.info(tr("Brak danych o kruszcach fizycznych w tej wycenie."))
        return
    if not holdings:
        st.info(tr("W tej wycenie zapisano brak kruszców fizycznych."))
        return

    totals = physical_metal_totals(holdings)
    show_valuation_metrics(
        [
            (tr("Wartość aktualna"), totals.market_value),
            (tr("Koszt zakupu"), totals.cost),
            (tr("Wynik niezrealizowany"), totals.gain),
        ],
        reporting,
    )
    weight = tr("Waga (g)")
    cost = reporting.label("Koszt zakupu w {currency}")
    market = reporting.label("Wartość w {currency}")
    gain = reporting.label("Wynik niezrealizowany w {currency}")
    rows = []
    for row in holdings:
        kind = tr(_KIND_LABELS[row.kind])
        rows.append(
            {
                tr("Kruszec"): tr(_METAL_LABELS[row.metal]),
                tr("Typ"): f"{kind} · {row.name}" if row.name else kind,
                weight: row.weight_g,
                tr("Data zakupu"): row.purchase_period,
                cost: reporting.convert(row.purchase_price_pln),
                market: reporting.convert(row.market_value_pln),
                gain: reporting.convert(row.gain_pln),
            }
        )
    st.dataframe(
        financial_table(rows, decimals=(weight,), pln=(cost, market, gain)),
        column_config={
            label: st.column_config.NumberColumn(alignment="right")
            for label in (weight, cost, market, gain)
        },
        hide_index=True,
        width="stretch",
    )
    sources = sorted(
        {
            f"{row.valuation_source} ({date_label(row.valuation_date or details.as_of)})"
            for row in holdings
            if row.valuation_source is not None
        }
    )
    if sources:
        st.caption(tr("Źródło wyceny · {sources}", sources=" · ".join(sources)))
    if totals.market_value.estimate:
        st.caption(tr("Szacunek wartości kruszcu przed kosztami sprzedaży."))
