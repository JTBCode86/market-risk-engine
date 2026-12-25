"""Risco de debentures, CRI e CRA: juros pelo historico das curvas e spread pelas premissas.

O VaR de spread supoe que todos os papeis pioram juntos e se soma ao VaR de mercado, sem
diversificacao: e conservador. A perda por calote do emissor nao esta incluida.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from scipy.stats import norm

from market_risk_engine.credit import CreditBond, credit_bond_from_position
from market_risk_engine.credit_marking import CreditMark, CreditMarker, SpreadSource
from market_risk_engine.credit_spread import (
    SpreadAssumption,
    SpreadAssumptions,
    accrued_cdi_factor,
    price_credit,
    spread_dv01,
)
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.portfolio import Position
from market_risk_engine.portfolio_var import exposure_key
from market_risk_engine.rate_risk import BASIS_POINT, curve_dv01


@dataclass(frozen=True)
class CreditItem:
    ticker: str
    maturity: date
    price: float
    model_price: float | None
    """Preco unitario pelas curvas e pelo spread; None se a carteira nao informa `nominal`."""
    spread: float
    spread_source: SpreadSource
    spread_detail: str
    dv01: float
    """Perda da posicao em R$ se as curvas subirem 0,01 ponto percentual."""
    spread_dv01: float
    """Perda da posicao em R$ se o spread subir 0,01 ponto percentual."""
    spread_daily_vol: float
    """Desvio padrao da variacao diaria do spread, sempre da premissa."""
    spread_vol_source: str
    """Origem da premissa de oscilacao; EXEMPLO marca as que precisam de revisao."""


@dataclass(frozen=True)
class CreditHolding:
    """Posicao com contrato e premissa ja validados, antes de baixar dados."""

    position: Position
    bond: CreditBond
    assumption: SpreadAssumption


@dataclass(frozen=True)
class MarkedHolding:
    key: str
    item: CreditItem
    relative_change: Callable[..., float]
    """Variacao do valor com outras curvas e, se informado, um acrescimo no spread."""


def credit_holding(
    position: Position, assumptions: SpreadAssumptions, ref_date: date
) -> CreditHolding:
    bond = credit_bond_from_position(position)
    if bond.maturity <= ref_date:
        raise ValueError(f"{position.ticker}: titulo vencido em {bond.maturity}")
    return CreditHolding(position, bond, assumptions.get(position))


def mark_holding(
    holding: CreditHolding, curves: CurveSet, marker: CreditMarker, indexes: IndexProvider
) -> MarkedHolding:
    position, bond = holding.position, holding.bond
    mark: CreditMark = marker.mark(position, curves)
    accrued = accrued_cdi_factor(bond, curves.ref_date, indexes)

    # o nominal multiplica todos os pagamentos e se cancela na variacao
    base = price_credit(bond, curves, 1.0, mark.spread, accrued)

    def change(shocked: CurveSet, spread_shift: float = 0.0) -> float:
        return price_credit(bond, shocked, 1.0, mark.spread + spread_shift, accrued) / base - 1

    item = CreditItem(
        ticker=position.ticker,
        maturity=position.maturity,
        price=position.price,
        model_price=mark.model_price,
        spread=mark.spread,
        spread_source=mark.source,
        spread_detail=mark.detail,
        dv01=curve_dv01(change, curves) * position.market_value,
        spread_dv01=spread_dv01(bond, curves, 1.0, mark.spread, accrued)
        / base
        * position.market_value,
        spread_daily_vol=holding.assumption.daily_vol,
        spread_vol_source=holding.assumption.source,
    )
    return MarkedHolding(exposure_key(position), item, change)


def spread_var(holdings: Sequence[MarkedHolding], confidence: float, horizon_days: int) -> float:
    """VaR de spread em R$: soma das perdas dos papeis."""
    return float(sum(spread_by_paper(holdings, confidence, horizon_days).values()))


def spread_by_paper(
    holdings: Sequence[MarkedHolding], confidence: float, horizon_days: int
) -> dict[str, float]:
    """Perda de cada papel (`key`) em R$, com z desvios padrao.

    Compra e venda do mesmo papel se compensam; entre papeis diferentes, nao.
    """
    totals: dict[str, float] = {}
    for h in holdings:
        daily = h.item.spread_dv01 / BASIS_POINT * h.item.spread_daily_vol
        totals[h.key] = totals.get(h.key, 0.0) + daily
    scale = float(norm.ppf(confidence)) * math.sqrt(horizon_days)
    return {key: abs(value) * scale for key, value in totals.items()}
