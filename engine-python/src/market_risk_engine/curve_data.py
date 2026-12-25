"""Curvas DI, pre e IPCA do arquivo diario de taxas de mercado para swaps da B3 (TaxaSwap).

Os termos da B3 permitem apenas uso pessoal: nao versione nem redistribua os dados baixados.

Para baixar o ultimo ano de curvas (uns minutos na primeira vez):
    python -m market_risk_engine.curve_data
"""

from __future__ import annotations

import csv
import io
import os
import time
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import urlopen

from market_risk_engine.business_days import business_days
from market_risk_engine.curves import Curve

B3_URL = "https://www.b3.com.br/pesquisapregao/download?filelist=TS{day:%y%m%d}.ex_"
MAX_LOOKBACK_DAYS = 10
# a B3 bloqueia temporariamente quem baixa muitos arquivos em sequencia (erro 429)
PAUSE_SECONDS = 1.0
MAX_DOWNLOADS = 20
# depois desse prazo, um dia sem arquivo e tratado como dia sem pregao
_SETTLED_AFTER = timedelta(days=7)

# codigos no arquivo: DI x pre, LTN e DI x IPCA cupom limpo
_CODES = {"PRE": "di", "TPR": "pre", "DPL": "ipca"}
_LTN_CODE = "010"
_LINE_LENGTH = 72


class CurveSourceError(RuntimeError):
    """A B3 falhou, nao tem o arquivo ou mudou o formato."""


@dataclass(frozen=True)
class CurveSet:
    ref_date: date
    di: Curve
    """Juros do DI futuro."""
    pre: Curve
    """Prefixada do Tesouro (LTN); termina na ultima LTN."""
    ipca: Curve
    """Taxa real acima do IPCA (cupom limpo)."""


class B3CurveProvider:
    """Baixa as curvas da B3 e guarda em `cache_dir` (use uma pasta fora do Git, ex.: .cache)."""

    def __init__(
        self,
        cache_dir: str | Path,
        fetch: Callable[[date], bytes] | None = None,
        pause: float = PAUSE_SECONDS,
    ):
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._fetch = fetch or _download
        self._pause = pause

    def get_curves(self, day: date) -> CurveSet:
        """Curvas de `day` ou do ultimo pregao anterior; confira a data em `ref_date`."""
        for offset in range(MAX_LOOKBACK_DAYS + 1):
            candidate = day - timedelta(days=offset)
            if candidate.weekday() >= 5:
                continue
            curves = self._load(candidate)
            if curves is not None:
                return curves
        raise CurveSourceError(f"sem curvas da B3 nos {MAX_LOOKBACK_DAYS} dias ate {day}")

    def get_history(
        self, start: date, end: date, max_downloads: int | None = MAX_DOWNLOADS
    ) -> list[CurveSet]:
        """Curvas de cada pregao entre `start` e `end` (inclusive), em ordem de data.

        Se faltarem mais de `max_downloads` dias no cache, falha sem baixar nada.
        """
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        days = [d for d in days if business_days(d, d + timedelta(days=1))]
        missing = [d for d in days if not (self._path(d).exists() or self._no_file(d).exists())]
        if max_downloads is not None and len(missing) > max_downloads:
            raise CurveSourceError(
                f"faltam {len(missing)} dias de curvas no cache; "
                "baixe antes com: python -m market_risk_engine.curve_data"
            )
        for i, day in enumerate(missing):
            if i:
                time.sleep(self._pause)
            self._load(day)
        return [curves for d in days if (curves := self._cached(d)) is not None]

    def _path(self, day: date) -> Path:
        return self._dir / f"b3_curves_{day}.csv"

    def _no_file(self, day: date) -> Path:
        return self._dir / f"b3_curves_{day}.none"

    def _cached(self, day: date) -> CurveSet | None:
        path = self._path(day)
        return _read_cache(path, day) if path.exists() else None

    def _load(self, day: date) -> CurveSet | None:
        if (cached := self._cached(day)) is not None or self._no_file(day).exists():
            return cached
        text = _extract(self._fetch(day))
        if text is None:
            if day < date.today() - _SETTLED_AFTER:
                self._no_file(day).touch()
            return None
        curves = parse_taxaswap(text)
        if curves.ref_date != day:
            raise CurveSourceError(f"a B3 devolveu dados de {curves.ref_date}, e nao de {day}")
        _write_cache(self._path(day), curves)
        return curves


