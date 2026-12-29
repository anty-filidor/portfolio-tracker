"""Render holdings, account details and securities imports."""

from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import streamlit as st
from streamlit.elements.lib.column_types import ColumnConfig

from portfolio_tracker.formatting import date_label, decimal_text, pln_text, wrapper_label
from portfolio_tracker.i18n import diagnostic_text, is_english, tr, widget_label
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

_GAIN_HELP = (
    "Różnica między wartością posiadanych pozycji a kosztem ich nabycia, "
    "w PLN według kursów z dnia wyceny."
)


def _kind_label(kind: str) -> str:
    return tr("Akcje") if kind == "stock" else tr(kind)


def _exposure_label(row: Holding) -> str:
    exposure = row.exposure_category
    if exposure is None:
        return "—"
    return tr(
        {
            "bond": "Obligacje",
            "equity": "Akcje",
            "gold": "Kruszce · złoto",
            "silver": "Kruszce · srebro",
            "precious_metals": "Kruszce",
            "developed_markets": "Rynki rozwinięte",
            "emerging_markets": "Rynki wschodzące",
            "global_equities": "Akcje globalne",
            "us_equities": "Akcje USA",
            "technology": "Technologia",
        }.get(exposure, exposure)
    )


def _account_label(account: SeedAccount) -> str:
    return (
        f"{account.name} · {tr(wrapper_label(account.wrapper))}"
        if account.wrapper
        else account.name
    )


def _number(amount: Decimal | None) -> float | None:
    # Float conversion is limited to sortable browser cells. All calculations use Decimal.
    return float(amount) if amount is not None else None


def _money(amount: Decimal | None, currency: str, *, exact: bool = False) -> str:
    if amount is None:
        return "—"
    text = pln_text(amount) if currency == "PLN" and not exact else decimal_text(amount)
    return f"{text} {currency}"


def _sum_complete(values: list[Decimal | None]) -> Decimal | None:
    known = [value for value in values if value is not None]
    return sum(known, Decimal(0)) if len(known) == len(values) else None


def _groups(holdings: list[Holding], grouped: bool) -> list[tuple[Holding, ...]]:
    if grouped:
        by_isin: dict[str, list[Holding]] = defaultdict(list)
        for row in holdings:
            by_isin[row.isin].append(row)
        groups = [tuple(rows) for rows in by_isin.values()]
    else:
        groups = [(row,) for row in holdings]
    return sorted(
        groups,
        key=lambda rows: (
            all(row.value_pln is None for row in rows),
            -sum((row.value_pln or Decimal(0)) for row in rows),
            rows[0].instrument_name.casefold(),
            rows[0].account_id,
            rows[0].isin,
        ),
    )


def _position_rows(
    groups: list[tuple[Holding, ...]],
    accounts: dict[str, SeedAccount],
    *,
    grouped: bool,
) -> list[dict[str, str | int | float | None]]:
    values = [row.value_pln for group in groups for row in group]
    total = (
        None if any(value is not None and value < 0 for value in values) else _sum_complete(values)
    )
    rows = []
    for group in groups:
        first = group[0]
        value = _sum_complete([row.value_pln for row in group])
        share = value / total if value is not None and total is not None and total > 0 else None
        rows.append(
            {
                "Instrument": first.instrument_name,
                tr("Typ"): _kind_label(first.instrument_type),
                tr("Ekspozycja"): _exposure_label(first),
                tr("Konta") if grouped else tr("Konto"): (
                    len(group) if grouped else _account_label(accounts[first.account_id])
                ),
                tr("Jednostki"): _number(_sum_complete([row.quantity for row in group])),
                tr("Wartość w PLN"): _number(value),
                tr("Wynik niezrealizowany w PLN"): _number(
                    _sum_complete([row.gain_pln for row in group])
                ),
                tr("Udział"): _number(share),
            }
        )
    return rows


def _position_columns(*, grouped: bool) -> dict[str, ColumnConfig]:
    columns = {
        "Instrument": st.column_config.TextColumn(pinned=True, width=176),
        tr("Typ"): st.column_config.TextColumn(width=66),
        tr("Ekspozycja"): st.column_config.TextColumn(width=140),
        tr("Jednostki"): st.column_config.NumberColumn(format="plain", width="small"),
        tr("Wartość w PLN"): st.column_config.NumberColumn(format="%,.2f", width=108),
        tr("Wynik niezrealizowany w PLN"): st.column_config.NumberColumn(
            label=tr("Wynik w PLN"),
            format="%+,.2f",
            help=tr(_GAIN_HELP),
            width=110,
        ),
        tr("Udział"): st.column_config.ProgressColumn(
            format="percent", min_value=0, max_value=1, width=105
        ),
    }
    if grouped:
        columns[tr("Konta")] = st.column_config.NumberColumn(format="%d", width="small")
    else:
        columns[tr("Konto")] = st.column_config.TextColumn(width=145)
    return columns


