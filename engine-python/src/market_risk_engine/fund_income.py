"""Rendimento e amortizacao mensais dos FIIs, do informe mensal da CVM (dados abertos, ODbL).

O fundo informa percentuais sobre o valor patrimonial da cota no fim do mes anterior; multiplicados,
dao os reais por cota. Cada fundo preenche o seu, e ha erros: o que parece errado fica de fora, com
o motivo.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.error import HTTPError
from urllib.request import urlopen

import pandas as pd

from market_risk_engine.cache import is_fresh, update
from market_risk_engine.cvm_data import CvmSourceError

INCOME_URL = "https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_{year}.zip"
# acima disso, em geral, o fundo escreveu 0,94% como 0,94
MAX_YIELD = 0.10
# fora desta faixa, a cota mudou de tamanho (desdobramento ou grupamento) ou ha erro
_NAV_CHANGE = (0.67, 1.5)
# o ano corrente recebe meses novos; os anteriores, so correcoes
_CURRENT_SECONDS = 24 * 3600
_PAST_SECONDS = 30 * 24 * 3600
_MISSING_SECONDS = 6 * 3600
_TICKER = re.compile(r"([A-Z0-9]{4})11B?")
_NUMBERS = {
    "holders": "Total_Numero_Cotistas",
    "units": "Cotas_Emitidas",
    "nav": "Valor_Patrimonial_Cotas",
    "income": "Percentual_Dividend_Yield_Mes",
    "amortization": "Percentual_Amortizacao_Cotas_Mes",
    "growth": "Percentual_Rentabilidade_Patrimonial_Mes",
}

Problem = Literal["missing", "negative", "too_high", "repeated", "unit_changed", "bad_unit_value"]


@dataclass(frozen=True)
class MonthIncome:
    month: date
    """Primeiro dia do mes a que o informe se refere."""
    income: float
    """R$ por cota, na quantidade de cotas do fim do periodo; zero se houver problema."""
    amortization: float
    problem: Problem | None = None


@dataclass(frozen=True)
class FundIncome:
    name: str
    months: list[MonthIncome]


class FundIncomeProvider:
    def __init__(self, cache_dir: str | Path, fetch: Callable[[int], bytes | None] | None = None):
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._fetch = fetch or _download

    def get_income(self, tickers: list[str], first: date, last: date) -> dict[str, FundIncome]:
        """Os meses de `first` a `last` de cada FII; quem a CVM nao tem fica fora do resultado."""
        codes = {t: m[1] for t in tickers if (m := _TICKER.fullmatch(t.strip().upper()))}
        if not codes:
            return {}
        # o primeiro mes depende da cota do mes anterior
        before = shift_month(first, -1)
        years = [self._load(year) for year in range(before.year, last.year + 1)]
        tables = [table for table in years if table is not None]
        if not tables:
            raise CvmSourceError(f"a CVM nao tem informes de FIIs de {first:%m/%Y} a {last:%m/%Y}")
        rows = pd.concat(tables, ignore_index=True)
        found = {}
        for ticker, code in codes.items():
            same = rows[rows["code"] == code]
            if same.empty:
                continue
            # poucos codigos aparecem em dois fundos: fica o que tem mais cotistas
            fund = same.loc[same["holders"].fillna(0).idxmax(), "fund"]
            own = rows[rows["fund"] == fund].sort_values("month")
            found[ticker] = FundIncome(str(own["name"].iloc[-1]), monthly_income(own, first, last))
        return found

    def _load(self, year: int) -> pd.DataFrame | None:
        path = self._dir / f"fii_income_{year}.csv"
        missing = path.with_suffix(".missing")
        if is_fresh(missing, _MISSING_SECONDS):
            return None
        max_age = _CURRENT_SECONDS if year >= date.today().year else _PAST_SECONDS

        def download() -> str:
            content = self._fetch(year)
            if content is None:
                raise _NotPublished(str(year))
            return parse_income(content, year).to_csv(index=False, lineterminator="\n")

        try:
            update(path, lambda: is_fresh(path, max_age), path.exists, download)
        except _NotPublished:
            missing.touch()
            return None
        return pd.read_csv(path, dtype={"fund": str, "code": str, "name": str, "month": str})


class _NotPublished(CvmSourceError):
    """O arquivo do ano ainda nao existe."""


def parse_income(content: bytes, year: int) -> pd.DataFrame:
    """Uma linha por fundo e mes, com a ultima versao de cada informe."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            values = _read(archive, f"inf_mensal_fii_complemento_{year}.csv")
            names = _read(archive, f"inf_mensal_fii_geral_{year}.csv")
        key = ["fund", "Data_Referencia", "Versao"]
        names = names.drop_duplicates(key, keep="last").rename(columns=_name_column)
        rows = values.merge(names[[*key, "name", "Codigo_ISIN"]], on=key, how="left")
        # o codigo da cota na bolsa: BRHGLGCTF004 e HGLG11
        isin = rows["Codigo_ISIN"].str.strip().str.upper()
        table = pd.DataFrame(
            {
                "fund": rows["fund"],
                "month": pd.to_datetime(rows["Data_Referencia"]).dt.strftime("%Y-%m-01"),
                "version": rows["Versao"].astype(int),
                "code": isin.str.extract(r"^BR(\w{4})CTF")[0],
                "name": rows["name"].str.strip(),
            }
            | {name: pd.to_numeric(rows[column], "coerce") for name, column in _NUMBERS.items()}
        )
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise CvmSourceError(f"informe inesperado dos FIIs ({year}): {exc}") from exc
    if table["code"].isna().all():
        raise CvmSourceError(f"informe dos FIIs sem os codigos da bolsa ({year})")
    table = table.sort_values(["fund", "month", "version"])
    return table.drop_duplicates(["fund", "month"], keep="last").drop(columns="version")


