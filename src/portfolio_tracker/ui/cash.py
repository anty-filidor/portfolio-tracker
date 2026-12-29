"""Render the dated cash view and its scoped import."""

from decimal import Decimal
from pathlib import Path

import streamlit as st

from portfolio_tracker.cash import (
    CashImportError,
    CashSnapshot,
    cash_by_currency,
    preview_cash_seed,
)
from portfolio_tracker.portfolio import PortfolioSnapshot
from portfolio_tracker.storage.snapshots import SnapshotConflict, save_cash_snapshot
from portfolio_tracker.ui.formatting import date_label, decimal_text, financial_table, wrapper_label
from portfolio_tracker.ui.i18n import diagnostic_text, tr
from portfolio_tracker.ui.reporting import ReportingCurrency


def _show_cash(snapshot: CashSnapshot, reporting: ReportingCurrency = ReportingCurrency()) -> None:
    """Show balances and their PLN values for a saved or proposed date."""
    positions = snapshot.positions
    if not positions:
        st.metric(tr("Wartość gotówki"), reporting.money(Decimal(0)))
        st.info(tr("W tej wycenie zapisano brak sald gotówki."))
        return
    fx_values = [position.value_pln for position in positions]
    known_values = [amount for amount in fx_values if amount is not None]
    value_column = reporting.label("Wartość w {currency}")
    missing_count = len(positions) - len(known_values)
    if known_values:
        label = tr("Znana wartość gotówki") if missing_count else tr("Wartość gotówki")
        st.metric(label, reporting.money(sum(known_values, Decimal(0))))
    if missing_count:
        st.warning(
            reporting.label("Liczba pozycji bez wyceny w {currency}: {count}.", count=missing_count)
        )
    st.dataframe(
        financial_table(
            [
                {
                    tr("Konto"): position.account_name,
                    tr("Typ konta"): tr(wrapper_label(position.wrapper))
                    if position.wrapper
                    else "—",
                    tr("Waluta"): position.currency,
                    tr("Saldo"): position.amount,
                    tr("Kurs do PLN"): position.fx_to_pln,
                    value_column: reporting.convert(value),
                }
                for position, value in zip(positions, fx_values, strict=True)
            ],
            decimals=(tr("Saldo"), tr("Kurs do PLN")),
            pln=(value_column,),
        ),
        column_config={
            label: st.column_config.NumberColumn(alignment="right")
            for label in (tr("Saldo"), tr("Kurs do PLN"), value_column)
        },
        hide_index=True,
        width="stretch",
    )


def _show_reserve_breakdown(snapshot: CashSnapshot, reporting: ReportingCurrency) -> None:
    """Show the currency weights across the accounts in the cash table."""
    st.subheader(tr("Udział walut w rezerwie gotówkowej"))
    balances, missing = cash_by_currency(snapshot)
    if not balances:
        st.info(tr("Brak dodatnich, wycenionych sald gotówki w tej wycenie."))
        return

    st.caption(reporting.label("Salda osobiste i maklerskie według wartości w {currency}."))
    if missing:
        st.warning(tr("Udziały obejmują tylko salda z dostępną wyceną."))

    total = sum(balances.values(), Decimal(0))
    rows = []
    for currency, balance in sorted(balances.items(), key=lambda row: (-row[1], row[0])):
        share = balance / total
        rows.append(
            {
                "currency": currency,
                "share": float(share),  # Only the chart coordinate needs a float.
                "percent": f"{decimal_text((share * 100).quantize(Decimal('0.1')))}%",
                "value": reporting.money(balance),
            }
        )

    st.vega_lite_chart(
        rows,
        spec={
            "height": max(64, len(rows) * 38),
            "autosize": {"type": "fit-x", "contains": "padding"},
            "encoding": {
                "y": {"field": "currency", "type": "nominal", "sort": "-x", "title": None},
                "x": {
                    "field": "share",
                    "type": "quantitative",
                    "scale": {"domain": [0, 1]},
                    "axis": {"format": ".0%"},
                    "title": tr("Udział w rezerwie"),
                },
                "tooltip": [
                    {"field": "currency", "title": tr("Waluta")},
                    {"field": "percent", "title": tr("Udział w rezerwie")},
                    {"field": "value", "title": reporting.label("Wartość w {currency}")},
                ],
            },
            "layer": [
                {
                    "mark": {"type": "bar", "height": {"band": 0.65}, "cornerRadiusEnd": 3},
                    "encoding": {
                        "color": {
                            "field": "currency",
                            "type": "nominal",
                            "sort": "ascending",
                            "legend": None,
                            "scale": {
                                "range": [
                                    "#27665B",
                                    "#294F9B",
                                    "#8B4F1D",
                                    "#713D86",
                                    "#A1314B",
                                    "#415B2C",
                                    "#265C73",
                                    "#6F5632",
                                ]
                            },
                        }
                    },
                },
                {
                    "mark": {"type": "text", "align": "right", "dx": -6, "color": "white"},
                    "encoding": {"text": {"field": "percent"}},
                    "transform": [{"filter": "datum.share >= 0.12"}],
                },
            ],
        },
        alt=tr("Udział walut w rezerwie gotówkowej"),
        width="stretch",
    )


def browse_cash(portfolio: PortfolioSnapshot | None, reporting: ReportingCurrency) -> None:
    """Display cash for the shared valuation date."""
    st.title(tr("Gotówka"))
    if portfolio is None:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON."))
        return
    if portfolio.cash is None:
        st.info(tr("Brak danych z tej kategorii dla wybranej daty."))
        return
    _show_cash(portfolio.cash, reporting)
    if portfolio.cash.positions:
        _show_reserve_breakdown(portfolio.cash, reporting)


def import_cash(path: Path) -> None:
    """Preview the cash section and save it only on an explicit click."""
    st.subheader(tr("Import gotówki"))
    uploaded = st.file_uploader(tr("Plik wyceny JSON"), type="json", key="cash-upload")
    if uploaded is None:
        return
    try:
        preview = preview_cash_seed(uploaded.getvalue())
    except CashImportError as error:
        st.error(tr("Sprawdź dane w pliku."))
        st.text(diagnostic_text(error))
        return

    st.subheader(tr("Podgląd wyceny na {day}", day=date_label(preview.as_of)))
    _show_cash(preview)
    if not st.button(tr("Zapisz wycenę gotówki"), type="primary"):
        return
    try:
        saved = save_cash_snapshot(path, preview)
    except SnapshotConflict as error:
        st.error(diagnostic_text(error))
        return
    if saved:
        st.success(tr("Wycena zapisana. Możesz ją otworzyć w widoku Gotówka."))
    else:
        st.info(tr("Ta wycena jest już zapisana."))
