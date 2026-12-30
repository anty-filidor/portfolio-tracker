"""Render valuation amounts and data coverage consistently across views."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

import streamlit as st

from portfolio_tracker.assets import RetirementRecords
from portfolio_tracker.ui.formatting import date_label, financial_table, pln_text
from portfolio_tracker.ui.i18n import tr
from portfolio_tracker.ui.reporting import ReportingCurrency
from portfolio_tracker.valuation import Value


def valuation_status(value: Value, reporting: ReportingCurrency) -> str:
    """
    Describe the completeness of an amount in the reporting currency.

    :param value: The subtotal and its coverage.
    :param reporting: The reporting currency and rate for this valuation.

    :returns: The localised data status.
    """
    if value.amount is None:
        return tr("Brak danych")
    if reporting.pln_per_unit is None:
        return tr("Brak kursu")
    if value.estimate and value.partial:
        return tr("Częściowy szacunek")
    if value.partial:
        return tr("Częściowa")
    return tr("Szacunek") if value.estimate else tr("Dostępna")


def show_valuation_metrics(
    rows: Sequence[tuple[str, Value]],
    reporting: ReportingCurrency,
    *,
    show_estimate_status: bool = True,
) -> None:
    """
    Render labelled valuation cards with relevant coverage and estimate notes.

    :param rows: The localised labels and PLN valuations to present.
    :param reporting: The reporting currency and rate for this valuation.
    :param show_estimate_status: Whether the cards need to identify estimated values.
    """
    for column, (label, value) in zip(st.columns(len(rows)), rows, strict=True):
        column.metric(
            f"{label} · {reporting.code}",
            pln_text(reporting.convert(value.amount)),
            border=True,
        )
        coverage = value if show_estimate_status else replace(value, estimate=False)
        status = valuation_status(coverage, reporting)
        if status != tr("Dostępna"):
            column.caption(status)


def show_later_ppk_dates(retirement: RetirementRecords, as_of: date) -> None:
    """
    Identify later PPK report dates attached to the selected valuation.

    :param retirement: The reported retirement records.
    :param as_of: The selected valuation date.
    """
    dates = sorted(
        {
            row.observation_date
            for row in retirement.ppk_accounts or ()
            if row.observation_date is not None and row.observation_date > as_of
        }
    )
    if dates:
        st.caption(
            tr(
                "PPK według późniejszych raportów · {dates}",
                dates=" · ".join(date_label(day) for day in dates),
            )
        )


def show_valuation_table(
    rows: Sequence[tuple[str, Value]],
    reporting: ReportingCurrency = ReportingCurrency(),
    *,
    share_total: Decimal | None = None,
) -> None:
    """
    Show sortable amounts and optionally their relative shares.

    :param rows: The display labels and PLN valuations to present.
    :param reporting: The reporting currency and rate for this valuation.
    :param share_total: A complete, positive PLN total for the rows, if comparable.
    """
    category_column = tr("Kategoria")
    value_column = reporting.label("Wartość w {currency}")
    share_column = tr("Udział")
    records: list[dict[str, object]] = [
        {
            category_column: label,
            value_column: reporting.convert(value.amount),
            "Status": valuation_status(value, reporting),
        }
        for label, value in rows
    ]
    columns = {value_column: st.column_config.NumberColumn(alignment="right")}
    if share_total is not None:
        columns[share_column] = st.column_config.ProgressColumn(
            format="percent", min_value=0, max_value=1
        )
        for record, (_, value) in zip(records, rows, strict=True):
            record[share_column] = (
                float(value.amount / share_total) if value.amount is not None else None
            )
    st.dataframe(
        financial_table(records, pln=(value_column,)),
        column_config=columns,
        hide_index=True,
        width="stretch",
    )
