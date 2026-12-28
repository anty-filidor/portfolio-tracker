"""Render the securities import and account-specific holdings views."""

from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import streamlit as st

from portfolio_tracker.formatting import date_label, decimal_text, pln_text, wrapper_label
from portfolio_tracker.i18n import diagnostic_text, tr, widget_label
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


def _position_rows(
    holdings: list[Holding], accounts: dict[str, SeedAccount]
) -> list[dict[str, str]]:
    """Prepare date-specific positions for the selection table."""
    return [
        {
            "Instrument": row.instrument_name,
            "ISIN": row.isin,
            tr("Typ"): tr("Akcje") if row.instrument_type == "stock" else row.instrument_type,
            tr("Konto"): accounts[row.account_id].name,
            tr("Osłona"): tr(wrapper_label(accounts[row.account_id].wrapper)),
            tr("Jednostki"): decimal_text(row.quantity),
            tr("Wartość"): decimal_text(row.market_value),
            tr("Waluta wyceny"): row.currency,
            tr("Koszt nabycia"): decimal_text(row.cost_basis),
            tr("Średnia cena zakupu"): decimal_text(row.mean_purchase_price),
            tr("Waluta kosztu"): row.cost_currency or row.currency,
            tr("Podstawa kosztu"): row.cost_basis_quality or "—",
            tr("Wynik niezrealizowany"): decimal_text(row.gain),
            tr("Wartość w PLN"): pln_text(row.value_pln),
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
                tr("Konta"): len(rows),
                tr("Jednostki"): decimal_text(_sum_complete([row.quantity for row in rows])),
                tr("Wartość w PLN"): pln_text(_sum_complete([row.value_pln for row in rows])),
            }
            for isin, rows in sorted(grouped.items())
        ],
        hide_index=True,
        width="stretch",
    )


def _show_purchases(snapshot: SecuritiesSnapshot, holding: Holding, account: SeedAccount) -> None:
    """Show available purchase evidence and the selected holding's cost provenance."""
    st.subheader(tr("Historia zakupów"))
    st.text(f"{holding.instrument_name} · {account.name}")
    if holding.cost_basis_quality:
        st.text(holding.cost_basis_quality)
    if holding.cost_basis is not None and holding.cost_currency not in (None, holding.currency):
        if holding.gain is None:
            st.caption(tr("Brak udokumentowanego kursu do przeliczenia kosztu na walutę wyceny."))
        else:
            st.caption(
                tr(
                    "Koszt przeliczono według kursów wyceny z {day}.",
                    day=date_label(snapshot.as_of),
                )
            )
    purchases = purchases_for(snapshot, holding)
    if not purchases:
        st.info(tr("Brak potwierdzonych zakupów tej pozycji w zaimportowanych operacjach."))
        return
    st.caption(tr("Daty rozliczeń z wyciągów. Historia może być niepełna."))
    st.dataframe(
        [
            {
                tr("Data rozliczenia"): date_label(purchase.settled_on),
                tr("Jednostki"): decimal_text(purchase.quantity),
                tr("Cena jednostkowa"): decimal_text(purchase.unit_price),
                tr("Waluta"): purchase.currency,
                tr("Prowizja"): (
                    f"{decimal_text(purchase.fee)} {purchase.fee_currency}"
                    if purchase.fee is not None
                    else "—"
                ),
                tr("Źródło"): tr(
                    "{file} · wiersz {row}", file=purchase.source_file, row=purchase.source_row
                ),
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
    st.title(tr("Papiery wartościowe"))
    dates = list_securities_snapshots(path)
    if not dates:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON."))
        return
    as_of = st.selectbox(
        tr("Data wyceny"), dates, format_func=widget_label(date_label), key="securities-date"
    )
    snapshot = read_securities_snapshot(path, as_of) if as_of is not None else None
    if snapshot is None or not snapshot.holdings:
        st.info(tr("Brak pozycji w tej wycenie."))
        return

    accounts = {account.id: account for account in snapshot.accounts}
    wrappers = {wrapper_label(accounts[row.account_id].wrapper) for row in snapshot.holdings}
    wrapper = st.selectbox(
        tr("Osłona konta"),
        ["Wszystkie", *sorted(wrappers)],
        format_func=widget_label(tr),
        key="securities-wrapper",
    )
    holdings = [
        row
        for row in snapshot.holdings
        if wrapper == "Wszystkie" or wrapper_label(accounts[row.account_id].wrapper) == wrapper
    ]
    layout = st.radio(
        tr("Grupowanie"),
        ["Pozycje według konta", "Według instrumentu"],
        format_func=widget_label(tr),
        horizontal=True,
        key="securities-grouping",
    )
    if layout == "Według instrumentu":
        _show_grouped(holdings)
        return

    st.caption(tr("Wybierz wiersz, aby zobaczyć zakupy na danym koncie."))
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
    st.subheader(tr("Import papierów wartościowych"))
    uploaded = st.file_uploader(tr("Plik wyceny JSON"), type="json", key="securities-upload")
    if uploaded is None:
        return
    try:
        preview = preview_securities_seed(uploaded.getvalue())
    except SeedImportError as error:
        st.error(tr("Sprawdź dane w pliku."))
        st.text(diagnostic_text(error))
        return

    title = tr("Podgląd wyceny na {day}", day=date_label(preview.as_of))
    st.markdown(f"**{title}**")
    st.caption(
        tr(
            "Pozycje: {holdings} · Wiersze źródłowe: {operations}",
            holdings=len(preview.holdings),
            operations=len(preview.operations),
        )
    )
    if preview.holdings:
        accounts = {account.id: account for account in preview.accounts}
        st.dataframe(
            _position_rows(list(preview.holdings), accounts), hide_index=True, width="stretch"
        )
    if not st.button(tr("Zapisz wycenę papierów wartościowych"), type="primary"):
        return
    try:
        saved = save_securities_snapshot(path, preview)
    except SnapshotConflict as error:
        st.error(diagnostic_text(error))
        return
    if saved:
        st.success(tr("Wycena zapisana. Otwórz widok Papiery wartościowe."))
    else:
        st.info(tr("Ta wycena jest już zapisana."))
