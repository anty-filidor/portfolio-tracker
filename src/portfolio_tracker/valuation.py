"""Compute dated portfolio values from documented amounts and FX rates."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from portfolio_tracker.assets import AssetDetails, BrokerageFlow, PropertyValuation
from portfolio_tracker.portfolio import PortfolioSnapshot


@dataclass(frozen=True)
class Value:
    """The known subtotal and the status of the underlying valuation."""

    amount: Decimal | None
    partial: bool = False
    estimate: bool = False


@dataclass(frozen=True)
class PortfolioTotals:
    """Category totals, private net worth and separate retirement values in PLN."""

    cash: Value
    bonds: Value
    securities: Value
    property: Value
    property_equity: Value
    zus: Value
    ppk: Value
    ikze: Value
    investable: Value
    net_worth: Value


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


def _value(amounts: Iterable[Decimal | None], *, estimate: bool = False) -> Value:
    values = list(amounts)
    known = [amount for amount in values if amount is not None]
    if values and not known:
        return Value(None, partial=True, estimate=estimate)
    return Value(sum(known, Decimal(0)), partial=len(known) < len(values), estimate=estimate)


def _join(*parts: Value) -> Value:
    value = _value(part.amount for part in parts)
    return Value(
        value.amount, value.partial or any(p.partial for p in parts), any(p.estimate for p in parts)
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


def property_results(
    record: PropertyValuation,
) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """
    Compute property equity and gains on acquisition and all reported costs.

    :param record: The property valuation and separately reported expenses.

    :returns: Net equity, gain over purchase price and gain over all costs, in PLN.
    """
    total_cost = record.documented_total_cost_pln
    if total_cost is None:
        components = _value(
            (
                record.purchase_price_pln,
                record.fit_out_pln,
                record.loan_insurance_pln,
                record.loan_interest_paid_pln,
            )
        )
        total_cost = None if components.partial else components.amount
    market = record.estimated_market_value_pln
    return (
        _difference(market, record.mortgage_debt_pln),
        _difference(market, record.purchase_price_pln),
        _difference(market, total_cost),
    )


def portfolio_totals(snapshot: PortfolioSnapshot) -> PortfolioTotals:
    """
    Combine dated values with one contribution per asset and explicit coverage.

    :param snapshot: The selected dated valuation.

    :returns: Known PLN subtotals and estimate or missing flags.
    """
    unavailable = Value(None, partial=True)
    holdings = snapshot.securities.holdings if snapshot.securities is not None else None
    accounts = {a.id: a for a in snapshot.securities.accounts} if snapshot.securities else {}
    positions = snapshot.cash.positions if snapshot.cash is not None else None
    cash = investable_cash = ikze_cash = unavailable
    if positions is not None:

        def balances(ikze: bool | None) -> Value:
            rows = [p for p in positions if ikze is None or (p.wrapper == "IKZE") == ikze]
            return _value(
                (p.value_pln for p in rows), estimate=any(p.estimate is True for p in rows)
            )

        cash, investable_cash, ikze_cash = balances(None), balances(False), balances(True)
    securities = investable_securities = ikze_securities = unavailable
    if holdings is not None:
        securities = _value(row.value_pln for row in holdings)
        investable_securities = _value(
            row.value_pln for row in holdings if accounts[row.account_id].wrapper != "IKZE"
        )
        ikze_securities = _value(
            row.value_pln for row in holdings if accounts[row.account_id].wrapper == "IKZE"
        )

    details = snapshot.details
    bonds = market = equity = zus = ppk = unavailable
    if details is not None:
        if details.retail_bond_lots is not None:
            bonds = _value(
                bond_pln(row.market_value, row.currency, details)
                for row in details.retail_bond_lots
            )
        properties = details.properties_reported
        if properties is not None:
            approximate = any(row.approximate for row in properties)
            market = _value(
                (row.estimated_market_value_pln for row in properties), estimate=approximate
            )
            equity = _value((property_results(row)[0] for row in properties), estimate=approximate)
        retirement = details.retirement
        if retirement is not None:
            if retirement.zus is not None:
                zus = _value((retirement.zus.total,))
            ppk_accounts = retirement.ppk_accounts
            if ppk_accounts is not None:
                ppk = _value(row.market_value_pln for row in ppk_accounts)

    return PortfolioTotals(
        cash,
        bonds,
        securities,
        market,
        equity,
        zus,
        ppk,
        _join(ikze_cash, ikze_securities),
        _join(investable_cash, bonds, investable_securities),
        _join(cash, bonds, securities, equity),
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
        if row.account_category == "exchange_traded"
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
        if abs(deposits.amount - deposited) > Decimal("0.01"):
            return None
        if abs(withdrawals.amount - withdrawn) > Decimal("0.01"):
            return None
    return BrokerageResult(ending.amount, deposits.amount, withdrawals.amount)
