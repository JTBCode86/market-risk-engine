import io
import zipfile
from datetime import date
from urllib.error import URLError

import pytest

from market_risk_engine.curve_data import (
    B3CurveProvider,
    CurveSourceError,
    parse_taxaswap,
)

WEDNESDAY = date(2026, 12, 23)

# Taxas ficticias (em %), no formato do arquivo da B3
POINTS = [
    ("010", "LTN", 252, 13.1),
    ("010", "LTN", 504, 13.3),
    ("PRE", "DIxPRE", 1, 13.0),
    ("PRE", "DIxPRE", 252, 13.2),
    ("PRE", "DIxPRE", 2520, 13.6543217),
    ("TPR", "LTN", 1, 13.0),
    ("TPR", "LTN", 504, 13.3),
    ("TPR", "LTN", 2520, 13.3),
    ("DPL", "CUPOM LIMPO", 1, -0.5),
    ("DPL", "CUPOM LIMPO", 2520, 7.25),
    ("DOL", "DIxDOL", 252, 6.0),
]


def _text(day=WEDNESDAY, points=POINTS):
    lines = []
    for i, (code, name, du, rate) in enumerate(points, start=1):
        dc = du * 365 // 252
        value = round(abs(rate) * 1e7)
        sign = "-" if rate < 0 else "+"
        lines.append(
            f"{i:06d}00101{day:%Y%m%d}T1{code:<5}{name:<15}{dc:05d}{du:05d}{sign}{value:014d}F{dc:05d}"
        )
    return "\r\n".join(lines) + "\r\n"


def _zip(**files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, content in files.items():
            z.writestr(name.replace("__", "."), content)
    return buffer.getvalue()


def _b3_file(text):
    return _zip(TS__ex_=_zip(TaxaSwap__txt=text))


class FakeB3:
    """Entrega arquivos por data; data sem arquivo volta como zip vazio, igual a B3."""

    def __init__(self, *days):
        self.files = {d: _b3_file(_text(d)) for d in days}
        self.requested = []

    def __call__(self, day):
        self.requested.append(day)
        return self.files.get(day, _zip())


def test_parses_the_three_curves():
    curves = parse_taxaswap(_text())
    assert curves.ref_date == WEDNESDAY
    assert curves.di.rate(252) == pytest.approx(0.132)
    assert curves.di.rate(2520) == pytest.approx(0.136543217)
    assert curves.ipca.rate(1) == pytest.approx(-0.005)
    assert curves.ipca.rate(2520) == pytest.approx(0.0725)


def test_pre_curve_stops_at_last_ltn():
    curves = parse_taxaswap(_text())
    assert curves.pre.rate(504) == pytest.approx(0.133)
    assert curves.pre.max_business_days == 504
    assert curves.di.max_business_days == 2520


@pytest.mark.parametrize(
    "text",
    [
        "",
        "<html>manutencao</html>",
        _text().replace("+00000132000000", "+0000013200000X"),
        _text(points=[p for p in POINTS if p[0] != "DPL"]),
        _text(points=[p for p in POINTS if p[0] != "010"]),
        _text() + _text(date(2026, 12, 22)),
        _text().replace("20261223", "20261399"),
    ],
    ids=["vazio", "html", "taxa", "sem-ipca", "sem-ltn", "datas", "data-invalida"],
)
def test_unexpected_format_is_rejected(text):
    with pytest.raises(CurveSourceError):
        parse_taxaswap(text)


def test_uses_last_trading_day_and_skips_weekends(tmp_path):
    b3 = FakeB3(WEDNESDAY)
    # domingo 27: pula o fim de semana e os dias 25 e 24, sem arquivo
    curves = B3CurveProvider(tmp_path, b3).get_curves(date(2026, 12, 27))
    assert curves.ref_date == WEDNESDAY
    assert b3.requested == [date(2026, 12, 25), date(2026, 12, 24), WEDNESDAY]


def test_cache_avoids_new_download_and_keeps_values(tmp_path):
    b3 = FakeB3(WEDNESDAY)
    first = B3CurveProvider(tmp_path, b3).get_curves(WEDNESDAY)
    second = B3CurveProvider(tmp_path, b3).get_curves(WEDNESDAY)
    assert b3.requested == [WEDNESDAY]
    assert first == second
    assert [p.name for p in tmp_path.iterdir()] == ["b3_curves_2026-12-23.csv"]


def test_gives_up_after_lookback(tmp_path):
    with pytest.raises(CurveSourceError, match="sem curvas"):
        B3CurveProvider(tmp_path, FakeB3()).get_curves(WEDNESDAY)
    assert list(tmp_path.glob("*.csv")) == []


@pytest.mark.parametrize(
    "content",
    [b"<html>erro</html>", _zip(TS__ex_="nao e zip"), _zip(TS__ex_=_zip(Outro__txt="x"))],
    ids=["html", "interno", "sem-taxaswap"],
)
def test_unexpected_download_is_not_cached(tmp_path, content):
    with pytest.raises(CurveSourceError, match="arquivo inesperado"):
        B3CurveProvider(tmp_path, lambda day: content).get_curves(WEDNESDAY)
    assert list(tmp_path.iterdir()) == []


def test_rejects_file_from_another_day(tmp_path):
    other = _b3_file(_text(date(2026, 12, 22)))
    with pytest.raises(CurveSourceError, match="2026-12-22"):
        B3CurveProvider(tmp_path, lambda day: other).get_curves(WEDNESDAY)


@pytest.mark.parametrize("error", [URLError("sem rede"), TimeoutError("lento")])
def test_network_failure_is_reported(tmp_path, monkeypatch, error):
    def fail(url, timeout):
        assert "TS261223.ex_" in url
        raise error

    monkeypatch.setattr("market_risk_engine.curve_data.urlopen", fail)
    with pytest.raises(CurveSourceError, match="falha ao baixar"):
        B3CurveProvider(tmp_path).get_curves(WEDNESDAY)


def test_history_skips_days_without_trading(tmp_path):
    monday, wednesday = date(2026, 12, 21), WEDNESDAY
    b3 = FakeB3(monday, wednesday)
    provider = B3CurveProvider(tmp_path, b3, pause=0)
    history = provider.get_history(date(2026, 12, 19), date(2026, 12, 27))
    assert [c.ref_date for c in history] == [monday, wednesday]
    # nao pede fim de semana nem Natal
    assert sorted(b3.requested) == [date(2026, 12, d) for d in (21, 22, 23, 24)]


def test_history_refuses_large_downloads_unless_asked(tmp_path):
    b3 = FakeB3(*(date(2020, 6, d) for d in (1, 2, 3, 4)))
    provider = B3CurveProvider(tmp_path, b3, pause=0)
    period = date(2020, 6, 1), date(2020, 6, 5)
    with pytest.raises(CurveSourceError, match="faltam 5 dias.*python -m"):
        provider.get_history(*period, max_downloads=4)
    assert b3.requested == []
    assert len(provider.get_history(*period, max_downloads=None)) == 4
    # depois da carga nao pede mais nada, nem o dia antigo sem arquivo (5/6)
    assert len(provider.get_history(*period, max_downloads=0)) == 4
    assert len(b3.requested) == 5


def test_recent_day_without_file_is_asked_again(tmp_path):
    today = date.today()
    b3 = FakeB3()
    provider = B3CurveProvider(tmp_path, b3)
    for _ in range(2):
        with pytest.raises(CurveSourceError):
            provider.get_curves(today)
    assert b3.requested.count(max(b3.requested)) == 2
