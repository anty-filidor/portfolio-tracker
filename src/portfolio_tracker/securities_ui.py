"""Render the securities import and account-specific holdings views."""

from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import streamlit as st

from portfolio_tracker.formatting import date_label, decimal_text, pln_text
from portfolio_tracker.securities import (
    Holding,
    SecuritiesSnapshot,
    preview_securities_seed,
    purchases_for,
)
from portfolio_tracker.securities_storage import (
    list_securities_snapshots,
    read_securities_snapshot,
    save_securities_snapshot,
)
from portfolio_tracker.seed import SeedAccount, SeedImportError
from portfolio_tracker.storage import SnapshotConflict


def _wrapper_label(wrapper: str | None) -> str:
    """Show the account wrapper in Polish."""
    return {"ordinary": "Zwykłe", "none": "Bez osłony", None: "Brak oznaczenia"}.get(
        wrapper, wrapper or "Brak oznaczenia"
    )


def _position_rows(
    holdings: list[Holding], accounts: dict[str, SeedAccount]
) -> list[dict[str, str]]:
    """Prepare date-specific positions for the selection table."""
    return [
        {
            "Instrument": row.instrument_name,
            "ISIN": row.isin,
            "Typ": "Akcje" if row.instrument_type == "stock" else row.instrument_type,
            "Konto": accounts[row.account_id].name,
            "Osłona": _wrapper_label(accounts[row.account_id].wrapper),
            "Jednostki": decimal_text(row.quantity),
            "Wartość": decimal_text(row.market_value),
            "Waluta wyceny": row.currency,
            "Koszt nabycia": decimal_text(row.cost_basis),
            "Średnia cena zakupu": decimal_text(row.mean_purchase_price),
            "Waluta kosztu": row.cost_currency or row.currency,
            "Podstawa kosztu": row.cost_basis_quality or "—",
            "Wynik niezrealizowany": decimal_text(row.gain),
            "Wartość w PLN": pln_text(row.value_pln),
        }
        for row in holdings
    ]


def _sum_complete(values: list[Decimal | None]) -> Decimal | None:
    """Sum only when all component amounts are known."""
    known = [value for value in values if value is not None]
    return sum(known, Decimal(0)) if len(known) == len(values) else None


def _show_grouped(holdings: list[Holding]) -> None:
    """Combine visible account positions by instrument without using purchase quantities."""
    grouped: dict[str, list[Holding]] = defaultdict(list)
    for holding in holdings:
        grouped[holding.isin].append(holding)
    st.dataframe(
        [
            {
                "Instrument": rows[0].instrument_name,
                "ISIN": isin,
                "Konta": len(rows),
                "Jednostki": decimal_text(_sum_complete([row.quantity for row in rows])),
                "Wartość w PLN": pln_text(_sum_complete([row.value_pln for row in rows])),
            }
            for isin, rows in sorted(grouped.items())
        ],
        hide_index=True,
        width="stretch",
    )


def _show_purchases(snapshot: SecuritiesSnapshot, holding: Holding, account: SeedAccount) -> None:
    """Show available purchase evidence and the selected holding's cost provenance."""
    st.subheader("Historia zakupów")
    st.text(f"{holding.instrument_name} · {account.name}")
    if holding.cost_basis_quality:
        st.text(holding.cost_basis_quality)
    if holding.cost_basis is not None and holding.cost_currency not in (None, holding.currency):
        if holding.gain is None:
            st.caption("Brak udokumentowanego kursu do przeliczenia kosztu na walutę wyceny.")
        else:
            st.caption(f"Koszt przeliczono według kursów wyceny z {date_label(snapshot.as_of)}.")
    purchases = purchases_for(snapshot, holding)
    if not purchases:
        st.info("Brak potwierdzonych zakupów tej pozycji w zaimportowanych operacjach.")
        return
    st.caption("Daty rozliczeń z wyciągów. Historia może być niepełna.")
    st.dataframe(
        [
            {
                "Data rozliczenia": date_label(purchase.settled_on),
                "Jednostki": decimal_text(purchase.quantity),
                "Cena jednostkowa": decimal_text(purchase.unit_price),
                "Waluta": purchase.currency,
                "Prowizja": (
                    f"{decimal_text(purchase.fee)} {purchase.fee_currency}"
                    if purchase.fee is not None
                    else "—"
                ),
                "Źródło": f"{purchase.source_file} · wiersz {purchase.source_row}",
            }
            for purchase in purchases
        ],
        hide_index=True,
        width="stretch",
    )


def browse_securities(path: Path) -> None:
    """
    Show stored holdings and let the owner inspect purchases for an account position.

    :param path: Path to the local database.
    """
    st.title("Papiery wartościowe")
    dates = list_securities_snapshots(path)
    if not dates:
        st.info("Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON.")
        return
    as_of = st.selectbox("Data wyceny", dates, format_func=date_label)
    snapshot = read_securities_snapshot(path, as_of) if as_of is not None else None
    if snapshot is None or not snapshot.holdings:
        st.info("Brak pozycji w tej wycenie.")
        return

    accounts = {account.id: account for account in snapshot.accounts}
    wrappers = {_wrapper_label(accounts[row.account_id].wrapper) for row in snapshot.holdings}
    wrapper = st.selectbox("Osłona konta", ["Wszystkie", *sorted(wrappers)])
    holdings = [
        row
        for row in snapshot.holdings
        if wrapper == "Wszystkie" or _wrapper_label(accounts[row.account_id].wrapper) == wrapper
    ]
    layout = st.radio(
        "Grupowanie",
        ["Pozycje według konta", "Według instrumentu"],
        horizontal=True,
        key="securities-grouping",
    )
    if layout == "Według instrumentu":
        _show_grouped(holdings)
        return

    st.caption("Wybierz wiersz, aby zobaczyć zakupy na danym koncie.")
    event = st.dataframe(
        _position_rows(holdings, accounts),
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key=f"holdings-{snapshot.as_of.isoformat()}-{wrapper}",
    )
    if event.selection.rows:
        holding = holdings[event.selection.rows[0]]
        _show_purchases(snapshot, holding, accounts[holding.account_id])


def import_securities(path: Path) -> None:
    """
    Preview the uploaded securities section and save it upon confirmation.

    :param path: Path to the local database.
    """
    st.subheader("Import papierów wartościowych")
    uploaded = st.file_uploader("Plik wyceny JSON", type="json")
    if uploaded is None:
        return
    try:
        preview = preview_securities_seed(uploaded.getvalue())
    except SeedImportError as error:
        st.error("Sprawdź dane w pliku.")
        st.text(str(error))
        return

    st.markdown(f"**Podgląd wyceny na {date_label(preview.as_of)}**")
    st.caption(f"Pozycje: {len(preview.holdings)} · Wiersze źródłowe: {len(preview.operations)}")
    if preview.holdings:
        accounts = {account.id: account for account in preview.accounts}
        st.dataframe(
            _position_rows(list(preview.holdings), accounts), hide_index=True, width="stretch"
        )
    if not st.button("Zapisz wycenę papierów wartościowych", type="primary"):
        return
    try:
        saved = save_securities_snapshot(path, preview)
    except SnapshotConflict as error:
        st.error(str(error))
        return
    if saved:
        st.success("Wycena zapisana. Otwórz widok Papiery wartościowe.")
    else:
        st.info("Ta wycena jest już zapisana.")
