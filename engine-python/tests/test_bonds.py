from datetime import date

import pytest

from market_risk_engine.bonds import Bond, BondType, price_from_curves, price_from_rate
from market_risk_engine.business_days import business_days
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import Curve

LTN, NTN_F, LFT = BondType.LTN, BondType.NTN_F, BondType.LFT
NTN_B, PRINCIPAL = BondType.NTN_B, BondType.NTN_B_PRINCIPAL
DAY = date(2026, 12, 23)

# VNA nas datas dos precos oficiais: IPCA (IBGE) e Selic (BCB) acumulados desde julho de 2000
VNA = {
    date(2023, 12, 15): {"ipca": 1000 * 6735.55 / 1614.62, "selic": 14213.500240},
    date(2025, 12, 15): {"ipca": 1000 * 7378.94 / 1614.62, "selic": 17976.434829},
}

# Taxa de venda e PU base: Tesouro Transparente, "Taxas dos Titulos Ofertados pelo Tesouro
# Direto", licenca ODbL (tesourotransparente.gov.br)
OFFICIAL = [
    (date(2023, 12, 15), PRINCIPAL, date(2045, 5, 15), 5.70, 1277.66),
    (date(2023, 12, 15), NTN_B, date(2055, 5, 15), 5.67, 4400.60),
    (date(2023, 12, 15), LTN, date(2029, 1, 1), 10.45, 606.69),
    (date(2023, 12, 15), NTN_F, date(2033, 1, 1), 10.77, 1003.66),
    (date(2025, 12, 15), PRINCIPAL, date(2050, 8, 15), 6.98, 874.53),
    (date(2025, 12, 15), NTN_B, date(2060, 8, 15), 7.09, 4055.54),
    (date(2025, 12, 15), LTN, date(2032, 1, 1), 13.60, 465.06),
    (date(2025, 12, 15), NTN_F, date(2035, 1, 1), 13.65, 869.73),
    (date(2026, 12, 23), LTN, date(2032, 1, 1), 13.91, 521.96),
    (date(2026, 12, 23), NTN_F, date(2037, 1, 1), 14.03, 845.37),
]


@pytest.mark.parametrize(("day", "kind", "maturity", "rate", "expected"), OFFICIAL)
def test_matches_official_price(day, kind, maturity, rate, expected):
    vna = VNA[day]["ipca"] if kind in (NTN_B, PRINCIPAL) else None
    price = price_from_rate(Bond(kind, maturity), day, rate / 100, vna)
    assert price == pytest.approx(expected, abs=0.02)


@pytest.mark.parametrize(
    ("day", "maturity", "rate", "expected"),
    [
        (date(2023, 12, 15), date(2029, 3, 1), 0.17, 14087.36),
        (date(2025, 12, 15), date(2031, 3, 1), 0.11, 17872.38),
    ],
)
def test_lft_matches_official_price(day, maturity, rate, expected):
    # a taxa oficial tem 2 casas, o que limita a precisao em cerca de 0,02%
    price = price_from_rate(Bond(LFT, maturity), day, rate / 100, VNA[day]["selic"])
    assert price == pytest.approx(expected, rel=3e-4)


def test_cash_flows_include_coupons_after_ref_date_only():
    flows = Bond(NTN_F, date(2028, 1, 1)).cash_flows(date(2027, 1, 1))
    assert flows == [
        (date(2027, 7, 1), 0.0488088),
        (date(2028, 1, 1), 0.0488088),
        (date(2028, 1, 1), 1.0),
    ]
    assert Bond(LTN, date(2028, 1, 1)).cash_flows(DAY) == [(date(2028, 1, 1), 1.0)]


def test_matured_bond_is_rejected():
    with pytest.raises(ValueError, match="vencido"):
        price_from_rate(Bond(LTN, date(2026, 7, 1)), DAY, 0.13)


@pytest.mark.parametrize("vna", [None, 0, -1, float("nan")])
def test_indexed_bonds_require_vna(vna):
    with pytest.raises(ValueError, match="exige o VNA"):
        price_from_rate(Bond(NTN_B, date(2035, 5, 15)), DAY, 0.07, vna)


@pytest.mark.parametrize("rate", [-1, -2, float("nan")])
def test_invalid_rate_is_rejected(rate):
    with pytest.raises(ValueError, match="taxa"):
        price_from_rate(Bond(LTN, date(2028, 1, 1)), DAY, rate)


def _flat_curves(di=0.13, pre=0.135, ipca=0.07, last_ltn=1260):
    return CurveSet(
        DAY,
        di=Curve("di", DAY, (1, 8000), (di, di)),
        pre=Curve("pre", DAY, (1, last_ltn), (pre, pre)),
        ipca=Curve("ipca", DAY, (1, 8000), (ipca, ipca)),
    )


@pytest.mark.parametrize(
    ("kind", "maturity", "rate", "vna"),
    [
        (LTN, date(2028, 1, 1), 0.135, None),
        (NTN_F, date(2037, 1, 1), 0.135, None),  # passa da ultima LTN: DI mais spread
        (NTN_B, date(2050, 8, 15), 0.07, 4800.0),
        (PRINCIPAL, date(2035, 5, 15), 0.07, 4800.0),
        (LFT, date(2031, 3, 1), 0.0, 20000.0),
    ],
)
def test_flat_curve_gives_the_same_price_as_its_rate(kind, maturity, rate, vna):
    bond = Bond(kind, maturity)
    expected = price_from_rate(bond, DAY, rate, vna)
    assert price_from_curves(bond, _flat_curves(), vna) == pytest.approx(expected)


def test_each_cash_flow_uses_the_rate_of_its_own_term():
    curves = CurveSet(
        DAY,
        di=Curve("di", DAY, (1, 2000), (0.13, 0.13)),
        pre=Curve("pre", DAY, (100, 600), (0.12, 0.15)),
        ipca=Curve("ipca", DAY, (1, 2000), (0.07, 0.07)),
    )
    first, last = date(2027, 7, 1), date(2028, 1, 1)
    d0, d1, d2 = (business_days(DAY, d) for d in (date(2027, 1, 1), first, last))
    df = curves.pre.discount_factor
    expected = 1000 * (0.0488088 * (df(d0) + df(d1)) + 1.0488088 * df(d2))
    assert price_from_curves(Bond(NTN_F, last), curves) == pytest.approx(expected)


def test_curves_require_vna_for_indexed_bonds():
    with pytest.raises(ValueError, match="exige o VNA"):
        price_from_curves(Bond(LFT, date(2031, 3, 1)), _flat_curves())


def test_maturity_must_be_a_treasury_date():
    with pytest.raises(ValueError, match="dia 1 ou 15"):
        Bond(LTN, date(2028, 1, 31))
