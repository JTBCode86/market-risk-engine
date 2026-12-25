"""Precos diarios de acoes e FIIs: ficticios, de um CSV do usuario ou da EODHD.

O plano gratuito da EODHD e so para uso de quem tem a chave: os dados e os resultados nao podem ser
mostrados a outras pessoas. Para demonstracoes, use os tickers DEMO.
"""

from __future__ import annotations

import json
import re
import uuid
import zlib
from collections.abc import Callable
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from typing import Protocol
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np
import pandas as pd

from market_risk_engine.business_days import business_days

EODHD_URL = "https://eodhd.com/api/eod/{symbol}?{query}"
_DEMO = re.compile(r"DEMO\d{0,2}")
_TICKER = re.compile(r"[A-Z0-9]{4,8}")


class PriceSourceError(RuntimeError):
    """A fonte de precos falhou ou devolveu dados inesperados."""


class PriceProvider(Protocol):
    def get_prices(self, tickers: list[str], start: date, end: date) -> pd.DataFrame:
        """Precos de fechamento ajustados de `start` a `end`, ambos inclusive.

        Index = data, colunas = ticker. Ticker sem dados fica como coluna vazia (NaN).
        """
        ...


class PriceRouter:
    """Escolhe a fonte de cada ticker: CSV do usuario, ficticia (DEMO) ou `online`."""

    def __init__(self, csv: CsvPriceProvider | None = None, online: PriceProvider | None = None):
        self._csv = csv
        self._online = online

    def get_prices(self, tickers: list[str], start: date, end: date) -> pd.DataFrame:
        by_source: dict[PriceProvider, list[str]] = {}
        demo = DemoPriceProvider()
        without_source = []
        for ticker in tickers:
            if self._csv is not None and ticker in self._csv.tickers:
                source = self._csv
            elif _DEMO.fullmatch(ticker):
                source = demo
            else:
                source = self._online
            if source is None:
                without_source.append(ticker)
            else:
                by_source.setdefault(source, []).append(ticker)
        if without_source:
            raise ValueError(
                f"sem fonte de precos para {', '.join(without_source)}: envie os precos em "
                "prices_csv, configure EODHD_API_KEY ou use tickers DEMO"
            )
        frames = [source.get_prices(names, start, end) for source, names in by_source.items()]
        return pd.concat(frames, axis=1, sort=True)[tickers]


class DemoPriceProvider:
    """Precos FICTICIOS para demonstracao; o preco de cada dia e sempre o mesmo."""

    _ORIGIN = date(2020, 1, 1)

    def get_prices(self, tickers: list[str], start: date, end: date) -> pd.DataFrame:
        days = [
            d
            for d in pd.bdate_range(self._ORIGIN, end)
            if business_days(d.date(), d.date() + timedelta(days=1))
        ]
        # parte do movimento e comum a todos, como em um mercado de verdade
        market = np.random.default_rng(0).normal(0, 0.009, len(days))
        prices = {}
        for ticker in tickers:
            rng = np.random.default_rng(zlib.crc32(ticker.encode()))
            initial, volatility = rng.uniform(15, 90), rng.uniform(0.006, 0.018)
            steps = market + rng.normal(0, volatility, len(days))
            prices[ticker] = initial * np.exp(np.cumsum(steps))
        frame = pd.DataFrame(prices, index=pd.DatetimeIndex(days))
        return frame.loc[pd.Timestamp(start) :]


class CsvPriceProvider:
    """Precos de um CSV do usuario: coluna `date` (AAAA-MM-DD) e uma coluna por ticker."""

    def __init__(self, source: str | Path | StringIO):
        try:
            table = pd.read_csv(source)
            table["date"] = pd.to_datetime(table["date"], format="%Y-%m-%d")
            self._df = table.set_index("date").sort_index().astype(float)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                "CSV de precos invalido: use a coluna date (AAAA-MM-DD), uma coluna por ticker, "
                "virgula entre colunas e ponto nos decimais"
            ) from exc
        if self._df.index.hasnans or self._df.index.has_duplicates:
            raise ValueError("CSV de precos invalido: ha datas vazias ou repetidas")

    @property
    def tickers(self) -> set[str]:
        return set(self._df.columns)

    def get_prices(self, tickers: list[str], start: date, end: date) -> pd.DataFrame:
        period = self._df.loc[pd.Timestamp(start) : pd.Timestamp(end)]
        return period.reindex(columns=tickers)


