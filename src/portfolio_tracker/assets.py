"""Validate additional assets, retirement records and brokerage flows."""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, Field, StrictBool, model_validator

from portfolio_tracker.physical_metals import PhysicalMetalHolding
from portfolio_tracker.seed import Amount, Currency, ISODate, NonEmpty, Rate, SeedHeader


class RetailBond(BaseModel):
    """A dated valuation of a retail government bond lot."""

    account_id: NonEmpty
    series: NonEmpty
    quantity: Annotated[int, Field(strict=True, ge=0)] | None = None
    purchase_date: ISODate | None = None
    maturity_date: ISODate | None = None
    term_years: int | None = None
    currency: Currency
    market_value: Amount | None = None
    nominal_unit_price: Amount | None = None
    nominal: Amount | None = None
    source: NonEmpty

    @property
    def series_type(self) -> str | None:
        """Read the bond type from the letters preceding the series number."""
        match = re.match(r"^([A-Z]+)\d", self.series.strip().upper())
        return match[1] if match is not None else None

    @model_validator(mode="before")
    @classmethod
    def read_legacy_purchase_date(cls, data: object) -> object:
        """
        Keep the known purchase date when reading source files and older exports.

        :param data: The submitted bond record.

        :returns: The record with a single date field for purchase.
        """
        if isinstance(data, dict) and data.get("purchase_date") is None:
            if (inferred := data.get("purchase_date_inferred")) is not None:
                return {**data, "purchase_date": inferred}
        return data

    @property
    def nominal_total(self) -> Decimal | None:
        """Use the documented nominal amount or derive it from a documented unit price."""
        if self.nominal is not None:
            return self.nominal
        if self.quantity is None or self.nominal_unit_price is None:
            return None
        return self.quantity * self.nominal_unit_price

    @property
    def surplus(self) -> Decimal | None:
        """Return the valuation excess over nominal in the reported currency."""
        nominal = self.nominal_total
        if self.market_value is None or nominal is None:
            return None
        return self.market_value - nominal


def _validate_month(value: str) -> str:
    """Validate a year and month against the calendar."""
    date.fromisoformat(f"{value}-01")
    return value


_YearMonth = Annotated[
    str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"), AfterValidator(_validate_month)
]


class PropertyCpi(BaseModel):
    """The documented cumulative price index for a property's valuation period."""

    from_month: _YearMonth
    to_month: _YearMonth
    factor: Rate
    source: NonEmpty

    @model_validator(mode="after")
    def check_period(self) -> Self:
        """Validate the chronological order of the CPI months."""
        if self.from_month > self.to_month:
            raise ValueError("Podaj poprawny okres CPI od miesiąca zakupu do miesiąca wyceny.")
        if self.from_month == self.to_month and self.factor != 1:
            raise ValueError("Współczynnik CPI dla tego samego miesiąca musi wynosić 1.")
        return self


class PropertyValuation(BaseModel):
    """A property's reported area, costs and indicative market value."""

    id: NonEmpty
    name: NonEmpty | None = None
    city: str | None = None
    district: str | None = None
    purchase_period: str | None = None
    purchase_date: ISODate | None = None
    price_agreed_month: _YearMonth | None = None
    area_m2: Amount | None = None
    parking_garage_spaces: Annotated[int, Field(strict=True, ge=0)] | None = None
    parking_included_in_purchase_price: StrictBool | None = None
    purchase_price_pln: Amount | None = None
    fit_out_pln: Amount | None = None
    loan_insurance_pln: Amount | None = None
    loan_interest_paid_pln: Amount | None = None
    fit_out_and_financing_costs_pln: Amount | None = None
    documented_total_cost_pln: Amount | None = None
    mortgage_debt_pln: Amount | None = None
    valuation_date: ISODate | None = None
    estimated_market_value_pln: Amount | None = None
    valuation_basis: dict[str, str | int | None] = Field(default_factory=dict)
    approximate: StrictBool = True
    cpi: PropertyCpi | None = None

    @model_validator(mode="after")
    def check_costs_and_cpi(self) -> Self:
        """Keep aggregate costs and the CPI period consistent with the valuation."""
        if (
            self.fit_out_and_financing_costs_pln is not None
            and self.documented_total_cost_pln is not None
            and self.purchase_price_pln is not None
            and self.documented_total_cost_pln
            != self.purchase_price_pln + self.fit_out_and_financing_costs_pln
        ):
            raise ValueError("Łączny koszt musi zgadzać się z ceną zakupu i dodatkowymi kosztami.")
        if self.cpi is not None:
            if (
                self.valuation_date is None
                or self.valuation_date.isoformat()[:7] != self.cpi.to_month
            ):
                raise ValueError(
                    "Końcowy miesiąc CPI musi zgadzać się z datą wyceny nieruchomości."
                )
            if (
                self.purchase_date is not None
                and self.purchase_date.isoformat()[:7] != self.cpi.from_month
            ):
                raise ValueError("Początkowy miesiąc CPI musi zgadzać się z datą zakupu.")
        return self


