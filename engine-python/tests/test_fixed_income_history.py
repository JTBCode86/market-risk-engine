from datetime import date
from io import StringIO

import numpy as np
import pandas as pd
import pytest
from frozen_market import AS_OF, frozen_sources

from market_risk_engine.bonds import Bond, BondType
from market_risk_engine.curve_data import CurveSourceError
from market_risk_engine.deposits import Deposit, DepositIndex
from market_risk_engine.fixed_income import bond_from_name
from market_risk_engine.fixed_income_history import accrued_levels, bond_levels
from market_risk_engine.portfolio import Portfolio
from market_risk_engine.wealth import compute_wealth

pytestmark = pytest.mark.usefixtures("no_network")

HEADER = "asset_type,ticker,quantity,price,maturity,rate,index\n"
LTN = "RENDA_FIXA,LTN2031,10,597,2031-01-01,,\n"
CDB = "RENDA_FIXA,CDB DEMO,10,1000,2029-06-15,1.10,CDI\n"
START = date(2024, 12, 23)


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    return frozen_sources(tmp_path_factory.mktemp("market"))


def _wealth(sources, rows, months=24, **options):
    portfolio = Portfolio.from_csv(StringIO(HEADER + rows))
    return compute_wealth(portfolio, sources, AS_OF, months=months, **options)


def test_a_bond_without_coupons_follows_the_treasury_price(sources):
    report = _wealth(sources, LTN)
    # precos de venda do Tesouro Direto em 23/12/2024 e em 23/12/2026
    prices = sources.curves.get_prices(START, AS_OF)[Bond(BondType.LTN, date(2031, 1, 1))]
    assert prices.iloc[0] == 436.24
    assert (report.start, report.end) == (START, AS_OF)
    assert report.total_return == pytest.approx(prices.iloc[-1] / 436.24 - 1)
    assert (report.at_market, report.contracted, report.excluded) == (["LTN2031"], [], [])
    assert report.initial == 5970


@pytest.mark.parametrize(
    ("kind", "maturity", "coupon"),
    [
        (BondType.NTN_F, date(2035, 1, 1), lambda indexes, day: 48.8088),
        (
            BondType.NTN_B,
            date(2035, 5, 15),
            lambda indexes, day: 0.02956301 * indexes.ntnb_vna(day),
        ),
    ],
)
def test_coupons_buy_more_of_the_same_bond(sources, kind, maturity, coupon):
    bond = Bond(kind, maturity)
    prices = sources.curves.get_prices(START, AS_OF)[bond]
    pending = [date(y, m, maturity.day) for y in (2025, 2026) for m in (1, 5, 7, 11)]
    pending = [day for day in pending if (day.month - maturity.month) % 6 == 0]
    units, expected, paid_on = 1.0, [], []
    for day, price in prices.items():
        if pending and day.date() >= pending[0]:
            units += units * coupon(sources.indexes, pending.pop(0)) / price
            paid_on.append(day)
        expected.append(units * price)
    assert not pending and units > 1.1
    levels = bond_levels(bond, prices, sources.indexes)
    assert levels.to_numpy() == pytest.approx(expected)
    # no pagamento o preco cai mais de 2,5%, e quem recebe os juros nao perde isso
    assert prices.pct_change()[paid_on].max() < -0.025 < levels.pct_change()[paid_on].min()


def test_an_empty_history_stays_empty(sources):
    empty = pd.Series(np.nan, index=pd.DatetimeIndex(["2026-01-02"]))
    assert bond_levels(Bond(BondType.NTN_F, date(2035, 1, 1)), empty, None).isna().all()


def test_deposits_accrue_at_the_contracted_rate(sources):
    # um ano de 252 dias uteis: 02/01/2025 a 05/01/2026
    days = [date(2025, 1, 2), date(2025, 7, 1), date(2026, 1, 5)]
    maturity = date(2029, 6, 15)

    def final(index, rate):
        levels = accrued_levels(Deposit(index, rate, maturity), days, sources.indexes)
        assert levels[0] == 1 and (np.diff(levels) > 0).all()
        return levels[-1]

    selic = sources.indexes.selic_levels(days)[-1]
    years = np.busday_count(days[0], days[-1]) - 9  # os feriados em dias de semana no periodo
    inflation = sources.indexes.ntnb_vna(days[-1]) / sources.indexes.ntnb_vna(days[0])
    assert final(DepositIndex.PRE, 0.14) == pytest.approx(1.14 ** (years / 252))
    assert final(DepositIndex.CDI, 1.0) == pytest.approx(selic)
    assert selic * 1.01 < final(DepositIndex.CDI, 1.1) < selic * 1.02
    assert final(DepositIndex.CDI_PLUS, 0.02) == pytest.approx(selic * 1.02 ** (years / 252))
    assert final(DepositIndex.IPCA, 0.06) == pytest.approx(inflation * 1.06 ** (years / 252))


