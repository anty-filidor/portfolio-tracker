"""Import, read and back up confirmed portfolio snapshots."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from portfolio_tracker.assets import AssetDetails
from portfolio_tracker.cash import CashSnapshot, preview_cash_seed
from portfolio_tracker.securities import SecuritiesSnapshot, preview_securities_seed
from portfolio_tracker.securities_storage import (
    initialise_securities,
    read_securities_section,
    write_securities_section,
)
from portfolio_tracker.seed import SeedImportError, read_seed
from portfolio_tracker.storage import (
    SnapshotConflict,
    connect_database,
    ensure_snapshot,
    initialise_snapshots,
    read_cash_section,
    write_cash_section,
)

_SCHEMA = """
BEGIN;
CREATE TABLE IF NOT EXISTS detail_imports (
    as_of TEXT PRIMARY KEY NOT NULL REFERENCES snapshots(as_of),
    metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS detail_rows (
    as_of TEXT NOT NULL REFERENCES detail_imports(as_of),
    section TEXT NOT NULL,
    position INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (as_of, section, position)
);
CREATE TABLE IF NOT EXISTS snapshot_revisions (
    as_of TEXT NOT NULL REFERENCES snapshots(as_of),
    saved_at TEXT NOT NULL,
    previous TEXT NOT NULL,
    PRIMARY KEY (as_of, saved_at)
);
COMMIT;
"""
_ROW_SECTIONS = ("retail_bond_lots", "properties", "brokerage_cash_flow_benchmark_rows")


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


@dataclass(frozen=True)
class _Revision:
    saved_at: str
    previous: PortfolioSnapshot


@dataclass(frozen=True)
class PortfolioBackup:
    """A versioned local export of current and corrected snapshots."""

    format: Literal["portfolio-tracker-v1"]
    snapshots: tuple[PortfolioSnapshot, ...]
    revisions: tuple[_Revision, ...] = ()


_SNAPSHOT = TypeAdapter(PortfolioSnapshot)
_BACKUP = TypeAdapter(PortfolioBackup)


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


def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
    return (
        connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = ?", (name,)
        ).fetchone()
        is not None
    )


def _initialise(connection: sqlite3.Connection) -> None:
    initialise_snapshots(connection)
    initialise_securities(connection)
    connection.executescript(_SCHEMA)


def _dates(connection: sqlite3.Connection) -> list[date]:
    rows = connection.execute("SELECT as_of FROM snapshots ORDER BY as_of DESC")
    return [date.fromisoformat(row["as_of"]) for row in rows]


def list_portfolio_dates(path: Path) -> list[date]:
    """
    List the dates available across all saved sections, newest first.

    :param path: Path to the local database.

    :returns: The saved dates, including partially imported dates.
    """
    if not path.exists():
        return []
    with closing(connect_database(path)) as connection:
        return _dates(connection) if _table_exists(connection, "snapshots") else []


def _read_details(connection: sqlite3.Connection, as_of: date) -> AssetDetails | None:
    if not _table_exists(connection, "detail_imports"):
        return None
    key = (as_of.isoformat(),)
    header = connection.execute(
        "SELECT metadata FROM detail_imports WHERE as_of = ?", key
    ).fetchone()
    if header is None:
        return None
    document = json.loads(header["metadata"], parse_float=Decimal)
    rows = connection.execute(
        "SELECT section, data FROM detail_rows WHERE as_of = ? ORDER BY section, position", key
    )
    for row in rows:
        document[row["section"]].append(json.loads(row["data"], parse_float=Decimal))
    return AssetDetails.model_validate(document)


def _read(connection: sqlite3.Connection, as_of: date) -> PortfolioSnapshot | None:
    cash = read_cash_section(connection, as_of)
    securities = read_securities_section(connection, as_of)
    details = _read_details(connection, as_of)
    if cash is None and securities is None and details is None:
        return None
    return PortfolioSnapshot(as_of, cash, securities, details)


def read_portfolio(path: Path, as_of: date) -> PortfolioSnapshot | None:
    """
    Read all saved sections for a selected date from a consistent database view.

    :param path: Path to the local database.
    :param as_of: The valuation date.

    :returns: The assembled valuation, if present.
    """
    if not path.exists():
        return None
    with closing(connect_database(path)) as connection, connection:
        connection.execute("BEGIN")
        return _read(connection, as_of)


def list_portfolios(path: Path) -> list[PortfolioSnapshot]:
    """
    Load saved valuations newest first.

    :param path: Path to the local database.

    :returns: The saved valuations, including partially imported dates.
    """
    if not path.exists():
        return []
    with closing(connect_database(path)) as connection, connection:
        connection.execute("BEGIN")
        return [snapshot for day in _dates(connection) if (snapshot := _read(connection, day))]


def _write_details(connection: sqlite3.Connection, details: AssetDetails) -> bool:
    existing = _read_details(connection, details.as_of)
    if existing is not None:
        if existing == details:
            return False
        raise SnapshotConflict("Dla tej daty zapisano już inne dane pozostałych aktywów.")

    as_of = details.as_of.isoformat()
    ensure_snapshot(connection, as_of, details.source_workbook)
    document = details.model_dump(mode="json", by_alias=True)
    rows: list[tuple[str, str, int, str]] = []
    for key in _ROW_SECTIONS:
        if document[key] is not None:
            rows.extend((as_of, key, i, json.dumps(row)) for i, row in enumerate(document[key]))
            document[key] = []
    connection.execute(
        "INSERT INTO detail_imports (as_of, metadata) VALUES (?, ?)",
        (as_of, json.dumps(document)),
    )
    connection.executemany(
        "INSERT INTO detail_rows (as_of, section, position, data) VALUES (?, ?, ?, ?)", rows
    )
    return True


def _write(connection: sqlite3.Connection, snapshot: PortfolioSnapshot) -> bool:
    cash = snapshot.cash is not None and write_cash_section(connection, snapshot.cash)
    securities = snapshot.securities is not None and write_securities_section(
        connection, snapshot.securities
    )
    details = snapshot.details is not None and _write_details(connection, snapshot.details)
    return cash or securities or details


def _archive(connection: sqlite3.Connection, previous: PortfolioSnapshot, stamp: str) -> None:
    key = (previous.as_of.isoformat(), stamp)
    payload = _SNAPSHOT.dump_json(previous, by_alias=True).decode("utf-8")
    inserted = connection.execute(
        "INSERT INTO snapshot_revisions (as_of, saved_at, previous) VALUES (?, ?, ?) "
        "ON CONFLICT(as_of, saved_at) DO NOTHING",
        (*key, payload),
    )
    if inserted.rowcount == 0:
        existing = connection.execute(
            "SELECT previous FROM snapshot_revisions WHERE as_of = ? AND saved_at = ?", key
        ).fetchone()
        if _SNAPSHOT.validate_json(existing["previous"]) != previous:
            raise SnapshotConflict("Kopia zapasowa zawiera sprzeczną wersję korekty.")


def save_portfolio(
    path: Path, snapshot: PortfolioSnapshot, *, replace: PortfolioSnapshot | None = None
) -> bool:
    """
    Save the preview atomically. An authorised replacement archives the reviewed version.

    :param path: Path to the local database.
    :param snapshot: The confirmed import.
    :param replace: Exact stored valuation reviewed and confirmed for correction, if any.

    :returns: Whether any new records were committed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_database(path)) as connection, connection:
        _initialise(connection)
        connection.execute("BEGIN IMMEDIATE")
        if replace is not None:
            if _read(connection, snapshot.as_of) != replace:
                raise SnapshotConflict("Zapisana wycena zmieniła się. Sprawdź podgląd ponownie.")
            if snapshot.cash is None or snapshot.securities is None or snapshot.details is None:
                raise SnapshotConflict("Korekta wymaga pełnego pliku wyceny.")
            _archive(connection, replace, datetime.now(UTC).isoformat())
            tables = (
                "cash_balances",
                "security_positions",
                "securities_snapshot_operations",
                "securities_imports",
                "detail_rows",
                "detail_imports",
                "snapshot_accounts",
            )
            for table in tables:
                connection.execute(
                    f"DELETE FROM {table} WHERE as_of = ?", (snapshot.as_of.isoformat(),)
                )
        return _write(connection, snapshot)


