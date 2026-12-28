"""Persist holdings and link dated snapshots to their broker evidence."""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from portfolio_tracker.securities import BrokerOperation, Holding, SecuritiesSnapshot
from portfolio_tracker.seed import SeedAccount
from portfolio_tracker.storage import (
    SnapshotConflict,
    connect_database,
    ensure_account,
    ensure_snapshot,
    initialise_snapshots,
)

_SCHEMA = """
BEGIN;
CREATE TABLE IF NOT EXISTS securities_imports (
    as_of TEXT PRIMARY KEY NOT NULL REFERENCES snapshots(as_of),
    source_workbook TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS security_positions (
    as_of TEXT NOT NULL REFERENCES securities_imports(as_of),
    account_id TEXT NOT NULL,
    isin TEXT NOT NULL,
    instrument_name TEXT NOT NULL,
    instrument_type TEXT NOT NULL,
    exposure TEXT,
    quantity TEXT,
    currency TEXT NOT NULL,
    market_value TEXT,
    mean_purchase_price TEXT,
    cost_basis TEXT,
    cost_currency TEXT,
    cost_basis_quality TEXT,
    cost_fx_pln_at_valuation TEXT,
    valuation_fx_pln TEXT,
    market_value_pln_rounded TEXT,
    source TEXT NOT NULL,
    PRIMARY KEY (as_of, account_id, isin),
    FOREIGN KEY (as_of, account_id) REFERENCES snapshot_accounts(as_of, account_id)
);
CREATE TABLE IF NOT EXISTS broker_operations (
    operation_id INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL,
    operation_date TEXT NOT NULL,
    title TEXT NOT NULL,
    details TEXT,
    currency TEXT NOT NULL,
    amount TEXT,
    fee TEXT,
    fee_currency TEXT,
    source_file TEXT NOT NULL,
    source_row INTEGER NOT NULL,
    UNIQUE (account_id, source_file, source_row)
);
CREATE TABLE IF NOT EXISTS securities_snapshot_operations (
    as_of TEXT NOT NULL REFERENCES securities_imports(as_of),
    operation_id INTEGER NOT NULL REFERENCES broker_operations(operation_id),
    PRIMARY KEY (as_of, operation_id)
);
COMMIT;
"""


def _has_schema(connection: sqlite3.Connection) -> bool:
    """Detect the securities tables in a database that may contain only cash."""
    return (
        connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'securities_imports'"
        ).fetchone()
        is not None
    )


def list_securities_snapshots(path: Path) -> list[date]:
    """
    Find the dates with saved securities valuations, newest first.

    :param path: Path to the local database.

    :returns: The available dates.
    """
    if not path.exists():
        return []
    with closing(connect_database(path)) as connection:
        if not _has_schema(connection):
            return []
        rows = connection.execute("SELECT as_of FROM securities_imports ORDER BY as_of DESC")
        return [date.fromisoformat(row["as_of"]) for row in rows]


def read_securities_section(
    connection: sqlite3.Connection, as_of: date
) -> SecuritiesSnapshot | None:
    """Load the securities section in the supplied connection."""
    if not _has_schema(connection):
        return None
    key = (as_of.isoformat(),)
    header = connection.execute(
        "SELECT source_workbook FROM securities_imports WHERE as_of = ?", key
    ).fetchone()
    if header is None:
        return None
    holding_rows = connection.execute(
        "SELECT * FROM security_positions WHERE as_of = ? ORDER BY account_id, isin", key
    )
    holdings = tuple(Holding.model_validate(dict(row)) for row in holding_rows)
    operation_rows = connection.execute(
        """
        SELECT o.* FROM broker_operations AS o
        JOIN securities_snapshot_operations AS s USING (operation_id)
        WHERE s.as_of = ?
        ORDER BY o.account_id, o.source_file, o.source_row
        """,
        key,
    )
    operations = tuple(BrokerOperation.model_validate(dict(row)) for row in operation_rows)
    used_accounts = {row.account_id for row in holdings} | {row.account_id for row in operations}
    account_rows = connection.execute(
        "SELECT account_id AS id, name, category, wrapper, purpose FROM snapshot_accounts "
        "WHERE as_of = ? ORDER BY account_id",
        key,
    )
    accounts = tuple(
        SeedAccount.model_validate(dict(row)) for row in account_rows if row["id"] in used_accounts
    )
    return SecuritiesSnapshot(as_of, header["source_workbook"], accounts, holdings, operations)


