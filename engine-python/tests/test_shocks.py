from datetime import date

import pytest

from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import Curve
from market_risk_engine.shocks import historical_scenarios, standard_scenarios

DAYS = (1, 1260, 2520, 5000)


def _curves(day, di, pre=None, ipca=0.07, last_ltn=1260, days=DAYS):
    return CurveSet(
        date(2026, 12, day),
        Curve("di", date(2026, 12, day), days, (di,) * len(days)),
        Curve("pre", date(2026, 12, day), (1, last_ltn), (pre or di,) * 2),
        Curve("ipca", date(2026, 12, day), days, (ipca,) * len(days)),
    )


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("parallel_up", (1, 1, 1, 1)),
        ("parallel_down", (-1, -1, -1, -1)),
        ("steepening", (-1, 0, 1, 1)),
        ("flattening", (1, 0, -1, -1)),
        ("butterfly", (1, -1, 1, 1)),
    ],
)
def test_standard_scenarios(name, expected):
    shocked = standard_scenarios(_curves(23, 0.13))[name]
    # o vertice de 1 dia fica a 1/1260 do caminho ate o proximo
    assert shocked.di.rates == pytest.approx([0.13 + 0.01 * e for e in expected], abs=2e-5)
    assert shocked.ipca.rates == pytest.approx([0.07 + 0.01 * e for e in expected], abs=2e-5)
    assert shocked.pre.rates == pytest.approx([0.13 + 0.01 * e for e in expected[:2]], abs=2e-5)


def test_historical_changes_are_applied_to_the_last_curve():
    history = [
        _curves(21, 0.120, 0.125, 0.060),
        _curves(22, 0.130, 0.128, 0.065),
        _curves(23, 0.125, 0.130, 0.063),
    ]
    first, second = historical_scenarios(history)
    assert first.di.rates == pytest.approx([0.135] * 4)
    assert first.pre.rates == pytest.approx([0.133] * 2)
    assert first.ipca.rates == pytest.approx([0.068] * 4)
    assert second.di.rates == pytest.approx([0.120] * 4)
    assert second.pre.rates == pytest.approx([0.132] * 2)
    assert first.ref_date == second.ref_date == date(2026, 12, 23)


def test_curves_with_different_lengths():
    history = [
        _curves(21, 0.12, 0.125, last_ltn=1000, days=(1, 1260, 4000)),
        _curves(22, 0.13, 0.135),
    ]
    (shocked,) = historical_scenarios(history)
    assert shocked.di.rates == pytest.approx([0.14] * 4)
    # em 1260 dias, a pre do primeiro dia vem do DI mais o spread da ultima LTN
    assert shocked.pre.rates == pytest.approx([0.145] * 2)


def test_history_needs_two_dates():
    with pytest.raises(ValueError, match="2 datas"):
        historical_scenarios([_curves(23, 0.13)])