def export_backup(path: Path) -> bytes:
    """
    Export dates, source evidence and archived corrections to local JSON.

    :param path: Path to the local database.

    :returns: A versioned backup with exact decimal strings.
    """
    snapshots: tuple[PortfolioSnapshot, ...] = ()
    revisions: tuple[_Revision, ...] = ()
    if path.exists():
        with closing(connect_database(path)) as connection, connection:
            connection.execute("BEGIN")
            snapshots = tuple(
                value for day in _dates(connection) if (value := _read(connection, day))
            )
            if _table_exists(connection, "snapshot_revisions"):
                rows = connection.execute(
                    "SELECT * FROM snapshot_revisions ORDER BY as_of, saved_at"
                )
                revisions = tuple(
                    _Revision(row["saved_at"], _SNAPSHOT.validate_json(row["previous"]))
                    for row in rows
                )
    return _BACKUP.dump_json(
        PortfolioBackup("portfolio-tracker-v1", snapshots, revisions), by_alias=True, indent=2
    )


def export_seed(snapshot: PortfolioSnapshot) -> bytes:
    """
    Export an editable file for an explicitly reviewed correction of this date.

    :param snapshot: A saved snapshot containing all import sections.

    :returns: The seed-format JSON with exact amounts and original evidence.
    """
    if snapshot.cash is None or snapshot.securities is None or snapshot.details is None:
        raise SeedImportError("Korekta wymaga pełnej wyceny.")
    document = snapshot.details.model_dump(mode="json", by_alias=True)
    document["cash_balances"] = [
        {
            "account_id": row.account_id,
            "currency": row.currency,
            "amount": str(row.amount) if row.amount is not None else None,
            "source": row.source,
        }
        for row in snapshot.cash.positions
    ]
    document["exchange_positions"] = [
        row.model_dump(mode="json") for row in snapshot.securities.holdings
    ]
    document["broker_operations"] = [
        row.model_dump(mode="json") for row in snapshot.securities.operations
    ]
    return json.dumps(document, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"


def preview_backup(content: bytes) -> PortfolioBackup:
    """
    Read a local backup file without changing the database.

    :param content: The backup file contents.

    :returns: The dates and archives in the validated backup.
    """
    try:
        backup = _BACKUP.validate_python(json.loads(content, parse_float=Decimal))
    except (UnicodeError, ValueError, ValidationError):
        raise SeedImportError("Plik nie jest poprawną kopią zapasową Portfolio Tracker.") from None
    dates = {row.as_of for row in backup.snapshots}
    if len(dates) != len(backup.snapshots) or any(
        row.previous.as_of not in dates for row in backup.revisions
    ):
        raise SeedImportError("Kopia zawiera powtórzone daty lub korekty bez bieżącej wyceny.")
    return backup


def restore_backup(path: Path, backup: PortfolioBackup) -> int:
    """
    Restore a previewed backup atomically without overwriting conflicting dates.

    :param path: Path to the destination database.
    :param backup: The confirmed backup.

    :returns: Number of dates where at least one section was written.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_database(path)) as connection, connection:
        _initialise(connection)
        connection.execute("BEGIN IMMEDIATE")
        count = sum(_write(connection, snapshot) for snapshot in backup.snapshots)
        for revision in backup.revisions:
            _archive(connection, revision.previous, revision.saved_at)
        return count
