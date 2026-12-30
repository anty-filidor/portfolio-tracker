from typing import Any

import pytest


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
                "source": "synthetic-statement.pdf",
            },
        ],
    }


@pytest.fixture
def seed_with_reserve(seed: dict[str, Any]) -> dict[str, Any]:
    seed["accounts"].extend(
        {"id": f"reserve-{suffix}", "name": f"Rezerwa {suffix}", "category": "cash"}
        for suffix in ("one", "two")
    )
    seed["fx_rates_pln_per_unit"]["USD"] = "4"
    seed["cash_balances"].extend(
        {"account_id": account, "currency": currency, "amount": amount, "source": "synthetic"}
        for account, currency, amount in (
            ("reserve-one", "PLN", "60"),
            ("reserve-two", "PLN", "20"),
            ("reserve-one", "USD", "10"),
        )
    )
    return seed


@pytest.fixture
def securities_seed(seed: dict[str, Any]) -> dict[str, Any]:
    seed["exchange_positions"] = [
        {
            "account_id": "synthetic-broker",
            "isin": "ZZ0000000011",
            "instrument_name": "Syntetyczny ETF",
            "instrument_type": "ETF",
            "quantity": "4",
            "currency": "USD",
            "market_value": "55.50",
            "cost_basis": "48.02",
            "mean_purchase_price": "12.005",
            "cost_basis_quality": "Synthetic statement average",
            "source": "synthetic-statement.pdf",
        },
    ]
    seed["broker_operations"] = [
        {
            "account_id": "synthetic-broker",
            "operation_date": "2025-02-15",
            "title": "Rozliczenie transakcji KUPNA:",
            "details": "Syntetyczny ETF (ZZ0000000011) 2 x 12,005 USD nr TEST1",
            "currency": "USD",
            "amount": "-24.010",
            "source_file": "synthetic-operations.csv",
            "source_row": 2,
        },
    ]
    return seed


@pytest.fixture
def portfolio_seed(securities_seed: dict[str, Any]) -> dict[str, Any]:
    seed = securities_seed
    seed["accounts"][0]["category"] = "exchange_traded"
    seed["accounts"][0]["wrapper"] = "IKZE"
    seed["accounts"].append(
        {
            "id": "synthetic-bonds",
            "name": "Obligacje testowe",
            "category": "retail_bonds",
            "wrapper": "IKE",
        }
    )
    seed["cash_balances"][0]["amount"] = "100"
    seed["cash_balances"][1]["amount"] = "0"
    seed["exchange_positions"][0]["market_value_pln_rounded"] = "150"
    seed["retail_bond_lots"] = [
        {
            "account_id": "synthetic-bonds",
            "series": "TEST-SERIES",
            "bond_type": "COI",
            "quantity": 2,
            "currency": "PLN",
            "nominal_unit_price": "100",
            "market_value": "210",
            "purchase_date_inferred": "2025-01-20",
            "maturity_date": "2029-01-20",
            "source": "synthetic-bonds.pdf",
        }
    ]
    seed["property"] = {
        "id": "test-property",
        "city": "Miejscowość testowa",
        "purchase_period": "2020",
        "purchase_price_pln": "400",
        "fit_out_pln": "50",
        "loan_insurance_pln": "10",
        "loan_interest_paid_pln": "20",
        "mortgage_debt_pln": "100",
        "estimated_market_value_pln": "600",
        "valuation_date": "2025-02-19",
        "valuation_basis": {"method": "Porównanie cen transakcyjnych"},
    }
    seed["retirement"] = {
        "zus": {
            "main_account_pln": "500",
            "subaccount_pln": "100",
            "initial_capital_pln": "50",
            "total_pln": "650",
        },
        "ppk": [{"id": "test-ppk", "market_value_pln": "70"}],
    }
    seed["brokerage_cash_flow_benchmark_rows"] = [
        {
            "date": "2025-01-01",
            "account_group": "test",
            "direction": direction,
            "currency": "PLN",
            "amount": amount,
            "external": external,
            "movement": "test",
            "source": "synthetic.csv",
        }
        for direction, amount, external in (
            ("in", "200", True),
            ("out", "10", True),
            ("in", "50", False),
            ("out", "50", False),
        )
    ]
    seed["brokerage_cash_flow_complete"] = True
    return seed
