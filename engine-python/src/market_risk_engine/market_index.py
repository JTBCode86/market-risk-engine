"""Indice de acoes para o beta: a mediana dos fundos que copiam o Ibovespa (CVM, ODbL).

Os fundos informam o valor da cota todo dia, no Informe Diario. O nivel do indice acumula a variacao
mediana das cotas: ele serve para medir variacoes, e nao e a pontuacao do Ibovespa.
"""

from __future__ import annotations

import io
import time
import zipfile
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import pandas as pd

from market_risk_engine.cache import is_fresh, update
from market_risk_engine.cvm_data import CvmSourceError

FUNDS_URL = "https://dados.cvm.gov.br/dados/FI/CAD/DADOS/registro_fundo_classe.zip"
QUOTES_URL = "https://dados.cvm.gov.br/dados/FI/DOC/INF_DIARIO/DADOS/inf_diario_fi_{month:%Y%m}.zip"
MIN_FUNDS = 10
# intervalo entre downloads que o robots.txt da CVM pede
PAUSE_SECONDS = 10
_FUNDS_SECONDS = 30 * 24 * 3600
_QUOTES_SECONDS = 24 * 3600
# quando procurar de novo um mes que ainda nao saiu
_MISSING_SECONDS = 6 * 3600
# os fundos corrigem as cotas recentes; depois deste prazo, o mes guardado vale para sempre
_FINAL_DAYS = 35


class MarketIndexUnavailable(RuntimeError):
    """O indice ainda nao foi baixado."""


class _NotPublished(CvmSourceError):
    """O arquivo do mes ainda nao existe."""


class MarketIndexProvider:
    """`refresh` baixa e pode levar minutos; `get_levels` so le o que ja esta guardado."""

    def __init__(
        self,
        cache_dir: str | Path,
        fetch: Callable[[str], bytes | None] | None = None,
        pause: float = PAUSE_SECONDS,
    ):
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._fetch = fetch or _download
        self._pause = pause
        self._last_fetch: float | None = None

    def refresh(self, start: date, end: date) -> None:
        """Atualiza os meses de `start` a `end` que faltarem ou estiverem vencidos."""
        funds_path = self._dir / "index_funds.csv"

        def download_funds() -> str:
            content = self._get(FUNDS_URL)
            if content is None:
                raise CvmSourceError("cadastro de fundos da CVM nao encontrado")
            funds = parse_funds(content)
            return pd.DataFrame({"fund": funds}).to_csv(index=False, lineterminator="\n")

        for month in reversed(_months(start, end)):
            path = self._path(month)
            missing = path.with_suffix(".missing")
            if self._is_current(path, month) or is_fresh(missing, _MISSING_SECONDS):
                continue
            update(
                funds_path,
                lambda: is_fresh(funds_path, _FUNDS_SECONDS),
                funds_path.exists,
                download_funds,
            )
            funds = set(pd.read_csv(funds_path, dtype=str)["fund"])
            try:
                update(
                    path,
                    lambda path=path, month=month: self._is_current(path, month),
                    path.exists,
                    lambda month=month, funds=funds: self._download_quotes(month, funds),
                )
            except _NotPublished:
                missing.touch()

    def get_levels(self, start: date, end: date) -> pd.Series:
        """Nivel do indice por dia, de `start` a `end`; so as variacoes tem significado."""
        months = _months(start, end)
        tables = [pd.read_csv(p) for p in map(self._path, months) if p.exists()]
        # o ultimo mes pode ainda nao ter sido publicado
        if not tables or not all(self._path(m).exists() for m in months[:-1]):
            raise MarketIndexUnavailable(
                "o indice de mercado ainda nao esta disponivel: ele e baixado da CVM em segundo "
                "plano e, na primeira vez, leva alguns minutos"
            )
        levels = index_levels(pd.concat(tables))
        return levels.loc[pd.Timestamp(start) : pd.Timestamp(end)]

    def _path(self, month: date) -> Path:
        return self._dir / f"index_quotes_{month:%Y%m}.csv"

    @staticmethod
    def _is_current(path: Path, month: date) -> bool:
        if is_fresh(path, _QUOTES_SECONDS):
            return True
        if not path.exists():
            return False
        saved = datetime.fromtimestamp(path.stat().st_mtime, UTC).date()
        return saved > _next(month) + timedelta(days=_FINAL_DAYS)

    def _download_quotes(self, month: date, funds: set[str]) -> str:
        content = self._get(QUOTES_URL.format(month=month))
        if content is None:
            raise _NotPublished(f"{month:%m/%Y}")
        return parse_quotes(content, month, funds).to_csv(index=False, lineterminator="\n")

    def _get(self, url: str) -> bytes | None:
        if self._last_fetch is not None:
            time.sleep(max(0.0, self._last_fetch + self._pause - time.monotonic()))
        try:
            return self._fetch(url)
        finally:
            self._last_fetch = time.monotonic()


