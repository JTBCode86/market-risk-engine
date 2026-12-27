"""Valor nominal atualizado (VNA) dos titulos publicos: IPCA do IBGE; Selic e Focus do BCB."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

from market_risk_engine.business_days import business_days
from market_risk_engine.cache import is_fresh, update

BASE_VALUE = 1000.0
_IPCA_BASE_MONTH = "200006"  # o VNA da NTN-B vale 1000 em 15/07/2000, com o indice de junho
_SELIC_START = date(2000, 7, 3)  # o VNA da LFT vale 1000 em 01/07/2000, um sabado
_SGS_MAX_YEARS = 9  # a API do BCB limita consultas diarias a 10 anos

_REFRESH_SECONDS = 6 * 3600

_IPCA_URL = (
    "https://servicodados.ibge.gov.br/api/v3/agregados/1737/periodos/"
    f"{_IPCA_BASE_MONTH}-210012/variaveis/2266?localidades=N1[all]"
)
_SELIC_URL = (
    "https://api.bcb.gov.br/dados/serie/bcdata.sgs.11/dados"
    "?formato=json&dataInicial={start:%d/%m/%Y}&dataFinal={end:%d/%m/%Y}"
)
_FOCUS_URL = (
    "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/"
    "ExpectativaMercadoMensais?$top=1&$format=json&$orderby=Data%20desc&$filter="
)


class IndexSourceError(RuntimeError):
    """IBGE ou BCB falhou, mudou o formato ou ainda nao publicou o dado."""


class StuckAnswerError(IndexSourceError):
    """O BCB respondeu 304 (nada mudou) a um pedido comum, defeito que se repete naquele periodo."""


class IndexProvider:
    """Busca os indices e guarda em `cache_dir` o que ja foi publicado."""

    def __init__(self, cache_dir: str | Path, fetch: Callable[[str], bytes] | None = None):
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._fetch = fetch or download

    def ntnb_vna(self, ref_date: date) -> float:
        """VNA da NTN-B: IPCA ate o ultimo dia 15 e, depois dele, pro rata por dia util.

        O pro rata usa o IPCA do mes se ja publicado, senao a mediana do Focus em `ref_date`.
        """
        return self.ntnb_vnas([ref_date])[0]

    def ntnb_vnas(self, days: list[date]) -> list[float]:
        """O VNA de cada dia, com a projecao do Focus no ultimo; `days` em ordem crescente."""
        end = days[-1]
        last_15 = _last_15(end)
        # o indice de um mes corrige o VNA no dia 15 do mes seguinte
        known, following = _month(_add_month(last_15, -1)), _month(last_15)
        index = self._ipca({known, following} if end > last_15 else {known})
        if known not in index:
            raise IndexSourceError(f"IPCA de {known} ainda nao publicado")
        if end > last_15 and following not in index:
            index[following] = index[known] * (1 + self._focus_ipca(last_15, end))
        return [_ntnb_vna(day, index) for day in days]

    def lft_vna(self, ref_date: date) -> float:
        """VNA da LFT: Selic acumulada ate o dia util anterior a `ref_date`."""
        if ref_date <= _SELIC_START:
            raise ValueError(f"a LFT exige data depois de {_SELIC_START}")
        rates = self._complete_selic(ref_date)
        vna = BASE_VALUE
        for day in sorted(rates):
            vna *= round(1 + rates[day] / 100, 8)
        return vna

    def selic_levels(self, days: list[date], share: float = 1.0) -> list[float]:
        """Quanto vale em cada dia 1 aplicado a Selic no primeiro; `days` em ordem crescente.

        A taxa de um dia rende ate o dia util seguinte. `share` e a parte dela: 1.1 = 110%.
        """
        rates = self._complete_selic(days[-1])
        level, levels = 1.0, []
        accrued = iter(sorted(day for day in rates if day >= days[0]))
        pending = next(accrued, None)
        for day in days:
            while pending is not None and pending < day:
                level *= 1 + share * rates[pending] / 100
                pending = next(accrued, None)
            levels.append(level)
        return levels

    def _complete_selic(self, ref_date: date) -> dict[date, float]:
        """As taxas de todos os dias uteis antes de `ref_date`."""
        rates = {day: rate for day, rate in self._selic(ref_date).items() if day < ref_date}
        expected = business_days(_SELIC_START, ref_date, as_of=ref_date)
        if len(rates) != expected:
            raise IndexSourceError(
                f"Selic incompleta ate {ref_date}: {len(rates)} de {expected} dias uteis; "
                "a taxa de um dia sai no dia util seguinte"
            )
        return rates

    def _ipca(self, months: set[str]) -> dict[str, float]:
        path = self._dir / "ipca.json"

        def published() -> bool:
            # o mes corrente pode ainda nao ter saido: nao pergunta de novo a cada calculo
            return months <= _read_json(path).keys() or is_fresh(path, _REFRESH_SECONDS)

        update(path, published, path.exists, self._download_ipca)
        return _read_json(path)

    def _download_ipca(self) -> str:
        data = parse_json(self._fetch(_IPCA_URL), "IBGE")
        try:
            series = data[0]["resultados"][0]["series"][0]["serie"]
            index = {month: float(value) for month, value in series.items()}
            if not all(value > 0 for value in index.values()):
                raise ValueError("indice nao positivo")
            index[_IPCA_BASE_MONTH]
        except (LookupError, TypeError, AttributeError, ValueError) as exc:
            raise IndexSourceError(f"resposta inesperada do IBGE: {exc!r}") from exc
        return json.dumps(index)

    def _focus_ipca(self, month: date, ref_date: date) -> float:
        path = self._dir / "focus.json"
        key = f"{month:%Y%m}_{ref_date}"

        def known() -> bool:
            return key in _read_json(path)

        def download() -> str:
            condition = (
                f"Indicador eq 'IPCA' and DataReferencia eq '{month:%m/%Y}' "
                f"and baseCalculo eq 0 and Data le '{ref_date}'"
            )
            data = parse_json(self._fetch(_FOCUS_URL + quote(condition)), "Focus")
            try:
                median = float(data["value"][0]["Mediana"])
            except (LookupError, TypeError, ValueError) as exc:
                raise IndexSourceError(
                    f"sem projecao do Focus para o IPCA de {month:%m/%Y}"
                ) from exc
            return json.dumps(_read_json(path) | {key: median})

        # o Focus sai uma vez por semana e pode completar dias que ja passaram
        update(path, lambda: known() and is_fresh(path, _REFRESH_SECONDS), known, download)
        return _read_json(path)[key] / 100

    def _selic(self, ref_date: date) -> dict[date, float]:
        path = self._dir / "selic.json"
        last_needed = ref_date - timedelta(days=1)

        def stored() -> dict[date, float]:
            return {date.fromisoformat(day): rate for day, rate in _read_json(path).items()}

        def next_day(rates: dict[date, float]) -> date:
            return max(rates) + timedelta(days=1) if rates else _SELIC_START

        def complete() -> bool:
            start = next_day(stored())
            return start > last_needed or business_days(start, ref_date, as_of=ref_date) == 0

        def download() -> str:
            rates = stored()
            start = next_day(rates)
            while start <= last_needed:
                end = min(date(start.year + _SGS_MAX_YEARS, 12, 31), last_needed)
                rows = parse_json(fetch_period(self._fetch, _SELIC_URL, start, end), "BCB")
                try:
                    for row in rows:
                        day = datetime.strptime(row["data"], "%d/%m/%Y").date()
                        rates[day] = float(row["valor"])
                except (LookupError, TypeError, ValueError) as exc:
                    raise IndexSourceError(f"resposta inesperada do BCB: {exc!r}") from exc
                start = end + timedelta(days=1)
            return json.dumps({day.isoformat(): rates[day] for day in sorted(rates)})

        # taxas que faltam nao tem substituto: o erro da fonte sempre sobe
        update(path, complete, lambda: False, download)
        return stored()


def fetch_period(fetch: Callable[[str], bytes], url: str, start: date, end: date) -> bytes:
    """Pede de `start` a `end`; se a resposta estiver presa no BCB, comeca um ou dois dias antes."""
    for extra in (0, 1):
        try:
            return fetch(url.format(start=start - timedelta(days=extra), end=end))
        except StuckAnswerError:
            pass
    return fetch(url.format(start=start - timedelta(days=2), end=end))


def download(url: str) -> bytes:
    try:
        with urlopen(url, timeout=30) as response:
            return response.read()
    except HTTPError as exc:
        # o SGS responde 404 quando nao ha taxa no periodo pedido
        if exc.code == 404 and "bcdata.sgs" in url:
            return b"[]"
        if exc.code == 304:
            raise StuckAnswerError(f"falha ao baixar indices: {exc}") from exc
        raise IndexSourceError(f"falha ao baixar indices: {exc}") from exc
    except OSError as exc:
        raise IndexSourceError(f"falha ao baixar indices: {exc}") from exc


def parse_json(content: bytes, source: str):
    try:
        return json.loads(content)
    except ValueError as exc:
        raise IndexSourceError(f"resposta inesperada: {source} nao devolveu JSON") from exc


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _ntnb_vna(day: date, index: dict[str, float]) -> float:
    last_15 = _last_15(day)
    known, following = _month(_add_month(last_15, -1)), _month(last_15)
    vna = BASE_VALUE * index[known] / index[_IPCA_BASE_MONTH]
    if day == last_15:
        return vna
    elapsed = business_days(last_15, day, as_of=day)
    total = business_days(last_15, _add_month(last_15), as_of=day)
    return vna * (index[following] / index[known]) ** (elapsed / total)


def _last_15(day: date) -> date:
    return day.replace(day=15) if day.day >= 15 else _add_month(day.replace(day=15), -1)


def _add_month(day: date, months: int = 1) -> date:
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, day.day)


def _month(day: date) -> str:
    return f"{day:%Y%m}"
