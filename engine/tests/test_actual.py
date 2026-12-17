from datetime import date

import pandas as pd
import pytest

from moshimo.actual import analyze
from moshimo.data import PriceStore
from moshimo.rakuten import ActualTrade

from conftest import FakeDownloader, make_px

TODAY = date(2024, 1, 26)  # 2024-01-01 から20営業日目


def flat(v, n=20, start="2024-01-01"):
    return make_px([v] * n, start=start)


def T(d, code, side, qty, amount, price=None, market="jp"):
    return ActualTrade(date.fromisoformat(d), market, code, f"銘柄{code}", side, qty, price if price is not None else amount / qty, amount)


def mk(tmp_path, table, splits=None):
    splits = splits or {}
    table = {"1306.T": flat(100.0), **table}
    return PriceStore(tmp_path / "p.db", FakeDownloader(table), split_downloader=lambda s: splits.get(s, pd.Series(dtype=float)))


def sym(r, code):
    return next(s for s in r["by_symbol"] if s["code"] == code)


def test_realized_pnl_moving_average_and_unrealized(tmp_path):
    px = flat(1000.0)
    px.iloc[-1] = 1500.0
    st = mk(tmp_path, {"7203.T": px})
    trades = [T("2024-01-02", "7203", "buy", 100, 100_000), T("2024-01-03", "7203", "buy", 100, 120_000), T("2024-01-04", "7203", "sell", 100, 130_000)]
    r = analyze(st, trades, "TOPIX", TODAY)
    s = sym(r, "7203")
    assert s["realized"] == pytest.approx(20_000)
    assert s["unrealized"] == pytest.approx(40_000)
    assert s["held_qty"] == pytest.approx(100)
    assert r["summary"]["actual_pnl"] == pytest.approx(60_000)
    assert r["summary"]["bench_pnl"] == pytest.approx(0, abs=1e-6)  # 指数は横ばい
    assert r["summary"]["diff"] == pytest.approx(60_000)
    assert r["curve"][-1][1] == pytest.approx(60_000)


def test_split_adjusts_quantity(tmp_path):
    px = flat(500.0)
    px.iloc[-1] = 600.0
    st = mk(tmp_path, {"7203.T": px}, {"7203.T": pd.Series([2.0], index=pd.DatetimeIndex(["2024-01-10"]))})
    trades = [T("2024-01-02", "7203", "buy", 200, 200_000), T("2024-01-03", "7203", "sell", 100, 100_000)]
    r = analyze(st, trades, "TOPIX", TODAY)
    assert sym(r, "7203")["held_qty"] == pytest.approx(200)  # 100株 × 2分割
    assert sym(r, "7203")["unrealized"] == pytest.approx(200 * 600 - 100_000)
    ns = r["not_sold"][0]
    assert ns["value_now"] == pytest.approx(200 * 600) and ns["diff"] == pytest.approx(20_000)


def test_oversell_clamped_with_note(tmp_path):
    st = mk(tmp_path, {"7203.T": flat(1000.0)})
    r = analyze(st, [T("2024-01-02", "7203", "buy", 100, 100_000), T("2024-01-03", "7203", "sell", 150, 150_000)], "TOPIX", TODAY)
    s = sym(r, "7203")
    assert s["held_qty"] == 0 and s["realized"] == pytest.approx(0)
    assert any("記録より多く" in n for n in r["notes"])


def test_missing_price_symbol_does_not_fail(tmp_path):
    st = mk(tmp_path, {"7203.T": flat(1000.0)})
    trades = [T("2024-01-02", "9999", "buy", 100, 100_000), T("2024-01-03", "9999", "sell", 100, 110_000), T("2024-01-02", "4842", "buy", 10, 10_000), T("2024-01-02", "7203", "buy", 100, 100_000)]
    r = analyze(st, trades, "TOPIX", TODAY)
    assert sym(r, "9999")["price_ok"] is False and sym(r, "9999")["realized"] == pytest.approx(10_000)
    assert sym(r, "4842")["unrealized"] is None
    assert r["not_sold"][0]["value_now"] is None
    assert any("銘柄9999" in n and "株価" in n for n in r["notes"])
    # 株価が取れない保有株は最後の約定単価で評価
    assert r["curve"][-1][1] == pytest.approx(10_000 + 0 + 0)


def test_benchmark_insufficient_units_note(tmp_path):
    bench = make_px([100.0] * 5 + [50.0] * 15)
    st = mk(tmp_path, {"1306.T": bench, "7203.T": flat(1000.0)})
    r = analyze(st, [T("2024-01-02", "7203", "buy", 100, 100_000), T("2024-01-10", "7203", "sell", 100, 150_000)], "TOPIX", TODAY)
    assert any("指数側の持ち分" in n for n in r["notes"])
    assert r["summary"]["bench_pnl"] == pytest.approx(50_000 - 100_000)  # 半値で全部売って受取は 50,000


def test_acwi_before_start_compares_from_index_start(tmp_path):
    acwi = make_px([10.0] * 13, start="2024-01-10")
    st = mk(tmp_path, {"ACWI": acwi, "USDJPY=X": flat(150.0), "7203.T": flat(1000.0)})
    r = analyze(st, [T("2024-01-02", "7203", "buy", 100, 100_000)], "ACWI", TODAY)
    assert r["summary"]["compare_start"] == "2024-01-10"
    assert any("比べられない" in n for n in r["notes"])
    assert r["summary"]["bench_pnl"] == pytest.approx(0, abs=1e-6)
    assert r["summary"]["actual_pnl"] == pytest.approx(0, abs=1e-6)


def test_us_stock_converted_to_yen(tmp_path):
    st = mk(tmp_path, {"AAPL": flat(10.0), "USDJPY=X": flat(150.0)})
    r = analyze(st, [T("2024-01-02", "AAPL", "buy", 10, 15_000, price=10.0, market="us")], "TOPIX", TODAY)
    assert sym(r, "AAPL")["unrealized"] == pytest.approx(0, abs=1e-6)


def test_not_sold_sorted_desc_and_win_rate(tmp_path):
    a, b = flat(1000.0), flat(1000.0)
    a.iloc[-1], b.iloc[-1] = 2000.0, 500.0
    st = mk(tmp_path, {"1111.T": a, "2222.T": b})
    trades = [
        T("2024-01-02", "2222", "buy", 100, 100_000), T("2024-01-03", "2222", "sell", 100, 90_000),
        T("2024-01-02", "1111", "buy", 100, 100_000), T("2024-01-03", "1111", "sell", 100, 110_000),
    ]
    r = analyze(st, trades, "TOPIX", TODAY)
    assert [n["code"] for n in r["not_sold"]] == ["1111", "2222"]
    assert r["not_sold_total"] == pytest.approx((200_000 - 110_000) + (50_000 - 90_000))
    assert r["summary"]["win_rate"] == pytest.approx(0.5)


def test_xirr_present(tmp_path):
    px = flat(1000.0)
    px.iloc[-1] = 1100.0
    st = mk(tmp_path, {"7203.T": px})
    r = analyze(st, [T("2024-01-02", "7203", "buy", 100, 100_000)], "TOPIX", TODAY)
    assert r["summary"]["actual_xirr"] > 0 and abs(r["summary"]["bench_xirr"]) < 1e-6
