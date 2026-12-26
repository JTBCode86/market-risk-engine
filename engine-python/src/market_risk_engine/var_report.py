"""Calculo de VaR de ponta a ponta: carteira -> precos e curvas -> retornos -> VaR.

As variacoes de cada posicao vem de `market_history`; o risco de spread de credito e somado no fim.
As opcoes sao recalculadas em cada cenario no VaR historico e no Monte Carlo; no parametrico,
usam delta e rho. O Monte Carlo simula variacoes normais com a covariancia do mesmo ano de dados.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

import pandas as pd

from market_risk_engine.class_var import (
    ClassExposure,
    ClassVarItem,
    class_exposures,
    class_var,
)
from market_risk_engine.credit_var import CreditItem, spread_var
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.fixed_income import (
    instrument_from_position,
    model_price,
    relative_change,
)
from market_risk_engine.greeks import OptionItem
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.liquidity import LiquidityReport, liquidity_report
from market_risk_engine.market_history import (
    DailyPnl,
    MarketHistory,
    MarketSources,
    load_history,
    option_rate,
)
from market_risk_engine.monte_carlo import simulate_changes
from market_risk_engine.option_var import full_change
from market_risk_engine.portfolio import AssetType, Portfolio, Position
from market_risk_engine.portfolio_var import (
    Method,
    exposures,
    market_var,
    portfolio_historical_var,
)
from market_risk_engine.rate_risk import BASIS_POINT, curve_dv01
from market_risk_engine.risk_contribution import ContributionItem, contributions
from market_risk_engine.shocks import standard_scenarios
from market_risk_engine.var import normal_cvar_ratio

CONFIDENCES = (0.95, 0.99)
HORIZONS = (1, 10)
LOOKBACK_DAYS = 365
VOL_SHOCK = 0.25


@dataclass(frozen=True)
class VarItem:
    method: Method
    confidence: float
    horizon_days: int
    amount: float
    """Total: `market_amount` + `spread_amount`."""
    pct: float
    market_amount: float
    """Acoes, FIIs, opcoes e juros, inclusive os juros do credito privado."""
    spread_amount: float
    """Spread de credito, sempre parametrico e com as premissas; nao inclui calote."""
    diversification: float
    """Soma dos VaR das classes menos o total: o quanto o risco cai porque elas nao perdem juntas.

    No historico e no Monte Carlo pode ser negativa: o VaR por quantil nem sempre diversifica.
    """
    cvar: float
    """CVaR (Expected Shortfall): perda media nos casos alem do VaR, com o spread de credito."""
    cvar_pct: float
    market_cvar: float
    """Parte de `cvar` sem o spread de credito, como `market_amount`."""
    with_liquidity: float | None
    """`amount` mais o custo de sair; nulo sem cotacoes, e parcial se `liquidity.coverage` < 1."""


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
    """Ganho (+) ou perda (-) em R$ da renda fixa, do credito e das opcoes.

    Choque de 1 ponto percentual nos juros ou, em `vol_up` e `vol_down`, de 25% da volatilidade
    de cada opcao (de 40% para 50%, por exemplo).
    """


@dataclass(frozen=True)
class OptionVarItem:
    """VaR de mercado da carteira inteira, com quatro tratamentos das opcoes."""

    confidence: float
    horizon_days: int
    full_revaluation: float
    """Historico, recalculando as opcoes: e o que vale em `results`."""
    delta_historical: float
    """Historico, so com delta e rho: a diferenca para o anterior e o efeito da curvatura."""
    delta_normal: float
    """Parametrico, so com delta e rho: tambem supoe retornos normais."""
    monte_carlo: float
    """Retornos normais simulados, recalculando as opcoes: a diferenca para o anterior e o efeito
    da curvatura, mais um pequeno erro de amostragem."""


@dataclass(frozen=True)
class VarReport:
    market_value: float
    gross_exposure: float
    start: date
    end: date
    observations: int
    results: list[VarItem]
    classes: list[ClassExposure]
    by_class: list[ClassVarItem]
    """VaR de cada classe isolada; uma acao e a opcao que a protege ficam em classes separadas."""
    contributions: list[ContributionItem]
    fixed_income: list[FixedIncomeItem]
    credit: list[CreditItem]
    scenarios: list[ScenarioItem]
    options: list[OptionItem]
    option_var: list[OptionVarItem]
    daily: list[DailyPnl]
    """Os dias do VaR historico de 1 dia: `market_amount` e `market_cvar` saem deles."""
    liquidity: LiquidityReport
    """Custo de encerrar as posicoes pelos precos de compra e de venda."""


def compute_var_report(portfolio: Portfolio, sources: MarketSources, end: date) -> VarReport:
    """VaR historico, parametrico e Monte Carlo com um ano de dados ate `end` (inclusive)."""
    exposure = exposures(portfolio)
    market = load_history(portfolio, sources, end - timedelta(days=LOOKBACK_DAYS), end)
    returns = market.returns
    gross = float(exposure.abs().sum())
    liquidity = liquidity_report(portfolio, sources.curves, end)
    results = []
    # na aproximacao linear, as variacoes das opcoes sao as mesmas em qualquer prazo
    by_delta = market.changes(None)
    simulated = _simulate(market)
    by_method: dict[Method, dict[int, pd.DataFrame]] = {
        "historical": {h: market.changes(h) for h in HORIZONS},
        "parametric": dict.fromkeys(HORIZONS, by_delta),
        "monte_carlo": {h: simulated.changes(h) for h in HORIZONS},
    }
    by_class = class_var(portfolio, by_method, market.credit, CONFIDENCES)
    for method, by_horizon in by_method.items():
        for confidence in CONFIDENCES:
            for horizon in HORIZONS:
                var = market_var(method, portfolio, by_horizon[horizon], confidence, horizon)
                spread = spread_var(market.credit, confidence, horizon)
                total = var.amount + spread
                # o spread e normal; somar os CVaR, como os VaR, e conservador
                cvar = var.cvar + spread * normal_cvar_ratio(confidence)
                alone = sum(
                    c.amount
                    for c in by_class
                    if (c.method, c.confidence, c.horizon_days) == (method, confidence, horizon)
                )
                results.append(
                    VarItem(
                        method=method,
                        confidence=confidence,
                        horizon_days=horizon,
                        amount=total,
                        pct=total / gross,
                        market_amount=var.amount,
                        spread_amount=spread,
                        diversification=alone - total,
                        cvar=cvar,
                        cvar_pct=cvar / gross,
                        market_cvar=var.cvar,
                        with_liquidity=(
                            None if liquidity.cost is None else total + liquidity.cost
                        ),
                    )
                )
    daily = by_method["historical"][1][list(exposure.index)] @ exposure
    return VarReport(
        market_value=portfolio.market_value,
        gross_exposure=gross,
        start=returns.index[0].date(),
        end=returns.index[-1].date(),
        observations=len(returns),
        results=results,
        classes=class_exposures(portfolio),
        by_class=by_class,
        contributions=contributions(portfolio, by_method, market.credit, CONFIDENCES),
        fixed_income=[
            _fixed_income_item(p, market.base, sources.indexes)
            for p in portfolio.positions
            if p.asset_type is AssetType.RENDA_FIXA
        ],
        credit=[m.item for m in market.credit],
        scenarios=_scenarios(exposure, market) if market.base else [],
        options=market.option_items,
        option_var=_option_var(portfolio, by_delta, results) if market.options else [],
        daily=[DailyPnl(d.date(), float(pnl)) for d, pnl in daily.items()],
        liquidity=liquidity,
    )


def _simulate(market: MarketHistory) -> MarketHistory:
    """Troca os dias observados por cenarios simulados em conjunto, inclusive o juro das opcoes."""
    if not market.options:
        return replace(market, returns=simulate_changes(market.returns))
    rates = market.option_rates.loc[market.returns.index]
    joint = simulate_changes(pd.concat({"assets": market.returns, "rates": rates}, axis=1))
    # a simulacao da a variacao do juro; a opcao precisa do nivel
    level = pd.Series({key: held.rate for key, held in market.options.items()})
    return replace(market, returns=joint["assets"], option_rates=joint["rates"] + level)


def _scenarios(exposure: pd.Series, market: MarketHistory) -> list[ScenarioItem]:
    options = market.options
    items = []
    for name, curves in standard_scenarios(market.base).items():
        pnl = sum(exposure[key] * change(curves) for key, change in market.rate_changes.items())
        pnl += sum(
            exposure[key] * full_change(held, 0.0, option_rate(held, curves))
            for key, held in options.items()
        )
        items.append(ScenarioItem(name, pnl))
    if options:
        for name, factor in (("vol_up", 1 + VOL_SHOCK), ("vol_down", 1 - VOL_SHOCK)):
            pnl = sum(
                exposure[key] * full_change(held, 0.0, held.rate, factor)
                for key, held in options.items()
            )
            items.append(ScenarioItem(name, pnl))
    return items


def _option_var(
    portfolio: Portfolio, by_delta: pd.DataFrame, results: list[VarItem]
) -> list[OptionVarItem]:
    amounts = {(r.method, r.confidence, r.horizon_days): r.market_amount for r in results}
    return [
        OptionVarItem(
            confidence=confidence,
            horizon_days=horizon,
            full_revaluation=amounts["historical", confidence, horizon],
            delta_historical=portfolio_historical_var(
                portfolio, by_delta, confidence, horizon
            ).amount,
            delta_normal=amounts["parametric", confidence, horizon],
            monte_carlo=amounts["monte_carlo", confidence, horizon],
        )
        for confidence in CONFIDENCES
        for horizon in HORIZONS
    ]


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
