"""VaR de cada classe de ativo, como se ela fosse a carteira inteira."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import pandas as pd

from market_risk_engine.credit_var import MarkedHolding, spread_var
from market_risk_engine.portfolio import AssetType, Portfolio
from market_risk_engine.portfolio_var import Method, exposure_key, market_var, net_exposures
from market_risk_engine.var import normal_cvar_ratio


@dataclass(frozen=True)
class ClassVarItem:
    asset_class: AssetType
    method: Method
    confidence: float
    horizon_days: int
    amount: float
    """Total: `market_amount` + `spread_amount`."""
    pct: float
    """Sobre a exposicao bruta da classe, e nao da carteira."""
    market_amount: float
    spread_amount: float
    cvar: float
    """Perda media nos casos alem do VaR, com o spread de credito."""


@dataclass(frozen=True)
class ClassExposure:
    asset_class: AssetType
    market_value: float
    gross_exposure: float


def split_by_class(portfolio: Portfolio) -> dict[AssetType, Portfolio]:
    """Uma carteira por classe presente, na ordem de `AssetType`."""
    groups = {
        asset_class: [p for p in portfolio.positions if p.asset_type is asset_class]
        for asset_class in AssetType
    }
    return {c: Portfolio(positions=positions) for c, positions in groups.items() if positions}


def class_exposures(portfolio: Portfolio) -> list[ClassExposure]:
    return [
        ClassExposure(asset_class, part.market_value, float(net_exposures(part).abs().sum()))
        for asset_class, part in split_by_class(portfolio).items()
    ]


def class_var(
    portfolio: Portfolio,
    changes: Mapping[Method, Mapping[int, pd.DataFrame]],
    credit: Sequence[MarkedHolding],
    confidences: Iterable[float],
) -> list[ClassVarItem]:
    """VaR isolado de cada classe.

    `changes` traz, por metodo e prazo, as mesmas variacoes usadas no VaR da carteira.
    """
    items = []
    for asset_class, part in split_by_class(portfolio).items():
        gross = float(net_exposures(part).abs().sum())
        keys = {exposure_key(p) for p in part.positions}
        papers = [holding for holding in credit if holding.key in keys]
        for method, by_horizon in changes.items():
            for confidence in confidences:
                for horizon, returns in by_horizon.items():
                    # compras e vendas iguais se anulam: nao ha o que perder
                    market = tail = 0.0
                    if gross:
                        var = market_var(method, part, returns, confidence, horizon)
                        market, tail = var.amount, var.cvar
                    spread = spread_var(papers, confidence, horizon)
                    total = market + spread
                    pct = total / gross if gross else 0.0
                    items.append(
                        ClassVarItem(
                            asset_class=asset_class,
                            method=method,
                            confidence=confidence,
                            horizon_days=horizon,
                            amount=total,
                            pct=pct,
                            market_amount=market,
                            spread_amount=spread,
                            cvar=tail + spread * normal_cvar_ratio(confidence),
                        )
                    )
    return items
