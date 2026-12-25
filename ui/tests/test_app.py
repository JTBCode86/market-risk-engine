from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

from monitoring import brl, history_table, latest, percent, usage_chart, usage_table

APP = str(Path(__file__).parents[1] / "app.py")
RESULT = {"positions": 1, "market_value": 1234.5}


def item(usage=0.5, status="OK", at="2026-12-25T02:30:00Z", **changes):
    return {
        "checked_at": at, "limit_id": 1, "scope": "PORTFOLIO", "method": "historical",
        "confidence": 0.99, "horizon_days": 1, "var_amount": usage * 1000,
        "limit_amount": 1000.0, "warning_pct": 0.8, "usage": usage, "status": status,
    } | changes  # fmt: skip


class FakeApi:
    """Responde no lugar da API Java e guarda o que foi pedido."""

    def __init__(self):
        self.answers = {"limits/portfolios": [], "portfolio/validate": RESULT}
        self.calls = []

    def __call__(self, method, url, timeout, **kwargs):
        path = url.split("/api/")[1]
        self.calls.append((path, kwargs))
        answer = self.answers[path]
        if isinstance(answer, Exception):
            raise answer
        response = requests.Response()
        response.status_code, body = answer if isinstance(answer, tuple) else (200, answer)
        response.json = lambda: body
        return response


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(requests, "request", fake)
    return fake


def run():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    return app


def calculate(app, name="Minha"):
    app.sidebar.text_input[0].set_value(name)
    app.sidebar.file_uploader[0].upload("c.csv", b"\xef\xbb\xbfcsv", "text/csv").run()
    app.sidebar.button[0].click().run()
    assert not app.exception
    return app


def test_brazilian_numbers():
    assert brl(1234567.891) == "R$ 1.234.567,89"
    assert percent(8.1623) == "816,2%"


def test_history_uses_brasilia_time_and_latest_keeps_one_calculation():
    items = [item(), item(at="2026-12-26T12:00:00.5Z"), item(at="2026-12-26T12:00:00.5Z")]
    assert str(history_table(items)["quando"][0]) == "2026-12-24 23:30:00"
    assert latest(items) == items[1:]


def test_worst_usage_comes_first_and_does_not_stretch_the_chart():
    table = usage_table([item(), item(9.0, "BREACHED", scope="ACAO", horizon_days=10)])
    assert table["limite"][0] == "Ações, histórico, 99%, 10 dias"
    (rows, *_) = usage_chart(table).to_dict()["datasets"].values()
    assert [row["barra"] for row in rows] == [1.5, 0.5]
    assert rows[0]["rotulo"] == "900,0%  ✕ Estourado"


def test_empty_history_explains_what_to_do(api):
    assert "Ainda não há histórico" in run().info[0].value


def test_shows_the_last_calculation_and_starts_at_the_worst_limit(api):
    api.answers["limits/portfolios"] = ["A", "B"]
    api.answers["limits/history"] = [
        item(3.0, "BREACHED"),
        item(0.5, at="2026-12-25T12:00:00Z"),
        item(0.9, "WARNING", at="2026-12-25T12:00:00Z", scope="ACAO"),
    ]
    app = run()
    assert [m.value for m in app.metric] == ["1", "1", "0"]
    assert app.selectbox[1].value.startswith("Ações")
    assert app.caption[1].value.startswith("25/12/2026 às 09:00")


def test_calculates_with_the_name_and_selects_that_portfolio(api):
    api.answers["portfolio/var"] = {
        "limits": {"status": "OK", "items": [item()], "recorded": True}
    }
    app = run()
    api.answers["limits/portfolios"] = ["A", "Minha"]
    api.answers["limits/history"] = [item()]
    calculate(app)
    sent = next(kwargs for path, kwargs in api.calls if path == "portfolio/var")
    assert sent["json"] == {"csv": "csv", "portfolio": "Minha"}
    assert app.selectbox[0].value == "Minha"
    assert not app.warning


@pytest.mark.parametrize(
    ("limits", "kind", "text"),
    [
        ({"status": "UNAVAILABLE", "items": []}, "error", "não foram verificados"),
        ({"status": "NO_LIMITS", "items": []}, "info", "Nenhum limite cadastrado"),
        ({"status": "OK", "items": [item()]}, "warning", "não foi gravado"),
    ],
)
def test_says_when_limits_were_not_checked_or_saved(api, limits, kind, text):
    api.answers["portfolio/var"] = {"limits": limits | {"recorded": False}}
    app = calculate(run())
    assert text in getattr(app.main, kind)[0].value


@pytest.mark.parametrize(
    ("answer", "text"),
    [
        ((422, {"detail": ["linha 2: ação inválida", "linha 3: preço"]}), "linha 3: preço"),
        ((503, {"detail": "banco de dados indisponivel"}), "banco de dados indisponivel"),
        ((500, None), "Erro 500"),
        (requests.ConnectionError(), "Não foi possível falar com a API"),
        (requests.ReadTimeout(), "demorou demais"),
    ],
)
def test_api_failures_become_messages(api, answer, text):
    api.answers["portfolio/var"] = answer
    app = calculate(run())
    assert text in app.sidebar.error[0].value
    api.answers["limits/portfolios"] = answer
    assert text in run().error[0].value
