import io
import os
import zipfile
from datetime import date
from urllib.error import HTTPError, URLError

import pytest

from market_risk_engine import cvm_data
from market_risk_engine.cvm_data import CvmPriceProvider, CvmSourceError, parse_holdings

NOV = date(2026, 11, 1)
HEADER = "TP_FUNDO;DT_COMPTC;TP_APLIC;CD_ATIVO;QT_POS_FINAL;VL_MERC_POS_FINAL\n"


def _row(ticker, price, quantity=10, kind="Debêntures"):
    return f"FI;2026-11-30;{kind};{ticker};{quantity};{price * quantity}\n"


def _zip(rows, name="cda_fi_BLC_4_202611.csv"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, (HEADER + "".join(rows)).encode("latin-1"))
    return buffer.getvalue()


GOOD = _zip([_row("ABCD11", 1000)] * 5)


def test_price_is_the_median_and_ignores_an_outlier():
    rows = [_row("ABCD11", p) for p in (1000, 1000, 1001, 1001, 1001, 1002, 1002, 1002, 22000)]
    table = parse_holdings(_zip(rows), NOV)
    assert table.to_dict("records") == [
        {"ticker": "ABCD11", "ref_date": "2026-11-30", "price": 1001.0, "funds": 9}
    ]


def test_unreliable_or_unrelated_rows_are_left_out():
    rows = [_row("ABCD11", 1000)] * 5
    rows += [_row("POUC11", 1000)] * 4
    rows += [_row("DIVE11", p) for p in (900, 950, 1000, 1050, 1100)]
    rows += [_row("ACAO3", 10, kind="Ações")] * 5
    rows += [_row("ZERO11", 1000, quantity=0)] * 5
    rows += [_row("", 1000)] * 5
    assert list(parse_holdings(_zip(rows), NOV)["ticker"]) == ["ABCD11"]


@pytest.mark.parametrize(
    "content",
    [b"nao e zip", _zip([], name="outro.csv"), _zip([_row("ACAO3", 10, kind="Ações")])],
)
def test_unexpected_files_are_reported(content):
    with pytest.raises(CvmSourceError, match="11/2026"):
        parse_holdings(content, NOV)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 23), [date(2026, 11, 1)]),
        (date(2026, 11, 30), [date(2026, 11, 1)]),
        (date(2026, 11, 29), [date(2026, 10, 1)]),
        (date(2026, 12, 31), [date(2026, 12, 1)]),
    ],
)
def test_never_uses_a_month_that_has_not_ended(tmp_path, day, expected):
    asked = []

    def fetch(month):
        asked.append(month)
        return _zip([_row("ABCD11", 1000)] * 5, name=f"cda_fi_BLC_4_{month:%Y%m}.csv")

    CvmPriceProvider(tmp_path, fetch).get_prices(day)
    assert asked == expected


def test_goes_back_when_the_month_is_not_published(tmp_path):
    provider = CvmPriceProvider(tmp_path, lambda m: GOOD if m == NOV else None)
    price = provider.get_prices(date(2027, 1, 31))["ABCD11"]
    assert (price.ref_date, price.price, price.funds) == (date(2026, 11, 30), 1000, 5)
    with pytest.raises(CvmSourceError, match="3 meses"):
        provider.get_prices(date(2027, 2, 28))


def test_cache_is_reused_refreshed_and_survives_failures(tmp_path):
    calls = []

    def fetch(month):
        calls.append(month)
        if len(calls) == 3:
            raise CvmSourceError("fora do ar")
        return GOOD

    provider, day = CvmPriceProvider(tmp_path, fetch), date(2026, 12, 23)
    first = provider.get_prices(day)
    assert provider.get_prices(day) == first
    assert len(calls) == 1
    (cached,) = tmp_path.glob("*.csv")
    for expected_calls in (2, 3):
        os.utime(cached, (0, 0))
        assert provider.get_prices(day) == first
        assert len(calls) == expected_calls


def test_failure_without_cache_is_raised(tmp_path):
    def fetch(month):
        raise CvmSourceError("fora do ar")

    with pytest.raises(CvmSourceError, match="fora do ar"):
        CvmPriceProvider(tmp_path, fetch).get_prices(date(2026, 12, 23))


@pytest.mark.parametrize(
    "failure", [HTTPError("u", 500, "erro", None, None), URLError("sem rede"), TimeoutError()]
)
def test_download_failures_are_reported(monkeypatch, failure):
    def urlopen(url, timeout):
        raise failure

    monkeypatch.setattr(cvm_data, "urlopen", urlopen)
    with pytest.raises(CvmSourceError, match="falha ao baixar"):
        cvm_data._download(NOV)


def test_download_returns_the_file_or_nothing_when_it_is_not_published(monkeypatch):
    monkeypatch.setattr(cvm_data, "urlopen", lambda url, timeout: io.BytesIO(url.encode()))
    assert cvm_data._download(NOV).startswith(b"https://dados.cvm.gov.br/")

    def urlopen(url, timeout):
        raise HTTPError(url, 404, "nao existe", None, None)

    monkeypatch.setattr(cvm_data, "urlopen", urlopen)
    assert cvm_data._download(NOV) is None
