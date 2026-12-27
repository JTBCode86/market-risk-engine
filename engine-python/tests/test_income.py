from datetime import date
from io import StringIO

import pytest
from fastapi.testclient import TestClient

from market_risk_engine.api import app, get_fund_income_provider
from market_risk_engine.fund_income import FundIncome, MonthIncome, shift_month
from market_risk_engine.income import compute_income
from market_risk_engine.market_history import MarketSources
from market_risk_engine.portfolio import Portfolio

HEADER = "asset_type,ticker,quantity,price\n"
END = date(2026, 12, 26)


class FakeFunds:
    """R$ 1 por cota em cada mes, menos os que estiverem em `problems`."""

    def __init__(self, problems=None, known=("AAAA11", "BBBB11")):
        self.problems, self.known, self.asked = problems or {}, known, []

    def get_income(self, tickers, first, last):
        self.asked.append((tickers, first, last))
        months, month = [], first
        while month <= last:
            months.append(month)
            month = shift_month(month, 1)
        return {t: FundIncome(f"Fundo {t}", [self._month(t, m) for m in months])
                for t in tickers if t in self.known}  # fmt: skip

    def _month(self, ticker, month):
        problem = self.problems.get((ticker, month))
        if problem:
            return MonthIncome(month, 0.0, 0.0, problem)
        return MonthIncome(month, 1.0, 5.0 if month == date(2026, 3, 1) else 0.0)


def _compute(rows, funds=None, **options):
    sources = MarketSources(None, None, None, None, None, funds or FakeFunds())
    return compute_income(Portfolio.from_csv(StringIO(HEADER + rows)), sources, END, **options)


def test_income_is_the_units_of_today_times_what_each_paid():
    report = _compute("FII,AAAA11,10,100\nFII,BBBB11,4,50\nFII,AAAA11,20,100\nACAO,CCCC3,1,1\n")
    assert (report.start, report.end) == (date(2025, 12, 1), date(2026, 11, 1))
    # 34 cotas x 12 meses; a devolucao de marco fica separada
    assert (report.income, report.amortization) == (34 * 12, 34 * 5)
    assert report.income_yield == pytest.approx(34 * 12 / 3200)
    first, second = report.funds
    assert (first.ticker, first.quantity) == ("AAAA11", 30)
    assert (first.income, first.paid_months) == (360, 12)
    assert (second.income_per_unit, second.income_yield) == (12, pytest.approx(48 / 200))
    assert [(y.month.year, y.income) for y in report.by_year] == [(2025, 34), (2026, 34 * 11)]
    assert sum(m.income for m in report.by_month) == report.income and len(report.by_month) == 12
    assert report.without_dividends == ["CCCC3"] and report.excluded == []
    assert not (report.demo or report.not_found or report.stocks)


def test_waits_for_the_month_that_every_fund_has_published():
    november, october = date(2026, 11, 1), date(2026, 10, 1)
    late = FakeFunds({("BBBB11", november): "missing"})
    report = _compute("FII,AAAA11,1,1\nFII,BBBB11,1,1\n", late, months=3)
    assert (report.start, report.end, report.discarded) == (date(2026, 8, 1), october, [])
    # um fundo parado ha muito tempo nao segura os outros
    stopped = FakeFunds({("BBBB11", date(2026, m, 1)): "missing" for m in range(1, 12)})
    report = _compute("FII,AAAA11,1,1\nFII,BBBB11,1,1\n", stopped, months=3)
    assert report.end == november and len(report.discarded) == 3


def test_discarded_months_and_unknown_funds_are_listed():
    funds = FakeFunds({("AAAA11", date(2026, 5, 1)): "too_high"})
    report = _compute("FII,AAAA11,1,1\nFII,ZZZZ11,1,1\n", funds)
    (item,) = report.discarded
    assert (item.ticker, item.month, item.reason) == ("AAAA11", date(2026, 5, 1), "too_high")
    assert report.funds[0].paid_months == 11
    assert report.not_found == ["ZZZZ11"] and report.market_value == 1


def test_demo_funds_have_the_same_invented_income_every_time():
    funds = FakeFunds()
    report = _compute("FII,DEMO11,10,100\n", funds, months=24)
    assert report.demo == ["DEMO11"] and funds.asked[0][0] == []
    assert 10 * 24 * 0.7 <= report.income <= 10 * 24 * 0.9
    assert report.amortization == 10 * 2 * 0.5
    assert _compute("FII,DEMO11,10,100\n", months=24) == report


