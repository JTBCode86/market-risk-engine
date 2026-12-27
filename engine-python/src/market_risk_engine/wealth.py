"""Quanto a carteira de hoje teria rendido com aportes mensais, contra o mesmo dinheiro na Selic.

Entram acoes, FIIs e renda fixa (fixed_income_history.py); opcoes e credito nao tem historico de
precos. No fechamento do primeiro
pregao de cada mes entra o aporte e a carteira volta aos pesos de hoje; no resto do mes, os pesos
andam com os precos. Custos e impostos ficam de fora.

O preco ajustado ja traz os proventos. Com precos puros, a renda e a amortizacao dos FIIs, da CVM,
sao reinvestidas no proprio fundo, e os proventos das acoes, do CSV do usuario, na propria acao.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from market_risk_engine.bonds import Bond
from market_risk_engine.deposits import Deposit
from market_risk_engine.dividends import Dividend, parse_dividends, reinvested
from market_risk_engine.fixed_income import bond_from_name, instrument_from_position
from market_risk_engine.fixed_income_history import accrued_levels, bond_levels
from market_risk_engine.fund_income import FundIncome, shift_month
from market_risk_engine.market_data import PriceRouter, is_demo
from market_risk_engine.market_history import STOCK_TYPES, MarketSources
from market_risk_engine.portfolio import AssetType, Portfolio, Position
from market_risk_engine.portfolio_var import exposure_key
from market_risk_engine.returns import clean_prices

# feriados e fins de semana no comeco do periodo nao contam como falta de historico
START_TOLERANCE = pd.Timedelta(days=10)
HELD_TYPES = STOCK_TYPES | {AssetType.RENDA_FIXA}


@dataclass(frozen=True)
class AppliedProxy:
    ticker: str
    proxy: str
    until: date
    """Primeiro preco do proprio ativo: antes dele, valem as variacoes do substituto."""


@dataclass(frozen=True)
class AddedIncome:
    """Um FII com preco puro que teve a renda da CVM somada."""

    ticker: str
    months: int
    """Meses com renda ou amortizacao somada."""
    gaps: int
    """Meses sem um valor confiavel, que contaram como zero."""


@dataclass(frozen=True)
class AddedDividends:
    """Uma acao com preco puro que teve os proventos informados somados."""

    ticker: str
    payments: int
    """Proventos com a data com dentro do historico de precos."""


@dataclass(frozen=True)
class Drawdown:
    """A maior queda desde um pico, sem o efeito dos aportes."""

    pct: float
    peak: date
    trough: date
    recovered: date | None
    """Primeiro dia de volta ao pico; vazio se ainda nao voltou."""


@dataclass(frozen=True)
class WealthDay:
    day: date
    value: float
    invested: float
    """Valor inicial mais os aportes feitos ate o dia."""
    selic: float
    """O mesmo dinheiro, nas mesmas datas, rendendo a Selic."""
    drawdown: float
    """Distancia do ultimo pico, como fracao: -0.1 e 10% abaixo."""


@dataclass(frozen=True)
class WealthReport:
    start: date
    end: date
    initial: float
    monthly: float
    contributions: int
    invested: float
    final: float
    selic_final: float
    total_return: float
    """Rendimento da carteira no periodo, sem o efeito dos aportes."""
    selic_return: float
    max_drawdown: Drawdown | None
    """Vazio se a carteira nunca caiu."""
    weights: dict[str, float]
    excluded: list[str]
    """Posicoes que ficaram de fora do calculo."""
    proxies: list[AppliedProxy]
    without_income: list[str]
    """Ativos com precos sem ajuste: os proventos deles nao entram no resultado."""
    income_added: list[AddedIncome]
    dividends_added: list[AddedDividends]
    dividends_in_price: list[str]
    """Acoes com proventos informados que nao foram somados: o preco ajustado ja os traz."""
    at_market: list[str]
    """Titulos publicos, pelo preco de venda do Tesouro Direto, com os juros reinvestidos."""
    contracted: list[str]
    """CDB, LCI e LCA, pela taxa contratada de hoje em todo o periodo e com a Selic como CDI."""
    daily: list[WealthDay]


def compute_wealth(
    portfolio: Portfolio,
    sources: MarketSources,
    end: date,
    *,
    months: int = 12,
    monthly: float = 0.0,
    initial: float | None = None,
    proxies: str | None = None,
    csv_adjusted: bool | None = None,
    dividends_csv: str | None = None,
) -> WealthReport:
    """`initial` vazio usa o valor atual das posicoes; `proxies` e como `NOVO3=ANTIGO3`."""
    informed = parse_dividends(dividends_csv) if dividends_csv else []
    amounts, instruments = _amounts(portfolio)
    bonds = {name: item for name, item in instruments.items() if isinstance(item, Bond)}
    deposits = {name: item for name, item in instruments.items() if isinstance(item, Deposit)}
    for name, item in instruments.items():
        if item.maturity <= end:
            raise ValueError(f"{name}: titulo vencido em {item.maturity}")
    substitutes = parse_proxies(proxies, set(amounts.index) - deposits.keys())
    stocks = [name for name in amounts.index if name not in instruments]
    names = [*stocks, *(proxy for name, proxy in substitutes.items() if name in stocks)]
    names = list(dict.fromkeys(names))
    unadjusted = _unadjusted(sources, names, csv_adjusted) if names else []

    start = pd.Timestamp(end) - pd.DateOffset(months=months)
    raw, added = pd.DataFrame(), []
    by_stock = _stock_dividends(portfolio, substitutes, informed)
    stocks_added: list[AddedDividends] = []
    if names:
        raw = sources.prices.get_prices(names, start.date(), end).sort_index()
        raw = raw.where(raw > 0)
        for ticker in [t for t in unadjusted if t in by_stock]:
            raw[ticker], payments = reinvested(raw[ticker].dropna(), by_stock[ticker])
            stocks_added.append(AddedDividends(ticker, payments))
        funds = _raw_funds(portfolio, substitutes, unadjusted)
        raw, added = _reinvest_income(raw, sources, funds, start.date(), end)
    # sem acoes, os dias sao os do Tesouro, mesmo que a carteira so tenha CDBs
    if bonds or not names:
        published = _bond_columns(sources, bonds, substitutes, start.date(), end)
        raw = raw.join(published, how="inner") if names else published
        if raw.index.empty:
            raise ValueError("os precos das acoes e os do Tesouro nao tem datas em comum")
    if deposits:
        days = [day.date() for day in raw.index]
        raw = raw.assign(
            **{name: accrued_levels(d, days, sources.indexes) for name, d in deposits.items()}
        )
    with_income = {item.ticker for item in [*added, *stocks_added]}
    prices, applied = _fill_start(raw, list(amounts.index), substitutes, start)
    prices = clean_prices(prices, min_obs=2).dropna(how="any")

    weights = amounts / amounts.sum()
    days = prices.index
    month = days.to_period("M")
    # o primeiro pregao de cada mes, menos o do inicio, que ja recebe o valor inicial
    new_month = np.r_[False, month[1:] != month[:-1]]
    index = _rebalanced_index(prices.to_numpy(), weights.to_numpy(), new_month)
    selic = np.array(sources.indexes.selic_levels([d.date() for d in days]))
    selic = selic / selic[0]

    first = float(amounts.sum()) if initial is None else initial
    flows = np.where(new_month, monthly, 0.0)
    flows[0] = first
    # cada aporte rende o que o indice subiu desde a data dele
    value, saved = (level * np.cumsum(flows / level) for level in (index, selic))
    invested = np.cumsum(flows)
    drawdown = index / np.maximum.accumulate(index) - 1
    used = {*amounts.index, *(p.proxy for p in applied)}
    return WealthReport(
        start=days[0].date(),
        end=days[-1].date(),
        initial=first,
        monthly=monthly,
        contributions=int(new_month.sum()) if monthly else 0,
        invested=float(invested[-1]),
        final=float(value[-1]),
        selic_final=float(saved[-1]),
        total_return=float(index[-1] - 1),
        selic_return=float(selic[-1] - 1),
        max_drawdown=_max_drawdown(index, drawdown, days),
        weights={str(t): float(w) for t, w in weights.items()},
        excluded=[p.ticker for p in portfolio.positions if p.asset_type not in HELD_TYPES],
        proxies=applied,
        without_income=[t for t in unadjusted if t in used and t not in with_income],
        income_added=[item for item in added if item.ticker in used],
        dividends_added=[item for item in stocks_added if item.ticker in used],
        dividends_in_price=[t for t in by_stock if t in used and t not in unadjusted],
        at_market=list(bonds),
        contracted=list(deposits),
        daily=[
            WealthDay(d.date(), float(v), float(i), float(s), float(q))
            for d, v, i, s, q in zip(days, value, invested, saved, drawdown, strict=True)
        ],
    )


def parse_proxies(text: str | None, tickers: set[str]) -> dict[str, str]:
    """Le `NOVO3=ANTIGO3, OUTRO11=FUNDO11`: o ativo e quem o substitui antes do primeiro preco."""
    pairs: dict[str, str] = {}
    for item in filter(None, (part.strip() for part in (text or "").split(","))):
        ticker, _, proxy = (part.strip() for part in item.partition("="))
        if not ticker or not proxy or ticker == proxy:
            raise ValueError(
                f"substituto invalido: {item}; use NOVO3=ANTIGO3, separados por virgula"
            )
        if ticker not in tickers:
            raise ValueError(f"substituto de {ticker}: a carteira nao tem esse ativo, ou ele nao usa substituto")
        if ticker in pairs:
            raise ValueError(f"substituto de {ticker}: informe so um")
        pairs[ticker] = proxy
    return pairs


def _amounts(portfolio: Portfolio) -> tuple[pd.Series, dict[str, Bond | Deposit]]:
    """Valor atual de cada ativo, com as posicoes repetidas somadas, e os titulos de renda fixa."""
    held_positions = [p for p in portfolio.positions if p.asset_type in HELD_TYPES]
    if not held_positions:
        raise ValueError(
            "a carteira nao tem acoes, FIIs nem renda fixa, os unicos ativos deste calculo"
        )
    contracts: dict[str, set[str]] = {}
    for p in held_positions:
        contracts.setdefault(p.ticker, set()).add(_contract(p))
    amounts: dict[str, float] = {}
    instruments = {}
    for p in held_positions:
        # ha CDBs diferentes com o mesmo ticker: ai o nome leva o contrato
        name = p.ticker if len(contracts[p.ticker]) == 1 else exposure_key(p)
        amounts[name] = amounts.get(name, 0.0) + p.market_value
        if p.asset_type is AssetType.RENDA_FIXA:
            instruments[name] = instrument_from_position(p)
    sold = [ticker for ticker, amount in amounts.items() if amount < 0]
    if sold:
        raise ValueError(f"posicao vendida nao entra neste calculo: {', '.join(sold)}")
    held = pd.Series({ticker: value for ticker, value in amounts.items() if value}, dtype=float)
    if held.empty:
        raise ValueError("os ativos da carteira valem zero")
    return held, {name: item for name, item in instruments.items() if name in held}


def _contract(position: Position) -> str:
    return f"{position.asset_type in STOCK_TYPES} {exposure_key(position)}"


def _bond_columns(
    sources: MarketSources,
    bonds: dict[str, Bond],
    substitutes: dict[str, str],
    start: date,
    end: date,
) -> pd.DataFrame:
    """Uma coluna por titulo da carteira e por substituto, com o nome que a pessoa usou."""
    prices = sources.curves.get_prices(start, end)
    for name, bond in bonds.items():
        if bond not in prices:
            raise ValueError(
                f"{name}: o Tesouro Direto nao tem precos do titulo com vencimento em "
                f"{bond.maturity}; confira o vencimento"
            )
    columns = dict(bonds)
    for name in bonds.keys() & substitutes.keys():
        proxy = substitutes[name]
        if proxy not in columns:
            columns[proxy] = bond_from_name(proxy, prices.columns)
    return pd.DataFrame(
        {name: bond_levels(bond, prices[bond], sources.indexes) for name, bond in columns.items()},
        index=prices.index,
    )


def _unadjusted(sources: MarketSources, names: list[str], csv_adjusted: bool | None) -> list[str]:
    """Os ativos com precos sem proventos: so os do CSV podem ser assim."""
    if not isinstance(sources.prices, PriceRouter):
        return []
    from_csv = [name for name, origin in sources.prices.origins(names).items() if origin == "csv"]
    if from_csv and csv_adjusted is None:
        raise ValueError(
            "informe em csv_adjusted se os precos enviados ja sao ajustados por proventos"
        )
    return [] if csv_adjusted else from_csv


def _stock_dividends(
    portfolio: Portfolio, substitutes: dict[str, str], informed: list[Dividend]
) -> dict[str, list[Dividend]]:
    """Os proventos das acoes da carteira e dos substitutos delas; os FIIs vem da CVM."""
    stocks = {p.ticker for p in portfolio.positions if p.asset_type is AssetType.ACAO}
    stocks |= {proxy for ticker, proxy in substitutes.items() if ticker in stocks}
    by_stock: dict[str, list[Dividend]] = {}
    for item in informed:
        if item.ticker in stocks:
            by_stock.setdefault(item.ticker, []).append(item)
    return by_stock


def _raw_funds(
    portfolio: Portfolio, substitutes: dict[str, str], unadjusted: list[str]
) -> list[str]:
    """Os FIIs com preco puro, inclusive os substitutos deles."""
    funds = {p.ticker for p in portfolio.positions if p.asset_type is AssetType.FII}
    funds |= {proxy for ticker, proxy in substitutes.items() if ticker in funds}
    return [name for name in unadjusted if name in funds and not is_demo(name)]


def _reinvest_income(
    raw: pd.DataFrame, sources: MarketSources, funds: list[str], start: date, end: date
) -> tuple[pd.DataFrame, list[AddedIncome]]:
    """Troca o preco puro pelo valor de quem reinveste no fundo tudo o que ele paga."""
    if not funds:
        return raw, []
    first = start.replace(day=1)
    histories = sources.fund_income.get_income(funds, first, shift_month(end, 0))
    prices, added = raw.copy(), []
    for ticker, history in histories.items():
        own = raw[ticker].dropna()
        prices[ticker], months = _total_return(own, history)
        gaps = sum(
            m.problem is not None
            for m in history.months
            if len(own) and shift_month(own.index[0].date(), 0) <= m.month
        )
        added.append(AddedIncome(ticker, months, gaps))
    return prices, added


def _total_return(price: pd.Series, history: FundIncome) -> tuple[pd.Series, int]:
    """O informe nao traz a data do pagamento: vale o ultimo pregao do mes."""
    last_days = {day.to_period("M"): day for day in price.index}
    growth = pd.Series(1.0, index=price.index)
    months = 0
    for m in history.months:
        day = last_days.get(pd.Period(m.month, "M"))
        paid = m.income + m.amortization
        if day is not None and paid:
            growth[day] = 1 + paid / price[day]
            months += 1
    return price * growth.cumprod(), months


def _fill_start(
    raw: pd.DataFrame, tickers: list[str], substitutes: dict[str, str], start: pd.Timestamp
) -> tuple[pd.DataFrame, list[AppliedProxy]]:
    """Completa o comeco de quem ainda nao tinha preco com as variacoes do substituto."""
    prices, applied, problems = raw[tickers].copy(), [], []
    latest = start + START_TOLERANCE
    for ticker in tickers:
        first = raw[ticker].first_valid_index()
        if first is None:
            raise ValueError(f"tickers sem precos: {ticker}")
        if first <= latest:
            continue
        proxy = substitutes.get(ticker)
        if proxy is None:
            problems.append(f"{ticker} (desde {first:%d/%m/%Y})")
            continue
        path = raw[proxy].ffill()
        begin = path.first_valid_index()
        if begin is None or begin > latest:
            raise ValueError(f"o substituto {proxy} tambem nao tem precos desde {start:%d/%m/%Y}")
        # no primeiro preco do ativo, os dois valem o mesmo: a emenda nao cria retorno
        before = raw.index < first
        prices.loc[before, ticker] = raw.loc[before, proxy] * (raw[ticker][first] / path[first])
        applied.append(AppliedProxy(ticker, proxy, first.date()))
    if problems:
        raise ValueError(
            f"sem precos desde {start:%d/%m/%Y}: {', '.join(problems)}; escolha um periodo menor "
            "ou indique um substituto, como NOVO3=ANTIGO3"
        )
    return prices, applied


def _rebalanced_index(prices: np.ndarray, weights: np.ndarray, rebalance: np.ndarray) -> np.ndarray:
    """Quanto vale R$ 1 aplicado no primeiro dia, voltando aos pesos nos dias marcados."""
    index = np.ones(len(prices))
    starts = np.r_[0, np.flatnonzero(rebalance)]
    ends = np.r_[starts[1:], len(prices) - 1]
    for begin, stop in zip(starts, ends, strict=True):
        # o dia do rebalanceamento ainda rende com as quantidades antigas
        growth = prices[begin : stop + 1] / prices[begin]
        index[begin : stop + 1] = index[begin] * (growth @ weights)
    return index


def _max_drawdown(
    index: np.ndarray, drawdown: np.ndarray, days: pd.DatetimeIndex
) -> Drawdown | None:
    trough = int(np.argmin(drawdown))
    if drawdown[trough] >= 0:
        return None
    peak = int(np.argmax(index[: trough + 1]))
    back = np.flatnonzero(index[trough:] >= index[peak])
    return Drawdown(
        pct=float(drawdown[trough]),
        peak=days[peak].date(),
        trough=days[trough].date(),
        recovered=days[trough + int(back[0])].date() if len(back) else None,
    )
