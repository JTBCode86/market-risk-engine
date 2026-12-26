"""Custo de sair das posicoes: a distancia entre `price` e o preco em que se consegue negociar.

Quem tem o ativo vende no bid; quem esta vendido recompra no ask. O custo parte do `price` da
carteira, o mesmo valor de onde o VaR mede a perda, e por isso os dois podem ser somados.
O spread vem da carteira (`bid` e `ask`) ou, nos titulos publicos, do Tesouro Direto.

Sem cotacao, o custo e desconhecido, e nunca zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from market_risk_engine.bonds import Bond
from market_risk_engine.fixed_income import instrument_from_position
from market_risk_engine.portfolio import AssetType, Portfolio, Position
from market_risk_engine.treasury_curves import BondQuote, TreasuryCurveProvider

QuoteSource = Literal["portfolio", "treasury"]


@dataclass(frozen=True)
class LiquidityItem:
    ticker: str
    asset_type: AssetType
    market_value: float
    source: QuoteSource | None
    """Nulo sem cotacao; nesse caso, os campos abaixo tambem sao nulos."""
    quote_day: date | None
    """Dia da cotacao do Tesouro; a da carteira nao tem data."""
    bid: float | None
    ask: float | None
    spread_pct: float | None
    """(ask - bid) dividido pelo preco do meio."""
    cost: float | None
    """R$ a menos que `price` ao encerrar a posicao.

    Zero com `source` = `treasury`: o preco do Tesouro Direto ja e o de venda.
    """


@dataclass(frozen=True)
class LiquidityReport:
    cost: float | None
    """Soma dos custos conhecidos; nulo se nenhuma posicao tiver cotacao."""
    coverage: float
    """Parte do valor da carteira, em modulo, que tem cotacao: de 0 a 1."""
    items: list[LiquidityItem]


def liquidity_report(
    portfolio: Portfolio, treasury: TreasuryCurveProvider, day: date
) -> LiquidityReport:
    """Custo de encerrar a carteira toda, com as cotacoes do Tesouro ate `day`."""
    bonds = [_treasury_bond(p) for p in portfolio.positions]
    quotes = treasury.get_quotes(day) if any(bonds) else {}
    items = [
        _item(position, quotes.get(bond))
        for position, bond in zip(portfolio.positions, bonds, strict=True)
    ]
    known = [item for item in items if item.cost is not None]
    gross = sum(abs(item.market_value) for item in items)
    return LiquidityReport(
        cost=sum(item.cost for item in known) if known else None,
        coverage=sum(abs(item.market_value) for item in known) / gross if gross else 0.0,
        items=items,
    )


def _treasury_bond(position: Position) -> Bond | None:
    """O titulo a procurar no Tesouro; a cotacao informada na carteira tem prioridade."""
    if position.asset_type is not AssetType.RENDA_FIXA or position.bid is not None:
        return None
    instrument = instrument_from_position(position)
    return instrument if isinstance(instrument, Bond) else None


def _item(position: Position, quote: BondQuote | None) -> LiquidityItem:
    source: QuoteSource | None = None
    bid, ask, cost, quote_day = position.bid, position.ask, None, None
    if bid is not None and ask is not None:
        source = "portfolio"
        distance = position.price - bid if position.quantity > 0 else ask - position.price
        # um `price` ja pior que o de saida nao vira ganho
        cost = max(distance, 0.0) * abs(position.quantity)
    elif quote is not None:
        source, quote_day, bid, ask, cost = "treasury", quote.day, quote.bid, quote.ask, 0.0
    return LiquidityItem(
        ticker=position.ticker,
        asset_type=position.asset_type,
        market_value=position.market_value,
        source=source,
        quote_day=quote_day,
        bid=bid,
        ask=ask,
        spread_pct=None if source is None else 2 * (ask - bid) / (ask + bid),
        cost=cost,
    )
