from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd


def clean_prices(
    prices: pd.DataFrame, max_gap: int = 3, min_obs: int = 30
) -> pd.DataFrame:
    """Remove precos invalidos, preenche buracos curtos e descarta series insuficientes.

    - precos <= 0 viram NaN;
    - buracos de ate `max_gap` datas sao preenchidos com o ultimo preco;
    - buracos maiores ficam inteiros como NaN, para que `compute_returns` nao acumule
      varios dias em um unico retorno;
    - levanta ValueError se houver menos de `min_obs` datas com preco de todos os ativos.
    """
    valid = prices.where(prices > 0).sort_index()
    cleaned = valid.apply(_fill_short_gaps, max_gap=max_gap)
    n_obs = len(cleaned.dropna(how="any"))
    if n_obs < min_obs:
        raise ValueError(f"historico insuficiente: {n_obs} observacoes (minimo {min_obs})")
    return cleaned


def _fill_short_gaps(series: pd.Series, max_gap: int) -> pd.Series:
    missing = series.isna()
    gap_size = missing.groupby((~missing).cumsum()).transform("sum")
    return series.ffill().mask(missing & (gap_size > max_gap))


def compute_returns(
    prices: pd.DataFrame, method: Literal["log", "simple"] = "log"
) -> pd.DataFrame:
    """Retornos entre datas consecutivas; descarta datas em que algum ativo nao tem retorno."""
    ratio = prices / prices.shift(1)
    if method == "log":
        rets = np.log(ratio)
    elif method == "simple":
        rets = ratio - 1
    else:
        raise ValueError(f"metodo invalido: {method}")
    return rets.dropna(how="any")
