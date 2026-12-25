"""Spread de credito: preco de debentures, CRI e CRA, spread implicito e premissas.

O spread e uma taxa anual acima da curva DI (ou da curva IPCA, nos papeis IPCA). Nao ha perda por
calote nos fluxos: o spread resume credito, liquidez e tributacao.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

from market_risk_engine.business_days import business_days
from market_risk_engine.credit import CreditBond
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import DAYS_PER_YEAR
from market_risk_engine.deposits import DepositIndex
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.portfolio import Position
from market_risk_engine.rate_risk import BASIS_POINT

MIN_SPREAD, MAX_SPREAD = -0.1, 5.0
_FLOATING = {DepositIndex.CDI, DepositIndex.CDI_PLUS}
_DEFAULT_FILE = Path(__file__).parent / "data" / "credit_assumptions.csv"
_NO_RATING = "SEM_RATING"


def price_credit(
    bond: CreditBond,
    curves: CurveSet,
    nominal: float,
    spread: float,
    accrued_cdi: float | None = None,
) -> float:
    """Preco unitario com os juros ja corridos, na data das curvas.

    `nominal` e o saldo devedor atualizado, sem os juros do periodo corrente. `accrued_cdi` e o
    fator do CDI desde o ultimo pagamento (`accrued_cdi_factor`), exigido em CDI e CDI+.
    """
    if not nominal > 0:
        raise ValueError("o nominal deve ser maior que zero")
    if not spread > -1:
        raise ValueError(f"spread invalido: {spread}")
    floating = bond.index in _FLOATING
    if floating and (accrued_cdi is None or not accrued_cdi >= 1):
        raise ValueError("papeis em CDI exigem o CDI acumulado desde o ultimo pagamento")

    ref_date = curves.ref_date
    curve = curves.ipca if bond.index is DepositIndex.IPCA else curves.di
    payments = bond.schedule(ref_date)
    terms = np.array([business_days(ref_date, p.end) for p in payments])
    periods = np.array([business_days(p.start, p.end, as_of=ref_date) for p in payments])

    if floating:
        growth = _projected_cdi(bond, curve, terms, accrued_cdi)
        if bond.index is DepositIndex.CDI_PLUS:
            growth *= (1 + bond.rate) ** (periods / DAYS_PER_YEAR)
    else:
        growth = (1 + bond.rate) ** (periods / DAYS_PER_YEAR)
    flows = [
        p.outstanding * (factor - 1) + p.amortization
        for p, factor in zip(payments, growth, strict=True)
    ]
    discount = curve.discount_factor(terms) * (1 + spread) ** (-terms / DAYS_PER_YEAR)
    return float(nominal * (np.array(flows) * discount).sum())


def accrued_cdi_factor(bond: CreditBond, ref_date: date, indexes: IndexProvider) -> float | None:
    """CDI acumulado do ultimo pagamento ate `ref_date`, pela Selic; None se nao for em CDI."""
    if bond.index not in _FLOATING:
        return None
    start = bond.schedule(ref_date)[0].start
    if business_days(start, ref_date) == 0:
        return 1.0
    return indexes.lft_vna(ref_date) / indexes.lft_vna(start)


def implied_spread(
    bond: CreditBond,
    curves: CurveSet,
    nominal: float,
    price: float,
    accrued_cdi: float | None = None,
) -> float:
    """Spread que leva ao preco informado."""

    def difference(spread: float) -> float:
        return price_credit(bond, curves, nominal, spread, accrued_cdi) - price

    low, high = difference(MIN_SPREAD), difference(MAX_SPREAD)
    if not low >= 0 >= high:
        raise ValueError(
            f"nenhum spread entre {MIN_SPREAD:.0%} e {MAX_SPREAD:.0%} explica o preco {price}; "
            "confira price, nominal, rate e coupon_months"
        )
    return float(brentq(difference, MIN_SPREAD, MAX_SPREAD))


def spread_dv01(
    bond: CreditBond,
    curves: CurveSet,
    nominal: float,
    spread: float,
    accrued_cdi: float | None = None,
) -> float:
    """Perda em R$ por titulo quando o spread sobe 0,01 ponto percentual."""
    down, up = (
        price_credit(bond, curves, nominal, spread + shift, accrued_cdi)
        for shift in (-BASIS_POINT, BASIS_POINT)
    )
    return (down - up) / 2


@dataclass(frozen=True)
class SpreadAssumption:
    spread: float
    """Spread anual (0.013 = 1,3%)."""
    daily_vol: float
    """Desvio padrao da variacao diaria do spread (0.0005 = 0,05 ponto percentual)."""
    source: str
    """Origem do valor; EXEMPLO marca os que precisam de revisao."""


class SpreadAssumptions:
    """Premissas por papel (escopo TICKER) ou por RATING, lidas de um CSV."""

    def __init__(self, path: str | Path | None = None):
        path = Path(path or os.environ.get("MRE_CREDIT_ASSUMPTIONS") or _DEFAULT_FILE)
        self._items: dict[tuple[str, str], SpreadAssumption] = {}
        try:
            with path.open(newline="", encoding="utf-8-sig") as file:
                for number, row in enumerate(csv.DictReader(file), start=2):
                    self._add(row, f"{path.name}, linha {number}")
        except OSError as exc:
            raise ValueError(f"premissas de credito nao encontradas: {path}") from exc

    def get(self, position: Position) -> SpreadAssumption:
        """Premissa do papel; se nao houver, a do rating (SEM_RATING quando vazio)."""
        by_ticker = self._items.get(("TICKER", position.ticker.upper()))
        if by_ticker is not None:
            return by_ticker
        rating = (position.rating or _NO_RATING).strip().upper()
        try:
            return self._items["RATING", rating]
        except KeyError:
            known = ", ".join(name for scope, name in self._items if scope == "RATING")
            raise ValueError(
                f"{position.ticker}: sem premissa de spread para o rating {rating} (ha: {known})"
            ) from None

    def _add(self, row: dict[str, str], where: str) -> None:
        try:
            key = row["scope"].strip().upper(), row["name"].strip().upper()
            item = SpreadAssumption(
                float(row["spread"]), float(row["daily_vol"]), row["source"].strip()
            )
        except (KeyError, AttributeError, TypeError, ValueError) as exc:
            raise ValueError(f"{where}: esperado scope,name,spread,daily_vol,source") from exc
        if key[0] not in ("TICKER", "RATING") or not key[1]:
            raise ValueError(f"{where}: scope deve ser TICKER ou RATING, com name preenchido")
        if not (MIN_SPREAD <= item.spread <= 0.5 and 0 <= item.daily_vol <= 0.1):
            raise ValueError(f"{where}: use decimais (1,3% = 0.013), com spread ate 0.5 e daily_vol ate 0.1")
        if key in self._items:
            raise ValueError(f"{where}: premissa repetida para {key[1]}")
        self._items[key] = item


def _projected_cdi(
    bond: CreditBond, curve, terms: np.ndarray, accrued_cdi: float
) -> np.ndarray:
    """Fator do CDI em cada periodo: o ja acumulado no primeiro e o projetado pela curva DI."""
    share = bond.rate if bond.index is DepositIndex.CDI else 1.0
    factors = curve.discount_factor(np.arange(terms[-1] + 1))
    daily = 1 + (factors[:-1] / factors[1:] - 1) * share
    cumulative = np.concatenate(([1.0], np.cumprod(daily)))[terms]
    growth = cumulative / np.concatenate(([1.0], cumulative[:-1]))
    # aproxima o percentual aplicado dia a dia; a 110% do CDI, difere cerca de 0,0002% por semestre
    growth[0] *= accrued_cdi**share
    return growth
