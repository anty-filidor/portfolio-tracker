# Portfolio Tracker

A local, single-user portfolio tracker for cash, securities, Polish retail government bonds,
physical precious metals, property and retirement savings. Streamlit serves the dashboard and SQLite
stores dated valuations.

## Run locally

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12 or later.

```bash
uv sync --locked
uv run --locked streamlit run app.py
```

Open <http://127.0.0.1:8501>. The app starts in Polish. Choose English at the bottom of the sidebar
settings, where you can also set the shared valuation date and display currency.

## Import and back up

- Use **Import valuation** (_Import wyceny_) to preview and save a dated JSON file. Import the whole
  portfolio or update cash or securities separately. Copy the
  [synthetic portfolio template](docs/portfolio.example.json) to `private/` to prepare a new
  valuation. Keep unknown amounts as `null` and use an empty list for a section confirmed to have no
  positions. Enter shared FX rates once and omit the implied PLN rate. Use either a bond's total
  nominal value or its unit nominal value and quantity. Keep reported overrides when they differ
  from the calculated amounts.
- Set a stock's `exposure` in its `exchange_positions` entry. Use a sector or industry name such as
  `technology` or `automotive`, or a GICS code as a string.
- To correct a saved date, download its editable JSON from **Backups** (_Kopie zapasowe_), edit it
  and confirm the correction during import. The previous version is archived.
- **Backups** also exports the complete portfolio with its correction history. From the terminal,
  run the export and preview commands below. Add `--commit` to apply the restore.

```bash
uv run --locked python -m portfolio_tracker.backup export private/portfolio-backup.json
uv run --locked python -m portfolio_tracker.backup restore private/portfolio-backup.json
```

The default database is `private/portfolio.sqlite3`. Keep source files, valuation inputs and exports
in the Git-ignored `private/` directory and store backup copies outside the repository.

## Data model

[![SQLite tables, primary keys and relationships](docs/data-model.png)](docs/data-model.png)

The [editable draw.io model](docs/data-model.drawio) includes the SQLite schema and a second page
showing how source data forms a portfolio valuation.

- Each snapshot is keyed by `as_of` and may have separate cash, securities and asset detail imports.
  Balances are keyed by date, account and currency. Security positions are keyed by date, account
  and ISIN. Statement operations are stored once and linked to the relevant snapshots.
- Asset details include validated JSON for holdings such as property, retail bonds and physical
  metals. Exchange rates and retirement records belong to the dated valuation. Financial values are
  stored as decimal text and read as `Decimal`.
- Net worth uses property equity after mortgage debt. **Include IKZE** applies to both headline
  values, their history and the net worth breakdown. ZUS, PPK and IKZE balances are shown separately
  in **Retirement and IKZE**.

## Repository layout

```text
.
├── app.py                       Streamlit entry point and shared settings
├── src/portfolio_tracker/       Domain records and JSON validation
│   ├── ui/                      Views, charts, translations and display formatting
│   ├── storage/                 SQLite schema, imports, queries and revisions
│   ├── valuation.py             Portfolio totals and financial calculations
│   ├── config.json              App defaults and display rules
│   └── backup.py                Backup command-line interface
├── tests/                       Synthetic fixtures and application tests
├── docs/                        Data model, project brief and synthetic JSON template
├── .pc_config/                  Linting, typing, formatting and test configuration
├── .pre-commit-config.yaml       Checks run by Git hooks
├── pyproject.toml               Package metadata and dependencies
├── uv.lock                      Locked dependency versions
└── private/                     Local data and source documents (Git-ignored)
```

## Development

```bash
uv run --locked pre-commit install
uv run --locked pre-commit run --all-files
```

See the [project brief](docs/project-brief.md) for calculation rules and [AGENTS.md](AGENTS.md) for
the development workflow.
