from datetime import date

import numpy as np
import pytest

from market_risk_engine.curves import Curve

DAY = date(2026, 12, 23)


def _curve(days=(21, 126, 252, 504), rates=(0.10, 0.11, 0.12, 0.13)):
    return Curve("teste", DAY, days, rates)


def test_rate_and_discount_at_vertices():
    curve = _curve()
    assert curve.rate(252) == pytest.approx(0.12)
    assert curve.discount_factor(252) == pytest.approx(1 / 1.12)
    assert curve.discount_factor(504) == pytest.approx(1 / 1.13**2)
    assert curve.discount_factor(126) == pytest.approx(1 / 1.11**0.5)


def test_flat_forward_interpolation_matches_manual_calculation():
    # no meio de 252 e 504 dias, o fator e a media geometrica dos fatores dos vertices
    factor = (1.12 * 1.13**2) ** 0.5
    curve = _curve()
    assert curve.discount_factor(378) == pytest.approx(1 / factor)
    assert curve.rate(378) == pytest.approx(factor ** (252 / 378) - 1)


def test_forward_rate_is_constant_between_vertices():
    curve = _curve()
    df = curve.discount_factor(np.arange(252, 505))
    forwards = df[:-1] / df[1:]
    np.testing.assert_allclose(forwards, forwards[0])


def test_before_first_vertex_uses_its_rate():
    curve = _curve()
    assert curve.rate(1) == pytest.approx(0.10)
    assert curve.discount_factor(0) == 1


def test_accepts_many_terms_at_once():
    curve = _curve()
    days = [1, 100, 300]
    np.testing.assert_allclose(curve.rate(days), [curve.rate(d) for d in days])
    assert isinstance(curve.rate(100), float)


@pytest.mark.parametrize("days", [505, 0, -1, float("nan"), [252, 505]])
def test_rate_outside_curve_is_rejected(days):
    with pytest.raises(ValueError, match="1 a 504 dias uteis"):
        _curve().rate(days)


def test_discount_factor_outside_curve_is_rejected():
    for days in (505, -1):
        with pytest.raises(ValueError, match="0 a 504"):
            _curve().discount_factor(days)


def test_negative_rates_are_allowed():
    assert _curve(rates=(-0.02, -0.01, 0.0, 0.01)).discount_factor(126) > 1


@pytest.mark.parametrize(
    ("days", "rates"),
    [
        ((), ()),
        ((1, 2), (0.1,)),
        ((2, 1), (0.1, 0.1)),
        ((1, 1), (0.1, 0.1)),
        ((0, 1), (0.1, 0.1)),
        ((1, 2), (0.1, float("nan"))),
        ((1, 2), (0.1, -1.0)),
    ],
)
def test_invalid_curves_are_rejected(days, rates):
    with pytest.raises(ValueError):
        _curve(days, rates)
