from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Protocol

import pandas as pd

B3_SUFFIX = ".SA"


class PriceSourceError(RuntimeError):
    """A fonte de precos falhou ou nao retornou nenhum dado."""


class PriceProvider(Protocol):
    def get_prices(self, tickers: list[str], start: date, end: date) -> pd.DataFrame:
        """Precos de fechamento ajustados de `start` a `end`, ambos inclusive.

        Index = data, colunas = ticker.
        """
        ...


class YahooPriceProvider:
    """Precos de acoes e FIIs da B3 via yfinance (tickers recebem o sufixo .SA)."""

    def get_prices(self, tickers: list[str], start: date, end: date) -> pd.DataFrame:
        import yfinance as yf

        symbols = [t if t.endswith(B3_SUFFIX) else t + B3_SUFFIX for t in tickers]
        try:
            raw = yf.download(
                symbols,
                start=start,
                end=end + timedelta(days=1),  # yfinance exclui a data final
                auto_adjust=True,
                progress=False,
                group_by="column",
            )
        except Exception as exc:
            raise PriceSourceError(f"falha ao consultar o Yahoo: {exc}") from exc
        if raw.empty:
            raise PriceSourceError("o Yahoo nao retornou precos; confira os tickers")
        close = raw["Close"]
        if isinstance(close, pd.Series):
            close = close.to_frame(symbols[0])
        # ticker sem dados fica como coluna NaN; os nomes voltam como foram pedidos
        close = close.reindex(columns=symbols).set_axis(tickers, axis=1)
        close.index = pd.to_datetime(close.index).tz_localize(None)
        return close


class CsvPriceProvider:
    """Precos de um CSV (coluna `date` + uma coluna por ticker); util offline e em testes."""

    def __init__(self, path: str | Path):
        self._df = pd.read_csv(path, parse_dates=["date"], index_col="date").sort_index()

    def get_prices(self, tickers: list[str], start: date, end: date) -> pd.DataFrame:
        missing = [t for t in tickers if t not in self._df.columns]
        if missing:
            raise KeyError(f"tickers sem preco: {', '.join(missing)}")
        return self._df.loc[pd.Timestamp(start) : pd.Timestamp(end), tickers]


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
