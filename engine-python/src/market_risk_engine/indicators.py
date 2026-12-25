"""Indicadores de mercado do ultimo ano: Selic, IPCA, dolar e euro.

So entram fontes com uso livre: dados abertos do BCB (licenca ODbL) e do IBGE. O CDI fica de fora
porque e calculado pela B3 e nao consta dos dados abertos do BCB; a Selic efetiva anda quase igual.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from market_risk_engine.cache import is_fresh, update
from market_risk_engine.index_data import IndexSourceError, download, fetch_period, parse_json

Name = Literal["selic_target", "selic", "ipca_12m", "usd", "eur"]
Rows = list[tuple[date, float]]

_log = logging.getLogger(__name__)

_REFRESH_SECONDS = 3600  # o cambio do dia sai no comeco da tarde
_DAYS = 366

_SGS_URL = (
    "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados"
    "?formato=json&dataInicial={start:%d/%m/%Y}&dataFinal={end:%d/%m/%Y}"
)
_EURO_URL = (
    "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
    "CotacaoMoedaPeriodo(moeda=@moeda,dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
    "?@moeda='EUR'&@dataInicial='{start:%m-%d-%Y}'&@dataFinalCotacao='{end:%m-%d-%Y}'"
    "&$format=json&$filter=tipoBoletim%20eq%20'Fechamento'"
)
# variavel 2265: IPCA acumulado em 12 meses
_IPCA_URL = (
    "https://servicodados.ibge.gov.br/api/v3/agregados/1737/periodos/-13/variaveis/2265"
    "?localidades=N1[all]"
)


@dataclass(frozen=True)
class IndicatorValue:
    day: date
    value: float


@dataclass(frozen=True)
class Indicator:
    name: Name
    """Juros e IPCA em % ao ano; dolar e euro em R$, na cotacao de venda da PTAX."""
    history: list[IndicatorValue]
    """Do mais antigo para o mais recente. No IPCA, o dia 1 representa o mes."""


@dataclass(frozen=True)
class MarketIndicators:
    indicators: list[Indicator]
    missing: list[Name]
    """Os que nao foi possivel buscar e que tambem nao estao guardados."""


class IndicatorProvider:
    """Busca os indicadores e guarda cada um em `cache_dir` por uma hora."""

    def __init__(self, cache_dir: str | Path, fetch: Callable[[str], bytes] | None = None):
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._fetch = fetch or download

    def get(self, day: date) -> MarketIndicators:
        """O ultimo ano ate `day`; uma fonte fora do ar nao impede as outras."""
        # ao mesmo tempo: uma fonte lenta nao soma a sua espera a das outras
        with ThreadPoolExecutor(len(_SOURCES)) as pool:
            found = dict(zip(_SOURCES, pool.map(lambda n: self._load(n, day), _SOURCES)))
        indicators = [item for item in found.values() if isinstance(item, Indicator)]
        if not indicators:
            raise next(iter(found.values()))
        return MarketIndicators(indicators, [n for n in found if isinstance(found[n], Exception)])

    def _load(self, name: Name, day: date) -> Indicator | IndexSourceError:
        path = self._dir / f"indicator_{name}.json"
        start = day - timedelta(days=_DAYS)

        def download_rows() -> str:
            url, read = _SOURCES[name]
            data = parse_json(fetch_period(self._fetch, url, start, day), name)
            try:
                rows = {when.isoformat(): value for when, value in read(data)}
                if not rows or not all(map(math.isfinite, rows.values())):
                    raise ValueError("sem dados")
            except (LookupError, TypeError, AttributeError, ValueError) as exc:
                raise IndexSourceError(f"resposta inesperada de {name}: {exc!r}") from exc
            return json.dumps(rows)

        try:
            update(path, lambda: is_fresh(path, _REFRESH_SECONDS), path.exists, download_rows)
        except IndexSourceError as exc:
            _log.warning("indicador %s: %s", name, exc)
            return exc
        rows = sorted(json.loads(path.read_text(encoding="utf-8")).items())
        return Indicator(name, [IndicatorValue(date.fromisoformat(d), v) for d, v in rows])


def _read_sgs(data: list) -> Rows:
    return [(datetime.strptime(r["data"], "%d/%m/%Y").date(), float(r["valor"])) for r in data]


def _read_euro(data: dict) -> Rows:
    return [
        (datetime.fromisoformat(r["dataHoraCotacao"]).date(), float(r["cotacaoVenda"]))
        for r in data["value"]
    ]


def _read_ipca(data: list) -> Rows:
    series = data[0]["resultados"][0]["series"][0]["serie"]
    return [(datetime.strptime(month, "%Y%m").date(), float(v)) for month, v in series.items()]


_SOURCES: dict[Name, tuple[str, Callable[..., Rows]]] = {
    "selic_target": (_SGS_URL.replace("{code}", "432"), _read_sgs),
    "selic": (_SGS_URL.replace("{code}", "1178"), _read_sgs),
    "ipca_12m": (_IPCA_URL, _read_ipca),
    "usd": (_SGS_URL.replace("{code}", "1"), _read_sgs),
    "eur": (_EURO_URL, _read_euro),
}
