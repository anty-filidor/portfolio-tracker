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
                "estimate": True,
                "source": "synthetic-statement.pdf",
            },
        ],
    }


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
