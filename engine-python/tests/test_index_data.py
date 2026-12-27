import io
import json
from datetime import date, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import unquote

import pytest

from market_risk_engine.business_days import business_days
from market_risk_engine.index_data import (
    IndexProvider,
    IndexSourceError,
    StuckAnswerError,
    download,
)

INDEX = {"200006": 1000.0, "202610": 4000.0, "202611": 4040.0}


class FakeSources:
    """Respostas no formato do IBGE, do SGS e do Focus, com valores ficticios."""

    def __init__(self, index=INDEX, focus=0.70, selic=0.05, selic_until=date(2026, 12, 24)):
        self.index, self.focus, self.selic, self.selic_until = index, focus, selic, selic_until
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        if "ibge" in url:
            serie = {month: str(value) for month, value in self.index.items()}
            body = [{"resultados": [{"series": [{"serie": serie}]}]}]
        elif "olinda" in url:
            body = {"value": [] if self.focus is None else [{"Mediana": self.focus}]}
        else:
            body = self._selic_rows(url)
        return json.dumps(body).encode()

    def _selic_rows(self, url):
        start, end = (
            date(int(p[6:10]), int(p[3:5]), int(p[:2]))
            for p in (url.split("dataInicial=")[1], url.split("dataFinal=")[1])
        )
        assert (end - start).days < 3653  # limite de 10 anos da API
        rows = []
        while start <= min(end, self.selic_until):
            if business_days(start, start + timedelta(days=1), as_of=date(2026, 12, 24)):
                rows.append({"data": f"{start:%d/%m/%Y}", "valor": str(self.selic)})
            start += timedelta(days=1)
        return rows


def test_ntnb_vna_on_the_15th_uses_last_month_index(tmp_path):
    sources = FakeSources()
    assert IndexProvider(tmp_path, sources).ntnb_vna(date(2026, 12, 15)) == pytest.approx(4040)
    assert len(sources.urls) == 1


def test_ntnb_vna_projects_unpublished_month_with_focus(tmp_path):
    sources = FakeSources()
    vna = IndexProvider(tmp_path, sources).ntnb_vna(date(2026, 12, 23))
    # 6 dias uteis corridos de 21 entre 15/12 e 15/01
    assert vna == pytest.approx(4040 * 1.007 ** (6 / 21))
    query = unquote(sources.urls[-1])
    assert "DataReferencia eq '12/2026'" in query
    assert "Data le '2026-12-23'" in query


def test_ntnb_vna_uses_published_month_and_cache(tmp_path):
    sources = FakeSources()
    provider = IndexProvider(tmp_path, sources)
    # 10/12: ultimo dia 15 foi em novembro; o IPCA de novembro ja saiu
    elapsed = business_days(date(2026, 11, 15), date(2026, 12, 10))
    total = business_days(date(2026, 11, 15), date(2026, 12, 15))
    expected = 4000 * 1.01 ** (elapsed / total)
    assert provider.ntnb_vna(date(2026, 12, 10)) == pytest.approx(expected)
    assert provider.ntnb_vna(date(2026, 12, 10)) == pytest.approx(expected)
    assert len(sources.urls) == 1


def test_missing_ipca_or_projection_is_reported(tmp_path):
    with pytest.raises(IndexSourceError, match="202612 ainda nao publicado"):
        IndexProvider(tmp_path, FakeSources()).ntnb_vna(date(2027, 1, 15))
    with pytest.raises(IndexSourceError, match="Focus"):
        IndexProvider(tmp_path, FakeSources(focus=None)).ntnb_vna(date(2026, 12, 23))


def test_lft_vna_compounds_selic_before_ref_date(tmp_path):
    provider = IndexProvider(tmp_path, FakeSources())
    assert provider.lft_vna(date(2000, 7, 5)) == pytest.approx(1000 * 1.0005**2)


