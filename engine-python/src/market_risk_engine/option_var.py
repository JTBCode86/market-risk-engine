"""Variacao das opcoes nos cenarios do VaR: reavaliacao completa e aproximacao pelas gregas.

O choque e instantaneo: o prazo e a volatilidade da opcao ficam constantes.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike
from scipy.interpolate import RectBivariateSpline

from market_risk_engine.greeks import MarkedOption
from market_risk_engine.options import MIN_VOL, option_price
from market_risk_engine.portfolio import ExerciseStyle, OptionKind

# o choque de 10 dias e o de 1 dia vezes raiz(10), que poderia passar de -100%
_LOWEST_SPOT = 0.01
_POINT = 0.01
# acima disso, a put americana e lida de uma tabela de precos em vez de uma arvore por cenario
_MAX_TREES = 1000
_TABLE_SPOTS, _TABLE_RATES = 101, 4


def full_change(
    marked: MarkedOption, spot_return: ArrayLike, rate: ArrayLike, vol_factor: float = 1.0
) -> float | np.ndarray:
    """Variacao, sobre o preco da opcao, recalculando o preco em cada cenario."""

    spots = marked.spot * np.maximum(1 + np.asarray(spot_return), _LOWEST_SPOT)
    # a diferenca e entre dois precos do modelo: nao mistura arredondamento do preco informado
    before = option_price(marked.option, marked.spot, marked.rate, marked.vol, marked.years)
    vol = max(marked.vol * vol_factor, MIN_VOL)
    option = marked.option
    slow = option.kind is OptionKind.PUT and option.style is ExerciseStyle.AMERICAN
    if slow and spots.size > _MAX_TREES:
        after = _table_price(marked, spots, np.asarray(rate, dtype=float), vol)
    else:
        after = option_price(option, spots, rate, vol, marked.years)
    return (after - before) / marked.item.price


def _table_price(
    marked: MarkedOption, spots: np.ndarray, rates: np.ndarray, vol: float
) -> np.ndarray:
    """Interpola precos calculados em uma grade; o erro e menor que o da propria arvore."""
    # a folga evita uma grade sem largura quando um fator nao varia
    grid_spots = np.linspace(spots.min() * 0.999, spots.max() * 1.001, _TABLE_SPOTS)
    grid_rates = np.linspace(rates.min() - 1e-6, rates.max() + 1e-6, _TABLE_RATES)
    table = [option_price(marked.option, grid_spots, r, vol, marked.years) for r in grid_rates]
    spline = RectBivariateSpline(grid_spots, grid_rates, np.stack(table, axis=1), kx=3, ky=1)
    return spline(spots, rates, grid=False)


def delta_change(marked: MarkedOption, spot_return: ArrayLike, rate: ArrayLike) -> np.ndarray:
    """A mesma variacao, supondo que o preco muda em linha reta (delta e rho)."""
    greeks = marked.unit_greeks
    change = greeks.delta * marked.spot * np.asarray(spot_return)
    change = change + greeks.rho * (np.asarray(rate) - marked.rate) / _POINT
    return change / marked.item.price


def option_returns(
    options: Mapping[str, MarkedOption],
    spot_returns: pd.DataFrame,
    rates: pd.DataFrame,
    horizon_days: int | None,
) -> pd.DataFrame:
    """Variacao de cada opcao (colunas = chaves de `options`) nas datas de `spot_returns`.

    Com `horizon_days`, reavalia a opcao com os choques ja levados a esse prazo e divide por
    raiz(prazo), para que o VaR multiplique tudo igualmente; assim a curvatura entra na conta.
    Com None, usa a aproximacao pelas gregas, que e a mesma em qualquer prazo.
    """
    columns = {}
    for key, marked in options.items():
        spot = spot_returns[marked.item.underlying].to_numpy()
        rate = rates.loc[spot_returns.index, key].to_numpy()
        if horizon_days is None:
            columns[key] = delta_change(marked, spot, rate)
        else:
            root = horizon_days**0.5
            shocked = marked.rate + root * (rate - marked.rate)
            columns[key] = full_change(marked, root * spot, shocked) / root
    return pd.DataFrame(columns, index=spot_returns.index)
