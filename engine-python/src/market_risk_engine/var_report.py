"""Calculo de VaR de ponta a ponta: carteira -> precos e curvas -> retornos -> VaR.

Na renda fixa, o "retorno" de cada dia e a variacao do titulo de hoje quando as curvas atuais
sofrem a mudanca observada naquele dia. Assim ela se soma a acoes e FIIs nas mesmas datas.
O credito privado entra da mesma forma no risco de juros; o risco de spread e somado no fim.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial
from typing import Literal

import pandas as pd

from market_risk_engine.credit_marking import CreditMarker
from market_risk_engine.credit_spread import SpreadAssumptions
from market_risk_engine.credit_var import (
    CreditItem,
    credit_holding,
    mark_holding,
    spread_var,
)
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.cvm_data import CvmPriceProvider
from market_risk_engine.fixed_income import (
    instrument_from_position,
    model_price,
    relative_change,
)
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.market_data import PriceProvider
from market_risk_engine.portfolio import CREDIT_TYPES, AssetType, Portfolio, Position
from market_risk_engine.portfolio_var import (
    exposure_key,
    exposures,
    portfolio_historical_var,
    portfolio_parametric_var,
)
from market_risk_engine.rate_risk import BASIS_POINT, curve_dv01
from market_risk_engine.returns import clean_prices, compute_returns
from market_risk_engine.shocks import historical_scenarios, standard_scenarios
from market_risk_engine.treasury_curves import TreasuryCurveProvider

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
    """Total: `market_amount` + `spread_amount`."""
    pct: float
    market_amount: float
    """Acoes, FIIs e juros, inclusive os juros do credito privado."""
    spread_amount: float
    """Spread de credito, sempre parametrico e com as premissas; nao inclui calote."""


@dataclass(frozen=True)
class FixedIncomeItem:
    ticker: str
    maturity: date
    price: float
    model_price: float
    """Preco unitario marcado a mercado pelas curvas."""
    dv01: float
    """Perda da posicao em R$ se as curvas subirem 0,01 ponto percentual."""
    duration: float
    """Queda percentual do valor para cada 1 ponto percentual de alta nas curvas."""


@dataclass(frozen=True)
class ScenarioItem:
    name: str
    pnl: float
    """Ganho (+) ou perda (-) da renda fixa e do credito em R$, com choque de 1 ponto percentual."""


@dataclass(frozen=True)
class VarReport:
    market_value: float
    gross_exposure: float
    start: date
    end: date
    observations: int
    results: list[VarItem]
    fixed_income: list[FixedIncomeItem]
    credit: list[CreditItem]
    scenarios: list[ScenarioItem]


def compute_var_report(
    portfolio: Portfolio,
    provider: PriceProvider,
    end: date,
    curve_provider: TreasuryCurveProvider,
    index_provider: IndexProvider,
    cvm_provider: CvmPriceProvider,
) -> VarReport:
    """VaR historico e parametrico com um ano de dados ate `end` (inclusive)."""
    exposure = exposures(portfolio)
    bonds = [p for p in portfolio.positions if p.asset_type == AssetType.RENDA_FIXA]
    # valida os titulos antes de baixar qualquer dado
    instruments = {exposure_key(p): instrument_from_position(p) for p in bonds}
    credit_positions = [p for p in portfolio.positions if p.asset_type in CREDIT_TYPES]
    held_credit, marker = [], None
    if credit_positions:
        assumptions = SpreadAssumptions()
        held_credit = [credit_holding(p, assumptions, end) for p in credit_positions]
        marker = CreditMarker(curve_provider, index_provider, cvm_provider, assumptions)
    rate_sensitive = instruments.keys() | {exposure_key(p) for p in credit_positions}
    tickers = [key for key in exposure.index if key not in rate_sensitive]
    start = end - timedelta(days=LOOKBACK_DAYS)

    prices = pd.DataFrame()
    if tickers:
        prices = provider.get_prices(tickers, start, end)
        _check_history(prices)
        prices = clean_prices(prices, min_obs=MIN_PRICES)
    fixed_income, marked, scenarios = [], [], []
    if rate_sensitive:
        history = {pd.Timestamp(c.ref_date): c for c in curve_provider.get_history(start, end)}
        dates = [d for d in history if not tickers or d in prices.index]
        if len(dates) < MIN_PRICES:
            raise ValueError(f"historico insuficiente (minimo {MIN_PRICES} datas): {len(dates)}")
        # mesmas datas para todos: cada variacao cobre o mesmo periodo
        curves = [history[d] for d in dates]
        # a base usa todos os titulos do dia; as variacoes, so os presentes no ano inteiro
        base = curve_provider.get_curves(curves[-1].ref_date)
        shocked = historical_scenarios(curves, base)
        marked = [mark_holding(h, base, marker, index_provider) for h in held_credit]
        changes = {
            key: partial(relative_change, instrument, base)
            for key, instrument in instruments.items()
        } | {m.key: m.relative_change for m in marked}
        returns = pd.DataFrame(
            {key: [change(s) for s in shocked] for key, change in changes.items()},
            index=pd.DatetimeIndex(dates[1:]),
        )
        if tickers:
            linear = compute_returns(prices.loc[dates], "simple")
            returns = linear.join(returns, how="inner")
        fixed_income = [_fixed_income_item(p, base, index_provider) for p in bonds]
        scenarios = [
            ScenarioItem(name, sum(exposure[key] * change(s) for key, change in changes.items()))
            for name, s in standard_scenarios(base).items()
        ]
    else:
        returns = compute_returns(prices, "simple")

    gross = float(exposure.abs().sum())
    results = []
    for method, compute in (
        ("historical", portfolio_historical_var),
        ("parametric", portfolio_parametric_var),
    ):
        for confidence in CONFIDENCES:
            for horizon in HORIZONS:
                var = compute(portfolio, returns, confidence, horizon)
                spread = spread_var(marked, confidence, horizon)
                total = var.amount + spread
                results.append(
                    VarItem(method, confidence, horizon, total, total / gross, var.amount, spread)
                )
    return VarReport(
        market_value=portfolio.market_value,
        gross_exposure=gross,
        start=returns.index[0].date(),
        end=returns.index[-1].date(),
        observations=len(returns),
        results=results,
        fixed_income=fixed_income,
        credit=[m.item for m in marked],
        scenarios=scenarios,
    )


def _fixed_income_item(
    position: Position, curves: CurveSet, index_provider: IndexProvider
) -> FixedIncomeItem:
    instrument = instrument_from_position(position)
    dv01 = curve_dv01(lambda c: relative_change(instrument, curves, c), curves)
    return FixedIncomeItem(
        ticker=position.ticker,
        maturity=position.maturity,
        price=position.price,
        model_price=model_price(instrument, position.price, curves, index_provider),
        dv01=dv01 * position.market_value,
        duration=dv01 / BASIS_POINT,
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
