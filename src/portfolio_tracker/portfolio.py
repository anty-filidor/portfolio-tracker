"""Assemble dated portfolio sections and editable valuation files."""

import json
from dataclasses import dataclass
from datetime import date

from portfolio_tracker.assets import AssetDetails
from portfolio_tracker.cash import CashSnapshot, SeedBalance, preview_cash_seed
from portfolio_tracker.securities import SecuritiesSnapshot, preview_securities_seed
from portfolio_tracker.seed import SeedImportError, read_seed


@dataclass(frozen=True)
class PortfolioSnapshot:
    """The sections available for one confirmed valuation date."""

    as_of: date
    cash: CashSnapshot | None
    securities: SecuritiesSnapshot | None
    details: AssetDetails | None

    def __post_init__(self) -> None:
        """Keep the identity of every section tied to the valuation date."""
        sections = [section for section in (self.cash, self.securities, self.details) if section]
        if not sections or any(section.as_of != self.as_of for section in sections):
            raise ValueError("Niepoprawna data lub brak danych wyceny.")

    def conflicts_with(self, incoming: "PortfolioSnapshot") -> bool:
        """
        Detect sections that would replace existing data.

        :param incoming: The newly previewed snapshot.

        :returns: Whether both snapshots contain a section with different contents.
        """
        return any(
            old is not None and new is not None and old != new
            for old, new in zip(
                (self.cash, self.securities, self.details),
                (incoming.cash, incoming.securities, incoming.details),
                strict=True,
            )
        )


def preview_portfolio(content: bytes) -> PortfolioSnapshot:
    """
    Validate all dashboard sections in one dated seed file.

    :param content: The seed JSON file contents.

    :returns: The complete preview, with any unknown values preserved.
    """
    details = read_seed(content, AssetDetails)
    fields = details.model_fields_set
    if not {"retail_bond_lots", "retirement"} <= fields or not fields.intersection(
        {"single_property", "properties"}
    ):
        raise SeedImportError(
            "Pełny import wymaga sekcji obligacji, nieruchomości i emerytury. "
            "Dla danych nieznanych podaj null."
        )
    return PortfolioSnapshot(
        details.as_of, preview_cash_seed(content), preview_securities_seed(content), details
    )


def export_seed(snapshot: PortfolioSnapshot) -> bytes:
    """
    Export an editable file for an explicitly reviewed correction of this date.

    :param snapshot: A saved snapshot containing all import sections.

    :returns: The seed-format JSON with exact amounts and original evidence.
    """
    if snapshot.cash is None or snapshot.securities is None or snapshot.details is None:
        raise SeedImportError("Korekta wymaga pełnej wyceny.")
    details = snapshot.details
    document = details.model_dump(mode="json", by_alias=True, exclude_defaults=True)
    document.setdefault("retail_bond_lots", None)
    if "property" not in document:
        document.setdefault("properties", None)
    document.setdefault("retirement", None)
    document["cash_balances"] = [
        SeedBalance(
            account_id=row.account_id, currency=row.currency, amount=row.amount, source=row.source
        ).model_dump(mode="json", exclude_defaults=True)
        for row in snapshot.cash.positions
    ]
    positions = []
    for row in snapshot.securities.holdings:
        position = row.model_dump(mode="json", exclude_defaults=True)
        for field, currency in (
            ("valuation_fx_pln", row.currency),
            ("cost_fx_pln_at_valuation", row.cost_currency),
        ):
            if getattr(row, field) == details.rate_for(currency):
                position.pop(field, None)
        positions.append(position)
    document["exchange_positions"] = positions
    if snapshot.securities.operations:
        document["broker_operations"] = [
            row.model_dump(mode="json", exclude_defaults=True)
            for row in snapshot.securities.operations
        ]
    return json.dumps(document, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
