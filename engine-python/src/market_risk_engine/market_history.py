"""Busca os dados de mercado e calcula a variacao diaria de cada posicao da carteira.

Na renda fixa, o "retorno" de cada dia e a variacao do titulo de hoje quando as curvas atuais
sofrem a mudanca observada naquele dia. Assim ela se soma a acoes e FIIs nas mesmas datas.
O credito privado entra da mesma forma, so com o risco de juros.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from functools import partial

import pandas as pd

from market_risk_engine.credit_marking import CreditMarker
from market_risk_engine.credit_spread import SpreadAssumptions
from market_risk_engine.credit_var import MarkedHolding, credit_holding, mark_holding
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import DAYS_PER_YEAR
from market_risk_engine.cvm_data import CvmPriceProvider
from market_risk_engine.fixed_income import instrument_from_position, relative_change
from market_risk_engine.fund_income import FundIncomeProvider
from market_risk_engine.greeks import MarkedOption, OptionItem, mark_option
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.market_data import PriceProvider
from market_risk_engine.market_index import MarketIndexProvider
from market_risk_engine.option_var import option_returns
from market_risk_engine.portfolio import CREDIT_TYPES, AssetType, Portfolio
from market_risk_engine.portfolio_var import exposure_key
from market_risk_engine.returns import clean_prices, compute_returns
from market_risk_engine.shocks import historical_scenarios
from market_risk_engine.treasury_curves import TreasuryCurveProvider

STOCK_TYPES = {AssetType.ACAO, AssetType.FII}
# o VaR historico de 99% exige 100 retornos, ou seja, 101 precos
MIN_PRICES = 101


@dataclass(frozen=True)
class MarketSources:
    prices: PriceProvider
    curves: TreasuryCurveProvider
    indexes: IndexProvider
    cvm: CvmPriceProvider
    market_index: MarketIndexProvider
    fund_income: FundIncomeProvider


@dataclass(frozen=True)
class MarketHistory:
    returns: pd.DataFrame
    """Variacao diaria de acoes, FIIs, titulos e credito; colunas = `exposure_key` ou ticker."""
    base: CurveSet | None = None
    """Curvas atuais; vazia se a carteira so tem acoes e FIIs."""
    rate_changes: dict[str, Callable[[CurveSet], float]] = field(default_factory=dict)
    """Variacao de cada titulo quando as curvas passam a ser outras."""
    credit: list[MarkedHolding] = field(default_factory=list)
    options: dict[str, MarkedOption] = field(default_factory=dict)
    option_items: list[OptionItem] = field(default_factory=list)
    """Um por posicao; `options` tem um por contrato."""
    option_rates: pd.DataFrame = field(default_factory=pd.DataFrame)
    """Juro de cada opcao em cada dia."""
    prices: pd.DataFrame = field(default_factory=pd.DataFrame)
    """Precos de acoes e FIIs nas datas usadas, inclusive a que antecede o primeiro retorno."""

    def changes(self, horizon_days: int | None) -> pd.DataFrame:
        """Variacao de todas as posicoes; ver `option_returns` para o sentido do prazo."""
        return self.returns.join(
            option_returns(self.options, self.returns, self.option_rates, horizon_days)
        )


@dataclass(frozen=True)
class DailyPnl:
    day: date
    pnl: float
    """Resultado em R$ da carteira de hoje com as variacoes daquele dia, sem o spread de credito."""


def load_history(
    portfolio: Portfolio, sources: MarketSources, start: date, end: date
) -> MarketHistory:
    """Variacoes entre `start` e `end` (inclusive), nas datas comuns a todas as fontes."""
    # valida os titulos antes de baixar qualquer dado
    instruments = {
        exposure_key(p): instrument_from_position(p)
        for p in portfolio.positions
        if p.asset_type is AssetType.RENDA_FIXA
    }
    credit_positions = [p for p in portfolio.positions if p.asset_type in CREDIT_TYPES]
    held_credit, marker = [], None
    if credit_positions:
        assumptions = SpreadAssumptions()
        held_credit = [credit_holding(p, assumptions, end) for p in credit_positions]
        marker = CreditMarker(sources.curves, sources.indexes, sources.cvm, assumptions)
    option_positions = [p for p in portfolio.positions if p.asset_type is AssetType.OPCAO]
    for position in option_positions:
        if position.maturity <= end:
            raise ValueError(f"{position.ticker}: opcao vencida em {position.maturity}")
    stocks = [p.ticker for p in portfolio.positions if p.asset_type in STOCK_TYPES]
    # sem repetir e na ordem da carteira
    tickers = list(dict.fromkeys(stocks + [p.underlying for p in option_positions]))

    prices = pd.DataFrame()
    if tickers:
        prices = sources.prices.get_prices(tickers, start, end)
        _check_prices(prices)
        prices = clean_prices(prices, min_obs=MIN_PRICES)
    if not (instruments or credit_positions or option_positions):
        return MarketHistory(compute_returns(prices, "simple"), prices=prices)

    history = {pd.Timestamp(c.ref_date): c for c in sources.curves.get_history(start, end)}
    dates = [d for d in history if not tickers or d in prices.index]
    if len(dates) < MIN_PRICES:
        raise ValueError(f"historico insuficiente (minimo {MIN_PRICES} datas): {len(dates)}")
    # mesmas datas para todos: cada variacao cobre o mesmo periodo
    curves = [history[d] for d in dates]
    # a base usa todos os titulos do dia; as variacoes, so os presentes no periodo inteiro
    base = sources.curves.get_curves(curves[-1].ref_date)
    shocked = historical_scenarios(curves, base)
    credit = [mark_holding(h, base, marker, sources.indexes) for h in held_credit]
    rate_changes = {
        key: partial(relative_change, instrument, base) for key, instrument in instruments.items()
    } | {m.key: m.relative_change for m in credit}
    index = pd.DatetimeIndex(dates[1:])
    returns = pd.DataFrame(
        {key: [change(s) for s in shocked] for key, change in rate_changes.items()}, index=index
    )
    if tickers:
        prices = prices.loc[dates]
        linear = compute_returns(prices, "simple")
        returns = linear.join(returns, how="inner")
    options, option_items = {}, []
    for position in option_positions:
        spot = position.underlying_price or float(prices[position.underlying].loc[dates[-1]])
        held = mark_option(position, spot, base.pre)
        option_items.append(held.item)
        options[exposure_key(position)] = held
    option_rates = pd.DataFrame(
        {key: [option_rate(held, s) for s in shocked] for key, held in options.items()},
        index=index,
    )
    return MarketHistory(
        returns, base, rate_changes, credit, options, option_items, option_rates, prices
    )


def option_rate(held: MarkedOption, curves: CurveSet) -> float:
    """Juro prefixado ate o vencimento da opcao."""
    return curves.pre.rate(round(held.years * DAYS_PER_YEAR))


def _check_prices(prices: pd.DataFrame) -> None:
    """Aponta quais ativos impedem o calculo, em vez de so contar as datas em comum."""
    counts = (prices > 0).sum()
    missing = [str(t) for t, n in counts.items() if n == 0]
    if missing:
        raise ValueError(f"tickers sem precos: {', '.join(missing)}")
    short = [f"{t} ({n})" for t, n in counts.items() if n < MIN_PRICES]
    if short:
        raise ValueError(f"historico insuficiente (minimo {MIN_PRICES} precos): {', '.join(short)}")