def monthly_income(rows: pd.DataFrame, first: date, last: date) -> list[MonthIncome]:
    """Reais por cota de cada mes de um fundo, na quantidade de cotas do ultimo mes."""
    by_month = {date.fromisoformat(row.month): row for row in rows.itertuples()}
    result: list[MonthIncome] = []
    # quantas cotas de hoje cada cota daquele mes virou
    factor = 1.0
    month = last
    while month >= first:
        row, previous = by_month.get(month), by_month.get(shift_month(month, -1))
        split = _split(row, previous)
        problem = _problem(row, previous, split)
        if problem:
            result.append(MonthIncome(month, 0.0, 0.0, problem))
        else:
            paid = [
                0.0 if pd.isna(value) else float(value * previous.nav / factor)
                for value in (row.income, row.amortization)
            ]
            result.append(MonthIncome(month, *paid))
        factor *= split
        month = shift_month(month, -1)
    return result[::-1]


def _problem(row, previous, split: float) -> Problem | None:
    # tudo zero e um informe sem preencher: ate um fundo parado tem alguma variacao
    if row is None or pd.isna(row.income) or not (row.income or row.amortization or row.growth):
        return "missing"
    amortization = 0.0 if pd.isna(row.amortization) else row.amortization
    if row.income < 0 or amortization < 0:
        return "negative"
    if row.income > MAX_YIELD or amortization > 1:
        return "too_high"
    if row.income == amortization > 0:
        return "repeated"
    if split != 1:
        # nao da para saber se o valor e da cota antiga ou da nova
        return "unit_changed"
    if previous is None or not previous.nav > 0 or not row.nav > 0:
        return "bad_unit_value"
    if not _NAV_CHANGE[0] < row.nav / previous.nav + amortization < _NAV_CHANGE[1]:
        return "bad_unit_value"
    return None


def _split(row, previous) -> float:
    """Em quantas cotas cada uma virou no mes: 10 em um desdobramento, 0.1 em um grupamento."""
    if row is None or previous is None:
        return 1.0
    if not (row.nav > 0 and previous.nav > 0 and row.units > 0 and previous.units > 0):
        return 1.0
    value, units = row.nav / previous.nav, row.units / previous.units
    # no desdobramento as cotas aumentam na mesma proporcao em que o valor cai
    if _NAV_CHANGE[0] < value < _NAV_CHANGE[1] or not 0.85 < value * units < 1.15:
        return 1.0
    return float(round(units)) if units > 1 else 1 / round(1 / units)


def _read(archive: zipfile.ZipFile, name: str) -> pd.DataFrame:
    with archive.open(name) as file:
        table = pd.read_csv(file, sep=";", encoding="latin-1", dtype=str)
    # nos arquivos antigos a coluna e CNPJ_Fundo
    column = "CNPJ_Fundo_Classe" if "CNPJ_Fundo_Classe" in table else "CNPJ_Fundo"
    return table.assign(fund=table[column].str.replace(r"\D", "", regex=True))


def _name_column(column: str) -> str:
    return "name" if column in ("Nome_Fundo_Classe", "Nome_Fundo") else column


def shift_month(month: date, months: int) -> date:
    index = month.year * 12 + month.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def _download(year: int) -> bytes | None:
    try:
        with urlopen(INCOME_URL.format(year=year), timeout=60) as response:
            return response.read()
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise CvmSourceError(f"falha ao baixar os informes dos FIIs: {exc}") from exc
    except OSError as exc:
        raise CvmSourceError(f"falha ao baixar os informes dos FIIs: {exc}") from exc
