import json
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from portfolio_tracker.cash import preview_cash_seed
from portfolio_tracker.securities import Holding, preview_securities_seed, purchases_for
from portfolio_tracker.seed import SeedImportError
from portfolio_tracker.storage.securities import (
    list_securities_snapshots,
    read_securities_snapshot,
    save_securities_snapshot,
)
from portfolio_tracker.storage.snapshots import (
    SnapshotConflict,
    read_cash_snapshot,
    save_cash_snapshot,
)


@pytest.mark.parametrize(
    ("kind", "name", "exposure", "expected"),
    [
        ("ETF", "Example MSCI World ETF", "equity", "developed_markets"),
        ("ETF", "Example MSCI EM ETF", "equity", "emerging_markets"),
        ("ETF", "Example FTSE All-World ETF", None, "global_equities"),
        ("ETF", "Example MSCI World AI ETF", "equity", "technology"),
        ("ETF", "Example Emerging Markets Bond ETF", None, "bond"),
        ("ETF", "Example MSCI World ETF", "technology", "technology"),
        ("ETF", "Example Unlabelled ETF", None, None),
        ("ETC", "Example Gold ETC", "gold", "gold"),
        ("stock", "Example Technology Company", "equity", None),
        ("stock", "Example Technology Company", "technology", "technology"),
        ("stock", "Example Automotive Company", "25102010", "automotive"),
        ("stock", "Example Mining Company", "151040", "metals_mining"),
        ("stock", "Example Technology Company", "Information Technology", "technology"),
        ("ETF", "Example Global Automobiles ETF", "equity", "automotive"),
    ],
)
def test_exposure_category(
    securities_seed: dict[str, Any],
    kind: str,
    name: str,
    exposure: str | None,
    expected: str | None,
) -> None:
    holding = Holding.model_validate(
        dict(
            securities_seed["exchange_positions"][0],
            instrument_type=kind,
            instrument_name=name,
            exposure=exposure,
        )
    )

    assert holding.exposure_category == expected
    assert holding.model_dump()["exposure"] == exposure


def test_purchases_use_explicit_settlements_and_keep_account_identity(
    securities_seed: dict[str, Any],
) -> None:
    operations = securities_seed["broker_operations"]
    first = operations[0]
    operations.extend(
        [
            dict(first, source_row=3),
            dict(first, source_file="synthetic-overlap.csv"),
            dict(first, source_row=4, title="Rozliczenie transakcji SPRZEDAŻY:"),
            dict(first, source_row=5, details="Incomplete synthetic evidence"),
            dict(first, source_row=6, account_id="synthetic-ikze"),
        ]
    )
    securities_seed["accounts"].append(
        dict(securities_seed["accounts"][0], id="synthetic-ikze", wrapper="IKZE")
    )

    snapshot = preview_securities_seed(json.dumps(securities_seed).encode())
    holding = snapshot.holdings[0]
    purchases = purchases_for(snapshot, holding)
    assert holding.gain == Decimal("7.48")
    assert holding.cost_basis == Decimal("48.02")
    assert holding.quantity == Decimal(4)
    assert [purchase.quantity for purchase in purchases] == [Decimal(2), Decimal(2)]
    assert [purchase.unit_price for purchase in purchases] == [Decimal("12.005")] * 2
    assert len(snapshot.operations) == 6


def test_gain_requires_same_reported_currency(securities_seed: dict[str, Any]) -> None:
    securities_seed["exchange_positions"][0]["cost_currency"] = "EUR"
    snapshot = preview_securities_seed(json.dumps(securities_seed).encode())
    assert snapshot.holdings[0].gain is None
    assert snapshot.holdings[0].gain_pln is None
    assert snapshot.holdings[0].cost_basis == Decimal("48.02")


