"""Run the local portfolio dashboard."""

import sqlite3
from datetime import date

import streamlit as st

from portfolio_tracker.config import CONFIG
from portfolio_tracker.portfolio import PortfolioSnapshot
from portfolio_tracker.storage.portfolio import (
    list_portfolio_dates,
    list_portfolios,
    read_portfolio,
)
from portfolio_tracker.ui.assets import browse_asset, show_bonds, show_property, show_retirement
from portfolio_tracker.ui.cash import browse_cash, import_cash
from portfolio_tracker.ui.formatting import date_label, decimal_text
from portfolio_tracker.ui.i18n import (
    LANGUAGE_NAMES,
    Language,
    interface_language,
    tr,
    widget_label,
)
from portfolio_tracker.ui.imports import import_portfolio, manage_backups
from portfolio_tracker.ui.overview import browse_overview
from portfolio_tracker.ui.physical_metals import show_physical_metals
from portfolio_tracker.ui.reporting import ReportingCurrency, valuation_rates
from portfolio_tracker.ui.securities import browse_securities, import_securities

_DATABASE = CONFIG.database_path
_HOME_TITLE_STYLE = """
<style>
.st-key-dashboard-home button {
    justify-content: flex-start;
    min-height: 0;
    padding: 0;
    color: inherit;
}
.st-key-dashboard-home button p {
    font-size: 1.375rem;
    font-weight: 700;
    line-height: 1.3;
}
.st-key-dashboard-home button:hover {
    color: inherit;
    background: transparent;
    text-decoration: underline;
}
</style>
"""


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
        import_cash(_DATABASE)
    elif scope == "Papiery wartościowe":
        import_securities(_DATABASE)
    else:
        import_portfolio(_DATABASE)


def _select_reporting_currency(snapshot: PortfolioSnapshot | None) -> ReportingCurrency:
    rates = valuation_rates(snapshot)
    default = CONFIG.display.default_currency
    previous = st.session_state.get("dashboard-currency") or default
    options = ["PLN", *sorted((set(rates) | {previous, default}) - {"PLN"})]
    code = (
        st.sidebar.selectbox(
            tr("Waluta prezentacji"),
            options,
            index=options.index(default),
            key="dashboard-currency",
            filter_mode=None,
        )
        or default
    )
    rate = rates.get(code)
    if snapshot is not None and rate is None:
        st.sidebar.warning(tr("Brak kursu {currency} dla wybranej daty.", currency=code))
    elif code != "PLN":
        st.sidebar.caption(tr("1 {currency} = {rate} PLN", currency=code, rate=decimal_text(rate)))
    return ReportingCurrency(code, rate)


def _clear_navigation(*keys: str) -> None:
    for key in keys:
        st.session_state[key] = None


def _select_valuation_date(dates: list[date], history: list[PortfolioSnapshot]) -> date | None:
    key = "dashboard-date"
    initialised = "dashboard-date-initialised"
    previous = st.session_state.get(key)
    if dates:
        legacy_default = not st.session_state.get(initialised) and previous == dates[0]
        if previous not in dates or legacy_default:
            valuations = history or list_portfolios(_DATABASE)
            st.session_state[key] = next(
                (
                    row.as_of
                    for row in valuations
                    if row.cash is not None
                    and row.securities is not None
                    and row.details is not None
                ),
                dates[0],
            )
        st.session_state[initialised] = True
    return st.sidebar.selectbox(
        tr("Data wyceny"),
        dates,
        format_func=widget_label(date_label),
        key=key,
        filter_mode=None,
    )


def _refresh_translated_selections() -> None:
    # Streamlit sends the formatted option back from the browser, so publish the new labels.
    for key in ("dashboard-view", "dashboard-data-view", "dashboard-date"):
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]


def _show_dashboard(language: Language) -> None:
    """Render the current route with a consistent language for this run."""
    st.set_page_config(page_title=tr("Portfel"), layout="wide")
    if st.session_state.get("dashboard-view") == "Podsumowanie":
        _clear_navigation("dashboard-view")
    st.sidebar.html(_HOME_TITLE_STYLE)
    st.sidebar.button(
        tr("Portfel"),
        key="dashboard-home",
        help=tr("Podsumowanie portfela"),
        on_click=_clear_navigation,
        args=("dashboard-view", "dashboard-data-view"),
        type="tertiary",
    )
    assets = {
        "Obligacje detaliczne": show_bonds,
        "Kruszce fizyczne": show_physical_metals,
        "Nieruchomości": show_property,
        "Emerytura": show_retirement,
    }
    portfolio_view = st.sidebar.radio(
        tr("Widok"),
        [
            "Gotówka",
            "Papiery wartościowe",
            *assets,
        ],
        index=None,
        format_func=widget_label(tr),
        key="dashboard-view",
        on_change=_clear_navigation,
        args=("dashboard-data-view",),
        label_visibility="collapsed",
    )
    st.sidebar.subheader(tr("Dane"))
    data_view = st.sidebar.radio(
        tr("Dane"),
        ["Import wyceny", "Kopie zapasowe"],
        index=None,
        format_func=widget_label(tr),
        key="dashboard-data-view",
        on_change=_clear_navigation,
        args=("dashboard-view",),
        label_visibility="collapsed",
    )
    view = data_view or portfolio_view or "Podsumowanie"
    st.sidebar.subheader(tr("Ustawienia"))
    try:
        if view == "Import wyceny":
            _show_import()
        elif view == "Kopie zapasowe":
            manage_backups(_DATABASE)

        dates = list_portfolio_dates(_DATABASE)
        history = list_portfolios(_DATABASE) if view == "Podsumowanie" and dates else []
        as_of = _select_valuation_date(dates, history)
        if history:
            snapshot = next((row for row in history if row.as_of == as_of), None)
        else:
            snapshot = read_portfolio(_DATABASE, as_of) if as_of is not None else None
        reporting = _select_reporting_currency(snapshot)

        if view in ("Import wyceny", "Kopie zapasowe"):
            return
        if view == "Podsumowanie":
            browse_overview(snapshot, history, reporting)
        elif view == "Papiery wartościowe":
            browse_securities(_DATABASE, snapshot, reporting)
        elif view == "Gotówka":
            browse_cash(snapshot, reporting)
        elif view in assets:
            browse_asset(snapshot, view, assets[view], reporting)
    except (OSError, sqlite3.Error):
        st.error(tr("Nie udało się otworzyć lub zapisać lokalnej bazy danych."))
    finally:
        st.sidebar.selectbox(
            "Język / Language",
            list(LANGUAGE_NAMES),
            index=1 if language == "en" else 0,
            format_func=LANGUAGE_NAMES.__getitem__,
            key="dashboard-language",
            filter_mode=None,
            on_change=_refresh_translated_selections,
        )


def main() -> None:
    """Render the dashboard using the session choice or the URL preference."""
    default = CONFIG.display.default_language
    link_language = st.query_params.get("lang", default)
    preferred = st.session_state.get("dashboard-language", link_language)
    language: Language = preferred if preferred in LANGUAGE_NAMES else default
    if language != link_language:
        st.query_params["lang"] = language
    with interface_language(language):
        _show_dashboard(language)


if __name__ == "__main__":
    main()
