"""Render retail bonds, property and retirement valuations."""

import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import streamlit as st

from portfolio_tracker.assets import AssetDetails, RetailBond
from portfolio_tracker.formatting import date_label, financial_table, pln_text, table_date_format
from portfolio_tracker.i18n import tr, widget_label
from portfolio_tracker.portfolio import PortfolioSnapshot, list_portfolios
from portfolio_tracker.valuation import (
    bond_maturities_by_quarter,
    bond_pln,
    bond_values_by_type,
    portfolio_totals,
    property_results,
)


def browse_asset(path: Path, title: str, display: Callable[[AssetDetails], None]) -> None:
    """
    Select a dated valuation and display its requested asset category.

    :param path: Path to the local database.
    :param title: The category title and widget identity.
    :param display: The function for the category's saved details.
    """
    st.title(tr(title))
    snapshots = {snapshot.as_of: snapshot for snapshot in list_portfolios(path)}
    if not snapshots:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny."))
        return
    day = st.selectbox(
        tr("Data wyceny"),
        list(snapshots),
        format_func=widget_label(date_label),
        key=f"date-{title}",
        filter_mode=None,
    )
    if day is None or snapshots[day].details is None:
        st.info(tr("Brak danych z tej kategorii dla wybranej daty."))
        return
    details = snapshots[day].details
    if details is not None:
        display(details)
    if title == "Emerytura":
        _show_ikze(snapshots[day])