def _show_summary(holdings: list[Holding]) -> None:
    values = [row.value_pln for row in holdings if row.value_pln is not None]
    gains = [row.gain_pln for row in holdings if row.gain_pln is not None]
    value, gain, count = st.columns(3)
    value.metric(
        tr("Wartość w PLN") if len(values) == len(holdings) else tr("Znana wartość w PLN"),
        _money(sum(values, Decimal(0)) if values else None, "PLN"),
        border=True,
    )
    gain.metric(
        tr("Wynik niezrealizowany")
        if len(gains) == len(holdings)
        else tr("Znany wynik niezrealizowany"),
        _money(sum(gains, Decimal(0)) if gains else None, "PLN"),
        help=tr(_GAIN_HELP),
        border=True,
    )
    count.metric(tr("Instrumenty"), len({row.isin for row in holdings}), border=True)


def _show_purchases(snapshot: SecuritiesSnapshot, holding: Holding) -> None:
    """Show confirmed purchase settlements for the selected account."""
    st.subheader(tr("Historia zakupów"))
    purchases = purchases_for(snapshot, holding)
    if not purchases:
        st.info(tr("Brak potwierdzonych zakupów tej pozycji w zaimportowanych operacjach."))
        return
    st.caption(tr("Daty rozliczeń z wyciągów. Historia może być niepełna."))
    has_fees = any(purchase.fee is not None for purchase in purchases)
    rows = []
    for purchase in reversed(purchases):
        row = {
            tr("Data rozliczenia"): purchase.settled_on,
            tr("Jednostki"): _number(purchase.quantity),
            tr("Cena jednostkowa"): _number(purchase.unit_price),
            tr("Waluta"): purchase.currency,
        }
        if has_fees:
            row[tr("Prowizja")] = (
                _money(purchase.fee, purchase.fee_currency, exact=True)
                if purchase.fee_currency
                else "—"
            )
        rows.append(row)
    st.dataframe(
        rows,
        column_config={
            tr("Data rozliczenia"): st.column_config.DateColumn(
                format="YYYY-MM-DD" if is_english() else "DD.MM.YYYY"
            ),
            tr("Jednostki"): st.column_config.NumberColumn(format="plain"),
            tr("Cena jednostkowa"): st.column_config.NumberColumn(format="plain"),
            tr("Prowizja"): st.column_config.Column(alignment="right"),
        },
        hide_index=True,
        width="stretch",
    )


def _show_details(
    snapshot: SecuritiesSnapshot,
    group: tuple[Holding, ...],
    accounts: dict[str, SeedAccount],
) -> None:
    """Inspect one account, including when the selected row aggregates an instrument."""
    first = group[0]
    with st.container(border=True):
        st.subheader(tr("Szczegóły pozycji"))
        st.text(f"{first.instrument_name} · {first.isin}")
        if len(group) > 1:
            account_labels = {
                row.account_id: _account_label(accounts[row.account_id]) for row in group
            }
            account_id = st.selectbox(
                tr("Konto pozycji"),
                list(account_labels),
                format_func=account_labels.__getitem__,
                key=f"security-detail-{snapshot.as_of}-{first.isin}",
                filter_mode=None,
            )
            holding = next((row for row in group if row.account_id == account_id), first)
        else:
            holding = first
            st.text(_account_label(accounts[holding.account_id]))

        cost_currency = holding.cost_currency or holding.currency
        market, cost, unit = st.columns(3)
        market.metric(tr("Wartość w walucie"), _money(holding.market_value, holding.currency))
        cost.metric(tr("Koszt nabycia"), _money(holding.cost_basis, cost_currency))
        unit.metric(
            tr("Średnia cena zakupu"),
            _money(holding.mean_purchase_price, cost_currency, exact=True),
        )
        if holding.cost_basis_quality:
            st.text(holding.cost_basis_quality)
        if holding.cost_basis is not None and holding.cost_pln is None:
            st.caption(tr("Brak kursu z dnia wyceny do przeliczenia kosztu nabycia na PLN."))
        _show_purchases(snapshot, holding)


