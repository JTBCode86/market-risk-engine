"""Quanto a carteira de hoje teria rendido com aportes mensais, contra o mesmo dinheiro na Selic.

So acoes e FIIs entram: opcoes e credito nao tem historico de precos. No fechamento do primeiro
pregao de cada mes entra o aporte e a carteira volta aos pesos de hoje; no resto do mes, os pesos
andam com os precos. Custos e impostos ficam de fora.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from market_risk_engine.market_data import PriceRouter
from market_risk_engine.market_history import STOCK_TYPES, MarketSources
from market_risk_engine.portfolio import Portfolio
from market_risk_engine.returns import clean_prices

# feriados e fins de semana no comeco do periodo nao contam como falta de historico
START_TOLERANCE = pd.Timedelta(days=10)


@dataclass(frozen=True)
class AppliedProxy:
    ticker: str
    proxy: str
    until: date
    """Primeiro preco do proprio ativo: antes dele, valem as variacoes do substituto."""


@dataclass(frozen=True)
class Drawdown:
    """A maior queda desde um pico, sem o efeito dos aportes."""

    pct: float
    peak: date
    trough: date
    recovered: date | None
    """Primeiro dia de volta ao pico; vazio se ainda nao voltou."""


@dataclass(frozen=True)
class WealthDay:
    day: date
    value: float
    invested: float
    """Valor inicial mais os aportes feitos ate o dia."""
    selic: float
    """O mesmo dinheiro, nas mesmas datas, rendendo a Selic."""
    drawdown: float
    """Distancia do ultimo pico, como fracao: -0.1 e 10% abaixo."""


@dataclass(frozen=True)
class WealthReport:
    start: date
    end: date
    initial: float
    monthly: float
    contributions: int
    invested: float
    final: float
    selic_final: float
    total_return: float
    """Rendimento da carteira no periodo, sem o efeito dos aportes."""
    selic_return: float
    max_drawdown: Drawdown | None
    """Vazio se a carteira nunca caiu."""
    weights: dict[str, float]
    excluded: list[str]
    """Posicoes que ficaram de fora do calculo."""
    proxies: list[AppliedProxy]
    without_income: list[str]
    """Ativos com precos sem ajuste: os proventos deles nao entram no resultado."""
    daily: list[WealthDay]


def compute_wealth(
    portfolio: Portfolio,
    sources: MarketSources,
    end: date,
    *,
    months: int = 12,
    monthly: float = 0.0,
    initial: float | None = None,
    proxies: str | None = None,
    csv_adjusted: bool | None = None,
) -> WealthReport:
    """`initial` vazio usa o valor atual das acoes e FIIs; `proxies` e como `NOVO3=ANTIGO3`."""
    amounts = _amounts(portfolio)
    substitutes = parse_proxies(proxies, set(amounts.index))
    names = list(dict.fromkeys([*amounts.index, *substitutes.values()]))
    unadjusted = _unadjusted(sources, names, csv_adjusted)

    start = pd.Timestamp(end) - pd.DateOffset(months=months)
    raw = sources.prices.get_prices(names, start.date(), end).sort_index()
    raw = raw.where(raw > 0)
    prices, applied = _fill_start(raw, list(amounts.index), substitutes, start)
    prices = clean_prices(prices, min_obs=2).dropna(how="any")

    weights = amounts / amounts.sum()
    days = prices.index
    month = days.to_period("M")
    # o primeiro pregao de cada mes, menos o do inicio, que ja recebe o valor inicial
    new_month = np.r_[False, month[1:] != month[:-1]]
    index = _rebalanced_index(prices.to_numpy(), weights.to_numpy(), new_month)
    selic = np.array(sources.indexes.selic_levels([d.date() for d in days]))
    selic = selic / selic[0]

    first = float(amounts.sum()) if initial is None else initial
    flows = np.where(new_month, monthly, 0.0)
    flows[0] = first
    # cada aporte rende o que o indice subiu desde a data dele
    value, saved = (level * np.cumsum(flows / level) for level in (index, selic))
    invested = np.cumsum(flows)
    drawdown = index / np.maximum.accumulate(index) - 1
    used = {*amounts.index, *(p.proxy for p in applied)}
    return WealthReport(
        start=days[0].date(),
        end=days[-1].date(),
        initial=first,
        monthly=monthly,
        contributions=int(new_month.sum()) if monthly else 0,
        invested=float(invested[-1]),
        final=float(value[-1]),
        selic_final=float(saved[-1]),
        total_return=float(index[-1] - 1),
        selic_return=float(selic[-1] - 1),
        max_drawdown=_max_drawdown(index, drawdown, days),
        weights={str(t): float(w) for t, w in weights.items()},
        excluded=[p.ticker for p in portfolio.positions if p.asset_type not in STOCK_TYPES],
        proxies=applied,
        without_income=[name for name in unadjusted if name in used],
        daily=[
            WealthDay(d.date(), float(v), float(i), float(s), float(q))
            for d, v, i, s, q in zip(days, value, invested, saved, drawdown, strict=True)
        ],
    )


def parse_proxies(text: str | None, tickers: set[str]) -> dict[str, str]:
    """Le `NOVO3=ANTIGO3, OUTRO11=FUNDO11`: o ativo e quem o substitui antes do primeiro preco."""
    pairs: dict[str, str] = {}
    for item in filter(None, (part.strip() for part in (text or "").split(","))):
        ticker, _, proxy = (part.strip() for part in item.partition("="))
        if not ticker or not proxy or ticker == proxy:
            raise ValueError(
                f"substituto invalido: {item}; use NOVO3=ANTIGO3, separados por virgula"
            )
        if ticker not in tickers:
            raise ValueError(f"substituto de {ticker}: a carteira nao tem essa acao ou FII")
        if ticker in pairs:
            raise ValueError(f"substituto de {ticker}: informe so um")
        pairs[ticker] = proxy
    return pairs


def _amounts(portfolio: Portfolio) -> pd.Series:
    """Valor atual de cada acao e FII, com as posicoes repetidas somadas."""
    amounts: dict[str, float] = {}
    for p in portfolio.positions:
        if p.asset_type in STOCK_TYPES:
            amounts[p.ticker] = amounts.get(p.ticker, 0.0) + p.market_value
    if not amounts:
        raise ValueError("a carteira nao tem acoes nem FIIs, os unicos ativos deste calculo")
    sold = [ticker for ticker, amount in amounts.items() if amount < 0]
    if sold:
        raise ValueError(f"posicao vendida nao entra neste calculo: {', '.join(sold)}")
    held = pd.Series({ticker: value for ticker, value in amounts.items() if value}, dtype=float)
    if held.empty:
        raise ValueError("as acoes e FIIs da carteira valem zero")
    return held


def _unadjusted(sources: MarketSources, names: list[str], csv_adjusted: bool | None) -> list[str]:
    """Os ativos com precos sem proventos: so os do CSV podem ser assim."""
    if not isinstance(sources.prices, PriceRouter):
        return []
    from_csv = [name for name, origin in sources.prices.origins(names).items() if origin == "csv"]
    if from_csv and csv_adjusted is None:
        raise ValueError(
            "informe em csv_adjusted se os precos enviados ja sao ajustados por proventos"
        )
    return [] if csv_adjusted else from_csv


def _fill_start(
    raw: pd.DataFrame, tickers: list[str], substitutes: dict[str, str], start: pd.Timestamp
) -> tuple[pd.DataFrame, list[AppliedProxy]]:
    """Completa o comeco de quem ainda nao tinha preco com as variacoes do substituto."""
    prices, applied, problems = raw[tickers].copy(), [], []
    latest = start + START_TOLERANCE
    for ticker in tickers:
        first = raw[ticker].first_valid_index()
        if first is None:
            raise ValueError(f"tickers sem precos: {ticker}")
        if first <= latest:
            continue
        proxy = substitutes.get(ticker)
        if proxy is None:
            problems.append(f"{ticker} (desde {first:%d/%m/%Y})")
            continue
        path = raw[proxy].ffill()
        begin = path.first_valid_index()
        if begin is None or begin > latest:
            raise ValueError(f"o substituto {proxy} tambem nao tem precos desde {start:%d/%m/%Y}")
        # no primeiro preco do ativo, os dois valem o mesmo: a emenda nao cria retorno
        before = raw.index < first
        prices.loc[before, ticker] = raw.loc[before, proxy] * (raw[ticker][first] / path[first])
        applied.append(AppliedProxy(ticker, proxy, first.date()))
    if problems:
        raise ValueError(
            f"sem precos desde {start:%d/%m/%Y}: {', '.join(problems)}; escolha um periodo menor "
            "ou indique um substituto, como NOVO3=ANTIGO3"
        )
    return prices, applied


def _rebalanced_index(prices: np.ndarray, weights: np.ndarray, rebalance: np.ndarray) -> np.ndarray:
    """Quanto vale R$ 1 aplicado no primeiro dia, voltando aos pesos nos dias marcados."""
    index = np.ones(len(prices))
    starts = np.r_[0, np.flatnonzero(rebalance)]
    ends = np.r_[starts[1:], len(prices) - 1]
    for begin, stop in zip(starts, ends, strict=True):
        # o dia do rebalanceamento ainda rende com as quantidades antigas
        growth = prices[begin : stop + 1] / prices[begin]
        index[begin : stop + 1] = index[begin] * (growth @ weights)
    return index


def _max_drawdown(
    index: np.ndarray, drawdown: np.ndarray, days: pd.DatetimeIndex
) -> Drawdown | None:
    trough = int(np.argmin(drawdown))
    if drawdown[trough] >= 0:
        return None
    peak = int(np.argmax(index[: trough + 1]))
    back = np.flatnonzero(index[trough:] >= index[peak])
    return Drawdown(
        pct=float(drawdown[trough]),
        peak=days[peak].date(),
        trough=days[trough].date(),
        recovered=days[trough + int(back[0])].date() if len(back) else None,
    )
