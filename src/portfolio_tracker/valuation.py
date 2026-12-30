"""Compute dated portfolio values from documented amounts and FX rates."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from portfolio_tracker.assets import (
    AssetDetails,
    BrokerageFlow,
    PropertyValuation,
    RetailBond,
    RetirementRecords,
)
from portfolio_tracker.config import CONFIG
from portfolio_tracker.physical_metals import PhysicalMetalHolding
from portfolio_tracker.portfolio import PortfolioSnapshot


@dataclass(frozen=True)
class Value:
    """The known subtotal and the status of the underlying valuation."""

    amount: Decimal | None
    partial: bool = False
    estimate: bool = False


_UNAVAILABLE = Value(None, partial=True)


@dataclass(frozen=True)
class PortfolioTotals:
    """Category totals, private net worth and separate retirement values in PLN."""

    cash: Value
    bonds: Value
    securities: Value
    property_market: Value
    property_equity: Value
    zus: Value
    ppk: Value
    ikze: Value
    cash_excluding_ikze: Value
    securities_excluding_ikze: Value
    physical_metals: Value | None

    def _investment_components(self, *, include_ikze: bool) -> dict[str, Value]:
        components = {
            "cash": self.cash if include_ikze else self.cash_excluding_ikze,
            "bonds": self.bonds,
            "securities": self.securities if include_ikze else self.securities_excluding_ikze,
        }
        if self.physical_metals is not None:
            components["physical_metals"] = self.physical_metals
        return components

    def cash_and_investments(self, *, include_ikze: bool) -> Value:
        """
        Sum cash and investments for the selected IKZE scope.

        :param include_ikze: Whether to include cash and securities on IKZE accounts.

        :returns: The known subtotal and its valuation status.
        """
        return _join(*self._investment_components(include_ikze=include_ikze).values())

    @property
    def investable(self) -> Value:
        """Sum cash and investments outside IKZE."""
        return self.cash_and_investments(include_ikze=False)

    def net_worth_components(self, *, include_ikze: bool) -> dict[str, Value]:
        """
        List the categories contributing to private net worth in PLN.

        :param include_ikze: Whether to include cash and securities on IKZE accounts.

        :returns: The covered valuations by asset category.
        """
        components = self._investment_components(include_ikze=include_ikze)
        components["property_equity"] = self.property_equity
        return components

    def net_worth_for(self, *, include_ikze: bool) -> Value:
        """
        Sum net worth in PLN for the selected IKZE scope.

        :param include_ikze: Whether to include cash and securities on IKZE accounts.

        :returns: The known subtotal and its valuation status.
        """
        return _join(*self.net_worth_components(include_ikze=include_ikze).values())

    @property
    def net_worth(self) -> Value:
        """Sum the components of private net worth once each."""
        return self.net_worth_for(include_ikze=True)


@dataclass(frozen=True)
class BrokerageResult:
    """Brokerage value and since-inception performance relative to cash."""

    ending_value: Decimal
    deposits: Decimal
    withdrawals: Decimal

    @property
    def gain(self) -> Decimal:
        """Compute nominal gain against a zero-interest PLN cash benchmark."""
        return self.ending_value + self.withdrawals - self.deposits


@dataclass(frozen=True)
class PropertyResult:
    """Property equity, additional costs and estimated gain in PLN."""

    equity: Decimal | None
    additional_costs: Decimal | None
    total_cost: Decimal | None
    gain: Decimal | None
    gain_rate: Decimal | None
    inflation_adjusted_gain: Decimal | None


@dataclass(frozen=True)
class PropertyPriceComparison:
    """Change between documented median transaction prices within the sampled period."""

    change: Decimal
    period_start: date
    period_end: date


@dataclass(frozen=True)
class PhysicalMetalTotals:
    """Cost, marked value and unrealised gain of physical metals in PLN."""

    cost: Value
    market_value: Value
    gain: Value


def _value(amounts: Iterable[Decimal | None], *, estimate: bool = False) -> Value:
    values = list(amounts)
    known = [amount for amount in values if amount is not None]
    if values and not known:
        return Value(None, partial=True, estimate=estimate)
    return Value(sum(known, Decimal(0)), partial=len(known) < len(values), estimate=estimate)


def _join(*parts: Value | None) -> Value:
    recorded = [part for part in parts if part is not None]
    value = _value(part.amount for part in recorded)
    return Value(
        value.amount,
        value.partial or any(part.partial for part in recorded),
        any(part.estimate for part in recorded),
    )


def _difference(left: Decimal | None, right: Decimal | None) -> Decimal | None:
    return left - right if left is not None and right is not None else None


def bond_pln(amount: Decimal | None, currency: str, details: AssetDetails) -> Decimal | None:
    """
    Convert a retail bond amount using the rate recorded at the valuation date.

    :param amount: The original-currency amount.
    :param currency: The reported currency.
    :param details: Dated valuation context with FX rates.

    :returns: The PLN value when supported by the evidence.
    """
    if currency == "PLN" or amount is None:
        return amount
    rate = details.fx_rates_pln_per_unit.get(currency)
    return amount * rate if rate is not None else None


def bond_values_by_type(
    lots: Iterable[RetailBond], details: AssetDetails
) -> tuple[dict[str | None, Decimal], bool]:
    """
    Add the current PLN values of selected lots by their series type.

    :param lots: The government bond lots in scope.
    :param details: Dated valuation context with FX rates.

    :returns: The known values by type and whether valuation data is missing.
    """
    values: defaultdict[str | None, Decimal] = defaultdict(Decimal)
    missing = False
    for row in lots:
        amount = bond_pln(row.market_value, row.currency, details)
        if amount is None:
            missing = True
        else:
            values[row.series_type] += amount
    return dict(values), missing


def bond_maturities_by_quarter(
    lots: Iterable[RetailBond],
) -> tuple[dict[tuple[date, str], int], bool]:
    """
    Sum scheduled redemption units for each calendar quarter and bond series.

    :param lots: The government bond lots in scope.

    :returns: Units by quarter start and series, and whether redemption data is missing.
    """
    quantities: defaultdict[tuple[date, str], int] = defaultdict(int)
    missing = False
    for row in lots:
        day = row.maturity_date
        if day is None or row.quantity is None:
            missing = True
        elif row.quantity > 0:
            quarter_start = date(day.year, ((day.month - 1) // 3) * 3 + 1, 1)
            quantities[quarter_start, row.series] += row.quantity
    return dict(quantities), missing


def property_results(record: PropertyValuation) -> PropertyResult:
    """
    Compute property equity and returns on the documented property costs.

    :param record: The property valuation, purchase price and documented expenses.

    :returns: PLN amounts and the nominal return relative to the documented costs.
    """
    total_cost = record.documented_total_cost_pln
    additional = record.fit_out_and_financing_costs_pln
    purchase = record.purchase_price_pln
    if additional is None:
        additional = _difference(total_cost, purchase)
    if additional is None:
        components = _value(
            (record.fit_out_pln, record.loan_insurance_pln, record.loan_interest_paid_pln)
        )
        if not components.partial:
            additional = components.amount
    if total_cost is None and purchase is not None and additional is not None:
        total_cost = purchase + additional
    market = record.estimated_market_value_pln
    adjusted_cost = (
        total_cost * record.cpi.factor if total_cost is not None and record.cpi else None
    )
    gain = _difference(market, total_cost)
    gain_rate = (
        gain / total_cost
        if gain is not None and total_cost is not None and total_cost > 0
        else None
    )
    return PropertyResult(
        equity=_difference(market, record.mortgage_debt_pln),
        additional_costs=additional,
        total_cost=total_cost,
        gain=gain,
        gain_rate=gain_rate,
        inflation_adjusted_gain=_difference(market, adjusted_cost),
    )


def property_price_comparison(record: PropertyValuation) -> PropertyPriceComparison | None:
    """
    Compare the earlier and later median prices from the same valuation source.

    :param record: The property estimate and its documented comparison data.

    :returns: The relative change and the source period, when the comparison is usable.
    """
    source = record.valuation_basis
    try:
        first = Decimal(str(source["first_median_pln"]))
        last = Decimal(str(source["last_median_pln"]))
        start = date.fromisoformat(str(source["period_start"]))
        end = date.fromisoformat(str(source["period_end"]))
    except (InvalidOperation, KeyError, ValueError):
        return None
    if not all(price.is_finite() and price > 0 for price in (first, last)):
        return None
    if start >= end or (record.valuation_date is not None and end > record.valuation_date):
        return None
    return PropertyPriceComparison(last / first - 1, start, end)


def property_totals(properties: list[PropertyValuation] | None) -> tuple[Value, Value]:
    """
    Aggregate market value and equity for all properties in one valuation.

    :param properties: The reported properties, when known.

    :returns: The property market value and equity in PLN.
    """
    if properties is None:
        return _UNAVAILABLE, _UNAVAILABLE
    approximate = any(row.approximate for row in properties)
    return (
        _value((row.estimated_market_value_pln for row in properties), estimate=approximate),
        _value((property_results(row).equity for row in properties), estimate=approximate),
    )


def retirement_totals(retirement: RetirementRecords | None) -> tuple[Value, Value]:
    """
    Aggregate the pension entitlement and the PPK accounts separately.

    :param retirement: The reported retirement records, when known.

    :returns: The reported ZUS value and the subtotal of PPK account values in PLN.
    """
    if retirement is None:
        return _UNAVAILABLE, _UNAVAILABLE
    accounts = retirement.ppk_accounts
    zus = _value((retirement.zus.total,)) if retirement.zus is not None else _UNAVAILABLE
    ppk = _value(row.market_value_pln for row in accounts) if accounts is not None else _UNAVAILABLE
    return zus, ppk


def physical_metal_totals(holdings: list[PhysicalMetalHolding]) -> PhysicalMetalTotals:
    """
    Aggregate documented physical metal costs, valuations and comparable gains.

    :param holdings: The reported bars, coins or purchase lots for the valuation.

    :returns: The PLN subtotals with coverage and estimate flags.
    """
    return PhysicalMetalTotals(
        cost=_value(row.purchase_price_pln for row in holdings),
        market_value=_value(
            (row.market_value_pln for row in holdings),
            estimate=any(row.approximate and row.market_value_pln is not None for row in holdings),
        ),
        gain=_value(
            (row.gain_pln for row in holdings),
            estimate=any(row.approximate and row.gain_pln is not None for row in holdings),
        ),
    )


def portfolio_totals(snapshot: PortfolioSnapshot) -> PortfolioTotals:
    """
    Combine dated values with one contribution per asset and explicit coverage.

    :param snapshot: The selected dated valuation.

    :returns: Known PLN subtotals and estimate or missing flags.
    """
    holdings = snapshot.securities.holdings if snapshot.securities is not None else None
    accounts = {a.id: a for a in snapshot.securities.accounts} if snapshot.securities else {}
    positions = snapshot.cash.positions if snapshot.cash is not None else None
    cash = investable_cash = ikze_cash = _UNAVAILABLE
    if positions is not None:

        def balances(ikze: bool | None) -> Value:
            rows = [p for p in positions if ikze is None or (p.wrapper == "IKZE") == ikze]
            return _value(p.value_pln for p in rows)

        cash, investable_cash, ikze_cash = balances(None), balances(False), balances(True)
    securities = investable_securities = ikze_securities = _UNAVAILABLE
    if holdings is not None:
        securities = _value(row.value_pln for row in holdings)
        investable_securities = _value(
            row.value_pln for row in holdings if accounts[row.account_id].wrapper != "IKZE"
        )
        ikze_securities = _value(
            row.value_pln for row in holdings if accounts[row.account_id].wrapper == "IKZE"
        )

    details = snapshot.details
    bonds = _UNAVAILABLE
    if details is not None and details.retail_bond_lots is not None:
        bonds = _value(
            bond_pln(row.market_value, row.currency, details) for row in details.retail_bond_lots
        )
    market, equity = property_totals(details.properties_reported if details is not None else None)
    zus, ppk = retirement_totals(details.retirement if details is not None else None)
    metals = (
        physical_metal_totals(details.physical_metals).market_value
        if details is not None and details.physical_metals is not None
        else None
    )

    return PortfolioTotals(
        cash=cash,
        bonds=bonds,
        securities=securities,
        property_market=market,
        property_equity=equity,
        zus=zus,
        ppk=ppk,
        ikze=_join(ikze_cash, ikze_securities),
        cash_excluding_ikze=investable_cash,
        securities_excluding_ikze=investable_securities,
        physical_metals=metals,
    )


def _external_pln(flows: list[BrokerageFlow], direction: str) -> Value:
    return _value(row.value_pln for row in flows if row.external and row.direction == direction)


def brokerage_result(snapshot: PortfolioSnapshot) -> BrokerageResult | None:
    """
    Use complete external-flow evidence and current securities plus broker cash.

    :param snapshot: The selected dated valuation.

    :returns: The benchmark result when adequate data is available.
    """
    if snapshot.details is None or snapshot.cash is None or snapshot.securities is None:
        return None
    details = snapshot.details
    flows = details.brokerage_cash_flow_benchmark_rows
    if flows is None or details.brokerage_cash_flow_complete is False:
        return None
    deposits, withdrawals = _external_pln(flows, "in"), _external_pln(flows, "out")
    cash = _value(
        row.value_pln
        for row in snapshot.cash.positions
        if row.account_category in CONFIG.reconciliation.brokerage_account_categories
    )
    securities = _value(row.value_pln for row in snapshot.securities.holdings)
    ending = _join(cash, securities)
    if ending.partial or ending.amount is None or deposits.partial or deposits.amount is None:
        return None
    if withdrawals.partial or withdrawals.amount is None:
        return None
    if details.brokerage_cash_flow_complete is None:
        # The migration seed provides reconciled since-inception control totals.
        reference = details.reconciliation_reference
        deposited = reference.get("brokerage_external_deposits_pln")
        withdrawn = reference.get("brokerage_external_withdrawals_pln")
        if deposited is None or withdrawn is None:
            return None
        tolerance = CONFIG.reconciliation.brokerage_cash_flow_tolerance_pln
        if abs(deposits.amount - deposited) > tolerance:
            return None
        if abs(withdrawals.amount - withdrawn) > tolerance:
            return None
    return BrokerageResult(ending.amount, deposits.amount, withdrawals.amount)
