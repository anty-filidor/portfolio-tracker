"""Render holdings, account details and securities imports."""

from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import streamlit as st
from pydantic import ValidationError
from streamlit.elements.lib.column_types import ColumnConfig

from portfolio_tracker.config import CONFIG
from portfolio_tracker.portfolio import PortfolioSnapshot
from portfolio_tracker.securities import (
    Holding,
    SecuritiesSnapshot,
    exposures_by_isin,
    preview_securities_seed,
    purchases_for,
    read_stock_sectors,
)
from portfolio_tracker.seed import SeedAccount, SeedImportError
from portfolio_tracker.storage.securities import save_securities_snapshot
from portfolio_tracker.storage.snapshots import SnapshotConflict
from portfolio_tracker.ui.formatting import (
    date_label,
    decimal_text,
    exposure_label,
    financial_table,
    pln_text,
    table_date_format,
    wrapper_label,
)
from portfolio_tracker.ui.i18n import diagnostic_text, tr, widget_label
from portfolio_tracker.ui.reporting import ReportingCurrency
from portfolio_tracker.ui.securities_breakdown import show_securities_breakdown

_GAIN_HELP = (
    "Różnica między wartością posiadanych pozycji a kosztem ich nabycia, "
    "w {currency} według kursów z dnia wyceny."
)


def _kind_label(kind: str) -> str:
    return tr("Akcje") if kind == "stock" else tr(kind)


def _exposures(path: Path, snapshot: SecuritiesSnapshot) -> dict[str, str | None]:
    name = CONFIG.securities.stock_sectors_filename
    try:
        stock_sectors = read_stock_sectors(path.with_name(name))
    except (OSError, ValidationError):
        st.warning(tr("Sprawdź format lokalnego pliku {name}.", name=name))
        stock_sectors = {}
    return exposures_by_isin(snapshot.holdings, stock_sectors)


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
    exposures: dict[str, str | None],
    reporting: ReportingCurrency,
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
                tr("Ekspozycja"): exposure_label(exposures[first.isin]),
                tr("Konta") if grouped else tr("Konto"): (
                    len(group) if grouped else _account_label(accounts[first.account_id])
                ),
                tr("Jednostki"): _number(_sum_complete([row.quantity for row in group])),
                reporting.label("Wartość w {currency}"): _number(reporting.convert(value)),
                reporting.label("Wynik niezrealizowany w {currency}"): _number(
                    reporting.convert(_sum_complete([row.gain_pln for row in group]))
                ),
                tr("Udział"): _number(share),
            }
        )
    return rows


def _position_columns(reporting: ReportingCurrency, *, grouped: bool) -> dict[str, ColumnConfig]:
    table = CONFIG.display.securities_table
    digits = CONFIG.display.money_fraction_digits
    columns = {
        "Instrument": st.column_config.TextColumn(pinned=True, width=table.instrument_width_px),
        tr("Typ"): st.column_config.TextColumn(width=table.type_width_px),
        tr("Ekspozycja"): st.column_config.TextColumn(width=table.exposure_width_px),
        tr("Jednostki"): st.column_config.NumberColumn(format="plain", width="small"),
        reporting.label("Wartość w {currency}"): st.column_config.NumberColumn(
            format=f"%,.{digits}f", width=table.value_width_px
        ),
        reporting.label("Wynik niezrealizowany w {currency}"): st.column_config.NumberColumn(
            label=reporting.label("Wynik w {currency}"),
            format=f"%+,.{digits}f",
            help=reporting.label(_GAIN_HELP),
            width=table.gain_width_px,
        ),
        tr("Udział"): st.column_config.ProgressColumn(
            format="percent", min_value=0, max_value=1, width=table.share_width_px
        ),
    }
    if grouped:
        columns[tr("Konta")] = st.column_config.NumberColumn(format="%d", width="small")
    else:
        columns[tr("Konto")] = st.column_config.TextColumn(width=table.account_width_px)
    return columns


def _show_summary(holdings: list[Holding], reporting: ReportingCurrency) -> None:
    values = [row.value_pln for row in holdings if row.value_pln is not None]
    gains = [row.gain_pln for row in holdings if row.gain_pln is not None]
    value, gain, count = st.columns(3)
    value.metric(
        reporting.label(
            "Wartość w {currency}" if len(values) == len(holdings) else "Znana wartość w {currency}"
        ),
        reporting.money(sum(values, Decimal(0)) if values else None),
        border=True,
    )
    gain.metric(
        tr("Wynik niezrealizowany")
        if len(gains) == len(holdings)
        else tr("Znany wynik niezrealizowany"),
        reporting.money(sum(gains, Decimal(0)) if gains else None),
        help=reporting.label(_GAIN_HELP),
        border=True,
    )
    count.metric(tr("Instrumenty"), len({row.isin for row in holdings}), border=True)


