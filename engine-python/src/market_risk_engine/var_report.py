"""Calculo de VaR de ponta a ponta: carteira -> precos -> retornos -> VaR."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import pandas as pd

from market_risk_engine.market_data import PriceProvider
from market_risk_engine.portfolio import Portfolio
from market_risk_engine.portfolio_var import (
    exposures,
    portfolio_historical_var,
    portfolio_parametric_var,
)
from market_risk_engine.returns import clean_prices, compute_returns

CONFIDENCES = (0.95, 0.99)
HORIZONS = (1, 10)
LOOKBACK_DAYS = 365
# o VaR historico de 99% exige 100 retornos, ou seja, 101 precos
MIN_PRICES = 101


@dataclass(frozen=True)
class VarItem:
    method: Literal["historical", "parametric"]
    confidence: float
    horizon_days: int
    amount: float
    pct: float


@dataclass(frozen=True)
class VarReport:
    market_value: float
    gross_exposure: float
    start: date
    end: date
    observations: int
    results: list[VarItem]


def compute_var_report(portfolio: Portfolio, provider: PriceProvider, end: date) -> VarReport:
    """VaR historico e parametrico com um ano de precos ate `end` (inclusive)."""
    exposure = exposures(portfolio)
    prices = provider.get_prices(list(exposure.index), end - timedelta(days=LOOKBACK_DAYS), end)
    _check_history(prices)
    returns = compute_returns(clean_prices(prices, min_obs=MIN_PRICES), "simple")

    results = []
    for method, compute in (
        ("historical", portfolio_historical_var),
        ("parametric", portfolio_parametric_var),
    ):
        for confidence in CONFIDENCES:
            for horizon in HORIZONS:
                var = compute(portfolio, returns, confidence, horizon)
                results.append(VarItem(method, confidence, horizon, var.amount, var.pct))
    return VarReport(
        market_value=portfolio.market_value,
        gross_exposure=float(exposure.abs().sum()),
        start=returns.index[0].date(),
        end=returns.index[-1].date(),
        observations=len(returns),
        results=results,
    )


def _check_history(prices: pd.DataFrame) -> None:
    """Aponta quais ativos impedem o calculo, em vez de so contar as datas em comum."""
    counts = (prices > 0).sum()
    missing = [str(t) for t, n in counts.items() if n == 0]
    if missing:
        raise ValueError(f"tickers sem precos: {', '.join(missing)}")
    short = [f"{t} ({n})" for t, n in counts.items() if n < MIN_PRICES]
    if short:
        raise ValueError(f"historico insuficiente (minimo {MIN_PRICES} precos): {', '.join(short)}")
