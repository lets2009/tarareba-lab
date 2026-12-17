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


def test_extension_refetches_whole_span(tmp_path):
    fake = FakeDownloader({"7203.T": FULL})
    s = store(tmp_path, fake)
    s.get(A, d1, d2, True)
    df = s.get(A, d1, d3, True)
    assert fake.calls == 2
    assert fake.ranges[-1] == (d1, d3)  # 分割・配当の再調整に追従するため全期間を取り直す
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


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def test_refetch_replaces_old_rows_after_split(tmp_path):
    pre = make_px([100.0] * 60, start="2024-01-01")
    post = make_px([50.0] * 60, start="2024-01-01")  # 2:1 分割後、Yahoo は過去分も 50 に調整して返す
    clock = Clock()
    s = PriceStore(tmp_path / "p.db", FakeDownloader({"7203.T": pre.iloc[:23]}), now=clock)
    s.get(A, d1, d2, True)
    s.downloader = FakeDownloader({"7203.T": post})
    clock.t += 7 * 3600
    df = s.get(A, d1, d3, True)
    assert (df["close"] == 50.0).all()


def test_empty_response_not_recorded(tmp_path):
    s = store(tmp_path, FakeDownloader({}))
    with pytest.raises(DataUnavailable):
        s.get(A, d1, d2, True)
    s.downloader = FakeDownloader({"7203.T": FULL})
    assert len(s.get(A, d1, d2, True)) == 23


def test_covered_end_is_last_returned_date_and_refreshes_later(tmp_path):
    clock = Clock()
    fake = FakeDownloader({"7203.T": FULL})
    s = PriceStore(tmp_path / "p.db", fake, now=clock)
    future = date(2030, 1, 1)
    s.get(A, d1, future, True)
    s.get(A, d1, future, True)
    assert fake.calls == 1  # 直後は取り直さない
    clock.t += 7 * 3600
    s.get(A, d1, future, True)
    assert fake.calls == 2  # 時間が経てば新しい日足を取りに行く


def test_open_zero_replaced_by_close():
    px = make_px([100.0, 101.0, 102.0], opens=[100.0, 0.0, 102.0])
    df, notes = fix_price_anomalies(px, split_fix=False)
    assert df["open"].iloc[1] == 101.0


def test_split_fix_can_be_disabled():
    closes = [100.0, 101.0, 202.0, 203.0]  # 本物の +100% 急騰
    df, notes = fix_price_anomalies(make_px(closes), split_fix=False)
    assert df["close"].tolist() == closes and notes == []


def test_splits_cached_and_refreshed(tmp_path):
    calls = []
    t = [1000.0]

    def sd(sym):
        calls.append(sym)
        return pd.Series([2.0], index=pd.DatetimeIndex(["2020-01-06"]))

    s = PriceStore(tmp_path / "p.db", FakeDownloader({}), now=lambda: t[0], split_downloader=sd)
    a = resolve("jp_stock", "7203")
    ser, failed = s.splits(a)
    assert not failed and list(ser.values) == [2.0] and ser.index[0] == pd.Timestamp("2020-01-06")
    s.splits(a)
    assert calls == ["7203.T"]
    t[0] += 6 * 3600 + 1
    s.splits(a)
    assert calls == ["7203.T", "7203.T"]


def test_splits_no_splits_is_cached_too(tmp_path):
    calls = []
    s = PriceStore(tmp_path / "p.db", FakeDownloader({}), split_downloader=lambda sym: calls.append(sym) or pd.Series(dtype=float))
    a = resolve("jp_stock", "7203")
    assert s.splits(a)[0].empty
    s.splits(a)
    assert len(calls) == 1


def test_splits_failure_returns_empty_flag(tmp_path):
    def sd(sym):
        raise ConnectionError()

    s = PriceStore(tmp_path / "p.db", FakeDownloader({}), split_downloader=sd)
    ser, failed = s.splits(resolve("us_stock", "AAPL"))
    assert ser.empty and failed
