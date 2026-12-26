import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from test_cvm_data import GOOD
from test_index_data import FakeSources
from test_indicators import FakeIndicators
from test_market_index import Site
from test_treasury_curves import QUOTES, WED, Fetch

from market_risk_engine import api, cache, preload
from market_risk_engine.curve_data import CurveSourceError
from market_risk_engine.cvm_data import CvmPriceProvider
from market_risk_engine.index_data import IndexProvider, IndexSourceError
from market_risk_engine.indicators import IndicatorProvider
from market_risk_engine.market_index import MarketIndexProvider, _months
from market_risk_engine.treasury_curves import TreasuryCurveProvider

DAY = date(2026, 12, 23)


class Source:
    def __init__(self, seconds=0.0):
        self.calls, self.seconds, self.error = 0, seconds, None

    def __call__(self):
        self.calls += 1
        time.sleep(self.seconds)
        if self.error:
            raise self.error
        return "novo"


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cache.time, "monotonic", lambda: now[0])
    return now


def _update(path, source):
    cache.update(path, lambda: cache.is_fresh(path, 3600), path.exists, source)


def test_simultaneous_requests_share_one_download(tmp_path):
    path, source = tmp_path / "x.csv", Source(0.2)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: _update(path, source), range(8)))
    assert source.calls == 1
    assert path.read_text() == "novo"
    assert [p.name for p in tmp_path.iterdir()] == ["x.csv"]


def test_different_files_do_not_wait_for_each_other(tmp_path):
    started = threading.Barrier(2, timeout=5)

    def download():
        started.wait()  # so passa se os dois downloads estiverem abertos juntos
        return "novo"

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda name: _update(tmp_path / name, download), ["a", "b"]))


def test_failure_keeps_old_data_and_waits_before_trying_again(tmp_path, clock):
    path, source = tmp_path / "x.csv", Source()
    path.write_text("antigo")
    os.utime(path, (0, 0))
    source.error = CurveSourceError("fora do ar")
    _update(path, source)
    _update(path, source)
    assert (path.read_text(), source.calls) == ("antigo", 1)
    clock[0] += cache.RETRY_WITH_CACHE
    source.error = None
    _update(path, source)
    assert (path.read_text(), source.calls) == ("novo", 2)


def test_failure_without_data_is_raised_and_soon_retried(tmp_path, clock):
    path, source = tmp_path / "x.csv", Source()
    source.error = CurveSourceError("fora do ar")
    for _ in range(2):
        with pytest.raises(CurveSourceError, match="fora do ar"):
            _update(path, source)
    assert source.calls == 1
    clock[0] += cache.RETRY_WITHOUT_CACHE
    source.error = None
    _update(path, source)
    assert path.read_text() == "novo"


def test_treasury_file_is_not_downloaded_again_on_weekends_and_holidays(tmp_path):
    fetch = Fetch({date(2026, 12, 24): QUOTES})
    provider = TreasuryCurveProvider(tmp_path, fetch)
    provider.get_curves(date(2026, 12, 24))
    (cached,) = tmp_path.iterdir()
    os.utime(cached, (0, 0))
    # 25/12 e feriado; 26 e 27, fim de semana
    provider.get_curves(date(2026, 12, 27))
    assert fetch.calls == 1
    provider.get_curves(date(2026, 12, 28))
    assert fetch.calls == 2


def test_unpublished_ipca_is_not_requested_on_every_calculation(tmp_path):
    sources = FakeSources()
    provider = IndexProvider(tmp_path, sources)
    first = provider.ntnb_vna(DAY)
    assert provider.ntnb_vna(DAY) == first
    assert len(sources.urls) == 2  # IBGE e Focus, uma vez cada
    for path in tmp_path.iterdir():
        os.utime(path, (0, 0))
    sources.focus = 0.90
    assert provider.ntnb_vna(DAY) > first
    assert len(sources.urls) == 4


def test_ipca_and_focus_survive_a_failure_but_only_for_known_days(tmp_path):
    sources = FakeSources()
    first = IndexProvider(tmp_path, sources).ntnb_vna(DAY)
    for path in tmp_path.iterdir():
        os.utime(path, (0, 0))

    def offline(url):
        raise IndexSourceError("fora do ar")

    provider = IndexProvider(tmp_path, offline)
    assert provider.ntnb_vna(DAY) == first
    with pytest.raises(IndexSourceError):
        provider.ntnb_vna(date(2026, 12, 24))


def test_cvm_remembers_that_a_month_is_not_published(tmp_path, clock):
    months = []

    def fetch(month):
        months.append(month.month)
        return GOOD if month.month == 11 else None

    provider, day = CvmPriceProvider(tmp_path, fetch), date(2026, 12, 31)
    first = provider.get_prices(day)
    assert provider.get_prices(day) == first
    assert months == [12, 11]
    # horas depois, procura de novo o mes que faltava
    os.utime(next(tmp_path.glob("*.missing")), (0, 0))
    clock[0] += cache.RETRY_WITHOUT_CACHE
    assert provider.get_prices(day) == first
    assert months == [12, 11, 12]


def test_preload_fills_every_cache_and_later_requests_download_nothing(tmp_path):
    fetch, sources, months = Fetch({WED: QUOTES}), FakeSources(), []
    indicators = FakeIndicators()
    site = Site(_months(DAY - timedelta(days=365), DAY))

    def cvm(month):
        months.append(month)
        return GOOD

    providers = (
        TreasuryCurveProvider(tmp_path, fetch),
        IndexProvider(tmp_path, sources),
        CvmPriceProvider(tmp_path, cvm),
        IndicatorProvider(tmp_path, indicators),
        MarketIndexProvider(tmp_path, site, pause=0),
    )
    preload.preload(*providers, DAY)
    before = (fetch.calls, len(sources.urls), len(months), len(indicators.urls), len(site.asked))
    assert min(before) > 0
    assert len(site.asked) == 14
    preload.preload(*providers, DAY)
    providers[1].ntnb_vna(WED)
    providers[1].lft_vna(WED)
    after = (fetch.calls, len(sources.urls), len(months), len(indicators.urls), len(site.asked))
    assert after == before


def test_preload_continues_after_a_failure(tmp_path, caplog):
    fetch, sources = Fetch({WED: QUOTES}), FakeSources()
    fetch.content = CurveSourceError("Tesouro fora do ar")
    preload.preload(
        TreasuryCurveProvider(tmp_path, fetch),
        IndexProvider(tmp_path, sources),
        CvmPriceProvider(tmp_path, lambda month: GOOD),
        IndicatorProvider(tmp_path, FakeIndicators()),
        MarketIndexProvider(tmp_path, Site([DAY.replace(day=1)]), pause=0),
        DAY,
    )
    assert "Tesouro fora do ar" in caplog.text
    assert (tmp_path / "ipca.json").exists() and (tmp_path / "selic.json").exists()


@pytest.mark.parametrize(("setting", "expected"), [("1", True), ("", False)])
def test_service_only_preloads_when_enabled(monkeypatch, tmp_path, setting, expected):
    called = threading.Event()
    monkeypatch.setattr(preload, "preload", lambda *args: called.set())
    monkeypatch.setenv("MRE_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("MRE_PRELOAD", setting)
    with TestClient(api.app) as client:
        assert client.get("/health").status_code == 200
        assert called.wait(5 if expected else 0.3) is expected
