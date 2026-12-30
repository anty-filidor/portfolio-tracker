import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from portfolio_tracker.config import CONFIG, read_config
from portfolio_tracker.portfolio import export_seed, preview_portfolio
from portfolio_tracker.securities import purchases_for
from portfolio_tracker.seed import SeedImportError
from portfolio_tracker.storage.portfolio import (
    export_backup,
    list_portfolios,
    preview_backup,
    read_portfolio,
    restore_backup,
    save_portfolio,
)
from portfolio_tracker.storage.snapshots import SnapshotConflict, save_cash_snapshot
from portfolio_tracker.valuation import (
    bond_maturities_by_quarter,
    bond_values_by_type,
    brokerage_result,
    portfolio_totals,
    property_price_comparison,
    property_results,
)


def test_totals_separate_retirement_and_count_broker_cash_once(
    portfolio_seed: dict[str, Any],
) -> None:
    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())
    totals = portfolio_totals(snapshot)
    assert totals.cash.amount == Decimal(100)
    assert totals.securities.amount == Decimal(150)
    assert totals.bonds.amount == Decimal(210)
    assert totals.ikze.amount == Decimal(250)
    assert totals.investable.amount == Decimal(210)
    assert totals.property_equity.amount == Decimal(500)
    assert totals.net_worth.amount == Decimal(960)
    assert totals.net_worth.estimate
    assert not totals.net_worth.partial
    assert totals.zus.amount == Decimal(650)
    assert totals.ppk.amount == Decimal(70)
    assert snapshot.details is not None
    assert snapshot.details.single_property is not None
    property_result = property_results(snapshot.details.single_property)
    assert property_result.equity == Decimal(500)
    assert property_result.additional_costs == Decimal(80)
    assert property_result.total_cost == Decimal(480)
    assert property_result.gain == Decimal(120)
    assert property_result.gain_rate == Decimal("0.25")
    assert property_result.inflation_adjusted_gain is None
    result = brokerage_result(snapshot)
    assert result is not None
    assert result.gain == Decimal(60)


def test_property_uses_documented_aggregate_and_dated_cpi(
    portfolio_seed: dict[str, Any],
) -> None:
    record = portfolio_seed["property"]
    record["purchase_date"] = "2020-07-14"
    record["fit_out_and_financing_costs_pln"] = "80"
    for field in ("fit_out_pln", "loan_insurance_pln", "loan_interest_paid_pln"):
        record.pop(field)
    record["cpi"] = {
        "from_month": "2020-07",
        "to_month": "2025-02",
        "factor": "1.20",
        "source": "Synthetic monthly price index",
    }

    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())
    assert snapshot.details and snapshot.details.single_property
    result = property_results(snapshot.details.single_property)
    assert result.equity == Decimal(500)
    assert result.additional_costs == Decimal(80)
    assert result.total_cost == Decimal(480)
    assert result.gain == Decimal(120)
    assert result.gain_rate == Decimal("0.25")
    assert result.inflation_adjusted_gain == Decimal(24)
    assert preview_portfolio(export_seed(snapshot)) == snapshot

    record["cpi"]["to_month"] = "2025-01"
    with pytest.raises(SeedImportError, match="Końcowy miesiąc CPI"):
        preview_portfolio(json.dumps(portfolio_seed).encode())


@pytest.mark.parametrize("total_cost", ["0", None])
def test_property_gain_rate_requires_positive_documented_costs(
    portfolio_seed: dict[str, Any], total_cost: str | None
) -> None:
    portfolio_seed["property"].update(purchase_price_pln=None, documented_total_cost_pln=total_cost)
    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())
    assert snapshot.details and snapshot.details.single_property
    result = property_results(snapshot.details.single_property)
    assert result.gain_rate is None


