import math
from datetime import date

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from scipy.stats import norm
from test_fixed_income import FakeCurves

from market_risk_engine.api import app, get_curve_provider, get_price_provider
from market_risk_engine.business_days import business_days
from market_risk_engine.curves import Curve
from market_risk_engine.greeks import mark_option
from market_risk_engine.option_var import full_change
from market_risk_engine.options import Option, option_price
from market_risk_engine.portfolio import ExerciseStyle, OptionKind, Position

HEADER = (
    "asset_type,ticker,quantity,price,maturity,strike,option_type,underlying,"
    "exercise_style,underlying_price\n"
)
DAY, MATURITY = date(2026, 12, 23), date(2027, 6, 18)
YEARS = business_days(DAY, MATURITY) / 252
SPOT, STRIKE = 40.0, 42.0


class FakePrices:
    """AAA oscila 2% ao dia e termina em 40; BBB, 1%."""

    def __init__(self, dates):
        rng = np.random.default_rng(11)
        prices = pd.DataFrame(
            np.cumprod(1 + rng.normal(0, [0.02, 0.01], (len(dates), 2)), axis=0),
            index=dates,
            columns=["AAA", "BBB"],
        )
        self.prices = prices / prices.iloc[-1] * [SPOT, 100]
        self.tickers = None

    def get_prices(self, tickers, start, end):
        self.tickers = tickers
        return self.prices.reindex(columns=tickers)


@pytest.fixture
def market():
    curves = FakeCurves()
    curves.stocks = FakePrices(curves.dates)
    app.dependency_overrides[get_curve_provider] = lambda: curves
    app.dependency_overrides[get_price_provider] = lambda: curves.stocks
    yield curves
    app.dependency_overrides.clear()


def _post(rows):
    return TestClient(app).post("/portfolio/var", json={"csv": HEADER + rows})


def _option(ticker, quantity, price, kind, extra=","):
    return f"OPCAO,{ticker},{quantity},{price},{MATURITY},{STRIKE},{kind},AAA,{extra}\n"


def _bs(kind, spot, rate, vol):
    """Black-Scholes refeito aqui, com juro anual efetivo."""
    deviation = vol * math.sqrt(YEARS)
    present = STRIKE / (1 + rate) ** YEARS
    d1 = np.log(spot / present) / deviation + deviation / 2
    sign = 1 if kind == "CALL" else -1
    return sign * (spot * norm.cdf(sign * d1) - present * norm.cdf(sign * (d1 - deviation)))


def _delta_rho(kind, rate, vol):
    deviation = vol * math.sqrt(YEARS)
    present = STRIKE / (1 + rate) ** YEARS
    d1 = math.log(SPOT / present) / deviation + deviation / 2
    sign = 1 if kind == "CALL" else -1
    rho = sign * YEARS * present / (1 + rate) * norm.cdf(sign * (d1 - deviation))
    return sign * norm.cdf(sign * d1), rho


