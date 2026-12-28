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

    app.sidebar.radio[0].set_value("Import gotówki").run()
    app.file_uploader[0].upload("synthetic.json", json.dumps(seed).encode()).run()
    assert not app.exception
    assert app.subheader[0].value == "Podgląd wyceny na 20.02.2025"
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
    app.sidebar.radio[0].set_value("Import gotówki").run()
    app.file_uploader[0].upload("synthetic.json", b"{invalid").run()

    assert not app.exception
    assert len(app.error) == 1
    assert not app.button
    assert not (tmp_path / "private").exists()
