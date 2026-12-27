"""Curvas pre e IPCA montadas com as taxas do Tesouro Direto.

Fonte: Tesouro Transparente, dados abertos com licenca ODbL. As taxas sao as da manha. Nao ha
curva DI aberta: `di` repete a prefixada do Tesouro, que difere do DI pelo premio dos titulos.
"""

from __future__ import annotations

import io
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from market_risk_engine.bonds import Bond, BondType
from market_risk_engine.business_days import business_days
from market_risk_engine.cache import is_fresh, update
from market_risk_engine.curve_data import CurveSet, CurveSourceError
from market_risk_engine.curves import DAYS_PER_YEAR, Curve

TESOURO_URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/"
    "resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv"
)
MAX_LOOKBACK_DAYS = 10
# perto do vencimento a taxa anual oscila muito com variacoes minimas de preco
MIN_BUSINESS_DAYS = 21
# o arquivo e publicado uma vez por dia
_REFRESH_SECONDS = 6 * 3600
# o servidor ja demorou mais de 30 segundos so para comecar a responder
_TIMEOUT = 90
# as vezes ele derruba a conexao e responde logo em seguida: segundos antes de cada nova tentativa
_PAUSES = (2, 5)

_KINDS = {
    "Tesouro Prefixado": BondType.LTN,
    "Tesouro Prefixado com Juros Semestrais": BondType.NTN_F,
    "Tesouro IPCA+": BondType.NTN_B_PRINCIPAL,
    "Tesouro IPCA+ com Juros Semestrais": BondType.NTN_B,
    "Tesouro Selic": BondType.LFT,
}
# em cada curva, o titulo sem cupom vem antes: no mesmo vencimento, vale ele
_CURVES = {
    "pre": (BondType.LTN, BondType.NTN_F),
    "ipca": (BondType.NTN_B_PRINCIPAL, BondType.NTN_B),
}
Quotes = dict[Bond, float]


@dataclass(frozen=True)
class BondQuote:
    day: date
    bid: float
    """O que o Tesouro paga a quem vende: e tambem o preco de referencia do titulo (PU base)."""
    ask: float
    """O que o Tesouro cobra de quem compra."""


