from datetime import date
from io import StringIO

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from scipy.optimize import brentq
from test_credit_var import CRI, STOCK, T, curves  # noqa: F401
from test_credit_var import HEADER as CREDIT_HEADER
from test_option_var import HEADER, SPOT, _bs, _option, market  # noqa: F401

from market_risk_engine.api import app, get_market_index_provider
from market_risk_engine.business_days import business_days
from market_risk_engine.market_data import DemoPriceProvider
from market_risk_engine.market_index import MarketIndexUnavailable
from market_risk_engine.stress import MAX_SCENARIOS, STANDARD_SCENARIOS, parse_scenarios

STOCKS = "ACAO,AAA,500,40,,,,,,\nFII,BBB,-100,100,,,,,,\n"
LTN = "RENDA_FIXA,LTN2029,100,770,2029-01-01,,,,,\n"
COLUMNS = "name,stocks,funds,nominal_rates,real_rates,spread,volatility\n"


def _post(rows, header=HEADER, **extra):
    return TestClient(app).post("/portfolio/stress", json={"csv": header + rows, **extra})


def _scenario(resp, name):
    assert resp.status_code == 200, resp.text
    return next(s for s in resp.json()["scenarios"] if s["scenario"]["name"] == name)


def test_stocks_and_funds_move_by_their_own_shock(market):  # noqa: F811
    body = _post(STOCKS).json()
    assert [s["scenario"]["name"] for s in body["scenarios"]] == [
        s.name for s in STANDARD_SCENARIOS
    ]
    crisis = body["scenarios"][0]
    # 20 mil comprados em acoes caem 30%; 10 mil vendidos em FII caem 15% e dao lucro
    assert crisis["by_class"] == [
        {"asset_class": "ACAO", "pnl": pytest.approx(-6000)},
        {"asset_class": "FII", "pnl": pytest.approx(1500)},
    ]
    assert crisis["pnl"] == pytest.approx(-4500)
    assert crisis["pct"] == pytest.approx(-0.15)


def test_government_bond_is_repriced_with_the_nominal_rate(market):  # noqa: F811
    day = market.dates[-1].date()
    years = business_days(day, date(2029, 1, 1)) / 252
    rate = market.pre[-1]
    only_real = COLUMNS + "real,0,0,0,0.05,0.05,1\n"
    resp = _post(LTN, scenarios_csv=only_real)
    expected = 77000 * (((1 + rate) / (1 + rate + 0.025)) ** years - 1)
    assert _scenario(resp, "market_crisis")["pnl"] == pytest.approx(expected)
    assert _scenario(resp, "real")["pnl"] == pytest.approx(0, abs=1e-6)


def test_credit_is_repriced_with_real_rate_and_spread_together(curves):  # noqa: F811
    real = curves.ipca[-1]
    resp = _post(CRI + STOCK, CREDIT_HEADER)
    item = _scenario(resp, "credit_crisis")
    # um pagamento so: (1 + juro real) * (1 + spread), com spread de 2% que vai a 6%
    growth = (1 + real) * 1.02 / ((1 + real + 0.01) * 1.06)
    by_class = {c["asset_class"]: c["pnl"] for c in item["by_class"]}
    assert by_class["CRI"] == pytest.approx(98000 * (growth**T - 1))
    assert by_class["ACAO"] == pytest.approx(-3850)
    assert item["pnl"] == pytest.approx(sum(by_class.values()))


@pytest.mark.parametrize("kind", ["CALL", "PUT"])
def test_option_is_repriced_with_all_shocks_together(market, kind):  # noqa: F811
    rate, price = market.pre[-1], 3.7
    vol = brentq(lambda v: _bs(kind, SPOT, rate, v) - price, 0.01, 2)
    # exercicio europeu, para a formula fechada valer tambem na put
    resp = _post(_option("OPT1", -1000, price, kind, "EUROPEAN,"))
    item = _scenario(resp, "market_crisis")
    after = _bs(kind, SPOT * 0.7, rate + 0.025, vol * 1.5)
    assert item["pnl"] == pytest.approx(-1000 * (after - price), rel=1e-4)


def test_option_on_a_fund_follows_the_funds_shock(market):  # noqa: F811
    option = "OPCAO,OPTB,100,6,2027-06-18,100,CALL,BBB,,\n"
    text = COLUMNS + "only_stocks,-0.5,0,0,0,0,0\nonly_funds,0,-0.5,0,0,0,0\n"
    resp = _post("FII,BBB,1,100,,,,,,\n" + option, scenarios_csv=text)
    assert _scenario(resp, "only_stocks")["pnl"] == pytest.approx(0, abs=1e-6)
    # as opcoes viram po e a cota perde metade
    assert _scenario(resp, "only_funds")["pnl"] == pytest.approx(-650, abs=1)


