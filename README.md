# Portfolio Tracker

Lokalna aplikacja do ewidencji majątku, operacji i okresowych wycen. Repozytorium zawiera wymagania
MVP. Pierwsza działająca część obsługuje podgląd, zapis i przegląd datowanych wycen gotówki.

## Uruchomienie lokalne

W katalogu repozytorium uruchom:

```bash
uv sync --locked
uv run streamlit run app.py
```

Otwórz <http://127.0.0.1:8501>. W widoku **Import gotówki** wybierz `private/seed.json`, sprawdź
podgląd i kliknij **Zapisz wycenę gotówki**. Zapisane wyceny są w `private/portfolio.sqlite3`. W
widoku **Gotówka** można je otwierać według daty.

## Środowisko deweloperskie

Wymagany jest `uv`. Projekt używa Pythona 3.12 domyślnie. Na macOS `uv` można zainstalować
poleceniem `brew install uv`.

Ustawienia Ruff, mypy i Prettier są w `.pc_config/`. Plik `.pre-commit-config.yaml` definiuje hooki,
a `pyproject.toml` deklaruje zależności Pythona.

```bash
uv sync --locked
uv run pre-commit install
uv run pre-commit run --all-files
```

Testy uruchamiaj poleceniem `uv run pytest`.

## Materiały startowe

- [Założenia projektu](docs/project-brief.md) obejmują zakres MVP, wymagania i reguły obliczeń.
- [Plan wdrożenia](docs/implementation-plan.md) opisuje kolejność prac i podział commitów.
- [AGENTS.md](AGENTS.md) zawiera instrukcje dla agentów pracujących w repozytorium.
- `private/context.md` opisuje dane bazowe, przyjęte uproszczenia i rzeczy pozostające do
  uzupełnienia.
- `private/seed.json` zawiera dane do pierwszego lokalnego importu.
- `private/sources/` zawiera arkusz i wyciągi źródłowe. Zachowaj je w oryginalnej postaci.

## Dane prywatne

Przechowuj rzeczywiste dane, bazy i eksporty w `private/`. Przed pierwszym commitem sprawdź
`git status --ignored --short` oraz `git diff --cached --name-only`. Jeśli powstanie repozytorium na
GitHubie, ustaw jego widoczność na prywatną. Przechowuj kopie zapasowe danych finansowych poza
repozytorium.
