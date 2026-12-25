"""Gregas das opcoes: quanto a posicao ganha ou perde quando cada fator muda.

Sao obtidas por pequenas variacoes no proprio modelo de preco, da mesma forma para opcoes
europeias e americanas.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import numpy as np

from market_risk_engine.curves import DAYS_PER_YEAR, Curve
from market_risk_engine.options import (
    MIN_VOL,
    Option,
    implied_volatility,
    option_from_position,
    option_price,
    worth_only_exercise,
)
from market_risk_engine.portfolio import Position

# em desvios-padrao do ativo ate o vencimento: menor amplifica o ruido da arvore na gama;
# maior piora a delta
_SPOT_BUMP = 0.1
_MAX_SPOT_BUMP = 0.1
_VOL_BUMP = 0.001
_RATE_BUMP = 0.0001
_POINT = 0.01


@dataclass(frozen=True)
class Greeks:
    """Por acao, ou em R$ da posicao inteira quando multiplicadas pela quantidade."""

    delta: float
    """Ganho se o ativo subir R$ 1; na posicao, equivale a uma quantidade de acoes."""
    gamma: float
    """Mudanca da delta se o ativo subir R$ 1."""
    vega: float
    """Ganho se a volatilidade subir 1 ponto percentual."""
    theta: float
    """Ganho (quase sempre negativo na compra) com a passagem de 1 dia util."""
    rho: float
    """Ganho se o juro anual subir 1 ponto percentual."""

    def scaled(self, quantity: float) -> Greeks:
        return Greeks(
            self.delta * quantity,
            self.gamma * quantity,
            self.vega * quantity,
            self.theta * quantity,
            self.rho * quantity,
        )


@dataclass(frozen=True)
class OptionItem:
    ticker: str
    underlying: str
    maturity: date
    underlying_price: float
    price: float
    rate: float
    implied_vol: float | None
    """Vazia se o preco e so o ganho de exercer agora: varias volatilidades serviriam."""
    greeks: Greeks
    """Da posicao inteira; posicao vendida (quantidade negativa) inverte os sinais."""


def option_greeks(option: Option, spot: float, rate: float, vol: float, years: float) -> Greeks:
    """Gregas por acao; exige ao menos 1 dia util ate o vencimento."""
    day = 1 / DAYS_PER_YEAR
    if years < day:
        raise ValueError("as gregas exigem ao menos 1 dia util ate o vencimento")
    step = spot * min(_SPOT_BUMP * vol * math.sqrt(years), _MAX_SPOT_BUMP)
    spots = np.array([spot, spot - step, spot + step, spot, spot])
    vols = np.array([vol, vol, vol, vol - _VOL_BUMP, vol + _VOL_BUMP])
    base, down, up, calm, tense = option_price(option, spots, rate, vols, years)
    cheap, dear = (
        option_price(option, spot, rate + bump, vol, years) for bump in (-_RATE_BUMP, _RATE_BUMP)
    )
    # evita um prazo residual por arredondamento quando falta 1 dia
    tomorrow = max(round(years * DAYS_PER_YEAR) - 1, 0) / DAYS_PER_YEAR
    return Greeks(
        delta=float((up - down) / (2 * step)),
        gamma=float((up - 2 * base + down) / step**2),
        vega=float((tense - calm) / (2 * _VOL_BUMP) * _POINT),
        theta=float(option_price(option, spot, rate, vol, tomorrow) - base),
        rho=float((dear - cheap) / (2 * _RATE_BUMP) * _POINT),
    )


@dataclass(frozen=True)
class MarkedOption:
    """Opcao com os fatores que explicam o seu preco na data da curva."""

    option: Option
    spot: float
    rate: float
    vol: float
    years: float
    unit_greeks: Greeks
    item: OptionItem


def mark_option(position: Position, spot: float, curve: Curve) -> MarkedOption:
    """Tira a volatilidade do preco da opcao e calcula as gregas na data da curva.

    `spot` e `position.price` precisam ser do mesmo momento. Se o preco e so o ganho de exercer
    agora, usa a volatilidade minima: a opcao se comporta como ja exercida.
    """
    option = option_from_position(position)
    try:
        years = option.years(curve.ref_date)
        if years == 0:
            raise ValueError("vence na data do calculo; as gregas nao se aplicam")
        rate = curve.rate(round(years * DAYS_PER_YEAR))
        implied = None
        if not worth_only_exercise(option, position.price, spot):
            implied = implied_volatility(option, position.price, spot, rate, years)
        vol = implied or MIN_VOL
        greeks = option_greeks(option, spot, rate, vol, years)
    except ValueError as exc:
        raise ValueError(f"{position.ticker}: {exc}") from exc
    item = OptionItem(
        ticker=position.ticker,
        underlying=position.underlying,
        maturity=position.maturity,
        underlying_price=spot,
        price=position.price,
        rate=rate,
        implied_vol=implied,
        greeks=greeks.scaled(position.quantity),
    )
    return MarkedOption(option, spot, rate, vol, years, greeks, item)