def _show_purchases(snapshot: SecuritiesSnapshot, holding: Holding) -> None:
    """Show confirmed purchase settlements for the selected account."""
    st.subheader(tr("Historia zakupów"))
    purchases = list(reversed(purchases_for(snapshot, holding)))
    if not purchases:
        st.info(tr("Brak potwierdzonych zakupów tej pozycji w zaimportowanych operacjach."))
        return
    st.caption(tr("Daty rozliczeń z wyciągów. Historia może być niepełna."))
    has_fees = any(purchase.fee is not None for purchase in purchases)
    rows = []
    for purchase in purchases:
        row: dict[str, object] = {
            tr("Data rozliczenia"): purchase.settled_on,
            tr("Jednostki"): _number(purchase.quantity),
            tr("Cena jednostkowa"): _number(purchase.unit_price),
            tr("Waluta"): purchase.currency,
        }
        if has_fees:
            row[tr("Prowizja")] = purchase.fee
        rows.append(row)
    st.dataframe(
        financial_table(
            rows,
            currencies={tr("Prowizja"): [purchase.fee_currency for purchase in purchases]}
            if has_fees
            else None,
        ),
        column_config={
            tr("Data rozliczenia"): st.column_config.DateColumn(format=table_date_format()),
            tr("Jednostki"): st.column_config.NumberColumn(format="plain"),
            tr("Cena jednostkowa"): st.column_config.NumberColumn(format="plain"),
            tr("Prowizja"): st.column_config.NumberColumn(alignment="right"),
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


def browse_securities(
    path: Path, portfolio: PortfolioSnapshot | None, reporting: ReportingCurrency
) -> None:
    """
    Browse a dated portfolio and inspect documented purchases in either grouping.

    :param path: Path to the local database.
    :param portfolio: The selected valuation, when saved.
    :param reporting: The reporting currency and rate for this valuation.
    """
    st.title(tr("Papiery wartościowe"))
    if portfolio is None:
        st.info(tr("Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON."))
        return
    snapshot = portfolio.securities
    if snapshot is None:
        st.info(tr("Brak danych z tej kategorii dla wybranej daty."))
        return
    if not snapshot.holdings:
        st.info(tr("Brak pozycji w tej wycenie."))
        return

    account_col, kind_col, search_col = st.columns([1, 1, 1.6])
    accounts = {account.id: account for account in snapshot.accounts}
    exposures = _exposures(path, snapshot)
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

    _show_summary(holdings, reporting)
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
        _position_rows(groups, accounts, exposures, reporting, grouped=grouped),
        column_config=_position_columns(reporting, grouped=grouped),
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key=key,
    )
    selected = event.selection.rows[0] if event.selection.rows else 0
    if 0 <= selected < len(groups):
        _show_details(snapshot, groups[selected], accounts)
    show_securities_breakdown(holdings, exposures, reporting)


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
        exposures = _exposures(path, preview)
        quote_currencies = [row.currency for row in preview.holdings]
        cost_currencies = [row.cost_currency or row.currency for row in preview.holdings]
        amount_currencies = {
            tr("Wartość"): quote_currencies,
            tr("Koszt nabycia"): cost_currencies,
            tr("Średnia cena zakupu"): cost_currencies,
            tr("Wynik niezrealizowany"): quote_currencies,
        }
        st.dataframe(
            financial_table(
                [
                    {
                        "Instrument": row.instrument_name,
                        "ISIN": row.isin,
                        tr("Typ"): _kind_label(row.instrument_type),
                        tr("Ekspozycja"): exposure_label(exposures[row.isin]),
                        tr("Konto"): _account_label(accounts[row.account_id]),
                        tr("Jednostki"): _number(row.quantity),
                        tr("Wartość"): row.market_value,
                        tr("Koszt nabycia"): row.cost_basis,
                        tr("Średnia cena zakupu"): row.mean_purchase_price,
                        tr("Podstawa kosztu"): row.cost_basis_quality,
                        tr("Wynik niezrealizowany"): row.gain,
                        tr("Wartość w PLN"): row.value_pln,
                    }
                    for row in preview.holdings
                ],
                pln=(tr("Wartość w PLN"),),
                currencies=amount_currencies,
            ),
            column_config={
                tr("Jednostki"): st.column_config.NumberColumn(format="plain"),
                tr("Wartość w PLN"): st.column_config.NumberColumn(alignment="right"),
                **{
                    name: st.column_config.NumberColumn(alignment="right")
                    for name in amount_currencies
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
