import json
import sqlite3
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from portfolio_tracker.cash import CashImportError, preview_cash_seed
from portfolio_tracker.storage import (
    SnapshotConflict,
    list_cash_snapshots,
    read_cash_snapshot,
    save_cash_snapshot,
)


@pytest.fixture
def seed() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "as_of": "2025-02-20",
        "default_currency": "PLN",
        "source_workbook": "synthetic.xlsx",
        "fx_rates_pln_per_unit": {"PLN": "1", "USD": "3.91234567"},
        "accounts": [
            {"id": "synthetic-broker", "name": "Broker testowy", "category": "brokerage"},
        ],
        "cash_balances": [
            {
                "account_id": "synthetic-broker",
                "currency": "PLN",
                "amount": None,
                "source": "synthetic-statement.pdf",
            },
            {
                "account_id": "synthetic-broker",
                "currency": "USD",
                "amount": "12.014",
                "estimate": True,
                "source": "synthetic-statement.pdf",
            },
        ],
    }


def test_preview_preserves_amounts_rates_and_unknowns(seed: dict[str, Any]) -> None:
    snapshot = preview_cash_seed(json.dumps(seed).encode())
    pln, usd = snapshot.positions
    assert snapshot.as_of == date(2025, 2, 20)
    assert pln.amount is None and pln.value_pln is None and pln.estimate is None
    assert usd.amount == Decimal("12.014")
    assert usd.fx_to_pln == Decimal("3.91234567")
    assert usd.value_pln == Decimal("47.00292087938")
    assert usd.estimate is True


def test_preview_accepts_exact_json_decimals_and_missing_rates(seed: dict[str, Any]) -> None:
    del seed["fx_rates_pln_per_unit"]["USD"]
    content = json.dumps(seed).replace('"12.014"', "12.0140000000000000000001").encode()
    usd = preview_cash_seed(content).positions[1]
    assert usd.amount == Decimal("12.0140000000000000000001")
    assert usd.value_pln is None


@pytest.mark.parametrize("invalid_date", ["2025-02-30", "20250220", 1_740_000_000])
def test_preview_rejects_noncanonical_dates(seed: dict[str, Any], invalid_date: object) -> None:
    seed["as_of"] = invalid_date
    with pytest.raises(CashImportError, match="as_of"):
        preview_cash_seed(json.dumps(seed).encode())


def test_preview_rejects_repeated_balances(seed: dict[str, Any]) -> None:
    seed["cash_balances"].append(seed["cash_balances"][0])
    with pytest.raises(CashImportError, match="kilka sald"):
        preview_cash_seed(json.dumps(seed).encode())


def test_commit_is_idempotent_and_protects_the_date(seed: dict[str, Any], tmp_path: Path) -> None:
    path = tmp_path / "private" / "portfolio.sqlite3"
    assert list_cash_snapshots(path) == []
    assert not path.exists()

    original = preview_cash_seed(json.dumps(seed).encode())
    assert save_cash_snapshot(path, original)
    assert read_cash_snapshot(path, original.as_of) == original

    seed["cash_balances"].reverse()
    assert not save_cash_snapshot(path, preview_cash_seed(json.dumps(seed).encode()))
    seed["cash_balances"][0]["amount"] = "12.015"
    changed = preview_cash_seed(json.dumps(seed).encode())
    with pytest.raises(SnapshotConflict):
        save_cash_snapshot(path, changed)
    assert read_cash_snapshot(path, original.as_of) == original

    seed["as_of"] = "2025-03-20"
    later = preview_cash_seed(json.dumps(seed).encode())
    assert save_cash_snapshot(path, later)
    assert list_cash_snapshots(path) == [later.as_of, original.as_of]


def test_failed_write_rolls_back_the_snapshot(seed: dict[str, Any], tmp_path: Path) -> None:
    path = tmp_path / "portfolio.sqlite3"
    snapshot = preview_cash_seed(json.dumps(seed).encode())
    duplicate = replace(snapshot, positions=snapshot.positions + snapshot.positions)

    with pytest.raises(sqlite3.IntegrityError):
        save_cash_snapshot(path, duplicate)

    assert list_cash_snapshots(path) == []
    assert save_cash_snapshot(path, snapshot)