def test_selic_levels_start_at_one_and_skip_days_without_a_rate(tmp_path):
    provider = IndexProvider(tmp_path, FakeSources())
    # de sexta a segunda rende so a taxa de sexta
    days = [date(2026, 12, 17), date(2026, 12, 18), date(2026, 12, 21), date(2026, 12, 23)]
    levels = provider.selic_levels(days)
    assert levels == pytest.approx([1.0005**n for n in (0, 1, 2, 4)])
    ratio = provider.lft_vna(days[-1]) / provider.lft_vna(days[0])
    assert levels[-1] == pytest.approx(ratio)


def test_selic_cache_only_fetches_new_days(tmp_path):
    sources = FakeSources()
    provider = IndexProvider(tmp_path, sources)
    first = provider.lft_vna(date(2026, 12, 23))
    calls = len(sources.urls)
    assert IndexProvider(tmp_path, sources).lft_vna(date(2026, 12, 23)) == first
    assert len(sources.urls) == calls
    assert provider.lft_vna(date(2026, 12, 24)) == pytest.approx(first * 1.0005)
    assert len(sources.urls) == calls + 1
    assert "dataInicial=23/12/2026" in sources.urls[-1]


def test_incomplete_selic_is_rejected(tmp_path):
    sources = FakeSources(selic_until=date(2026, 12, 22))
    provider = IndexProvider(tmp_path, sources)
    with pytest.raises(IndexSourceError, match="Selic incompleta"):
        provider.lft_vna(date(2026, 12, 24))
    # quando a taxa sai, a mesma consulta passa a funcionar
    sources.selic_until = date(2026, 12, 23)
    assert provider.lft_vna(date(2026, 12, 24)) > 1000


def test_lft_vna_before_start_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="depois de"):
        IndexProvider(tmp_path, FakeSources()).lft_vna(date(2000, 7, 3))


@pytest.mark.parametrize("content", [b"<html>", b"[]", b'{"erro": 1}', b"null"])
def test_unexpected_response_is_rejected_and_not_cached(tmp_path, content):
    provider = IndexProvider(tmp_path, lambda url: content)
    with pytest.raises(IndexSourceError):
        provider.ntnb_vna(date(2026, 12, 15))
    with pytest.raises(IndexSourceError):
        provider.lft_vna(date(2026, 12, 23))
    assert not (tmp_path / "ipca.json").exists()


def _http_error(code):
    return HTTPError("https://x", code, "erro", None, io.BytesIO())


@pytest.mark.parametrize("error", [URLError("sem rede"), TimeoutError("lento"), _http_error(500)])
def test_network_failure_is_reported(tmp_path, monkeypatch, error):
    def fail(url, timeout):
        raise error

    monkeypatch.setattr("market_risk_engine.index_data.urlopen", fail)
    with pytest.raises(IndexSourceError, match="falha ao baixar"):
        IndexProvider(tmp_path).lft_vna(date(2026, 12, 23))


def test_sgs_404_means_rate_not_published(tmp_path, monkeypatch):
    def not_found(url, timeout):
        raise _http_error(404)

    monkeypatch.setattr("market_risk_engine.index_data.urlopen", not_found)
    with pytest.raises(IndexSourceError, match="Selic incompleta"):
        IndexProvider(tmp_path).lft_vna(date(2026, 12, 23))
    with pytest.raises(IndexSourceError, match="falha ao baixar"):
        IndexProvider(tmp_path).ntnb_vna(date(2026, 12, 15))


def test_selic_survives_an_answer_stuck_at_the_source(tmp_path, monkeypatch):
    def not_modified(url, timeout):
        raise HTTPError(url, 304, "Not Modified", None, None)

    monkeypatch.setattr("market_risk_engine.index_data.urlopen", not_modified)
    with pytest.raises(StuckAnswerError):
        download("https://api.bcb.gov.br/dados/serie/bcdata.sgs.11/dados")

    sources, day = FakeSources(), date(2026, 12, 23)
    expected = IndexProvider(tmp_path / "a", sources).lft_vna(day)

    def answer(url):
        if "dataInicial=03/07/2000" in url or "dataInicial=02/07/2000" in url:
            raise StuckAnswerError("304")
        return sources(url)

    assert IndexProvider(tmp_path / "b", answer).lft_vna(day) == expected
