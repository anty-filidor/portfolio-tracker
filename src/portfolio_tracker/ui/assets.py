"""Render retail bonds, property and retirement valuations."""

import json
from collections import Counter
from collections.abc import Callable
from decimal import Decimal

import streamlit as st

from portfolio_tracker.assets import AssetDetails, PropertyValuation, RetailBond
from portfolio_tracker.config import CONFIG
from portfolio_tracker.portfolio import PortfolioSnapshot
from portfolio_tracker.ui.formatting import (
    date_label,
    financial_table,
    month_label,
    percent_text,
    pln_text,
    table_date_format,
)
from portfolio_tracker.ui.i18n import tr, widget_label
from portfolio_tracker.ui.reporting import ReportingCurrency
from portfolio_tracker.ui.valuation import show_later_ppk_dates, show_valuation_metrics
from portfolio_tracker.valuation import (
    PropertyResult,
    bond_maturities_by_quarter,
    bond_pln,
    bond_values_by_type,
    property_price_comparison,
    property_results,
    property_totals,
    retirement_totals,
)


def browse_asset(
    snapshot: PortfolioSnapshot | None,
    title: str,
    display: Callable[[AssetDetails, ReportingCurrency], None],
    reporting: ReportingCurrency,
) -> None:
    """
    Display the requested asset category for the shared valuation date.

    :param snapshot: The selected valuation, when saved.
    :param title: The category title and widget identity.
    :param display: The function for the category's saved details.
    :param reporting: The reporting currency and rate for this valuation.
    """
    st.title(tr(title))
    if snapshot is None:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny."))
        return
    if snapshot.details is None:
        st.info(tr("Brak danych z tej kategorii dla wybranej daty."))
        return
    display(snapshot.details, reporting)


def show_bonds(details: AssetDetails, reporting: ReportingCurrency = ReportingCurrency()) -> None:
    """
    Show government bond holdings, nominal surplus and redemption dates.

    :param details: Saved details for the selected date.
    :param reporting: The reporting currency and rate for this valuation.
    """
    lots = details.retail_bond_lots
    if lots is None:
        st.info(tr("Brak danych o obligacjach w tej wycenie."))
        return
    if not lots:
        st.info(tr("W tej wycenie zapisano brak obligacji detalicznych."))
        return
    account_map = {account.id: account for account in details.accounts}
    labels = {
        row.account_id: "IKE" if account_map[row.account_id].wrapper == "IKE" else "Zwykłe"
        for row in lots
    }
    wrappers = st.selectbox(
        tr("Rachunek"),
        ["Wszystkie", *sorted(set(labels.values()))],
        format_func=widget_label(tr),
        key="bond-account",
        filter_mode=None,
    )
    selected = [
        row for row in lots if wrappers == "Wszystkie" or labels[row.account_id] == wrappers
    ]
    selected.sort(key=lambda row: (labels[row.account_id], row.series))
    _show_bond_summary(selected, details, reporting)
    st.caption(tr("Nadwyżka ponad nominał przed podatkiem i opłatami. Dotyczy obecnych obligacji."))
    amount_columns = (tr("Nominał"), tr("Wartość"), tr("Nadwyżka ponad nominał"))
    st.dataframe(
        financial_table(
            [
                {
                    tr("Rachunek"): tr(labels[row.account_id]),
                    tr("Seria"): row.series,
                    tr("Jednostki"): row.quantity,
                    tr("Data zakupu"): row.purchase_date,
                    tr("Termin wykupu"): row.maturity_date,
                    tr("Waluta"): reporting.code,
                    tr("Nominał"): reporting.convert(
                        bond_pln(row.nominal_total, row.currency, details)
                    ),
                    tr("Wartość"): reporting.convert(
                        bond_pln(row.market_value, row.currency, details)
                    ),
                    tr("Nadwyżka ponad nominał"): reporting.convert(
                        bond_pln(row.surplus, row.currency, details)
                    ),
                }
                for row in selected
            ],
            pln=amount_columns,
        ),
        column_config={
            tr("Data zakupu"): st.column_config.DateColumn(format=table_date_format()),
            tr("Termin wykupu"): st.column_config.DateColumn(format=table_date_format()),
            **{name: st.column_config.NumberColumn(alignment="right") for name in amount_columns},
        },
        hide_index=True,
        width="stretch",
    )
    color: dict[str, object] = {
        "field": "type",
        "type": "nominal",
        "scale": {
            "domain": sorted({_bond_type_label(row.series_type) for row in lots}),
            "scheme": CONFIG.display.bond_colour_scheme,
        },
    }
    _show_bond_values(selected, details, color, reporting)
    _show_bond_maturities(selected, color)


