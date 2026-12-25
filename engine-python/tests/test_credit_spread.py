from datetime import date

import pytest

from market_risk_engine.business_days import business_days
from market_risk_engine.credit import CreditBond
from market_risk_engine.credit_spread import (
    SpreadAssumptions,
    accrued_cdi_factor,
    implied_spread,
    price_credit,
    spread_dv01,
)
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import Curve
from market_risk_engine.deposits import DepositIndex
from market_risk_engine.portfolio import Amortization, Position

DAY = date(2026, 12, 23)
PRE, CDI, CDI_PLUS, IPCA = DepositIndex
BULLET, LINEAR = Amortization
HEADER = "scope,name,spread,daily_vol,source\n"


def _curves(di=(0.13, 0.13), ipca=0.07):
    days = (1, 5000)
    return CurveSet(
        DAY,
        Curve("di", DAY, days, di),
        Curve("pre", DAY, days, di),
        Curve("ipca", DAY, days, (ipca, ipca)),
    )


def _du(end, start=DAY):
    return business_days(start, end) / 252


# vencimento em 23/06 e semestral: o ultimo pagamento foi em DAY, entao nao ha juros corridos
AT_PAR = [
    (PRE, 1.13 * 1.02 - 1),
    (CDI, 1.0),
    (CDI_PLUS, 0.02),
    (IPCA, 1.07 * 1.02 - 1),
]


@pytest.mark.parametrize("amortization", [BULLET, LINEAR])
@pytest.mark.parametrize(("index", "rate"), AT_PAR)
def test_contract_at_market_spread_is_worth_its_nominal(index, rate, amortization):
    bond = CreditBond(index, rate, date(2030, 6, 23), 6, amortization)
    spread = 0.0 if index is CDI else 0.02
    assert price_credit(bond, _curves(), 1000, spread, 1.0) == pytest.approx(1000)


def test_accrued_interest_is_included():
    # ultimo pagamento em 15/09: o preco ao par e o nominal com os juros desde entao
    accrued = _du(DAY, date(2026, 9, 15))
    ipca = CreditBond(IPCA, 1.07 * 1.02 - 1, date(2030, 3, 15))
    price = price_credit(ipca, _curves(), 1000, 0.02)
    assert price == pytest.approx(1000 * (1.07 * 1.02) ** accrued)
    cdi = CreditBond(CDI_PLUS, 0.02, date(2030, 3, 15))
    price = price_credit(cdi, _curves(), 1000, 0.02, accrued_cdi=1.035)
    assert price == pytest.approx(1000 * 1.035 * 1.02**accrued)


def test_two_payments_match_manual_calculation():
    first, last = date(2027, 6, 23), date(2027, 12, 23)
    bond = CreditBond(IPCA, 0.08, last, 6, LINEAR)
    t1, t2 = _du(first), _du(last)
    flow1 = 1.08**t1 - 1 + 0.5
    flow2 = 0.5 * 1.08 ** (t2 - t1)
    expected = 900 * (flow1 / (1.07 * 1.03) ** t1 + flow2 / (1.07 * 1.03) ** t2)
    assert price_credit(bond, _curves(), 900, 0.03) == pytest.approx(expected)


def test_percentage_of_cdi_matches_manual_calculation():
    bond = CreditBond(CDI, 1.1, date(2028, 1, 10), coupon_months=0)
    years = _du(bond.maturity)
    daily = 1.13 ** (1 / 252) - 1
    expected = 1000 * (1 + 1.1 * daily) ** round(years * 252) / (1.13 * 1.01) ** years
    assert price_credit(bond, _curves(), 1000, 0.01, 1.0) == pytest.approx(expected)


@pytest.mark.parametrize(("index", "rate"), [(PRE, 0.15), (CDI, 1.1), (CDI_PLUS, 0.02), (IPCA, 0.08)])
@pytest.mark.parametrize("spread", [-0.01, 0.0, 0.015, 0.4])
def test_implied_spread_recovers_the_spread(index, rate, spread):
    bond = CreditBond(index, rate, date(2031, 9, 15), 6, LINEAR)
    curves = _curves(di=(0.14, 0.12))
    price = price_credit(bond, curves, 1000, spread, 1.03)
    assert implied_spread(bond, curves, 1000, price, 1.03) == pytest.approx(spread, abs=1e-9)


def test_impossible_price_is_explained():
    bond = CreditBond(IPCA, 0.08, date(2030, 3, 15))
    for price in (1, 5000):
        with pytest.raises(ValueError, match="confira price, nominal"):
            implied_spread(bond, _curves(), 1000, price)


