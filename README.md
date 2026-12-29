# Portfolio Tracker

Lokalna aplikacja do ewidencji gotówki, papierów wartościowych, obligacji detalicznych, kruszców
fizycznych, nieruchomości i oszczędności emerytalnych. Pokazuje wyceny w PLN, udokumentowane zakupy
i historię zapisanych wycen.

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

Kliknięcie napisu **Portfel** u góry paska bocznego otwiera podsumowanie. Przy uruchomieniu
aplikacja wybiera najnowszą pełną wycenę, jeśli jest dostępna. Daty z importem częściowym pozostają
dostępne na liście.

U góry widać majątek netto oraz gotówkę i inwestycje. Przełącznik **Uwzględnij IKZE** zmienia zakres
gotówki i inwestycji, także w ich historii. Majątek netto obejmuje IKZE. Jeśli obie wyceny są
kompletne, panel pokazuje zmianę od poprzedniej zapisanej daty wraz z wpłatami i wypłatami.

Struktura majątku netto obejmuje gotówkę, papiery wartościowe, obligacje, kruszce fizyczne i wartość
nieruchomości po odjęciu kredytów. Kwoty emerytalne oraz wynik rachunków maklerskich mają rozwijane
szczegóły. Historia pojawia się po zapisaniu co najmniej dwóch wycen.

## Kruszce fizyczne

Panel pokazuje poszczególne zakupy oraz łączny koszt, aktualną wartość i wynik niezrealizowany. W
opcjonalnej sekcji `physical_metals` zapisz osobny rekord dla każdej sztabki, monety lub partii.
Podaj `id`, `metal` (np. `gold`), `kind` (`bar` albo `coin`), wagę kruszcu w gramach (`weight_g`) i
źródło zakupu (`source`). `name` może zawierać np. nazwę monety. Pole `purchase_period` przyjmuje
rok, miesiąc albo pełną datę (`RRRR`, `RRRR-MM`, `RRRR-MM-DD`).

