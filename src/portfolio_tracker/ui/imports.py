"""Render local import previews, explicit corrections and JSON backups."""

from hashlib import sha256
from pathlib import Path

import streamlit as st

from portfolio_tracker.config import CONFIG
from portfolio_tracker.portfolio import PortfolioSnapshot, export_seed, preview_portfolio
from portfolio_tracker.seed import SeedImportError
from portfolio_tracker.storage.portfolio import (
    export_backup,
    list_portfolios,
    preview_backup,
    read_portfolio,
    restore_backup,
    save_portfolio,
)
from portfolio_tracker.storage.snapshots import SnapshotConflict
from portfolio_tracker.ui.formatting import date_label, decimal_text, pln_text, table_date_format
from portfolio_tracker.ui.i18n import diagnostic_text, tr, widget_label
from portfolio_tracker.ui.valuation import show_valuation_table
from portfolio_tracker.valuation import PortfolioTotals, brokerage_result, portfolio_totals


def _show_checks(snapshot: PortfolioSnapshot, totals: PortfolioTotals) -> None:
    """Show concise exceptions when supplied control totals disagree."""
    if snapshot.details is None:
        return
    reference = snapshot.details.reconciliation_reference
    result = brokerage_result(snapshot)
    checks = (
        (tr("Obligacje"), totals.bonds.amount, "bonds_total_pln"),
        (tr("Papiery wartościowe"), totals.securities.amount, "brokerage_securities_pln"),
        (
            tr("Majątek netto"),
            totals.net_worth.amount,
            "private_net_worth_known_excluding_zus_ppk_pln",
        ),
        (
            tr("Wynik maklerski"),
            result.gain if result is not None else None,
            "brokerage_gain_vs_cash_pln",
        ),
    )
    mismatched = []
    checked = 0
    tolerance = CONFIG.reconciliation.import_tolerance_pln
    for label, amount, key in checks:
        baseline = reference.get(key)
        if baseline is not None and amount is not None:
            checked += 1
            if abs(amount - baseline) > tolerance:
                mismatched.append(label)
    if mismatched:
        st.warning(
            tr("Sprawdź różnice względem sum odniesienia: {items}.", items=", ".join(mismatched))
        )
    elif checked:
        st.caption(
            tr(
                "Dostępne sumy kontrolne są zgodne z zestawieniem w granicy {tolerance} PLN.",
                tolerance=decimal_text(tolerance),
            )
        )


def import_portfolio(path: Path) -> None:
    """
    Preview an entire snapshot and require explicit confirmation to save or correct it.

    :param path: Path to the local database.
    """
    file = st.file_uploader(tr("Plik wyceny JSON"), type="json", key="portfolio-upload")
    if file is None:
        st.session_state.pop("portfolio-import-review", None)
        return

    content = file.getvalue()
    try:
        snapshot = preview_portfolio(content)
    except SeedImportError as error:
        st.error(tr("Sprawdź dane w pliku."))
        st.text(diagnostic_text(error))
        return

    key = sha256(content).hexdigest()
    record = st.session_state.get("portfolio-import-review")
    if record is None or record[0] != key:
        record = key, read_portfolio(path, snapshot.as_of)
        st.session_state["portfolio-import-review"] = record
    previous: PortfolioSnapshot | None = record[1]
    correction = previous is not None and previous.conflicts_with(snapshot)

    st.subheader(tr("Podgląd wyceny na {day}", day=date_label(snapshot.as_of)))
    totals = portfolio_totals(snapshot)
    rows = [
        (tr("Gotówka"), totals.cash),
        (tr("Obligacje detaliczne"), totals.bonds),
        (tr("Papiery wartościowe"), totals.securities),
        (tr("Nieruchomości (wartość rynkowa)"), totals.property_market),
    ]
    if totals.physical_metals is not None:
        rows.append((tr("Kruszce fizyczne"), totals.physical_metals))
    rows.append((tr("Emerytura (PPK)"), totals.ppk))
    show_valuation_table(rows)
    _show_checks(snapshot, totals)
    if correction and previous is not None:
        previous_totals = portfolio_totals(previous)
        st.warning(
            tr("Odnaleziono różnice w zapisanej wycenie. Poprzednia wersja trafi do archiwum.")
        )
        st.caption(
            tr(
                "Majątek netto (PLN) · zapisano {saved} · w podglądzie {preview}",
                saved=pln_text(previous_totals.net_worth.amount),
                preview=pln_text(totals.net_worth.amount),
            )
        )
        confirmed = st.checkbox(tr("Potwierdzam korektę tej daty"), key=f"correction-{key}")
        if not st.button(tr("Zapisz korektę"), type="primary", disabled=not confirmed):
            return
    elif not st.button(tr("Zapisz wycenę portfela"), type="primary"):
        return
    try:
        saved = save_portfolio(path, snapshot, replace=previous if correction else None)
    except SnapshotConflict as error:
        st.session_state.pop("portfolio-import-review", None)
        st.error(diagnostic_text(error))
        return
    st.session_state["portfolio-import-review"] = key, snapshot
    if saved:
        st.success(tr("Wycena zapisana. Otwórz Podsumowanie portfela."))
    else:
        st.info(tr("Ta wycena jest już zapisana."))


def manage_backups(path: Path) -> None:
    """
    Export local backups, offer an editable valuation and restore confirmed exports.

    :param path: Path to the local database.
    """
    st.title(tr("Kopie zapasowe i korekty"))
    snapshots = list_portfolios(path)
    if snapshots:
        st.download_button(
            tr("Pobierz kopię wszystkich wycen"),
            export_backup(path),
            file_name="portfolio-backup.json",
            mime="application/json",
        )
        editable = {
            snapshot.as_of: snapshot
            for snapshot in snapshots
            if snapshot.cash and snapshot.securities and snapshot.details
        }
        day = st.selectbox(
            tr("Data pliku do korekty"),
            list(editable),
            format_func=widget_label(date_label),
            key="correction-date",
            filter_mode=None,
        )
        if day is not None:
            st.download_button(
                tr("Pobierz edytowalną wycenę"),
                export_seed(editable[day]),
                file_name=f"portfolio-{day.isoformat()}.json",
                mime="application/json",
            )
            st.caption(tr("Uzupełnij dane w JSON i wczytaj plik w widoku Import wyceny."))

    st.subheader(tr("Odtwórz kopię zapasową"))
    uploaded = st.file_uploader(tr("Kopia zapasowa JSON"), type="json", key="backup-upload")
    if uploaded is None:
        return
    try:
        backup = preview_backup(uploaded.getvalue())
    except SeedImportError as error:
        st.error(diagnostic_text(error))
        return
    st.dataframe(
        [{tr("Data wyceny"): row.as_of} for row in backup.snapshots],
        column_config={tr("Data wyceny"): st.column_config.DateColumn(format=table_date_format())},
        hide_index=True,
        width="stretch",
    )
    if st.button(tr("Odtwórz wyceny z kopii"), type="primary"):
        try:
            count = restore_backup(path, backup)
        except SnapshotConflict as error:
            st.error(diagnostic_text(error))
            return
        st.success(tr("Liczba dodanych lub uzupełnionych wycen: {count}.", count=count))