class TreasuryCurveProvider:
    """Baixa o arquivo do Tesouro e guarda em `cache_dir` so as taxas e os precos usados."""

    def __init__(self, cache_dir: str | Path, fetch: Callable[[], bytes] | None = None):
        self._path = Path(cache_dir) / "tesouro_direto.csv"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._fetch = fetch or _download

    def get_curves(self, day: date) -> CurveSet:
        """Curvas de `day` ou do ultimo dia anterior com taxas; confira a data em `ref_date`."""
        quotes = self._quotes(day - timedelta(days=MAX_LOOKBACK_DAYS), day)
        last = max(quotes)
        return build_curves(last, quotes[last])

    def get_history(self, start: date, end: date) -> list[CurveSet]:
        """Curvas de cada dia entre `start` e `end`, todas com os mesmos titulos.

        Sem isso, a estreia ou o vencimento de um titulo pareceria uma variacao de juros. Por
        isso a ultima curva pode ter menos vertices que a de `get_curves`.
        """
        quotes = self._quotes(start, end)
        common = set.intersection(*(set(q) for q in quotes.values()))
        return [
            build_curves(day, {bond: rate for bond, rate in quotes[day].items() if bond in common})
            for day in sorted(quotes)
        ]

    def get_quotes(self, day: date) -> dict[Bond, BondQuote]:
        """Ultimo preco de compra e de venda de cada titulo ate `day`.

        Na vespera dos juros, a compra ja sai sem o cupom e a venda ainda o inclui: esse dia nao
        serve de comparacao, e vale o anterior.
        """
        table = self._table(day)
        if "bid" not in table:
            return {}  # guardado por uma versao antiga, com a fonte fora do ar
        first = (day - timedelta(days=MAX_LOOKBACK_DAYS)).isoformat()
        table = table[(table["day"] >= first) & (table["day"] <= day.isoformat())]
        table = table[(table["bid"] > 0) & (table["ask"] >= table["bid"])]
        # em ordem de dia: fica o ultimo de cada titulo
        return {
            Bond(BondType(row.kind), date.fromisoformat(row.maturity)): BondQuote(
                date.fromisoformat(row.day), float(row.bid), float(row.ask)
            )
            for row in table.itertuples()
        }

    def get_prices(self, start: date, end: date) -> pd.DataFrame:
        """Preco de venda de cada titulo (colunas) em cada dia publicado entre `start` e `end`."""
        table = self._table(end)
        if "bid" not in table:
            raise CurveSourceError("os precos guardados do Tesouro sao de uma versao antiga")
        table = table[(table["day"] >= start.isoformat()) & (table["day"] <= end.isoformat())]
        # titulos antigos venciam em outros dias, que `Bond` recusa; o ultimo foi em 2017
        table = table[table["maturity"].str[-2:].isin(["01", "15"])]
        limit = (end - timedelta(days=MAX_LOOKBACK_DAYS)).isoformat()
        if table.empty or table["day"].max() < limit:
            raise CurveSourceError(
                f"o Tesouro nao tem precos nos {MAX_LOOKBACK_DAYS} dias ate {end}"
            )
        prices = table.pivot(index="day", columns=["kind", "maturity"], values="bid")
        prices.index = pd.DatetimeIndex(prices.index)
        prices.columns = pd.Index(
            [Bond(BondType(kind), date.fromisoformat(text)) for kind, text in prices.columns],
            dtype=object,
        )
        return prices.where(prices > 0)

    def _quotes(self, start: date, end: date) -> dict[date, Quotes]:
        table = self._table(end)
        table = table[(table["day"] >= start.isoformat()) & (table["day"] <= end.isoformat())]
        # a taxa da LFT e um agio, e nao entra nas curvas
        table = table[table["kind"] != BondType.LFT.value]
        result: dict[date, Quotes] = {}
        for text, rows in table.groupby("day"):
            day = date.fromisoformat(text)
            quotes = {
                Bond(BondType(kind), date.fromisoformat(maturity)): rate
                for kind, maturity, rate in zip(
                    rows["kind"], rows["maturity"], rows["rate"], strict=True
                )
            }
            quotes = {
                bond: rate
                for bond, rate in quotes.items()
                if business_days(day, bond.maturity) >= MIN_BUSINESS_DAYS
            }
            if all(any(b.kind in kinds for b in quotes) for kinds in _CURVES.values()):
                result[day] = quotes
        if not result or max(result) < end - timedelta(days=MAX_LOOKBACK_DAYS):
            raise CurveSourceError(
                f"o Tesouro nao tem taxas nos {MAX_LOOKBACK_DAYS} dias ate {end}"
            )
        return result

    def _table(self, end: date) -> pd.DataFrame:
        def current() -> bool:
            if not self._path.exists() or "bid" not in pd.read_csv(self._path, nrows=0):
                return False
            if is_fresh(self._path, _REFRESH_SECONDS):
                return True
            last = date.fromisoformat(pd.read_csv(self._path, usecols=["day"])["day"].max())
            # sem dia util depois do ultimo guardado, nao ha o que baixar
            following = last + timedelta(days=1)
            return last >= end or business_days(following, end + timedelta(days=1)) == 0

        def download() -> str:
            return parse_treasury_file(self._fetch()).to_csv(index=False, lineterminator="\n")

        # se a fonte falhar, os dados guardados servem se forem recentes; `_quotes` confere
        update(self._path, current, self._path.exists, download)
        return pd.read_csv(self._path)


