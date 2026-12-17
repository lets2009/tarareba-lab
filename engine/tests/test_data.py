from datetime import date

import numpy as np
import pandas as pd
import pytest

from moshimo.data import DataUnavailable, PriceStore, to_jpy
from moshimo.symbols import resolve

from conftest import FakeDownloader, make_px

A = resolve("jp_stock", "7203")
FULL = make_px([float(100 + i) for i in range(60)], start="2024-01-01")
d1, d2, d3 = date(2024, 1, 1), date(2024, 1, 31), date(2024, 3, 22)


def store(tmp_path, fake):
    return PriceStore(tmp_path / "p.db", fake)


def test_second_call_hits_cache(tmp_path):
    fake = FakeDownloader({"7203.T": FULL})
    s = store(tmp_path, fake)
    a = s.get(A, d1, d2, True)
    b = s.get(A, d1, d2, True)
    assert fake.calls == 1
    pd.testing.assert_frame_equal(a, b, check_freq=False)
    assert len(a) == 23


def test_extends_range_fetches_only_missing(tmp_path):
    fake = FakeDownloader({"7203.T": FULL})
    s = store(tmp_path, fake)
    s.get(A, d1, d2, True)
    df = s.get(A, d1, d3, True)
    assert fake.calls == 2
    assert fake.ranges[-1][0] > d2
    assert len(df) == 60


def test_drops_nan_rows(tmp_path):
    bad = FULL.copy()
    bad.iloc[3, 3] = np.nan
    s = store(tmp_path, FakeDownloader({"7203.T": bad}))
    df = s.get(A, d1, d3, True)
    assert not df.isna().any().any()
    assert len(df) == 59


def test_empty_raises(tmp_path):
    s = store(tmp_path, FakeDownloader({}))
    with pytest.raises(DataUnavailable, match="銘柄が見つかりません"):
        s.get(A, d1, d2, True)


def test_network_error_uses_stale_cache(tmp_path):
    s = store(tmp_path, FakeDownloader({"7203.T": FULL}))
    s.get(A, d1, d2, True)
    s.downloader = FakeDownloader(error=ConnectionError("offline"))
    df = s.get(A, d1, d3, True)
    assert df.attrs["stale"] is True
    assert len(df) == 23


def test_network_error_no_cache(tmp_path):
    s = store(tmp_path, FakeDownloader(error=ConnectionError("offline")))
    with pytest.raises(DataUnavailable, match="通信"):
        s.get(A, d1, d2, True)


def test_adjusted_and_raw_cached_separately(tmp_path):
    fake = FakeDownloader({"7203.T": FULL})
    s = store(tmp_path, fake)
    s.get(A, d1, d2, True)
    s.get(A, d1, d2, False)
    assert fake.calls == 2


def test_to_jpy_ffill():
    px = make_px([10.0, 10.0, 10.0], start="2024-01-01")
    fx = pd.Series({px.index[0]: 150.0, px.index[2]: 160.0})
    out = to_jpy(px, fx)
    assert list(out["close"]) == [1500.0, 1500.0, 1600.0]


def test_to_jpy_leading_gap_bfill():
    px = make_px([10.0, 10.0], start="2024-01-01")
    fx = pd.Series({px.index[1]: 150.0})
    assert list(to_jpy(px, fx)["open"]) == [1500.0, 1500.0]


from moshimo.data import fix_price_anomalies  # noqa: E402


def test_fix_unadjusted_split_rescales_history():
    closes = [1000.0, 1010.0, 1005.0, 100.4, 101.0, 102.0]
    df, notes = fix_price_anomalies(make_px(closes))
    assert df["close"].iloc[0] == pytest.approx(1000.0 * 100.4 / 1005.0)
    assert df["close"].iloc[3:].tolist() == [100.4, 101.0, 102.0]
    assert len(notes) == 1 and "分割" in notes[0]


def test_fix_spike_glitch_dropped():
    closes = [400.0, 402.0, 39.5, 39.8, 405.0, 406.0]
    df, notes = fix_price_anomalies(make_px(closes))
    assert df["close"].tolist() == [400.0, 402.0, 405.0, 406.0]
    assert len(notes) == 1 and "異常" in notes[0]


def test_real_crash_not_touched():
    closes = [100.0, 101.0, 48.6, 50.0]  # -52%（1/2 から 3.7% 離れている）
    df, notes = fix_price_anomalies(make_px(closes))
    assert df["close"].tolist() == closes and notes == []


def test_normal_series_untouched():
    df, notes = fix_price_anomalies(FULL)
    pd.testing.assert_frame_equal(df, FULL)
    assert notes == []
