"""Sensibilidade a juros: duration pela taxa do titulo e DV01 pelas curvas."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import numpy as np
from scipy.optimize import brentq

from market_risk_engine.bonds import Bond, price_from_rate
from market_risk_engine.business_days import business_days
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import DAYS_PER_YEAR

BASIS_POINT = 0.0001


@dataclass(frozen=True)
class RateRisk:
    price: float
    macaulay_duration: float
    """Prazo medio dos pagamentos, em anos de 252 dias uteis."""
    modified_duration: float
    """Queda percentual do preco para cada 1 ponto percentual de alta na taxa."""
    dv01: float
    """Perda em R$ por titulo quando a taxa sobe 0,01 ponto percentual."""


def bond_risk(bond: Bond, ref_date: date, rate: float, vna: float | None = None) -> RateRisk:
    """Duration e DV01 em relacao a taxa do proprio titulo.

    Na LFT, medem o risco do agio ou desagio, e nao o da Selic, que corrige o VNA.
    """
    price = price_from_rate(bond, ref_date, rate, vna)
    flows = bond.cash_flows(ref_date)
    years = np.array([business_days(ref_date, day) for day, _ in flows]) / DAYS_PER_YEAR
    weights = np.array([amount for _, amount in flows]) * (1 + rate) ** -years
    macaulay = float((years * weights).sum() / weights.sum())
    modified = macaulay / (1 + rate)
    return RateRisk(price, macaulay, modified, modified * price * BASIS_POINT)


def implied_rate(bond: Bond, ref_date: date, price: float, vna: float | None = None) -> float:
    """Taxa anual que leva ao preco informado."""
    try:
        return float(
            brentq(lambda rate: price_from_rate(bond, ref_date, rate, vna) - price, -0.5, 10.0)
        )
    except ValueError as exc:
        # preserva os erros de titulo vencido e de VNA ausente
        price_from_rate(bond, ref_date, 0.0, vna)
        raise ValueError(f"nenhuma taxa entre -50% e 1000% leva ao preco {price}") from exc


def curve_dv01(price: Callable[[CurveSet], float], curves: CurveSet) -> float:
    """Perda em R$ quando todas as curvas sobem 0,01 ponto; negativa se o preco subir."""
    up, down = (
        CurveSet(
            curves.ref_date,
            di=curves.di.shifted(shift),
            pre=curves.pre.shifted(shift),
            ipca=curves.ipca.shifted(shift),
        )
        for shift in (BASIS_POINT, -BASIS_POINT)
    )
    return (price(down) - price(up)) / 2
