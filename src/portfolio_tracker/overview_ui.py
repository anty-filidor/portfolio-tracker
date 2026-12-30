"""Render the portfolio overview and history from confirmed snapshots."""

import streamlit as st

from portfolio_tracker.formatting import financial_table, table_date_format
from portfolio_tracker.i18n import tr
from portfolio_tracker.portfolio import PortfolioSnapshot
from portfolio_tracker.reporting import ReportingCurrency, valuation_rates
from portfolio_tracker.valuation import (
    PortfolioTotals,
    Value,
    brokerage_result,
    portfolio_totals,
)


def _status(value: Value, reporting: ReportingCurrency) -> str:
    if value.amount is None:
        return tr("Brak danych")
    if reporting.pln_per_unit is None:
        return tr("Brak kursu")
    if value.estimate and value.partial:
        return tr("Częściowy szacunek")
    if value.partial:
        return tr("Częściowa")
    return tr("Szacunek") if value.estimate else tr("Dostępna")


def show_category_totals(
    totals: PortfolioTotals, reporting: ReportingCurrency = ReportingCurrency()
) -> None:
    """
    Display category totals in the chosen reporting currency.

    :param totals: Calculated valuations with coverage and estimates.
    :param reporting: The reporting currency and rate for this valuation.
    """
    rows = (
        (tr("Gotówka"), totals.cash),
        (tr("Obligacje detaliczne"), totals.bonds),
        (tr("Papiery wartościowe"), totals.securities),
        (tr("Nieruchomości (wartość rynkowa)"), totals.property),
        (tr("Emerytura (PPK)"), totals.ppk),
    )
    value_column = reporting.label("Wartość w {currency}")
    st.dataframe(
        financial_table(
            [
                {
                    tr("Kategoria"): label,
                    value_column: reporting.convert(amount.amount),
                    "Status": _status(amount, reporting),
                }
                for label, amount in rows
            ],
            pln=(value_column,),
        ),
        column_config={value_column: st.column_config.NumberColumn(alignment="right")},
        hide_index=True,
        width="stretch",
    )


def _show_brokerage(snapshot: PortfolioSnapshot, reporting: ReportingCurrency) -> None:
    st.subheader(tr("Wynik rachunków maklerskich"))
    result = brokerage_result(snapshot)
    if result is None:
        st.info(tr("Do porównania potrzebna jest wycena i pełna historia przepływów zewnętrznych."))
        return
    st.metric(tr("Wynik względem nieoprocentowanej gotówki"), reporting.money(result.gain))
    st.dataframe(
        financial_table(
            [
                {tr("Pozycja"): label, reporting.code: reporting.convert(amount)}
                for label, amount in (
                    (tr("Wartość rachunków z gotówką"), result.ending_value),
                    (tr("Wpłaty zewnętrzne"), result.deposits),
                    (tr("Wypłaty zewnętrzne"), result.withdrawals),
                )
            ],
            pln=(reporting.code,),
        ),
        column_config={reporting.code: st.column_config.NumberColumn(alignment="right")},
        hide_index=True,
        width="stretch",
    )
    st.caption(tr("Wynik przed ulgami podatkowymi i przyszłymi kosztami wyjścia."))


def _chart_value(value: Value, reporting: ReportingCurrency) -> float | None:
    # Float conversion is for the chart alone. The table and calculations use Decimal.
    amount = reporting.convert(value.amount)
    return float(amount) if amount is not None and not value.partial else None


def _show_history(snapshots: list[PortfolioSnapshot], currency: str) -> None:
    st.subheader(tr("Historia wycen"))
    if currency != "PLN":
        st.caption(tr("Każda wycena korzysta z kursu zapisanego dla jej daty."))
    dated = [
        (
            snapshot.as_of,
            portfolio_totals(snapshot),
            brokerage_result(snapshot),
            ReportingCurrency(currency, valuation_rates(snapshot).get(currency)),
        )
        for snapshot in reversed(snapshots)
    ]
    net_worth = [_chart_value(totals.net_worth, rate) for _, totals, _, rate in dated]
    if sum(value is not None for value in net_worth) >= 2:
        st.line_chart(
            {
                tr("Data"): [day for day, _, _, _ in dated],
                tr("Majątek netto"): net_worth,
                tr("Gotówka i inwestycje bez IKZE"): [
                    _chart_value(totals.investable, rate) for _, totals, _, rate in dated
                ],
            },
            x=tr("Data"),
            y=[tr("Majątek netto"), tr("Gotówka i inwestycje bez IKZE")],
            y_label=currency,
            width="stretch",
        )
    net_column = tr("Majątek netto ({currency})", currency=currency)
    investable_column = tr("Gotówka i inwestycje bez IKZE ({currency})", currency=currency)
    result_column = tr("Wynik maklerski ({currency})", currency=currency)
    amount_columns = (net_column, investable_column, result_column)
    st.dataframe(
        financial_table(
            [
                {
                    tr("Data wyceny"): day,
                    net_column: rate.convert(totals.net_worth.amount),
                    tr("Status wyceny"): _status(totals.net_worth, rate),
                    investable_column: rate.convert(totals.investable.amount),
                    result_column: rate.convert(result.gain) if result is not None else None,
                }
                for day, totals, result, rate in reversed(dated)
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


def browse_overview(
    snapshot: PortfolioSnapshot | None,
    history: list[PortfolioSnapshot],
    reporting: ReportingCurrency,
) -> None:
    """
    Show the dated portfolio totals, restricted assets and actual valuation history.

    :param snapshot: The selected valuation, when saved.
    :param history: Available valuations newest first.
    :param reporting: The reporting currency and rate for the selected valuation.
    """
    st.title(tr("Podsumowanie portfela"))
    if snapshot is None:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON."))
        return
    totals = portfolio_totals(snapshot)
    col_net, col_investable, col_ikze = st.columns(3)
    col_net.metric(tr("Majątek netto"), reporting.money(totals.net_worth.amount))
    col_net.caption(_status(totals.net_worth, reporting))
    col_investable.metric(
        tr("Gotówka i inwestycje bez IKZE"), reporting.money(totals.investable.amount)
    )
    col_investable.caption(_status(totals.investable, reporting))
    col_ikze.metric("IKZE", reporting.money(totals.ikze.amount))
    col_ikze.caption(_status(totals.ikze, reporting))
    st.caption(
        tr(
            "Majątek netto obejmuje gotówkę, inwestycje i wartość nieruchomości "
            "po odjęciu kredytów. ZUS i PPK są prezentowane osobno."
        )
    )
    show_category_totals(totals, reporting)
    col_zus, col_ppk = st.columns(2)
    col_zus.metric(tr("Zapis emerytalny ZUS"), reporting.money(totals.zus.amount))
    col_ppk.metric(tr("Środki emerytalne PPK"), reporting.money(totals.ppk.amount))
    _show_brokerage(snapshot, reporting)
    if len(history) > 1:
        _show_history(history, reporting.code)
