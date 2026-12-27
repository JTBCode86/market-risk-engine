"""Quanto os FIIs e as acoes da carteira pagaram: a quantidade de hoje vezes o valor de cada um.

Os FIIs vem da CVM, e as acoes, do CSV do usuario (dividends.py). Os dois ficam separados. A
amortizacao tambem fica separada, porque e devolucao do dinheiro investido, e nao renda.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass
from datetime import date

import numpy as np

from market_risk_engine.dividends import Dividend, demo_dividends, parse_dividends
from market_risk_engine.fund_income import FundIncome, MonthIncome, Problem, shift_month
from market_risk_engine.market_data import is_demo
from market_risk_engine.market_history import STOCK_TYPES, MarketSources
from market_risk_engine.portfolio import AssetType, Portfolio

# o informe de um mes sai ate o meio do seguinte, e alguns fundos atrasam
_MAX_DELAY = 2


@dataclass(frozen=True)
class MonthTotal:
    month: date
    income: float
    amortization: float
    stock_income: float


@dataclass(frozen=True)
class FundTotal:
    ticker: str
    name: str
    quantity: float
    market_value: float
    income: float
    amortization: float
    income_per_unit: float
    income_yield: float | None
    """Renda do periodo sobre o valor atual; vazio se o valor for zero."""
    paid_months: int
    """Meses com algum rendimento."""


@dataclass(frozen=True)
class StockTotal:
    ticker: str
    quantity: float
    market_value: float
    income: float
    """Dividendos e JCP, antes do imposto."""
    jcp: float
    """Quanto da renda e JCP, que tem imposto retido na fonte."""
    income_per_unit: float
    income_yield: float | None
    payments: int
    without_payment_date: int
    """Pagamentos que contaram no mes da data com, por falta da data do pagamento."""


@dataclass(frozen=True)
class Discarded:
    ticker: str
    month: date
    reason: Problem


@dataclass(frozen=True)
class IncomeReport:
    start: date
    end: date
    """Primeiro dia do primeiro e do ultimo mes."""
    months: int
    income: float
    """So dos FIIs."""
    amortization: float
    market_value: float
    """Valor atual dos FIIs com dados."""
    income_yield: float | None
    by_month: list[MonthTotal]
    by_year: list[MonthTotal]
    """`month` e janeiro de cada ano; o primeiro e o ultimo podem estar incompletos."""
    funds: list[FundTotal]
    discarded: list[Discarded]
    """Meses fora da soma: o informe falta ou tem um valor que nao faz sentido."""
    not_found: list[str]
    demo: list[str]
    """FIIs e acoes ficticios, com renda inventada."""
    excluded: list[str]
    stock_income: float
    stocks: list[StockTotal]
    without_dividends: list[str]
    """Acoes da carteira sem nenhuma linha no CSV de proventos."""
    unused_dividends: list[str]
    """Tickers do CSV de proventos que nao sao acoes da carteira."""


def compute_income(
    portfolio: Portfolio,
    sources: MarketSources,
    end: date,
    *,
    months: int = 12,
    dividends_csv: str | None = None,
) -> IncomeReport:
    quantity, value = _held(portfolio, AssetType.FII)
    stock_quantity, stock_value = _held(portfolio, AssetType.ACAO)
    informed: dict[str, list[Dividend]] = {}
    for item in parse_dividends(dividends_csv) if dividends_csv else []:
        informed.setdefault(item.ticker, []).append(item)
    # o CSV vale mais que os valores ficticios, como nos precos
    demo_stocks = [t for t in stock_quantity if t not in informed and is_demo(t)]
    paying = [t for t in stock_quantity if t in informed or t in demo_stocks]
    if not quantity and not paying:
        raise ValueError(
            "a carteira nao tem FIIs, e nenhum provento das acoes dela foi informado"
            if stock_quantity
            else "a carteira nao tem FIIs nem acoes, os unicos ativos deste calculo"
        )
    demo = [t for t in quantity if is_demo(t)]
    real = [t for t in quantity if t not in demo]

    last = shift_month(end, -1)
    earliest = shift_month(last, 1 - months - _MAX_DELAY)
    histories = sources.fund_income.get_income(real, earliest, last)
    delay = _delay(histories)
    last = shift_month(last, -delay)
    first = shift_month(last, 1 - months)
    kept = {
        ticker: FundIncome(fund.name, [m for m in fund.months if first <= m.month <= last])
        for ticker, fund in histories.items()
    } | {ticker: _demo_income(ticker, first, last) for ticker in demo}

    funds, discarded = [], []
    totals = {shift_month(first, i): [0.0, 0.0, 0.0] for i in range(months)}
    # na ordem da carteira
    for ticker in [t for t in quantity if t in kept]:
        held, paid = quantity[ticker], kept[ticker].months
        for m in paid:
            totals[m.month][0] += held * m.income
            totals[m.month][1] += held * m.amortization
            if m.problem:
                discarded.append(Discarded(ticker, m.month, m.problem))
        per_unit = sum(m.income for m in paid)
        funds.append(
            FundTotal(
                ticker=ticker,
                name=kept[ticker].name,
                quantity=held,
                market_value=value[ticker],
                income=held * per_unit,
                amortization=held * sum(m.amortization for m in paid),
                income_per_unit=per_unit,
                income_yield=_ratio(held * per_unit, value[ticker]),
                paid_months=sum(m.income > 0 for m in paid),
            )
        )
    stocks = []
    for ticker in paying:
        listed = informed.get(ticker) or demo_dividends(ticker, first, last)
        received = [item for item in listed if first <= item.month <= last]
        for item in received:
            totals[item.month][2] += stock_quantity[ticker] * item.amount
        stocks.append(
            _stock_total(ticker, stock_quantity[ticker], stock_value[ticker], received)
        )
    by_month = [MonthTotal(month, *paid) for month, paid in totals.items()]
    income, held_value = sum(f.income for f in funds), sum(f.market_value for f in funds)
    return IncomeReport(
        start=first,
        end=last,
        months=months,
        income=income,
        amortization=sum(f.amortization for f in funds),
        market_value=held_value,
        income_yield=_ratio(income, held_value),
        by_month=by_month,
        by_year=_by_year(by_month),
        funds=funds,
        discarded=discarded,
        not_found=[t for t in real if t not in histories],
        demo=demo + demo_stocks,
        excluded=[p.ticker for p in portfolio.positions if p.asset_type not in STOCK_TYPES],
        stock_income=sum(s.income for s in stocks),
        stocks=stocks,
        without_dividends=[t for t in stock_quantity if t not in paying],
        unused_dividends=[t for t in informed if t not in stock_quantity],
    )


def _held(portfolio: Portfolio, kind: AssetType) -> tuple[dict[str, float], dict[str, float]]:
    """Quantidade e valor de cada ticker, com as posicoes repetidas somadas."""
    quantity: dict[str, float] = {}
    value: dict[str, float] = {}
    for p in portfolio.positions:
        if p.asset_type is kind:
            quantity[p.ticker] = quantity.get(p.ticker, 0.0) + p.quantity
            value[p.ticker] = value.get(p.ticker, 0.0) + p.market_value
    return quantity, value


def _stock_total(
    ticker: str, held: float, value: float, received: list[Dividend]
) -> StockTotal:
    per_unit = sum(item.amount for item in received)
    return StockTotal(
        ticker=ticker,
        quantity=held,
        market_value=value,
        income=held * per_unit,
        jcp=held * sum(item.amount for item in received if item.kind == "JCP"),
        income_per_unit=per_unit,
        income_yield=_ratio(held * per_unit, value),
        payments=len(received),
        without_payment_date=sum(item.payment_date is None for item in received),
    )


def _delay(histories: dict[str, FundIncome]) -> int:
    """Quantos meses voltar para que todos os fundos ja tenham publicado; zero se nao adiantar."""
    for back in range(_MAX_DELAY + 1):
        if all(fund.months[-1 - back].problem != "missing" for fund in histories.values()):
            return back
    return 0


def _by_year(months: list[MonthTotal]) -> list[MonthTotal]:
    years: dict[int, list[MonthTotal]] = {}
    for item in months:
        years.setdefault(item.month.year, []).append(item)
    return [
        MonthTotal(
            date(year, 1, 1),
            sum(m.income for m in items),
            sum(m.amortization for m in items),
            sum(m.stock_income for m in items),
        )
        for year, items in years.items()
    ]


def _demo_income(ticker: str, first: date, last: date) -> FundIncome:
    """Renda ficticia, perto de R$ 0,80 por cota; o valor de cada mes e sempre o mesmo."""
    months, month = [], first
    while month <= last:
        rng = np.random.default_rng([zlib.crc32(ticker.encode()), month.year, month.month])
        # uma devolucao por ano, para mostrar a separacao
        returned = 0.5 if month.month == 6 else 0.0
        months.append(MonthIncome(month, round(float(rng.uniform(0.7, 0.9)), 2), returned))
        month = shift_month(month, 1)
    return FundIncome("Fundo fictício", months)


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole else None
