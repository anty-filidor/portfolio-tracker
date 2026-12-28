"""Render local import previews, explicit corrections and JSON backups."""

from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import streamlit as st

from portfolio_tracker.formatting import date_label, pln_text
from portfolio_tracker.overview_ui import show_category_totals
from portfolio_tracker.portfolio import (
    PortfolioSnapshot,
    export_backup,
    export_seed,
    list_portfolios,
    preview_backup,
    preview_portfolio,
    read_portfolio,
    restore_backup,
    save_portfolio,
)
from portfolio_tracker.seed import SeedImportError
from portfolio_tracker.storage import SnapshotConflict
from portfolio_tracker.valuation import brokerage_result, portfolio_totals


def _show_checks(snapshot: PortfolioSnapshot) -> None:
    """Show concise exceptions when supplied control totals disagree."""
    if snapshot.details is None:
        return
    reference = snapshot.details.reconciliation_reference
    totals = portfolio_totals(snapshot)
    result = brokerage_result(snapshot)
    checks = (
        ("Obligacje", totals.bonds.amount, "bonds_total_pln"),
        ("Papiery wartościowe", totals.securities.amount, "brokerage_securities_pln"),
        ("Majątek netto", totals.net_worth.amount, "private_net_worth_known_excluding_zus_ppk_pln"),
        (
            "Wynik maklerski",
            result.gain if result is not None else None,
            "brokerage_gain_vs_cash_pln",
        ),
    )
    mismatched = []
    checked = 0
    for label, amount, key in checks:
        baseline = reference.get(key)
        if baseline is not None and amount is not None:
            checked += 1
            if abs(amount - baseline) > Decimal("0.02"):
                mismatched.append(label)
    if mismatched:
        st.warning("Sprawdź różnice względem sum odniesienia: " + ", ".join(mismatched) + ".")
    elif checked:
        st.caption("Dostępne sumy kontrolne są zgodne z zestawieniem w granicy 0,02 PLN.")


def import_portfolio(path: Path) -> None:
    """
    Preview an entire snapshot and require explicit confirmation to save or correct it.

    :param path: Path to the local database.
    """
    file = st.file_uploader("Plik wyceny JSON", type="json")
    if file is None:
        st.session_state.pop("portfolio-import-review", None)
        return

    content = file.getvalue()
    try:
        snapshot = preview_portfolio(content)
    except SeedImportError as error:
        st.error("Sprawdź dane w pliku.")
        st.text(str(error))
        return

    key = sha256(content).hexdigest()
    record = st.session_state.get("portfolio-import-review")
    if record is None or record[0] != key:
        record = key, read_portfolio(path, snapshot.as_of)
        st.session_state["portfolio-import-review"] = record
    previous: PortfolioSnapshot | None = record[1]
    correction = previous is not None and previous.conflicts_with(snapshot)

    st.subheader(f"Podgląd wyceny na {date_label(snapshot.as_of)}")
    totals = portfolio_totals(snapshot)
    show_category_totals(totals)
    _show_checks(snapshot)
    if correction and previous is not None:
        previous_totals = portfolio_totals(previous)
        st.warning("Odnaleziono różnice w zapisanej wycenie. Poprzednia wersja trafi do archiwum.")
        st.caption(
            f"Majątek netto (PLN) · zapisano {pln_text(previous_totals.net_worth.amount)} · "
            f"w podglądzie {pln_text(totals.net_worth.amount)}"
        )
        confirmed = st.checkbox("Potwierdzam korektę tej daty", key=f"correction-{key}")
        if not st.button("Zapisz korektę", type="primary", disabled=not confirmed):
            return
    elif not st.button("Zapisz wycenę portfela", type="primary"):
        return
    try:
        saved = save_portfolio(path, snapshot, replace=previous if correction else None)
    except SnapshotConflict as error:
        st.session_state.pop("portfolio-import-review", None)
        st.error(str(error))
        return
    st.session_state["portfolio-import-review"] = key, snapshot
    if saved:
        st.success("Wycena zapisana. Otwórz Podsumowanie portfela.")
    else:
        st.info("Ta wycena jest już zapisana.")


def manage_backups(path: Path) -> None:
    """
    Export local backups, offer an editable valuation and restore confirmed exports.

    :param path: Path to the local database.
    """
    st.title("Kopie zapasowe i korekty")
    snapshots = list_portfolios(path)
    if snapshots:
        st.download_button(
            "Pobierz kopię wszystkich wycen",
            export_backup(path),
            file_name="portfolio-backup.json",
            mime="application/json",
        )
        editable = {
            snapshot.as_of: snapshot
            for snapshot in snapshots
            if snapshot.cash and snapshot.securities and snapshot.details
        }
        day = st.selectbox("Data pliku do korekty", list(editable), format_func=date_label)
        if day is not None:
            st.download_button(
                "Pobierz edytowalną wycenę",
                export_seed(editable[day]),
                file_name=f"portfolio-{day.isoformat()}.json",
                mime="application/json",
            )
            st.caption("Uzupełnij dane w JSON i wczytaj plik w widoku Import wyceny.")

    st.subheader("Odtwórz kopię zapasową")
    uploaded = st.file_uploader("Kopia zapasowa JSON", type="json")
    if uploaded is None:
        return
    try:
        backup = preview_backup(uploaded.getvalue())
    except SeedImportError as error:
        st.error(str(error))
        return
    st.dataframe(
        [{"Data wyceny": date_label(row.as_of)} for row in backup.snapshots],
        hide_index=True,
        width="stretch",
    )
    if st.button("Odtwórz wyceny z kopii", type="primary"):
        try:
            count = restore_backup(path, backup)
        except SnapshotConflict as error:
            st.error(str(error))
            return
        st.success(f"Liczba dodanych lub uzupełnionych wycen: {count}.")
