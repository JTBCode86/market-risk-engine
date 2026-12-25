"""Calculo de VaR de ponta a ponta: carteira -> precos e curvas -> retornos -> VaR.

Na renda fixa, o "retorno" de cada dia e a variacao do titulo de hoje quando as curvas atuais
sofrem a mudanca observada naquele dia. Assim ela se soma a acoes e FIIs nas mesmas datas.
O credito privado entra da mesma forma no risco de juros; o risco de spread e somado no fim.
As opcoes sao recalculadas em cada cenario no VaR historico e no Monte Carlo; no parametrico,
usam delta e rho. O Monte Carlo simula variacoes normais com a covariancia do mesmo ano de dados.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial

import pandas as pd

from market_risk_engine.class_var import (
    ClassExposure,
    ClassVarItem,
    class_exposures,
    class_var,
)
from market_risk_engine.credit_marking import CreditMarker
from market_risk_engine.credit_spread import SpreadAssumptions
from market_risk_engine.credit_var import (
    CreditItem,
    credit_holding,
    mark_holding,
    spread_var,
)
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import DAYS_PER_YEAR
from market_risk_engine.cvm_data import CvmPriceProvider
from market_risk_engine.fixed_income import (
    instrument_from_position,
    model_price,
    relative_change,
)
from market_risk_engine.greeks import MarkedOption, OptionItem, mark_option
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.market_data import PriceProvider
from market_risk_engine.monte_carlo import simulate_changes
from market_risk_engine.option_var import full_change, option_returns
from market_risk_engine.portfolio import CREDIT_TYPES, AssetType, Portfolio, Position
from market_risk_engine.portfolio_var import (
    Method,
    exposure_key,
    exposures,
    market_var,
    portfolio_historical_var,
)
from market_risk_engine.rate_risk import BASIS_POINT, curve_dv01
from market_risk_engine.returns import clean_prices, compute_returns
from market_risk_engine.risk_contribution import ContributionItem, contributions
from market_risk_engine.shocks import historical_scenarios, standard_scenarios
from market_risk_engine.treasury_curves import TreasuryCurveProvider
from market_risk_engine.var import normal_cvar_ratio

CONFIDENCES = (0.95, 0.99)
HORIZONS = (1, 10)
LOOKBACK_DAYS = 365
_STOCK_TYPES = {AssetType.ACAO, AssetType.FII}
# o VaR historico de 99% exige 100 retornos, ou seja, 101 precos
MIN_PRICES = 101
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
    option_positions = [p for p in portfolio.positions if p.asset_type is AssetType.OPCAO]
    for position in option_positions:
        if position.maturity <= end:
            raise ValueError(f"{position.ticker}: opcao vencida em {position.maturity}")
    stocks = [p.ticker for p in portfolio.positions if p.asset_type in _STOCK_TYPES]
    # sem repetir e na ordem da carteira
    tickers = list(dict.fromkeys(stocks + [p.underlying for p in option_positions]))
    start = end - timedelta(days=LOOKBACK_DAYS)

    prices = pd.DataFrame()
    if tickers:
        prices = provider.get_prices(tickers, start, end)
        _check_history(prices)
        prices = clean_prices(prices, min_obs=MIN_PRICES)
    fixed_income, marked, scenarios, option_items = [], [], [], []
    options: dict[str, MarkedOption] = {}
    option_rates = pd.DataFrame()
    if bonds or credit_positions or option_positions:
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
        for position in option_positions:
            spot = position.underlying_price or float(prices[position.underlying].loc[dates[-1]])
            held = mark_option(position, spot, base.pre)
            option_items.append(held.item)
            options[exposure_key(position)] = held
        option_rates = pd.DataFrame(
            {key: [_rate(held, s) for s in shocked] for key, held in options.items()},
            index=pd.DatetimeIndex(dates[1:]),
        )
        scenarios = _scenarios(exposure, base, changes, options)
    else:
        returns = compute_returns(prices, "simple")

    gross = float(exposure.abs().sum())
    results = []
    # na aproximacao linear, as variacoes das opcoes sao as mesmas em qualquer prazo
    by_delta = returns.join(option_returns(options, returns, option_rates, None))
    simulated, simulated_rates = _simulate(returns, option_rates, options)
    by_method: dict[Method, dict[int, pd.DataFrame]] = {
        "historical": _revalued(options, returns, option_rates),
        "parametric": dict.fromkeys(HORIZONS, by_delta),
        "monte_carlo": _revalued(options, simulated, simulated_rates),
    }
    by_class = class_var(portfolio, by_method, marked, CONFIDENCES)
    for method, by_horizon in by_method.items():
        for confidence in CONFIDENCES:
            for horizon in HORIZONS:
                var = market_var(method, portfolio, by_horizon[horizon], confidence, horizon)
                market = var.amount
                spread = spread_var(marked, confidence, horizon)
                total = market + spread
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
                        market_amount=market,
                        spread_amount=spread,
                        diversification=alone - total,
                        cvar=cvar,
                        cvar_pct=cvar / gross,
                    )
                )
    return VarReport(
        market_value=portfolio.market_value,
        gross_exposure=gross,
        start=returns.index[0].date(),
        end=returns.index[-1].date(),
        observations=len(returns),
        results=results,
        classes=class_exposures(portfolio),
        by_class=by_class,
        contributions=contributions(portfolio, by_method, marked, CONFIDENCES),
        fixed_income=fixed_income,
        credit=[m.item for m in marked],
        scenarios=scenarios,
        options=option_items,
        option_var=_option_var(portfolio, by_delta, results) if options else [],
    )


def _simulate(
    returns: pd.DataFrame, rates: pd.DataFrame, options: dict[str, MarkedOption]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cenarios simulados em conjunto: variacao dos ativos e juro de cada opcao."""
    if rates.empty:
        return simulate_changes(returns), rates
    rates = rates.loc[returns.index]
    joint = simulate_changes(pd.concat({"assets": returns, "rates": rates}, axis=1))
    # a simulacao da a variacao do juro; a opcao precisa do nivel
    return joint["assets"], joint["rates"] + pd.Series({k: o.rate for k, o in options.items()})


def _revalued(
    options: dict[str, MarkedOption], returns: pd.DataFrame, rates: pd.DataFrame
) -> dict[int, pd.DataFrame]:
    return {h: returns.join(option_returns(options, returns, rates, h)) for h in HORIZONS}


def _rate(held: MarkedOption, curves: CurveSet) -> float:
    return curves.pre.rate(round(held.years * DAYS_PER_YEAR))


def _scenarios(
    exposure: pd.Series,
    base: CurveSet,
    changes: dict[str, Callable[[CurveSet], float]],
    options: dict[str, MarkedOption],
) -> list[ScenarioItem]:
    items = []
    for name, curves in standard_scenarios(base).items():
        pnl = sum(exposure[key] * change(curves) for key, change in changes.items())
        pnl += sum(
            exposure[key] * full_change(held, 0.0, _rate(held, curves))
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


def _check_history(prices: pd.DataFrame) -> None:
    """Aponta quais ativos impedem o calculo, em vez de so contar as datas em comum."""
    counts = (prices > 0).sum()
    missing = [str(t) for t, n in counts.items() if n == 0]
    if missing:
        raise ValueError(f"tickers sem precos: {', '.join(missing)}")
    short = [f"{t} ({n})" for t, n in counts.items() if n < MIN_PRICES]
    if short:
        raise ValueError(f"historico insuficiente (minimo {MIN_PRICES} precos): {', '.join(short)}")