def test_worst_days_match_the_price_history(market):  # noqa: F811
    prices = market.stocks.prices
    returns = prices.to_numpy()[1:] / prices.to_numpy()[:-1] - 1
    pnl = returns @ [500 * 40, -100 * 100]
    order = pnl.argsort()[:5]
    body = _post(STOCKS).json()
    assert [d["day"] for d in body["worst_days"]] == [
        str(prices.index[i + 1].date()) for i in order
    ]
    assert [d["pnl"] for d in body["worst_days"]] == pytest.approx(list(pnl[order]))
    for d in body["worst_days"]:
        assert d["pnl"] == pytest.approx(sum(c["pnl"] for c in d["by_class"]))
        assert d["pct"] == pytest.approx(d["pnl"] / 30000)


def test_user_scenarios_come_after_the_standard_ones(market):  # noqa: F811
    body = _post(STOCKS, scenarios_csv="name,stocks\n minha crise ,-0.4\n").json()
    last = body["scenarios"][-1]
    assert len(body["scenarios"]) == len(STANDARD_SCENARIOS) + 1
    assert last["scenario"]["name"] == "minha crise"
    assert (last["scenario"]["funds"], last["pnl"]) == (0, pytest.approx(-8000))


def test_extreme_limits_are_calculated(market):  # noqa: F811
    text = COLUMNS + "piso,-1,-1,-0.2,-0.2,-0.2,-0.9\nteto,1,1,0.2,0.2,0.2,3\n"
    rows = STOCKS + LTN + _option("CALL1", -100, 3.7, "CALL") + _option("PUT1", 100, 3, "PUT")
    resp = _post(rows, scenarios_csv=text)
    # todas as acoes a zero: perde 20 mil nelas e ganha 10 mil nos FIIs vendidos
    by_class = {c["asset_class"]: c["pnl"] for c in _scenario(resp, "piso")["by_class"]}
    assert (by_class["ACAO"], by_class["FII"]) == (pytest.approx(-20000), pytest.approx(10000))
    assert _scenario(resp, "teto")["pnl"] != 0


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("name,stocks\na,-30\n", "stocks = -30 invalido"),
        ("name,nominal_rates\na,2\n", "nominal_rates = 2 invalido"),
        ("name,stocks\na,abc\n", "stocks = abc invalido"),
        ("name,stocks\na,inf\n", "stocks = inf invalido"),
        ("name,acoes\na,-0.3\n", "coluna desconhecida: acoes"),
        ("stocks\n-0.3\n", "falta a coluna name"),
        ("name,stocks\n,-0.3\n", "cenario 1: falta o nome"),
        ("name,stocks\na,0\na,0\n", "cenario a: nome repetido"),
        ("name,stocks\nrally,0\n", "cenario rally: nome repetido"),
        ("name,stocks\n", "use de 1 a"),
        ("\n", "CSV de cenarios invalido"),
        ("name\n" + "".join(f"c{i}\n" for i in range(MAX_SCENARIOS + 1)), "use de 1 a"),
    ],
)
def test_invalid_scenarios_are_explained_before_downloading(market, text, message):  # noqa: F811
    resp = _post(STOCKS, scenarios_csv=text)
    assert resp.status_code == 422
    assert message in resp.json()["detail"]
    assert market.stocks.tickers is None


def test_empty_cells_are_zero():
    (scenario,) = parse_scenarios("name,stocks,spread\na,,0.01\n")
    assert (scenario.stocks, scenario.spread) == (0, 0.01)


def test_api_schema_shows_the_scenarios_field():
    schema = TestClient(app).get("/openapi.json").json()
    body = schema["paths"]["/portfolio/stress"]["post"]["requestBody"]["content"]
    assert body["application/json"]["schema"]["$ref"].endswith("/StressPayload")


class FakeIndex:
    def __init__(self, levels):
        self.levels = levels

    def get_levels(self, start, end):
        if self.levels is None:
            raise MarketIndexUnavailable("indice ainda nao baixado")
        return self.levels.loc[str(start) : str(end)]


@pytest.fixture
def index(market):  # noqa: F811
    """Um mercado que explica AAA por inteiro: ela anda o dobro dele."""
    stock = market.stocks.prices["AAA"].pct_change().fillna(0)
    fake = FakeIndex((1 + stock / 2).cumprod())
    app.dependency_overrides[get_market_index_provider] = lambda: fake
    return fake