def _show_bond_summary(
    lots: list[RetailBond], details: AssetDetails, reporting: ReportingCurrency
) -> None:
    current, nominal = st.columns(2)
    for column, values, complete, partial in (
        (
            current,
            [bond_pln(row.market_value, row.currency, details) for row in lots],
            "Wartość aktualna",
            "Znana wartość aktualna",
        ),
        (
            nominal,
            [bond_pln(row.nominal_total, row.currency, details) for row in lots],
            "Wartość nominalna",
            "Znana wartość nominalna",
        ),
    ):
        known = [value for value in values if value is not None]
        column.metric(
            tr(complete if len(known) == len(lots) else partial),
            reporting.money(sum(known, Decimal(0)) if known else None),
            border=True,
        )


def _bond_type_label(series_type: str | None) -> str:
    return series_type if series_type is not None else tr("Nieznany typ")


def _show_bond_values(
    lots: list[RetailBond],
    details: AssetDetails,
    color: dict[str, object],
    reporting: ReportingCurrency,
) -> None:
    st.subheader(tr("Wartość obligacji według typu"))
    values, missing = bond_values_by_type(lots, details)
    positive = {
        _bond_type_label(key): (value, converted)
        for key, value in values.items()
        if value > 0 and (converted := reporting.convert(value)) is not None
    }
    if not positive:
        st.info(tr("Brak wycenionych obligacji dla wybranego rachunku."))
        return
    if missing:
        st.warning(reporting.label("Wykres obejmuje tylko pozycje z dostępną wyceną w {currency}."))

    labels = {key: f"{key} · {reporting.money(value)}" for key, (value, _) in positive.items()}
    st.vega_lite_chart(
        [
            {"type": key, "value": float(converted), "display_value": reporting.money(value)}
            for key, (value, converted) in sorted(positive.items())
        ],
        spec={
            "height": CONFIG.display.bond_value_height_px,
            "mark": {"type": "arc"},
            "encoding": {
                "theta": {"field": "value", "type": "quantitative"},
                "color": {
                    **color,
                    "legend": {
                        "title": None,
                        "orient": "bottom",
                        "values": sorted(positive),
                        "labelExpr": f"({json.dumps(labels)})[datum.label]",
                    },
                },
                "tooltip": [
                    {"field": "type", "title": tr("Typ obligacji")},
                    {"field": "display_value", "title": reporting.label("Wartość w {currency}")},
                ],
            },
        },
        alt=tr("Wartość obligacji według typu"),
        width="stretch",
    )