def test_var_matches_independent_calculation(market):
    rate, vol = market.pre[-1], 0.35
    call, put = _bs("CALL", SPOT, rate, vol), _bs("PUT", SPOT, rate, vol)
    resp = _post(
        "ACAO,AAA,500,40,,,,,,\nFII,BBB,10,100,,,,,,\n"
        + _option("CALL1", -1000, call, "CALL")
        + _option("PUT1", 300, put, "PUT")
    )
    assert resp.status_code == 200
    body = resp.json()
    assert market.stocks.tickers == ["AAA", "BBB"]

    prices = market.stocks.prices.to_numpy()
    stock, fund = (prices[1:] / prices[:-1] - 1).T
    shift = np.diff(market.pre)
    gross = 500 * 40 + 10 * 100 + 1000 * call + 300 * put
    assert body["gross_exposure"] == pytest.approx(gross)
    assert body["observations"] == len(stock)

    full, linear = {}, 500 * 40 * stock + 10 * 100 * fund
    for h in (1, 10):
        root = math.sqrt(h)
        spot, shocked = SPOT * (1 + root * stock), rate + root * shift
        full[h] = root * (500 * 40 * stock + 10 * 100 * fund)
        full[h] = full[h] - 1000 * (_bs("CALL", spot, shocked, vol) - call)
        full[h] = full[h] + 300 * (_bs("PUT", spot, shocked, vol) - put)
    for kind, quantity in (("CALL", -1000), ("PUT", 300)):
        delta, rho = _delta_rho(kind, rate, vol)
        linear = linear + quantity * (delta * SPOT * stock + rho * shift)

    results = {(r["method"], r["confidence"], r["horizon_days"]): r for r in body["results"]}
    assert len(body["option_var"]) == 4
    for item in body["option_var"]:
        confidence, h = item["confidence"], item["horizon_days"]
        expected = {
            "full_revaluation": -np.quantile(full[h], 1 - confidence),
            "delta_historical": -np.quantile(linear, 1 - confidence) * math.sqrt(h),
            "delta_normal": norm.ppf(confidence) * linear.std(ddof=1) * math.sqrt(h),
        }
        assert {k: item[k] for k in expected} == pytest.approx(expected, rel=3e-3)
        historical = results["historical", confidence, h]
        assert historical["amount"] == item["full_revaluation"]
        assert historical["pct"] == pytest.approx(historical["amount"] / gross)
        assert results["parametric", confidence, h]["amount"] == item["delta_normal"]
        # call vendida: a curvatura aumenta a perda, e a aproximacao linear a subestima
        assert item["full_revaluation"] > item["delta_historical"]

    items = {o["ticker"]: o for o in body["options"]}
    assert items["CALL1"]["implied_vol"] == pytest.approx(vol, abs=1e-6)
    assert items["CALL1"]["greeks"]["delta"] == pytest.approx(
        -1000 * _delta_rho("CALL", rate, vol)[0], rel=5e-3
    )

    scenarios = {s["name"]: s["pnl"] for s in body["scenarios"]}
    up = -1000 * (_bs("CALL", SPOT, rate + 0.01, vol) - call)
    up += 300 * (_bs("PUT", SPOT, rate + 0.01, vol) - put)
    assert scenarios["parallel_up"] == pytest.approx(up, rel=1e-6)
    tense = -1000 * (_bs("CALL", SPOT, rate, 1.25 * vol) - call)
    tense += 300 * (_bs("PUT", SPOT, rate, 1.25 * vol) - put)
    assert scenarios["vol_up"] == pytest.approx(tense, rel=1e-6)
    assert scenarios["vol_down"] > 0 > scenarios["vol_up"]


def _simulated(body):
    return {(i["confidence"], i["horizon_days"]): i["monte_carlo"] for i in body["option_var"]}


@pytest.mark.parametrize(("kind", "quantity"), [("CALL", 100), ("CALL", -100), ("PUT", -100)])
def test_monte_carlo_matches_exact_value_for_one_option(market, kind, quantity):
    # com juro parado, a perda so depende da acao: o VaR e o preco no quantil dela
    market.pre[:] = market.di[:] = rate = 0.14
    vol = 0.35
    price = _bs(kind, SPOT, rate, vol)
    simulated = _simulated(_post(_option("OP", quantity, price, kind)).json())
    prices = market.stocks.prices["AAA"].to_numpy()
    sigma = np.std(prices[1:] / prices[:-1] - 1, ddof=1)
    loses_if_falls = (kind == "CALL") == (quantity > 0)
    for (confidence, h), amount in simulated.items():
        move = norm.ppf(confidence) * sigma * math.sqrt(h) * (-1 if loses_if_falls else 1)
        exact = -quantity * (_bs(kind, SPOT * (1 + move), rate, vol) - price)
        assert amount == pytest.approx(exact, rel=0.03)


def test_monte_carlo_matches_independent_simulation(market):
    rate, vol = market.pre[-1], 0.35
    call, put = _bs("CALL", SPOT, rate, vol), _bs("PUT", SPOT, rate, vol)
    simulated = _simulated(
        _post(
            "ACAO,AAA,500,40,,,,,,\nFII,BBB,10,100,,,,,,\n"
            + _option("CALL1", -1000, call, "CALL")
            + _option("PUT1", 300, put, "PUT")
        ).json()
    )
    prices = market.stocks.prices.to_numpy()
    history = np.column_stack([prices[1:] / prices[:-1] - 1, np.diff(market.pre)])
    # outra semente, outro metodo e mais cenarios
    draws = np.random.default_rng(99).multivariate_normal(np.zeros(3), np.cov(history.T), 400_000)
    for (confidence, h), amount in simulated.items():
        stock, fund, shift = (math.sqrt(h) * draws).T
        spot = SPOT * (1 + stock)
        pnl = 500 * 40 * stock + 10 * 100 * fund
        pnl = pnl - 1000 * (_bs("CALL", spot, rate + shift, vol) - call)
        pnl = pnl + 300 * (_bs("PUT", spot, rate + shift, vol) - put)
        assert amount == pytest.approx(-np.quantile(pnl, 1 - confidence), rel=0.03)


