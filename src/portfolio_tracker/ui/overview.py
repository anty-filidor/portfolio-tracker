"""Render the dated portfolio summary, breakdown and history."""

from datetime import date

import streamlit as st

from portfolio_tracker.config import CONFIG
from portfolio_tracker.portfolio import PortfolioSnapshot
from portfolio_tracker.ui.formatting import date_label, pln_text
from portfolio_tracker.ui.i18n import tr
from portfolio_tracker.ui.reporting import ReportingCurrency, valuation_rates
from portfolio_tracker.ui.valuation import (
    show_later_ppk_dates,
    show_valuation_table,
    valuation_status,
)
from portfolio_tracker.valuation import PortfolioTotals, Value, portfolio_totals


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
    as_of: date,
    history: list[PortfolioSnapshot],
    reporting: ReportingCurrency,
    net_worth_label: str,
    investments_label: str,
    *,
    include_ikze: bool,
) -> None:
    net_worth = totals.net_worth_for(include_ikze=include_ikze)
    investments = totals.cash_and_investments(include_ikze=include_ikze)
    net_change = investable_change = None
    previous_day = None
    for previous in history:
        if previous.as_of >= as_of:
            continue
        earlier = portfolio_totals(previous)
        earlier_rate = ReportingCurrency(
            reporting.code, valuation_rates(previous).get(reporting.code)
        )
        previous_net_worth = earlier.net_worth_for(include_ikze=include_ikze)
        net_change = _change(net_worth, previous_net_worth, reporting, earlier_rate)
        previous_investments = earlier.cash_and_investments(include_ikze=include_ikze)
        investable_change = _change(investments, previous_investments, reporting, earlier_rate)
        if net_change is not None or investable_change is not None:
            previous_day = previous.as_of
            break

    net, investable = st.columns(2)
    net.metric(
        net_worth_label,
        reporting.money(net_worth.amount),
        delta=net_change,
        delta_color="off",
        border=True,
    )
    status = valuation_status(net_worth, reporting)
    if status != tr("Dostępna"):
        net.caption(status)
    investable.metric(
        investments_label,
        reporting.money(investments.amount),
        delta=investable_change,
        delta_color="off",
        border=True,
        help=tr("Gotówka, obligacje detaliczne, papiery wartościowe i kruszce fizyczne."),
    )
    status = valuation_status(investments, reporting)
    if status != tr("Dostępna"):
        investable.caption(status)
    if previous_day is not None:
        st.caption(
            tr(
                "Zmiana od {day} obejmuje zmiany wycen, wpłaty i wypłaty.",
                day=date_label(previous_day),
            )
        )


def _show_composition(
    totals: PortfolioTotals, reporting: ReportingCurrency, *, include_ikze: bool
) -> None:
    st.subheader(tr("Struktura majątku netto"))
    labels = {
        "cash": tr("Gotówka"),
        "bonds": tr("Obligacje detaliczne"),
        "securities": tr("Papiery wartościowe"),
        "physical_metals": tr("Kruszce fizyczne"),
        "property_equity": tr("Nieruchomości po odjęciu kredytów"),
    }
    components = totals.net_worth_components(include_ikze=include_ikze)
    rows = sorted(
        ((labels[key], value) for key, value in components.items()),
        key=lambda row: (row[1].amount is None, -(row[1].amount or 0)),
    )
    net_worth = totals.net_worth_for(include_ikze=include_ikze)
    share_total = (
        net_worth.amount
        if not net_worth.partial
        and net_worth.amount is not None
        and net_worth.amount > 0
        and all(value.amount is not None and value.amount >= 0 for _, value in rows)
        else None
    )
    show_valuation_table(rows, reporting, share_total=share_total)


def _chart_value(value: Value, reporting: ReportingCurrency) -> float | None:
    amount = reporting.convert(value.amount)
    return float(amount) if amount is not None and not value.partial else None


def _show_history(
    snapshots: list[PortfolioSnapshot],
    currency: str,
    net_worth_label: str,
    investments_label: str,
    *,
    include_ikze: bool,
) -> None:
    days = []
    net_worth = []
    investable = []
    for snapshot in reversed(snapshots):
        totals = portfolio_totals(snapshot)
        reporting = ReportingCurrency(currency, valuation_rates(snapshot).get(currency))
        days.append(snapshot.as_of)
        net_worth.append(_chart_value(totals.net_worth_for(include_ikze=include_ikze), reporting))
        investments = totals.cash_and_investments(include_ikze=include_ikze)
        investable.append(_chart_value(investments, reporting))

    series = {
        label: values
        for label, values in ((net_worth_label, net_worth), (investments_label, investable))
        if sum(value is not None for value in values) >= 2
    }
    if not series:
        return

    comparable = [
        i for i in range(len(days)) if any(values[i] is not None for values in series.values())
    ]
    with st.expander(tr("Wartość portfela w czasie")):
        st.caption(tr("Zmiany wartości obejmują również wpłaty i wypłaty."))
        if currency != "PLN":
            st.caption(tr("Każda wycena korzysta z kursu zapisanego dla jej daty."))
        st.line_chart(
            {
                tr("Data"): [days[i] for i in comparable],
                **{label: [values[i] for i in comparable] for label, values in series.items()},
            },
            x=tr("Data"),
            y=list(series),
            y_label=currency,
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
    net_worth_label = tr("Majątek netto z IKZE" if include_ikze else "Majątek netto bez IKZE")
    investments_label = tr(
        "Gotówka i inwestycje z IKZE" if include_ikze else "Gotówka i inwestycje bez IKZE"
    )
    totals = portfolio_totals(snapshot)
    _show_headline(
        totals,
        snapshot.as_of,
        history,
        reporting,
        net_worth_label,
        investments_label,
        include_ikze=include_ikze,
    )
    _show_composition(totals, reporting, include_ikze=include_ikze)

    st.subheader(tr("Emerytura i IKZE"))
    show_valuation_table(
        [
            (tr("Zapis emerytalny ZUS"), totals.zus),
            (tr("Środki emerytalne PPK"), totals.ppk),
            ("IKZE", totals.ikze),
        ],
        reporting,
    )
    retirement = snapshot.details.retirement if snapshot.details is not None else None
    if retirement is not None:
        show_later_ppk_dates(retirement, snapshot.as_of)

    if len(history) > 1:
        _show_history(
            history, reporting.code, net_worth_label, investments_label, include_ikze=include_ikze
        )