@pytest.mark.parametrize(
    ("earlier", "later", "period_end", "change"),
    [
        ("500.50", "400.40", "2025-02-19", Decimal("-0.20")),
        ("0", "400", "2025-02-19", None),
        ("500", "NaN", "2025-02-19", None),
        ("500", "400", "2025-02-20", None),
    ],
)
def test_property_price_comparison_uses_dated_medians(
    portfolio_seed: dict[str, Any],
    earlier: str,
    later: str,
    period_end: str,
    change: Decimal | None,
) -> None:
    portfolio_seed["property"]["valuation_basis"] = {
        "first_median_pln": earlier,
        "last_median_pln": later,
        "period_start": "2022-01-01",
        "period_end": period_end,
    }
    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())
    assert snapshot.details and snapshot.details.single_property
    comparison = property_price_comparison(snapshot.details.single_property)
    if change is None:
        assert comparison is None
    else:
        assert comparison is not None
        assert comparison.change == change
        assert comparison.period_start == date(2022, 1, 1)
        assert comparison.period_end == date(2025, 2, 19)


def test_ppk_report_can_be_explicitly_attached_to_an_earlier_valuation(
    portfolio_seed: dict[str, Any],
) -> None:
    record = portfolio_seed["retirement"]["ppk"][0]
    record.update(observation_date="2025-02-21", gain_pln="2.50", source="Synthetic PPK report")
    with pytest.raises(SeedImportError, match="późniejszą od daty wyceny"):
        preview_portfolio(json.dumps(portfolio_seed).encode())

    record["include_later_observation"] = True
    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())
    assert snapshot.as_of == date(2025, 2, 20)
    assert preview_portfolio(export_seed(snapshot)) == snapshot
    assert portfolio_totals(snapshot).ppk.amount == Decimal(70)
    assert portfolio_totals(snapshot).net_worth.amount == Decimal(960)


def test_physical_metals_are_separate_and_survive_backup(
    portfolio_seed: dict[str, Any], tmp_path: Path
) -> None:
    portfolio_seed["physical_metals"] = [
        {
            "id": "test-bar",
            "metal": "gold",
            "kind": "bar",
            "weight_g": "2.5",
            "purchase_period": "2021",
            "purchase_price_pln": "300",
            "market_value_pln": "430.20",
            "valuation_date": "2025-02-20",
            "source": "synthetic.pdf",
        }
    ]
    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())
    totals = portfolio_totals(snapshot)
    assert totals.physical_metals is not None
    assert totals.physical_metals.amount == Decimal("430.20")
    assert totals.physical_metals.estimate
    assert totals.net_worth.amount == Decimal("1390.20")
    assert totals.investable.amount == Decimal("640.20")
    assert totals.cash_and_investments(include_ikze=True).amount == Decimal("890.20")
    assert totals.securities.amount == Decimal(150)

    path = tmp_path / "portfolio.sqlite3"
    assert save_portfolio(path, snapshot)
    assert read_portfolio(path, snapshot.as_of) == snapshot
    assert preview_portfolio(export_seed(snapshot)) == snapshot
    backup = preview_backup(export_backup(path))
    restored = tmp_path / "restored.sqlite3"
    assert restore_backup(restored, backup) == 1
    assert read_portfolio(restored, snapshot.as_of) == snapshot

    portfolio_seed["physical_metals"][0]["valuation_date"] = "2025-02-21"
    with pytest.raises(SeedImportError, match="późniejszą od daty wyceny"):
        preview_portfolio(json.dumps(portfolio_seed).encode())


def test_brokerage_benchmark_includes_cash_from_legacy_brokerage_accounts(
    portfolio_seed: dict[str, Any],
) -> None:
    portfolio_seed["accounts"][0]["category"] = "brokerage"
    result = brokerage_result(preview_portfolio(json.dumps(portfolio_seed).encode()))

    assert result is not None
    assert result.ending_value == Decimal(250)


