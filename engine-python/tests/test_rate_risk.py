from datetime import date

import pytest

from market_risk_engine.bonds import Bond, BondType, price_from_curves, price_from_rate
from market_risk_engine.business_days import business_days
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import Curve
from market_risk_engine.deposits import Deposit, DepositIndex, price_deposit
from market_risk_engine.rate_risk import bond_risk, curve_dv01, implied_rate

DAY = date(2026, 12, 23)
LTN = Bond(BondType.LTN, date(2029, 1, 1))
NTN_F = Bond(BondType.NTN_F, date(2037, 1, 1))
NTN_B = Bond(BondType.NTN_B, date(2050, 8, 15))
CASES = [(LTN, 0.135, None), (NTN_F, 0.14, None), (NTN_B, 0.073, 4800.0)]


def _flat_curves(di=0.135, ipca=0.073):
    days = (1, 8000)
    return CurveSet(
        DAY,
        Curve("di", DAY, days, (di, di)),
        Curve("pre", DAY, days, (di, di)),
        Curve("ipca", DAY, days, (ipca, ipca)),
    )


def test_zero_coupon_duration_is_its_term():
    risk = bond_risk(LTN, DAY, 0.135)
    years = business_days(DAY, LTN.maturity) / 252
    assert risk.macaulay_duration == pytest.approx(years)
    assert risk.modified_duration == pytest.approx(years / 1.135)
    assert risk.price == price_from_rate(LTN, DAY, 0.135)


def test_two_cash_flows_match_manual_calculation():
    bond = Bond(BondType.NTN_F, date(2027, 7, 1))
    t1, t2 = (business_days(DAY, d) / 252 for d in (date(2027, 1, 1), date(2027, 7, 1)))
    pv1, pv2 = 48.8088 / 1.14**t1, 1048.8088 / 1.14**t2
    risk = bond_risk(bond, DAY, 0.14)
    assert risk.price == pytest.approx(pv1 + pv2)
    assert risk.macaulay_duration == pytest.approx((t1 * pv1 + t2 * pv2) / (pv1 + pv2))


@pytest.mark.parametrize(("bond", "rate", "vna"), CASES)
def test_dv01_matches_repricing(bond, rate, vna):
    up, down = (price_from_rate(bond, DAY, rate + s, vna) for s in (0.0001, -0.0001))
    risk = bond_risk(bond, DAY, rate, vna)
    assert risk.dv01 == pytest.approx((down - up) / 2, rel=1e-5)
    assert risk.dv01 > 0


@pytest.mark.parametrize(("bond", "rate", "vna"), CASES)
def test_implied_rate_recovers_the_rate(bond, rate, vna):
    price = price_from_rate(bond, DAY, rate, vna)
    assert implied_rate(bond, DAY, price, vna) == pytest.approx(rate, abs=1e-9)


def test_implied_rate_errors_are_clear():
    for price in (0, -10, 1e9):
        with pytest.raises(ValueError, match="nenhuma taxa"):
            implied_rate(LTN, DAY, price)
    with pytest.raises(ValueError, match="exige o VNA"):
        implied_rate(NTN_B, DAY, 4000)
    with pytest.raises(ValueError, match="vencido"):
        implied_rate(Bond(BondType.LTN, date(2026, 7, 1)), DAY, 900)


@pytest.mark.parametrize(("bond", "rate", "vna"), [(LTN, 0.135, None), (NTN_B, 0.073, 4800.0)])
def test_curve_dv01_equals_bond_dv01_on_flat_curves(bond, rate, vna):
    dv01 = curve_dv01(lambda c: price_from_curves(bond, c, vna), _flat_curves())
    assert dv01 == pytest.approx(bond_risk(bond, DAY, rate, vna).dv01, rel=1e-5)


def test_floating_rate_has_almost_no_curve_dv01():
    lft = Bond(BondType.LFT, date(2031, 3, 1))
    assert curve_dv01(lambda c: price_from_curves(lft, c, 20000), _flat_curves()) == 0
    cdb = Deposit(DepositIndex.CDI, 1.0, date(2029, 1, 2))
    assert curve_dv01(lambda c: price_deposit(cdb, c, 1000), _flat_curves()) == pytest.approx(
        0, abs=1e-8
    )


def test_shifted_curve_accepts_one_value_or_one_per_vertex():
    curve = Curve("di", DAY, (1, 252), (0.10, 0.12))
    assert curve.shifted(0.01).rates == pytest.approx((0.11, 0.13))
    assert curve.shifted([0.01, -0.01]).rates == pytest.approx((0.11, 0.11))
    assert curve.rates == (0.10, 0.12)
    with pytest.raises(ValueError):
        curve.shifted([0.01, 0.01, 0.01])