def parse_treasury_file(content: bytes) -> pd.DataFrame:
    """Taxa de venda (a do PU base), em decimal, e os dois precos, por dia e titulo."""
    try:
        rows = pd.read_csv(io.BytesIO(content), sep=";", decimal=",", encoding="latin-1")
        rows = rows[rows["Tipo Titulo"].isin(_KINDS) & (rows["PU Base Manha"] > 0)]
        table = pd.DataFrame(
            {
                "day": _iso(rows["Data Base"]),
                "kind": rows["Tipo Titulo"].map(lambda name: _KINDS[name].value),
                "maturity": _iso(rows["Data Vencimento"]),
                "rate": (rows["Taxa Venda Manha"].astype(float) / 100).round(8),
                "bid": rows["PU Venda Manha"].astype(float),
                "ask": rows["PU Compra Manha"].astype(float),
            }
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise CurveSourceError(f"arquivo inesperado do Tesouro: {exc}") from exc
    if table.empty or table.isna().any(axis=None):
        raise CurveSourceError("arquivo do Tesouro sem as taxas esperadas")
    return table.sort_values(["day", "kind", "maturity"], ignore_index=True)


def build_curves(day: date, quotes: Quotes) -> CurveSet:
    pre = _bootstrap("pre", day, quotes)
    di = Curve("di", day, pre.business_days, pre.rates)
    return CurveSet(day, di=di, pre=pre, ipca=_bootstrap("ipca", day, quotes))


def _bootstrap(name: str, day: date, quotes: Quotes) -> Curve:
    """Acha, um vencimento por vez, a taxa sem cupom que reproduz o preco de cada titulo."""
    chosen: dict[date, Bond] = {}
    for kind in _CURVES[name]:
        for bond in quotes:
            if bond.kind is kind:
                chosen.setdefault(bond.maturity, bond)
    if not chosen:
        raise CurveSourceError(f"sem titulos do Tesouro para a curva {name} em {day}")
    days, logs = [0.0], [0.0]
    for maturity in sorted(chosen):
        bond = chosen[maturity]
        terms, amounts = _flows(bond, day)
        rate = quotes[bond]
        end = terms[-1]
        log = end / DAYS_PER_YEAR * np.log1p(rate)
        if len(terms) > 1:
            price = (amounts * (1 + rate) ** (-terms / DAYS_PER_YEAR)).sum()
            log = _solve(price, terms, amounts, days, logs, log)
        days.append(end)
        logs.append(log)
    rates = np.expm1(np.array(logs[1:]) * DAYS_PER_YEAR / np.array(days[1:]))
    return Curve(name, day, tuple(int(d) for d in days[1:]), tuple(rates.tolist()))


def _solve(price, terms, amounts, days, logs, guess) -> float:
    def difference(log: float) -> float:
        factors = np.exp(-np.interp(terms, [*days, terms[-1]], [*logs, log]))
        return float((amounts * factors).sum() - price)

    try:
        return float(brentq(difference, guess - 1, guess + 1, xtol=1e-12))
    except ValueError as exc:
        raise CurveSourceError("taxas do Tesouro incoerentes entre si") from exc


def _flows(bond: Bond, day: date) -> tuple[np.ndarray, np.ndarray]:
    flows = bond.cash_flows(day)
    terms = np.array([business_days(day, end) for end, _ in flows], dtype=float)
    return terms, np.array([amount for _, amount in flows])


def _iso(column: Iterable[str]) -> pd.Series:
    return pd.to_datetime(column, format="%d/%m/%Y").dt.strftime("%Y-%m-%d")


def _download() -> bytes:
    start = time.monotonic()
    pauses = iter(_PAUSES)
    while True:
        remaining = _TIMEOUT - (time.monotonic() - start)
        try:
            with urlopen(TESOURO_URL, timeout=remaining) as response:
                return response.read()
        except (OSError, IncompleteRead) as exc:  # OSError inclui URLError, HTTPError e timeout
            # quem espera o calculo tambem tem um prazo: so tenta de novo se sobrar metade do tempo
            elapsed = time.monotonic() - start
            pause = next(pauses, None)
            if pause is None or not _was_dropped(exc) or elapsed + pause > _TIMEOUT / 2:
                raise CurveSourceError(f"falha ao baixar as taxas do Tesouro: {exc}") from exc
        time.sleep(pause)


def _was_dropped(exc: Exception) -> bool:
    """A conexao foi recusada ou caiu no meio; timeout e erro HTTP nao contam."""
    cause = exc.reason if isinstance(exc, URLError) else exc
    return isinstance(cause, (ConnectionError, IncompleteRead))
