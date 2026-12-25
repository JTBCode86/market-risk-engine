from datetime import date

import pytest

from market_risk_engine.credit import credit_bond_from_position
from market_risk_engine.credit_marking import CreditMarker, SpreadSource
from market_risk_engine.credit_spread import SpreadAssumptions, price_credit
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import Curve
from market_risk_engine.cvm_data import CvmSourceError, FundPrice
from market_risk_engine.portfolio import Position

DAY, FUND_DAY = date(2026, 12, 23), date(2026, 11, 30)
SELIC = {date(2026, 6, 15): 19000.0, FUND_DAY: 20200.0, date(2026, 12, 15): 20300.0, DAY: 20350.0}
VNA = {FUND_DAY: 4600.0, DAY: 4646.0}


def _curves(day):
    # a curva muda entre as datas, para pegar o uso da data errada
    di = 0.13 if day == DAY else 0.14
    nodes = (1, 5000)
    return CurveSet(
        day,
        Curve("di", day, nodes, (di, di)),
        Curve("pre", day, nodes, (di, di)),
        Curve("ipca", day, nodes, (di - 0.06, di - 0.06)),
    )


class Curves:
    def get_curves(self, day):
        return _curves(day)


class Indexes:
    def lft_vna(self, day):
        return SELIC[day]

    def ntnb_vna(self, day):
        return VNA[day]


class Cvm:
    def __init__(self, prices=None):
        self.prices, self.calls = prices or {}, 0

    def get_prices(self, day):
        self.calls += 1
        return self.prices


def _position(**changes):
    fields = {
        "asset_type": "DEBENTURE",
        "ticker": "ABCD11",
        "quantity": 1,
        "price": 1000,
        "maturity": date(2030, 6, 15),
        "rate": 0.02,
        "index": "CDI+",
        "nominal": 1000,
        "rating": "AA",
    }
    return Position(**(fields | changes))


def _mark(position, prices=None):
    cvm = Cvm(prices)
    marker = CreditMarker(Curves(), Indexes(), cvm, SpreadAssumptions())
    return marker.mark(position, _curves(DAY)), cvm


@pytest.fixture(autouse=True)
def _bundled_assumptions(monkeypatch):
    monkeypatch.delenv("MRE_CREDIT_ASSUMPTIONS", raising=False)


def test_spread_in_the_portfolio_comes_first():
    mark, cvm = _mark(_position(spread=0.017), {"ABCD11": FundPrice(FUND_DAY, 1000, 9)})
    assert (mark.spread, mark.source) == (0.017, SpreadSource.PORTFOLIO)
    assert cvm.calls == 0


@pytest.mark.parametrize("amortization", ["BULLET", "LINEAR"])
@pytest.mark.parametrize(
    ("index", "rate", "inflation"), [("CDI+", 0.02, 1), ("IPCA", 0.08, 1.01), ("PRE", 0.15, 1)]
)
def test_fund_price_gives_back_its_spread(index, rate, inflation, amortization):
    # entre os fundos e hoje houve um pagamento: a linear tinha 8 parcelas e pagou uma
    position = _position(index=index, rate=rate, amortization=amortization)
    nominal_then = 1000 / inflation / (7 / 8 if amortization == "LINEAR" else 1)
    bond = credit_bond_from_position(position)
    accrued = 20200 / 19000 if index == "CDI+" else None
    price = price_credit(bond, _curves(FUND_DAY), nominal_then, 0.025, accrued)
    mark, _ = _mark(position, {"ABCD11": FundPrice(FUND_DAY, price, 9)})
    assert mark.source is SpreadSource.CVM
    assert mark.spread == pytest.approx(0.025, abs=1e-8)
    accrued = 20350 / 20300 if index == "CDI+" else None
    today = price_credit(bond, _curves(DAY), 1000, 0.025, accrued)
    assert mark.model_price == pytest.approx(today)
    assert "2026-11-30, 9 registros" in mark.detail


@pytest.mark.parametrize(
    ("changes", "price", "reason"),
    [
        ({}, None, "poucos fundos"),
        ({"nominal": None}, 1000, "falta o nominal"),
        ({"coupon_months": 0}, 1000, "sem pagamentos periodicos"),
        ({}, 100000, "nenhum spread"),
        ({}, 1300, "confira os dados"),
    ],
)
def test_falls_back_to_the_assumption_and_says_why(changes, price, reason):
    prices = {"ABCD11": FundPrice(FUND_DAY, price, 9)} if price else {}
    mark, _ = _mark(_position(**changes), prices)
    assert (mark.spread, mark.source) == (0.013, SpreadSource.ASSUMPTION)
    assert "EXEMPLO" in mark.detail and reason in mark.detail
    assert (mark.model_price is None) == ("nominal" in changes)


@pytest.mark.parametrize("asset_type", ["CRI", "CRA"])
def test_cri_and_cra_do_not_look_at_the_funds(asset_type):
    mark, cvm = _mark(_position(asset_type=asset_type, rating=None))
    assert (mark.spread, mark.source, cvm.calls) == (0.05, SpreadSource.ASSUMPTION, 0)
    assert mark.detail == "sem rating, origem EXEMPLO"


def test_cvm_failure_is_not_hidden():
    class Broken:
        def get_prices(self, day):
            raise CvmSourceError("fora do ar")

    marker = CreditMarker(Curves(), Indexes(), Broken(), SpreadAssumptions())
    with pytest.raises(CvmSourceError):
        marker.mark(_position(), _curves(DAY))