def test_deposits_alone_use_the_days_of_the_treasury(sources):
    report = _wealth(sources, CDB.replace("1.10", "1"))
    assert report.contracted == ["CDB DEMO"] and report.max_drawdown is None
    assert report.total_return == pytest.approx(report.selic_return)
    assert len(report.daily) == len(sources.curves.get_prices(START, AS_OF))


def test_stocks_and_fixed_income_share_the_same_days(sources):
    report = _wealth(sources, "ACAO,DEMO3,100,40,,,\n" + LTN + CDB, monthly=100)
    assert set(report.weights) == {"DEMO3", "LTN2031", "CDB DEMO"}
    assert report.initial == 4000 + 5970 + 10_000
    published = set(sources.curves.get_prices(START, AS_OF).index.date)
    assert {item.day for item in report.daily} <= published


def test_equal_tickers_with_different_contracts_stay_apart(sources):
    other = CDB.replace("1.10,CDI", "0.14,PRE")
    report = _wealth(sources, CDB + other + CDB)
    assert report.weights == pytest.approx(
        {"CDB DEMO 2029-06-15 CDI 1.1": 2 / 3, "CDB DEMO 2029-06-15 PRE 0.14": 1 / 3}
    )


def test_a_new_bond_needs_a_substitute(sources):
    new = "RENDA_FIXA,LTN2032,10,520,2032-01-01,,\n"
    with pytest.raises(ValueError, match="LTN2032 .desde 03/02/2025.*substituto"):
        _wealth(sources, new)
    (applied,) = _wealth(sources, new, proxies="LTN2032=LTN2031").proxies
    assert (applied.ticker, applied.proxy, applied.until) == (
        "LTN2032", "LTN2031", date(2025, 2, 3),
    )  # fmt: skip
    # o substituto pode ser outro titulo da carteira
    assert _wealth(sources, new + LTN, proxies="LTN2032=LTN2031").proxies == [applied]


@pytest.mark.parametrize(
    ("rows", "options", "message"),
    [
        (LTN.replace("2031-01-01", "2026-12-01"), {}, "LTN2031: titulo vencido"),
        (LTN.replace("2031-01-01", "2031-07-01"), {}, "LTN2031: o Tesouro Direto nao tem precos"),
        (CDB, {"proxies": "CDB DEMO=LTN2031"}, "nao usa substituto"),
        (LTN, {"proxies": "LTN2031=DEMO3"}, "DEMO3 nao e um titulo publico"),
        (LTN.replace("10,597", "-10,597"), {}, "posicao vendida"),
    ],
)
def test_bonds_that_do_not_fit_are_explained(sources, rows, options, message):
    with pytest.raises(ValueError, match=message):
        _wealth(sources, rows, **options)


def test_stock_prices_must_share_days_with_the_treasury(sources, monkeypatch):
    prices = sources.curves.get_prices(START, AS_OF)
    shifted = prices.set_axis(prices.index + pd.Timedelta(hours=1))
    monkeypatch.setattr(sources.curves, "get_prices", lambda *_: shifted)
    with pytest.raises(ValueError, match="datas em comum"):
        _wealth(sources, "ACAO,DEMO3,100,40,,,\n" + LTN)


def test_bond_names_accept_the_year_or_the_whole_date():
    january, july = (Bond(BondType.LTN, date(2027, month, 1)) for month in (1, 7))
    principal = Bond(BondType.NTN_B_PRINCIPAL, date(2035, 5, 15))
    available = [january, july, principal]
    assert bond_from_name("ntn-bp 2035", available) == principal
    assert bond_from_name("LTN 2027-07-01", available) == july
    with pytest.raises(ValueError, match="use LTN 2027-01-01 ou LTN 2027-07-01"):
        bond_from_name("LTN2027", available)
    with pytest.raises(ValueError, match="nao tem precos de NTNB2035"):
        bond_from_name("NTNB2035", available)


def test_old_bonds_that_matured_on_other_days_are_ignored(sources, monkeypatch):
    table = sources.curves._table(AS_OF)
    old = table.tail(1).assign(kind="LFT", maturity="2017-03-07")
    monkeypatch.setattr(sources.curves, "_table", lambda _: pd.concat([table, old]))
    prices = sources.curves.get_prices(START, AS_OF)
    assert {bond.maturity.day for bond in prices} == {1, 15}


def test_old_treasury_prices_are_refused(sources, monkeypatch):
    table = sources.curves._table(AS_OF)
    with pytest.raises(CurveSourceError, match="nao tem precos nos 10 dias"):
        monkeypatch.setattr(sources.curves, "_table", lambda _: table)
        sources.curves.get_prices(AS_OF, date(2027, 1, 20))
    with pytest.raises(CurveSourceError, match="versao antiga"):
        monkeypatch.setattr(sources.curves, "_table", lambda _: table.drop(columns="bid"))
        sources.curves.get_prices(START, AS_OF)
