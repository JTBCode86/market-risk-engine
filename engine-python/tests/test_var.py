import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from market_risk_engine.var import historical_var, parametric_var

# Quantis da normal padrao, de tabela
Z = {0.95: 1.6448536, 0.99: 2.3263479}


def _uniform_returns():
    # -5.0%, -4.9%, ..., +5.0%: 101 pontos, entao cada percentil cai em uma observacao
    rets = pd.Series(np.arange(-50, 51) / 1000)
    return rets.sample(frac=1, random_state=0)


@pytest.mark.parametrize(("confidence", "expected"), [(0.95, 0.045), (0.99, 0.049)])
def test_historical_var_matches_known_quantile(confidence, expected):
    result = historical_var(_uniform_returns(), 100_000, confidence)
    assert result.amount == pytest.approx(expected * 100_000)
    assert result.pct == pytest.approx(expected)


def test_historical_var_interpolates_between_observations():
    # 31 retornos: o percentil 95 fica no meio entre a 2a pior perda (6%) e a 3a (4%)
    rets = pd.Series([-0.10, -0.06, -0.04] + [0.01] * 28)
    assert historical_var(rets, 1_000, 0.95).pct == pytest.approx(0.05)


@pytest.mark.parametrize("confidence", [0.95, 0.99])
def test_parametric_var_matches_manual_calculation(confidence):
    rets = pd.Series([0.01, -0.01, 0.02, -0.02])
    sigma = math.sqrt((0.01**2 + 0.01**2 + 0.02**2 + 0.02**2) / 3)
    result = parametric_var(rets, 50_000, confidence)
    assert result.amount == pytest.approx(Z[confidence] * sigma * 50_000, rel=1e-6)
    assert result.pct == pytest.approx(Z[confidence] * sigma, rel=1e-6)


def test_parametric_var_ignores_mean():
    rets = _uniform_returns()
    assert parametric_var(rets + 0.03, 1_000).amount == pytest.approx(
        parametric_var(rets, 1_000).amount
    )


@pytest.mark.parametrize("method", [historical_var, parametric_var])
def test_ten_day_var_uses_square_root_of_time(method):
    one = method(_uniform_returns(), 1_000, 0.99, 1)
    ten = method(_uniform_returns(), 1_000, 0.99, 10)
    assert ten.amount == pytest.approx(one.amount * math.sqrt(10))
    assert (ten.confidence, ten.horizon_days) == (0.99, 10)


def test_methods_agree_on_normal_returns():
    rets = pd.Series(np.random.default_rng(42).normal(0, 0.02, 100_000))
    for confidence, z in Z.items():
        assert historical_var(rets, 1.0, confidence).pct == pytest.approx(z * 0.02, rel=0.02)
        assert parametric_var(rets, 1.0, confidence).pct == pytest.approx(z * 0.02, rel=0.02)


def test_short_position_loses_when_price_rises():
    rets = pd.Series([0.10] * 10 + [-0.01] * 90)
    assert historical_var(rets, 1_000).pct == pytest.approx(0.01)
    short = historical_var(rets, -1_000)
    assert short.amount == pytest.approx(100)
    assert short.pct == pytest.approx(0.10)
    assert parametric_var(rets, -1_000) == parametric_var(rets, 1_000)


def test_historical_var_is_zero_when_there_are_no_losses():
    assert historical_var(pd.Series([0.01] * 30), 1_000).amount == 0


def test_historical_var_requires_enough_history_for_confidence():
    rets = _uniform_returns()
    historical_var(rets.iloc[:20], 1_000, 0.95)
    historical_var(rets.iloc[:100], 1_000, 0.99)
    with pytest.raises(ValueError, match="minimo 20"):
        historical_var(rets.iloc[:19], 1_000, 0.95)
    with pytest.raises(ValueError, match="minimo 100"):
        historical_var(rets.iloc[:99], 1_000, 0.99)


@pytest.mark.parametrize("method", [historical_var, parametric_var])
@pytest.mark.parametrize(
    "kwargs",
    [
        {"confidence": 95},
        {"confidence": 1.0},
        {"confidence": 0.05},
        {"horizon_days": 0},
        {"horizon_days": 1.5},
        {"value": 0},
        {"value": float("nan")},
        {"returns": pd.Series([0.01, np.nan] * 60)},
        {"returns": pd.Series([], dtype=float)},
        {"returns": pd.DataFrame({"A": [0.01] * 120, "B": [0.02] * 120})},
    ],
)
def test_invalid_inputs_are_rejected(method, kwargs):
    with pytest.raises(ValueError):
        method(**{"returns": _uniform_returns(), "value": 1_000, **kwargs})


def test_historical_cvar_averages_the_worst_days():
    # 250 dias a 99%: a cauda tem 2,5 dias
    losses = np.r_[np.zeros(246), 10.0, 20, 30, 40]
    result = historical_var(pd.Series(-losses / 1000), 1000, 0.99)
    assert result.cvar == pytest.approx((40 + 30 + 0.5 * 20) / 2.5)
    # 100 dias a 95%: exatamente os 5 piores
    losses = np.arange(1.0, 101)
    result = historical_var(pd.Series(-losses / 1000), 1000, 0.95, 10)
    assert result.cvar == pytest.approx(98 * math.sqrt(10))


@pytest.mark.parametrize("confidence", [0.95, 0.99])
def test_parametric_cvar_matches_numerical_integral(confidence):
    returns = pd.Series(np.random.default_rng(1).normal(0, 0.02, 300))
    result = parametric_var(returns, -1000, confidence)
    # media dos quantis alem da confianca, por integracao numerica
    levels = confidence + (np.arange(200_000) + 0.5) / 200_000 * (1 - confidence)
    expected = norm.ppf(levels).mean() * returns.std() * 1000
    assert result.cvar == pytest.approx(expected, rel=1e-4)


def test_cvar_methods_agree_on_normal_returns_and_differ_on_fat_tails():
    rng = np.random.default_rng(3)
    normal = pd.Series(rng.normal(0, 0.01, 200_000))
    fat = pd.Series(rng.standard_t(3, 200_000) * 0.01)
    assert historical_var(normal, 1, 0.99).cvar == pytest.approx(
        parametric_var(normal, 1, 0.99).cvar, rel=0.02
    )
    assert historical_var(fat, 1, 0.99).cvar > 1.3 * parametric_var(fat, 1, 0.99).cvar


@pytest.mark.parametrize("size", range(100, 131))
def test_cvar_is_never_below_var(size):
    returns = pd.Series(np.random.default_rng(size).normal(0.001, 0.01, size))
    for confidence in (0.95, 0.99):
        result = historical_var(returns, 1000, confidence)
        assert result.cvar >= result.amount
    gains = historical_var(pd.Series(np.full(size, 0.01)), 1000)
    assert (gains.amount, gains.cvar) == (0, 0)
