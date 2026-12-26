from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

UI = Path(__file__).parents[1]


def position(**changes):
    empty = ["maturity", "rate", "index", "rating", "spread", "option_type", "strike", "underlying"]
    empty += ["underlying_price", "nominal", "coupon_months", "amortization", "exercise_style"]
    empty += ["bid", "ask"]
    position = {"asset_type": "ACAO", "ticker": "DEMO3", "quantity": 10.0, "price": 123.45}
    return position | dict.fromkeys(empty) | {"market_value": 1234.5} | changes


def limit_item(usage=0.5, status="OK", at="2026-12-25T02:30:00Z", **changes):
    return {
        "checked_at": at, "limit_id": 1, "scope": "PORTFOLIO", "method": "historical",
        "confidence": 0.99, "horizon_days": 1, "var_amount": usage * 1000,
        "limit_amount": 1000.0, "warning_pct": 0.8, "usage": usage, "status": status,
    } | changes  # fmt: skip


class FakeApi:
    """Responde no lugar da API Java e guarda o que foi pedido."""

    def __init__(self):
        summary = {"positions": 1, "market_value": 1234.5, "items": [position()]}
        self.answers = {"limits": [], "portfolios": [], "limits/portfolios": [], "portfolio/validate": summary}
        self.calls = []

    def __call__(self, method, url, timeout, **kwargs):
        path = url.split("/api/")[1]
        self.calls.append((method, path, kwargs))
        # uma resposta so para o metodo, como ("POST", "limits"), vale mais que a do caminho
        answer = self.answers.get((method, path)) or self.answers[path]
        if isinstance(answer, Exception):
            raise answer
        response = requests.Response()
        response.status_code, body = answer if isinstance(answer, tuple) else (200, answer)

        def read():
            if isinstance(body, ValueError):  # a resposta nao e um JSON
                raise body
            return body

        response.json = read
        if isinstance(body, bytes):
            response._content = body
        return response

    def sent(self, path, method="POST"):
        wanted = (method, path)
        return [kwargs.get("json") for *called, kwargs in self.calls if tuple(called) == wanted]


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(requests, "request", fake)
    return fake


def run(page="app.py", **state):
    app = AppTest.from_file(str(UI / page), default_timeout=30)
    for key, value in state.items():
        app.session_state[key] = value
    app.run()
    assert not app.exception
    return app
