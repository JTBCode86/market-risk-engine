"""Stress tests: quanto a carteira ganharia ou perderia em situacoes extremas.

Sao tres fontes: cenarios padrao, cenarios do usuario e os piores dias do ultimo ano. Cada cenario
aplica todos os choques de uma vez, na data de hoje, e recalcula titulos, credito e opcoes. Nao ha
probabilidade associada: o resultado complementa o VaR.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import date, timedelta
from io import StringIO

import numpy as np
import pandas as pd

from market_risk_engine.curve_data import CurveSet
from market_risk_engine.market_history import (
    MarketHistory,
    MarketSources,
    load_history,
    option_rate,
)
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
class StressItem:
    scenario: StressScenario
    pnl: float
    """Resultado em R$; negativo e perda."""
    pct: float
    """Sobre a exposicao bruta."""
    by_class: list[ClassPnl]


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


def compute_stress(
    portfolio: Portfolio, sources: MarketSources, end: date, scenarios_csv: str | None = None
) -> StressReport:
    # valida os cenarios antes de baixar qualquer dado
    scenarios = STANDARD_SCENARIOS + (parse_scenarios(scenarios_csv) if scenarios_csv else ())
    gross = float(exposures(portfolio).abs().sum())
    market = load_history(portfolio, sources, end - timedelta(days=LOOKBACK_DAYS), end)

    items = []
    for scenario in scenarios:
        by_class = _by_class(portfolio, scenario_changes(portfolio, market, scenario))
        pnl = sum(c.pnl for c in by_class)
        items.append(StressItem(scenario, pnl, pnl / gross, by_class))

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
    )


def scenario_changes(
    portfolio: Portfolio, market: MarketHistory, scenario: StressScenario
) -> dict[str, float]:
    """Variacao relativa de cada posicao (chave `exposure_key`) no cenario."""
    funds = {p.ticker for p in portfolio.positions if p.asset_type is AssetType.FII}
    changes = {
        exposure_key(p): scenario.funds if p.asset_type is AssetType.FII else scenario.stocks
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
        spot = scenario.funds if held.item.underlying in funds else scenario.stocks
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
