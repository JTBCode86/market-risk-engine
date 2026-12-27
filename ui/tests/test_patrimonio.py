import pytest
from conftest import position, run

from wealth_charts import INVESTED, PORTFOLIO, SELIC, wealth_table

DAILY = [
    {"day": "2026-01-02", "value": 1000.0, "invested": 1000.0, "selic": 1000.0, "drawdown": 0.0},
    {"day": "2026-01-05", "value": 900.0, "invested": 1000.0, "selic": 1001.0, "drawdown": -0.1},
    {"day": "2026-02-02", "value": 1600.0, "invested": 1500.0, "selic": 1510.0, "drawdown": 0.0},
]
DROP = {"pct": -0.1, "peak": "2026-01-02", "trough": "2026-01-05", "recovered": "2026-02-02"}
RESULT = {
    "start": "2026-01-02", "end": "2026-02-02", "initial": 1000.0, "monthly": 500.0,
    "contributions": 1, "invested": 1500.0, "final": 1600.0, "selic_final": 1510.0,
    "total_return": 0.1, "selic_return": 0.01, "max_drawdown": DROP, "weights": {"AAA": 1.0},
    "excluded": [], "proxies": [], "without_income": [], "income_added": [],
    "dividends_added": [], "dividends_in_price": [],
    "at_market": [], "contracted": [],
    "daily": DAILY,
}  # fmt: skip


def portfolio(**payload):
    items = [
        position() | {"asset_type": "ACAO", "market_value": 700.0},
        position() | {"asset_type": "FII", "market_value": 100.0},
        position() | {"asset_type": "RENDA_FIXA", "market_value": 200.0},
        position() | {"asset_type": "OPCAO", "market_value": 50.0},
    ]
    return {"payload": {"csv": "x"} | payload, "name": "Minha", "summary": {"items": items}}


def page(result=None, **payload):
    state = {"wealth": result} if result else {}
    return run("views/patrimonio.py", portfolio_file=portfolio(**payload), **state)


def test_needs_a_portfolio():
    assert "Envie a sua carteira" in run("views/patrimonio.py").info[0].value


def test_sends_the_choices_with_the_portfolio(api):
    app = page()
    assert not api.calls and not app.radio
    # opcoes nao contam no valor inicial
    assert app.number_input[0].value == 1000
    app.selectbox[0].set_value(24)
    app.number_input[1].set_value(500.0)
    app.text_input[0].set_value("NOVO3=ANTIGO3")
    api.answers["portfolio/wealth"] = RESULT
    app.button[0].click().run()
    assert not app.exception
    assert api.sent("portfolio/wealth") == [
        {"csv": "x", "months": 24, "initial": 1000.0, "monthly": 500.0, "proxies": "NOVO3=ANTIGO3"}
    ]
    assert app.session_state["wealth"] == RESULT


def test_asks_about_the_prices_only_when_the_user_sent_them(api):
    api.answers["portfolio/wealth"] = (422, {"detail": "informe em csv_adjusted"})
    app = page(prices_csv="p")
    app.button[0].click().run()
    assert app.error[0].value == "informe em csv_adjusted"
    app.radio[0].set_value(False)
    app.button[0].click().run()
    assert [sent["csv_adjusted"] for sent in api.sent("portfolio/wealth")] == [None, False]


def test_shows_the_result():
    app = page(RESULT | {"final": 124_328.87})
    assert [m.value for m in app.metric] == ["R$ 124.329", "R$ 1.510", "-10,0%"]
    assert "mais 1 aportes" not in app.caption[1].value
    assert "mais 1 aporte de" in app.caption[1].value
    assert any("voltou ao pico em 02/02/2026" in m.value for m in app.markdown)
    assert not app.warning and not app.info


@pytest.mark.parametrize(
    ("change", "kind", "text"),
    [
        ({"excluded": ["CRI1"]}, "info", "Ficaram de fora: CRI1"),
        ({"at_market": ["LTN2031", "LFT2029"]}, "info", "**LTN2031, LFT2029**: preço de venda"),
        ({"contracted": ["CDB"]}, "info", "**CDB**: taxa contratada"),
        ({"without_income": ["AAA"]}, "warning", "proventos de AAA"),
        (
            {"proxies": [{"ticker": "NOVO3", "proxy": "ANTIGO3", "until": "2026-01-05"}]},
            "warning",
            "só tem preços desde 05/01/2026",
        ),
        (
            {"income_added": [{"ticker": "HGLG11", "months": 10, "gaps": 2}]},
            "info",
            "Em 2 meses não havia",
        ),
        ({"max_drawdown": None}, "info", "não ficou abaixo do pico"),
        ({"max_drawdown": DROP | {"recovered": None}}, "markdown", "ainda não tinha voltado"),
        ({"contributions": 0, "monthly": 0.0}, "caption", "sem aportes"),
    ],
)
def test_says_what_is_different(change, kind, text):
    app = page(RESULT | change)
    assert any(text in item.value for item in getattr(app, kind))


def test_the_chart_has_the_three_lines():
    table = wealth_table(DAILY)
    last = table[table["dia"] == "2026-02-02"].set_index("serie")["texto"].to_dict()
    assert last == {PORTFOLIO: "R$ 1.600,00", SELIC: "R$ 1.510,00", INVESTED: "R$ 1.500,00"}


def test_says_what_was_done_with_the_informed_dividends():
    added = [{"ticker": "ABCD3", "payments": 1}]
    app = page(RESULT | {"dividends_added": added, "dividends_in_price": ["DEMO3"]})
    first, second = (i.value for i in app.info)
    assert "ABCD3 (1 pagamento no período)" in first and "data com" in first
    assert "DEMO3" in second and "já os inclui" in second
    assert not page(RESULT).info
