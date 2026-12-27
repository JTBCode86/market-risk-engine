"""Recorta os dados publicos que os testes usam sem internet, em `tests/market`.

Uso: `python scripts/freeze_market.py PASTA`. Os arquivos originais, cerca de 190 MB, ficam em
PASTA e nao sao baixados de novo. As fontes, as licencas e o que muda ao trocar a data estao em
tests/market/README.md.
"""

from __future__ import annotations

import gzip
import io
import json
import sys
import tempfile
import time
import zipfile
from datetime import timedelta
from pathlib import Path
from urllib.request import urlopen

import pandas as pd

from market_risk_engine import backtest, cvm_data, fund_income, market_index, treasury_curves
from market_risk_engine.index_data import IndexProvider, download

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from frozen_market import AS_OF, FOLDER, fictitious_ipca

# uma debenture com muitos fundos e tres FIIs: o RBVA11 dividiu as cotas em maio de 2025, e o
# AUGM11 devolve parte do capital quase todo mes
DEBENTURES = ["CPLDA1"]
FUNDS = ["HGLG11", "RBVA11", "AUGM11"]
# a fonte limita o ritmo dos downloads
PAUSE_SECONDS = market_index.PAUSE_SECONDS


def main(originals: Path) -> None:
    originals.mkdir(parents=True, exist_ok=True)
    FOLDER.mkdir(exist_ok=True)
    freeze_treasury(originals)
    freeze_indexes()
    freeze_debentures(originals)
    freeze_market_funds(originals)
    freeze_fund_income(originals)
    for path in sorted(FOLDER.iterdir()):
        print(f"{path.name}: {path.stat().st_size / 1024:.0f} KB")


def freeze_treasury(originals: Path) -> None:
    content = original(originals, treasury_curves.TESOURO_URL)
    rows = read_csv(io.BytesIO(content))
    days = pd.to_datetime(rows["Data Base"], format="%d/%m/%Y").dt.date
    margin = backtest.LOOKBACK_DAYS + treasury_curves.MAX_LOOKBACK_DAYS
    kept = rows[(days >= AS_OF - timedelta(days=margin)) & (days <= AS_OF)]
    write_gzip("treasury.csv.gz", to_csv(kept))


def freeze_indexes() -> None:
    """Selic desde 2000, que o VNA da LFT exige, e a projecao do Focus."""
    selic: dict[str, str] = {}
    focus = {}

    def record(url: str) -> bytes:
        if "servicodados.ibge" in url:
            return fictitious_ipca()
        content = download(url)
        if "bcdata.sgs" in url:
            selic.update({row["data"]: row["valor"] for row in json.loads(content)})
        else:
            focus.update(json.loads(content))
        return content

    with tempfile.TemporaryDirectory() as folder:
        provider = IndexProvider(folder, record)
        provider.lft_vna(AS_OF)
        provider.ntnb_vna(AS_OF)
    rows = [{"data": day, "valor": rate} for day, rate in selic.items()]
    write_gzip("selic.json.gz", json.dumps(rows).encode())
    (FOLDER / "focus.json").write_bytes(json.dumps(focus, indent=1).encode())


def freeze_debentures(originals: Path) -> None:
    month = (AS_OF.replace(day=1) - timedelta(days=1)).replace(day=1)
    name = f"cda_fi_BLC_4_{month:%Y%m}.csv"
    rows = member(original(originals, cvm_data.CVM_URL.format(month=month)), name)
    kept = rows[rows["CD_ATIVO"].isin(DEBENTURES)][cvm_data._COLUMNS]
    write_zip(f"debentures_{month:%Y%m}.zip", {name: kept})


def freeze_market_funds(originals: Path) -> None:
    content = original(originals, market_index.FUNDS_URL)
    funds = set(market_index.parse_funds(content))
    name = "registro_classe.csv"
    # quoting=3: ha nomes com aspas sem par
    rows = member(content, name, quoting=3)
    columns = ["CNPJ_Classe", "Situacao", "Indicador_Desempenho", "Classificacao_Anbima"]
    chosen = rows["CNPJ_Classe"].map(market_index._digits).isin(funds)
    write_zip("funds.zip", {name: rows[chosen][columns]})
    for month in market_index._months(AS_OF - timedelta(days=365), AS_OF):
        name = f"inf_diario_fi_{month:%Y%m}.csv"
        rows = member(original(originals, market_index.QUOTES_URL.format(month=month)), name)
        chosen = rows["CNPJ_FUNDO_CLASSE"].map(market_index._digits).isin(funds)
        kept = rows[chosen & (rows["DT_COMPTC"] <= AS_OF.isoformat())]
        columns = ["CNPJ_FUNDO_CLASSE", "ID_SUBCLASSE", "DT_COMPTC", "VL_QUOTA"]
        write_zip(f"quotes_{month:%Y%m}.zip", {name: kept[columns]})


def freeze_fund_income(originals: Path) -> None:
    codes = {ticker[:4] for ticker in FUNDS}
    for year in range(AS_OF.year - 2, AS_OF.year + 1):
        content = original(originals, fund_income.INCOME_URL.format(year=year))
        table = fund_income.parse_income(content, year)
        chosen = set(table[table["code"].isin(codes)]["fund"])
        files = {}
        for kind in ("complemento", "geral"):
            name = f"inf_mensal_fii_{kind}_{year}.csv"
            rows = member(content, name)
            fund = "CNPJ_Fundo_Classe" if "CNPJ_Fundo_Classe" in rows else "CNPJ_Fundo"
            columns = [fund, "Data_Referencia", "Versao"]
            if kind == "geral":
                columns += [fund.replace("CNPJ", "Nome"), "Codigo_ISIN"]
            else:
                columns += list(fund_income._NUMBERS.values())
            own = rows[fund].str.replace(r"\D", "", regex=True).isin(chosen)
            files[name] = rows[own & (rows["Data_Referencia"] < f"{AS_OF:%Y-%m}")][columns]
        write_zip(f"fund_income_{year}.zip", files)


def original(folder: Path, url: str) -> bytes:
    path = folder / url.rsplit("/", 1)[1]
    if not path.exists():
        print("baixando", url)
        with urlopen(url, timeout=300) as response:
            content = response.read()
        path.write_bytes(content)
        time.sleep(PAUSE_SECONDS)
    return path.read_bytes()


def member(content: bytes, name: str, **options) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(content)) as archive, archive.open(name) as file:
        return read_csv(file, **options)


def read_csv(file, **options) -> pd.DataFrame:
    """Tudo como texto: o recorte repete os valores exatamente como a fonte escreveu."""
    return pd.read_csv(
        file, sep=";", encoding="latin-1", dtype=str, keep_default_na=False, **options
    )


def to_csv(rows: pd.DataFrame) -> bytes:
    if rows.empty:
        raise SystemExit("recorte vazio: a fonte mudou ou a data nao tem dados")
    return rows.to_csv(index=False, sep=";", lineterminator="\n").encode("latin-1")


def write_gzip(name: str, content: bytes) -> None:
    # sem a hora da gravacao, repetir o recorte da o mesmo arquivo
    (FOLDER / name).write_bytes(gzip.compress(content, mtime=0))


def write_zip(name: str, files: dict[str, pd.DataFrame]) -> None:
    with zipfile.ZipFile(FOLDER / name, "w", zipfile.ZIP_DEFLATED) as archive:
        for member_name, rows in files.items():
            info = zipfile.ZipInfo(member_name)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, to_csv(rows))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]))
