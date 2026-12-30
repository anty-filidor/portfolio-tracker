"""Persist explicit cash snapshots in a local SQLite database."""

import sqlite3
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path

from portfolio_tracker.cash import CashPosition, CashSnapshot
from portfolio_tracker.seed import SeedAccount

_SCHEMA = """
BEGIN;
CREATE TABLE IF NOT EXISTS snapshots (
    as_of TEXT PRIMARY KEY NOT NULL,
    source_workbook TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshot_accounts (
    as_of TEXT NOT NULL REFERENCES snapshots(as_of),
    account_id TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    wrapper TEXT,
    purpose TEXT,
    PRIMARY KEY (as_of, account_id)
);
CREATE TABLE IF NOT EXISTS cash_imports (
    as_of TEXT PRIMARY KEY NOT NULL REFERENCES snapshots(as_of),
    source_workbook TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cash_balances (
    as_of TEXT NOT NULL,
    account_id TEXT NOT NULL,
    currency TEXT NOT NULL,
    amount TEXT,
    fx_to_pln TEXT,
    source TEXT NOT NULL,
    PRIMARY KEY (as_of, account_id, currency),
    FOREIGN KEY (as_of, account_id) REFERENCES snapshot_accounts(as_of, account_id)
);
INSERT INTO cash_imports (as_of, source_workbook)
SELECT as_of, source_workbook FROM snapshots
WHERE EXISTS (SELECT 1 FROM cash_balances WHERE cash_balances.as_of = snapshots.as_of)
ON CONFLICT(as_of) DO NOTHING;
COMMIT;
"""


class SnapshotConflict(ValueError):
    """The selected date already has a different stored valuation."""


def connect_database(path: Path) -> sqlite3.Connection:
    """
    Open SQLite with foreign-key validation.

    :param path: Path to the local database.

    :returns: The connection, which the caller closes.
    """
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialise_snapshots(connection: sqlite3.Connection) -> None:
    """
    Create the shared snapshot tables and the cash schema.

    :param connection: A connection without an in-progress write.
    """
    connection.executescript(_SCHEMA)


def table_exists(connection: sqlite3.Connection, name: str) -> bool:
    """
    Check whether a table exists in the current database schema.

    :param connection: The current SQLite connection.
    :param name: The table name.

    :returns: Whether the table exists.
    """
    return (
        connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = ?", (name,)
        ).fetchone()
        is not None
    )


def ensure_snapshot(connection: sqlite3.Connection, as_of: str, source_workbook: str) -> None:
    """
    Attach a section to a date without replacing an existing snapshot header.

    :param connection: The transactional connection.
    :param as_of: The valuation date in ISO format.
    :param source_workbook: The provenance for a new snapshot header.
    """
    connection.execute(
        "INSERT INTO snapshots (as_of, source_workbook) VALUES (?, ?) "
        "ON CONFLICT(as_of) DO NOTHING",
        (as_of, source_workbook),
    )


def ensure_account(connection: sqlite3.Connection, as_of: str, account: SeedAccount) -> None:
    """
    Insert dated account metadata or check that another section already agrees with it.

    :param connection: The transactional connection.
    :param as_of: The valuation date in ISO format.
    :param account: The reported account metadata.
    """
    metadata = account.name, account.category, account.wrapper, account.purpose
    inserted = connection.execute(
        "INSERT INTO snapshot_accounts (as_of, account_id, name, category, wrapper, purpose) "
        "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(as_of, account_id) DO NOTHING",
        (as_of, account.id, *metadata),
    )
    if inserted.rowcount == 0:
        current = connection.execute(
            "SELECT name, category, wrapper, purpose FROM snapshot_accounts "
            "WHERE as_of = ? AND account_id = ?",
            (as_of, account.id),
        ).fetchone()
        if tuple(current) != metadata:
            raise SnapshotConflict("Dla tej daty zapisano już inne dane konta.")


