# Portfolio tracker — agent instructions

## Development workflow

- Read [README.md](README.md) at the start of a session. Consult the
  [project brief](docs/project-brief.md) before working on product behaviour.
- Agree on major architectural decisions with the owner before implementing them.
- Use `uv` for Python, environments, dependencies and project commands. Run `uv sync --locked` to
  set up the environment, `uv add` or `uv add --dev` to change dependencies, and `uv run` to execute
  Python, tests and checks. Keep `uv.lock` in Git.
- Follow the tool settings in `.pc_config/` and the hooks in `.pre-commit-config.yaml`. Install
  local hooks with `uv run pre-commit install`. Before committing, run
  `uv run pre-commit run --files <changed-files>` with the paths you intend to commit. Use
  `uv run pre-commit run --all-files` for a repository-wide check. Review any hook fixes and rerun
  the checks before committing.
- Commit small, coherent changes as soon as their checks pass. Use a short imperative subject for
  commit messages.
- Write pytest tests as plain functions. Use synthetic fixtures, `tmp_path` for filesystem tests and
  `unittest.mock.Mock` when a collaborator needs to be mocked. Run `uv run pytest` once tests are
  present.

## Python style

- Use British English in comments, docstrings, commit messages and English-language documentation.
  Prefer ASCII in source prose where it reads naturally. Preserve Polish spelling in user-facing
  text and preserve Unicode in imported data.
- Follow Ruff's 100-character line length and import sorting. Use absolute imports and annotate
  function parameters and return types, including `-> None` where applicable.
- Keep short docstrings on one line. For longer docstrings, place the summary on the line after the
  opening quotes and use Sphinx reStructuredText fields to explain each parameter and any returned
  value. Use `:param name:` and `:returns:`, with a blank line before the return field. Keep type
  information in annotations.
- Use `pathlib.Path` for filesystem paths. Specify `encoding="utf-8"` when opening project text
  files. For evidence imports, use the known source encoding and report decoding failures.
- Validate external inputs with explicit checks and helpful errors. Reserve `assert` for tests and
  omit private input values from logs.

## Working with private data

- Treat everything in `private/` as confidential and keep it out of Git. The same applies to actual
  holdings, transactions, cash balances, statements, screenshots, account numbers, credentials,
  database files and derived outputs stored elsewhere. Use synthetic data in examples and tests.
- Work with private data locally. The owner can explicitly provide data to ChatGPT or Codex for
  import, maintenance and analysis.
- Preserve the original workbook, PDFs and CSVs. Read `private/context.md` and `private/seed.json`
  locally when work requires baseline figures, unresolved data, reconciliation totals or source
  mappings.
- If you create a remote repository, make it private by default. Inspect staged files for private
  data before the initial commit.
