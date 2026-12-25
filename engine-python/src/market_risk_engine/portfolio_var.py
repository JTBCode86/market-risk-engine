"""Covariancia e VaR de uma carteira de acoes, FIIs, renda fixa e credito privado.

Segue as convencoes de `var.py`. O percentual e calculado sobre a exposicao bruta (soma dos
valores absolutos por ticker), que e igual ao valor de mercado quando so ha posicoes compradas.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.stats import norm

from market_risk_engine.portfolio import (
    CREDIT_TYPES,
    FIXED_INCOME_TYPES,
    AssetType,
    Portfolio,
    Position,
)
from market_risk_engine.var import VarResult, historical_var

SUPPORTED_TYPES = FIXED_INCOME_TYPES | {AssetType.ACAO, AssetType.FII}
_CREDIT_TERMS = ("nominal", "coupon_months", "amortization", "rating", "spread")


def exposure_key(position: Position) -> str:
    """Ticker ou, na renda fixa e no credito, ticker com o contrato: ha CDBs com o mesmo ticker."""
    if position.asset_type not in FIXED_INCOME_TYPES:
        return position.ticker
    parts = [position.ticker, position.maturity, position.index, position.rate]
    if position.asset_type in CREDIT_TYPES:
        terms = position.model_dump(mode="json", include=set(_CREDIT_TERMS), exclude_none=True)
        parts += [position.asset_type.value, *(f"{k}={terms[k]}" for k in _CREDIT_TERMS if k in terms)]
    return " ".join(str(part) for part in parts if part is not None)


def exposures(portfolio: Portfolio) -> pd.Series:
    """Exposicao em R$ por ativo (`exposure_key`); soma posicoes repetidas e mantem o sinal das vendidas."""
    unsupported = [
        f"{p.ticker} ({p.asset_type.value})"
        for p in portfolio.positions
        if p.asset_type not in SUPPORTED_TYPES
    ]
    if unsupported:
        accepted = "ACAO, FII, RENDA_FIXA, DEBENTURE, CRI e CRA"
        raise ValueError(f"VaR disponivel apenas para {accepted}: {', '.join(unsupported)}")
    totals: dict[str, float] = {}
    for p in portfolio.positions:
        key = exposure_key(p)
        totals[key] = totals.get(key, 0.0) + p.market_value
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
