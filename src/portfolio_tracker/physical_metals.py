"""Model purchases and dated valuations of physical precious metals."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StrictBool

from portfolio_tracker.seed import ISODate, NonEmpty, Rate

_NonNegativeMoney = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


def _period_start(period: str) -> date:
    """Return the earliest possible date in the supplied purchase period."""
    parts = period.split("-")
    parts.extend(["01"] * (3 - len(parts)))
    return date.fromisoformat("-".join(parts))


def _validate_period(period: str) -> str:
    """Validate a year, month or complete date without changing its precision."""
    _period_start(period)
    return period


_PurchasePeriod = Annotated[
    str, Field(pattern=r"^[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?$"), AfterValidator(_validate_period)
]


class PhysicalMetalHolding(BaseModel):
    """One bar or coin, or a lot purchased and valued together."""

    id: NonEmpty
    metal: Literal["gold", "silver", "platinum", "palladium"]
    kind: Literal["bar", "coin"]
    name: NonEmpty | None = None
    weight_g: Rate
    purchase_period: _PurchasePeriod | None = None
    purchase_price_pln: _NonNegativeMoney | None = None
    market_value_pln: _NonNegativeMoney | None = None
    valuation_date: ISODate | None = None
    valuation_source: NonEmpty | None = None
    approximate: StrictBool = True
    source: NonEmpty

    @property
    def purchase_period_start(self) -> date | None:
        """Return a date for chronology checks without inferring the purchase day."""
        return _period_start(self.purchase_period) if self.purchase_period is not None else None

    @property
    def gain_pln(self) -> Decimal | None:
        """Return the nominal gain on the held metal when both amounts are known."""
        if self.market_value_pln is None or self.purchase_price_pln is None:
            return None
        return self.market_value_pln - self.purchase_price_pln
