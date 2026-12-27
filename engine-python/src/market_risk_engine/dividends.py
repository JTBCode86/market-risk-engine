"""Proventos das acoes, em um CSV do usuario: nao ha fonte aberta com o valor por acao.

Uma linha por pagamento, com o valor bruto por acao. `record_date` e a data com, o ultimo dia para
ter direito: o preco cai no pregao seguinte. `payment_date` e quando o dinheiro entra, e pode faltar.
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from datetime import date
from io import StringIO
from typing import Literal, get_args

import numpy as np
import pandas as pd

from market_risk_engine.csv_table import CSV_FORMAT, AmbiguousNumberError, read_table
from market_risk_engine.fund_income import shift_month

Kind = Literal["DIVIDENDO", "JCP"]
_KINDS = get_args(Kind)
_DATES = ("record_date", "payment_date")
_COLUMNS = ("ticker", "type", *_DATES, "amount")


@dataclass(frozen=True)
class Dividend:
    ticker: str
    kind: Kind
    record_date: date
    payment_date: date | None
    amount: float
    """R$ por acao, antes do imposto."""

    @property
    def month(self) -> date:
        """Primeiro dia do mes do pagamento; sem ele, do mes da data com."""
        return shift_month(self.payment_date or self.record_date, 0)


def parse_dividends(text: str) -> list[Dividend]:
    """Le o CSV inteiro e junta todos os erros, com o numero da linha."""
    try:
        table = read_table(StringIO(text), _DATES, lambda name: name == "amount")
    except AmbiguousNumberError as exc:
        raise ValueError(f"CSV de proventos invalido: {exc}") from exc
    except (pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
        raise ValueError(f"CSV de proventos vazio ou mal formado. {CSV_FORMAT}") from exc
    table = table.rename(columns=str.lower)
    missing = [name for name in _COLUMNS if name not in table and name != "payment_date"]
    if missing:
        raise ValueError(
            f"CSV de proventos invalido: faltam as colunas {', '.join(missing)}; use "
            f"{', '.join(_COLUMNS)}"
        )
    dividends: dict[Dividend, int] = {}
    errors = []
    for line, row in enumerate(table.to_dict("records"), start=2):
        if all(pd.isna(value) for value in row.values()):
            continue
        try:
            item = _dividend(row)
            if item in dividends:
                raise ValueError(f"igual a linha {dividends[item]}; some os valores ou apague uma")
            dividends[item] = line
        except ValueError as exc:
            errors.append(f"linha {line}: {exc}")
    if errors:
        raise ValueError(f"CSV de proventos invalido: {'; '.join(errors)}")
    if not dividends:
        raise ValueError("CSV de proventos sem nenhuma linha")
    return list(dividends)


def _dividend(row: dict[str, object]) -> Dividend:
    ticker, kind = _text(row["ticker"]), _text(row["type"]).upper()
    if not ticker:
        raise ValueError("falta o ticker")
    if kind not in _KINDS:
        raise ValueError(f"type: use {' ou '.join(_KINDS)}")
    record, payment = _day(row, "record_date"), _day(row, "payment_date")
    if record is None:
        raise ValueError("falta record_date, a data com")
    if payment and payment < record:
        raise ValueError("payment_date vem antes de record_date")
    try:
        amount = float(_text(row["amount"]))
    except ValueError:
        amount = math.nan
    if not (math.isfinite(amount) and amount > 0):
        raise ValueError("amount: use o valor por acao, maior que zero")
    return Dividend(ticker, kind, record, payment, amount)


def _day(row: dict[str, object], name: str) -> date | None:
    text = _text(row.get(name))
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        raise ValueError(
            f"{name}: use AAAA-MM-DD ou, no formato do Excel, DD/MM/AAAA"
        ) from None


def _text(value: object) -> str:
    return "" if pd.isna(value) else str(value).strip()


def demo_dividends(ticker: str, first: date, last: date) -> list[Dividend]:
    """Proventos ficticios, um por trimestre; os de cada mes sao sempre os mesmos."""
    dividends, month = [], first
    while month <= last:
        if month.month % 3 == 0:
            rng = np.random.default_rng([zlib.crc32(ticker.encode()), month.year, month.month])
            kind: Kind = "DIVIDENDO" if month.month % 2 else "JCP"
            amount = round(float(rng.uniform(0.3, 0.6)), 2)
            dividends.append(
                Dividend(ticker, kind, month.replace(day=5), month.replace(day=20), amount)
            )
        month = shift_month(month, 1)
    return dividends


def reinvested(price: pd.Series, dividends: list[Dividend]) -> tuple[pd.Series, int]:
    """O valor de quem compra mais acoes com cada provento, e quantos proventos entraram.

    Quem tem a acao no fim da data com recebe; o preco cai no pregao seguinte, e a compra e nele.
    """
    paid = pd.Series(0.0, index=price.index)
    count = 0
    for item in dividends:
        after = int(price.index.searchsorted(pd.Timestamp(item.record_date), side="right"))
        # antes do primeiro preco ainda nao havia a acao; depois do ultimo, a queda ainda nao veio
        if 0 < after < len(price):
            paid.iloc[after] += item.amount
            count += 1
    too_high = paid >= price
    if too_high.any():
        raise ValueError(
            f"{dividends[0].ticker}: os proventos com queda em {too_high.idxmax():%d/%m/%Y} somam "
            "mais que o preco da acao; confira o valor"
        )
    return price * (1 + paid / price).cumprod(), count
