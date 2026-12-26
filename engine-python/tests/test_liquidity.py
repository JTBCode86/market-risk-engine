from datetime import date
from io import StringIO

import pytest
from fastapi.testclient import TestClient
from test_var_report import FakeProvider

from market_risk_engine.api import app, get_price_provider
from market_risk_engine.bonds import Bond, BondType
from market_risk_engine.liquidity import liquidity_report
from market_risk_engine.portfolio import Portfolio, PortfolioValidationError
from market_risk_engine.treasury_curves import BondQuote

HEADER = "asset_type,ticker,quantity,price,maturity,rate,index,bid,ask\n"
DAY = date(2026, 12, 23)


class Treasury:
    def __init__(self, quotes=None):
        self.quotes, self.calls = quotes or {}, 0

    def get_quotes(self, day):
        self.calls += 1
        return self.quotes


def _report(rows, treasury=None):
    portfolio = Portfolio.from_csv(StringIO(HEADER + rows))
    return liquidity_report(portfolio, treasury or Treasury(), DAY)


def test_who_holds_sells_at_the_bid_and_who_is_short_buys_at_the_ask():
    report = _report("ACAO,AAA,1000,10,,,,9.9,10.1\nACAO,BBB,-100,20,,,,19.8,20.5\n")
    held, short = report.items
    assert held.cost == pytest.approx(1000 * 0.1)
    assert held.spread_pct == pytest.approx(0.02)
    assert short.cost == pytest.approx(100 * 0.5)
    assert report.cost == pytest.approx(150)
    assert report.coverage == 1


@pytest.mark.parametrize(("quantity", "price"), [(10, 9.8), (-10, 10.3), (10, 9.9)])
def test_a_price_already_worse_than_the_exit_is_not_a_gain(quantity, price):
    assert _report(f"ACAO,AAA,{quantity},{price},,,,9.9,10.1\n").cost == 0


def test_without_quotes_the_cost_is_unknown_and_not_zero():
    report = _report("ACAO,AAA,10,30,,,,,\nRENDA_FIXA,CDB X,1,100,2029-01-01,0.1,PRE,,\n")
    assert report.cost is None and report.coverage == 0
    assert {(i.source, i.cost, i.spread_pct) for i in report.items} == {(None, None, None)}


def test_coverage_is_the_share_of_the_gross_value_with_quotes():
    report = _report("ACAO,AAA,10,30,,,,29,31\nACAO,BBB,-10,70,,,,,\n")
    assert report.coverage == pytest.approx(0.3) and report.cost == pytest.approx(10)


def test_treasury_price_already_is_the_sale_price():
    ltn = Bond(BondType.LTN, date(2029, 1, 1))
    treasury = Treasury({ltn: BondQuote(DAY, 774.64, 777.06)})
    rows = "RENDA_FIXA,LTN2029,10,770,2029-01-01,,,,\nRENDA_FIXA,LTN2030,1,700,2030-01-01,,,,\n"
    known, unknown = _report(rows, treasury).items
    assert (known.source, known.quote_day, known.cost) == ("treasury", DAY, 0)
    assert known.spread_pct == pytest.approx(0.00312, abs=1e-5)
    assert unknown.source is None and unknown.cost is None


def test_the_quote_in_the_portfolio_wins_and_stocks_do_not_need_the_treasury():
    treasury = Treasury()
    report = _report(
        "RENDA_FIXA,LTN2029,10,770,2029-01-01,,,768,772\nACAO,AAA,1,1,,,,,\n", treasury
    )
    assert report.items[0].source == "portfolio" and report.cost == pytest.approx(20)
    assert treasury.calls == 0


@pytest.mark.parametrize(
    ("quote", "message"),
    [
        ("9.9,", "informe bid e ask juntos"),
        (",9.9", "informe bid e ask juntos"),
        ("10.2,10.1", "bid maior que ask"),
        ("0,10.1", "deve ser maior que 0"),
    ],
)
def test_bad_quotes_are_explained(quote, message):
    with pytest.raises(PortfolioValidationError, match=message):
        _report(f"ACAO,AAA,1,10,,,,{quote}\n")


def test_reads_quotes_from_the_brazilian_excel():
    text = "asset_type;ticker;quantity;price;bid;ask\nACAO;AAA;100;10,00;9,90;10,10\n"
    (position,) = Portfolio.from_csv(StringIO(text)).positions
    assert (position.bid, position.ask) == (9.9, 10.1)


def test_var_with_liquidity_adds_the_cost_and_keeps_the_var():
    app.dependency_overrides[get_price_provider] = FakeProvider
    try:
        bodies = [
            TestClient(app).post("/portfolio/var", json={"csv": HEADER + row}).json()
            for row in ("ACAO,AAA,1000,10,,,,9.9,10.1\n", "ACAO,AAA,1000,10,,,,,\n")
        ]
    finally:
        app.dependency_overrides.clear()
    quoted, plain = bodies
    assert quoted["liquidity"]["cost"] == pytest.approx(100)
    for with_quote, without in zip(quoted["results"], plain["results"], strict=True):
        assert with_quote["amount"] == without["amount"]
        assert with_quote["with_liquidity"] == pytest.approx(without["amount"] + 100)
        assert without["with_liquidity"] is None
