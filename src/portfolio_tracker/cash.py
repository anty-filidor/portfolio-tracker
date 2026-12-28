"""Validate the seed cash section and prepare a snapshot without writing it."""

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Annotated, Self

from pydantic import BaseModel, Field, StrictBool, ValidationError, field_validator, model_validator

NonEmpty = Annotated[str, Field(min_length=1)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
Amount = Annotated[Decimal, Field(allow_inf_nan=False)]
Rate = Annotated[Decimal, Field(allow_inf_nan=False, gt=0)]


class CashImportError(ValueError):
    """An invalid cash import with messages suitable for the local preview."""


class SeedAccount(BaseModel):
    """Read the account metadata used in the cash view."""

    id: NonEmpty
    name: NonEmpty
    category: NonEmpty
    wrapper: str | None = None
    purpose: str | None = None


class SeedBalance(BaseModel):
    """Read a cash balance and its source."""

    account_id: NonEmpty
    currency: Currency
    amount: Amount | None = None
    estimate: StrictBool | None = None
    source: NonEmpty


class SeedCash(BaseModel):
    """Read the version-one cash and FX fields from a seed JSON document."""

    schema_version: Annotated[int, Field(strict=True, ge=1, le=1)]
    as_of: date
    default_currency: Annotated[str, Field(pattern=r"^PLN$")]
    source_workbook: NonEmpty
    fx_rates_pln_per_unit: dict[Currency, Rate | None] = Field(default_factory=dict)
    accounts: list[SeedAccount]
    cash_balances: Annotated[list[SeedBalance], Field(min_length=1)]

    @field_validator("as_of", mode="before")
    @classmethod
    def parse_as_of(cls, value: object) -> date:
        """
        Read the explicit snapshot date.

        :param value: Value supplied in the seed JSON.

        :returns: The snapshot date.
        """
        if not isinstance(value, str):
            raise ValueError("Podaj datę wyceny w formacie RRRR-MM-DD.")
        try:
            day = date.fromisoformat(value)
        except ValueError:
            raise ValueError("Podaj poprawną datę wyceny w formacie RRRR-MM-DD.") from None
        if day.isoformat() != value:
            raise ValueError("Podaj datę wyceny w formacie RRRR-MM-DD.")
        return day

    @model_validator(mode="after")
    def check_references(self) -> Self:
        """
        Check account references and detect repeated balances.

        :returns: Validated seed data.
        """
        accounts = {account.id for account in self.accounts}
        if len(accounts) != len(self.accounts):
            raise ValueError("Plik zawiera powtórzone identyfikatory kont.")
        if any(balance.account_id not in accounts for balance in self.cash_balances):
            raise ValueError("Niektóre salda wskazują konta, których brakuje w pliku.")
        keys = {(balance.account_id, balance.currency) for balance in self.cash_balances}
        if len(keys) != len(self.cash_balances):
            raise ValueError("Plik zawiera kilka sald dla tego samego konta i waluty.")
        if self.fx_rates_pln_per_unit.get("PLN") not in (None, Decimal(1)):
            raise ValueError("Kurs PLN do PLN musi wynosić 1.")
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
    estimate: bool | None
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


def preview_cash_seed(content: bytes) -> CashSnapshot:
    """
    Prepare the cash slice of a seed without changing stored valuations.

    :param content: Contents of the seed JSON file.

    :returns: A validated cash snapshot.
    """
    try:
        document = json.loads(content, parse_float=Decimal)
    except (UnicodeError, ValueError):
        raise CashImportError("Plik ma niepoprawny format JSON.") from None
    try:
        seed = SeedCash.model_validate(document)
    except ValidationError as error:
        issues = []
        for issue in error.errors(include_input=False, include_context=False, include_url=False):
            location = ".".join(str(part) for part in issue["loc"])
            issues.append(f"{location}: {issue['msg']}" if location else issue["msg"])
        raise CashImportError("\n".join(issues)) from None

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
                estimate=balance.estimate,
                source=balance.source,
            )
        )
    return CashSnapshot(seed.as_of, seed.source_workbook, tuple(positions))