def _show_bond_maturities(lots: list[RetailBond], color: dict[str, object]) -> None:
    st.subheader(tr("Wykupy obligacji według kwartału"))
    quantities, missing = bond_maturities_by_quarter(lots)
    if not quantities:
        st.info(tr("Brak obligacji z podanym terminem wykupu i liczbą jednostek."))
        return
    if missing:
        st.warning(
            tr("Wykres obejmuje tylko pozycje z podanym terminem wykupu i liczbą jednostek.")
        )

    types = {row.series: _bond_type_label(row.series_type) for row in lots}
    rows = [
        {
            "date": day.isoformat(),
            "quarter": tr("{year} K{quarter}", year=day.year, quarter=(day.month - 1) // 3 + 1),
            "series": series,
            "type": types[series],
            "units": units,
        }
        for (day, series), units in sorted(quantities.items())
    ]
    st.vega_lite_chart(
        rows,
        spec={
            "height": CONFIG.display.bond_maturities_height_px,
            "autosize": {"type": "fit-x", "contains": "padding"},
            "mark": {"type": "bar"},
            "encoding": {
                "x": {
                    "field": "date",
                    "type": "temporal",
                    "timeUnit": "utcyearquarter",
                    "axis": {"format": tr("%Y K%q"), "labelOverlap": "greedy"},
                    "title": tr("Kwartał wykupu"),
                },
                "y": {
                    "field": "units",
                    "type": "quantitative",
                    "stack": "zero",
                    "axis": {"tickMinStep": 1},
                    "title": tr("Liczba obligacji"),
                },
                "color": {
                    **color,
                    "legend": {
                        "title": tr("Typ obligacji"),
                        "orient": "bottom",
                        "values": sorted({types[series] for _, series in quantities}),
                    },
                },
                "detail": {"field": "series", "type": "nominal"},
                "order": {"field": "series", "type": "nominal"},
                "tooltip": [
                    {"field": "quarter", "title": tr("Kwartał wykupu")},
                    {"field": "series", "title": tr("Seria")},
                    {"field": "units", "title": tr("Liczba obligacji")},
                ],
            },
        },
        alt=tr("Wykupy obligacji według kwartału"),
        width="stretch",
    )


def _show_amounts(rows: list[tuple[str, Decimal | None]], reporting: ReportingCurrency) -> None:
    st.dataframe(
        financial_table(
            [
                {tr("Pozycja"): label, reporting.code: reporting.convert(value)}
                for label, value in rows
            ],
            pln=(reporting.code,),
        ),
        column_config={reporting.code: st.column_config.NumberColumn(alignment="right")},
        hide_index=True,
        width="stretch",
    )


def _show_property_amounts(
    record: PropertyValuation, result: PropertyResult, reporting: ReportingCurrency
) -> None:
    total_label = tr("Łączne wydatki")
    gain_label = tr("Wynik po kosztach")
    if result.gain_rate is not None:
        gain_label = f"{gain_label} ({percent_text(result.gain_rate, signed=True)})"
    amounts = [
        (tr("Cena zakupu"), record.purchase_price_pln),
        (tr("Wykończenie i koszty kredytu"), result.additional_costs),
        (total_label, result.total_cost),
        (tr("Szacunkowa cena sprzedaży"), record.estimated_market_value_pln),
        (gain_label, result.gain),
    ]
    if result.inflation_adjusted_gain is not None:
        amounts.append((tr("Wynik po inflacji"), result.inflation_adjusted_gain))

    row_indices = {label: index for index, (label, _) in enumerate(amounts)}
    gain_row = row_indices[gain_label]
    sum_rows = [row_indices[total_label], gain_row]
    table = financial_table(
        [
            {
                tr("Pozycja"): label,
                reporting.code: reporting.convert(amount),
            }
            for label, amount in amounts
        ],
        pln=(reporting.code,),
    )
    table.format(
        lambda amount: f"+{pln_text(amount)}" if amount > 0 else pln_text(amount),
        subset=([gain_row], [reporting.code]),
        na_rep="—",
    )
    table.set_properties(subset=(sum_rows, slice(None)), **{"font-weight": "bold"})
    if result.gain:
        colours = CONFIG.display.securities_chart
        colour = colours.gain_colour if result.gain > 0 else colours.loss_colour
        table.set_properties(subset=([gain_row], [reporting.code]), color=colour)
    st.dataframe(
        table,
        column_config={reporting.code: st.column_config.NumberColumn(alignment="right")},
        hide_index=True,
        width="stretch",
    )
    st.caption(tr("Wynik przed podatkiem i kosztami sprzedaży."))
    if record.cpi is not None and result.inflation_adjusted_gain is not None:
        st.caption(
            tr(
                "Korekta CPI · {start}–{end} · {source}",
                start=record.cpi.from_month,
                end=record.cpi.to_month,
                source=record.cpi.source,
            ),
            help=tr("Korekta o inflację przelicza cały koszt od miesiąca zakupu."),
        )


def _show_property_market(record: PropertyValuation) -> None:
    st.subheader(tr("Ceny podobnych mieszkań w okolicy"))
    comparison = property_price_comparison(record)
    if comparison is None:
        st.caption(tr("Brak porównania cen w tej wycenie."))
    else:
        st.markdown(
            tr(
                "**{rate}** · zmiana mediany cen transakcyjnych · {start}–{end}",
                rate=percent_text(comparison.change, signed=True),
                start=date_label(comparison.period_start),
                end=date_label(comparison.period_end),
            )
        )
    st.link_button(
        tr("Geoportal · ceny transakcyjne"),
        str(CONFIG.display.geoportal_rcn_url),
        icon=":material/open_in_new:",
        type="tertiary",
    )


def show_property(
    details: AssetDetails, reporting: ReportingCurrency = ReportingCurrency()
) -> None:
    """
    Show acquisition, financing costs and a dated property estimate.

    :param details: Saved details for the selected date.
    :param reporting: The reporting currency and rate for this valuation.
    """
    properties = details.properties_reported
    if properties is None:
        st.info(tr("Brak danych o nieruchomościach w tej wycenie."))
        return
    if not properties:
        st.info(tr("W tej wycenie zapisano brak nieruchomości."))
        return
    by_id = {row.id: row for row in properties}
    names = {
        row.id: row.name or ", ".join(part for part in (row.city, row.district) if part) or row.id
        for row in properties
    }
    counts = Counter(names.values())
    labels = {
        property_id: f"{name} · {property_id}" if counts[name] > 1 else name
        for property_id, name in names.items()
    }
    key = "property-record"
    previous = st.session_state.get(key)
    if previous is not None and previous not in by_id:
        st.session_state[key] = properties[0].id
    selected = st.selectbox(
        tr("Nieruchomość"),
        list(by_id),
        format_func=labels.__getitem__,
        key=key,
        filter_mode=None,
    )
    if selected is None:
        return
    record = by_id[selected]
    if len(properties) > 1:
        st.caption(tr("Łącznie dla wszystkich nieruchomości w tej wycenie."))
    market, equity = property_totals(properties)
    show_valuation_metrics(
        [
            (tr("Wartość rynkowa"), market),
            (tr("Po odjęciu kredytów"), equity),
        ],
        reporting,
        show_estimate_status=False,
    )
    date_notes: list[str] = []
    if record.purchase_date is not None:
        date_notes.append(tr("Zakup {day}", day=date_label(record.purchase_date)))
    elif record.price_agreed_month is not None:
        date_notes.append(
            tr("Cena ustalona ({month})", month=month_label(record.price_agreed_month))
        )
    elif record.purchase_period:
        date_notes.append(tr("Zakup w okresie {period}", period=record.purchase_period))
    valuation_day = (
        tr("Wycena na {day}", day=date_label(record.valuation_date))
        if record.valuation_date is not None
        else tr("Brak daty wyceny")
    )
    st.caption(" · ".join([*date_notes, valuation_day]))
    _show_property_amounts(record, property_results(record), reporting)
    _show_property_market(record)


def show_retirement(
    details: AssetDetails, reporting: ReportingCurrency = ReportingCurrency()
) -> None:
    """
    Show separately reported components of ZUS and PPK account values.

    :param details: Saved details for the selected date.
    :param reporting: The reporting currency and rate for this valuation.
    """
    records = details.retirement
    if records is not None:
        zus_total, ppk_total = retirement_totals(records)
        show_valuation_metrics(
            [(tr("ZUS łącznie"), zus_total), (tr("PPK łącznie"), ppk_total)], reporting
        )
        show_later_ppk_dates(records, details.as_of)
    st.subheader("ZUS")
    pension = records.zus if records is not None else None
    if pension is None:
        st.info(tr("Brak zapisu ZUS w tej wycenie."))
    else:
        st.caption(tr("Zapis emerytalny. Kwoty nie są dostępne do wypłaty jak oszczędności."))
        if pension.observation_date:
            st.caption(tr("Stan na {day}", day=date_label(pension.observation_date)))
        _show_amounts(
            [
                (tr("Konto główne"), pension.main_account_pln),
                (tr("Subkonto"), pension.subaccount_pln),
                (tr("Kapitał początkowy"), pension.initial_capital_pln),
                (tr("ZUS łącznie"), pension.total),
            ],
            reporting,
        )
    st.subheader("PPK")
    ppk = records.ppk_accounts if records is not None else None
    if ppk is None:
        st.info(tr("Brak danych PPK w tej wycenie."))
    elif not ppk:
        st.info(tr("W tej wycenie zapisano brak kont PPK."))
    else:
        st.caption(tr("Środki emerytalne z zasadami wypłaty właściwymi dla PPK."))
        value_column = reporting.label("Wartość w {currency}")
        gain_column = reporting.label("Wynik finansowy w {currency}")
        st.dataframe(
            financial_table(
                [
                    {
                        tr("Konto"): row.name or row.id or "PPK",
                        value_column: reporting.convert(row.market_value_pln),
                        gain_column: reporting.convert(row.gain_pln),
                        tr("Stan na"): row.observation_date,
                    }
                    for row in ppk
                ],
                pln=(value_column, gain_column),
            ),
            column_config={
                value_column: st.column_config.NumberColumn(alignment="right"),
                gain_column: st.column_config.NumberColumn(
                    alignment="right", help=tr("Wynik podany przez instytucję PPK.")
                ),
                tr("Stan na"): st.column_config.DateColumn(format=table_date_format()),
            },
            hide_index=True,
            width="stretch",
        )
