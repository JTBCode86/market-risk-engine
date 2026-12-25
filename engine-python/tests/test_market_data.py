from datetime import date

import numpy as np
import pandas as pd
import pytest

from market_risk_engine.market_data import (
    CachedPriceProvider,
    CsvPriceProvider,
    YahooPriceProvider,
)
from market_risk_engine.returns import clean_prices, compute_returns


def _prices(n=40):
    idx = pd.bdate_range("2026-01-01", periods=n)
    return pd.DataFrame({"AAA": np.linspace(10, 20, n), "BBB": np.linspace(5, 6, n)}, index=idx)


def test_log_and_simple_returns():
    p = pd.DataFrame({"A": [100.0, 110.0, 99.0]}, index=pd.bdate_range("2026-01-01", periods=3))
    assert compute_returns(p, "simple")["A"].tolist() == pytest.approx([0.1, -0.1])
    assert compute_returns(p, "log")["A"].iloc[0] == pytest.approx(np.log(1.1))
    with pytest.raises(ValueError):
        compute_returns(p, "x")


def test_clean_fills_short_gaps_and_keeps_long_ones_as_nan():
    p = _prices()
    p.iloc[5, 0] = np.nan
    p.iloc[10:15, 1] = np.nan
    cleaned = clean_prices(p, max_gap=3)
    assert cleaned.loc[p.index[5], "AAA"] == p.iloc[4, 0]
    assert cleaned["BBB"].iloc[10:15].isna().all()
    assert cleaned.drop(index=p.index[10:15]).notna().all().all()


@pytest.mark.parametrize("method", ["log", "simple"])
def test_long_gap_does_not_accumulate_into_next_return(method):
    idx = pd.bdate_range("2026-01-01", periods=40)
    growth = 1.01 ** np.arange(40)
    p = pd.DataFrame({"AAA": 10 * growth, "BBB": 5 * growth}, index=idx)
    p.iloc[10:15, 1] = np.nan
    rets = compute_returns(clean_prices(p, max_gap=3), method)
    daily = np.log(1.01) if method == "log" else 0.01
    np.testing.assert_allclose(rets.to_numpy(), daily)
    assert rets.index.equals(idx[1:10].append(idx[16:]))


def test_clean_gap_limit_is_inclusive():
    p = _prices()
    p.iloc[5:8, 0] = np.nan
    p.iloc[20:24, 0] = np.nan
    cleaned = clean_prices(p, max_gap=3)["AAA"]
    assert (cleaned.iloc[5:8] == p.iloc[4, 0]).all()
    assert cleaned.iloc[20:24].isna().all()


def test_clean_min_obs_ignores_dates_in_long_gaps():
    p = _prices(32)
    p.iloc[10:15, 1] = np.nan
    with pytest.raises(ValueError, match="27 observacoes"):
        clean_prices(p, min_obs=30)


def test_clean_rejects_nonpositive_and_short_history():
    p = _prices()
    p.iloc[3, 0] = -1
    assert (clean_prices(p).loc[p.index[3], "AAA"]) == p.iloc[2, 0]
    with pytest.raises(ValueError):
        clean_prices(_prices(10), min_obs=30)


def test_csv_and_cached_provider(tmp_path):
    csv = tmp_path / "px.csv"
    _prices().rename_axis("date").to_csv(csv)
    prov = CsvPriceProvider(csv)
    out = prov.get_prices(["AAA"], date(2026, 1, 1), date(2026, 3, 1))
    assert list(out.columns) == ["AAA"]
    with pytest.raises(KeyError):
        prov.get_prices(["ZZZ"], date(2026, 1, 1), date(2026, 3, 1))

    calls = []

    class Counting:
        def get_prices(self, tickers, start, end):
            calls.append(1)
            return prov.get_prices(tickers, start, end)

    cached = CachedPriceProvider(Counting(), tmp_path / "cache")
    a = cached.get_prices(["AAA", "BBB"], date(2026, 1, 1), date(2026, 3, 1))
    b = cached.get_prices(["AAA", "BBB"], date(2026, 1, 1), date(2026, 3, 1))
    assert len(calls) == 1
    pd.testing.assert_frame_equal(a, b, check_freq=False, check_names=False)


def test_yahoo_and_csv_include_end_date(monkeypatch, tmp_path):
    full = _prices()
    start, end = full.index[2].date(), full.index[10].date()

    def fake_download(symbols, start, end, **kwargs):
        # yfinance trata `end` como exclusivo
        px = full[(full.index >= pd.Timestamp(start)) & (full.index < pd.Timestamp(end))]
        px = px.rename(columns=lambda c: c + ".SA")[symbols]
        return pd.concat({"Close": px}, axis=1)

    monkeypatch.setattr("yfinance.download", fake_download)
    csv = tmp_path / "px.csv"
    full.rename_axis("date").to_csv(csv)

    yahoo = YahooPriceProvider().get_prices(["AAA", "BBB"], start, end)
    from_csv = CsvPriceProvider(csv).get_prices(["AAA", "BBB"], start, end)
    assert yahoo.index[-1] == pd.Timestamp(end)
    pd.testing.assert_frame_equal(yahoo, from_csv, check_freq=False, check_names=False)


def test_cache_ignores_files_from_exclusive_end_version(tmp_path):
    start, end = date(2026, 1, 1), date(2026, 1, 5)
    old = tmp_path / f"AAA_{start}_{end}.csv"
    old.write_text("date,AAA\n2026-01-02,1.0\n")

    class Inner:
        def get_prices(self, tickers, start, end):
            return _prices().loc[pd.Timestamp(start) : pd.Timestamp(end), tickers]

    out = CachedPriceProvider(Inner(), tmp_path).get_prices(["AAA"], start, end)
    assert out.index[-1] == pd.Timestamp(end)