def test_documented_valuation_fx_and_fee_round_trip(
    securities_seed: dict[str, Any],
    tmp_path: Path,
) -> None:
    securities_seed["fx_rates_pln_per_unit"].update(USD="4", EUR="5")
    securities_seed["exchange_positions"][0]["cost_currency"] = "EUR"
    operations = securities_seed["broker_operations"]
    operations.append(
        dict(operations[0], source_file="synthetic-with-fees.csv", fee="0.25", fee_currency="USD")
    )
    snapshot = preview_securities_seed(json.dumps(securities_seed).encode())
    path = tmp_path / "portfolio.sqlite3"
    assert save_securities_snapshot(path, snapshot)
    stored = read_securities_snapshot(path, snapshot.as_of)
    assert stored is not None
    assert stored.holdings[0].gain == Decimal("-4.525")
    assert stored.holdings[0].cost_pln == Decimal("240.10")
    assert stored.holdings[0].gain_pln == Decimal("-18.10")
    purchases = purchases_for(stored, stored.holdings[0])
    assert len(purchases) == 1
    assert purchases[0].fee == Decimal("0.25")
    assert purchases[0].fee_currency == "USD"


def test_conflicting_source_row_is_rejected(securities_seed: dict[str, Any]) -> None:
    operations = securities_seed["broker_operations"]
    operations.append(dict(operations[0], amount="-24.02"))
    with pytest.raises(SeedImportError, match="sprzeczne operacje"):
        preview_securities_seed(json.dumps(securities_seed).encode())


@pytest.mark.parametrize("cash_first", [True, False])
def test_cash_and_securities_share_a_date_in_either_order(
    securities_seed: dict[str, Any],
    tmp_path: Path,
    cash_first: bool,
) -> None:
    path = tmp_path / "portfolio.sqlite3"
    cash = preview_cash_seed(json.dumps(securities_seed).encode())
    document = dict(securities_seed, source_workbook="synthetic-securities.xlsx")
    securities = preview_securities_seed(json.dumps(document).encode())
    if cash_first:
        assert save_cash_snapshot(path, cash)
        assert list_securities_snapshots(path) == []
        assert save_securities_snapshot(path, securities)
    else:
        assert save_securities_snapshot(path, securities)
        assert save_cash_snapshot(path, cash)

    assert read_cash_snapshot(path, cash.as_of) == cash
    assert read_securities_snapshot(path, securities.as_of) == securities
    assert not save_cash_snapshot(path, cash)
    assert not save_securities_snapshot(path, securities)


def test_later_snapshot_reuses_operations_and_rolls_back_conflicts(
    securities_seed: dict[str, Any],
    tmp_path: Path,
) -> None:
    path = tmp_path / "portfolio.sqlite3"
    original = preview_securities_seed(json.dumps(securities_seed).encode())
    assert save_securities_snapshot(path, original)

    securities_seed["as_of"] = "2025-03-20"
    latest = preview_securities_seed(json.dumps(securities_seed).encode())
    assert save_securities_snapshot(path, latest)
    assert list_securities_snapshots(path) == [latest.as_of, original.as_of]
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM broker_operations").fetchone()[0] == 1

    securities_seed["as_of"] = "2025-04-20"
    securities_seed["broker_operations"][0]["amount"] = "-25"
    conflict = preview_securities_seed(json.dumps(securities_seed).encode())
    with pytest.raises(SnapshotConflict, match="inną operację"):
        save_securities_snapshot(path, conflict)
    assert list_securities_snapshots(path) == [latest.as_of, original.as_of]
    assert read_securities_snapshot(path, original.as_of) == original


def test_existing_security_mark_cannot_be_replaced(
    securities_seed: dict[str, Any],
    tmp_path: Path,
) -> None:
    path = tmp_path / "portfolio.sqlite3"
    original = preview_securities_seed(json.dumps(securities_seed).encode())
    assert save_securities_snapshot(path, original)
    securities_seed["exchange_positions"][0]["market_value"] = "56"
    changed = preview_securities_seed(json.dumps(securities_seed).encode())
    with pytest.raises(SnapshotConflict):
        save_securities_snapshot(path, changed)
    assert read_securities_snapshot(path, original.as_of) == original