DIVIDENDS = """ticker,type,record_date,payment_date,amount
CCCC3,DIVIDENDO,2026-02-10,2026-03-10,0.5
CCCC3,JCP,2026-03-20,,0.25
CCCC3,JCP,2025-11-28,2025-12-15,1
CCCC3,JCP,2025-10-10,2025-11-15,100
CCCC3,JCP,2026-11-20,2026-12-15,100
XXXX4,JCP,2026-03-20,,9
AAAA11,JCP,2026-03-20,,9
"""


def test_dividends_are_the_shares_of_today_times_what_was_informed():
    rows = "ACAO,CCCC3,10,20\nFII,AAAA11,1,100\nACAO,CCCC3,30,20\nACAO,DDDD3,1,1\n"
    report = _compute(rows, dividends_csv=DIVIDENDS)
    (stock,) = report.stocks
    # o mes e o do pagamento; de dezembro de 2025 a novembro de 2026, entram tres
    assert (stock.quantity, stock.income_per_unit, stock.income) == (40, 1.75, 70)
    assert (stock.jcp, stock.payments, stock.without_payment_date) == (50, 3, 1)
    assert stock.income_yield == pytest.approx(70 / 800)
    paid = {m.month: m.stock_income for m in report.by_month if m.stock_income}
    assert paid == {date(2025, 12, 1): 40, date(2026, 3, 1): 30}
    assert [y.stock_income for y in report.by_year] == [40, 30]
    # os FIIs continuam a parte, com a renda da CVM
    assert (report.income, report.stock_income) == (12, 70)
    assert report.without_dividends == ["DDDD3"]
    assert report.unused_dividends == ["XXXX4", "AAAA11"]


def test_stocks_alone_also_have_income():
    report = _compute("ACAO,CCCC3,20,1\nACAO,CCCC3,-10,2\n", dividends_csv=DIVIDENDS)
    assert (report.end, report.funds, report.income) == (date(2026, 11, 1), [], 0)
    assert report.stock_income == 17.5 and report.stocks[0].income_yield is None


def test_demo_stocks_pay_invented_dividends_unless_informed():
    report = _compute("ACAO,DEMO3,10,40\n", months=24)
    assert report.demo == ["DEMO3"] and report.stocks[0].payments == 8
    assert 10 * 8 * 0.3 <= report.stock_income <= 10 * 8 * 0.6
    informed = _compute("ACAO,DEMO3,1,40\n", dividends_csv=DIVIDENDS.replace("CCCC3", "DEMO3"))
    assert informed.demo == [] and informed.stock_income == 1.75


def test_portfolios_without_funds_or_value():
    with pytest.raises(ValueError, match="nao tem FIIs, e nenhum provento"):
        _compute("ACAO,AAAA3,1,1\n")
    with pytest.raises(ValueError, match="nao tem FIIs nem acoes"):
        compute_income(Portfolio(positions=[]), None, END)
    report = _compute("FII,AAAA11,1,10\nFII,AAAA11,-1,10\n")
    assert (report.income, report.income_yield, report.funds[0].income_yield) == (0, None, None)


def test_endpoint():
    app.dependency_overrides[get_fund_income_provider] = FakeFunds
    client = TestClient(app)
    try:
        payload = {"csv": HEADER + "FII,AAAA11,10,100\n", "months": "6"}
        body = client.post("/portfolio/income", json=payload).json()
        assert (body["months"], body["income"], len(body["by_month"])) == (6, 60, 6)
        assert client.post("/portfolio/income", json=payload | {"months": 0}).status_code == 422
        stock = {"csv": HEADER + "ACAO,CCCC3,10,1\n", "months": "120"}
        body = client.post("/portfolio/income", json=stock | {"dividends_csv": DIVIDENDS}).json()
        assert body["stocks"][0]["ticker"] == "CCCC3" and body["stock_income"] > 0
        bad = client.post("/portfolio/income", json=stock | {"dividends_csv": "x\n1\n"})
        assert bad.status_code == 422 and "CSV de proventos" in bad.json()["detail"]
    finally:
        app.dependency_overrides.clear()