class EodhdPriceProvider:
    """Fechamento ajustado da EODHD, com a chave do proprio usuario.

    O plano gratuito da 20 consultas por dia e um ano de historico. Cada ticker gasta uma consulta
    por dia: o periodo e baixado inteiro, porque um provento muda os precos ajustados anteriores.
    """

    def __init__(
        self, api_key: str, cache_dir: str | Path, fetch: Callable[[str], bytes] | None = None
    ):
        self._key = api_key
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._fetch = fetch or _download

    def get_prices(self, tickers: list[str], start: date, end: date) -> pd.DataFrame:
        names = {ticker: ticker.upper().removesuffix(".SA") for ticker in tickers}
        # o nome entra no endereco e no arquivo de cache
        invalid = [ticker for ticker, name in names.items() if not _TICKER.fullmatch(name)]
        if invalid:
            raise ValueError(f"ticker invalido: {', '.join(invalid)}")
        columns = {t: pd.Series(self._load(name, start, end)) for t, name in names.items()}
        frame = pd.DataFrame(columns, columns=tickers, dtype=float)
        frame.index = pd.to_datetime(frame.index)
        return frame.sort_index().loc[pd.Timestamp(start) : pd.Timestamp(end)]

    def _load(self, name: str, start: date, end: date) -> dict[str, float]:
        path = self._dir / f"eodhd_{name}.json"
        if path.exists():
            cached = json.loads(path.read_text(encoding="utf-8"))
            if cached["start"] <= start.isoformat() and cached["end"] >= end.isoformat():
                return cached["prices"]
        query = urlencode({"api_token": self._key, "fmt": "json", "from": start, "to": end})
        try:
            content = self._fetch(EODHD_URL.format(symbol=f"{name}.SA", query=query))
        except HTTPError as exc:
            if exc.code != 404:
                # sem o endereco na mensagem, porque ele contem a chave
                raise PriceSourceError(f"EODHD: {_reason(exc.code)}") from None
            content = b"[]"
        except OSError as exc:
            raise PriceSourceError(f"falha ao consultar a EODHD: {exc}") from exc
        prices = _parse_eodhd(content, name)
        temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        data = {"start": start.isoformat(), "end": end.isoformat(), "prices": prices}
        temporary.write_text(json.dumps(data), encoding="utf-8")
        temporary.replace(path)
        return prices


class CachedPriceProvider:
    """Cache em disco (parquet-free: CSV) por conjunto de tickers e periodo."""

    def __init__(self, inner: PriceProvider, cache_dir: str | Path):
        self._inner = inner
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)

    def get_prices(self, tickers: list[str], start: date, end: date) -> pd.DataFrame:
        # "incl": data final inclusa; nao reutiliza arquivos antigos, gravados sem ela
        key = f"{'-'.join(sorted(tickers))}_{start}_{end}_incl.csv"
        path = self._dir / key
        if path.exists():
            return pd.read_csv(path, parse_dates=["date"], index_col="date")[tickers]
        prices = self._inner.get_prices(tickers, start, end)
        prices.rename_axis("date").to_csv(path)
        return prices


def _parse_eodhd(content: bytes, name: str) -> dict[str, float]:
    try:
        rows = json.loads(content)
        # o plano gratuito pode incluir um item so com um aviso sobre o limite de um ano
        return {
            date.fromisoformat(row["date"]).isoformat(): float(row["adjusted_close"])
            for row in rows
            if "warning" not in row or "date" in row
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise PriceSourceError(f"resposta inesperada da EODHD para {name}") from exc


def _reason(status: int) -> str:
    if status in (401, 403):
        return "chave invalida ou sem acesso a este dado; confira EODHD_API_KEY"
    if status in (402, 429):
        return "limite de consultas atingido; o que ja foi baixado esta guardado"
    return f"erro HTTP {status}"


def _download(url: str) -> bytes:
    with urlopen(url, timeout=20) as response:
        return response.read()