def _with_beta(resp, name):
    result = _scenario(resp, name)["with_beta"]
    return result["pnl"], {c["asset_class"]: c["pnl"] for c in result["by_class"]}


def test_beta_multiplies_the_stock_shock_and_leaves_funds_alone(index):
    resp = _post(STOCKS, scenarios_csv="name,stocks,funds\nqueda,-0.1,-0.15\n")
    (beta,) = resp.json()["betas"]
    assert (beta["ticker"], beta["market"]) == ("AAA", "funds")
    assert (beta["beta"], beta["correlation"]) == (pytest.approx(2), pytest.approx(1))
    assert resp.json()["beta_problem"] is None
    # 20 mil em acoes caem 10% x 2; os 10 mil vendidos em FII, os mesmos 15%
    pnl, by_class = _with_beta(resp, "queda")
    assert by_class == {"ACAO": pytest.approx(-4000), "FII": pytest.approx(1500)}
    assert pnl == pytest.approx(-2500)
    assert _scenario(resp, "queda")["with_beta"]["pct"] == pytest.approx(-2500 / 30000)
    # o resultado de sempre nao muda
    assert _scenario(resp, "queda")["pnl"] == pytest.approx(-500)


def test_high_beta_never_takes_a_stock_below_zero(index):
    resp = _post(STOCKS, scenarios_csv="name,stocks\nqueda,-0.8\n")
    assert _with_beta(resp, "queda")[0] == pytest.approx(-20000)


def test_option_follows_the_beta_of_its_underlying(index, market):  # noqa: F811
    rate, price = market.pre[-1], 3.7
    vol = brentq(lambda v: _bs("CALL", SPOT, rate, v) - price, 0.01, 2)
    text = "name,stocks\nqueda,-0.1\n"
    resp = _post(_option("OPT1", -1000, price, "CALL", "EUROPEAN,"), scenarios_csv=text)
    assert [b["ticker"] for b in resp.json()["betas"]] == ["AAA"]
    expected = -1000 * (_bs("CALL", SPOT * 0.8, rate, vol) - price)
    assert _with_beta(resp, "queda")[0] == pytest.approx(expected, rel=1e-4)


def test_beta_uses_only_the_days_both_have(index):
    complete = index.levels
    index.levels = complete.drop(complete.index[50:60])
    (beta,) = _post(STOCKS).json()["betas"]
    assert beta["beta"] == pytest.approx(2, rel=0.05)
    index.levels = complete.iloc[-100:]
    body = _post(STOCKS).json()
    assert "so 100 datas em comum" in body["beta_problem"]


def test_without_the_index_the_usual_result_still_comes(index):
    index.levels = None
    body = _post(STOCKS).json()
    assert body["beta_problem"] == "indice ainda nao baixado"
    assert body["betas"] == []
    assert body["scenarios"][0]["with_beta"] is None
    assert body["scenarios"][0]["pnl"] == pytest.approx(-4500)


def test_portfolio_without_stocks_has_no_beta_and_no_problem(index):
    index.levels = None
    for rows in ("FII,BBB,1,100,,,,,,\n", LTN):
        body = _post(rows).json()
        assert (body["betas"], body["beta_problem"]) == ([], None)


def test_demo_tickers_follow_the_fictitious_market_with_their_own_strength():
    # nao pede o indice real, que aqui nao existe
    body = _post("".join(f"ACAO,DEMO{i},10,40,,,,,,\n" for i in range(3, 9))).json()
    assert {b["market"] for b in body["betas"]} == {"demo"}
    betas = [b["beta"] for b in body["betas"]]
    assert all(0.2 < b < 1.9 for b in betas) and max(betas) - min(betas) > 0.3


def test_demo_ticker_with_the_user_prices_follows_the_real_index():
    demo = DemoPriceProvider()
    end = pd.Timestamp.now(tz="UTC").date() - pd.Timedelta(days=1)
    start = end - pd.Timedelta(days=370)
    prices = demo.get_prices(["DEMO3"], start, end)
    changes = np.tile([0.01, -0.01], len(prices))[: len(prices)]
    index = FakeIndex(pd.Series(np.cumprod(1 + changes), index=prices.index))
    app.dependency_overrides[get_market_index_provider] = lambda: index
    text = StringIO()
    prices.rename_axis("date").to_csv(text)
    try:
        (beta,) = _post("ACAO,DEMO3,10,40,,,,,,\n", prices_csv=text.getvalue()).json()["betas"]
    finally:
        app.dependency_overrides.clear()
    assert beta["market"] == "funds"
