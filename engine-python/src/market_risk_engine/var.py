"""Value at Risk (VaR) e CVaR, historicos e parametricos, de uma posicao linear.

Convencoes:
- `returns` sao retornos diarios simples: o resultado do dia e `value * retorno`;
- `value` e a exposicao em R$, negativa em posicao vendida;
- o VaR e uma perda, informada como numero positivo (zero se o quantil for um ganho);
- o CVaR (Expected Shortfall) e a perda media nos piores casos, que somam 1 - confianca;
- horizontes maiores que 1 dia usam a regra da raiz do tempo.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import norm


@dataclass(frozen=True)
class VarResult:
    amount: float
    """Perda em R$."""
    pct: float
    """Perda como fracao do valor absoluto da posicao (0.02 = 2%)."""
    confidence: float
    horizon_days: int
    cvar: float
    """Perda media em R$ nos casos alem do VaR; nunca menor que ele."""


def historical_var(
    returns: pd.Series, value: float, confidence: float = 0.95, horizon_days: int = 1
) -> VarResult:
    """VaR historico: quantil das perdas observadas, com interpolacao linear.

    Exige ao menos 1 / (1 - confidence) observacoes (20 para 95%, 100 para 99%); com menos,
    o quantil dependeria so da pior perda da amostra.
    """
    # o arredondamento evita que erro de ponto flutuante peca uma observacao a mais
    min_obs = math.ceil(round(1 / (1 - _check_confidence(confidence)), 6))
    rets = _check_inputs(returns, value, horizon_days, min_obs)
    losses = -value * rets
    loss = float(np.quantile(losses, confidence))
    return _result(loss, _tail_mean(losses, confidence), value, confidence, horizon_days)


def parametric_var(
    returns: pd.Series, value: float, confidence: float = 0.95, horizon_days: int = 1
) -> VarResult:
    """VaR parametrico: retornos normais, media zero e desvio padrao amostral."""
    _check_confidence(confidence)
    rets = _check_inputs(returns, value, horizon_days, min_obs=2)
    loss = float(norm.ppf(confidence) * rets.std(ddof=1) * abs(value))
    tail = loss * normal_cvar_ratio(confidence)
    return _result(loss, tail, value, confidence, horizon_days)


def normal_cvar_ratio(confidence: float) -> float:
    """CVaR dividido pelo VaR quando as perdas sao normais de media zero (1,25 para 95%)."""
    z = norm.ppf(confidence)
    return float(norm.pdf(z) / (1 - confidence) / z)


def _tail_mean(losses: np.ndarray, confidence: float) -> float:
    """Media da fracao 1 - confianca de maiores perdas; a ultima entra so em parte.

    Em 250 dias, a cauda de 99% tem 2,5 dias: as duas piores perdas e metade da terceira.
    """
    size = round(len(losses) * (1 - confidence), 9)
    whole = math.floor(size)
    worst = np.sort(losses)[::-1][: whole + 1]
    weights = np.ones(len(worst))
    weights[whole:] = size - whole
    return float(weights @ worst / size)


def _result(
    daily_loss: float, daily_tail: float, value: float, confidence: float, horizon_days: int
) -> VarResult:
    root = math.sqrt(horizon_days)
    amount = max(daily_loss, 0.0) * root
    # o VaR interpola entre dois dias e poderia passar da media por uma fracao minima
    cvar = max(daily_tail * root, amount)
    return VarResult(amount, amount / abs(value), confidence, horizon_days, cvar)


def _check_confidence(confidence: float) -> float:
    if not 0.5 < confidence < 1:
        raise ValueError(f"confianca deve estar entre 0.5 e 1 (ex.: 0.95): {confidence}")
    return confidence


def _check_inputs(
    returns: pd.Series, value: float, horizon_days: int, min_obs: int
) -> np.ndarray:
    if not math.isfinite(value) or value == 0:
        raise ValueError(f"valor da posicao invalido: {value}")
    if horizon_days < 1 or horizon_days != int(horizon_days):
        raise ValueError(f"horizonte deve ser um numero inteiro de dias >= 1: {horizon_days}")
    rets = np.asarray(returns, dtype=float)
    if rets.ndim != 1:
        raise ValueError("retornos devem ser de um unico ativo")
    if not np.isfinite(rets).all():
        raise ValueError("retornos contem valores ausentes ou infinitos")
    if len(rets) < min_obs:
        raise ValueError(f"historico insuficiente: {len(rets)} retornos (minimo {min_obs})")
    return rets
