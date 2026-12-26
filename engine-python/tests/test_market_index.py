import io
import os
import zipfile
from datetime import date, timedelta
from urllib.error import HTTPError, URLError

import numpy as np
import pandas as pd
import pytest

from market_risk_engine import market_index
from market_risk_engine.cvm_data import CvmSourceError
from market_risk_engine.market_index import (
    FUNDS_URL,
    MIN_FUNDS,
    MarketIndexProvider,
    MarketIndexUnavailable,
    index_levels,
    parse_funds,
    parse_quotes,
)

NOV, DEC = date(2026, 11, 1), date(2026, 12, 1)
CNPJS = [f"{i:014d}" for i in range(1, 13)]
FUNDS_HEADER = "CNPJ_Classe;Denominacao_Social;Situacao;Indicador_Desempenho;Classificacao_Anbima\n"
QUOTES_HEADER = "TP_FUNDO_CLASSE;CNPJ_FUNDO_CLASSE;ID_SUBCLASSE;DT_COMPTC;VL_QUOTA;NR_COTST\n"


def _zip(name, text):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, text.encode("latin-1"))
    return buffer.getvalue()


def _fund(cnpj, status="Em Funcionamento Normal", index="Ibovespa", kind="Ações Indexados"):
    return f'{cnpj};FUNDO "IBOV;{status};{index};{kind}\n'


def _funds(*extra):
    return _zip("registro_classe.csv", FUNDS_HEADER + "".join([*map(_fund, CNPJS), *extra]))


def _quote(cnpj, day, value, subclass=""):
    written = f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"
    return f"CLASSES - FIF;{written};{subclass};{day};{value};10\n"


def _quotes(month, rows):
    return _zip(f"inf_diario_fi_{month:%Y%m}.csv", QUOTES_HEADER + "".join(rows))


def _month(month, days=(1, 2, 3), funds=CNPJS):
    rows = [_quote(c, month.replace(day=d), 100 + d) for c in funds for d in days]
    return _quotes(month, rows)


def test_only_working_funds_that_copy_the_index_are_chosen():
    content = _funds(
        _fund("90000000000001", status="Cancelado"),
        _fund("90000000000002", index="IBrX"),
        _fund("90000000000003", kind="Ações Livre"),
        # sem os zeros da esquerda, como no arquivo da CVM
        _fund("13", kind="Previdência Ações Indexados"),
    )
    assert parse_funds(content) == [*CNPJS, "00000000000013"]


def test_too_few_funds_are_an_error():
    text = FUNDS_HEADER + "".join(map(_fund, CNPJS[: MIN_FUNDS - 1]))
    with pytest.raises(CvmSourceError, match="so 9 fundos"):
        parse_funds(_zip("registro_classe.csv", text))


def test_quotes_keep_only_the_chosen_funds_and_split_subclasses():
    rows = [
        _quote(CNPJS[0], "2026-11-03", 1.5, "A"),
        _quote(CNPJS[0], "2026-11-03", 2.5, "B"),
        _quote(CNPJS[1], "2026-11-03", 0),
        _quote("99999999999999", "2026-11-03", 7),
    ]
    table = parse_quotes(_quotes(NOV, rows), NOV, set(CNPJS))
    assert table["fund"].tolist() == [CNPJS[0] + "/A", CNPJS[0] + "/B"]
    assert table["quote"].tolist() == [1.5, 2.5]


@pytest.mark.parametrize("content", [b"nao e zip", _zip("outro.csv", ""), _quotes(NOV, [])])
def test_unexpected_files_are_reported(content):
    with pytest.raises(CvmSourceError, match="11/2026"):
        parse_quotes(content, NOV, set(CNPJS))


def _table(changes, days=None):
    """Cotas a partir das variacoes: uma linha por dia, uma coluna por fundo."""
    levels = 100 * np.cumprod(1 + np.vstack([np.zeros(changes.shape[1]), changes]), axis=0)
    days = days or [date(2026, 11, 2) + timedelta(days=i) for i in range(len(levels))]
    frame = pd.DataFrame(levels, index=days, columns=CNPJS[: changes.shape[1]])
    return frame.rename_axis("day").reset_index().melt("day", var_name="fund", value_name="quote")


def test_level_follows_the_median_change_and_ignores_an_outlier():
    changes = np.tile([[0.01], [-0.02]], (1, 12))
    changes[:, 0] = 0.5
    levels = index_levels(_table(changes))
    assert levels.tolist() == pytest.approx([1, 1.01, 1.01 * 0.98])


def test_a_day_with_few_funds_does_not_break_the_others():
    quotes = _table(np.tile([[0.01], [0.02], [0.03]], (1, 12)))
    third = sorted(set(quotes["day"]))[2]
    quotes = quotes[(quotes["day"] != third) | quotes["fund"].isin(CNPJS[:3])]
    levels = index_levels(quotes)
    assert len(levels) == 3
    assert levels.iloc[-1] == pytest.approx(1.01 * 1.02 * 1.03)


