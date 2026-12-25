"""Preco de opcoes sobre acoes: Black-Scholes, arvore binomial e volatilidade implicita.

Convencoes: taxa anual efetiva e volatilidade anual em decimal, prazo em dias uteis / 252. Nao ha
dividendos no modelo: supoe que o strike e ajustado quando o ativo paga proventos.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import numpy as np
from numpy.typing import ArrayLike
from scipy.optimize import brentq
from scipy.stats import norm

from market_risk_engine.business_days import business_days
from market_risk_engine.curves import DAYS_PER_YEAR
from market_risk_engine.portfolio import AssetType, ExerciseStyle, OptionKind, Position

TREE_STEPS = 200
MIN_VOL, MAX_VOL = 0.01, 5.0
HALF_CENT = 0.005
# padrao quando a carteira nao informa o estilo de exercicio
_DEFAULT_STYLE = {
    OptionKind.CALL: ExerciseStyle.AMERICAN,
    OptionKind.PUT: ExerciseStyle.EUROPEAN,
}


@dataclass(frozen=True)
class Option:
    kind: OptionKind
    strike: float
    maturity: date
    style: ExerciseStyle = ExerciseStyle.EUROPEAN

    def __post_init__(self) -> None:
        if not self.strike > 0:
            raise ValueError("o strike deve ser maior que zero")

    def years(self, ref_date: date) -> float:
        """Prazo ate o vencimento; zero no proprio dia do vencimento."""
        if self.maturity < ref_date:
            raise ValueError(f"opcao vencida em {self.maturity}")
        return business_days(ref_date, self.maturity) / DAYS_PER_YEAR


def option_from_position(position: Position) -> Option:
    if position.asset_type is not AssetType.OPCAO:
        raise ValueError(f"{position.ticker}: {position.asset_type.value} nao e opcao")
    style = position.exercise_style or _DEFAULT_STYLE[position.option_type]
    return Option(position.option_type, position.strike, position.maturity, style)


def option_price(
    option: Option, spot: ArrayLike, rate: ArrayLike, vol: ArrayLike, years: float
) -> float | np.ndarray:
    """Preco por acao. `spot`, `rate` e `vol` aceitam um valor ou varios, um por cenario.

    A call americana sem dividendos vale o mesmo que a europeia, desde que o juro nao seja
    negativo: exercer antes so adianta o pagamento do strike.
    """
    spots, rates, vols = _broadcast(spot, rate, vol)
    if not (spots > 0).all():
        raise ValueError("o preco do ativo deve ser maior que zero")
    if not (vols > 0).all():
        raise ValueError("a volatilidade deve ser maior que zero")
    if not (rates > -1).all() or not years >= 0:
        raise ValueError("taxa ou prazo invalido")
    if years == 0:
        prices = _payoff(option, spots)
    else:
        european = _black_scholes(option, spots, np.log1p(rates), vols, years)
        early = option.style is ExerciseStyle.AMERICAN and (
            option.kind is OptionKind.PUT or (rates < 0).any()
        )
        # a americana nunca vale menos que a europeia; o maximo elimina o erro numerico da arvore
        prices = (
            np.maximum(binomial_price(option, spots, rates, vols, years), european)
            if early
            else european
        )
    return float(prices) if prices.ndim == 0 else prices


def binomial_price(
    option: Option,
    spot: ArrayLike,
    rate: ArrayLike,
    vol: ArrayLike,
    years: float,
    steps: int = TREE_STEPS,
) -> np.ndarray:
    """Arvore binomial centrada no preco a termo, valida para qualquer volatilidade positiva.

    O ultimo passo usa Black-Scholes, o que reduz a oscilacao do resultado com o numero de passos.
    """
    spots, rates, vols = (values[..., None] for values in _broadcast(spot, rate, vol))
    dt = years / steps
    growth = (1 + rates) ** dt
    move = vols * math.sqrt(dt)
    # probabilidade de alta que mantem o preco medio igual ao termo
    up = 1 / (1 + np.exp(move))

    def prices_at(step: int) -> np.ndarray:
        return spots * growth**step * np.exp(move * (2 * np.arange(step + 1) - step))

    american = option.style is ExerciseStyle.AMERICAN
    values = _black_scholes(option, prices_at(steps - 1), np.log1p(rates), vols, dt)
    if american:
        values = np.maximum(values, _payoff(option, prices_at(steps - 1)))
    for step in range(steps - 2, -1, -1):
        values = (up * values[..., 1:] + (1 - up) * values[..., :-1]) / growth
        if american:
            values = np.maximum(values, _payoff(option, prices_at(step)))
    return values[..., 0]


def worth_only_exercise(option: Option, price: float, spot: float) -> bool:
    """Se o preco, em centavos, e so o ganho de exercer agora (put americana bem valorizada)."""
    gain = float(_payoff(option, np.asarray(spot, dtype=float)))
    american_put = option.style is ExerciseStyle.AMERICAN and option.kind is OptionKind.PUT
    return american_put and gain > 0 and abs(price - gain) <= HALF_CENT


def implied_volatility(
    option: Option, price: float, spot: float, rate: float, years: float
) -> float:
    """Volatilidade que leva ao preco informado."""
    if years == 0:
        raise ValueError("no dia do vencimento nao ha volatilidade implicita")

    def difference(vol: float) -> float:
        return option_price(option, spot, rate, vol, years) - price

    if worth_only_exercise(option, price, spot):
        raise ValueError(
            f"o preco {price} e so o ganho de exercer agora; dele nao da para tirar a volatilidade"
        )
    low, high = difference(MIN_VOL), difference(MAX_VOL)
    if low >= 0 or high <= 0:
        raise ValueError(
            f"nenhuma volatilidade entre {MIN_VOL:.0%} e {MAX_VOL:.0%} explica o preco {price} "
            f"(limites: {low + price:.4f} e {high + price:.4f}); confira price, strike, "
            "vencimento e o preco do ativo"
        )
    return float(brentq(difference, MIN_VOL, MAX_VOL, xtol=1e-10))


def _black_scholes(option, spots, log_rate, vols, years) -> np.ndarray:
    deviation = vols * math.sqrt(years)
    d1 = (np.log(spots / option.strike) + log_rate * years) / deviation + deviation / 2
    d2 = d1 - deviation
    sign = _sign(option)
    discounted_strike = option.strike * np.exp(-log_rate * years)
    return sign * (spots * norm.cdf(sign * d1) - discounted_strike * norm.cdf(sign * d2))


def _broadcast(*values: ArrayLike) -> tuple[np.ndarray, ...]:
    return np.broadcast_arrays(*(np.asarray(v, dtype=float) for v in values))


def _payoff(option: Option, spots: np.ndarray) -> np.ndarray:
    return np.maximum(_sign(option) * (spots - option.strike), 0.0)


def _sign(option: Option) -> int:
    return 1 if option.kind is OptionKind.CALL else -1
