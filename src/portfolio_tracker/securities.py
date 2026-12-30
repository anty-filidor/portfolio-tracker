"""Validate verified holdings and identify purchases from broker evidence."""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from portfolio_tracker.seed import (
    Amount,
    Currency,
    ISODate,
    NonEmpty,
    Rate,
    SeedAccount,
    SeedHeader,
    read_seed,
)

ISIN = Annotated[str, Field(pattern=r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")]
_STOCK_SECTORS = TypeAdapter(dict[ISIN, NonEmpty])
_PURCHASE_TITLE = re.compile(r"\s*rozliczenie\s+transakcji\s+kupna\s*:\s*", re.IGNORECASE)
_TRADE_DETAILS = re.compile(
    r"\((?P<isin>[A-Z]{2}[A-Z0-9]{9}[0-9])\)\s+"
    r"(?P<quantity>[0-9]+(?:[.,][0-9]+)?)\s*[x×]\s*"
    r"(?P<price>[0-9]+(?:[.,][0-9]+)?)\s+"
    r"(?P<currency>[A-Z]{3})\s+nr\s+(?P<order>[A-Z0-9/-]+)\s*$",
    re.IGNORECASE,
)
_GICS_EXPOSURES = {
    "10": "energy",
    "15": "materials",
    "20": "industrials",
    "25": "consumer_discretionary",
    "30": "consumer_staples",
    "35": "health_care",
    "40": "financials",
    "45": "technology",
    "50": "communication_services",
    "55": "utilities",
    "60": "real_estate",
    "151040": "metals_mining",
    "2510": "automotive",
}
_EXPOSURE_NAMES = {
    **{code: code for code in _GICS_EXPOSURES.values()},
    "information_technology": "technology",
    "automobiles": "automotive",
    "automobiles_and_components": "automotive",
    "metals_and_mining": "metals_mining",
    "equity": "equity",
}
_FUND_EXPOSURES = (
    ("bond", re.compile(r"\b(?:bonds?|fixed income|treasur(?:y|ies))\b", re.IGNORECASE)),
    (
        "technology",
        re.compile(r"\b(?:technology|artificial intelligence|ai|semiconductors?)\b", re.IGNORECASE),
    ),
    ("financials", re.compile(r"\b(?:financials|financial sector|banking)\b", re.IGNORECASE)),
    ("health_care", re.compile(r"\bhealth\s*care\b", re.IGNORECASE)),
    ("automotive", re.compile(r"\b(?:automotive|automobiles)\b", re.IGNORECASE)),
    ("metals_mining", re.compile(r"\bmetals\s+(?:&|and)\s+mining\b", re.IGNORECASE)),
    ("industrials", re.compile(r"\bindustrials\b", re.IGNORECASE)),
    ("energy", re.compile(r"\benergy\b", re.IGNORECASE)),
    ("global_equities", re.compile(r"\b(?:acwi|all[ -]world)\b", re.IGNORECASE)),
    ("emerging_markets", re.compile(r"\b(?:emerging markets|msci em)\b", re.IGNORECASE)),
    ("us_equities", re.compile(r"\b(?:s\s*&\s*p\s*500|msci usa)\b", re.IGNORECASE)),
    (
        "developed_markets",
        re.compile(r"\b(?:msci world|developed (?:markets|world))\b", re.IGNORECASE),
    ),
)


def _normalise_exposure(exposure: str | None) -> str | None:
    if not exposure or not (value := exposure.strip()):
        return None
    if re.fullmatch(r"(?:[0-9]{2}){1,4}", value):
        for length in (6, 4, 2):
            if code := _GICS_EXPOSURES.get(value[:length]):
                return code
        return None
    name = "_".join(value.casefold().replace("&", "and").split())
    return _EXPOSURE_NAMES.get(name, value)


class Holding(BaseModel):
    """A position reported by the source at the snapshot date."""

    model_config = ConfigDict(frozen=True)

    account_id: NonEmpty
    isin: ISIN
    instrument_name: NonEmpty
    instrument_type: Literal["stock", "ETF", "ETC"]
    exposure: str | None = None
    quantity: Amount | None = None
    currency: Currency
    market_value: Amount | None = None
    mean_purchase_price: Amount | None = None
    cost_basis: Amount | None = None
    cost_currency: Currency | None = None
    cost_basis_quality: str | None = None
    cost_fx_pln_at_valuation: Rate | None = None
    valuation_fx_pln: Rate | None = None
    market_value_pln_rounded: Amount | None = None
    source: NonEmpty

    @property
    def exposure_category(self) -> str | None:
        """Use recorded exposure or refine a broad ETF label from its declared focus."""
        exposure = _normalise_exposure(self.exposure)
        if self.instrument_type == "stock" and exposure in (None, "equity"):
            return None
        if self.instrument_type != "ETF" or exposure not in (None, "equity"):
            return exposure
        name = self.instrument_name
        for category, pattern in _FUND_EXPOSURES:
            if pattern.search(name):
                return category
        return exposure

    @property
    def gain(self) -> Decimal | None:
        """
        Compute unrealised gain in the quote currency using documented valuation FX.

        :returns: The gain in the quote currency, if supported by the evidence.
        """
        if self.market_value is None or self.cost_basis is None:
            return None
        cost = self.cost_basis
        if self.cost_currency not in (None, self.currency):
            if self.cost_fx_pln_at_valuation is None or self.valuation_fx_pln is None:
                return None
            cost = cost * self.cost_fx_pln_at_valuation / self.valuation_fx_pln
        return self.market_value - cost

    @property
    def value_pln(self) -> Decimal | None:
        """
        Use the reported PLN mark, or convert at the snapshot rate.

        :returns: The position's PLN valuation when known.
        """
        if self.market_value_pln_rounded is not None:
            return self.market_value_pln_rounded
        if self.currency == "PLN":
            return self.market_value
        if self.market_value is None or self.valuation_fx_pln is None:
            return None
        return self.market_value * self.valuation_fx_pln

    @property
    def cost_pln(self) -> Decimal | None:
        """Convert the documented acquisition cost at the snapshot exchange rate."""
        currency = self.cost_currency or self.currency
        if currency == "PLN" or self.cost_basis is None:
            return self.cost_basis
        rate = self.valuation_fx_pln if currency == self.currency else self.cost_fx_pln_at_valuation
        return self.cost_basis * rate if rate is not None else None

    @property
    def gain_pln(self) -> Decimal | None:
        """Compare PLN market value and cost on the same valuation date."""
        market_value, cost = self.value_pln, self.cost_pln
        return market_value - cost if market_value is not None and cost is not None else None


def read_stock_sectors(path: Path) -> dict[str, str]:
    """
    Read an optional local reference keyed by ISIN.

    :param path: Path to the local JSON with sector names or codes.

    :returns: The available sector reference.
    """
    try:
        return _STOCK_SECTORS.validate_json(path.read_bytes())
    except FileNotFoundError:
        return {}


def exposures_by_isin(
    holdings: tuple[Holding, ...], stock_sectors: dict[str, str]
) -> dict[str, str | None]:
    """
    Resolve one primary exposure for each instrument across its accounts.

    :param holdings: The holdings reported at the valuation date.
    :param stock_sectors: Additional local sector evidence for shares.

    :returns: A category by ISIN, with unresolved conflicts marked unknown.
    """
    by_isin: dict[str, set[str]] = defaultdict(set)
    stocks = set()
    for row in holdings:
        categories = by_isin[row.isin]
        exposure = row.exposure_category
        if exposure is not None:
            categories.add(exposure)
        if row.instrument_type == "stock":
            stocks.add(row.isin)

    result = {}
    for isin, categories in by_isin.items():
        specific = categories - {"equity"}
        best = specific or categories
        if best:
            result[isin] = next(iter(best)) if len(best) == 1 else None
        else:
            result[isin] = _normalise_exposure(stock_sectors.get(isin)) if isin in stocks else None
    return result


class BrokerOperation(BaseModel):
    """An original broker export row with its source coordinates."""

    model_config = ConfigDict(frozen=True)

    account_id: NonEmpty
    operation_date: ISODate
    title: NonEmpty
    details: str | None = None
    currency: Currency
    amount: Amount | None = None
    fee: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)] | None = None
    fee_currency: Currency | None = None
    source_file: NonEmpty
    source_row: Annotated[int, Field(strict=True, gt=0)]

    @property
    def source_key(self) -> tuple[str, str, int]:
        """Return the account, file and row that identify this evidence."""
        return self.account_id, self.source_file, self.source_row


