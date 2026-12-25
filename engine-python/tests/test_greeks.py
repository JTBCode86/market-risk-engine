import math
from dataclasses import astuple
from datetime import date

import numpy as np
import pytest
from scipy.stats import norm

from market_risk_engine.curves import Curve
from market_risk_engine.greeks import mark_option, option_greeks
from market_risk_engine.options import Option, option_price
from market_risk_engine.portfolio import ExerciseStyle, OptionKind, Position

CALL, PUT = OptionKind
AMERICAN, EUROPEAN = ExerciseStyle
REF_DATE = date(2026, 12, 23)
MATURITY = date(2027, 6, 18)
CURVE = Curve("PRE", REF_DATE, [21, 126, 504], [0.14, 0.135, 0.13])


def _option(kind, style=EUROPEAN, strike=40.0):
    return Option(kind, strike, MATURITY, style)


def _exact(kind, spot, rate, vol, years, strike=40.0):
    """Formulas fechadas de Black-Scholes, com juro continuo r = ln(1 + rate)."""
    r, root = math.log1p(rate), math.sqrt(years)
    d1 = (math.log(spot / strike) + (r + vol**2 / 2) * years) / (vol * root)
    sign = 1 if kind is CALL else -1
    cash = strike * math.exp(-r * years) * norm.cdf(sign * (d1 - vol * root))
    return {
        "delta": sign * norm.cdf(sign * d1),
        "gamma": norm.pdf(d1) / (spot * vol * root),
        "vega": spot * norm.pdf(d1) * root / 100,
        "theta": (-spot * norm.pdf(d1) * vol / (2 * root) - sign * r * cash) / 252,
        "rho": sign * years * cash / (1 + rate) / 100,
    }


@pytest.mark.parametrize("kind", [CALL, PUT])
@pytest.mark.parametrize("spot", [34, 40, 46])
@pytest.mark.parametrize(("vol", "days"), [(0.3, 126), (0.2, 21), (0.8, 252)])
def test_european_greeks_match_closed_formulas(kind, spot, vol, days):
    greeks = option_greeks(_option(kind), spot, 0.14, vol, days / 252)
    exact = _exact(kind, spot, 0.14, vol, days / 252)
    assert greeks.delta == pytest.approx(exact["delta"], abs=2e-3)
    assert greeks.gamma == pytest.approx(exact["gamma"], rel=0.02)
    assert greeks.vega == pytest.approx(exact["vega"], rel=1e-3)
    assert greeks.rho == pytest.approx(exact["rho"], rel=1e-3)
    # a formula e a velocidade no instante; aqui e a perda de um dia inteiro
    assert greeks.theta == pytest.approx(exact["theta"], abs=0.05 * abs(exact["theta"]) + 1e-3)


def test_american_call_has_the_same_greeks_as_european():
    american = option_greeks(_option(CALL, AMERICAN), 42, 0.14, 0.3, 0.5)
    assert american == option_greeks(_option(CALL), 42, 0.14, 0.3, 0.5)


def _tree_delta_gamma(spot, strike, rate, vol, years, steps=2000):
    """Delta e gama lidas nos primeiros nos de uma arvore CRR independente."""
    up = math.exp(vol * math.sqrt(years / steps))
    growth = (1 + rate) ** (years / steps)
    prob = (growth - 1 / up) / (up - 1 / up)
    values = np.maximum(strike - spot * up ** (2.0 * np.arange(steps + 1) - steps), 0)
    for step in range(steps - 1, -1, -1):
        prices = spot * up ** (2.0 * np.arange(step + 1) - step)
        values = (prob * values[1:] + (1 - prob) * values[:-1]) / growth
        values = np.maximum(values, strike - prices)
        if step == 2:
            slopes = np.diff(values) / np.diff(prices)
            gamma = (slopes[1] - slopes[0]) / ((prices[2] - prices[0]) / 2)
        if step == 1:
            delta = (values[1] - values[0]) / (prices[1] - prices[0])
    return delta, gamma


@pytest.mark.parametrize("spot", [38, 40, 44])
@pytest.mark.parametrize(("vol", "years"), [(0.4, 1), (0.3, 0.1), (0.8, 0.5)])
def test_american_put_matches_independent_tree(spot, vol, years):
    greeks = option_greeks(_option(PUT, AMERICAN), spot, 0.14, vol, years)
    delta, gamma = _tree_delta_gamma(spot, 40, 0.14, vol, years)
    assert greeks.delta == pytest.approx(delta, abs=5e-3)
    assert greeks.gamma == pytest.approx(gamma, rel=0.05)
    assert greeks.vega > 0 > greeks.rho


@pytest.mark.parametrize("kind", [CALL, PUT])
def test_greeks_explain_a_small_move(kind):
    option = _option(kind)
    greeks = option_greeks(option, 40, 0.14, 0.3, 0.5)
    change = option_price(option, 41, 0.145, 0.32, 0.5) - option_price(option, 40, 0.14, 0.3, 0.5)
    estimate = greeks.delta + greeks.gamma / 2 + 2 * greeks.vega + 0.5 * greeks.rho
    assert estimate == pytest.approx(change, abs=0.02)


def test_last_day_theta_goes_to_the_payoff():
    option = _option(CALL)
    price = option_price(option, 41, 0.14, 0.3, 1 / 252)
    assert option_greeks(option, 41, 0.14, 0.3, 1 / 252).theta == pytest.approx(1 - price)
    with pytest.raises(ValueError, match="1 dia util"):
        option_greeks(option, 41, 0.14, 0.3, 0)


def _position(**changes):
    fields = {
        "asset_type": "OPCAO",
        "ticker": "DEMOF40",
        "quantity": 100,
        "price": 3.5,
        "maturity": MATURITY,
        "strike": 40,
        "option_type": "CALL",
        "underlying": "DEMO3",
    }
    return Position(**(fields | changes))


def test_position_uses_curve_and_implied_volatility():
    item = mark_option(_position(), 40, CURVE).item
    option = _option(CALL, AMERICAN)
    years = option.years(REF_DATE)
    assert item.rate == pytest.approx(CURVE.rate(round(years * 252)))
    assert option_price(option, 40, item.rate, item.implied_vol, years) == pytest.approx(3.5)
    unit = option_greeks(option, 40, item.rate, item.implied_vol, years)
    assert astuple(item.greeks) == pytest.approx([100 * g for g in astuple(unit)])
    short = mark_option(_position(quantity=-100), 40, CURVE).item
    assert astuple(short.greeks) == pytest.approx([-g for g in astuple(item.greeks)])


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"price": 41}, "confira price"),
        ({"maturity": REF_DATE}, "vence na data"),
        ({"maturity": date(2026, 12, 1)}, "vencida"),
        ({"maturity": date(2032, 1, 2)}, "fora da curva"),
    ],
)
def test_position_errors_name_the_option(changes, message):
    with pytest.raises(ValueError, match=f"DEMOF40: .*{message}"):
        mark_option(_position(**changes), 40, CURVE)


def test_put_worth_only_its_exercise_behaves_as_exercised():
    # vencimento curto e strike alto: exercer agora vale 60 - 40 = 20
    changes = {"option_type": "PUT", "exercise_style": "AMERICAN", "strike": 60, "price": 20}
    item = mark_option(_position(**changes), 40, CURVE).item
    assert item.implied_vol is None
    assert item.greeks.delta == pytest.approx(-100)
    assert (item.greeks.gamma, item.greeks.vega) == pytest.approx((0, 0), abs=1e-6)
