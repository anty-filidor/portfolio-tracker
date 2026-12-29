"""Render valuation amounts and data coverage consistently across views."""

from collections.abc import Sequence
from decimal import Decimal

import streamlit as st

from portfolio_tracker.ui.formatting import financial_table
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
