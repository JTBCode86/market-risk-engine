import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm
from test_class_var import FUND, LTN, STOCK
from test_option_var import SPOT, _bs, _option, _post, market  # noqa: F401

from market_risk_engine.portfolio import Portfolio, Position
from market_risk_engine.portfolio_var import portfolio_parametric_var
from market_risk_engine.risk_contribution import contributions


def _portfolio(*positions):
    return Portfolio(
        positions=[
            Position(asset_type="ACAO", ticker=t, quantity=q, price=100) for t, q in positions
        ]
    )


@pytest.fixture
def returns():
    rng = np.random.default_rng(6)
    common = rng.normal(0, 0.01, 60_000)
    noise = rng.normal(0, [0.01, 0.004, 0.02], (60_000, 3))
    return pd.DataFrame(noise + common[:, None] * [1, 0.5, 0.2], columns=["A", "B", "C"])


def _run(portfolio, returns, method, confidence=0.95, horizon=1):
    return contributions(portfolio, {method: {horizon: returns}}, [], [confidence])


@pytest.mark.parametrize("horizon", [1, 10])
def test_parametric_marginal_is_the_derivative_of_the_var(returns, horizon):
    items = _run(_portfolio(("A", 10), ("B", 30), ("C", -5)), returns, "parametric", 0.99, horizon)
    for item in items:
        bigger, smaller = (
            portfolio_parametric_var(
                _portfolio(("A", 10), ("B", 30), ("C", -5), (item.ticker, step)),
                returns,
                0.99,
                horizon,
            ).amount
            for step in (0.01, -0.01)
        )
        # 0,01 acao de R$ 100 = R$ 1
        assert item.marginal == pytest.approx((bigger - smaller) / 2, rel=1e-6)
        assert item.component == pytest.approx(item.marginal * item.exposure)


@pytest.mark.parametrize("confidence", [0.95, 0.99])
def test_monte_carlo_agrees_with_the_exact_value_for_normal_returns(returns, confidence):
    portfolio = _portfolio(("A", 10), ("B", 30), ("C", -5))
    exact = _run(portfolio, returns, "parametric", confidence)
    simulated = _run(portfolio, returns, "monte_carlo", confidence)
    for one, other in zip(simulated, exact, strict=True):
        assert one.share == pytest.approx(other.share, abs=0.04)


def test_components_add_up_to_the_var_and_hedge_is_negative(market):  # noqa: F811
    price = _bs("CALL", SPOT, market.pre[-1], 0.35)
    body = _post(STOCK + FUND + LTN + _option("CALL1", -1000, price, "CALL")).json()
    totals = {(r["method"], r["confidence"], r["horizon_days"]): r["amount"] for r in body["results"]}
    assert len(body["contributions"]) == 4 * 2 * 4
    for case, total in totals.items():
        items = [
            i
            for i in body["contributions"]
            if (i["method"], i["confidence"], i["horizon_days"]) == case
        ]
        if case[0] == "historical":
            assert items == []
            continue
        assert [i["ticker"] for i in items] == ["AAA", "BBB", "LTN2029", "CALL1"]
        assert sum(i["component"] for i in items) == pytest.approx(total)
        assert sum(i["share"] for i in items) == pytest.approx(1)
        # a call vendida domina o risco, e a acao comprada a protege
        assert items[0]["component"] < 0 < items[3]["component"]


def test_option_component_matches_independent_simulation(market):  # noqa: F811
    market.pre[:] = market.di[:] = rate = 0.14
    price = _bs("CALL", SPOT, rate, 0.35)
    body = _post(STOCK + FUND + _option("CALL1", -1000, price, "CALL")).json()
    prices = market.stocks.prices.to_numpy()
    covariance = np.cov((prices[1:] / prices[:-1] - 1).T)
    draws = math.sqrt(10) * np.random.default_rng(7).multivariate_normal([0, 0], covariance, 10**6)
    stock, fund = draws.T
    option = 1000 * (_bs("CALL", SPOT * (1 + stock), rate, 0.35) - price)
    losses = np.column_stack([-500 * 40 * stock, -100 * 100 * fund, option])
    total = losses.sum(axis=1)
    low, high = np.quantile(total, [0.948, 0.952])
    expected = losses[(total >= low) & (total <= high)].mean(axis=0) / np.quantile(total, 0.95)
    shares = [
        i["share"]
        for i in body["contributions"]
        if (i["method"], i["confidence"], i["horizon_days"]) == ("monte_carlo", 0.95, 10)
    ]
    assert shares == pytest.approx(expected, abs=0.1)


@pytest.mark.parametrize("method", ["parametric", "monte_carlo"])
def test_perfect_hedge_has_no_contribution(returns, method):
    returns["B"] = returns["A"]
    items = _run(_portfolio(("A", 10), ("B", -10)), returns, method)
    assert [(i.marginal, i.component, i.share) for i in items] == [(0, 0, 0)] * 2


@pytest.mark.parametrize("method", ["parametric", "monte_carlo"])
def test_cancelled_position_still_has_marginal(returns, method):
    items = _run(_portfolio(("A", 10), ("B", 5), ("B", -5)), returns, method)
    cancelled = items[1]
    assert (cancelled.exposure, cancelled.component) == (0, 0)
    # B anda junto com A: comprar B aumentaria o risco
    beta = returns["A"].cov(returns["B"]) / returns["A"].std()
    assert cancelled.marginal == pytest.approx(norm.ppf(0.95) * beta, rel=0.1)