Kwoty w PLN wpisz w `purchase_price_pln` i `market_value_pln`. Do oszacowania wartości złota można
użyć
[ceny 1 g złota wyliczanej przez NBP](https://nbp.pl/statystyka-i-sprawozdawczosc/kursy/cena-zlota/).
Datę i źródło szacunku zachowaj w `valuation_date` i `valuation_source`. Kruszce wchodzą do majątku
netto oraz gotówki i inwestycji.

## Nieruchomości

Lista rozwijana pod tytułem pokazuje nieruchomości z wybranej daty. Karty poniżej pokazują sumę
wartości rynkowej i wartość po odjęciu kredytów dla wszystkich nieruchomości. W kluczu `properties`
możesz podać kilka rekordów, każdy z własnym `id` i opcjonalną nazwą `name` widoczną na liście.
Jeśli znasz miesiąc uzgodnienia ceny, podaj go w `price_agreed_month` w formacie `RRRR-MM`.

Widok pokazuje cenę zakupu, łączne koszty wykończenia i kredytu oraz datowany szacunek ceny
sprzedaży. Wynik po kosztach ma osobną kartę z kwotą oraz procentem względem łącznego kosztu zakupu,
wykończenia i kredytu. Kwota jest zielona przy zysku i czerwona przy stracie. Kapitał kredytu
finansuje cenę zakupu i jest już ujęty w tej cenie. Saldo kredytu pomniejsza wartość nieruchomości w
majątku netto. Wynik jest liczony przed podatkiem i kosztami sprzedaży.

Karta cen w okolicy pokazuje procentową zmianę mediany w zapisanej próbie podobnych transakcji oraz
link do mapy Geoportalu. W `valuation_basis` porównanie korzysta z `first_median_pln` i
`last_median_pln` oraz dat `period_start` i `period_end`. Dane opisują okres wskazany przy wyniku.

W nowej wycenie można podać wydatki łącznie w `fit_out_and_financing_costs_pln`. Do korekty o
inflację można opcjonalnie podać w rekordzie nieruchomości obiekt `cpi` z polami `from_month`,
`to_month` (oba `RRRR-MM`), `factor` i `source`. `factor` to skumulowany mnożnik za okres, np.
`"1.20"` dla wzrostu cen o 20%. Końcowy miesiąc odpowiada dacie szacunku. Wynik po inflacji jest
przybliżony, bo stosuje jeden mnożnik do całego kosztu od miesiąca zakupu. Źródłem CPI mogą być
[miesięczne wskaźniki GUS](https://stat.gov.pl/obszary-tematyczne/ceny-handel/wskazniki-cen/wskazniki-cen-towarow-i-uslug-konsumpcyjnych-pot-inflacja-/miesieczne-wskazniki-cen-towarow-i-uslug-konsumpcyjnych-od-1982-roku).

## Emerytura

Nagłówek pokazuje osobno zapis emerytalny ZUS oraz łączną wartość rachunków PPK. Pod nim są
szczegóły ZUS i poszczególnych rachunków PPK.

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

## Konfiguracja

Ustawienia aplikacji są w [config.json](src/portfolio_tracker/config.json). Plik określa ścieżkę
bazy, tolerancje porównań z sumami kontrolnymi, reguły ekspozycji papierów oraz wygląd wykresów i
tabel, domyślny język, walutę prezentacji i zakres IKZE. Reguły rozpoznawania funduszy są sprawdzane
w kolejności z pliku. Zmiany w konfiguracji wczytują się przy uruchomieniu aplikacji.

W pliku wyceny wpisujesz dane dla konkretnej daty, w tym kursy walut, sumy odniesienia, wydatki i
ewentualny współczynnik CPI.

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
początku inwestowania. Gotowe potwierdzenie podglądu zapisuje dane domyślnie w
`private/portfolio.sqlite3`.

Dla obligacji detalicznych podaj oznaczenie emisji w polu `series`, np. `COI0129`, oraz datę zakupu
w `purchase_date`. To samo pole przyjmuje datę wynikającą z terminu wykupu i okresu obligacji.

Aby skorygować istniejącą datę, pobierz jej edytowalną wycenę z widoku **Kopie zapasowe**, zmień
JSON i użyj **Import wyceny**. Zapis korekty wymaga zaznaczenia potwierdzenia. Poprzednia wersja
jest zapisywana w archiwum i trafia do kopii zapasowej.

### Pola wejściowego JSON-a

Każdy import ma `schema_version` (obecnie `1`), datę `as_of` w formacie `RRRR-MM-DD`,
`source_workbook` z nazwą dokumentu lub zestawu źródeł oraz listę `accounts`. Konto ma `id`, `name`
i `category`. Pozycje wskazują je po `account_id`. Kwoty i jednostki ułamkowe najlepiej zapisywać
jako tekst dziesiętny, np. `"123.45"`.

| Import              | Wymagane sekcje poza nagłówkiem                                                       |
| ------------------- | ------------------------------------------------------------------------------------- |
| Gotówka             | `cash_balances`                                                                       |
| Papiery wartościowe | `exchange_positions`                                                                  |
| Cały portfel        | `cash_balances`, `exchange_positions`, `retail_bond_lots`, `properties`, `retirement` |

Puste listy potwierdzają brak pozycji. W pełnym imporcie `retail_bond_lots`, `properties` lub
`retirement` mogą mieć wartość `null`, gdy brak danych dla całej sekcji. W wierszu gotówki możesz
pominąć nieznane `amount` lub podać `null`.

- Podaj wspólne kursy dla daty wyceny w `fx_rates_pln_per_unit`. Przelicznik PLN wynosi zawsze 1,
  więc możesz pominąć zarówno wpis `PLN` w mapie, jak i pole `default_currency`. Kursy pozycji
  `valuation_fx_pln` i `cost_fx_pln_at_valuation` podawaj, jeśli masz udokumentowany kurs inny niż
  wspólny lub danej waluty brakuje w mapie. Kurs historycznego przepływu ma własne pole `fx_to_pln`.
- Przy papierach wpisz `market_value_pln_rounded`, gdy dokument źródłowy podaje własną wycenę w PLN.
  Analogicznie `amount_pln` dla przepływu może pochodzić z rozliczenia. Zachowaj te kwoty, gdy są
  wartością ze źródła. Nie trzeba ich wyliczać do pliku.
- Przy obligacjach w nowych plikach wystarczy `nominal` z dokumentu albo `nominal_unit_price` wraz z
  `quantity`. Typ wynika z `series`. Pola `bond_type`, `issue_lot` i `term_years` nie są potrzebne.
- `broker_operations` dodaj, gdy masz źródłowy wykaz operacji. Pozycje z wyciągu opisują stan na
  dzień wyceny, a wykaz operacji dokumentuje m.in. zakupy. `reconciliation_reference` jest
  opcjonalną kontrolą wyniku i sum przy imporcie. `broker_statement_totals` i `caveats` są
  opcjonalnymi metadanymi źródłowymi.
- W `retirement.ppk` podaj osobny rekord dla każdego rachunku. W polu `gain_pln` możesz zapisać
  wynik podany przez instytucję PPK obok `market_value_pln` i daty `observation_date`. Pole `name`
  może zawierać nazwę pracodawcy lub rachunku. Jeśli dołączasz późniejszy raport PPK do
  wcześniejszej wyceny portfela, wpisz jego rzeczywistą datę w `observation_date`, nazwę dokumentu w
  `source` i ustaw `include_later_observation` na `true`. Podsumowanie oznacza datę dołączonego
  raportu.

Import przyjmuje również starsze pliki z `property` dla pojedynczej nieruchomości i
`purchase_date_inferred` dla daty zakupu obligacji. Eksport edytowalny pomija pola domyślne i kursy,
które może odtworzyć z mapy wyceny. Pełna kopia zapasowa obejmuje także archiwum korekt.

Przykładowy osobny import jednego salda w PLN.

```json
{
  "schema_version": 1,
  "as_of": "2025-01-31",
  "source_workbook": "przyklad.pdf",
  "accounts": [{ "id": "reserve", "name": "Rezerwa", "category": "cash" }],
  "cash_balances": [
    { "account_id": "reserve", "currency": "PLN", "amount": "123.45", "source": "przyklad.pdf" }
  ]
}
```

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