def browse_securities(path: Path) -> None:
    """
    Browse a dated portfolio and inspect documented purchases in either grouping.

    :param path: Path to the local database.
    """
    st.title(tr("Papiery wartościowe"))
    dates = list_securities_snapshots(path)
    if not dates:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON."))
        return

    date_col, account_col, kind_col, search_col = st.columns([1, 1, 1, 1.6])
    as_of = date_col.selectbox(
        tr("Data wyceny"),
        dates,
        format_func=widget_label(date_label),
        key="securities-date",
        filter_mode=None,
    )
    snapshot = read_securities_snapshot(path, as_of) if as_of is not None else None
    if snapshot is None or not snapshot.holdings:
        st.info(tr("Brak pozycji w tej wycenie."))
        return

    accounts = {account.id: account for account in snapshot.accounts}
    wrappers = {wrapper_label(accounts[row.account_id].wrapper) for row in snapshot.holdings}
    wrapper = account_col.selectbox(
        tr("Typ konta"),
        ["Wszystkie", *sorted(wrappers)],
        format_func=widget_label(tr),
        key="securities-wrapper",
        filter_mode=None,
    )
    kinds = {row.instrument_type for row in snapshot.holdings}
    kind = kind_col.selectbox(
        tr("Typ"),
        ["Wszystkie", *sorted(kinds)],
        format_func=widget_label(_kind_label),
        key="securities-kind",
        filter_mode=None,
    )
    query = (
        search_col.text_input(
            tr("Szukaj pozycji"), placeholder=tr("Nazwa, ISIN lub konto"), key="securities-search"
        )
        .strip()
        .casefold()
    )
    holdings = [
        row
        for row in snapshot.holdings
        if (wrapper == "Wszystkie" or wrapper_label(accounts[row.account_id].wrapper) == wrapper)
        and (kind == "Wszystkie" or row.instrument_type == kind)
        and (
            not query
            or query
            in f"{row.instrument_name} {row.isin} {accounts[row.account_id].name}".casefold()
        )
    ]
    if not holdings:
        st.info(tr("Żadna pozycja nie pasuje do filtrów."))
        return

    _show_summary(holdings)
    layout = st.segmented_control(
        tr("Grupowanie"),
        ["Pozycje według konta", "Według instrumentu"],
        default="Pozycje według konta",
        required=True,
        format_func=widget_label(tr),
        key="securities-grouping",
    )
    grouped = layout == "Według instrumentu"
    groups = _groups(holdings, grouped)
    key = f"holdings-{snapshot.as_of.isoformat()}-{wrapper}"
    if grouped or kind != "Wszystkie" or query:
        key += f"|{layout}|{kind}|{query}"

    st.caption(tr("Wybierz wiersz, aby otworzyć szczegóły i historię zakupów."))
    event = st.dataframe(
        _position_rows(groups, accounts, grouped=grouped),
        column_config=_position_columns(grouped=grouped),
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key=key,
    )
    selected = event.selection.rows[0] if event.selection.rows else 0
    if 0 <= selected < len(groups):
        _show_details(snapshot, groups[selected], accounts)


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
            [
                {
                    "Instrument": row.instrument_name,
                    "ISIN": row.isin,
                    tr("Typ"): _kind_label(row.instrument_type),
                    tr("Ekspozycja"): _exposure_label(row),
                    tr("Konto"): _account_label(accounts[row.account_id]),
                    tr("Jednostki"): _number(row.quantity),
                    tr("Wartość"): _money(row.market_value, row.currency, exact=True),
                    tr("Koszt nabycia"): _money(
                        row.cost_basis, row.cost_currency or row.currency, exact=True
                    ),
                    tr("Średnia cena zakupu"): _money(
                        row.mean_purchase_price, row.cost_currency or row.currency, exact=True
                    ),
                    tr("Podstawa kosztu"): row.cost_basis_quality,
                    tr("Wynik niezrealizowany"): _money(row.gain, row.currency, exact=True),
                    tr("Wartość w PLN"): _number(row.value_pln),
                }
                for row in preview.holdings
            ],
            column_config={
                tr("Jednostki"): st.column_config.NumberColumn(format="plain"),
                tr("Wartość w PLN"): st.column_config.NumberColumn(format="%,.2f"),
                **{
                    tr(label): st.column_config.Column(alignment="right")
                    for label in (
                        "Wartość",
                        "Koszt nabycia",
                        "Średnia cena zakupu",
                        "Wynik niezrealizowany",
                    )
                },
            },
            hide_index=True,
            width="stretch",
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
