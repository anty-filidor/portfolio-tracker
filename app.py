"""Run the local portfolio dashboard."""

import sqlite3
from decimal import Decimal
from pathlib import Path

import streamlit as st

from portfolio_tracker.assets_ui import browse_asset, show_bonds, show_property, show_retirement
from portfolio_tracker.cash import (
    CashImportError,
    CashSnapshot,
    cash_by_currency,
    preview_cash_seed,
)
from portfolio_tracker.formatting import (
    date_label,
    decimal_text,
    financial_table,
    pln_text,
    wrapper_label,
)
from portfolio_tracker.i18n import (
    LANGUAGE_NAMES,
    Language,
    diagnostic_text,
    interface_language,
    tr,
    widget_label,
)
from portfolio_tracker.import_ui import import_portfolio, manage_backups
from portfolio_tracker.overview_ui import browse_overview
from portfolio_tracker.portfolio import (
    PortfolioSnapshot,
    list_portfolio_dates,
    list_portfolios,
    read_portfolio,
)
from portfolio_tracker.securities_ui import browse_securities, import_securities
from portfolio_tracker.storage import SnapshotConflict, save_cash_snapshot

_DATABASE = Path("private/portfolio.sqlite3")


def _show_cash(snapshot: CashSnapshot) -> None:
    """Show balances and their PLN values for a saved or proposed date."""
    positions = snapshot.positions
    fx_values = [position.value_pln for position in positions]
    known_values = [amount for amount in fx_values if amount is not None]
    missing_count = len(positions) - len(known_values)
    if known_values:
        label = tr("Znana wartość gotówki") if missing_count else tr("Wartość gotówki")
        st.metric(label, f"{pln_text(sum(known_values, Decimal(0)))} PLN")
    if missing_count:
        st.warning(tr("Liczba pozycji bez wyceny w PLN: {count}.", count=missing_count))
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
                    tr("Wartość w PLN"): value,
                }
                for position, value in zip(positions, fx_values, strict=True)
            ],
            decimals=(tr("Saldo"), tr("Kurs do PLN")),
            pln=(tr("Wartość w PLN"),),
        ),
        column_config={
            tr(label): st.column_config.NumberColumn(alignment="right")
            for label in ("Saldo", "Kurs do PLN", "Wartość w PLN")
        },
        hide_index=True,
        width="stretch",
    )


def _show_reserve_breakdown(snapshot: CashSnapshot) -> None:
    """Show the currency weights across the accounts in the cash table."""
    st.subheader(tr("Udział walut w rezerwie gotówkowej"))
    balances, missing = cash_by_currency(snapshot)
    if not balances:
        st.info(tr("Brak dodatnich, wycenionych sald gotówki w tej wycenie."))
        return

    st.caption(tr("Salda osobiste i maklerskie według wartości w PLN."))
    if missing:
        st.warning(tr("Udziały obejmują tylko salda z dostępną wyceną w PLN."))

    total = sum(balances.values(), Decimal(0))
    rows = []
    for currency, balance in sorted(balances.items(), key=lambda row: (-row[1], row[0])):
        share = balance / total
        rows.append(
            {
                "currency": currency,
                "share": float(share),  # Only the chart coordinate needs a float.
                "percent": f"{decimal_text((share * 100).quantize(Decimal('0.1')))}%",
                "value_pln": pln_text(balance),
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
                    {"field": "value_pln", "title": tr("Wartość w PLN")},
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


def _browse_cash(portfolio: PortfolioSnapshot | None) -> None:
    """Display cash for the shared valuation date."""
    st.title(tr("Gotówka"))
    if portfolio is None:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON."))
        return
    if portfolio.cash is None:
        st.info(tr("Brak danych z tej kategorii dla wybranej daty."))
        return
    _show_cash(portfolio.cash)
    _show_reserve_breakdown(portfolio.cash)


def _import_cash() -> None:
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
        saved = save_cash_snapshot(_DATABASE, preview)
    except SnapshotConflict as error:
        st.error(diagnostic_text(error))
        return
    if saved:
        st.success(tr("Wycena zapisana. Możesz ją otworzyć w widoku Gotówka."))
    else:
        st.info(tr("Ta wycena jest już zapisana."))


def _show_import() -> None:
    """Choose a whole valuation file or one of the older scoped imports."""
    st.title(tr("Import wyceny"))
    scope = st.selectbox(
        tr("Zakres"),
        ["Cały portfel", "Gotówka", "Papiery wartościowe"],
        key="import-scope",
        format_func=widget_label(tr),
        filter_mode=None,
    )
    if scope == "Gotówka":
        _import_cash()
    elif scope == "Papiery wartościowe":
        import_securities(_DATABASE)
    else:
        import_portfolio(_DATABASE)


def _show_dashboard(language: Language) -> None:
    """Render the current route with a consistent language for this run."""
    st.set_page_config(page_title=tr("Portfel"), layout="wide")
    st.sidebar.title(tr("Portfel"))
    assets = {
        "Obligacje detaliczne": show_bonds,
        "Nieruchomości": show_property,
        "Emerytura": show_retirement,
    }
    view = st.sidebar.radio(
        tr("Widok"),
        [
            "Podsumowanie",
            "Gotówka",
            "Papiery wartościowe",
            *assets,
            "Import wyceny",
            "Kopie zapasowe",
        ],
        format_func=widget_label(tr),
        key="dashboard-view",
        label_visibility="collapsed",
    )
    st.sidebar.subheader(tr("Ustawienia"))
    st.sidebar.selectbox(
        "Język / Language",
        list(LANGUAGE_NAMES),
        index=1 if language == "en" else 0,
        format_func=LANGUAGE_NAMES.__getitem__,
        key="dashboard-language",
        filter_mode=None,
    )
    try:
        if view == "Import wyceny":
            _show_import()
        elif view == "Kopie zapasowe":
            manage_backups(_DATABASE)

        dates = list_portfolio_dates(_DATABASE)
        if dates and st.session_state.get("dashboard-date") not in dates:
            st.session_state["dashboard-date"] = dates[0]
        as_of = st.sidebar.selectbox(
            tr("Data wyceny"),
            dates,
            format_func=widget_label(date_label),
            key="dashboard-date",
            filter_mode=None,
        )
        if view in ("Import wyceny", "Kopie zapasowe"):
            return
        if view == "Podsumowanie":
            history = list_portfolios(_DATABASE) if as_of is not None else []
            snapshot = next((row for row in history if row.as_of == as_of), None)
            browse_overview(snapshot, history)
            return
        snapshot = read_portfolio(_DATABASE, as_of) if as_of is not None else None
        if view == "Papiery wartościowe":
            browse_securities(_DATABASE, snapshot)
        elif view == "Gotówka":
            _browse_cash(snapshot)
        elif view in assets:
            browse_asset(snapshot, view, assets[view])
    except (OSError, sqlite3.Error):
        st.error(tr("Nie udało się otworzyć lub zapisać lokalnej bazy danych."))


def main() -> None:
    """Render the dashboard using the session choice or the URL preference."""
    link_language = st.query_params.get("lang", "pl")
    language: Language = (
        "en" if st.session_state.get("dashboard-language", link_language) == "en" else "pl"
    )
    if language != link_language:
        st.query_params["lang"] = language
    with interface_language(language):
        _show_dashboard(language)


if __name__ == "__main__":
    main()
