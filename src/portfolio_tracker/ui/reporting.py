"""Convert PLN valuations for display using their own dated exchange rates."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from portfolio_tracker.portfolio import PortfolioSnapshot
from portfolio_tracker.ui.formatting import pln_text
from portfolio_tracker.ui.i18n import tr


@dataclass(frozen=True)
class ReportingCurrency:
    """The selected display currency and its PLN rate on the valuation date."""

    code: str = "PLN"
    pln_per_unit: Decimal | None = Decimal(1)

    def convert(self, amount_pln: Decimal | None) -> Decimal | None:
        """Convert a known PLN amount when the dated rate is available."""
        if amount_pln is None or self.pln_per_unit is None:
            return None
        return amount_pln if self.pln_per_unit == 1 else amount_pln / self.pln_per_unit

    def money(self, amount_pln: Decimal | None) -> str:
        """Format the converted amount with its currency code."""
        value = self.convert(amount_pln)
        return f"{pln_text(value)} {self.code}" if value is not None else "—"

    def label(self, message: str, **values: object) -> str:
        """Translate a label with the display currency code."""
        return tr(message, currency=self.code, **values)


def valuation_rates(snapshot: PortfolioSnapshot | None) -> dict[str, Decimal]:
    """
    Take rates from the saved snapshot and supplement scoped imports with consistent rates.

    :param snapshot: The selected valuation, when saved.

    :returns: The available currency rates in PLN per unit.
    """
    rates = {"PLN": Decimal(1)}
    if snapshot is None:
        return rates

    observations: dict[str, set[Decimal]] = defaultdict(set)
    if snapshot.cash is not None:
        for cash in snapshot.cash.positions:
            if cash.fx_to_pln is not None and cash.fx_to_pln > 0:
                observations[cash.currency].add(cash.fx_to_pln)
    if snapshot.securities is not None:
        for holding in snapshot.securities.holdings:
            if holding.valuation_fx_pln is not None:
                observations[holding.currency].add(holding.valuation_fx_pln)
            if holding.cost_currency is not None and holding.cost_fx_pln_at_valuation is not None:
                observations[holding.cost_currency].add(holding.cost_fx_pln_at_valuation)
    rates.update({code: next(iter(seen)) for code, seen in observations.items() if len(seen) == 1})
    if snapshot.details is not None:
        rates.update(
            {
                code: rate
                for code, rate in snapshot.details.fx_rates_pln_per_unit.items()
                if rate is not None
            }
        )
    rates["PLN"] = Decimal(1)
    return rates