def parse_funds(content: bytes) -> list[str]:
    """CNPJ das classes de fundos em funcionamento que copiam o Ibovespa."""
    columns = ["CNPJ_Classe", "Situacao", "Indicador_Desempenho", "Classificacao_Anbima"]
    try:
        with (
            zipfile.ZipFile(io.BytesIO(content)) as archive,
            archive.open("registro_classe.csv") as file,
        ):
            # quoting=3: ha nomes com aspas sem par
            rows = pd.read_csv(
                file, sep=";", encoding="latin-1", dtype=str, usecols=columns, quoting=3
            )
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise CvmSourceError(f"cadastro inesperado de fundos da CVM: {exc}") from exc
    chosen = rows[
        rows["Situacao"].str.startswith("Em Funcionamento", na=False)
        & (rows["Indicador_Desempenho"] == "Ibovespa")
        & rows["Classificacao_Anbima"].str.endswith("Ações Indexados", na=False)
    ]
    funds = sorted(set(chosen["CNPJ_Classe"].map(_digits)))
    if len(funds) < MIN_FUNDS:
        raise CvmSourceError(f"cadastro da CVM com so {len(funds)} fundos que copiam o Ibovespa")
    return funds


def parse_quotes(content: bytes, month: date, funds: set[str]) -> pd.DataFrame:
    """Cotas diarias dos fundos escolhidos: `day`, `fund` e `quote`."""
    columns = ["CNPJ_FUNDO_CLASSE", "ID_SUBCLASSE", "DT_COMPTC", "VL_QUOTA"]
    parts = []
    try:
        with (
            zipfile.ZipFile(io.BytesIO(content)) as archive,
            archive.open(f"inf_diario_fi_{month:%Y%m}.csv") as file,
        ):
            # em partes: o mes tem cerca de 500 mil linhas, e so umas mil interessam
            for rows in pd.read_csv(
                file, sep=";", encoding="latin-1", dtype=str, usecols=columns, chunksize=100_000
            ):
                fund = rows["CNPJ_FUNDO_CLASSE"].map(_digits)
                parts.append(rows.assign(fund=fund)[fund.isin(funds)])
        chosen = pd.concat(parts)
        table = pd.DataFrame(
            {
                "day": pd.to_datetime(chosen["DT_COMPTC"], format="%Y-%m-%d").dt.date,
                # cada subclasse tem a sua cota
                "fund": chosen["fund"] + "/" + chosen["ID_SUBCLASSE"].fillna(""),
                "quote": chosen["VL_QUOTA"].astype(float),
            }
        )
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise CvmSourceError(f"arquivo inesperado da CVM ({month:%m/%Y}): {exc}") from exc
    table = table[table["quote"] > 0]
    if table.empty:
        raise CvmSourceError(f"arquivo da CVM sem os fundos do indice ({month:%m/%Y})")
    return table.drop_duplicates(["day", "fund"], keep="last")


def index_levels(quotes: pd.DataFrame) -> pd.Series:
    """Acumula a variacao mediana dos fundos; so dias com pelo menos `MIN_FUNDS` cotas."""
    table = quotes.pivot(index="day", columns="fund", values="quote").sort_index()
    table.index = pd.to_datetime(table.index)
    # o dia mais recente comeca com poucos fundos: sai antes, para nao virar um buraco nos outros
    table = table[table.count(axis=1) >= MIN_FUNDS]
    changes = table.pct_change(fill_method=None)
    median = changes.median(axis=1).where(changes.count(axis=1) >= MIN_FUNDS)
    # sem variacao confiavel, o nivel anterior nao se liga ao seguinte
    if median.iloc[1:].isna().any():
        broken = median.index[1:][median.iloc[1:].isna()][-1]
        median = median.loc[broken:]
    return (1 + median.fillna(0.0)).cumprod()


def _digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit()).zfill(14)


def _next(month: date) -> date:
    return (month + timedelta(days=32)).replace(day=1)


def _months(start: date, end: date) -> list[date]:
    months = [start.replace(day=1)]
    while (following := _next(months[-1])) <= end:
        months.append(following)
    return months


def _download(url: str) -> bytes | None:
    try:
        with urlopen(url, timeout=60) as response:
            return response.read()
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise CvmSourceError(f"falha ao baixar os fundos da CVM: {exc}") from exc
    except OSError as exc:
        raise CvmSourceError(f"falha ao baixar os fundos da CVM: {exc}") from exc
