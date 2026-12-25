"""VaR marginal e componente: quanto cada posicao acrescenta ao risco da carteira.

O componente e a perda esperada da posicao quando a carteira perde exatamente o VaR; a soma dos
componentes e o proprio VaR. O marginal e o componente dividido pela exposicao.

So ha versoes parametrica e Monte Carlo: no historico, a cauda de um ano tem poucos dias para
estimar isso posicao a posicao.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd
from scipy.stats import norm

from market_risk_engine.credit_var import MarkedHolding, spread_by_paper
from market_risk_engine.portfolio import AssetType, Portfolio
from market_risk_engine.portfolio_var import (
    Method,
    covariance_matrix,
    exposure_key,
    exposures,
    portfolio_historical_var,
)

# abaixo disso, em fracao da exposicao, a carteira esta protegida e so ha ruido numerico
_NO_RISK = 1e-9
# cenarios usados em torno do VaR, em fracao da cauda: mais dao vies, menos dao ruido
_WINDOW = 0.5


@dataclass(frozen=True)
class ContributionItem:
    ticker: str
    asset_class: AssetType
    maturity: date | None
    exposure: float
    """Em R$, com sinal negativo nas posicoes vendidas."""
    method: Method
    confidence: float
    horizon_days: int
    marginal: float
    """Aumento do VaR, em R$, para cada R$ 1 a mais (comprado) nesta posicao."""
    component: float
    """Parte do VaR que vem da posicao, em R$; negativa se ela protege a carteira."""
    share: float
    """`component` sobre o VaR total."""


def contributions(
    portfolio: Portfolio,
    changes: Mapping[Method, Mapping[int, pd.DataFrame]],
    credit: Sequence[MarkedHolding],
    confidences: Iterable[float],
) -> list[ContributionItem]:
    """Marginal e componente de cada posicao; posicoes iguais entram somadas.

    `changes` traz as mesmas variacoes usadas no VaR da carteira.
    """
    exposure = exposures(portfolio)
    first = {exposure_key(p): p for p in reversed(portfolio.positions)}
    items = []
    for method, by_horizon in changes.items():
        if method == "historical":
            continue
        for confidence in confidences:
            for horizon, returns in by_horizon.items():
                returns = returns[list(exposure.index)]
                if method == "parametric":
                    marginal = _normal_marginal(exposure, returns, confidence)
                else:
                    daily = portfolio_historical_var(portfolio, returns, confidence).amount
                    marginal = _tail_marginal(exposure, returns, confidence, daily)
                marginal = marginal * math.sqrt(horizon)
                component = marginal * exposure
                for key, spread in spread_by_paper(credit, confidence, horizon).items():
                    component[key] += spread
                    if exposure[key]:
                        marginal[key] += spread / exposure[key]
                total = float(component.sum())
                items += [
                    ContributionItem(
                        ticker=first[key].ticker,
                        asset_class=first[key].asset_type,
                        maturity=first[key].maturity,
                        exposure=float(exposure[key]),
                        method=method,
                        confidence=confidence,
                        horizon_days=horizon,
                        marginal=float(marginal[key]),
                        component=float(component[key]),
                        share=float(component[key]) / total if total else 0.0,
                    )
                    for key in exposure.index
                ]
    return items


def _normal_marginal(exposure: pd.Series, returns: pd.DataFrame, confidence: float) -> pd.Series:
    """Derivada do VaR parametrico: z * Cov * e / desvio-padrao da carteira."""
    covariance = covariance_matrix(returns)
    slope = covariance @ exposure
    deviation = math.sqrt(max(float(exposure @ slope), 0.0))
    if deviation <= _NO_RISK * exposure.abs().sum():
        return slope * 0.0
    return slope * (float(norm.ppf(confidence)) / deviation)


def _tail_marginal(
    exposure: pd.Series, returns: pd.DataFrame, confidence: float, value_at_risk: float
) -> pd.Series:
    """Perda media de cada R$ 1 nos cenarios em que a carteira perde perto do VaR.

    Uma reta ajustada aos cenarios em volta do VaR da o valor exatamente nele; por isso os
    componentes somam o VaR, sem ajuste posterior.
    """
    unit_losses = -returns.to_numpy()
    losses = unit_losses @ exposure.to_numpy()
    if value_at_risk <= _NO_RISK * exposure.abs().sum():
        return exposure * 0.0
    reach = _WINDOW * (1 - confidence)
    low, high = np.quantile(losses, [confidence - reach, confidence + reach])
    near = (losses >= low) & (losses <= high)
    deviation = losses[near] - losses[near].mean()
    units = unit_losses[near]
    slope = deviation @ units / (deviation @ deviation)
    marginal = units.mean(axis=0) + slope * (value_at_risk - losses[near].mean())
    return pd.Series(marginal, index=exposure.index)
