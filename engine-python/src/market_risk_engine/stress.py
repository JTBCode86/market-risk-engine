"""Stress tests: quanto a carteira ganharia ou perderia em situacoes extremas.

Sao tres fontes: cenarios padrao, cenarios do usuario e os piores dias do ultimo ano. Cada cenario
aplica todos os choques de uma vez, na data de hoje, e recalcula titulos, credito e opcoes. Nao ha
probabilidade associada: o resultado complementa o VaR.

O choque de acoes vale igual para todas e, em um segundo resultado, multiplicado pelo beta de cada
uma: quanto ela acompanhou o mercado no ultimo ano.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import date, timedelta
from io import StringIO
from typing import Literal

import numpy as np
import pandas as pd

from market_risk_engine.curve_data import CurveSet
from market_risk_engine.market_data import DemoPriceProvider, PriceRouter
from market_risk_engine.market_history import (
    MIN_PRICES,
    MarketHistory,
    MarketSources,
    load_history,
    option_rate,
)
from market_risk_engine.market_index import MarketIndexUnavailable
from market_risk_engine.option_var import full_change
from market_risk_engine.portfolio import AssetType, Portfolio
from market_risk_engine.portfolio_var import exposure_key, exposures

LOOKBACK_DAYS = 365
WORST_DAYS = 5
MAX_SCENARIOS = 20


@dataclass(frozen=True)
class StressScenario:
    """Choques em decimal: -0.30 e uma queda de 30%; 0.02 em juros, 2 pontos percentuais."""

    name: str
    stocks: float = 0.0
    funds: float = 0.0
    nominal_rates: float = 0.0
    """Somado as curvas prefixada e DI, em todos os prazos."""
    real_rates: float = 0.0
    """Somado a curva de juro real (IPCA+)."""
    spread: float = 0.0
    """Somado ao spread de debentures, CRI e CRA."""
    volatility: float = 0.0
    """Proporcional: 0.5 leva uma volatilidade de 30% a 45%."""


# o que cada choque aceita; os limites pegam, por exemplo, 2 digitado no lugar de 0.02
_LIMITS = {
    "stocks": (-1.0, 1.0),
    "funds": (-1.0, 1.0),
    "nominal_rates": (-0.2, 0.2),
    "real_rates": (-0.2, 0.2),
    "spread": (-0.2, 0.2),
    "volatility": (-0.9, 3.0),
}

# Os juros seguem as maiores variacoes em 21 dias uteis dos titulos do Tesouro desde 2005: cerca de
# 2,6 pontos nos prefixados de 2 anos e 2 pontos nos IPCA+ de 5 anos. Os demais choques sao
# hipoteses deste projeto, sem base estatistica.
STANDARD_SCENARIOS = (
    StressScenario("market_crisis", -0.30, -0.15, 0.025, 0.02, 0.02, 0.5),
    StressScenario("rates_up", -0.10, -0.10, 0.03, 0.02, 0.005, 0.2),
    StressScenario("credit_crisis", -0.10, -0.10, 0.01, 0.01, 0.04, 0.25),
    # para carteiras vendidas, que perdem quando o mercado sobe
    StressScenario("rally", 0.20, 0.10, -0.025, -0.015, -0.005, -0.25),
)


@dataclass(frozen=True)
class ClassPnl:
    asset_class: AssetType
    pnl: float


@dataclass(frozen=True)
class StockBeta:
    """Quanto a acao se move, em media, quando o mercado se move 1%."""

    ticker: str
    beta: float
    correlation: float
    """Perto de zero, a acao quase nao segue o mercado, e o beta diz pouco."""
    market: Literal["funds", "demo"]
    """Fundos que copiam o Ibovespa (CVM) ou, nos tickers DEMO, um mercado ficticio."""
    start: date
    end: date


@dataclass(frozen=True)
class BetaPnl:
    """O cenario com o choque de acoes multiplicado pelo beta de cada uma."""

    pnl: float
    pct: float
    by_class: list[ClassPnl]


@dataclass(frozen=True)
class StressItem:
    scenario: StressScenario
    pnl: float
    """Resultado em R$; negativo e perda."""
    pct: float
    """Sobre a exposicao bruta."""
    by_class: list[ClassPnl]
    with_beta: BetaPnl | None
    """Vazio quando nao ha betas."""


@dataclass(frozen=True)
class WorstDay:
    day: date
    pnl: float
    """Resultado da carteira de hoje com as variacoes daquele dia, sem o spread de credito."""
    pct: float
    by_class: list[ClassPnl]


@dataclass(frozen=True)
class StressReport:
    market_value: float
    gross_exposure: float
    start: date
    end: date
    scenarios: list[StressItem]
    worst_days: list[WorstDay]
    """Do pior para o melhor; so dias de perda."""
    betas: list[StockBeta]
    """Das acoes da carteira e das que servem de base para opcoes."""
    beta_problem: str | None
    """Por que o resultado com beta nao saiu; vazio tambem se a carteira nao tem acoes."""


def compute_stress(
    portfolio: Portfolio, sources: MarketSources, end: date, scenarios_csv: str | None = None
) -> StressReport:
    # valida os cenarios antes de baixar qualquer dado
    scenarios = STANDARD_SCENARIOS + (parse_scenarios(scenarios_csv) if scenarios_csv else ())
    gross = float(exposures(portfolio).abs().sum())
    market = load_history(portfolio, sources, end - timedelta(days=LOOKBACK_DAYS), end)

    betas, problem = [], None
    try:
        betas = _stock_betas(portfolio, sources, market)
    except (MarketIndexUnavailable, ValueError) as exc:
        # o resultado sem beta nao depende do indice
        problem = str(exc)
    factors = {b.ticker: b.beta for b in betas}

    items = []
    for scenario in scenarios:
        by_class = _by_class(portfolio, scenario_changes(portfolio, market, scenario))
        pnl = sum(c.pnl for c in by_class)
        with_beta = None
        if factors:
            changes = scenario_changes(portfolio, market, scenario, factors)
            beta_class = _by_class(portfolio, changes)
            beta_pnl = sum(c.pnl for c in beta_class)
            with_beta = BetaPnl(beta_pnl, beta_pnl / gross, beta_class)
        items.append(StressItem(scenario, pnl, pnl / gross, by_class, with_beta))

    worst = []
    changes = market.changes(1)
    totals = sum(p.market_value * changes[exposure_key(p)] for p in portfolio.positions)
    for day, pnl in totals.nsmallest(WORST_DAYS).items():
        if pnl < 0:
            by_class = _by_class(portfolio, changes.loc[day])
            worst.append(WorstDay(day.date(), float(pnl), float(pnl) / gross, by_class))
    return StressReport(
        market_value=portfolio.market_value,
        gross_exposure=gross,
        start=changes.index[0].date(),
        end=changes.index[-1].date(),
        scenarios=items,
        worst_days=worst,
        betas=betas,
        beta_problem=problem,
    )


def _stock_betas(
    portfolio: Portfolio, sources: MarketSources, market: MarketHistory
) -> list[StockBeta]:
    funds = _funds(portfolio)
    tickers = [t for t in market.prices.columns if t not in funds]
    if not tickers:
        return []
    first, last = market.prices.index[0].date(), market.prices.index[-1].date()
    origins = sources.prices.origins(tickers) if isinstance(sources.prices, PriceRouter) else {}
    # ticker DEMO com precos no CSV do usuario segue o mercado de verdade
    demo = {t for t in tickers if origins.get(t) == "demo"}
    levels = {}
    if demo:
        levels["demo"] = DemoPriceProvider().market_levels(first, last)
    if len(demo) < len(tickers):
        levels["funds"] = sources.market_index.get_levels(first, last)
    return [
        _stock_beta(ticker, market.prices[ticker], name, levels[name])
        for ticker in tickers
        for name in ["demo" if ticker in demo else "funds"]
    ]


def _stock_beta(ticker: str, prices: pd.Series, name: str, levels: pd.Series) -> StockBeta:
    # nas datas comuns, para que cada variacao cubra o mesmo periodo nos dois
    both = pd.concat([prices, levels], axis=1, keys=["stock", "market"], join="inner").dropna()
    if len(both) < MIN_PRICES:
        raise ValueError(
            f"sem beta: {ticker} e o indice de mercado tem so {len(both)} datas em comum "
            f"(minimo {MIN_PRICES})"
        )
    returns = both.pct_change().iloc[1:]
    beta = returns["stock"].cov(returns["market"]) / returns["market"].var()
    # preco parado no periodo todo: beta zero, e a correlacao nao existe
    correlation = returns["stock"].corr(returns["market"]) if returns["stock"].std() > 0 else 0.0
    return StockBeta(
        ticker,
        float(beta),
        float(correlation),
        name,
        both.index[0].date(),
        both.index[-1].date(),
    )


def _funds(portfolio: Portfolio) -> set[str]:
    return {p.ticker for p in portfolio.positions if p.asset_type is AssetType.FII}


def scenario_changes(
    portfolio: Portfolio,
    market: MarketHistory,
    scenario: StressScenario,
    betas: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """Variacao relativa de cada posicao (chave `exposure_key`) no cenario.

    Com `betas`, o choque de acoes e multiplicado pelo de cada uma; o de FIIs nao muda.
    """
    funds = _funds(portfolio)

    def spot_change(ticker: str) -> float:
        if ticker in funds:
            return scenario.funds
        # um beta alto nao leva o preco abaixo de zero
        return max(-1.0, scenario.stocks * (betas[ticker] if betas else 1.0))

    changes = {
        exposure_key(p): spot_change(p.ticker)
        for p in portfolio.positions
        if p.asset_type in (AssetType.ACAO, AssetType.FII)
    }
    if market.base is None:
        return changes
    shocked = CurveSet(
        market.base.ref_date,
        di=market.base.di.shifted(scenario.nominal_rates),
        pre=market.base.pre.shifted(scenario.nominal_rates),
        ipca=market.base.ipca.shifted(scenario.real_rates),
    )
    changes |= {key: change(shocked) for key, change in market.rate_changes.items()}
    changes |= {h.key: h.relative_change(shocked, scenario.spread) for h in market.credit}
    for key, held in market.options.items():
        spot = spot_change(held.item.underlying)
        rate = option_rate(held, shocked)
        changes[key] = float(full_change(held, spot, rate, 1 + scenario.volatility))
    return changes


def parse_scenarios(text: str) -> tuple[StressScenario, ...]:
    """Cenarios do usuario: coluna `name` e uma por choque; o que faltar vale zero."""
    try:
        table = pd.read_csv(StringIO(text), dtype=str, skipinitialspace=True, index_col=False)
    except ValueError as exc:
        raise ValueError(f"CSV de cenarios invalido: {exc}") from exc
    allowed = [f.name for f in fields(StressScenario)]
    unknown = [str(c) for c in table.columns if c not in allowed]
    if unknown or "name" not in table.columns:
        problem = f"coluna desconhecida: {', '.join(unknown)}" if unknown else "falta a coluna name"
        raise ValueError(f"CSV de cenarios invalido: {problem}; use {', '.join(allowed)}")
    if not 1 <= len(table) <= MAX_SCENARIOS:
        raise ValueError(f"CSV de cenarios invalido: use de 1 a {MAX_SCENARIOS} cenarios")

    scenarios, names = [], {s.name for s in STANDARD_SCENARIOS}
    for number, row in enumerate(table.to_dict("records"), start=1):
        name = "" if pd.isna(row["name"]) else row["name"].strip()
        if not name:
            raise ValueError(f"cenario {number}: falta o nome")
        if name in names:
            raise ValueError(f"cenario {name}: nome repetido")
        names.add(name)
        shocks = {
            column: _shock(name, column, row[column])
            for column in table.columns
            if column != "name" and not pd.isna(row[column])
        }
        scenarios.append(StressScenario(name, **shocks))
    return tuple(scenarios)


def _shock(name: str, column: str, text: str) -> float:
    low, high = _LIMITS[column]
    try:
        value = float(text)
    except ValueError:
        value = np.nan
    # a negacao tambem rejeita NaN
    if not low <= value <= high:
        raise ValueError(
            f"cenario {name}: {column} = {text} invalido; use um decimal de {low:g} a {high:g} "
            "(0.02 = 2%)"
        )
    return value


def _by_class(portfolio: Portfolio, changes: Mapping[str, float]) -> list[ClassPnl]:
    totals: dict[AssetType, float] = {}
    for p in portfolio.positions:
        pnl = p.market_value * float(changes[exposure_key(p)])
        totals[p.asset_type] = totals.get(p.asset_type, 0.0) + pnl
    return [ClassPnl(c, totals[c]) for c in AssetType if c in totals]
