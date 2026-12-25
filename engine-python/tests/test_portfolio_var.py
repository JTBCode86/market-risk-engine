import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from market_risk_engine.portfolio import Portfolio, Position
from market_risk_engine.portfolio_var import (
    covariance_matrix,
    exposures,
    portfolio_historical_var,
    portfolio_parametric_var,
)
from market_risk_engine.var import historical_var, parametric_var

SAMPLE = Path(__file__).parent / "sample_portfolio.csv"
METHODS = [portfolio_historical_var, portfolio_parametric_var]


def _portfolio(*positions):
    """Cada posicao: (ticker, quantidade, preco) ou (ticker, quantidade, preco, tipo)."""
    return Portfolio(
        positions=[
            Position(asset_type=(rest or ["ACAO"])[0], ticker=t, quantity=q, price=p)
            for t, q, p, *rest in positions
        ]
    )


@pytest.fixture
def returns():
    """250 dias de A e B com correlacao parcial."""
    rng = np.random.default_rng(7)
    a = rng.normal(0, 0.02, 250)
    b = 0.3 * a + rng.normal(0, 0.01, 250)
    return pd.DataFrame({"A": a, "B": b}, index=pd.bdate_range("2026-01-01", periods=250))


def test_covariance_matches_manual_calculation():
    rets = pd.DataFrame({"A": [0.01, 0.03, -0.01], "B": [0.02, 0.00, 0.04]})
    # medias 0.01 e 0.02; desvios A = [0, .02, -.02], B = [0, -.02, .02]; divisor n - 1 = 2
    expected = [[4e-4, -4e-4], [-4e-4, 4e-4]]
    cov = covariance_matrix(rets)
    np.testing.assert_allclose(cov, expected, atol=1e-15)
    assert list(cov.index) == list(cov.columns) == ["A", "B"]


def test_exposures_sum_repeated_tickers_and_keep_sign():
    pf = _portfolio(("A", 10, 5.0), ("B", 2, 100.0, "FII"), ("A", 30, 5.0), ("C", -4, 25.0))
    assert exposures(pf).to_dict() == {"A": 200.0, "B": 200.0, "C": -100.0}


@pytest.mark.parametrize(("confidence", "z"), [(0.95, 1.6448536), (0.99, 2.3263479)])
def test_parametric_two_assets_matches_formula(returns, confidence, z):
    pf = _portfolio(("A", 100, 60.0), ("B", 100, 40.0, "FII"))
    sa, sb = returns["A"].std(), returns["B"].std()
    rho = returns["A"].corr(returns["B"])
    sigma = math.sqrt((6000 * sa) ** 2 + (4000 * sb) ** 2 + 2 * rho * 6000 * sa * 4000 * sb)
    result = portfolio_parametric_var(pf, returns, confidence)
    assert result.amount == pytest.approx(z * sigma, rel=1e-6)
    assert result.pct == pytest.approx(z * sigma / 10_000, rel=1e-6)


def test_historical_uses_joint_returns_of_each_day():
    # A e B nunca caem juntos: as perdas de um dia sao compensadas em parte pelo outro ativo
    rets = pd.DataFrame({"A": [-0.10, 0.04] * 50, "B": [0.06, -0.08] * 50})
    pf = _portfolio(("A", 10, 100.0), ("B", 10, 100.0))
    # resultado diario: 1000 * (-0.10 + 0.06) = -40 ou 1000 * (0.04 - 0.08) = -40
    result = portfolio_historical_var(pf, rets)
    assert result.amount == pytest.approx(40)
    assert result.pct == pytest.approx(0.02)


@pytest.mark.parametrize("quantity", [100, -100])
@pytest.mark.parametrize(
    ("portfolio_method", "single_method"),
    [(portfolio_historical_var, historical_var), (portfolio_parametric_var, parametric_var)],
)
def test_single_asset_equals_individual_var(returns, portfolio_method, single_method, quantity):
    result = portfolio_method(_portfolio(("A", quantity, 10.0)), returns, 0.99, 10)
    expected = single_method(returns["A"], quantity * 10.0, 0.99, 10)
    assert result.amount == pytest.approx(expected.amount)
    assert result.pct == pytest.approx(expected.pct)
    assert (result.confidence, result.horizon_days) == (0.99, 10)


def test_parametric_diversification(returns):
    a, b = _portfolio(("A", 1, 1000.0)), _portfolio(("B", 1, 1000.0))
    both = _portfolio(("A", 1, 1000.0), ("B", 1, 1000.0))
    separate = sum(portfolio_parametric_var(p, returns).amount for p in (a, b))
    assert portfolio_parametric_var(both, returns).amount < separate
    # com correlacao 1 nao ha beneficio
    same = returns.assign(B=returns["A"])
    separate = sum(portfolio_parametric_var(p, same).amount for p in (a, b))
    assert portfolio_parametric_var(both, same).amount == pytest.approx(separate)


@pytest.mark.parametrize("method", METHODS)
def test_short_position_hedges_long_one(returns, method):
    same = returns.assign(B=returns["A"])
    hedged = method(_portfolio(("A", 10, 100.0), ("B", -10, 100.0)), same)
    assert hedged.amount == pytest.approx(0, abs=1e-6)
    partial = method(_portfolio(("A", 10, 100.0), ("B", -5, 100.0)), same, 0.99)
    net = method(_portfolio(("A", 5, 100.0)), same, 0.99)
    assert partial.amount == pytest.approx(net.amount)
    # percentual sobre a exposicao bruta: 1000 + 500
    assert partial.pct == pytest.approx(partial.amount / 1500)


@pytest.mark.parametrize("method", METHODS)
def test_ignores_column_order_and_extra_tickers(returns, method):
    pf = _portfolio(("A", 10, 30.0), ("B", 10, 70.0))
    shuffled = returns.assign(C=0.5)[["C", "B", "A"]]
    assert method(pf, shuffled).amount == pytest.approx(method(pf, returns).amount)


@pytest.mark.parametrize("method", METHODS)
def test_rejects_unsupported_assets(returns, method):
    with pytest.raises(ValueError, match="PETRK400 .OPCAO.*NTNB2035 .RENDA_FIXA."):
        method(Portfolio.from_csv(SAMPLE), returns)


@pytest.mark.parametrize("method", METHODS)
def test_rejects_invalid_inputs(returns, method):
    pf = _portfolio(("A", 1, 10.0), ("B", 1, 10.0))
    with pytest.raises(ValueError, match="sem retornos: Z"):
        method(_portfolio(("A", 1, 10.0), ("Z", 1, 10.0)), returns)
    with pytest.raises(ValueError, match="sem exposicao"):
        method(_portfolio(("A", 1, 10.0), ("A", -1, 10.0)), returns)
    with_nan = returns.copy()
    with_nan.iloc[3, 1] = np.nan
    with pytest.raises(ValueError, match="ausentes"):
        method(pf, with_nan)
    with pytest.raises(ValueError, match="insuficiente"):
        method(pf, returns.iloc[:1])
    for bad in ({"confidence": 95}, {"horizon_days": 0}, {"horizon_days": 1.5}):
        with pytest.raises(ValueError):
            method(pf, returns, **bad)