def default_cache_dir() -> str:
    return os.environ.get("MRE_CACHE_DIR", ".cache")


def parse_taxaswap(text: str) -> CurveSet:
    """Le as tres curvas do TaxaSwap.txt (largura fixa, taxa em % com 7 casas decimais)."""
    points: dict[str, dict[int, float]] = {name: {} for name in _CODES.values()}
    dates: set[str] = set()
    last_ltn = 0
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        if len(line) != _LINE_LENGTH:
            raise CurveSourceError(f"formato inesperado no TaxaSwap, linha {number}")
        code = line[21:26].strip()
        if code not in _CODES and code != _LTN_CODE:
            continue
        try:
            business_days = int(line[46:51])
            rate = int(line[51:66]) / 1e7 / 100
        except ValueError as exc:
            raise CurveSourceError(f"formato inesperado no TaxaSwap, linha {number}") from exc
        dates.add(line[11:19])
        if code == _LTN_CODE:
            last_ltn = max(last_ltn, business_days)
        else:
            points[_CODES[code]][business_days] = rate

    # depois da ultima LTN a B3 so repete a taxa: nao e preco de mercado
    points["pre"] = {d: r for d, r in points["pre"].items() if d <= last_ltn}
    if len(dates) != 1:
        raise CurveSourceError("TaxaSwap sem as curvas esperadas ou com datas misturadas")
    try:
        ref_date = datetime.strptime(dates.pop(), "%Y%m%d").date()
        return _build(ref_date, points)
    except ValueError as exc:
        raise CurveSourceError(f"TaxaSwap invalido: {exc}") from exc


def _build(ref_date: date, points: dict[str, dict[int, float]]) -> CurveSet:
    curves = {}
    for name, by_day in points.items():
        days = sorted(by_day)
        curves[name] = Curve(name, ref_date, tuple(days), tuple(by_day[d] for d in days))
    return CurveSet(ref_date, **curves)


def _download(day: date) -> bytes:
    try:
        with urlopen(B3_URL.format(day=day), timeout=30) as response:
            return response.read()
    except OSError as exc:  # inclui URLError, HTTPError e timeout
        raise CurveSourceError(f"falha ao baixar as curvas da B3: {exc}") from exc


def _extract(content: bytes) -> str | None:
    """Abre o zip da B3, que contem outro zip com o TaxaSwap.txt; None se nao houve pregao."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as outer:
            if not outer.namelist():
                return None
            inner_content = outer.read(outer.namelist()[0])
        with zipfile.ZipFile(io.BytesIO(inner_content)) as inner:
            return inner.read("TaxaSwap.txt").decode("latin-1")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise CurveSourceError(f"arquivo inesperado da B3: {exc}") from exc


def _write_cache(path: Path, curves: CurveSet) -> None:
    # grava em arquivo temporario: uma interrupcao nao deixa cache pela metade
    temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["curve", "business_days", "rate"])
        for curve in (curves.di, curves.pre, curves.ipca):
            for days, rate in zip(curve.business_days, curve.rates, strict=True):
                writer.writerow([curve.name, days, repr(rate)])
    temporary.replace(path)


def _read_cache(path: Path, day: date) -> CurveSet:
    points: dict[str, dict[int, float]] = {name: {} for name in _CODES.values()}
    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            points[row["curve"]][int(row["business_days"])] = float(row["rate"])
    return _build(day, points)


def main() -> None:
    end = date.today() - timedelta(days=1)
    provider = B3CurveProvider(default_cache_dir())
    print(f"Baixando as curvas da B3 ate {end}; se parar, rode de novo para continuar.")
    try:
        history = provider.get_history(end - timedelta(days=365), end, max_downloads=None)
    except CurveSourceError as exc:
        raise SystemExit(f"{exc}\nEspere alguns minutos e rode de novo.") from exc
    print(f"{len(history)} dias de curvas no cache.")


if __name__ == "__main__":
    main()
