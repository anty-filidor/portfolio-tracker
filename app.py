"""Run the local portfolio dashboard."""

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

import streamlit as st

from portfolio_tracker.cash import CashImportError, CashSnapshot, preview_cash_seed
from portfolio_tracker.storage import (
    SnapshotConflict,
    list_cash_snapshots,
    read_cash_snapshot,
    save_cash_snapshot,
)

_DATABASE = Path("private/portfolio.sqlite3")


def _date_label(day: date) -> str:
    """Format the valuation date for the Polish interface."""
    return day.strftime("%d.%m.%Y")


def _decimal_text(amount: Decimal | None) -> str:
    """Show exact decimal text or a marker for missing values."""
    return "—" if amount is None else format(amount, "f").replace(".", ",")


def _pln_text(amount: Decimal | None) -> str:
    """Display a PLN value to two decimal places."""
    if amount is None:
        return "—"
    return f"{amount:,.2f}".translate(str.maketrans(",.", "\u202f,"))


def _show_cash(snapshot: CashSnapshot) -> None:
    """Show balances and their PLN values for a saved or proposed date."""
    positions = snapshot.positions
    fx_values = [position.value_pln for position in positions]
    known_values = [amount for amount in fx_values if amount is not None]
    missing_count = len(positions) - len(known_values)
    if known_values:
        label = "Znana wartość gotówki" if missing_count else "Wartość gotówki"
        st.metric(label, f"{_pln_text(sum(known_values, Decimal(0)))} PLN")
    if missing_count:
        st.warning(f"Liczba pozycji bez wyceny w PLN: {missing_count}.")
    if any(position.estimate is True for position in positions):
        st.caption("Zestawienie zawiera wartości szacunkowe.")

    st.dataframe(
        [
            {
                "Konto": position.account_name,
                "Typ konta": position.wrapper or "—",
                "Waluta": position.currency,
                "Saldo": _decimal_text(position.amount),
                "Kurs do PLN": _decimal_text(position.fx_to_pln),
                "Wartość w PLN": _pln_text(value),
                "Szacunek": {True: "Tak", False: "Nie", None: "—"}[position.estimate],
                "Źródło": position.source,
            }
            for position, value in zip(positions, fx_values, strict=True)
        ],
        hide_index=True,
        width="stretch",
    )


def _browse_cash() -> None:
    """Display a saved snapshot, or guide the user to the first import."""
    st.title("Gotówka")
    dates = list_cash_snapshots(_DATABASE)
    if not dates:
        st.info("Brak zapisanych wycen. Otwórz Import gotówki i wybierz plik JSON.")
        return

    as_of = st.selectbox("Data wyceny", dates, format_func=_date_label)
    if as_of is None:
        return
    snapshot = read_cash_snapshot(_DATABASE, as_of)
    if snapshot is not None:
        _show_cash(snapshot)


def _import_cash() -> None:
    """Preview the cash section and save it only on an explicit click."""
    st.title("Import gotówki")
    uploaded = st.file_uploader("Plik wyceny JSON", type="json")
    if uploaded is None:
        return
    try:
        preview = preview_cash_seed(uploaded.getvalue())
    except CashImportError as error:
        st.error("Sprawdź dane w pliku.")
        st.text(str(error))
        return

    st.subheader(f"Podgląd wyceny na {_date_label(preview.as_of)}")
    _show_cash(preview)
    if not st.button("Zapisz wycenę gotówki", type="primary"):
        return
    try:
        saved = save_cash_snapshot(_DATABASE, preview)
    except SnapshotConflict as error:
        st.error(str(error))
        return
    if saved:
        st.success("Wycena zapisana. Możesz ją otworzyć w widoku Gotówka.")
    else:
        st.info("Ta wycena jest już zapisana.")


def main() -> None:
    """Render the local portfolio dashboard."""
    st.set_page_config(page_title="Portfel", layout="wide")
    st.sidebar.title("Portfel")
    view = st.sidebar.radio("Widok", ["Gotówka", "Import gotówki"], label_visibility="collapsed")
    try:
        if view == "Import gotówki":
            _import_cash()
        else:
            _browse_cash()
    except (OSError, sqlite3.Error):
        st.error("Nie udało się otworzyć lub zapisać lokalnej bazy danych.")


if __name__ == "__main__":
    main()
