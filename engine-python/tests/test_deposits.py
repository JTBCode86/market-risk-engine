from datetime import date

import pytest

from market_risk_engine.business_days import business_days
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import Curve
from market_risk_engine.deposits import Deposit, DepositIndex, price_deposit

DAY, MATURITY = date(2026, 12, 23), date(2028, 12, 22)
YEARS = business_days(DAY, MATURITY) / 252
PRE, CDI, CDI_PLUS, IPCA = DepositIndex


def _curves(di=(0.13, 0.13), ipca=(0.07, 0.07)):
    days = (1, 1000)
    return CurveSet(
        DAY, Curve("di", DAY, days, di), Curve("pre", DAY, days, di), Curve("ipca", DAY, days, ipca)
    )


@pytest.mark.parametrize(
    ("index", "rate"), [(PRE, 0.13), (CDI, 1.0), (CDI_PLUS, 0.0), (IPCA, 0.07)]
)
def test_contract_at_market_rate_is_worth_its_accrued_value(index, rate):
    assert price_deposit(Deposit(index, rate, MATURITY), _curves(), 1500) == pytest.approx(1500)


@pytest.mark.parametrize(
    ("index", "rate", "expected"),
    [
        (PRE, 0.15, (1.15 / 1.13) ** YEARS),
        (CDI_PLUS, 0.02, 1.02**YEARS),
        (IPCA, 0.06, (1.06 / 1.07) ** YEARS),
        (CDI, 1.1, ((1 + 1.1 * (1.13 ** (1 / 252) - 1)) ** 252 / 1.13) ** YEARS),
    ],
)
def test_matches_manual_calculation(index, rate, expected):
    price = price_deposit(Deposit(index, rate, MATURITY), _curves(), 1000)
    assert price == pytest.approx(1000 * expected)


def test_rate_sensitivity_depends_on_index():
    def change(index, rate):
        deposit = Deposit(index, rate, MATURITY)
        shocked = _curves(di=(0.14, 0.14))
        return price_deposit(deposit, shocked, 1000) - price_deposit(deposit, _curves(), 1000)

    assert change(PRE, 0.13) < -15
    assert change(CDI, 1.0) == pytest.approx(0, abs=1e-6)
    assert 0 < change(CDI, 1.1) < 3
    assert change(CDI_PLUS, 0.02) == pytest.approx(0, abs=1e-6)
    assert change(IPCA, 0.06) == 0


@pytest.mark.parametrize(("index", "rate"), [(CDI, 110), (CDI, 0.02), (PRE, 13), (IPCA, -1)])
def test_rates_in_the_wrong_unit_are_rejected(index, rate):
    with pytest.raises(ValueError, match="invalid"):
        Deposit(index, rate, MATURITY)


def test_matured_deposit_and_bad_value_are_rejected():
    with pytest.raises(ValueError, match="vencido"):
        price_deposit(Deposit(PRE, 0.13, DAY), _curves(), 1000)
    for value in (0, -1, float("nan")):
        with pytest.raises(ValueError, match="maior que zero"):
            price_deposit(Deposit(PRE, 0.13, MATURITY), _curves(), value)
