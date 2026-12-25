"""Simulacao de cenarios de 1 dia para o VaR Monte Carlo."""

from __future__ import annotations

import numpy as np
import pandas as pd

from market_risk_engine.portfolio_var import covariance_matrix

SIMULATIONS = 50_000
SEED = 20261225
# permite a decomposicao mesmo com ativos que andam sempre juntos
_JITTER = 1e-10


def simulate_changes(
    changes: pd.DataFrame, simulations: int = SIMULATIONS, seed: int = SEED
) -> pd.DataFrame:
    """Variacoes normais, de media zero, com as volatilidades e correlacoes de `changes`.

    A mesma semente com os mesmos dados repete o resultado.
    """
    covariance = covariance_matrix(changes).to_numpy()
    deviations = np.sqrt(np.diag(covariance))
    # um fator parado no periodo continua parado na simulacao
    scale = np.where(deviations > 0, deviations, 1.0)
    correlation = covariance / np.outer(scale, scale)
    factor = np.linalg.cholesky(correlation + _JITTER * np.eye(len(scale)))
    draws = np.random.default_rng(seed).standard_normal((simulations, len(scale)))
    return pd.DataFrame(draws @ factor.T * deviations, columns=changes.columns)