class SeedSecurities(SeedHeader):
    """Read exchange positions and supporting broker operations."""

    exchange_positions: list[Holding]
    broker_operations: list[BrokerOperation] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_references(self) -> Self:
        """
        Check that holdings and ledger rows can be attached to this snapshot.

        :returns: The validated securities section.
        """
        accounts = {account.id for account in self.accounts}
        holding_keys = {(row.account_id, row.isin) for row in self.exchange_positions}
        if len(holding_keys) != len(self.exchange_positions):
            raise ValueError("Plik zawiera powtórzoną pozycję dla tego samego konta i ISIN.")
        if any(row.account_id not in accounts for row in self.exchange_positions):
            raise ValueError("Niektóre pozycje wskazują konta, których brakuje w pliku.")
        known: dict[tuple[str, str, int], BrokerOperation] = {}
        for operation in self.broker_operations:
            if operation.account_id not in accounts or operation.operation_date > self.as_of:
                raise ValueError("Operacja ma nieznane konto lub datę późniejszą od daty wyceny.")
            if known.setdefault(operation.source_key, operation) != operation:
                raise ValueError("Ten sam wiersz źródłowy zawiera sprzeczne operacje.")
        return self


@dataclass(frozen=True)
class SecuritiesSnapshot:
    """Verified holdings and evidence available at one snapshot date."""

    as_of: date
    source_workbook: str
    accounts: tuple[SeedAccount, ...]
    holdings: tuple[Holding, ...]
    operations: tuple[BrokerOperation, ...]


