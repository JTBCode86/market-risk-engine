"""O mercado de um dia guardado em `tests/market`, lido pelos mesmos provedores do sistema.

Os provedores recebem os arquivos no formato da fonte, como se tivessem acabado de baixa-los.
"""

import gzip
import json
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from market_risk_engine.cvm_data import CvmPriceProvider
from market_risk_engine.fund_income import FundIncomeProvider
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.market_data import CsvPriceProvider, PriceRouter
from market_risk_engine.market_history import MarketSources
from market_risk_engine.market_index import FUNDS_URL, MarketIndexProvider
from market_risk_engine.treasury_curves import TreasuryCurveProvider

# o ultimo pregao antes do Natal de 2026; ao trocar, refaca o recorte (scripts/freeze_market.py)
AS_OF = date(2026, 12, 23)
FOLDER = Path(__file__).parent / "market"
# com 0,5% ao mes, o VNA da NTN-B fica perto do verdadeiro
MONTHLY_IPCA = 0.005


def frozen_sources(cache_dir: Path, prices_csv: str | None = None) -> MarketSources:
    """As fontes do sistema com o mercado de `AS_OF`; os precos sao DEMO ou os de `prices_csv`."""
    market_index = MarketIndexProvider(cache_dir, _fetch_market_funds, pause=0)
    market_index.refresh(AS_OF - timedelta(days=365), AS_OF)
    return MarketSources(
        PriceRouter(CsvPriceProvider(StringIO(prices_csv)) if prices_csv else None),
        TreasuryCurveProvider(cache_dir, lambda: _unzip("treasury.csv.gz")),
        IndexProvider(cache_dir, _fetch_index),
        CvmPriceProvider(cache_dir, lambda month: _read(f"debentures_{month:%Y%m}.zip")),
        market_index,
        FundIncomeProvider(cache_dir, lambda year: _read(f"fund_income_{year}.zip")),
    )


def fictitious_ipca() -> bytes:
    """Uma resposta no formato do IBGE, com inflacao constante, ate o mes anterior a `AS_OF`."""
    first = 2000 * 12 + 5
    months = range(first, AS_OF.year * 12 + AS_OF.month - 1)
    series = {
        f"{month // 12}{month % 12 + 1:02d}": str(1000 * (1 + MONTHLY_IPCA) ** (month - first))
        for month in months
    }
    return json.dumps([{"resultados": [{"series": [{"serie": series}]}]}]).encode()


def _fetch_index(url: str) -> bytes:
    if "servicodados.ibge" in url:
        return fictitious_ipca()
    if "bcdata.sgs" in url:
        query = parse_qs(urlsplit(url).query)
        start, end = (_day(query[name][0]) for name in ("dataInicial", "dataFinal"))
        rows = json.loads(_unzip("selic.json.gz"))
        return json.dumps([row for row in rows if start <= _day(row["data"]) <= end]).encode()
    content = _read("focus.json")
    month = json.loads(content)["value"][0]["DataReferencia"]
    assert f"'{month}'" in unquote(url), f"projecao que nao esta no recorte: {unquote(url)}"
    return content


def _fetch_market_funds(url: str) -> bytes | None:
    if url == FUNDS_URL:
        return _read("funds.zip")
    return _read(f"quotes_{url.rsplit('_', 1)[1]}")


def _read(name: str) -> bytes | None:
    """O arquivo do recorte; sem ele, o mes ou ano ainda nao tinha sido publicado."""
    path = FOLDER / name
    return path.read_bytes() if path.exists() else None


def _unzip(name: str) -> bytes:
    return gzip.decompress((FOLDER / name).read_bytes())


def _day(text: str) -> date:
    return datetime.strptime(text, "%d/%m/%Y").date()
