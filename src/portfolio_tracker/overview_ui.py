"""Render the portfolio overview and history from confirmed snapshots."""

from pathlib import Path

import streamlit as st

from portfolio_tracker.formatting import date_label, financial_table, pln_text, table_date_format
from portfolio_tracker.i18n import tr, widget_label
from portfolio_tracker.portfolio import PortfolioSnapshot, list_portfolios
from portfolio_tracker.valuation import (
    PortfolioTotals,
    Value,
    brokerage_result,
    portfolio_totals,
)


def _status(value: Value) -> str:
    if value.amount is None:
        return tr("Brak danych")
    if value.estimate and value.partial:
        return tr("Częściowy szacunek")
    if value.partial:
        return tr("Częściowa")
    return tr("Szacunek") if value.estimate else tr("Dostępna")


def _label(value: Value) -> str:
    return f"{pln_text(value.amount)} PLN" if value.amount is not None else "—"


def show_category_totals(totals: PortfolioTotals) -> None:
    """
    Display PLN totals and their data status for the five main categories.

    :param totals: Calculated valuations with coverage and estimates.
    """
    rows = (
        (tr("Gotówka"), totals.cash),
        (tr("Obligacje detaliczne"), totals.bonds),
        (tr("Papiery wartościowe"), totals.securities),
        (tr("Nieruchomości (wartość rynkowa)"), totals.property),
        (tr("Emerytura (PPK)"), totals.ppk),
    )
    st.dataframe(
        financial_table(
            [
                {
                    tr("Kategoria"): label,
                    tr("Wartość w PLN"): amount.amount,
                    "Status": _status(amount),
                }
                for label, amount in rows
            ],
            pln=(tr("Wartość w PLN"),),
        ),
        column_config={tr("Wartość w PLN"): st.column_config.NumberColumn(alignment="right")},
        hide_index=True,
        width="stretch",
    )


def _show_brokerage(snapshot: PortfolioSnapshot) -> None:
    st.subheader(tr("Wynik rachunków maklerskich"))
    result = brokerage_result(snapshot)
    if result is None:
        st.info(tr("Do porównania potrzebna jest wycena i pełna historia przepływów zewnętrznych."))
        return
    st.metric(tr("Wynik względem nieoprocentowanej gotówki"), f"{pln_text(result.gain)} PLN")
    st.dataframe(
        financial_table(
            [
                {tr("Pozycja"): label, "PLN": amount}
                for label, amount in (
                    (tr("Wartość rachunków z gotówką"), result.ending_value),
                    (tr("Wpłaty zewnętrzne"), result.deposits),
                    (tr("Wypłaty zewnętrzne"), result.withdrawals),
                )
            ],
            pln=("PLN",),
        ),
        column_config={"PLN": st.column_config.NumberColumn(alignment="right")},
        hide_index=True,
        width="stretch",
    )
    st.caption(tr("Wynik przed ulgami podatkowymi i przyszłymi kosztami wyjścia."))


def _chart_value(value: Value) -> float | None:
    # Float conversion is for the chart alone. The table and calculations use Decimal.
    return float(value.amount) if value.amount is not None and not value.partial else None


def _show_history(snapshots: list[PortfolioSnapshot]) -> None:
    st.subheader(tr("Historia wycen"))
    dated = [
        (snapshot, portfolio_totals(snapshot), brokerage_result(snapshot))
        for snapshot in reversed(snapshots)
    ]
    chart = {
        tr("Data"): [snapshot.as_of for snapshot, _, _ in dated],
        tr("Majątek netto"): [_chart_value(totals.net_worth) for _, totals, _ in dated],
        tr("Gotówka i inwestycje bez IKZE"): [
            _chart_value(totals.investable) for _, totals, _ in dated
        ],
    }
    if sum(_chart_value(totals.net_worth) is not None for _, totals, _ in dated) >= 2:
        st.line_chart(
            chart,
            x=tr("Data"),
            y=[tr("Majątek netto"), tr("Gotówka i inwestycje bez IKZE")],
            y_label="PLN",
            width="stretch",
        )
    amount_columns = tuple(
        tr(label)
        for label in (
            "Majątek netto (PLN)",
            "Gotówka i inwestycje bez IKZE (PLN)",
            "Wynik maklerski (PLN)",
        )
    )
    st.dataframe(
        financial_table(
            [
                {
                    tr("Data wyceny"): snapshot.as_of,
                    tr("Majątek netto (PLN)"): totals.net_worth.amount,
                    tr("Status wyceny"): _status(totals.net_worth),
                    tr("Gotówka i inwestycje bez IKZE (PLN)"): totals.investable.amount,
                    tr("Wynik maklerski (PLN)"): result.gain if result is not None else None,
                }
                for snapshot, totals, result in reversed(dated)
            ],
            pln=amount_columns,
        ),
        column_config={
            tr("Data wyceny"): st.column_config.DateColumn(format=table_date_format()),
            **{name: st.column_config.NumberColumn(alignment="right") for name in amount_columns},
        },
        hide_index=True,
        width="stretch",
    )


def browse_overview(path: Path) -> None:
    """
    Show the dated portfolio totals, restricted assets and actual valuation history.

    :param path: Path to the local database.
    """
    st.title(tr("Podsumowanie portfela"))
    snapshots = list_portfolios(path)
    if not snapshots:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON."))
        return
    by_day = {snapshot.as_of: snapshot for snapshot in snapshots}
    selected = st.selectbox(
        tr("Data wyceny"),
        list(by_day),
        format_func=widget_label(date_label),
        key="overview-date",
        filter_mode=None,
    )
    if selected is None:
        return
    snapshot = by_day[selected]
    totals = portfolio_totals(snapshot)
    col_net, col_investable, col_ikze = st.columns(3)
    col_net.metric(tr("Majątek netto"), _label(totals.net_worth))
    col_net.caption(_status(totals.net_worth))
    col_investable.metric(tr("Gotówka i inwestycje bez IKZE"), _label(totals.investable))
    col_investable.caption(_status(totals.investable))
    col_ikze.metric("IKZE", _label(totals.ikze))
    col_ikze.caption(_status(totals.ikze))
    st.caption(
        tr(
            "Majątek netto obejmuje gotówkę, inwestycje i wartość nieruchomości "
            "po odjęciu kredytów. ZUS i PPK są prezentowane osobno."
        )
    )
    show_category_totals(totals)
    col_zus, col_ppk = st.columns(2)
    col_zus.metric(tr("Zapis emerytalny ZUS"), _label(totals.zus))
    col_ppk.metric(tr("Środki emerytalne PPK"), _label(totals.ppk))
    _show_brokerage(snapshot)
    if len(snapshots) > 1:
        _show_history(snapshots)
