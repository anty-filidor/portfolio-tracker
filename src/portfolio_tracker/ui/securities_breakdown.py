"""Render securities breakdowns by exposure or quotation currency."""

from collections import defaultdict
from decimal import Decimal

import streamlit as st

from portfolio_tracker.config import CONFIG
from portfolio_tracker.securities import Holding
from portfolio_tracker.ui.formatting import exposure_label, percent_text
from portfolio_tracker.ui.i18n import tr, widget_label
from portfolio_tracker.ui.reporting import ReportingCurrency


def _show_breakdown_chart(
    amounts: dict[str, list[Decimal | None]],
    label: str,
    grouping: str,
    reporting: ReportingCurrency,
    *,
    signed: bool = False,
) -> None:
    totals: dict[str, Decimal] = {}
    for category, values in amounts.items():
        known = [value for value in values if value is not None]
        if known:
            totals[category] = sum(known, Decimal(0))

    if not totals or reporting.pln_per_unit is None:
        st.info(reporting.label("Brak kwot w {currency} dla wybranych pozycji."))
        return
    if any(value is None for values in amounts.values() for value in values):
        st.caption(reporting.label("Słupki obejmują kwoty dostępne w {currency}."))

    share_base = (
        sum((abs(value) for value in totals.values()), Decimal(0))
        if grouping == "Waluta notowania"
        else Decimal(0)
    )
    if share_base and (signed or any(value < 0 for value in totals.values())):
        st.caption(tr("Udział liczony od sumy bezwzględnych kwot dla poszczególnych walut."))
    rows = []
    for category, amount in sorted(totals.items(), key=lambda row: (-row[1], row[0])):
        share = percent_text(abs(amount) / share_base) if share_base else None
        converted = reporting.convert(amount)
        rows.append(
            {
                "category": category,
                "label": f"{category} · {share}" if share else category,
                "amount": float(converted) if converted is not None else None,
                "display_amount": reporting.money(amount),
                "share": share,
            }
        )

    tooltip = [
        {"field": "category", "title": tr(grouping)},
        {"field": "display_amount", "title": label},
    ]
    if share_base:
        tooltip.append({"field": "share", "title": tr("Udział")})
    chart = CONFIG.display.securities_chart
    color: dict[str, object] = {
        "field": "category",
        "type": "nominal",
        "scale": {"scheme": chart.colour_scheme, "domain": sorted(amounts)},
        "legend": None,
    }
    if signed:
        color = {
            "condition": {"test": "datum.amount < 0", "value": chart.loss_colour},
            "value": chart.gain_colour,
        }

    st.vega_lite_chart(
        rows,
        spec={
            "height": max(chart.minimum_height_px, len(rows) * chart.row_height_px),
            "autosize": {"type": "fit-x", "contains": "padding"},
            "mark": {
                "type": "bar",
                "height": {"band": chart.bar_band},
                "cornerRadiusEnd": chart.bar_corner_radius_px,
            },
            "encoding": {
                "x": {
                    "field": "amount",
                    "type": "quantitative",
                    "title": label,
                    "scale": {"zero": True},
                },
                "y": {
                    "field": "label",
                    "type": "nominal",
                    "sort": [row["label"] for row in rows],
                    "title": None,
                    "axis": {"labelLimit": chart.label_width_px},
                },
                "color": color,
                "tooltip": tooltip,
            },
        },
        width="stretch",
        alt=label,
    )


def show_securities_breakdown(
    holdings: list[Holding], exposures: dict[str, str | None], reporting: ReportingCurrency
) -> None:
    """
    Display exposure and quotation-currency breakdowns for the selected positions.

    :param holdings: The holdings selected by the current filters.
    :param exposures: The resolved exposure category for each instrument.
    :param reporting: The reporting currency and rate of the selected valuation.
    """
    heading = st.empty()
    grouping = (
        st.segmented_control(
            tr("Grupowanie podsumowania"),
            ["Ekspozycja", "Waluta notowania"],
            default="Ekspozycja",
            required=True,
            format_func=widget_label(tr),
            key="securities-breakdown",
            label_visibility="collapsed",
        )
        or "Ekspozycja"
    )
    by_currency = grouping == "Waluta notowania"
    if by_currency:
        heading.subheader(tr("Podsumowanie według waluty notowania"))
        st.caption(
            reporting.label(
                "Wybrane pozycje według waluty notowania, w {currency} na dzień wyceny."
            )
        )
    else:
        heading.subheader(tr("Podsumowanie według ekspozycji"))
        st.caption(
            reporting.label(
                "Wybrane pozycje według głównej ekspozycji instrumentu, "
                "w {currency} na dzień wyceny."
            )
        )

    costs: dict[str, list[Decimal | None]] = defaultdict(list)
    values: dict[str, list[Decimal | None]] = defaultdict(list)
    gains: dict[str, list[Decimal | None]] = defaultdict(list)
    for row in holdings:
        label = row.currency if by_currency else exposure_label(exposures[row.isin])
        costs[label].append(row.cost_pln)
        values[label].append(row.value_pln)
        gains[label].append(row.gain_pln)

    cost, value, gain = st.tabs(
        [tr("Koszt nabycia"), tr("Wartość aktualna"), tr("Wynik niezrealizowany")]
    )
    with cost:
        _show_breakdown_chart(
            costs, reporting.label("Koszt nabycia w {currency}"), grouping, reporting
        )
    with value:
        _show_breakdown_chart(values, reporting.label("Wartość w {currency}"), grouping, reporting)
    with gain:
        _show_breakdown_chart(
            gains,
            reporting.label("Wynik niezrealizowany w {currency}"),
            grouping,
            reporting,
            signed=True,
        )
