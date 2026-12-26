from datetime import date
from io import StringIO
from pathlib import Path

import pytest

from market_risk_engine.credit import CreditBond, Payment, credit_bond_from_position
from market_risk_engine.deposits import DepositIndex
from market_risk_engine.portfolio import Amortization, Portfolio, PortfolioValidationError

SAMPLE = Path(__file__).parent / "sample_portfolio.csv"
HEADER = "asset_type,ticker,quantity,price,maturity,rate,index,nominal,coupon_months,amortization\n"
DAY = date(2026, 12, 23)
IPCA, CDI_PLUS = DepositIndex.IPCA, DepositIndex.CDI_PLUS


def _positions(rows):
    return Portfolio.from_csv(StringIO(HEADER + rows)).positions


def test_bullet_schedule_starts_at_last_coupon():
    bond = CreditBond(IPCA, 0.07, date(2028, 3, 15))
    assert bond.schedule(DAY) == [
        Payment(date(2026, 9, 15), date(2027, 3, 15), 1.0, 0.0),
        Payment(date(2027, 3, 15), date(2027, 9, 15), 1.0, 0.0),
        Payment(date(2027, 9, 15), date(2028, 3, 15), 1.0, 1.0),
    ]


def test_linear_schedule_pays_equal_parts_of_todays_balance():
    bond = CreditBond(CDI_PLUS, 0.02, date(2027, 12, 1), 3, Amortization.LINEAR)
    payments = bond.schedule(DAY)
    assert [p.end for p in payments] == [date(2027, m, 1) for m in (3, 6, 9, 12)]
    assert [p.outstanding for p in payments] == pytest.approx([1, 0.75, 0.5, 0.25])
    assert sum(p.amortization for p in payments) == pytest.approx(1)


def test_payment_on_ref_date_is_already_paid():
    bond = CreditBond(IPCA, 0.07, date(2027, 6, 23))
    assert bond.schedule(DAY) == [Payment(DAY, date(2027, 6, 23), 1.0, 1.0)]


def test_single_payment_at_maturity():
    bond = CreditBond(IPCA, 0.07, date(2030, 1, 10), coupon_months=0)
    assert bond.schedule(DAY) == [Payment(DAY, date(2030, 1, 10), 1.0, 1.0)]


def test_maturity_on_day_31_pays_at_month_end():
    ends = [p.end for p in CreditBond(IPCA, 0.07, date(2027, 3, 31), 1).schedule(DAY)]
    assert ends == [date(2026, 12, 31), date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31)]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ((DepositIndex.CDI, 110, date(2030, 1, 1)), "percentual do CDI"),
        ((IPCA, 7, date(2030, 1, 1)), "taxa invalida"),
        ((IPCA, 0.07, date(2030, 1, 1), 5), "coupon_months"),
        ((IPCA, 0.07, date(2030, 1, 1), 0, Amortization.LINEAR), "LINEAR exige"),
    ],
)
def test_invalid_contracts_are_rejected(args, message):
    with pytest.raises(ValueError, match=message):
        CreditBond(*args)


def test_matured_bond_is_rejected():
    with pytest.raises(ValueError, match="vencido"):
        CreditBond(IPCA, 0.07, DAY).schedule(DAY)


def test_positions_with_and_without_optional_columns():
    full, short = _positions(
        "DEBENTURE,ABCD11,10,1020,2030-06-15,0.02,CDI+,1000,3,LINEAR\n"
        "CRI,CRI1,10,990,2031-03-15,0.08,ipca,,,\n"
    )
    assert full.nominal == 1000
    expected = CreditBond(CDI_PLUS, 0.02, date(2030, 6, 15), 3, Amortization.LINEAR)
    assert credit_bond_from_position(full) == expected
    expected = CreditBond(IPCA, 0.08, date(2031, 3, 15), 6, Amortization.BULLET)
    assert credit_bond_from_position(short) == expected


def test_old_portfolio_files_still_work():
    positions = Portfolio.from_csv(StringIO(SAMPLE.read_text())).positions
    credit = [p for p in positions if p.ticker in ("VALE23", "CRI001", "CRA001")]
    assert [credit_bond_from_position(p).rate for p in credit] == [0.0125, 0.08, 1.05]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("DEBENTURE,ABCD11,1,1000,2030-06-15,,CDI+,,,\n", "ABCD11: informe rate"),
        ("DEBENTURE,ABCD11,1,1000,2030-06-15,,,,,\n", "ABCD11: informe rate, index"),
        ("DEBENTURE,ABCD11,1,1000,2030-06-15,0.02,IGPM,,,\n", "ABCD11: indexador IGPM"),
        ("RENDA_FIXA,CDB1,1,1000,2030-06-15,0.02,CDI+,,,\n", "nao e credito privado"),
    ],
)
def test_incomplete_positions_are_named(row, message):
    (position,) = _positions(row)
    with pytest.raises(ValueError, match=message):
        credit_bond_from_position(position)


@pytest.mark.parametrize("fields", ["0,6,", "1000,2.5,", "1000,6,PRICE"])
def test_bad_optional_fields_point_to_the_line(fields):
    with pytest.raises(PortfolioValidationError, match="linha 2"):
        _positions(f"CRA,CRA1,1,1000,2030-06-15,0.02,CDI+,{fields}\n")