def show_bonds(details: AssetDetails) -> None:
    """
    Show government bond holdings, nominal surplus and redemption dates.

    :param details: Saved details for the selected date.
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
    _show_bond_summary(selected, details)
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
                    tr("Waluta"): row.currency,
                    tr("Nominał"): row.nominal_total,
                    tr("Wartość"): row.market_value,
                    tr("Nadwyżka ponad nominał"): row.surplus,
                }
                for row in selected
            ],
            decimals=amount_columns,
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
            "scheme": "tableau10",
        },
    }
    _show_bond_values(selected, details, color)
    _show_bond_maturities(selected, color)


def _show_bond_summary(lots: list[RetailBond], details: AssetDetails) -> None:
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
            f"{pln_text(sum(known, Decimal(0)))} PLN" if known else "—",
            border=True,
        )


def _bond_type_label(series_type: str | None) -> str:
    return series_type if series_type is not None else tr("Nieznany typ")


def _show_bond_values(
    lots: list[RetailBond], details: AssetDetails, color: dict[str, object]
) -> None:
    st.subheader(tr("Wartość obligacji według typu"))
    values, missing = bond_values_by_type(lots, details)
    positive = {_bond_type_label(key): value for key, value in values.items() if value > 0}
    if not positive:
        st.info(tr("Brak wycenionych obligacji dla wybranego rachunku."))
        return
    if missing:
        st.warning(tr("Wykres obejmuje tylko pozycje z dostępną wyceną w PLN."))

    labels = {key: f"{key} · {pln_text(value)} PLN" for key, value in positive.items()}
    st.vega_lite_chart(
        [
            {"type": key, "value": float(value), "pln": pln_text(value)}
            for key, value in sorted(positive.items())
        ],
        spec={
            "height": 235,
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
                    {"field": "pln", "title": tr("Wartość w PLN")},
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
            "height": 240,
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


def _pln_rows(rows: list[tuple[str, Decimal | None]]) -> None:
    st.dataframe(
        financial_table(
            [{tr("Pozycja"): label, "PLN": value} for label, value in rows], pln=("PLN",)
        ),
        column_config={"PLN": st.column_config.NumberColumn(alignment="right")},
        hide_index=True,
        width="stretch",
    )


def show_property(details: AssetDetails) -> None:
    """
    Show acquisition, financing costs and a dated property estimate.

    :param details: Saved details for the selected date.
    """
    properties = details.properties_reported
    if properties is None:
        st.info(tr("Brak danych o nieruchomościach w tej wycenie."))
        return
    if not properties:
        st.info(tr("W tej wycenie zapisano brak nieruchomości."))
        return
    labels = {
        row.id: ", ".join(part for part in (row.city, row.district) if part) or row.id
        for row in properties
    }
    by_id = {row.id: row for row in properties}
    selected = st.selectbox(
        tr("Nieruchomość"),
        list(by_id),
        format_func=labels.__getitem__,
        key="property-record",
        filter_mode=None,
    )
    if selected is None:
        return
    record = by_id[selected]
    purchase_day = (
        date_label(record.purchase_date) if record.purchase_date else record.purchase_period
    )
    overview = [
        {
            tr("Okres zakupu"): purchase_day or "—",
            tr("Powierzchnia (m²)"): record.area_m2,
            tr("Miejsca postojowe"): record.parking_garage_spaces,
            tr("Parking w cenie"): {True: tr("Tak"), False: tr("Nie"), None: "—"}[
                record.parking_included_in_purchase_price
            ],
            tr("Data wyceny"): record.valuation_date,
            tr("Szacunek"): tr("Tak") if record.approximate else tr("Nie"),
        }
    ]
    st.dataframe(
        financial_table(overview, decimals=(tr("Powierzchnia (m²)"),)),
        column_config={tr("Data wyceny"): st.column_config.DateColumn(format=table_date_format())},
        hide_index=True,
        width="stretch",
    )
    equity, acquisition_gain, all_cost_gain = property_results(record)
    _pln_rows(
        [
            (tr("Wartość rynkowa"), record.estimated_market_value_pln),
            (tr("Saldo kredytu"), record.mortgage_debt_pln),
            (tr("Wartość netto"), equity),
            (tr("Cena zakupu"), record.purchase_price_pln),
            (tr("Wykończenie i nakłady"), record.fit_out_pln),
            (tr("Ubezpieczenie kredytu"), record.loan_insurance_pln),
            (tr("Zapłacone odsetki"), record.loan_interest_paid_pln),
            (tr("Udokumentowany koszt łączny"), record.documented_total_cost_pln),
            (tr("Wzrost względem ceny zakupu"), acquisition_gain),
            (tr("Wzrost względem wszystkich kosztów"), all_cost_gain),
        ]
    )
    if record.valuation_basis:
        with st.expander(tr("Podstawa wyceny")):
            fields = {
                "method": tr("Metoda"),
                "source": tr("Źródło"),
                "transactions": tr("Liczba transakcji"),
                "radius_m": tr("Promień (m)"),
                "market": tr("Rynek"),
                "period_start": tr("Początek okresu"),
                "period_end": tr("Koniec okresu"),
            }
            st.dataframe(
                [
                    {tr("Parametr"): label, tr("Wartość"): str(record.valuation_basis[key])}
                    for key, label in fields.items()
                    if record.valuation_basis.get(key) is not None
                ],
                hide_index=True,
                width="stretch",
            )


def show_retirement(details: AssetDetails) -> None:
    """
    Show separately reported components of ZUS and PPK account values.

    :param details: Saved details for the selected date.
    """
    st.subheader("ZUS")
    records = details.retirement
    pension = records.zus if records is not None else None
    if pension is None:
        st.info(tr("Brak zapisu ZUS w tej wycenie."))
    else:
        st.caption(tr("Zapis emerytalny. Kwoty nie są dostępne do wypłaty jak oszczędności."))
        if pension.observation_date:
            st.caption(tr("Stan na {day}", day=date_label(pension.observation_date)))
        _pln_rows(
            [
                (tr("Konto główne"), pension.main_account_pln),
                (tr("Subkonto"), pension.subaccount_pln),
                (tr("Kapitał początkowy"), pension.initial_capital_pln),
                (tr("ZUS łącznie"), pension.total),
            ]
        )
    st.subheader("PPK")
    ppk = records.ppk_accounts if records is not None else None
    if ppk is None:
        st.info(tr("Brak danych PPK w tej wycenie."))
    elif not ppk:
        st.info(tr("W tej wycenie zapisano brak kont PPK."))
    else:
        st.caption(tr("Środki emerytalne z zasadami wypłaty właściwymi dla PPK."))
        st.dataframe(
            financial_table(
                [
                    {
                        tr("Konto"): row.name or row.id or "PPK",
                        "PLN": row.market_value_pln,
                        tr("Stan na"): row.observation_date,
                        "Status": row.status or "—",
                    }
                    for row in ppk
                ],
                pln=("PLN",),
            ),
            column_config={
                "PLN": st.column_config.NumberColumn(alignment="right"),
                tr("Stan na"): st.column_config.DateColumn(format=table_date_format()),
            },
            hide_index=True,
            width="stretch",
        )


def _show_ikze(snapshot: PortfolioSnapshot) -> None:
    total = portfolio_totals(snapshot).ikze
    st.subheader("IKZE")
    st.caption(tr("Gotówka i papiery wartościowe na kontach przeznaczonych na emeryturę."))
    st.metric(
        tr("Znana wartość IKZE") if total.partial else tr("Wartość IKZE"),
        pln_text(total.amount) + " PLN",
    )
