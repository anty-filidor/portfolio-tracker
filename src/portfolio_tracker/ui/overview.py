"""Render the dated portfolio summary, breakdown and history."""

import streamlit as st

from portfolio_tracker.config import CONFIG
from portfolio_tracker.portfolio import PortfolioSnapshot
from portfolio_tracker.ui.formatting import date_label, financial_table, pln_text, table_date_format
from portfolio_tracker.ui.i18n import tr
from portfolio_tracker.ui.reporting import ReportingCurrency, valuation_rates
from portfolio_tracker.ui.valuation import show_valuation_table, valuation_status
from portfolio_tracker.valuation import (
    BrokerageResult,
    PortfolioTotals,
    Value,
    brokerage_result,
    portfolio_totals,
)


def _change(
    value: Value, previous: Value, reporting: ReportingCurrency, previous_rate: ReportingCurrency
) -> str | None:
    if value.partial or previous.partial:
        return None
    current_amount = reporting.convert(value.amount)
    previous_amount = previous_rate.convert(previous.amount)
    if current_amount is None or previous_amount is None:
        return None
    change = current_amount - previous_amount
    sign = "+" if change > 0 else ""
    return f"{sign}{pln_text(change)} {reporting.code}"


def _show_headline(
    totals: PortfolioTotals,
    previous: PortfolioSnapshot | None,
    reporting: ReportingCurrency,
    investments_label: str,
    *,
    include_ikze: bool,
) -> None:
    investments = totals.cash_and_investments(include_ikze=include_ikze)
    net_change = investable_change = None
    if previous is not None:
        earlier = portfolio_totals(previous)
        earlier_rate = ReportingCurrency(
            reporting.code, valuation_rates(previous).get(reporting.code)
        )
        net_change = _change(totals.net_worth, earlier.net_worth, reporting, earlier_rate)
        previous_investments = earlier.cash_and_investments(include_ikze=include_ikze)
        investable_change = _change(investments, previous_investments, reporting, earlier_rate)

    net, investable = st.columns(2)
    net.metric(
        tr("Majątek netto"),
        reporting.money(totals.net_worth.amount),
        delta=net_change,
        delta_color="off",
        border=True,
    )
    status = valuation_status(totals.net_worth, reporting)
    if status != tr("Dostępna"):
        net.caption(status)
    investable.metric(
        investments_label,
        reporting.money(investments.amount),
        delta=investable_change,
        delta_color="off",
        border=True,
        help=tr("Gotówka, obligacje detaliczne i papiery wartościowe."),
    )
    status = valuation_status(investments, reporting)
    if status != tr("Dostępna"):
        investable.caption(status)
    if previous is not None and (net_change is not None or investable_change is not None):
        st.caption(
            tr(
                "Zmiana od {day} obejmuje zmiany wycen, wpłaty i wypłaty.",
                day=date_label(previous.as_of),
            )
        )


def _show_composition(totals: PortfolioTotals, reporting: ReportingCurrency) -> None:
    st.subheader(tr("Struktura majątku netto"))
    labels = {
        "cash": tr("Gotówka"),
        "bonds": tr("Obligacje detaliczne"),
        "securities": tr("Papiery wartościowe"),
        "property_equity": tr("Nieruchomości po odjęciu kredytów"),
    }
    rows = sorted(
        ((labels[key], value) for key, value in totals.net_worth_components.items()),
        key=lambda row: (row[1].amount is None, -(row[1].amount or 0)),
    )
    net_worth = totals.net_worth
    share_total = (
        net_worth.amount
        if not net_worth.partial
        and net_worth.amount is not None
        and net_worth.amount > 0
        and all(value.amount is not None and value.amount >= 0 for _, value in rows)
        else None
    )
    show_valuation_table(rows, reporting, share_total=share_total)


def _show_brokerage(result: BrokerageResult, reporting: ReportingCurrency) -> None:
    with st.expander(tr("Wynik rachunków maklerskich")):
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
    amount = reporting.convert(value.amount)
    return float(amount) if amount is not None and not value.partial else None