def list_cash_snapshots(path: Path) -> list[date]:
    """
    List the dates with saved cash balances, newest first.

    :param path: Path to the local database.

    :returns: The available cash snapshot dates.
    """
    if not path.exists():
        return []
    with closing(connect_database(path)) as connection:
        if table_exists(connection, "cash_imports"):
            rows = connection.execute(
                "SELECT as_of FROM cash_imports ORDER BY as_of DESC"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT DISTINCT as_of FROM cash_balances ORDER BY as_of DESC"
            ).fetchall()
    return [date.fromisoformat(row["as_of"]) for row in rows]


def read_cash_section(connection: sqlite3.Connection, as_of: date) -> CashSnapshot | None:
    """Load the cash section in the supplied connection."""
    key = (as_of.isoformat(),)
    with_imports = table_exists(connection, "cash_imports")
    headers = "cash_imports" if with_imports else "snapshots"
    header = connection.execute(
        f"SELECT source_workbook FROM {headers} WHERE as_of = ?", key
    ).fetchone()
    if header is None:
        return None
    rows = connection.execute(
        """
        SELECT b.account_id, a.name, a.category, a.wrapper, a.purpose,
               b.currency, b.amount, b.fx_to_pln, b.source
        FROM cash_balances AS b
        JOIN snapshot_accounts AS a USING (as_of, account_id)
        WHERE b.as_of = ?
        ORDER BY b.account_id, b.currency
        """,
        key,
    )
    positions = tuple(
        CashPosition(
            account_id=row["account_id"],
            account_name=row["name"],
            account_category=row["category"],
            wrapper=row["wrapper"],
            purpose=row["purpose"],
            currency=row["currency"],
            amount=Decimal(row["amount"]) if row["amount"] is not None else None,
            fx_to_pln=Decimal(row["fx_to_pln"]) if row["fx_to_pln"] is not None else None,
            source=row["source"],
        )
        for row in rows
    )
    if not with_imports and not positions:
        return None
    return CashSnapshot(as_of, header["source_workbook"], positions)


def read_cash_snapshot(path: Path, as_of: date) -> CashSnapshot | None:
    """
    Read a saved cash valuation at the requested date.

    :param path: Path to the local database.
    :param as_of: The valuation date to load.

    :returns: The saved valuation, if present.
    """
    if not path.exists():
        return None
    with closing(connect_database(path)) as connection, connection:
        connection.execute("BEGIN")
        return read_cash_section(connection, as_of)


def save_cash_snapshot(path: Path, snapshot: CashSnapshot) -> bool:
    """
    Insert a cash snapshot atomically and protect an existing date from overwrites.

    :param path: Path to the local database.
    :param snapshot: A validated cash snapshot confirmed by the owner.

    :returns: True if inserted, or False for an identical replay.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_database(path)) as connection, connection:
        initialise_snapshots(connection)
        return write_cash_section(connection, snapshot)


def write_cash_section(connection: sqlite3.Connection, snapshot: CashSnapshot) -> bool:
    """
    Write the confirmed cash section within the caller's transaction.

    :param connection: A connection with the snapshot schema.
    :param snapshot: The confirmed cash valuation.

    :returns: Whether new rows were saved.
    """
    as_of = snapshot.as_of.isoformat()
    accounts = {position.account_id: position for position in snapshot.positions}

    ensure_snapshot(connection, as_of, snapshot.source_workbook)
    existing = read_cash_section(connection, snapshot.as_of)
    if existing is not None:
        if existing == snapshot:
            return False
        raise SnapshotConflict("Dla tej daty zapisano już inną wycenę gotówki.")

    connection.execute(
        "INSERT INTO cash_imports (as_of, source_workbook) VALUES (?, ?)",
        (as_of, snapshot.source_workbook),
    )
    for account_id, position in accounts.items():
        ensure_account(
            connection,
            as_of,
            SeedAccount(
                id=account_id,
                name=position.account_name,
                category=position.account_category,
                wrapper=position.wrapper,
                purpose=position.purpose,
            ),
        )
    connection.executemany(
        "INSERT INTO cash_balances (as_of, account_id, currency, amount, fx_to_pln, source) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            (
                as_of,
                position.account_id,
                position.currency,
                str(position.amount) if position.amount is not None else None,
                str(position.fx_to_pln) if position.fx_to_pln is not None else None,
                position.source,
            )
            for position in snapshot.positions
        ),
    )
    return True
