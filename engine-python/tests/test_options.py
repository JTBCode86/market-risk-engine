import math
from datetime import date
from io import StringIO

import numpy as np
import pytest

from market_risk_engine.options import (
    Option,
    binomial_price,
    implied_volatility,
    option_from_position,
    option_price,
)
from market_risk_engine.portfolio import ExerciseStyle, OptionKind, Portfolio, Position

CALL, PUT = OptionKind
AMERICAN, EUROPEAN = ExerciseStyle
MATURITY = date(2027, 6, 18)


def _option(kind, strike=40.0, style=EUROPEAN):
    return Option(kind, strike, MATURITY, style)


def _annual(continuous):
    return math.expm1(continuous)


@pytest.mark.parametrize(("kind", "expected"), [(CALL, 4.7594), (PUT, 0.8086)])
def test_black_scholes_matches_textbook(kind, expected):
    # exemplo do livro de John Hull: S=42, K=40, r=10% continuo, vol 20%, 6 meses
    price = option_price(_option(kind), 42, _annual(0.10), 0.20, 0.5)
    assert price == pytest.approx(expected, abs=1e-4)


def _reference_american_put(spot, strike, rate, vol, years, steps=2000):
    """Arvore de Cox, Ross e Rubinstein, escrita a parte para conferir a do projeto."""
    up = math.exp(vol * math.sqrt(years / steps))
    growth = (1 + rate) ** (years / steps)
    prob = (growth - 1 / up) / (up - 1 / up)
    values = [max(strike - spot * up ** (2 * i - steps), 0) for i in range(steps + 1)]
    values = np.array(values)
    for step in range(steps - 1, -1, -1):
        values = (prob * values[1:] + (1 - prob) * values[:-1]) / growth
        values = np.maximum(values, strike - spot * up ** (2.0 * np.arange(step + 1) - step))
    return values[0]


@pytest.mark.parametrize("spot", [36, 40, 44])
@pytest.mark.parametrize(("vol", "years"), [(0.2, 1), (0.4, 1), (0.4, 2), (0.3, 0.1)])
@pytest.mark.parametrize("rate", [0.06, 0.14])
def test_american_put_matches_independent_tree(spot, vol, years, rate):
    price = option_price(_option(PUT, style=AMERICAN), spot, rate, vol, years)
    assert price == pytest.approx(_reference_american_put(spot, 40, rate, vol, years), abs=5e-3)


def test_put_call_parity():
    spots = np.array([20.0, 40.0, 80.0])
    call = option_price(_option(CALL), spots, 0.13, 0.35, 0.7)
    put = option_price(_option(PUT), spots, 0.13, 0.35, 0.7)
    np.testing.assert_allclose(call - put, spots - 40 / 1.13**0.7)


@pytest.mark.parametrize("kind", [CALL, PUT])
@pytest.mark.parametrize("vol", [0.02, 0.3, 1.5])
def test_tree_converges_to_black_scholes(kind, vol):
    exact = option_price(_option(kind), 41, 0.13, vol, 0.5)
    tree = binomial_price(_option(kind), 41, 0.13, vol, 0.5, steps=1000)
    assert tree == pytest.approx(exact, abs=0.01)


def test_american_call_without_dividends_equals_european():
    american = _option(CALL, style=AMERICAN)
    tree = binomial_price(american, 50, 0.13, 0.3, 0.5, steps=1000)
    exact = option_price(_option(CALL), 50, 0.13, 0.3, 0.5)
    assert option_price(american, 50, 0.13, 0.3, 0.5) == exact
    assert tree == pytest.approx(exact, abs=0.01)
    # com juro negativo, exercer antes passa a valer a pena
    assert option_price(american, 80, -0.05, 0.1, 1) > option_price(_option(CALL), 80, -0.05, 0.1, 1)


def test_american_put_is_never_below_payoff_or_european():
    spots = np.linspace(1, 120, 60)
    american = option_price(_option(PUT, style=AMERICAN), spots, 0.14, 0.3, 1.5)
    european = option_price(_option(PUT), spots, 0.14, 0.3, 1.5)
    assert (american >= np.maximum(40 - spots, 0)).all()
    assert (american >= european).all()
    assert (np.diff(american) <= 1e-9).all()


