# Portfolio tracker — agent instructions

## Session start

Read [README.md](README.md) for setup and the [project brief](docs/project-brief.md) for product
work. Agree on major architectural changes with the owner before implementing them.

## Language

Use British English for code, comments, docstrings, commits, and English documentation. Prefer ASCII
in source prose and preserve Unicode in Polish UI text and imported data.

## Code style

- Use 100-character lines, sorted absolute imports, and type hints on every function signature.
- Keep short docstrings on one line. Start multiline summaries on the next line. Document each
  parameter with `:param name:` and non-`None` results with `:returns:` after a blank line.
- Use `pathlib.Path` and explicit UTF-8 for project text. For imports, use the known source encoding
  and report decoding errors.

## Tools

| Task                          | Command                                        |
| ----------------------------- | ---------------------------------------------- |
| Set up the Python environment | `uv sync --locked`                             |
| Add a dependency              | `uv add <package>` or `uv add --dev <package>` |
| Run Python or tests           | `uv run python` or `uv run pytest`             |
| Install Git hooks             | `uv run pre-commit install`                    |

Use `uv` for all Python commands and commit `uv.lock`. Tool settings live in `.pc_config/`.

## Git workflow

1. Use `git mv` for tracked renames.
2. Before each commit, refresh the data model as described below.
3. Before each commit, run `uv run pre-commit run --files <changed-files>`. Review any fixes and
   rerun the checks. For a full sweep, use `uv run pre-commit run --all-files`.
4. Commit coherent changes as soon as checks pass. Use one short imperative subject line.

## Data model

For each change, check [data-model.drawio](docs/data-model.drawio) against the SQLite schema and the
portfolio records. Update the affected pages and re-export the first page to
[data-model.png](docs/data-model.png), which the README embeds. Commit any changed diagram files
with the change they document. An identical export needs no PNG diff.

To re-export on macOS, run:

```bash
"/Applications/draw.io.app/Contents/MacOS/draw.io" --export --format png --scale 1.5 \
  --output docs/data-model.png docs/data-model.drawio
```

## Validation and tests

- Validate external inputs explicitly and give actionable errors. Reserve `assert` for tests.
- Write plain pytest functions with synthetic fixtures. Use `tmp_path` for filesystem tests and
  `unittest.mock.Mock` when mocking collaborators.

## Private data

- Keep `private/`, financial inputs, derived outputs, databases, and credentials out of Git and
  logs. Inspect staged files before the initial commit and default new remotes to private.
- Read `private/context.md` and `private/seed.json` locally. Preserve source workbooks, PDFs, and
  CSVs. The owner may explicitly share data with ChatGPT or Codex.
