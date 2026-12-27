"""Preco de titulos publicos federais por fluxo de caixa, com liquidacao na data de referencia."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import Enum

import numpy as np

from market_risk_engine.business_days import business_days
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import DAYS_PER_YEAR

FACE_VALUE = 1000.0


class BondType(str, Enum):
    LTN = "LTN"
    """Tesouro Prefixado."""
    NTN_F = "NTN-F"
    """Tesouro Prefixado com juros semestrais."""
    NTN_B = "NTN-B"
    """Tesouro IPCA+ com juros semestrais."""
    NTN_B_PRINCIPAL = "NTN-B Principal"
    """Tesouro IPCA+."""
    LFT = "LFT"
    """Tesouro Selic."""


# juros semestrais por unidade de valor nominal: 10% e 6% ao ano, com o arredondamento oficial
_COUPONS = {BondType.NTN_F: 0.0488088, BondType.NTN_B: 0.02956301}
_NEEDS_VNA = {BondType.NTN_B, BondType.NTN_B_PRINCIPAL, BondType.LFT}


@dataclass(frozen=True)
class Bond:
    kind: BondType
    maturity: date

    def __post_init__(self) -> None:
        if self.maturity.day not in (1, 15):
            raise ValueError(f"titulo publico vence no dia 1 ou 15, e nao em {self.maturity}")

    def coupons(self, start: date, end: date) -> list[tuple[date, float]]:
        """Juros pagos depois de `start` e ate `end`, por unidade de valor nominal."""
        coupon = _COUPONS.get(self.kind)
        days, months_back = [], 0
        while coupon is not None and (day := _months_before(self.maturity, months_back)) > start:
            if day <= end:
                days.append(day)
            months_back += 6
        return [(day, coupon) for day in reversed(days)]

    def cash_flows(self, ref_date: date) -> list[tuple[date, float]]:
        """Pagamentos depois de `ref_date`, por unidade de valor nominal."""
        if self.maturity <= ref_date:
            raise ValueError(f"{self.kind.value} {self.maturity}: titulo vencido em {ref_date}")
        return sorted([(self.maturity, 1.0), *self.coupons(ref_date, self.maturity)])


def price_from_rate(bond: Bond, ref_date: date, rate: float, vna: float | None = None) -> float:
    """Preco unitario pela taxa anual (0.135 = 13,5%); na LFT, `rate` e o agio ou desagio.

    `vna` e o valor nominal atualizado (IPCA ou Selic), exigido em NTN-B e LFT.
    """
    if not rate > -1:
        raise ValueError("a taxa deve ser maior que -100%")
    return _present_value(bond, ref_date, vna, lambda days: (1 + rate) ** (-days / DAYS_PER_YEAR))


def price_from_curves(bond: Bond, curves: CurveSet, vna: float | None = None) -> float:
    """Preco unitario na data das curvas.

    A LFT vale o proprio VNA, porque as curvas nao trazem o agio ou desagio dela.
    """
    discount: Callable[[np.ndarray], np.ndarray]
    if bond.kind is BondType.LFT:
        discount = np.ones_like
    elif bond.kind in _NEEDS_VNA:
        discount = curves.ipca.discount_factor
    else:
        discount = lambda days: pre_discount_factor(curves, days)
    return _present_value(bond, curves.ref_date, vna, discount)


def pre_discount_factor(curves: CurveSet, term: np.ndarray) -> np.ndarray:
    """Desconto em `term` dias uteis pela curva pre; depois da ultima LTN, DI mais o spread pre-DI daquele prazo."""
    days = np.asarray(term, dtype=float)
    last = curves.pre.max_business_days
    factors = np.empty_like(days)
    short = days <= last
    factors[short] = curves.pre.discount_factor(days[short])
    if not short.all():
        spread = curves.pre.rate(last) - curves.di.rate(last)
        rates = curves.di.rate(days[~short]) + spread
        factors[~short] = (1 + rates) ** (-days[~short] / DAYS_PER_YEAR)
    return factors


def _present_value(
    bond: Bond, ref_date: date, vna: float | None, discount: Callable[[np.ndarray], np.ndarray]
) -> float:
    if bond.kind in _NEEDS_VNA:
        if vna is None or not vna > 0:
            raise ValueError(f"{bond.kind.value} exige o VNA (maior que zero)")
        nominal = vna
    else:
        nominal = FACE_VALUE
    flows = bond.cash_flows(ref_date)
    days = np.array([business_days(ref_date, day) for day, _ in flows], dtype=float)
    amounts = np.array([amount for _, amount in flows])
    return float(nominal * (amounts * discount(days)).sum())


def _months_before(day: date, months: int) -> date:
    # titulos publicos vencem no dia 1 ou 15, entao o dia existe em qualquer mes
    index = day.year * 12 + day.month - 1 - months
    return date(index // 12, index % 12 + 1, day.day)