def test_many_scenarios_equal_one_by_one():
    option = _option(PUT, style=AMERICAN)
    spots, vols = np.array([30.0, 40.0, 50.0]), np.array([0.2, 0.3, 0.4])
    together = option_price(option, spots, 0.13, vols, 0.4)
    single = [option_price(option, s, 0.13, v, 0.4) for s, v in zip(spots, vols, strict=True)]
    assert together == pytest.approx(single)


@pytest.mark.parametrize(
    ("kind", "style"), [(CALL, AMERICAN), (CALL, EUROPEAN), (PUT, EUROPEAN), (PUT, AMERICAN)]
)
@pytest.mark.parametrize("strike", [34, 40, 46])
@pytest.mark.parametrize("vol", [0.35, 0.9])
def test_implied_volatility_recovers_the_volatility(kind, style, strike, vol):
    option = _option(kind, strike, style)
    price = option_price(option, 40, 0.13, vol, 0.25)
    assert implied_volatility(option, price, 40, 0.13, 0.25) == pytest.approx(vol, abs=1e-6)


def test_american_put_worth_only_its_exercise_has_no_volatility():
    option = _option(PUT, 46, AMERICAN)
    # a referencia independente confirma: com 25% de volatilidade, exercer agora e o melhor
    assert _reference_american_put(40, 46, 0.13, 0.25, 0.25) == pytest.approx(6)
    assert option_price(option, 40, 0.13, 0.25, 0.25) == pytest.approx(6)
    with pytest.raises(ValueError, match="ganho de exercer agora"):
        implied_volatility(option, 6.0, 40, 0.13, 0.25)


@pytest.mark.parametrize("price", [0.5, 1.9, 60])
def test_price_without_volatility_is_explained(price):
    # call com S=40 e K=39: vale pelo menos 40 - 39 / 1,13^0,25
    with pytest.raises(ValueError, match="confira price, strike"):
        implied_volatility(_option(CALL, 39), price, 40, 0.13, 0.25)


def test_expiry_day_and_expired():
    option = _option(PUT)
    assert option.years(MATURITY) == 0
    assert option_price(option, 35, 0.13, 0.3, 0) == 5
    assert option.years(date(2027, 6, 17)) == pytest.approx(1 / 252)
    with pytest.raises(ValueError, match="vencida"):
        option.years(date(2027, 6, 21))
    with pytest.raises(ValueError, match="dia do vencimento"):
        implied_volatility(option, 5, 35, 0.13, 0)


@pytest.mark.parametrize(
    ("spot", "rate", "vol", "years"),
    [
        (0, 0.1, 0.2, 1),
        (math.nan, 0.1, 0.2, 1),
        (40, -1, 0.2, 1),
        (40, 0.1, 0, 1),
        (40, 0.1, 0.2, -1),
    ],
)
def test_invalid_inputs_are_rejected(spot, rate, vol, years):
    with pytest.raises(ValueError):
        option_price(_option(CALL), spot, rate, vol, years)


def test_position_defaults_and_explicit_style():
    def option(**changes):
        fields = {
            "asset_type": "OPCAO",
            "ticker": "DEMOF40",
            "quantity": 1,
            "price": 1,
            "maturity": MATURITY,
            "strike": 40,
            "option_type": "CALL",
            "underlying": "DEMO3",
        }
        return option_from_position(Position(**(fields | changes)))

    assert option() == _option(CALL, style=AMERICAN)
    assert option(option_type="PUT") == _option(PUT)
    assert option(option_type="PUT", exercise_style="AMERICAN") == _option(PUT, style=AMERICAN)
    with pytest.raises(ValueError, match="nao e opcao"):
        option(asset_type="ACAO")


def test_exercise_style_is_read_from_the_portfolio_file():
    text = (
        "asset_type,ticker,quantity,price,maturity,strike,option_type,underlying,exercise_style\n"
        "OPCAO,DEMOR40,100,2,2027-06-18,40,PUT,DEMO3,AMERICAN\n"
        "OPCAO,DEMOR38,100,1,2027-06-18,38,PUT,DEMO3,\n"
    )
    first, second = Portfolio.from_csv(StringIO(text)).positions
    assert option_from_position(first).style is AMERICAN
    assert option_from_position(second).style is EUROPEAN
