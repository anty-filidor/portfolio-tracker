"""Shared validation for dated seed sections."""

import json
from datetime import date
from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, BeforeValidator, Field, ValidationError, model_validator

NonEmpty = Annotated[str, Field(min_length=1)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
Amount = Annotated[Decimal, Field(allow_inf_nan=False)]
Rate = Annotated[Decimal, Field(allow_inf_nan=False, gt=0)]


def _iso_day(value: object) -> date:
    """Accept only a calendar date written as YYYY-MM-DD."""
    if isinstance(value, str):
        try:
            day = date.fromisoformat(value)
        except ValueError:
            pass
        else:
            if day.isoformat() == value:
                return day
    raise ValueError("Podaj poprawną datę w formacie RRRR-MM-DD.")


ISODate = Annotated[date, BeforeValidator(_iso_day)]


class SeedImportError(ValueError):
    """An invalid seed section with messages suitable for the local preview."""


class SeedAccount(BaseModel):
    """Read the reported account metadata."""

    id: NonEmpty
    name: NonEmpty
    category: NonEmpty
    wrapper: str | None = None
    purpose: str | None = None


class SeedHeader(BaseModel):
    """Read the date, currency and account references shared by seed sections."""

    schema_version: Annotated[int, Field(strict=True, ge=1, le=1)]
    as_of: ISODate
    default_currency: Annotated[str, Field(pattern=r"^PLN$")] = "PLN"
    source_workbook: NonEmpty
    fx_rates_pln_per_unit: dict[Currency, Rate | None] = Field(default_factory=dict)
    accounts: list[SeedAccount]

    def rate_for(self, currency: str | None) -> Decimal | None:
        """
        Read the common valuation rate for a currency.

        :param currency: The original currency, when specified.

        :returns: PLN per unit, when known.
        """
        if currency is None:
            return None
        return Decimal(1) if currency == "PLN" else self.fx_rates_pln_per_unit.get(currency)

    @model_validator(mode="after")
    def check_header(self) -> Self:
        """
        Validate common account and rate constraints.

        :returns: The validated seed header.
        """
        if len({account.id for account in self.accounts}) != len(self.accounts):
            raise ValueError("Plik zawiera powtórzone identyfikatory kont.")
        if self.fx_rates_pln_per_unit.get("PLN") not in (None, Decimal(1)):
            raise ValueError("Kurs PLN do PLN musi wynosić 1.")
        self.fx_rates_pln_per_unit.pop("PLN", None)
        return self


def read_seed[Model: SeedHeader](content: bytes, model: type[Model]) -> Model:
    """
    Validate a specific seed section and preserve exact decimals.

    :param content: The JSON file contents.
    :param model: The Pydantic model describing the required section.

    :returns: The validated section.
    """
    try:
        document = json.loads(content, parse_float=Decimal)
    except (UnicodeError, ValueError):
        raise SeedImportError("Plik ma niepoprawny format JSON.") from None
    try:
        return model.model_validate(document)
    except ValidationError as error:
        issues = []
        for issue in error.errors(include_input=False, include_context=False, include_url=False):
            location = ".".join(str(part) for part in issue["loc"])
            issues.append(f"{location}: {issue['msg']}" if location else issue["msg"])
        raise SeedImportError("\n".join(issues)) from None
