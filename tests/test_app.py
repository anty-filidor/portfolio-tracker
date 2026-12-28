import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

_APP = Path(__file__).resolve().parents[1] / "app.py"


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

    app.sidebar.radio[0].set_value("Import wyceny").run()
    app.selectbox(key="import-scope").set_value("Gotówka").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(seed).encode()).run()
    assert not app.exception
    assert app.subheader[-1].value == "Podgląd wyceny na 20.02.2025"
    assert app.metric[0].value == "47,00 PLN"
    assert not database.exists()

    app.button[0].click().run()
    assert database.is_file()
    assert "Wycena zapisana" in app.success[0].value

    app.sidebar.radio[0].set_value("Gotówka").run()
    assert not app.exception
    assert app.selectbox[0].value == date(2025, 2, 20)
    assert len(app.dataframe) == 1
    assert app.metric[0].value == "47,00 PLN"


def test_invalid_file_shows_an_error_and_leaves_no_database(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    app = AppTest.from_file(_APP, default_timeout=10).run()
    app.sidebar.radio[0].set_value("Import wyceny").run()
    app.selectbox(key="import-scope").set_value("Gotówka").run()
    app.file_uploader[0].upload("synthetic.json", b"{invalid").run()

    assert not app.exception
    assert len(app.error) == 1
    assert not app.button
    assert not (tmp_path / "private").exists()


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
    app.sidebar.radio[0].set_value("Import wyceny").run()
    app.selectbox(key="import-scope").set_value("Papiery wartościowe").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(securities_seed).encode()).run()
    assert not app.exception
    assert "Podgląd wyceny na 20.02.2025" in app.markdown[0].value
    assert not (tmp_path / "private" / "portfolio.sqlite3").exists()

    app.button[0].click().run()
    assert "Wycena zapisana" in app.success[0].value
    app.sidebar.radio[0].set_value("Papiery wartościowe").run()
    assert len(app.dataframe[0].value) == 2

    app.session_state["holdings-2025-02-20-Wszystkie"] = {"selection": {"rows": [1]}}
    app.run()
    assert not app.exception
    assert app.subheader[0].value == "Historia zakupów"
    assert app.dataframe[1].value["Jednostki"].tolist() == ["3"]

    app.radio(key="securities-grouping").set_value("Według instrumentu").run()
    assert app.dataframe[0].value["Jednostki"].tolist() == ["8"]
    assert app.dataframe[0].value["Konta"].tolist() == [2]


def test_complete_dashboard_and_history(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    app = AppTest.from_file(_APP, default_timeout=30).run()
    app.sidebar.radio[0].set_value("Import wyceny").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(portfolio_seed).encode()).run()
    assert not app.exception
    assert not (tmp_path / "private" / "portfolio.sqlite3").exists()
    app.button[0].click().run()
    assert "Wycena zapisana" in app.success[0].value
    app.sidebar.radio[0].set_value("Podsumowanie").run()
    assert app.metric[0].value == "960,00 PLN"
    assert len(app.dataframe[0].value) == 5
    assert not any(heading.value == "Historia wycen" for heading in app.subheader)

    for section in ("Obligacje detaliczne", "Nieruchomości", "Emerytura"):
        app.sidebar.radio[0].set_value(section).run()
        assert not app.exception
        assert app.title[0].value == section
        assert app.dataframe

    portfolio_seed["as_of"] = "2025-03-20"
    app.sidebar.radio[0].set_value("Import wyceny").run()
    app.file_uploader[0].upload("synthetic-later.json", json.dumps(portfolio_seed).encode()).run()
    app.button[0].click().run()
    app.sidebar.radio[0].set_value("Podsumowanie").run()
    assert not app.exception
    assert any(heading.value == "Historia wycen" for heading in app.subheader)
    assert len(app.dataframe[-1].value) == 2


def test_correction_requires_separate_confirmation(
    portfolio_seed: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    app = AppTest.from_file(_APP, default_timeout=30).run()
    app.sidebar.radio[0].set_value("Import wyceny").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(portfolio_seed).encode()).run()
    app.button[0].click().run()
    portfolio_seed["property"]["estimated_market_value_pln"] = "610"
    app.file_uploader[0].upload(
        "synthetic-correction.json", json.dumps(portfolio_seed).encode()
    ).run()
    assert not app.exception
    assert app.button[0].label == "Zapisz korektę"
    assert app.button[0].disabled
    app.checkbox[0].check().run()
    app.button[0].click().run()
    app.sidebar.radio[0].set_value("Podsumowanie").run()
    assert app.metric[0].value == "970,00 PLN"