def test_spread_dv01_of_single_payment():
    bond = CreditBond(CDI_PLUS, 0.02, date(2030, 1, 10), coupon_months=0)
    # price * prazo / (1 + spread) * 0,0001
    expected = 1000 * _du(bond.maturity) / 1.02 * 1e-4
    assert spread_dv01(bond, _curves(), 1000, 0.02, 1.0) == pytest.approx(expected, rel=1e-5)


def test_floating_bond_has_spread_risk_but_little_rate_risk():
    bond = CreditBond(CDI_PLUS, 0.02, date(2030, 6, 23))
    base, higher = _curves(), _curves(di=(0.14, 0.14))
    prices = [price_credit(bond, c, 1000, 0.02, 1.0) for c in (base, higher)]
    assert prices[0] == pytest.approx(prices[1])
    assert price_credit(bond, base, 1000, 0.03, 1.0) < 975


def test_missing_inputs_are_rejected():
    bond = CreditBond(CDI_PLUS, 0.02, date(2030, 6, 23))
    with pytest.raises(ValueError, match="CDI acumulado"):
        price_credit(bond, _curves(), 1000, 0.02)
    with pytest.raises(ValueError, match="nominal"):
        price_credit(bond, _curves(), 0, 0.02, 1.0)
    with pytest.raises(ValueError, match="spread invalido"):
        price_credit(bond, _curves(), 1000, -1, 1.0)


def test_accrued_cdi_comes_from_selic():
    class Indexes:
        def lft_vna(self, day):
            return {DAY: 20600.0, date(2026, 9, 15): 20000.0}[day]

    bond = CreditBond(CDI, 1.1, date(2030, 3, 15))
    assert accrued_cdi_factor(bond, DAY, Indexes()) == pytest.approx(1.03)
    assert accrued_cdi_factor(CreditBond(CDI, 1.1, date(2030, 6, 23)), DAY, Indexes()) == 1
    assert accrued_cdi_factor(CreditBond(IPCA, 0.07, date(2030, 3, 15)), DAY, Indexes()) is None


def _position(ticker="ABCD11", rating=None):
    return Position(
        asset_type="DEBENTURE",
        ticker=ticker,
        quantity=1,
        price=1000,
        maturity=date(2030, 1, 1),
        rating=rating,
    )


def test_assumption_priority_is_ticker_then_rating(tmp_path):
    path = tmp_path / "premissas.csv"
    path.write_text(
        HEADER
        + "TICKER,abcd11,0.03,0.001,meu\nRATING,AA,0.013,0.0005,meu\nRATING,SEM_RATING,0.05,0.002,x\n"
    )
    assumptions = SpreadAssumptions(path)
    assert assumptions.get(_position(rating="AA")).spread == 0.03
    assert assumptions.get(_position("XYZW12", " aa ")).spread == 0.013
    assert assumptions.get(_position("XYZW12")).spread == 0.05
    with pytest.raises(ValueError, match="XYZW12: sem premissa.*rating BB "):
        assumptions.get(_position("XYZW12", "BB"))


def test_bundled_assumptions_are_marked_as_examples(monkeypatch):
    monkeypatch.delenv("MRE_CREDIT_ASSUMPTIONS", raising=False)
    assumptions = SpreadAssumptions()
    found = [assumptions.get(_position(rating=r)) for r in ("AAA", "AA", "A", "BBB", None)]
    assert {a.source for a in found} == {"EXEMPLO"}
    assert [a.spread for a in found] == sorted(a.spread for a in found)


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ("RATING,AA,0.013,0.0005,x\nRATING,A,x,0.05,x\n", "linha 3: esperado"),
        ("RATING,AA,1.3,0.0005,x\n", "linha 2: use decimais"),
        ("RATING,AA,0.013,5,x\n", "linha 2: use decimais"),
        ("RATING,AA,0.013\n", "linha 2: esperado"),
        ("SETOR,AA,0.013,0.001,x\n", "TICKER ou RATING"),
        ("RATING,AA,0.013,0.001,x\nRATING,aa,0.02,0.001,x\n", "linha 3: premissa repetida"),
    ],
)
def test_bad_assumption_files_are_rejected(tmp_path, monkeypatch, rows, message):
    path = tmp_path / "premissas.csv"
    path.write_text(HEADER + rows)
    monkeypatch.setenv("MRE_CREDIT_ASSUMPTIONS", str(path))
    with pytest.raises(ValueError, match=message):
        SpreadAssumptions()


def test_missing_assumption_file_is_reported(tmp_path):
    with pytest.raises(ValueError, match="nao encontradas"):
        SpreadAssumptions(tmp_path / "nada.csv")