def read_securities_snapshot(path: Path, as_of: date) -> SecuritiesSnapshot | None:
    """
    Read a confirmed securities valuation.

    :param path: Path to the local database.
    :param as_of: Valuation date of the selected snapshot.

    :returns: The saved securities snapshot, if present.
    """
    if not path.exists():
        return None
    with closing(connect_database(path)) as connection:
        return read_securities_section(connection, as_of)


def _ensure_operation(connection: sqlite3.Connection, operation: BrokerOperation) -> int:
    """Store a source row once and verify any replay before linking it."""
    inserted = connection.execute(
        """
        INSERT INTO broker_operations (
            account_id, operation_date, title, details, currency, amount, fee, fee_currency,
            source_file, source_row
        ) VALUES (
            :account_id, :operation_date, :title, :details, :currency, :amount, :fee, :fee_currency,
            :source_file, :source_row
        ) ON CONFLICT(account_id, source_file, source_row) DO NOTHING
        RETURNING operation_id
        """,
        operation.model_dump(mode="json"),
    ).fetchone()
    if inserted is not None:
        return int(inserted["operation_id"])
    stored = connection.execute(
        "SELECT * FROM broker_operations "
        "WHERE account_id = ? AND source_file = ? AND source_row = ?",
        operation.source_key,
    ).fetchone()
    if BrokerOperation.model_validate(dict(stored)) != operation:
        raise SnapshotConflict("Zapisany wiersz źródłowy zawiera inną operację.")
    return int(stored["operation_id"])


def save_securities_snapshot(path: Path, snapshot: SecuritiesSnapshot) -> bool:
    """
    Save a confirmed securities section atomically alongside other asset categories.

    :param path: Path to the local database.
    :param snapshot: Securities valuation and source operations confirmed by the owner.

    :returns: True if inserted, or False for an identical replay.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_database(path)) as connection, connection:
        initialise_snapshots(connection)
        initialise_securities(connection)
        return write_securities_section(connection, snapshot)


def initialise_securities(connection: sqlite3.Connection) -> None:
    """
    Create the securities tables alongside the shared snapshot tables.

    :param connection: A connection without an in-progress write.
    """
    connection.executescript(_SCHEMA)
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        for table, additions in (
            ("security_positions", ("cost_fx_pln_at_valuation",)),
            ("broker_operations", ("fee", "fee_currency")),
        ):
            columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
            for column in additions:
                if column not in columns:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")


def write_securities_section(connection: sqlite3.Connection, snapshot: SecuritiesSnapshot) -> bool:
    """
    Write confirmed securities records within the caller's transaction.

    :param connection: A connection with the securities schema.
    :param snapshot: The confirmed securities valuation and operations.

    :returns: Whether new rows were saved.
    """
    as_of = snapshot.as_of.isoformat()
    ensure_snapshot(connection, as_of, snapshot.source_workbook)
    inserted = connection.execute(
        "INSERT INTO securities_imports (as_of, source_workbook) VALUES (?, ?) "
        "ON CONFLICT(as_of) DO NOTHING",
        (as_of, snapshot.source_workbook),
    )
    if inserted.rowcount == 0:
        if read_securities_section(connection, snapshot.as_of) == snapshot:
            return False
        raise SnapshotConflict("Dla tej daty zapisano już inną wycenę papierów wartościowych.")

    for account in snapshot.accounts:
        ensure_account(connection, as_of, account)
    connection.executemany(
        """
        INSERT INTO security_positions (
            as_of, account_id, isin, instrument_name, instrument_type, exposure, quantity,
            currency, market_value, mean_purchase_price, cost_basis, cost_currency,
            cost_basis_quality, cost_fx_pln_at_valuation, valuation_fx_pln,
            market_value_pln_rounded, source
        ) VALUES (
            :as_of, :account_id, :isin, :instrument_name, :instrument_type, :exposure,
            :quantity, :currency, :market_value, :mean_purchase_price, :cost_basis,
            :cost_currency, :cost_basis_quality, :cost_fx_pln_at_valuation, :valuation_fx_pln,
            :market_value_pln_rounded, :source
        )
        """,
        ({"as_of": as_of, **row.model_dump(mode="json")} for row in snapshot.holdings),
    )
    connection.executemany(
        "INSERT INTO securities_snapshot_operations (as_of, operation_id) VALUES (?, ?)",
        ((as_of, _ensure_operation(connection, row)) for row in snapshot.operations),
    )
    return True
