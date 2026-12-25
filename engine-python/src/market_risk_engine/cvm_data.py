"""Precos mensais de debentures, tirados da carteira dos fundos (CVM, dados abertos, ODbL).

Cada fundo informa quantidade e valor de mercado no fim do mes. O preco e a mediana entre os
fundos, aceita so quando ha fundos suficientes e eles concordam.
"""

from __future__ import annotations

import io
import time
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import pandas as pd

CVM_URL = "https://dados.cvm.gov.br/dados/FI/DOC/CDA/DADOS/cda_fi_{month:%Y%m}.zip"
MIN_FUNDS = 5
MAX_DISPERSION = 0.01
_MONTHS_BACK = 3
# os fundos corrigem os meses recentes, e a CVM republica o arquivo
_REFRESH_SECONDS = 7 * 24 * 3600
_COLUMNS = ["DT_COMPTC", "TP_APLIC", "CD_ATIVO", "QT_POS_FINAL", "VL_MERC_POS_FINAL"]


class CvmSourceError(RuntimeError):
    """A CVM falhou, nao tem arquivo recente ou mudou o formato."""


@dataclass(frozen=True)
class FundPrice:
    ref_date: date
    price: float
    funds: int
    """Quantos registros de fundos formaram o preco."""


class CvmPriceProvider:
    def __init__(self, cache_dir: str | Path, fetch: Callable[[date], bytes | None] | None = None):
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._fetch = fetch or _download

    def get_prices(self, day: date) -> dict[str, FundPrice]:
        """Precos por codigo, do ultimo fim de mes publicado ate `day` (no maximo 3 meses)."""
        month = (day + timedelta(days=1)).replace(day=1)
        for _ in range(_MONTHS_BACK):
            month = (month - timedelta(days=1)).replace(day=1)
            table = self._load(month)
            if table is not None:
                return {
                    row.ticker: FundPrice(
                        date.fromisoformat(row.ref_date), float(row.price), int(row.funds)
                    )
                    for row in table.itertuples()
                }
        raise CvmSourceError(f"a CVM nao tem carteira de fundos nos {_MONTHS_BACK} meses ate {day}")

    def _load(self, month: date) -> pd.DataFrame | None:
        path = self._dir / f"cvm_debentures_{month:%Y%m}.csv"
        cached = path.exists()
        if cached and time.time() - path.stat().st_mtime < _REFRESH_SECONDS:
            return pd.read_csv(path)
        try:
            content = self._fetch(month)
        except CvmSourceError:
            if cached:
                return pd.read_csv(path)
            raise
        if content is None:
            return None
        table = parse_holdings(content, month)
        temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        table.to_csv(temporary, index=False)
        temporary.replace(path)
        return table


def parse_holdings(content: bytes, month: date) -> pd.DataFrame:
    """Preco mediano por debenture, so das que passam nos filtros de qualidade."""
    try:
        with (
            zipfile.ZipFile(io.BytesIO(content)) as archive,
            archive.open(f"cda_fi_BLC_4_{month:%Y%m}.csv") as file,
        ):
            rows = pd.read_csv(file, sep=";", encoding="latin-1", usecols=_COLUMNS)
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise CvmSourceError(f"arquivo inesperado da CVM ({month:%m/%Y}): {exc}") from exc
    rows = rows[
        rows["TP_APLIC"].astype(str).str.startswith("Deb")
        & rows["CD_ATIVO"].notna()
        & (rows["QT_POS_FINAL"] > 0)
        & (rows["VL_MERC_POS_FINAL"] > 0)
    ]
    if rows.empty:
        raise CvmSourceError(f"arquivo da CVM sem debentures ({month:%m/%Y})")
    rows = rows.assign(
        ticker=rows["CD_ATIVO"].str.strip().str.upper(),
        price=rows["VL_MERC_POS_FINAL"] / rows["QT_POS_FINAL"],
    )
    groups = rows.groupby("ticker")["price"]
    median = groups.median()
    table = pd.DataFrame({"ref_date": rows["DT_COMPTC"].max(), "price": median})
    table["funds"] = groups.size()
    dispersion = (groups.quantile(0.75) - groups.quantile(0.25)) / median
    good = (table["funds"] >= MIN_FUNDS) & (dispersion <= MAX_DISPERSION)
    return table[good].reset_index()


def _download(month: date) -> bytes | None:
    try:
        with urlopen(CVM_URL.format(month=month), timeout=60) as response:
            return response.read()
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise CvmSourceError(f"falha ao baixar dados da CVM: {exc}") from exc
    except OSError as exc:
        raise CvmSourceError(f"falha ao baixar dados da CVM: {exc}") from exc