def test_levels_restart_when_no_fund_links_two_days():
    quotes = _table(np.tile([[0.01], [0.02]], (1, 12)))
    days = sorted(set(quotes["day"]))
    quotes.loc[quotes["day"] == days[0], "fund"] += "/antigo"
    levels = index_levels(quotes)
    assert [d.date() for d in levels.index] == days[1:]
    assert levels.tolist() == pytest.approx([1, 1.02])


class Site:
    def __init__(self, months=(NOV, DEC)):
        self.months, self.asked, self.down = set(months), [], False

    def __call__(self, url):
        self.asked.append(url.rsplit("/", 1)[1].removesuffix(".zip")[-6:])
        if self.down:
            raise CvmSourceError("fora do ar")
        if url == FUNDS_URL:
            return _funds()
        month = date(int(url[-10:-6]), int(url[-6:-4]), 1)
        return _month(month) if month in self.months else None


def _age(path, days):
    stamp = path.stat().st_mtime - days * 24 * 3600
    os.utime(path, (stamp, stamp))


def test_levels_join_the_months_already_stored(tmp_path):
    site = Site()
    provider = MarketIndexProvider(tmp_path, site, pause=0)
    with pytest.raises(MarketIndexUnavailable, match="alguns minutos"):
        provider.get_levels(NOV, date(2026, 12, 3))
    assert site.asked == []

    provider.refresh(NOV, date(2026, 12, 3))
    levels = provider.get_levels(date(2026, 11, 2), date(2026, 12, 2))
    assert [f"{d:%d/%m}" for d in levels.index] == ["02/11", "03/11", "01/12", "02/12"]
    assert levels.iloc[-1] / levels.iloc[0] == pytest.approx(1)
    # o mes mais novo primeiro, e a lista de fundos uma vez so
    assert site.asked == ["classe", "202612", "202611"]


def test_recent_months_are_refreshed_and_old_ones_are_kept(tmp_path):
    site = Site([NOV, date(2026, 1, 1)])
    provider = MarketIndexProvider(tmp_path, site, pause=0)
    old = date(2026, 1, 1)
    for month in (old, NOV):
        provider.refresh(month, month)
    site.asked.clear()
    for month in (old, NOV):
        path = tmp_path / f"index_quotes_{month:%Y%m}.csv"
        final = pd.Timestamp("2026-04-01" if month == old else "2026-12-10").timestamp()
        os.utime(path, (final, final))
        provider.refresh(month, month)
    assert site.asked == ["202611"]


def test_a_month_not_published_yet_is_tolerated(tmp_path):
    site = Site([NOV])
    provider = MarketIndexProvider(tmp_path, site, pause=0)
    provider.refresh(NOV, DEC)
    provider.refresh(NOV, DEC)
    assert site.asked == ["classe", "202612", "202611"]
    assert len(provider.get_levels(NOV, DEC)) == 3


def test_stored_data_survives_a_source_failure(tmp_path):
    site = Site()
    provider = MarketIndexProvider(tmp_path, site, pause=0)
    provider.refresh(NOV, DEC)
    _age(tmp_path / "index_quotes_202612.csv", 2)
    _age(tmp_path / "index_funds.csv", 40)
    site.down = True
    provider.refresh(DEC, DEC)
    assert len(provider.get_levels(NOV, date(2026, 12, 3))) == 6


def test_downloads_wait_the_interval_the_site_asks_for(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(market_index.time, "sleep", waits.append)
    MarketIndexProvider(tmp_path, Site()).refresh(NOV, DEC)
    assert waits == [pytest.approx(10, abs=0.5)] * 2


@pytest.mark.parametrize(
    "failure", [HTTPError("u", 500, "erro", None, None), URLError("sem rede"), TimeoutError()]
)
def test_download_failures_are_reported(monkeypatch, failure):
    def urlopen(url, timeout):
        raise failure

    monkeypatch.setattr(market_index, "urlopen", urlopen)
    with pytest.raises(CvmSourceError, match="falha ao baixar"):
        market_index._download("https://exemplo/a.zip")


def test_download_returns_the_file_or_nothing_when_it_is_not_published(monkeypatch):
    monkeypatch.setattr(market_index, "urlopen", lambda url, timeout: io.BytesIO(url.encode()))
    assert market_index._download("https://exemplo/a.zip").startswith(b"https://exemplo/")

    def urlopen(url, timeout):
        raise HTTPError(url, 404, "nao existe", None, None)

    monkeypatch.setattr(market_index, "urlopen", urlopen)
    assert market_index._download("https://exemplo/a.zip") is None


@pytest.mark.parametrize("content", [b"nao e zip", _zip("outro.csv", "")])
def test_an_unexpected_fund_register_is_reported(content):
    with pytest.raises(CvmSourceError, match="cadastro inesperado"):
        parse_funds(content)


def test_a_missing_fund_register_is_reported(tmp_path):
    with pytest.raises(CvmSourceError, match="cadastro de fundos da CVM nao encontrado"):
        MarketIndexProvider(tmp_path, lambda url: None, pause=0).refresh(NOV, DEC)
