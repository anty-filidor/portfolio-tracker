"""Translate application labels without altering imported data."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal

from portfolio_tracker.config import CONFIG

type Language = Literal["pl", "en"]

LANGUAGE_NAMES: dict[Language, str] = {"pl": "Polski", "en": "English"}
_LANGUAGE: ContextVar[Language] = ContextVar(
    "dashboard_language", default=CONFIG.display.default_language
)

_ENGLISH = {
    # Navigation and shared labels.
    "Portfel": "Portfolio",
    "Dane": "Data",
    "Ustawienia": "Settings",
    "Widok": "View",
    "Podsumowanie portfela": "Portfolio overview",
    "Gotówka": "Cash",
    "Papiery wartościowe": "Securities",
    "Kruszce fizyczne": "Physical precious metals",
    "Obligacje detaliczne": "Retail government bonds",
    "Nieruchomości": "Property",
    "Emerytura": "Retirement",
    "Import wyceny": "Import valuation",
    "Kopie zapasowe": "Backups",
    "Data wyceny": "Valuation date",
    "Waluta prezentacji": "Display currency",
    "Brak kursu": "Missing exchange rate",
    "Brak kursu {currency} dla wybranej daty.": "No {currency} rate for the selected date.",
    "Każda wycena korzysta z kursu zapisanego dla jej daty.": (
        "Each valuation uses the exchange rate saved for its date."
    ),
    "Zakres": "Scope",
    "Cały portfel": "Entire portfolio",
    "Kategoria": "Category",
    "Konto": "Account",
    "Konta": "Accounts",
    "Typ konta": "Account type",
    "Zwykłe": "Standard",
    "Bez osłony": "Unwrapped",
    "Brak oznaczenia": "Unspecified",
    "Wszystkie": "All",
    "Waluta": "Currency",
    "Kurs do PLN": "PLN per currency unit",
    "Wartość w PLN": "Value in PLN",
    "Wartość w {currency}": "Value in {currency}",
    "Źródło": "Source",
    "Szacunek": "Estimate",
    "Tak": "Yes",
    "Nie": "No",
    "Brak danych": "No data",
    "Częściowy szacunek": "Partial estimate",
    "Częściowa": "Partial",
    "Dostępna": "Available",
    "Pozycja": "Item",
    "Jednostki": "Units",
    "Typ": "Type",
    "Wartość": "Value",
    "Data": "Date",
    "Sprawdź dane w pliku.": "Check the data in the file.",
    "Brak zapisanych wycen. Otwórz Import wyceny.": "No saved valuations. Open Import valuation.",
    "Brak zapisanych wycen. Otwórz Import wyceny i wybierz plik JSON.": (
        "No saved valuations. Open Import valuation and choose a JSON file."
    ),
    "Brak danych z tej kategorii dla wybranej daty.": (
        "This category has no data for the selected date."
    ),
    "Nie udało się otworzyć lub zapisać lokalnej bazy danych.": (
        "Could not open or write to the local database."
    ),
    # Portfolio totals and history.
    "Majątek netto": "Net worth",
    "Uwzględnij IKZE": "Include IKZE",
    "Gotówka i inwestycje bez IKZE": "Cash and investments excluding IKZE",
    "Gotówka i inwestycje z IKZE": "Cash and investments including IKZE",
    "Gotówka, obligacje detaliczne, papiery wartościowe i kruszce fizyczne.": (
        "Cash, retail bonds, securities and physical precious metals."
    ),
    "Nieruchomości (wartość rynkowa)": "Property (market value)",
    "Emerytura (PPK)": "Retirement (PPK)",
    "Wynik rachunków maklerskich": "Brokerage performance",
    "Do porównania potrzebna jest wycena i pełna historia przepływów zewnętrznych.": (
        "This comparison requires a valuation and a complete history of external cash flows."
    ),
    "Wynik względem nieoprocentowanej gotówki": "Gain versus zero-interest cash",
    "Wartość rachunków z gotówką": "Account value including cash",
    "Wpłaty zewnętrzne": "External deposits",
    "Wypłaty zewnętrzne": "External withdrawals",
    "Wynik przed ulgami podatkowymi i przyszłymi kosztami wyjścia.": (
        "Gain before tax relief and future exit costs."
    ),
    "Historia wycen": "Valuation history",
    "Zapisane wyceny": "Saved valuations",
    "Struktura majątku netto": "Net worth breakdown",
    "Nieruchomości po odjęciu kredytów": "Property equity after mortgages",
    "Zmiana od {day} obejmuje zmiany wycen, wpłaty i wypłaty.": (
        "Change since {day} includes valuation changes, deposits and withdrawals."
    ),
    "Emerytura i IKZE": "Retirement and IKZE",
    "IKZE jest częścią majątku netto. ZUS i PPK są wykazane osobno.": (
        "IKZE is included in net worth. ZUS and PPK are shown separately."
    ),
    "Majątek netto ({currency})": "Net worth ({currency})",
    "Status wyceny": "Valuation status",
    "Zapis emerytalny ZUS": "ZUS pension record",
    "Środki emerytalne PPK": "PPK retirement assets",
    "PPK według późniejszych raportów · {dates}": "PPK from later reports · {dates}",
    # Cash and securities.
    "Wartość gotówki": "Cash value",
    "W tej wycenie zapisano brak sald gotówki.": "This valuation records no cash balances.",
    "Znana wartość gotówki": "Known cash value",
    "Liczba pozycji bez wyceny w {currency}: {count}.": (
        "Positions without a valuation in {currency}: {count}."
    ),
    "Saldo": "Balance",
    "Udział walut w rezerwie gotówkowej": "Currency mix of the cash reserve",
    "Salda osobiste i maklerskie według wartości w {currency}.": (
        "Personal and brokerage cash balances by value in {currency}."
    ),
    "Udział w rezerwie": "Share of reserve",
    "Brak dodatnich, wycenionych sald gotówki w tej wycenie.": (
        "This valuation has no positive cash balances with a known value."
    ),
    "Udziały obejmują tylko salda z dostępną wyceną.": (
        "Shares cover balances with a known value."
    ),
    "Import gotówki": "Import cash",
    "Zapisz wycenę gotówki": "Save cash valuation",
    "Wycena zapisana. Możesz ją otworzyć w widoku Gotówka.": (
        "Valuation saved. You can reopen it in Cash."
    ),
    "Akcje": "Shares",
    "Złoto": "Gold",
    "Srebro": "Silver",
    "Ekspozycja": "Exposure",
    "Kruszce": "Precious metals",
    "Kruszce · złoto": "Precious metals · gold",
    "Kruszce · srebro": "Precious metals · silver",
    "Rynki rozwinięte": "Developed markets",
    "Rynki wschodzące": "Emerging markets",
    "Akcje globalne": "Global equities",
    "Akcje USA": "US equities",
    "Technologia": "Technology",
    "Nieokreślona": "Unclassified",
    "Finanse": "Financials",
    "Przemysł": "Industrials",
    "Ochrona zdrowia": "Health care",
    "Dobra uznaniowe": "Consumer discretionary",
    "Dobra podstawowe": "Consumer staples",
    "Komunikacja": "Communication services",
    "Energia": "Energy",
    "Materiały": "Materials",
    "Metale i górnictwo": "Metals & mining",
    "Motoryzacja": "Automotive",
    "Usługi komunalne": "Utilities",
    "Podsumowanie według ekspozycji": "Exposure breakdown",
    "Podsumowanie według waluty notowania": "Quotation currency breakdown",
    "Waluta notowania": "Quotation currency",
    "Grupowanie podsumowania": "Breakdown grouping",
    "Wybrane pozycje według waluty notowania, w {currency} na dzień wyceny.": (
        "Selected positions by quotation currency, in {currency} on the valuation date."
    ),
    "Udział liczony od sumy bezwzględnych kwot dla poszczególnych walut.": (
        "Shares use the sum of absolute amounts across currencies."
    ),
    "Wybrane pozycje według głównej ekspozycji instrumentu, w {currency} na dzień wyceny.": (
        "Selected positions by primary instrument exposure, in {currency} on the valuation date."
    ),
    "Koszt nabycia w {currency}": "Acquisition cost in {currency}",
    "Brak kwot w {currency} dla wybranych pozycji.": (
        "No amounts in {currency} are available for these positions."
    ),
    "Słupki obejmują kwoty dostępne w {currency}.": "Bars cover available amounts in {currency}.",
    "Sprawdź format lokalnego pliku {name}.": ("Check the format of the local {name} file."),
    "Instrumenty": "Instruments",
    "Udział": "Weight",
    "Wynik w {currency}": "Gain in {currency}",
    "Wynik niezrealizowany w {currency}": "Unrealised gain in {currency}",
    "Różnica między wartością posiadanych pozycji a kosztem ich nabycia, "
    "w {currency} według kursów z dnia wyceny.": (
        "The difference between the value of current holdings and their acquisition cost, "
        "in {currency} using exchange rates on the valuation date."
    ),
    "Znany wynik niezrealizowany": "Known unrealised gain",
    "Znana wartość w {currency}": "Known value in {currency}",
    "Brak kursu z dnia wyceny do przeliczenia kosztu nabycia na PLN.": (
        "The exchange rate on the valuation date is missing for the acquisition cost in PLN."
    ),
    "Szukaj pozycji": "Find a position",
    "Nazwa, ISIN lub konto": "Name, ISIN or account",
    "Żadna pozycja nie pasuje do filtrów.": "No positions match these filters.",
    "Wybierz wiersz, aby otworzyć szczegóły i historię zakupów.": (
        "Select a row to open its details and purchase history."
    ),
    "Szczegóły pozycji": "Position details",
    "Konto pozycji": "Position account",
    "Wartość w walucie": "Value in original currency",
    "Osłona": "Wrapper",
    "Osłona konta": "Account wrapper",
    "Waluta wyceny": "Valuation currency",
    "Koszt nabycia": "Acquisition cost",
    "Średnia cena zakupu": "Average purchase price",
    "Waluta kosztu": "Cost currency",
    "Podstawa kosztu": "Cost basis source",
    "Wynik niezrealizowany": "Unrealised gain",
    "Historia zakupów": "Purchase history",
    "Brak udokumentowanego kursu do przeliczenia kosztu na walutę wyceny.": (
        "No documented exchange rate for converting acquisition cost to the valuation currency."
    ),
    "Koszt przeliczono według kursów wyceny z {day}.": (
        "Acquisition cost converted using the valuation rates on {day}."
    ),
    "Brak potwierdzonych zakupów tej pozycji w zaimportowanych operacjach.": (
        "The imported transactions contain no confirmed purchases for this position."
    ),
    "Daty rozliczeń z wyciągów. Historia może być niepełna.": (
        "Settlement dates come from statements. The history may be incomplete."
    ),
    "Data rozliczenia": "Settlement date",
    "Cena jednostkowa": "Unit price",
    "Prowizja": "Commission",
    "{file} · wiersz {row}": "{file} · row {row}",
    "Brak pozycji w tej wycenie.": "This valuation contains no positions.",
    "Grupowanie": "Grouping",
    "Pozycje według konta": "Positions by account",
    "Według instrumentu": "By instrument",
    "Wybierz wiersz, aby zobaczyć zakupy na danym koncie.": (
        "Select a row to see purchases in that account."
    ),
    "Import papierów wartościowych": "Import securities",
    "Pozycje: {holdings} · Wiersze źródłowe: {operations}": (
        "Positions: {holdings} · Source rows: {operations}"
    ),
    "Zapisz wycenę papierów wartościowych": "Save securities valuation",
    "Wycena zapisana. Otwórz widok Papiery wartościowe.": "Valuation saved. Open Securities.",
    # Bonds, property and retirement.
    "Brak danych o obligacjach w tej wycenie.": "This valuation has no bond data.",
    "W tej wycenie zapisano brak obligacji detalicznych.": "No retail bonds recorded.",
    "Rachunek": "Account",
    "Nadwyżka ponad nominał przed podatkiem i opłatami. Dotyczy obecnych obligacji.": (
        "Surplus over face value for current holdings, before tax and fees."
    ),
    "Seria": "Series",
    "Data zakupu": "Purchase date",
    "Nominał": "Face value",
    "Nadwyżka ponad nominał": "Surplus over face value",
    "Termin wykupu": "Maturity date",
    "Typ obligacji": "Bond type",
    "Nieznany typ": "Unknown type",
    "Wartość obligacji według typu": "Bond value by type",
    "Brak wycenionych obligacji dla wybranego rachunku.": (
        "The selected account has no valued bond positions."
    ),
    "Wykres obejmuje tylko pozycje z dostępną wyceną w {currency}.": (
        "The chart covers positions with a known value in {currency}."
    ),
    "Wykupy obligacji według kwartału": "Bond redemptions by quarter",
    "Brak obligacji z podanym terminem wykupu i liczbą jednostek.": (
        "No bonds have both a maturity date and a unit count."
    ),
    "Wykres obejmuje tylko pozycje z podanym terminem wykupu i liczbą jednostek.": (
        "The chart covers positions with a maturity date and a unit count."
    ),
    "Kwartał wykupu": "Redemption quarter",
    "Liczba obligacji": "Number of bonds",
    "{year} K{quarter}": "{year} Q{quarter}",
    "%Y K%q": "%Y Q%q",
    "Brak danych o nieruchomościach w tej wycenie.": "This valuation has no property data.",
    "W tej wycenie zapisano brak nieruchomości.": "This valuation records no property holdings.",
    "Nieruchomość": "Property",
    "Łącznie dla wszystkich nieruchomości w tej wycenie.": (
        "Totals for all properties in this valuation."
    ),
    "Okres zakupu": "Purchase period",
    "Powierzchnia (m²)": "Area (m²)",
    "Miejsca postojowe": "Parking spaces",
    "Parking w cenie": "Parking included in purchase price",
    "Wartość rynkowa": "Market value",
    "Po odjęciu kredytów": "After deducting mortgages",
    "Kruszec": "Metal",
    "Platyna": "Platinum",
    "Pallad": "Palladium",
    "Sztabka": "Bar",
    "Moneta": "Coin",
    "Waga (g)": "Weight (g)",
    "Koszt zakupu": "Purchase cost",
    "Koszt zakupu w {currency}": "Purchase cost in {currency}",
    "Brak danych o kruszcach fizycznych w tej wycenie.": (
        "This valuation has no physical precious metal data."
    ),
    "W tej wycenie zapisano brak kruszców fizycznych.": (
        "This valuation records no physical precious metal holdings."
    ),
    "Źródło wyceny · {sources}": "Valuation source · {sources}",
    "Szacunek wartości kruszcu przed kosztami sprzedaży.": (
        "Estimated metal value before selling costs."
    ),
    "Saldo kredytu": "Mortgage balance",
    "Wartość netto": "Equity",
    "Cena zakupu": "Purchase price",
    "Wykończenie i nakłady": "Fit-out and improvements",
    "Ubezpieczenie kredytu": "Mortgage insurance",
    "Zapłacone odsetki": "Interest paid",
    "Udokumentowany koszt łączny": "Total documented cost",
    "Wzrost względem ceny zakupu": "Gain over purchase price",
    "Wzrost względem wszystkich kosztów": "Gain over all costs",
    "Zakup w okresie {period}": "Purchased in {period}",
    "Zakup {day}": "Purchased on {day}",
    "Cena ustalona ({month})": "Price agreed ({month})",
    "styczeń": "January",
    "luty": "February",
    "marzec": "March",
    "kwiecień": "April",
    "maj": "May",
    "czerwiec": "June",
    "lipiec": "July",
    "sierpień": "August",
    "wrzesień": "September",
    "październik": "October",
    "listopad": "November",
    "grudzień": "December",
    "Szacunek na {day}": "Estimate as of {day}",
    "Brak daty szacunku": "Estimate date unavailable",
    "Wykończenie i koszty kredytu": "Fit-out and mortgage costs",
    "Szacunkowa cena sprzedaży": "Estimated sale price",
    "Wynik po kosztach": "Gain after costs",
    "**{rate}** względem łącznych kosztów": "**{rate}** relative to total costs",
    "Po inflacji {amount}": "After inflation {amount}",
    "Ceny podobnych mieszkań w okolicy": "Prices of similar flats nearby",
    "Brak porównania cen w tej wycenie.": "This valuation has no local price comparison.",
    "Zmiana mediany cen transakcyjnych · {start}–{end}": (
        "Change in median transaction prices · {start}–{end}"
    ),
    "Geoportal · ceny transakcyjne": "Geoportal · transaction prices",
    "Wynik przed podatkiem i kosztami sprzedaży.": "Gain before tax and selling costs.",
    (
        "Szacunek po inflacji przelicza cały koszt od miesiąca zakupu. "
        "CPI za okres {start}–{end}, źródło {source}."
    ): (
        "The inflation estimate adjusts the entire cost from the month of purchase. "
        "CPI for {start}–{end}, source {source}."
    ),
    "Brak zapisu ZUS w tej wycenie.": "This valuation has no ZUS record.",
    "Zapis emerytalny. Kwoty nie są dostępne do wypłaty jak oszczędności.": (
        "Accrued pension entitlement. These amounts are payable as a pension."
    ),
    "Stan na {day}": "As of {day}",
    "Stan na": "As of",
    "Konto główne": "Main account",
    "Subkonto": "Subaccount",
    "Kapitał początkowy": "Initial capital",
    "ZUS łącznie": "Total ZUS",
    "PPK łącznie": "Total PPK",
    "Brak danych PPK w tej wycenie.": "This valuation has no PPK data.",
    "W tej wycenie zapisano brak kont PPK.": "This valuation records no PPK accounts.",
    "Środki emerytalne z zasadami wypłaty właściwymi dla PPK.": (
        "Retirement assets subject to PPK withdrawal rules."
    ),
    "Wynik finansowy w {currency}": "Financial result in {currency}",
    "Wynik podany przez instytucję PPK.": "Result reported by the PPK provider.",
    "Wartość aktualna": "Current value",
    "Znana wartość aktualna": "Known current value",
    "Wartość nominalna": "Nominal value",
    "Znana wartość nominalna": "Known nominal value",
    # Imports, corrections and backups.
    "Obligacje": "Bonds",
    "Wynik maklerski": "Brokerage gain",
    "Sprawdź różnice względem sum odniesienia: {items}.": "Check reference differences: {items}.",
    "Dostępne sumy kontrolne są zgodne z zestawieniem w granicy {tolerance} PLN.": (
        "Available check totals agree with the reference figures within PLN {tolerance}."
    ),
    "Plik wyceny JSON": "Valuation JSON file",
    "Podgląd wyceny na {day}": "Valuation preview for {day}",
    "Odnaleziono różnice w zapisanej wycenie. Poprzednia wersja trafi do archiwum.": (
        "The preview differs from the saved valuation. Saving will archive the previous version."
    ),
    "Majątek netto (PLN) · zapisano {saved} · w podglądzie {preview}": (
        "Net worth (PLN) · saved {saved} · preview {preview}"
    ),
    "Potwierdzam korektę tej daty": "Confirm correction for this date",
    "Zapisz korektę": "Save correction",
    "Zapisz wycenę portfela": "Save portfolio valuation",
    "Wycena zapisana. Otwórz Podsumowanie portfela.": "Valuation saved. Open Portfolio overview.",
    "Ta wycena jest już zapisana.": "This valuation is already saved.",
    "Kopie zapasowe i korekty": "Backups and corrections",
    "Pobierz kopię wszystkich wycen": "Download backup of all valuations",
    "Data pliku do korekty": "Valuation date to correct",
    "Pobierz edytowalną wycenę": "Download editable valuation",
    "Uzupełnij dane w JSON i wczytaj plik w widoku Import wyceny.": (
        "Update the JSON file and upload it in Import valuation."
    ),
    "Odtwórz kopię zapasową": "Restore backup",
    "Kopia zapasowa JSON": "Backup JSON file",
    "Odtwórz wyceny z kopii": "Restore valuations from backup",
    "Liczba dodanych lub uzupełnionych wycen: {count}.": "Valuations added or completed: {count}.",
    # Safe diagnostic messages from the import and storage layers.
    "Podaj poprawną datę w formacie RRRR-MM-DD.": "Enter a valid date in YYYY-MM-DD format.",
    "Plik zawiera powtórzone identyfikatory kont.": "The file contains duplicate account IDs.",
    "Kurs PLN do PLN musi wynosić 1.": "The PLN-to-PLN exchange rate must be 1.",
    "Plik ma niepoprawny format JSON.": "The file is not valid JSON.",
    "Niektóre salda wskazują konta, których brakuje w pliku.": (
        "Some balances reference accounts missing from the file."
    ),
    "Plik zawiera kilka sald dla tego samego konta i waluty.": (
        "The file contains multiple balances for the same account and currency."
    ),
    "Plik zawiera powtórzoną pozycję dla tego samego konta i ISIN.": (
        "The file contains a duplicate position for the same account and ISIN."
    ),
    "Niektóre pozycje wskazują konta, których brakuje w pliku.": (
        "Some positions reference accounts missing from the file."
    ),
    "Operacja ma nieznane konto lub datę późniejszą od daty wyceny.": (
        "A transaction references an unknown account or is dated after the valuation."
    ),
    "Ten sam wiersz źródłowy zawiera sprzeczne operacje.": (
        "The same source row contains conflicting transactions."
    ),
    "Niektóre obligacje wskazują konta, których brakuje w pliku.": (
        "Some bond lots reference accounts missing from the file."
    ),
    "Plik zawiera powtórzoną partię obligacji.": "The file contains a duplicate bond lot.",
    "Podaj nieruchomość albo listę nieruchomości.": "Supply one property or a list of properties.",
    "Plik zawiera powtórzoną nieruchomość.": "The file contains a duplicate property.",
    "Plik zawiera powtórzone konto PPK.": "The file contains a duplicate PPK account.",
    "Plik zawiera dane z datą późniejszą od daty wyceny.": (
        "The file contains data dated after the valuation."
    ),
    "Niepoprawna data lub brak danych wyceny.": "Invalid date or missing valuation data.",
    "Pełny import wymaga sekcji obligacji, nieruchomości i emerytury. "
    "Dla danych nieznanych podaj null.": (
        "A full import requires bonds, property and retirement sections. Use null for unknown data."
    ),
    "Dla tej daty zapisano już inne dane konta.": "This date already has different account data.",
    "Dla tej daty zapisano już inną wycenę gotówki.": (
        "A different cash valuation is already saved for this date."
    ),
    "Zapisany wiersz źródłowy zawiera inną operację.": (
        "The saved source row contains a different transaction."
    ),
    "Dla tej daty zapisano już inną wycenę papierów wartościowych.": (
        "A different securities valuation is already saved for this date."
    ),
    "Dla tej daty zapisano już inne dane pozostałych aktywów.": (
        "Different asset details are already saved for this date."
    ),
    "Kopia zapasowa zawiera sprzeczną wersję korekty.": (
        "The backup contains a conflicting correction revision."
    ),
    "Zapisana wycena zmieniła się. Sprawdź podgląd ponownie.": (
        "The saved valuation has changed. Review the preview again."
    ),
    "Korekta wymaga pełnego pliku wyceny.": "A correction requires a full valuation file.",
    "Korekta wymaga pełnej wyceny.": "A correction requires a full valuation.",
    "Plik nie jest poprawną kopią zapasową Portfolio Tracker.": (
        "The file is not a valid Portfolio Tracker backup."
    ),
    "Kopia zawiera powtórzone daty lub korekty bez bieżącej wyceny.": (
        "The backup contains duplicate dates or corrections without a current valuation."
    ),
}

_POLISH_DIAGNOSTICS = {
    "Field required": "Pole wymagane.",
    "Input should be a valid string": "Podaj tekst.",
    "Input should be a valid integer": "Podaj liczbę całkowitą.",
    "Input should be a valid decimal": "Podaj liczbę dziesiętną.",
    "Input should be a valid list": "Podaj listę.",
    "Input should be a valid dictionary": "Podaj obiekt JSON.",
    "Input should be a valid boolean": "Podaj true lub false.",
}


@contextmanager
def interface_language(language: Language) -> Iterator[None]:
    """Use the selected language within one dashboard run."""
    token = _LANGUAGE.set(language)
    try:
        yield
    finally:
        _LANGUAGE.reset(token)


def is_english() -> bool:
    """Check which display conventions the current dashboard run uses."""
    return _LANGUAGE.get() == "en"


def widget_label[Value](formatter: Callable[[Value], str]) -> Callable[[Value], str]:
    """Keep the chosen language when Streamlit formats a widget value later."""
    language = _LANGUAGE.get()

    def label(value: Value) -> str:
        with interface_language(language):
            return formatter(value)

    return label


def tr(message: str, **values: object) -> str:
    """Render application copy in the current language."""
    text = _ENGLISH.get(message, message) if is_english() else message
    return text.format(**values) if values else text


def diagnostic_text(error: Exception) -> str:
    """Translate a diagnostic while preserving its schema field path."""
    messages = []
    for line in str(error).splitlines():
        location, separator, detail = line.partition(": ")
        message = (detail if separator else location).removeprefix("Value error, ")
        localised = tr(message) if is_english() else _POLISH_DIAGNOSTICS.get(message, message)
        messages.append(f"{location}: {localised}" if separator else localised)
    return "\n".join(messages)
