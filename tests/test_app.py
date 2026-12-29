import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pyarrow import ipc  # type: ignore[import-untyped]
from streamlit.testing.v1 import AppTest

from portfolio_tracker.cash import preview_cash_seed
from portfolio_tracker.portfolio import preview_portfolio
from portfolio_tracker.securities import preview_securities_seed
from portfolio_tracker.storage.portfolio import save_portfolio
from portfolio_tracker.storage.securities import save_securities_snapshot
from portfolio_tracker.storage.snapshots import save_cash_snapshot

_APP = Path(__file__).resolve().parents[1] / "app.py"


def _history_values(app: AppTest) -> dict[str, list[tuple[date, float]]]:
    (chart,) = app.get("vega_lite_chart")
    (dataset,) = chart.proto.datasets
    table = ipc.open_stream(dataset.data.data).read_all()
    days, labels, amounts = [column.to_pylist() for column in table.columns]
    values: dict[str, list[tuple[date, float]]] = {}
    for day, label, amount in zip(days, labels, amounts, strict=True):
        values.setdefault(label, []).append((day, amount))
    return values


def test_preview_requires_confirmation_before_persisting(
    seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    database = tmp_path / "private" / "portfolio.sqlite3"
    app = AppTest.from_file(_APP, default_timeout=30).run()
    assert not app.exception
    assert "Brak zapisanych wycen" in app.info[0].value
    assert not database.exists()

    app.sidebar.radio(key="dashboard-data-view").set_value("Import wyceny").run()
    app.selectbox(key="import-scope").set_value("Gotówka").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(seed).encode()).run()
    assert not app.exception
    assert app.main.subheader[-1].value == "Podgląd wyceny na 20.02.2025"
    assert app.metric[0].value == "47,00 PLN"
    assert not database.exists()

    app.main.button[0].click().run()
    assert database.is_file()
    assert "Wycena zapisana" in app.success[0].value

    app.sidebar.radio[0].set_value("Gotówka").run()
    assert not app.exception
    assert app.sidebar.selectbox(key="dashboard-date").value == date(2025, 2, 20)
    assert len(app.dataframe) == 1
    assert app.metric[0].value == "47,00 PLN"


