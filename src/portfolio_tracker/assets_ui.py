"""Render retail bonds, property and retirement valuations."""

from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import streamlit as st

from portfolio_tracker.assets import AssetDetails
from portfolio_tracker.formatting import date_label, decimal_text, pln_text
from portfolio_tracker.portfolio import PortfolioSnapshot, list_portfolios
from portfolio_tracker.valuation import portfolio_totals, property_results


def browse_asset(path: Path, title: str, display: Callable[[AssetDetails], None]) -> None:
    """
    Select a dated valuation and display its requested asset category.

    :param path: Path to the local database.
    :param title: The category title and widget identity.
    :param display: The function for the category's saved details.
    """
    st.title(title)
    snapshots = {snapshot.as_of: snapshot for snapshot in list_portfolios(path)}
    if not snapshots:
        st.info("Brak zapisanych wycen. Otwórz Import wyceny.")
        return
    day = st.selectbox("Data wyceny", list(snapshots), format_func=date_label, key=f"date-{title}")
    if day is None or snapshots[day].details is None:
        st.info("Brak danych z tej kategorii dla wybranej daty.")
        return
    details = snapshots[day].details
    if details is not None:
        display(details)
    if title == "Emerytura":
        _show_ikze(snapshots[day])


def show_bonds(details: AssetDetails) -> None:
    """
    Show the current nominal surplus and evidence for government bond lots.

    :param details: Saved details for the selected date.
    """
    lots = details.retail_bond_lots
    if lots is None:
        st.info("Brak danych o obligacjach w tej wycenie.")
        return
    if not lots:
        st.info("W tej wycenie zapisano brak obligacji detalicznych.")
        return
    account_map = {account.id: account for account in details.accounts}
    labels = {
        row.account_id: "IKE" if account_map[row.account_id].wrapper == "IKE" else "Zwykłe"
        for row in lots
    }
    wrappers = st.selectbox("Rachunek", ["Wszystkie", *sorted(set(labels.values()))])
    selected = [
        row for row in lots if wrappers == "Wszystkie" or labels[row.account_id] == wrappers
    ]
    selected.sort(key=lambda row: (labels[row.account_id], row.series))
    st.caption("Nadwyżka ponad nominał przed podatkiem i opłatami. Dotyczy obecnych obligacji.")
    st.dataframe(
        [
            {
                "Rachunek": labels[row.account_id],
                "Seria": row.series,
                "Typ": row.bond_type or "—",
                "Partia": row.issue_lot or "—",
                "Jednostki": row.quantity,
                "Data zakupu": date_label(row.purchase_date or row.purchase_date_inferred)
                if row.purchase_date or row.purchase_date_inferred
                else "—",
                "Data wyprowadzona": "Tak"
                if row.purchase_date is None and row.purchase_date_inferred
                else "—",
                "Waluta": row.currency,
                "Nominał": decimal_text(row.nominal_total),
                "Koszt": decimal_text(row.acquisition_cost),
                "Wartość": decimal_text(row.market_value),
                "Nadwyżka ponad nominał": decimal_text(row.surplus),
            }
            for row in selected
        ],
        hide_index=True,
        width="stretch",
    )
    with st.expander("Terminy wykupu i źródła"):
        st.dataframe(
            [
                {
                    "Rachunek": account_map[row.account_id].name,
                    "Seria": row.series,
                    "Termin wykupu": date_label(row.maturity_date) if row.maturity_date else "—",
                    "Założenie kosztu": row.acquisition_cost_assumption or "—",
                    "Źródło": row.source,
                }
                for row in selected
            ],
            hide_index=True,
            width="stretch",
        )


