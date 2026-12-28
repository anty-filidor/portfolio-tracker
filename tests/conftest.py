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