def test_reconciliation_uses_the_json_tolerance(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    portfolio_seed["brokerage_cash_flow_complete"] = None
    portfolio_seed["reconciliation_reference"] = {
        "brokerage_external_deposits_pln": "200.03",
        "brokerage_external_withdrawals_pln": "10",
    }
    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())
    assert brokerage_result(snapshot) is None

    settings = CONFIG.model_dump(mode="json")
    settings["reconciliation"]["brokerage_cash_flow_tolerance_pln"] = "0.03"
    path = tmp_path / "config.json"
    path.write_text(json.dumps(settings), encoding="utf-8")
    monkeypatch.setattr("portfolio_tracker.valuation.CONFIG", read_config(path))
    result = brokerage_result(snapshot)
    assert result is not None
    assert result.gain == Decimal(60)

    settings["reconciliation"]["brokerage_cash_flow_tolerance_pln"] = "-0.03"
    path.write_text(json.dumps(settings), encoding="utf-8")
    with pytest.raises(ValueError, match="reconciliation.brokerage_cash_flow_tolerance_pln"):
        read_config(path)


def test_unknown_liability_and_unconfirmed_cash_flow_coverage(
    portfolio_seed: dict[str, Any],
) -> None:
    portfolio_seed["property"]["mortgage_debt_pln"] = None
    portfolio_seed["retirement"]["ppk"][0]["market_value_pln"] = None
    portfolio_seed["brokerage_cash_flow_complete"] = False
    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())
    totals = portfolio_totals(snapshot)
    assert totals.net_worth.amount == Decimal(460)
    assert totals.net_worth.partial
    assert totals.ppk.amount is None
    assert brokerage_result(snapshot) is None


def test_bond_chart_totals_group_types_and_calendar_quarters(
    portfolio_seed: dict[str, Any],
) -> None:
    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())
    details = snapshot.details
    assert details is not None and details.retail_bond_lots
    first = details.retail_bond_lots[0]
    same_series = first.model_copy(update={"quantity": 3, "market_value": Decimal(315)})
    another_type = first.model_copy(
        update={
            "series": "EDO0429",
            "quantity": 4,
            "market_value": Decimal(450),
            "maturity_date": date(2029, 4, 1),
        }
    )
    incomplete = first.model_copy(update={"market_value": None, "maturity_date": None})
    selected = [first, same_series, another_type, incomplete]
    values, value_missing = bond_values_by_type(selected, details)
    assert values == {"COI": Decimal(525), "EDO": Decimal(450)}
    assert value_missing
    quantities, maturity_missing = bond_maturities_by_quarter(selected)
    assert quantities == {(date(2029, 1, 1), "COI0129"): 5, (date(2029, 4, 1), "EDO0429"): 4}
    assert maturity_missing


def test_atomic_import_keeps_previous_cash_and_refuses_unconfirmed_correction(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
) -> None:
    original = preview_portfolio(json.dumps(portfolio_seed).encode())
    path = tmp_path / "portfolio.sqlite3"
    assert original.cash is not None
    assert save_cash_snapshot(path, original.cash)
    assert save_portfolio(path, original)
    assert not save_portfolio(path, original)

    portfolio_seed["property"]["estimated_market_value_pln"] = "610"
    changed = preview_portfolio(json.dumps(portfolio_seed).encode())
    with pytest.raises(SnapshotConflict):
        save_portfolio(path, changed)
    assert read_portfolio(path, original.as_of) == original

    assert save_portfolio(path, changed, replace=original)
    with pytest.raises(SnapshotConflict, match="podgląd ponownie"):
        save_portfolio(path, original, replace=original)
    assert read_portfolio(path, changed.as_of) == changed
    exported_seed = export_seed(changed)
    exported_document = json.loads(exported_seed)
    assert all("estimate" not in row for row in exported_document["cash_balances"])
    for row in exported_document["retail_bond_lots"]:
        assert (
            not {
                "bond_type",
                "issue_lot",
                "purchase_date_inferred",
                "acquisition_cost",
                "acquisition_cost_assumption",
            }
            & row.keys()
        )
        assert row["purchase_date"] == "2025-01-20"
    assert preview_portfolio(exported_seed) == changed
    legacy = exported_document["retail_bond_lots"][0]
    legacy.update(
        bond_type="COI",
        issue_lot="legacy",
        purchase_date_inferred=legacy["purchase_date"],
        purchase_date=None,
        acquisition_cost="200",
        acquisition_cost_assumption="synthetic",
    )
    assert preview_portfolio(json.dumps(exported_document).encode()) == changed
    backup = preview_backup(export_backup(path))
    assert backup.revisions[0].previous == original

    copy = tmp_path / "copy.sqlite3"
    assert restore_backup(copy, backup) == 1
    assert restore_backup(copy, backup) == 0
    assert list_portfolios(copy) == [changed]
    assert preview_backup(export_backup(copy)) == backup


