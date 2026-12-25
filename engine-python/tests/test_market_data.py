from datetime import date

import numpy as np
import pandas as pd
import pytest

from market_risk_engine.market_data import CachedPriceProvider, CsvPriceProvider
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


def test_clean_fills_short_gaps_and_drops_long_ones():
    p = _prices()
    p.iloc[5, 0] = np.nan
    p.iloc[10:15, 1] = np.nan
    cleaned = clean_prices(p, max_gap=3)
    assert cleaned.loc[p.index[5], "AAA"] == p.iloc[4, 0]
    assert p.index[14] not in cleaned.index
    assert cleaned.notna().all().all()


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