def _pln_rows(rows: list[tuple[str, Decimal | None]]) -> None:
    st.dataframe(
        [{"Pozycja": label, "PLN": pln_text(value)} for label, value in rows],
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
        st.info("Brak danych o nieruchomościach w tej wycenie.")
        return
    if not properties:
        st.info("W tej wycenie zapisano brak nieruchomości.")
        return
    labels = {
        row.id: ", ".join(part for part in (row.city, row.district) if part) or row.id
        for row in properties
    }
    by_id = {row.id: row for row in properties}
    selected = st.selectbox("Nieruchomość", list(by_id), format_func=labels.__getitem__)
    if selected is None:
        return
    record = by_id[selected]
    purchase_day = (
        date_label(record.purchase_date) if record.purchase_date else record.purchase_period
    )
    overview = [
        {
            "Okres zakupu": purchase_day or "—",
            "Powierzchnia (m²)": decimal_text(record.area_m2),
            "Miejsca postojowe": record.parking_garage_spaces,
            "Parking w cenie": {True: "Tak", False: "Nie", None: "—"}[
                record.parking_included_in_purchase_price
            ],
            "Data wyceny": date_label(record.valuation_date) if record.valuation_date else "—",
            "Szacunek": "Tak" if record.approximate else "Nie",
        }
    ]
    st.dataframe(overview, hide_index=True, width="stretch")
    equity, acquisition_gain, all_cost_gain = property_results(record)
    _pln_rows(
        [
            ("Wartość rynkowa", record.estimated_market_value_pln),
            ("Saldo kredytu", record.mortgage_debt_pln),
            ("Wartość netto", equity),
            ("Cena zakupu", record.purchase_price_pln),
            ("Wykończenie i nakłady", record.fit_out_pln),
            ("Ubezpieczenie kredytu", record.loan_insurance_pln),
            ("Zapłacone odsetki", record.loan_interest_paid_pln),
            ("Udokumentowany koszt łączny", record.documented_total_cost_pln),
            ("Wzrost względem ceny zakupu", acquisition_gain),
            ("Wzrost względem wszystkich kosztów", all_cost_gain),
        ]
    )
    if record.valuation_basis:
        with st.expander("Podstawa wyceny"):
            fields = {
                "method": "Metoda",
                "source": "Źródło",
                "transactions": "Liczba transakcji",
                "radius_m": "Promień (m)",
                "market": "Rynek",
                "period_start": "Początek okresu",
                "period_end": "Koniec okresu",
            }
            st.dataframe(
                [
                    {"Parametr": label, "Wartość": str(record.valuation_basis[key])}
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
        st.info("Brak zapisu ZUS w tej wycenie.")
    else:
        st.caption("Zapis emerytalny. Kwoty nie są dostępne do wypłaty jak oszczędności.")
        if pension.observation_date:
            st.caption(f"Stan na {date_label(pension.observation_date)}")
        _pln_rows(
            [
                ("Konto główne", pension.main_account_pln),
                ("Subkonto", pension.subaccount_pln),
                ("Kapitał początkowy", pension.initial_capital_pln),
                ("ZUS łącznie", pension.total),
            ]
        )
    st.subheader("PPK")
    ppk = records.ppk_accounts if records is not None else None
    if ppk is None:
        st.info("Brak danych PPK w tej wycenie.")
    elif not ppk:
        st.info("W tej wycenie zapisano brak kont PPK.")
    else:
        st.caption("Środki emerytalne z zasadami wypłaty właściwymi dla PPK.")
        st.dataframe(
            [
                {
                    "Konto": row.name or row.id or "PPK",
                    "PLN": pln_text(row.market_value_pln),
                    "Stan na": date_label(row.observation_date) if row.observation_date else "—",
                    "Status": row.status or "—",
                }
                for row in ppk
            ],
            hide_index=True,
            width="stretch",
        )


def _show_ikze(snapshot: PortfolioSnapshot) -> None:
    total = portfolio_totals(snapshot).ikze
    st.subheader("IKZE")
    st.caption("Gotówka i papiery wartościowe na kontach przeznaczonych na emeryturę.")
    st.metric(
        "Znana wartość IKZE" if total.partial else "Wartość IKZE", pln_text(total.amount) + " PLN"
    )
