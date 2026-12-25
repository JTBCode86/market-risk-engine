"""Covariancia e VaR de uma carteira de ativos lineares (acoes e FIIs).

Segue as convencoes de `var.py`. O percentual e calculado sobre a exposicao bruta (soma dos
valores absolutos por ticker), que e igual ao valor de mercado quando so ha posicoes compradas.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.stats import norm

from market_risk_engine.portfolio import AssetType, Portfolio
from market_risk_engine.var import VarResult, historical_var

LINEAR_TYPES = {AssetType.ACAO, AssetType.FII}


def exposures(portfolio: Portfolio) -> pd.Series:
    """Exposicao em R$ por ticker; soma posicoes repetidas e mantem o sinal das vendidas."""
    unsupported = [
        f"{p.ticker} ({p.asset_type.value})"
        for p in portfolio.positions
        if p.asset_type not in LINEAR_TYPES
    ]
    if unsupported:
        raise ValueError(f"VaR disponivel apenas para ACAO e FII: {', '.join(unsupported)}")
    totals: dict[str, float] = {}
    for p in portfolio.positions:
        totals[p.ticker] = totals.get(p.ticker, 0.0) + p.market_value
    result = pd.Series(totals, dtype=float)
    if not result.any():
        raise ValueError("carteira sem exposicao")
    return result


def covariance_matrix(returns: pd.DataFrame) -> pd.DataFrame:
    """Covariancia amostral diaria dos retornos (index e colunas = ticker)."""
    if len(returns) < 2:
        raise ValueError(f"historico insuficiente: {len(returns)} retornos (minimo 2)")
    if not np.isfinite(returns.to_numpy(dtype=float)).all():
        raise ValueError("retornos contem valores ausentes ou infinitos")
    return returns.cov()


def portfolio_parametric_var(
    portfolio: Portfolio, returns: pd.DataFrame, confidence: float = 0.95, horizon_days: int = 1
) -> VarResult:
    """VaR parametrico: z * raiz(e' * Cov * e) * raiz(h), com `e` = exposicoes em R$."""
    if not 0.5 < confidence < 1:
        raise ValueError(f"confianca deve estar entre 0.5 e 1 (ex.: 0.95): {confidence}")
    if horizon_days < 1 or horizon_days != int(horizon_days):
        raise ValueError(f"horizonte deve ser um numero inteiro de dias >= 1: {horizon_days}")
    exposure, rets = _align(portfolio, returns)
    e = exposure.to_numpy()
    # hedge perfeito pode dar variancia levemente negativa por arredondamento
    variance = max(float(e @ covariance_matrix(rets).to_numpy() @ e), 0.0)
    amount = float(norm.ppf(confidence)) * math.sqrt(variance * horizon_days)
    return VarResult(amount, amount / float(np.abs(e).sum()), confidence, horizon_days)


def portfolio_historical_var(
    portfolio: Portfolio, returns: pd.DataFrame, confidence: float = 0.95, horizon_days: int = 1
) -> VarResult:
    """VaR historico: exposicoes atuais aplicadas aos retornos conjuntos de cada dia."""
    exposure, rets = _align(portfolio, returns)
    gross = float(exposure.abs().sum())
    # skipna=False: um retorno ausente deve ser rejeitado, nao contado como zero
    portfolio_returns = (rets * exposure).sum(axis=1, skipna=False) / gross
    return historical_var(portfolio_returns, gross, confidence, horizon_days)


def _align(portfolio: Portfolio, returns: pd.DataFrame) -> tuple[pd.Series, pd.DataFrame]:
    exposure = exposures(portfolio)
    missing = [t for t in exposure.index if t not in returns.columns]
    if missing:
        raise ValueError(f"tickers sem retornos: {', '.join(missing)}")
    return exposure, returns[list(exposure.index)]