class ZusRecord(BaseModel):
    """Separate parts of the ZUS pension record as reported by the source."""

    observation_date: ISODate | None = None
    indexation_reference_year: int | None = None
    initial_capital_pln: Amount | None = None
    main_account_pln: Amount | None = None
    subaccount_pln: Amount | None = None
    total_pln: Amount | None = None

    @property
    def total(self) -> Decimal | None:
        """Use a reported total once, or add components when all are known."""
        if self.total_pln is not None:
            return self.total_pln
        parts = (self.main_account_pln, self.subaccount_pln, self.initial_capital_pln)
        known = [part for part in parts if part is not None]
        return sum(known, Decimal(0)) if len(known) == len(parts) else None


class PpkRecord(BaseModel):
    """A separate PPK account and its dated values from the provider."""

    id: str | None = None
    name: str | None = None
    observation_date: ISODate | None = None
    market_value_pln: Amount | None = None
    gain_pln: Amount | None = None
    source: NonEmpty | None = None
    include_later_observation: StrictBool = False
    status: str | None = None


class RetirementRecords(BaseModel):
    """Keep the pension record and retirement assets separate."""

    zus: ZusRecord | None = None
    ppk: PpkRecord | list[PpkRecord] | None = None

    @property
    def ppk_accounts(self) -> list[PpkRecord] | None:
        """Read both a single legacy PPK entry and a list of newer accounts."""
        if isinstance(self.ppk, PpkRecord):
            return [self.ppk]
        return self.ppk


class BrokerageFlow(BaseModel):
    """A documented brokerage movement with its historical FX conversion."""

    date: ISODate
    account_group: NonEmpty
    direction: Literal["in", "out"]
    amount: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
    currency: Currency
    fx_to_pln: Rate | None = None
    amount_pln: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)] | None = None
    movement: NonEmpty
    external: StrictBool
    description: str | None = None
    source: NonEmpty

    @property
    def value_pln(self) -> Decimal | None:
        """Use the documented PLN amount or the original amount at historical FX."""
        if self.amount_pln is not None:
            return self.amount_pln
        if self.currency == "PLN":
            return self.amount
        if self.fx_to_pln is None:
            return None
        return self.amount * self.fx_to_pln


class AssetDetails(SeedHeader):
    """The remaining seed sections, including original statement reconciliation inputs."""

    retail_bond_lots: list[RetailBond] | None = None
    single_property: PropertyValuation | None = Field(default=None, alias="property")
    properties: list[PropertyValuation] | None = None
    physical_metals: list[PhysicalMetalHolding] | None = None
    retirement: RetirementRecords | None = None
    brokerage_cash_flow_benchmark_rows: list[BrokerageFlow] | None = None
    brokerage_cash_flow_complete: StrictBool | None = None
    reconciliation_reference: dict[str, Amount | None] = Field(default_factory=dict)
    broker_statement_totals: list[dict[str, str | Amount | None]] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)

    @property
    def properties_reported(self) -> list[PropertyValuation] | None:
        """Read single-property seeds and newer lists of properties."""
        if self.single_property is not None:
            return [self.single_property]
        return self.properties

    @model_validator(mode="after")
    def check_details(self) -> Self:
        """
        Protect account references, distinct assets and point-in-time valuations.

        :returns: The validated valuation details.
        """
        accounts = {row.id for row in self.accounts}
        bonds = self.retail_bond_lots or []
        if any(row.account_id not in accounts for row in bonds):
            raise ValueError("Niektóre obligacje wskazują konta, których brakuje w pliku.")
        keys = {
            (
                row.account_id,
                row.series,
                row.purchase_date,
                row.maturity_date,
            )
            for row in bonds
        }
        if len(keys) != len(bonds):
            raise ValueError("Plik zawiera powtórzoną partię obligacji.")
        if self.single_property is not None and self.properties is not None:
            raise ValueError("Podaj nieruchomość albo listę nieruchomości.")
        properties = self.properties_reported or []
        if len({row.id for row in properties}) != len(properties):
            raise ValueError("Plik zawiera powtórzoną nieruchomość.")
        metals = self.physical_metals or []
        if len({row.id for row in metals}) != len(metals):
            raise ValueError("Plik zawiera powtórzoną pozycję kruszcu fizycznego.")
        dates: list[date] = [row.date for row in self.brokerage_cash_flow_benchmark_rows or []]
        dates.extend(row.valuation_date for row in properties if row.valuation_date is not None)
        dates.extend(row.valuation_date for row in metals if row.valuation_date is not None)
        dates.extend(day for row in metals if (day := row.purchase_period_start) is not None)
        if self.retirement is not None:
            accounts_ppk = self.retirement.ppk_accounts or []
            dates.extend(
                row.observation_date
                for row in accounts_ppk
                if row.observation_date is not None and not row.include_later_observation
            )
            ids = [row.id for row in accounts_ppk if row.id is not None]
            if len(set(ids)) != len(ids):
                raise ValueError("Plik zawiera powtórzone konto PPK.")
            if self.retirement.zus is not None and self.retirement.zus.observation_date is not None:
                dates.append(self.retirement.zus.observation_date)
        if any(day > self.as_of for day in dates):
            raise ValueError("Plik zawiera dane z datą późniejszą od daty wyceny.")
        return self