def test_editable_export_omits_defaults_and_repeated_rates(
    portfolio_seed: dict[str, Any],
) -> None:
    portfolio_seed["cash_balances"][0]["amount"] = None
    portfolio_seed["retail_bond_lots"] = []
    portfolio_seed["retirement"] = None
    portfolio_seed["property"] = None
    portfolio_seed.pop("broker_operations")
    holding = portfolio_seed["exchange_positions"][0]
    holding["cost_currency"] = "EUR"
    holding["cost_fx_pln_at_valuation"] = "4.25"
    holding["valuation_fx_pln"] = f"{portfolio_seed['fx_rates_pln_per_unit']['USD']}0"
    snapshot = preview_portfolio(json.dumps(portfolio_seed).encode())

    compact = export_seed(snapshot)
    document = json.loads(compact)
    assert "default_currency" not in document
    assert "PLN" not in document["fx_rates_pln_per_unit"]
    assert "broker_operations" not in document
    assert "amount" not in document["cash_balances"][0]
    assert document["retail_bond_lots"] == []
    assert document["properties"] is None
    assert document["retirement"] is None
    position = document["exchange_positions"][0]
    assert "valuation_fx_pln" not in position
    assert position["cost_fx_pln_at_valuation"] == "4.25"
    assert position["market_value_pln_rounded"] == "150"
    assert preview_portfolio(compact) == snapshot


def test_synthetic_portfolio_template_round_trips(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[1] / "docs" / "portfolio.example.json"
    content = example.read_bytes()
    snapshot = preview_portfolio(content)
    assert snapshot.securities is not None
    (holding,) = snapshot.securities.holdings
    (purchase,) = purchases_for(snapshot.securities, holding)
    assert purchase.quantity == holding.quantity

    path = tmp_path / "example.sqlite3"
    assert save_portfolio(path, snapshot)
    assert not save_portfolio(path, snapshot)
    saved = read_portfolio(path, snapshot.as_of)
    assert saved == snapshot
    assert saved is not None
    assert json.loads(export_seed(saved)) == json.loads(content)


def test_full_import_rolls_back_if_source_conflicts(
    portfolio_seed: dict[str, Any], tmp_path: Path
) -> None:
    path = tmp_path / "portfolio.sqlite3"
    original = preview_portfolio(json.dumps(portfolio_seed).encode())
    assert save_portfolio(path, original)
    portfolio_seed["as_of"] = "2025-03-20"
    portfolio_seed["broker_operations"][0]["amount"] = "-120"
    conflicting = preview_portfolio(json.dumps(portfolio_seed).encode())
    with pytest.raises(SnapshotConflict):
        save_portfolio(path, conflicting)
    assert list_portfolios(path) == [original]


def test_cash_corrected_to_empty_survives_backup(
    portfolio_seed: dict[str, Any], tmp_path: Path
) -> None:
    path = tmp_path / "portfolio.sqlite3"
    original = preview_portfolio(json.dumps(portfolio_seed).encode())
    assert save_portfolio(path, original)

    portfolio_seed["cash_balances"] = []
    corrected = preview_portfolio(json.dumps(portfolio_seed).encode())
    assert save_portfolio(path, corrected, replace=original)
    copy = tmp_path / "restored.sqlite3"
    backup = preview_backup(export_backup(path))
    assert restore_backup(copy, backup) == 1
    assert read_portfolio(copy, corrected.as_of) == corrected
    assert portfolio_totals(corrected).cash.amount == 0
    assert not portfolio_totals(corrected).cash.partial
    assert backup.revisions[0].previous == original
