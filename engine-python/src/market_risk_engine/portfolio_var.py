"""Covariancia e VaR de uma carteira, a partir da variacao diaria de cada posicao.

Segue as convencoes de `var.py`. O percentual e calculado sobre a exposicao bruta (soma dos
valores absolutos por ticker), que e igual ao valor de mercado quando so ha posicoes compradas.
"""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
import pandas as pd
from scipy.stats import norm

from market_risk_engine.portfolio import (
    CREDIT_TYPES,
    AssetType,
    Portfolio,
    Position,
)
from market_risk_engine.var import VarResult, historical_var, normal_cvar_ratio

Method = Literal["historical", "parametric", "monte_carlo"]
_CREDIT_TERMS = ("nominal", "coupon_months", "amortization", "rating", "spread")
_OPTION_TERMS = ("option_type", "strike", "exercise_style", "price", "underlying_price")


def exposure_key(position: Position) -> str:
    """Ticker de acoes e FIIs; nos demais, ticker com o contrato: ha CDBs com o mesmo ticker."""
    if position.asset_type in {AssetType.ACAO, AssetType.FII}:
        return position.ticker
    if position.asset_type is AssetType.OPCAO:
        parts, names = [position.ticker, position.underlying, position.maturity], _OPTION_TERMS
    else:
        parts = [position.ticker, position.maturity, position.index, position.rate]
        names = _CREDIT_TERMS if position.asset_type in CREDIT_TYPES else ()
    if names:
        terms = position.model_dump(mode="json", include=set(names), exclude_none=True)
        parts += [position.asset_type.value, *(f"{k}={terms[k]}" for k in names if k in terms)]
    return " ".join(str(part) for part in parts if part is not None)


def net_exposures(portfolio: Portfolio) -> pd.Series:
    """Exposicao em R$ por ativo (`exposure_key`); soma posicoes repetidas e mantem o sinal das vendidas."""
    totals: dict[str, float] = {}
    for p in portfolio.positions:
        key = exposure_key(p)
        totals[key] = totals.get(key, 0.0) + p.market_value
    return pd.Series(totals, dtype=float)


def exposures(portfolio: Portfolio) -> pd.Series:
    """Como `net_exposures`, mas recusa uma carteira em que tudo se anula."""
    result = net_exposures(portfolio)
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
    cvar = amount * normal_cvar_ratio(confidence)
    return VarResult(amount, amount / float(np.abs(e).sum()), confidence, horizon_days, cvar)


def portfolio_historical_var(
    portfolio: Portfolio, returns: pd.DataFrame, confidence: float = 0.95, horizon_days: int = 1
) -> VarResult:
    """VaR historico: exposicoes atuais aplicadas aos retornos conjuntos de cada dia."""
    exposure, rets = _align(portfolio, returns)
    gross = float(exposure.abs().sum())
    # skipna=False: um retorno ausente deve ser rejeitado, nao contado como zero
    portfolio_returns = (rets * exposure).sum(axis=1, skipna=False) / gross
    return historical_var(portfolio_returns, gross, confidence, horizon_days)


def market_var(
    method: Method, portfolio: Portfolio, returns: pd.DataFrame, confidence: float, horizon: int
) -> VarResult:
    """VaR pelo metodo pedido; no Monte Carlo, `returns` sao os cenarios simulados."""
    compute = portfolio_parametric_var if method == "parametric" else portfolio_historical_var
    return compute(portfolio, returns, confidence, horizon)


def _align(portfolio: Portfolio, returns: pd.DataFrame) -> tuple[pd.Series, pd.DataFrame]:
    exposure = exposures(portfolio)
    missing = [t for t in exposure.index if t not in returns.columns]
    if missing:
        raise ValueError(f"tickers sem retornos: {', '.join(missing)}")
    return exposure, returns[list(exposure.index)]