@dataclass(frozen=True)
class Purchase:
    """A documented purchase settlement, independent of remaining lots."""

    settled_on: date
    quantity: Decimal
    unit_price: Decimal
    currency: str
    order_reference: str
    source_file: str
    source_row: int
    fee: Decimal | None
    fee_currency: str | None


def preview_securities_seed(content: bytes) -> SecuritiesSnapshot:
    """
    Build a securities snapshot without writing any records.

    :param content: The seed JSON file contents.

    :returns: Holdings with their reported costs and source operations.
    """
    seed = read_seed(content, SeedSecurities)
    operations = {row.source_key: row for row in seed.broker_operations}
    rates = {**seed.fx_rates_pln_per_unit, "PLN": Decimal(1)}
    holdings = [
        row.model_copy(
            update={
                "valuation_fx_pln": row.valuation_fx_pln or rates.get(row.currency),
                "cost_fx_pln_at_valuation": row.cost_fx_pln_at_valuation
                or rates.get(row.cost_currency or ""),
            }
        )
        for row in seed.exchange_positions
    ]
    used_accounts = {row.account_id for row in holdings} | {
        row.account_id for row in operations.values()
    }
    accounts = sorted(
        (account for account in seed.accounts if account.id in used_accounts),
        key=lambda account: account.id,
    )
    return SecuritiesSnapshot(
        seed.as_of,
        seed.source_workbook,
        tuple(accounts),
        tuple(sorted(holdings, key=lambda row: (row.account_id, row.isin))),
        tuple(operations[key] for key in sorted(operations)),
    )


def purchases_for(snapshot: SecuritiesSnapshot, holding: Holding) -> list[Purchase]:
    """
    Read explicit buy settlements for the selected account and ISIN.

    :param snapshot: Snapshot containing the supporting broker evidence.
    :param holding: The account position selected in the interface.

    :returns: Purchase settlements ordered by date, including genuine repeated fills.
    """
    by_trade: dict[tuple[date, str, Decimal, Decimal, str], dict[str, list[Purchase]]] = (
        defaultdict(lambda: defaultdict(list))
    )
    for operation in snapshot.operations:
        if operation.account_id != holding.account_id or not _PURCHASE_TITLE.fullmatch(
            operation.title
        ):
            continue
        match = _TRADE_DETAILS.search(operation.details or "")
        if match is None or match["isin"].upper() != holding.isin:
            continue
        quantity = Decimal(match["quantity"].replace(",", "."))
        price = Decimal(match["price"].replace(",", "."))
        if quantity <= 0 or price <= 0:
            continue
        currency = match["currency"].upper()
        order_reference = match["order"]
        key = operation.operation_date, order_reference, quantity, price, currency
        by_trade[key][operation.source_file].append(
            Purchase(
                operation.operation_date,
                quantity,
                price,
                currency,
                order_reference,
                operation.source_file,
                operation.source_row,
                operation.fee,
                (operation.fee_currency or operation.currency)
                if operation.fee is not None
                else None,
            )
        )

    # Treat a repeated match in another export as supporting evidence. Preserve distinct
    # rows in a single export, including multiple fills of the same order at the same price.
    purchases = [
        row
        for files in by_trade.values()
        for row in max(
            files.values(), key=lambda rows: (len(rows), sum(p.fee is not None for p in rows))
        )
    ]
    return sorted(purchases, key=lambda row: (row.settled_on, row.source_file, row.source_row))
