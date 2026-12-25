from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd


def clean_prices(
    prices: pd.DataFrame, max_gap: int = 3, min_obs: int = 30
) -> pd.DataFrame:
    """Remove precos invalidos, preenche buracos curtos e descarta series insuficientes.

    - precos <= 0 viram NaN;
    - buracos de ate `max_gap` dias sao preenchidos com o ultimo preco;
    - datas que continuam com NaN sao descartadas;
    - levanta ValueError se sobrarem menos de `min_obs` observacoes.
    """
    cleaned = prices.sort_index().where(prices > 0).ffill(limit=max_gap).dropna(how="any")
    if len(cleaned) < min_obs:
        raise ValueError(f"historico insuficiente: {len(cleaned)} observacoes (minimo {min_obs})")
    return cleaned


def compute_returns(
    prices: pd.DataFrame, method: Literal["log", "simple"] = "log"
) -> pd.DataFrame:
    if method == "log":
        rets = np.log(prices / prices.shift(1))
    elif method == "simple":
        rets = prices.pct_change()
    else:
        raise ValueError(f"metodo invalido: {method}")
    return rets.iloc[1:]