def test_invalid_file_shows_an_error_and_leaves_no_database(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    app = AppTest.from_file(_APP, default_timeout=10).run()
    app.sidebar.radio(key="dashboard-data-view").set_value("Import wyceny").run()
    app.selectbox(key="import-scope").set_value("Gotówka").run()
    app.file_uploader[0].upload("synthetic.json", b"{invalid").run()

    assert not app.exception
    assert len(app.error) == 1
    assert not app.main.button
    assert not (tmp_path / "private").exists()


def test_cash_pane_shows_reserve_currency_chart_without_estimate_column(
    seed_with_reserve: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    snapshot = preview_cash_seed(json.dumps(seed_with_reserve).encode())
    save_cash_snapshot(tmp_path / "private" / "portfolio.sqlite3", snapshot)
    app = AppTest.from_file(_APP, default_timeout=30).run()
    app.sidebar.radio(key="dashboard-view").set_value("Gotówka").run()
    assert not app.exception
    assert "Szacunek" not in app.dataframe[0].value.columns
    assert "Źródło" not in app.dataframe[0].value.columns
    columns = json.loads(app.dataframe[0].proto.columns)
    assert all(columns[name]["alignment"] == "right" for name in ("Saldo", "Wartość w PLN"))
    balances = app.dataframe[0].value["Saldo"].tolist()
    assert sorted(value for value in balances if value is not None) == [
        Decimal("10"),
        Decimal("12.014"),
        Decimal("20"),
        Decimal("60"),
    ]
    assert None in balances
    assert app.subheader[0].value == "Udział walut w rezerwie gotówkowej"
    assert app.caption[0].value == "Salda osobiste i maklerskie według wartości w PLN."
    charts = app.get("vega_lite_chart")
    assert len(charts) == 1
    spec = json.loads(getattr(charts[0], "proto").spec)
    assert spec["autosize"]["type"] == "fit-x"
    assert 0 < spec["layer"][0]["mark"]["height"]["band"] < 1
    colors = spec["layer"][0]["encoding"]["color"]
    assert colors["field"] == "currency"
    assert len(set(colors["scale"]["range"])) > 1

    app.sidebar.selectbox(key="dashboard-language").set_value("en").run()
    assert not app.exception
    assert "Estimate" not in app.dataframe[0].value.columns
    assert app.subheader[0].value == "Currency mix of the cash reserve"


def test_securities_import_and_purchase_panel(
    securities_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    account = securities_seed["accounts"][0]
    securities_seed["accounts"].append(
        dict(account, id="synthetic-ikze", wrapper="IKZE", name="Konto testowe IKZE")
    )
    holding = securities_seed["exchange_positions"][0]
    holding.update(instrument_name="Syntetyczny MSCI Emerging Markets ETF", exposure="equity")
    securities_seed["exchange_positions"].append(dict(holding, account_id="synthetic-ikze"))
    operation = securities_seed["broker_operations"][0]
    securities_seed["broker_operations"].append(
        dict(
            operation,
            account_id="synthetic-ikze",
            details="Syntetyczny ETF (ZZ0000000011) 3 x 15 USD nr TEST2",
        )
    )

    app = AppTest.from_file(_APP, default_timeout=30).run()
    app.sidebar.radio(key="dashboard-data-view").set_value("Import wyceny").run()
    app.selectbox(key="import-scope").set_value("Papiery wartościowe").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(securities_seed).encode()).run()
    assert not app.exception
    assert app.dataframe[0].value["Typ"].tolist() == ["ETF", "ETF"]
    assert app.dataframe[0].value["Ekspozycja"].tolist() == ["Rynki wschodzące"] * 2
    assert app.dataframe[0].value["Koszt nabycia"].tolist() == [Decimal("48.02")] * 2
    assert "Podgląd wyceny na 20.02.2025" in app.markdown[0].value
    assert not (tmp_path / "private" / "portfolio.sqlite3").exists()

    app.main.button[0].click().run()
    assert "Wycena zapisana" in app.success[0].value
    app.sidebar.radio[0].set_value("Papiery wartościowe").run()
    assert len(app.dataframe[0].value) == 2
    assert app.dataframe[0].value["Wartość w PLN"].dtype.kind == "f"

    app.session_state["holdings-2025-02-20-Wszystkie"] = {"selection": {"rows": [1]}}
    app.run()
    assert not app.exception
    assert any(heading.value == "Historia zakupów" for heading in app.subheader)
    assert app.dataframe[1].value["Jednostki"].tolist() == [3]

    app.segmented_control(key="securities-grouping").set_value("Według instrumentu").run()
    assert app.dataframe[0].value["Jednostki"].tolist() == [8]
    assert app.dataframe[0].value["Konta"].tolist() == [2]
    assert app.dataframe[0].value["Ekspozycja"].tolist() == ["Rynki wschodzące"]
    app.selectbox(key="security-detail-2025-02-20-ZZ0000000011").set_value("synthetic-ikze").run()
    assert app.dataframe[1].value["Jednostki"].tolist() == [3]

    app.selectbox(key="securities-wrapper").set_value("IKZE").run()
    assert app.dataframe[0].value["Konta"].tolist() == [1]
    assert app.dataframe[1].value["Jednostki"].tolist() == [3]
    app.text_input(key="securities-search").set_value(" zz0000000011 ").run()
    assert app.dataframe[0].value["Jednostki"].tolist() == [4]
    app.text_input(key="securities-search").set_value("no matches").run()
    assert not app.exception
    assert not app.dataframe


def test_complete_dashboard_and_history(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    portfolio_seed["property"]["price_agreed_month"] = "2020-08"
    portfolio_seed["property"]["valuation_basis"].update(
        first_median_pln=400,
        last_median_pln=480,
        period_start="2022-01-01",
        period_end="2025-02-19",
    )
    monkeypatch.chdir(tmp_path)
    app = AppTest.from_file(_APP, default_timeout=30).run()
    app.sidebar.radio(key="dashboard-data-view").set_value("Import wyceny").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(portfolio_seed).encode()).run()
    assert not app.exception
    assert not (tmp_path / "private" / "portfolio.sqlite3").exists()
    app.main.button[0].click().run()
    assert "Wycena zapisana" in app.success[0].value
    app.sidebar.button(key="dashboard-home").click().run()
    assert app.metric[0].label == "Majątek netto bez IKZE"
    assert app.metric[0].value == "710,00 PLN"
    assert app.metric[1].value == "210,00 PLN"
    assert [heading.value for heading in app.main.subheader] == [
        "Struktura majątku netto",
        "Emerytura i IKZE",
    ]
    assert not app.main.expander
    breakdown, retirement = [frame.value.set_index("Kategoria") for frame in app.main.dataframe]
    assert breakdown["Wartość w PLN"].to_dict() == {
        "Nieruchomości po odjęciu kredytów": Decimal(500),
        "Obligacje detaliczne": Decimal(210),
        "Gotówka": Decimal(0),
        "Papiery wartościowe": Decimal(0),
    }
    assert sum(breakdown["Udział"]) == pytest.approx(1.0)
    assert retirement["Wartość w PLN"].to_dict() == {
        "Zapis emerytalny ZUS": Decimal(650),
        "Środki emerytalne PPK": Decimal(70),
        "IKZE": Decimal(250),
    }

    for section in ("Obligacje detaliczne", "Nieruchomości", "Emerytura"):
        app.sidebar.radio[0].set_value(section).run()
        assert not app.exception
        assert app.title[0].value == section
        assert app.dataframe
        if section == "Obligacje detaliczne":
            assert [(metric.label, metric.value) for metric in app.metric] == [
                ("Wartość aktualna", "210,00 PLN"),
                ("Wartość nominalna", "200,00 PLN"),
            ]
            assert len(app.dataframe) == 1
            assert "Seria" in app.dataframe[0].value.columns
            assert "Typ" not in app.dataframe[0].value.columns
            assert "Partia" not in app.dataframe[0].value.columns
            assert "Data wyprowadzona" not in app.dataframe[0].value.columns
            assert "Koszt" not in app.dataframe[0].value.columns
            assert app.dataframe[0].value["Data zakupu"].tolist() == [date(2025, 1, 20)]
            assert app.dataframe[0].value["Termin wykupu"].tolist() == [date(2029, 1, 20)]
            charts = app.get("vega_lite_chart")
            assert len(charts) == 2
            pie, timeline = [json.loads(getattr(chart, "proto").spec) for chart in charts]
            assert pie["mark"]["type"] == "arc"
            assert timeline["encoding"]["x"]["timeUnit"] == "utcyearquarter"
            assert timeline["encoding"]["y"]["field"] == "units"
        elif section == "Nieruchomości":
            assert [(metric.label, metric.value) for metric in app.main.metric] == [
                ("Wartość rynkowa · PLN", "600,00"),
                ("Po odjęciu kredytów · PLN", "500,00"),
            ]
            assert app.selectbox(key="property-record").options == ["Miejscowość testowa"]
            captions = [item.value for item in app.main.caption]
            assert "Szacunek" not in captions
            assert "Cena ustalona (sierpień 2020) · Wycena na 19.02.2025" in [
                item.value for item in app.main.caption
            ]
            table = app.main.dataframe[0].value
            assert table["Pozycja"].tolist() == [
                "Cena zakupu",
                "Wykończenie i koszty kredytu",
                "Łączne wydatki",
                "Szacunkowa cena sprzedaży",
                "Wynik po kosztach (+25,0%)",
            ]
            assert table["PLN"].tolist() == [400, 80, 480, 600, 120]
            assert [item.value for item in app.main.markdown] == [
                "**+20,0%** · zmiana mediany cen transakcyjnych · 01.01.2022–19.02.2025",
            ]
            assert app.get("link_button")[0].proto.url.endswith("moduleId=modulRCN")
            assert len(app.dataframe) == 1
        elif section == "Emerytura":
            assert [(metric.label, metric.value) for metric in app.main.metric] == [
                ("ZUS łącznie · PLN", "650,00"),
                ("PPK łącznie · PLN", "70,00"),
            ]
            assert [heading.value for heading in app.main.subheader] == ["ZUS", "PPK"]

    portfolio_seed["as_of"] = "2025-03-20"
    portfolio_seed["property"]["estimated_market_value_pln"] = "620"
    portfolio_seed["cash_balances"][0]["amount"] = "125"
    app.sidebar.radio(key="dashboard-data-view").set_value("Import wyceny").run()
    app.file_uploader[0].upload("synthetic-later.json", json.dumps(portfolio_seed).encode()).run()
    app.main.button[0].click().run()
    app.sidebar.button(key="dashboard-home").click().run()
    assert not app.exception
    history = next(
        section for section in app.main.expander if section.label == "Wartość portfela w czasie"
    )
    assert not history.proto.expanded
    assert not history.dataframe
    first_day, second_day = date(2025, 2, 20), date(2025, 3, 20)
    assert _history_values(app) == {
        "Majątek netto bez IKZE": [(first_day, 710), (second_day, 730)],
        "Gotówka i inwestycje bez IKZE": [(first_day, 210), (second_day, 210)],
    }
    app.sidebar.selectbox(key="dashboard-date").set_value(second_day).run()
    assert app.metric[0].delta == "+20,00 PLN"
    assert app.metric[1].value == "210,00 PLN"
    assert app.metric[1].delta == "0,00 PLN"
    app.toggle(key="overview-include-ikze").set_value(True).run()
    assert app.metric[0].label == "Majątek netto z IKZE"
    assert app.metric[0].value == "1\u202f005,00 PLN"
    assert app.metric[0].delta == "+45,00 PLN"
    assert app.metric[1].label == "Gotówka i inwestycje z IKZE"
    assert app.metric[1].value == "485,00 PLN"
    assert app.metric[1].delta == "+25,00 PLN"
    assert _history_values(app) == {
        "Majątek netto z IKZE": [(first_day, 960), (second_day, 1005)],
        "Gotówka i inwestycje z IKZE": [(first_day, 460), (second_day, 485)],
    }
    breakdown, retirement = [frame.value.set_index("Kategoria") for frame in app.main.dataframe]
    assert sum(breakdown["Wartość w PLN"]) == Decimal(1005)
    assert breakdown.at["Gotówka", "Wartość w PLN"] == Decimal(125)
    assert breakdown.at["Papiery wartościowe", "Wartość w PLN"] == Decimal(150)
    assert sum(breakdown["Udział"]) == pytest.approx(1.0)
    assert retirement.at["IKZE", "Wartość w PLN"] == Decimal(275)


def test_ppk_shows_reported_results_separately_for_each_account(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    portfolio_seed["retirement"]["ppk"] = [
        {
            "id": "test-ppk",
            "name": "Konto A",
            "market_value_pln": "70",
            "gain_pln": "-3.52",
            "observation_date": "2025-02-21",
            "include_later_observation": True,
        },
        {"id": "another-ppk", "name": "Konto B", "market_value_pln": "24", "status": "legacy"},
    ]
    path = tmp_path / "private/portfolio.sqlite3"
    save_portfolio(path, preview_portfolio(json.dumps(portfolio_seed).encode()))

    app = AppTest.from_file(_APP).run()
    assert any(
        "PPK według późniejszych raportów · 21.02.2025" == item.value for item in app.caption
    )
    app.sidebar.radio(key="dashboard-view").set_value("Emerytura").run()
    assert not app.exception
    assert [metric.value for metric in app.main.metric] == ["650,00", "94,00"]
    assert any(
        item.value == "PPK według późniejszych raportów · 21.02.2025" for item in app.main.caption
    )
    table = app.main.dataframe[-1].value
    assert table.columns.tolist() == ["Konto", "Wartość w PLN", "Wynik finansowy w PLN", "Stan na"]
    assert table["Konto"].tolist() == ["Konto A", "Konto B"]
    assert table["Wartość w PLN"].tolist() == [70, 24]
    assert table["Wynik finansowy w PLN"].iloc[0] == Decimal("-3.52")
    assert table["Wynik finansowy w PLN"].isna().tolist() == [False, True]
    assert table["Stan na"].iloc[0] == date(2025, 2, 21)


def test_property_table_shows_loss_when_a_local_comparison_is_missing(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    portfolio_seed["property"]["estimated_market_value_pln"] = "400"
    save_portfolio(
        tmp_path / "private/portfolio.sqlite3",
        preview_portfolio(json.dumps(portfolio_seed).encode()),
    )
    app = AppTest.from_file(_APP).run()
    app.sidebar.radio(key="dashboard-view").set_value("Nieruchomości").run()
    assert not app.exception
    grid = app.main.dataframe[0]
    assert grid.value["PLN"].tolist() == [400, 80, 480, 400, -80]
    assert grid.value["Pozycja"].iloc[-1] == "Wynik po kosztach (-16,7%)"
    assert "Brak porównania cen w tej wycenie." in [item.value for item in app.main.caption]
    assert app.get("link_button")[0].proto.url.endswith("moduleId=modulRCN")


def test_property_selector_uses_names_and_available_properties_for_each_date(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "private/portfolio.sqlite3"
    save_portfolio(path, preview_portfolio(json.dumps(portfolio_seed).encode()))

    first = portfolio_seed.pop("property")
    second = dict(first, id="second-property", name="Drugie mieszkanie", purchase_price_pln="500")
    portfolio_seed.update(as_of="2025-03-20", properties=[first, second])
    save_portfolio(path, preview_portfolio(json.dumps(portfolio_seed).encode()))

    app = AppTest.from_file(_APP).run()
    app.sidebar.radio(key="dashboard-view").set_value("Nieruchomości").run()
    first_control = next(node for node in app.main if node.type in {"selectbox", "metric"})
    assert first_control.type == "selectbox"
    selector = app.selectbox(key="property-record")
    assert selector.options == ["Miejscowość testowa", "Drugie mieszkanie"]
    selector.set_value("second-property").run()
    assert not app.exception
    assert [metric.value for metric in app.main.metric] == [
        "1\u202f200,00",
        "1\u202f000,00",
    ]
    assert app.dataframe[0].value["PLN"].tolist() == [500, 80, 580, 600, 20]

    app.sidebar.selectbox(key="dashboard-date").set_value(date(2025, 2, 20)).run()
    assert not app.exception
    assert app.selectbox(key="property-record").value == "test-property"
    assert app.main.dataframe[0].value["PLN"].iloc[-1] == Decimal(120)


def test_physical_metals_pane_shows_a_partial_purchase_date_and_gain(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    portfolio_seed["physical_metals"] = [
        {
            "id": "test-coin",
            "metal": "gold",
            "kind": "coin",
            "name": "Moneta testowa",
            "weight_g": "2.5",
            "purchase_period": "2021",
            "purchase_price_pln": "300",
            "market_value_pln": "430.20",
            "valuation_source": "Przykładowy cennik",
            "source": "synthetic.pdf",
        }
    ]
    app = AppTest.from_file(_APP).run()
    app.sidebar.radio(key="dashboard-data-view").set_value("Import wyceny").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(portfolio_seed).encode()).run()
    assert "Kruszce fizyczne" in app.main.dataframe[0].value["Kategoria"].tolist()
    app.main.button[0].click().run()
    app.sidebar.button(key="dashboard-home").click().run()
    assert app.main.metric[0].value == "1\u202f140,20 PLN"
    assert "Kruszce fizyczne" in app.main.dataframe[0].value["Kategoria"].tolist()

    app.sidebar.radio(key="dashboard-view").set_value("Kruszce fizyczne").run()
    assert not app.exception
    assert [metric.value for metric in app.main.metric] == ["430,20", "300,00", "130,20"]
    table = app.main.dataframe[0].value
    assert table["Kruszec"].tolist() == ["Złoto"]
    assert table["Typ"].tolist() == ["Moneta · Moneta testowa"]
    assert table["Waga (g)"].tolist() == [Decimal("2.5")]
    assert table["Data zakupu"].tolist() == ["2021"]
    assert table["Wynik niezrealizowany w PLN"].tolist() == [Decimal("130.20")]
    assert not app.main.caption


def test_exposure_charts_combine_stocks_and_funds(
    securities_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    private = tmp_path / "private"
    private.mkdir()
    (private / "stock-sectors.json").write_text('{"ZZ0000000022": "45"}', encoding="utf-8")
    securities_seed["fx_rates_pln_per_unit"].update(USD="4", EUR="5")
    fund = securities_seed["exchange_positions"][0]
    fund.update(exposure="technology", currency="PLN", cost_basis="100", market_value="125")
    securities_seed["exchange_positions"].extend(
        [
            dict(
                fund,
                isin="ZZ0000000022",
                instrument_type="stock",
                exposure="equity",
                currency="USD",
                market_value="22.50",
                cost_currency="EUR",
                cost_basis="20",
            ),
            dict(
                fund,
                isin="ZZ0000000033",
                instrument_type="stock",
                exposure="equity",
                cost_basis=None,
            ),
            dict(
                fund,
                isin="ZZ0000000044",
                instrument_type="stock",
                exposure="financials",
                currency="EUR",
                market_value="14",
                cost_basis="20",
            ),
        ]
    )
    save_securities_snapshot(
        private / "portfolio.sqlite3", preview_securities_seed(json.dumps(securities_seed).encode())
    )

    app = AppTest.from_file(_APP, default_timeout=30).run()
    app.sidebar.radio(key="dashboard-view").set_value("Papiery wartościowe").run()
    assert not app.exception
    table = app.dataframe[0].value
    assert set(table.loc[table["Typ"] == "Akcje", "Ekspozycja"]) == {
        "Technologia",
        "Nieokreślona",
        "Finanse",
    }
    cost, value, gain = [
        {
            row["category"]: row["amount"]
            for row in ipc.open_stream(chart.proto.data.data).read_all().to_pylist()
        }
        for chart in app.get("vega_lite_chart")
    ]
    assert cost == {"Technologia": 200, "Finanse": 100}
    assert value == {"Technologia": 215, "Nieokreślona": 125, "Finanse": 70}
    assert gain == {"Technologia": 15, "Finanse": -30}
    assert any("kwoty dostępne w PLN" in caption.value for caption in app.caption)

    app.segmented_control(key="securities-breakdown").set_value("Waluta notowania").run()
    assert not app.exception
    assert any(h.value == "Podsumowanie według waluty notowania" for h in app.subheader)
    currency_cost, currency_value, currency_gain = [
        {
            row["category"]: (row["amount"], row["share"])
            for row in ipc.open_stream(chart.proto.data.data).read_all().to_pylist()
        }
        for chart in app.get("vega_lite_chart")
    ]
    assert currency_cost == {code: (100, "33,3%") for code in ("PLN", "USD", "EUR")}
    assert currency_value == {"PLN": (250, "61,0%"), "USD": (90, "22,0%"), "EUR": (70, "17,1%")}
    assert currency_gain == {"PLN": (25, "38,5%"), "USD": (-10, "15,4%"), "EUR": (-30, "46,2%")}


def test_correction_requires_separate_confirmation(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    app = AppTest.from_file(_APP, default_timeout=30).run()
    app.sidebar.radio(key="dashboard-data-view").set_value("Import wyceny").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(portfolio_seed).encode()).run()
    app.main.button[0].click().run()
    portfolio_seed["property"]["estimated_market_value_pln"] = "610"
    app.file_uploader[0].upload(
        "synthetic-correction.json", json.dumps(portfolio_seed).encode()
    ).run()
    assert not app.exception
    assert app.main.button[0].label == "Zapisz korektę"
    assert app.main.button[0].disabled
    app.checkbox[0].check().run()
    app.main.button[0].click().run()
    app.sidebar.button(key="dashboard-home").click().run()
    assert app.metric[0].value == "720,00 PLN"


def test_language_switch_preserves_date_and_translates_dashboard(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    database = tmp_path / "private" / "portfolio.sqlite3"
    portfolio_seed["exchange_positions"][0]["exposure"] = "technology"
    save_portfolio(database, preview_portfolio(json.dumps(portfolio_seed).encode()))
    portfolio_seed["as_of"] = "2025-03-20"
    save_portfolio(database, preview_portfolio(json.dumps(portfolio_seed).encode()))

    app = AppTest.from_file(_APP, default_timeout=30).run()
    selected_date = date(2025, 2, 20)
    app.sidebar.selectbox(key="dashboard-date").set_value(selected_date).run()
    assert app.sidebar.selectbox(key="dashboard-language").options == ["Polski", "English"]
    app.sidebar.selectbox(key="dashboard-language").set_value("en").run()
    assert not app.exception
    assert app.title[0].value == "Portfolio overview"
    assert app.sidebar.selectbox(key="dashboard-date").value == selected_date
    assert "2025-02-20" in app.sidebar.selectbox(key="dashboard-date").options
    assert app.metric[0].label == "Net worth excluding IKZE"
    assert app.metric[0].value == "710.00 PLN"
    assert [heading.value for heading in app.main.subheader] == [
        "Net worth breakdown",
        "Retirement and IKZE",
    ]
    assert "Category" in app.dataframe[0].value.columns
    assert any(section.label == "Portfolio value over time" for section in app.main.expander)
    assert app.sidebar.radio(key="dashboard-data-view").options == ["Import valuation", "Backups"]

    for pane, title in (
        ("Gotówka", "Cash"),
        ("Obligacje detaliczne", "Retail government bonds"),
        ("Nieruchomości", "Property"),
        ("Emerytura", "Retirement"),
        ("Kopie zapasowe", "Backups and corrections"),
        ("Papiery wartościowe", "Securities"),
    ):
        admin = pane == "Kopie zapasowe"
        current = "dashboard-data-view" if admin else "dashboard-view"
        inactive = "dashboard-view" if admin else "dashboard-data-view"
        app.sidebar.radio(key=current).set_value(pane).run()
        assert not app.exception
        assert app.sidebar.radio(key=inactive).value is None
        assert app.title[0].value == title
        assert app.sidebar.selectbox(key="dashboard-date").value == selected_date
        assert all(widget.label != "Valuation date" for widget in app.main.selectbox)

    assert app.dataframe[0].value["Instrument"].tolist() == ["Syntetyczny ETF"]
    assert app.dataframe[0].value["Type"].tolist() == ["ETF"]
    assert app.dataframe[0].value["Exposure"].tolist() == ["Technology"]
    app.session_state["holdings-2025-02-20-Wszystkie"] = {"selection": {"rows": [0]}}
    app.run()
    assert any(heading.value == "Purchase history" for heading in app.subheader)
    assert app.dataframe[1].value["Settlement date"].tolist() == [date(2025, 2, 15)]
    app.sidebar.selectbox(key="dashboard-language").set_value("pl").run()
    assert app.title[0].value == "Papiery wartościowe"
    assert any(heading.value == "Historia zakupów" for heading in app.subheader)


def test_portfolio_home_returns_from_either_navigation_group(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    database = tmp_path / "private" / "portfolio.sqlite3"
    portfolio_seed["fx_rates_pln_per_unit"]["EUR"] = "5"
    save_portfolio(database, preview_portfolio(json.dumps(portfolio_seed).encode()))
    portfolio_seed["as_of"] = "2025-03-20"
    save_portfolio(database, preview_portfolio(json.dumps(portfolio_seed).encode()))

    app = AppTest.from_file(_APP)
    app.session_state["dashboard-view"] = "Podsumowanie"
    app.run()
    assert not app.exception
    assert app.sidebar.radio(key="dashboard-view").value is None
    assert app.sidebar.button(key="dashboard-home").proto.type == "tertiary"

    day = date(2025, 2, 20)
    app.sidebar.selectbox(key="dashboard-date").set_value(day).run()
    app.sidebar.selectbox(key="dashboard-currency").set_value("EUR").run()
    app.sidebar.selectbox(key="dashboard-language").set_value("en").run()
    for key, pane in (("dashboard-view", "Gotówka"), ("dashboard-data-view", "Import wyceny")):
        app.sidebar.radio(key=key).set_value(pane).run()
        home = app.sidebar.button(key="dashboard-home")
        assert home.label == "Portfolio"
        assert home.proto.type == "tertiary"
        assert not home.proto.icon
        home.click().run()
        assert not app.exception
        assert app.title[0].value == "Portfolio overview"
        assert app.sidebar.radio(key="dashboard-view").value is None
        assert app.sidebar.radio(key="dashboard-data-view").value is None
        assert app.sidebar.selectbox(key="dashboard-date").value == day
        assert app.sidebar.selectbox(key="dashboard-currency").value == "EUR"
        assert app.sidebar.selectbox(key="dashboard-language").value == "en"


def test_shared_date_keeps_partially_imported_valuations_separate(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    database = tmp_path / "private" / "portfolio.sqlite3"
    save_portfolio(database, preview_portfolio(json.dumps(portfolio_seed).encode()))
    portfolio_seed["as_of"] = "2025-03-20"
    save_cash_snapshot(database, preview_cash_seed(json.dumps(portfolio_seed).encode()))

    full_day = date(2025, 2, 20)
    partial_day = date(2025, 3, 20)
    app = AppTest.from_file(_APP, default_timeout=30).run()
    assert app.sidebar.selectbox(key="dashboard-date").value == full_day
    assert app.metric[0].value == "710,00 PLN"
    assert not any(section.label == "Wartość portfela w czasie" for section in app.main.expander)
    assert not app.get("vega_lite_chart")

    legacy_app = AppTest.from_file(_APP, default_timeout=30)
    legacy_app.session_state["dashboard-date"] = partial_day
    legacy_app.run()
    assert not legacy_app.exception
    assert legacy_app.sidebar.selectbox(key="dashboard-date").value == full_day

    app.sidebar.radio(key="dashboard-view").set_value("Papiery wartościowe").run()
    app.sidebar.selectbox(key="dashboard-date").set_value(partial_day).run()
    assert app.info[0].value == "Brak danych z tej kategorii dla wybranej daty."
    app.sidebar.button(key="dashboard-home").click().run()
    assert app.sidebar.selectbox(key="dashboard-date").value == partial_day

    app.sidebar.radio(key="dashboard-view").set_value("Papiery wartościowe").run()
    app.sidebar.selectbox(key="dashboard-date").set_value(full_day).run()
    assert app.dataframe[0].value["Instrument"].tolist() == ["Syntetyczny ETF"]
    app.sidebar.radio(key="dashboard-view").set_value("Gotówka").run()
    assert not app.exception
    assert app.sidebar.selectbox(key="dashboard-date").value == full_day
    assert app.metric[0].value == "100,00 PLN"


def test_reporting_currency_is_shared_and_history_uses_each_dates_rate(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    database = tmp_path / "private" / "portfolio.sqlite3"
    portfolio_seed["fx_rates_pln_per_unit"]["EUR"] = "4"
    save_portfolio(database, preview_portfolio(json.dumps(portfolio_seed).encode()))
    portfolio_seed["as_of"] = "2025-03-10"
    save_cash_snapshot(database, preview_cash_seed(json.dumps(portfolio_seed).encode()))
    portfolio_seed["as_of"] = "2025-03-20"
    portfolio_seed["fx_rates_pln_per_unit"]["EUR"] = "5"
    save_portfolio(database, preview_portfolio(json.dumps(portfolio_seed).encode()))

    app = AppTest.from_file(_APP, default_timeout=30).run()
    app.sidebar.selectbox(key="dashboard-currency").set_value("EUR").run()
    assert not app.exception
    assert app.metric[0].value == "142,00 EUR"
    assert _history_values(app)["Majątek netto bez IKZE"] == [
        (date(2025, 2, 20), 177.5),
        (date(2025, 3, 20), 142),
    ]
    assert app.metric[0].delta == "-35,50 EUR"
    assert "Zmiana od 20.02.2025 obejmuje zmiany wycen, wpłaty i wypłaty." in [
        item.value for item in app.main.caption
    ]

    for pane, total in (
        ("Gotówka", "20,00 EUR"),
        ("Obligacje detaliczne", "42,00 EUR"),
        ("Papiery wartościowe", "30,00 EUR"),
    ):
        app.sidebar.radio(key="dashboard-view").set_value(pane).run()
        assert not app.exception
        assert app.metric[0].value == total
        assert app.sidebar.selectbox(key="dashboard-currency").value == "EUR"
    assert app.dataframe[1].value["Waluta"].tolist() == ["USD"]

    portfolio_seed["as_of"] = "2025-04-20"
    save_cash_snapshot(database, preview_cash_seed(json.dumps(portfolio_seed).encode()))
    app.run()
    app.sidebar.radio(key="dashboard-view").set_value("Gotówka").run()
    app.sidebar.selectbox(key="dashboard-date").set_value(date(2025, 4, 20)).run()
    assert not app.exception
    assert app.sidebar.selectbox(key="dashboard-currency").value == "EUR"
    assert "Brak kursu EUR dla wybranej daty." in [warning.value for warning in app.sidebar.warning]
    assert app.metric[0].value == "—"


def test_english_preference_in_link_translates_import_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    app = AppTest.from_file(_APP, default_timeout=30)
    app.query_params["lang"] = "en"
    app.run()
    assert app.title[0].value == "Portfolio overview"
    app.sidebar.radio(key="dashboard-data-view").set_value("Import wyceny").run()
    app.file_uploader(key="portfolio-upload").upload("sample.json", b"{invalid").run()
    assert not app.exception
    assert app.title[0].value == "Import valuation"
    assert app.error[0].value == "Check the data in the file."
    assert app.text[0].value == "The file is not valid JSON."
