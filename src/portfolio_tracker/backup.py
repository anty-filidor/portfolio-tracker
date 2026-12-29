"""Export or restore local portfolio backups from the terminal."""

import argparse
import sqlite3
from pathlib import Path

from portfolio_tracker.config import CONFIG
from portfolio_tracker.seed import SeedImportError
from portfolio_tracker.storage.portfolio import export_backup, preview_backup, restore_backup
from portfolio_tracker.storage.snapshots import SnapshotConflict


def main() -> None:
    """Handle a local backup command without displaying financial values."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=CONFIG.database_path)
    actions = parser.add_subparsers(dest="action", required=True)
    export = actions.add_parser("export", help="Write a new JSON backup file.")
    export.add_argument("file", type=Path)
    restore = actions.add_parser("restore", help="Preview or restore a JSON backup file.")
    restore.add_argument("file", type=Path)
    restore.add_argument("--commit", action="store_true", help="Restore the previewed backup.")
    args = parser.parse_args()
    try:
        if args.action == "export":
            if not args.database.is_file():
                parser.exit(1, "No portfolio database was found.\n")
            payload = export_backup(args.database)
            with args.file.open("xb") as output:
                output.write(payload)
            print("Local JSON backup saved.")
            return
        backup = preview_backup(args.file.read_bytes())
        if args.commit:
            print(f"Dates added or completed: {restore_backup(args.database, backup)}.")
        else:
            print(f"Dates in backup: {len(backup.snapshots)}.")
            for snapshot in backup.snapshots:
                print(snapshot.as_of.isoformat())
    except (SeedImportError, SnapshotConflict) as error:
        parser.exit(1, f"{error}\n")
    except FileExistsError:
        parser.exit(1, "The backup file already exists. Choose a new filename.\n")
    except (OSError, sqlite3.Error):
        parser.exit(1, "The local backup file or database could not be opened or saved.\n")


if __name__ == "__main__":
    main()