def _show_history(
    snapshots: list[PortfolioSnapshot],
    currency: str,
    investments_label: str,
    *,
    include_ikze: bool,
) -> None:
    st.subheader(tr("Historia wycen"))
    if currency != "PLN":
        st.caption(tr("Każda wycena korzysta z kursu zapisanego dla jej daty."))
    dated = []
    for snapshot in reversed(snapshots):
        totals = portfolio_totals(snapshot)
        dated.append(
            (
                snapshot.as_of,
                totals.net_worth,
                totals.cash_and_investments(include_ikze=include_ikze),
                ReportingCurrency(currency, valuation_rates(snapshot).get(currency)),
            )
        )
    net_worth = [_chart_value(net, rate) for _, net, _, rate in dated]
    investable = [_chart_value(investments, rate) for _, _, investments, rate in dated]
    if any(sum(value is not None for value in series) >= 2 for series in (net_worth, investable)):
        st.line_chart(
            {
                tr("Data"): [day for day, _, _, _ in dated],
                tr("Majątek netto"): net_worth,
                investments_label: investable,
            },
            x=tr("Data"),
            y=[tr("Majątek netto"), investments_label],
            y_label=currency,
            width="stretch",
        )
    net_column = tr("Majątek netto ({currency})", currency=currency)
    investable_column = f"{investments_label} ({currency})"
    with st.expander(tr("Zapisane wyceny")):
        st.dataframe(
            financial_table(
                [
                    {
                        tr("Data wyceny"): day,
                        net_column: rate.convert(net.amount),
                        tr("Status wyceny"): valuation_status(net, rate),
                        investable_column: rate.convert(investments.amount),
                    }
                    for day, net, investments, rate in reversed(dated)
                ],
                pln=(net_column, investable_column),
            ),
            column_config={
                tr("Data wyceny"): st.column_config.DateColumn(format=table_date_format()),
                net_column: st.column_config.NumberColumn(alignment="right"),
                investable_column: st.column_config.NumberColumn(alignment="right"),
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
    Show the current values, their makeup and the history of dated valuations.

    :param snapshot: The selected valuation, when saved.
    :param history: Available valuations newest first.
    :param reporting: The reporting currency and rate for the selected valuation.
    """
    st.title(tr("Podsumowanie portfela"))
    if snapshot is None:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON."))
        return

    include_ikze = st.toggle(
        tr("Uwzględnij IKZE"), value=CONFIG.display.include_ikze, key="overview-include-ikze"
    )
    investments_label = tr(
        "Gotówka i inwestycje z IKZE" if include_ikze else "Gotówka i inwestycje bez IKZE"
    )
    totals = portfolio_totals(snapshot)
    previous = max(
        (row for row in history if row.as_of < snapshot.as_of),
        key=lambda row: row.as_of,
        default=None,
    )
    _show_headline(totals, previous, reporting, investments_label, include_ikze=include_ikze)
    _show_composition(totals, reporting)
    if len(history) > 1:
        _show_history(history, reporting.code, investments_label, include_ikze=include_ikze)

    with st.expander(tr("Emerytura i IKZE")):
        show_valuation_table(
            [
                (tr("Zapis emerytalny ZUS"), totals.zus),
                (tr("Środki emerytalne PPK"), totals.ppk),
                ("IKZE", totals.ikze),
            ],
            reporting,
        )
        st.caption(tr("IKZE jest częścią majątku netto. ZUS i PPK są wykazane osobno."))
        retirement = snapshot.details.retirement if snapshot.details is not None else None
        if retirement is not None:
            later_dates = sorted(
                {
                    row.observation_date
                    for row in retirement.ppk_accounts or ()
                    if row.observation_date is not None and row.observation_date > snapshot.as_of
                }
            )
            if later_dates:
                st.caption(
                    tr(
                        "PPK według późniejszych raportów · {dates}",
                        dates=" · ".join(date_label(day) for day in later_dates),
                    )
                )

    result = brokerage_result(snapshot)
    if result is not None:
        _show_brokerage(result, reporting)