def test_result_repeats_and_does_not_change_the_other_methods(market):
    rows = _option("CALL1", -100, 3, "CALL")
    first = _post(rows).json()
    assert first == _post(rows).json()
    assert {r["method"] for r in first["results"]} == {"historical", "parametric", "monte_carlo"}


@pytest.mark.parametrize("strike", [36, 42, 48])
def test_american_put_table_matches_one_tree_per_scenario(strike):
    position = Position(
        asset_type="OPCAO",
        ticker="PUT1",
        quantity=1,
        price=option_price(_american_put(strike), SPOT, 0.14, 0.3, YEARS),
        maturity=MATURITY,
        strike=strike,
        option_type="PUT",
        underlying="AAA",
        exercise_style="AMERICAN",
    )
    marked = mark_option(position, SPOT, Curve("PRE", DAY, (1, 8000), (0.14, 0.14)))
    rng = np.random.default_rng(2)
    moves, rates = rng.normal(0, 0.06, 1200), 0.14 + rng.normal(0, 0.003, 1200)
    table = full_change(marked, moves, rates)
    trees = [full_change(marked, moves[i::12], rates[i::12]) for i in range(12)]
    for i, expected in enumerate(trees):
        np.testing.assert_allclose(
            table[i::12] * position.price, expected * position.price, atol=3e-3
        )


def _american_put(strike):
    return Option(OptionKind.PUT, strike, MATURITY, ExerciseStyle.AMERICAN)


def test_bought_option_never_loses_more_than_its_price(market):
    body = _post(_option("CALL1", 100, 1.5, "CALL")).json()
    for item in body["option_var"]:
        assert item["full_revaluation"] <= 100 * 1.5
        assert item["monte_carlo"] <= 100 * 1.5
    # em 10 dias e 99%, a aproximacao linear perde mais do que foi pago
    assert body["option_var"][-1]["delta_normal"] > 100 * 1.5


def test_underlying_price_overrides_the_last_close(market):
    price = _bs("CALL", 44.0, market.pre[-1], 0.3)
    row = _option("CALL1", 100, price, "CALL", ",44")
    item = _post(row).json()["options"][0]
    assert (item["underlying_price"], item["implied_vol"]) == pytest.approx((44, 0.3))
    assert _post(_option("CALL1", 100, price, "CALL")).json()["options"][0][
        "underlying_price"
    ] == pytest.approx(SPOT)


def test_same_ticker_with_two_prices_is_valued_apart(market):
    one = _post(_option("CALL1", 100, 3, "CALL")).json()
    both = _post(_option("CALL1", 100, 3, "CALL") + _option("CALL1", 100, 5, "CALL")).json()
    assert len(both["options"]) == 2
    assert both["gross_exposure"] == pytest.approx(800)
    assert both["options"][0] == one["options"][0]


def test_american_put_worth_its_exercise_enters_the_var(market):
    row = f"OPCAO,PUT1,100,20,{MATURITY},60,PUT,AAA,AMERICAN,\n"
    body = _post(row).json()
    assert body["options"][0]["implied_vol"] is None
    # exercida, equivale a vender 100 acoes: perde quando o ativo sobe
    prices = market.stocks.prices["AAA"].to_numpy()
    losses = 100 * SPOT * (prices[1:] / prices[:-1] - 1)
    assert body["option_var"][0]["full_revaluation"] == pytest.approx(
        np.quantile(losses, 0.95), rel=1e-3
    )


def test_portfolio_without_options_keeps_the_lists_empty(market):
    body = _post("ACAO,AAA,500,40,,,,,,\n").json()
    assert (body["options"], body["option_var"], body["scenarios"]) == ([], [], [])
    assert market.calls == 0


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (_option("CALL1", 1, 39.9, "CALL"), "CALL1: nenhuma volatilidade"),
        (_option("CALL1", 1, 1, "CALL").replace("2027-06-18", "2026-12-01"), "CALL1: opcao vencida"),
        (_option("CALL1", 1, 1, "CALL").replace("AAA", "ZZZ"), "tickers sem precos: ZZZ"),
    ],
)
def test_errors_name_the_option(market, row, message):
    resp = _post(row)
    assert resp.status_code == 422 and message in resp.json()["detail"]
