"""Backtesting do VaR de 1 dia: quantas vezes a perda passou do limite calculado na vespera.

A carteira de hoje e aplicada aos dias passados. Em cada dia, o VaR usa so os dias anteriores
(uma janela movel), e a perda do dia e comparada com ele. O teste de Kupiec diz se a quantidade de
excecoes e compativel com a confianca prometida.

O spread de credito fica de fora: nao ha historico diario dele para comparar. O Monte Carlo
tambem, porque exigiria uma simulacao completa por dia.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy.stats import chi2, norm

from market_risk_engine.market_history import DailyPnl, MarketSources, load_history
from market_risk_engine.portfolio import Portfolio
from market_risk_engine.portfolio_var import exposures

CONFIDENCES = (0.95, 0.99)
# dois anos: um para a primeira janela e outro para os testes, com folga para feriados
LOOKBACK_DAYS = 750
WINDOW = 250
# o VaR historico de 99% precisa de 100 dias; o teste, de outros tantos
MIN_WINDOW = 100
SIGNIFICANCE = 0.05

Assessment = Literal["compatible", "underestimates_risk", "overestimates_risk"]


@dataclass(frozen=True)
class KupiecResult:
    statistic: float
    p_value: float
    """Chance de um desvio ao menos deste tamanho se o VaR estiver correto."""
    assessment: Assessment
    """`compatible` se `p_value` >= 5%; senao, diz para que lado o VaR erra."""


@dataclass(frozen=True)
class BacktestItem:
    method: Literal["historical", "parametric"]
    confidence: float
    exceptions: int
    expected: float
    kupiec: KupiecResult
    var: list[float]
    """VaR calculado na vespera de cada dia de `daily`, na mesma ordem."""


@dataclass(frozen=True)
class BacktestException:
    day: date
    method: Literal["historical", "parametric"]
    confidence: float
    loss: float
    var: float


@dataclass(frozen=True)
class BacktestReport:
    start: date
    end: date
    observations: int
    """Dias testados."""
    window: int
    """Dias usados em cada VaR: 250 ou, com menos de dois anos de dados, metade do que houver."""
    results: list[BacktestItem]
    exceptions: list[BacktestException]
    daily: list[DailyPnl]
    """O resultado de cada dia testado."""


def compute_backtest(portfolio: Portfolio, sources: MarketSources, end: date) -> BacktestReport:
    exposure = exposures(portfolio)
    market = load_history(portfolio, sources, end - timedelta(days=LOOKBACK_DAYS), end)
    keys = list(exposure.index)
    losses = -(market.changes(1)[keys] @ exposure).to_numpy()
    # o parametrico enxerga as opcoes em linha reta, mas e julgado pela perda completa
    linear = -(market.changes(None)[keys] @ exposure).to_numpy()

    total = len(losses)
    if total < 2 * MIN_WINDOW:
        raise ValueError(
            f"historico insuficiente para o backtest: {total} dias (minimo {2 * MIN_WINDOW})"
        )
    window = min(WINDOW, total // 2)
    tested = losses[window:]
    days = market.returns.index[window:]
    # a janela que termina na vespera de cada dia testado
    past = sliding_window_view(losses, window)[:-1]
    past_linear = sliding_window_view(linear, window)[:-1]

    results, exceptions = [], []
    for method in ("historical", "parametric"):
        for confidence in CONFIDENCES:
            if method == "historical":
                limits = np.quantile(past, confidence, axis=1)
            else:
                limits = norm.ppf(confidence) * past_linear.std(axis=1, ddof=1)
            limits = np.maximum(limits, 0.0)
            broken = np.flatnonzero(tested > limits)
            results.append(
                BacktestItem(
                    method=method,
                    confidence=confidence,
                    exceptions=len(broken),
                    expected=len(tested) * (1 - confidence),
                    kupiec=kupiec_test(len(tested), len(broken), confidence),
                    var=limits.tolist(),
                )
            )
            exceptions += [
                BacktestException(
                    days[i].date(), method, confidence, float(tested[i]), float(limits[i])
                )
                for i in broken
            ]
    return BacktestReport(
        start=days[0].date(),
        end=days[-1].date(),
        observations=len(tested),
        window=window,
        results=results,
        exceptions=exceptions,
        daily=[DailyPnl(d.date(), -loss) for d, loss in zip(days, tested.tolist(), strict=True)],
    )


def kupiec_test(observations: int, exceptions: int, confidence: float) -> KupiecResult:
    """Razao de verossimilhanca de Kupiec (1995) para a proporcao de excecoes."""
    if not 0 <= exceptions <= observations or observations == 0:
        raise ValueError(f"excecoes invalidas: {exceptions} em {observations} dias")
    promised = 1 - confidence
    observed = exceptions / observations
    gap = _log_likelihood(observations, exceptions, observed) - _log_likelihood(
        observations, exceptions, promised
    )
    # o arredondamento pode deixar a estatistica levemente negativa
    statistic = max(2 * gap, 0.0)
    p_value = float(chi2.sf(statistic, df=1))
    if p_value >= SIGNIFICANCE:
        assessment: Assessment = "compatible"
    else:
        assessment = "underestimates_risk" if observed > promised else "overestimates_risk"
    return KupiecResult(statistic, p_value, assessment)


def _log_likelihood(observations: int, exceptions: int, probability: float) -> float:
    # 0 * log(0) = 0: sem excecoes, ou so com excecoes
    hits = exceptions * math.log(probability) if exceptions else 0.0
    quiet = observations - exceptions
    return hits + (quiet * math.log1p(-probability) if quiet else 0.0)
