"""Quanto os FIIs da carteira pagaram: as cotas de hoje vezes o que cada uma pagou por mes.

A amortizacao fica separada, porque e devolucao do dinheiro investido, e nao renda.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass
from datetime import date

import numpy as np

from market_risk_engine.fund_income import FundIncome, MonthIncome, Problem, shift_month
from market_risk_engine.market_data import is_demo
from market_risk_engine.market_history import MarketSources
from market_risk_engine.portfolio import AssetType, Portfolio

# o informe de um mes sai ate o meio do seguinte, e alguns fundos atrasam
_MAX_DELAY = 2


@dataclass(frozen=True)
class MonthTotal:
    month: date
    income: float
    amortization: float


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
    """FIIs ficticios, com renda inventada."""
    excluded: list[str]


def compute_income(
    portfolio: Portfolio, sources: MarketSources, end: date, *, months: int = 12
) -> IncomeReport:
    quantity: dict[str, float] = {}
    value: dict[str, float] = {}
    for p in portfolio.positions:
        if p.asset_type is AssetType.FII:
            quantity[p.ticker] = quantity.get(p.ticker, 0.0) + p.quantity
            value[p.ticker] = value.get(p.ticker, 0.0) + p.market_value
    if not quantity:
        raise ValueError("a carteira nao tem FIIs, os unicos ativos deste calculo")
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
    totals = {shift_month(first, i): [0.0, 0.0] for i in range(months)}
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
        demo=demo,
        excluded=[p.ticker for p in portfolio.positions if p.asset_type is not AssetType.FII],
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
