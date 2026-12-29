# Portfolio Tracker

Lokalna aplikacja do ewidencji gotówki, papierów wartościowych, obligacji detalicznych,
nieruchomości i oszczędności emerytalnych. Pokazuje wyceny w PLN, udokumentowane zakupy i historię
zapisanych wycen.

## Uruchomienie lokalne

W katalogu repozytorium uruchom:

```bash
uv sync --locked
uv run streamlit run app.py
```

Otwórz <http://127.0.0.1:8501>. W **Ustawieniach** na pasku bocznym wybierz wspólną datę wyceny i
walutę prezentacji. Domyślna waluta to PLN. Pozostałe waluty korzystają z kursów zapisanych w
wycenie z danego dnia. Znak „—” oznacza, że nie ma podstawy do pokazania kwoty, np. brakuje kursu.
Salda i operacje źródłowe zachowują swoje waluty. Podgląd importu pokazuje sumy kontrolne w PLN.

Język wybierzesz z listy na dole ustawień.

## Podsumowanie portfela

U góry widać majątek netto oraz gotówkę i inwestycje poza IKZE. Jeśli obie wyceny są kompletne,
panel pokazuje zmianę od poprzedniej zapisanej daty. Zmiana obejmuje również wpłaty i wypłaty.

Struktura majątku netto obejmuje gotówkę, papiery wartościowe, obligacje i wartość nieruchomości po
odjęciu kredytów. Kwoty emerytalne oraz wynik rachunków maklerskich mają rozwijane szczegóły.
Historia pojawia się po zapisaniu co najmniej dwóch wycen.

## Model danych i architektura

[![Schemat tabel i kluczy obcych SQLite](docs/data-model.png)](docs/data-model.png)

[Otwórz model w draw.io](docs/data-model.drawio). Plik zawiera schemat tabel SQLite i osobny arkusz
pojęciowy pokazujący, jak dane źródłowe składają się na wycenę portfela.

- **Wycena** jest identyfikowana datą `as_of`. Poszczególne sekcje mają własne źródła i można je
  zapisać osobno. Nagłówek gotówki pozwala zapisać potwierdzony brak sald jako pustą sekcję. W
  starszej bazie nagłówek uzupełni się przy najbliższym zapisie.
- **Rachunek i pozycja** są zapisane na konkretną datę. Saldo ma też walutę, a pozycja papieru ma
  ISIN. Wiersz wyciągu maklerskiego jest przechowywany raz według rachunku, pliku i numeru wiersza.
  Łącznik przypisuje ten wiersz do odpowiednich wycen.
- **Szczegóły pozostałych aktywów** mają rekordy JSON walidowane przy imporcie. Klucze obce SQLite
  wiążą je z nagłówkiem wyceny. Pełne wersje zastąpionych wycen trafiają do archiwum korekt.
- **Kwoty i kursy** są zapisywane jako tekst dziesiętny i odczytywane jako `Decimal`. `NULL` oznacza
  brak wartości. Zapis wyceny lub korekty odbywa się w jednej transakcji.

`app.py` składa nawigację i ustawienia. W `src/portfolio_tracker/ui/` są widoki Streamlit i ich
formatowanie, a w `storage/` zapis oraz odczyt SQLite. Moduły w katalogu głównym pakietu opisują
dane, walidują import i liczą wycenę bez zależności od UI i SQLite. `backup.py` udostępnia kopie z
terminala.

## Import i korekty

1. W sekcji **Dane** otwórz **Import wyceny**, wybierz **Cały portfel** i wskaż `private/seed.json`
   lub nowy plik z datą wyceny.
2. Sprawdź kategorię, kwoty i datę w podglądzie, a następnie kliknij **Zapisz wycenę portfela**.
3. W **Papierach wartościowych** wyszukaj pozycję po nazwie, ISIN lub koncie. Wybierz wiersz, aby
   zobaczyć koszt nabycia, średnią cenę i udokumentowane zakupy. Widok **Według instrumentu** łączy
   pozycje o tym samym ISIN i pozwala wybrać konto w szczegółach. Daty zakupów pochodzą z rozliczeń.

Kolumna **Typ** pokazuje ETF, ETC albo akcje. **Ekspozycja** pokazuje główny rynek, branżę lub klasę
aktywów. Przy imporcie skorzystaj z pola `exposure`, np. `developed_markets`, `emerging_markets`,
`global_equities`, `us_equities`, `technology`, `bond`, `gold` lub `silver`. Jeśli ETF ma ogólną
etykietę `equity` albo brak etykiety, dashboard próbuje rozpoznać rynek lub temat na podstawie nazwy
funduszu.

W przypadku spółek wpisz w `exposure` sektor albo branżę, np. `technology`, `automotive`,
`metals_mining` lub odpowiadający im kod GICS w postaci tekstu. Zapisane wyceny mogą też korzystać z
lokalnego `private/stock-sectors.json` z mapą ISIN → kod sektora lub branży. Etykieta z wyceny ma
pierwszeństwo. Podsumowanie grupuje koszt nabycia, aktualną wartość i niezrealizowany wynik obecnych
pozycji w walucie prezentacji według głównej ekspozycji albo waluty notowania. Widok walut pokazuje
też udziały procentowe. Dla wyniku udział odnosi się do sumy bezwzględnych wyników dla
poszczególnych walut.

Kolejne pliki JSON przygotuj na podstawie źródłowych wyciągów i eksportów. W pliku podaj właściwą
datę wyceny. Brak danych oznacz `null`, a potwierdzony brak pozycji pustą listą. Pole
`brokerage_cash_flow_complete` ustaw na `true`, gdy plik ma pełną historię przepływów maklerskich od
początku inwestowania. Gotowe potwierdzenie podglądu zapisuje dane w `private/portfolio.sqlite3`.

Dla obligacji detalicznych podaj oznaczenie emisji w polu `series`, np. `COI0129`, oraz datę zakupu
w `purchase_date`. To samo pole przyjmuje datę wynikającą z terminu wykupu i okresu obligacji.

Aby skorygować istniejącą datę, pobierz jej edytowalną wycenę z widoku **Kopie zapasowe**, zmień
JSON i użyj **Import wyceny**. Zapis korekty wymaga zaznaczenia potwierdzenia. Poprzednia wersja
jest zapisywana w archiwum i trafia do kopii zapasowej.

## Kopia zapasowa

W widoku **Kopie zapasowe** pobierz cały portfel jako JSON. Możesz też wyeksportować kopię z
terminala i sprawdzić, jakie zawiera daty:

```bash
uv run python -m portfolio_tracker.backup export private/portfolio-backup.json
uv run python -m portfolio_tracker.backup restore private/portfolio-backup.json
```

Aby odtworzyć sprawdzoną kopię, użyj:

```bash
uv run python -m portfolio_tracker.backup restore private/portfolio-backup.json --commit
```

Odtwarzanie dodaje lub uzupełnia wyceny i przerywa operację przy konflikcie. Przechowuj kopie
portfela poza Gitem.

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
