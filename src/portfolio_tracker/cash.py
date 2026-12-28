"""Validate the seed cash section and prepare a snapshot without writing it."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

from portfolio_tracker.seed import (
    Amount,
    Currency,
    NonEmpty,
    SeedHeader,
    SeedImportError,
    read_seed,
)

CashImportError = SeedImportError


class SeedBalance(BaseModel):
    """Read a cash balance and its source."""

    account_id: NonEmpty
    currency: Currency
    amount: Amount | None = None
    source: NonEmpty


class SeedCash(SeedHeader):
    """Read the version-one cash and FX fields from a seed JSON document."""

    cash_balances: Annotated[list[SeedBalance], Field(min_length=1)]

    @model_validator(mode="after")
    def check_references(self) -> Self:
        """
        Check account references and detect repeated balances.

        :returns: Validated seed data.
        """
        accounts = {account.id for account in self.accounts}
        if any(balance.account_id not in accounts for balance in self.cash_balances):
            raise ValueError("Niektóre salda wskazują konta, których brakuje w pliku.")
        keys = {(balance.account_id, balance.currency) for balance in self.cash_balances}
        if len(keys) != len(self.cash_balances):
            raise ValueError("Plik zawiera kilka sald dla tego samego konta i waluty.")
        return self


@dataclass(frozen=True)
class CashPosition:
    """A dated account balance in its original currency."""

    account_id: str
    account_name: str
    account_category: str
    wrapper: str | None
    purpose: str | None
    currency: str
    amount: Decimal | None
    fx_to_pln: Decimal | None
    source: str

    @property
    def value_pln(self) -> Decimal | None:
        """
        Convert an available balance at the snapshot rate.

        :returns: The value in PLN, or None when an input is missing.
        """
        if self.amount is None or self.fx_to_pln is None:
            return None
        with localcontext() as context:
            digits = len(self.amount.as_tuple().digits) + len(self.fx_to_pln.as_tuple().digits)
            context.prec = max(context.prec, digits)
            return self.amount * self.fx_to_pln


@dataclass(frozen=True)
class CashSnapshot:
    """Cash positions observed on a specific date."""

    as_of: date
    source_workbook: str
    positions: tuple[CashPosition, ...]


def personal_reserve_by_currency(snapshot: CashSnapshot) -> tuple[dict[str, Decimal], bool]:
    """
    Aggregate positive net personal-reserve balances by original currency.

    :param snapshot: The selected cash snapshot with dated FX rates.

    :returns: The known PLN amounts by currency and whether any personal values are missing.
    """
    balances: defaultdict[str, Decimal] = defaultdict(Decimal)
    missing = False
    for position in snapshot.positions:
        if position.account_category != "cash":
            continue
        value = position.value_pln
        if value is None:
            missing = True
        else:
            balances[position.currency] += value
    return {currency: value for currency, value in balances.items() if value > 0}, missing


def preview_cash_seed(content: bytes) -> CashSnapshot:
    """
    Prepare the cash slice of a seed without changing stored valuations.

    :param content: Contents of the seed JSON file.

    :returns: A validated cash snapshot.
    """
    seed = read_seed(content, SeedCash)

    accounts = {account.id: account for account in seed.accounts}
    positions = []
    for balance in sorted(seed.cash_balances, key=lambda row: (row.account_id, row.currency)):
        account = accounts[balance.account_id]
        rate = (
            Decimal(1)
            if balance.currency == "PLN"
            else seed.fx_rates_pln_per_unit.get(balance.currency)
        )
        positions.append(
            CashPosition(
                account_id=account.id,
                account_name=account.name,
                account_category=account.category,
                wrapper=account.wrapper,
                purpose=account.purpose,
                currency=balance.currency,
                amount=balance.amount,
                fx_to_pln=rate,
                source=balance.source,
            )
        )
    return CashSnapshot(seed.as_of, seed.source_workbook, tuple(positions))
