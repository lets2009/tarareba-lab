from datetime import date

import pandas as pd
import pytest

from moshimo.metrics import compute_metrics, drawdown
from moshimo.sim import Trade


def eq(vals, start="2024-01-01", freq="D"):
    return pd.Series(vals, index=pd.date_range(start, periods=len(vals), freq=freq), dtype=float)


def test_metrics_known():
    m = compute_metrics(eq([100, 120, 90, 135]), [], 100)
    assert m["max_drawdown"] == pytest.approx(-0.25)
    assert m["total_return"] == pytest.approx(0.35)
    assert m["final_equity"] == 135 and m["profit"] == 35


def test_cagr_one_year():
    e = pd.Series([100.0, 110.0], index=pd.to_datetime(["2023-01-01", "2024-01-01"]))
    assert compute_metrics(e, [], 100)["cagr"] == pytest.approx(0.10, abs=2e-4)


def test_win_rate_none_without_trades():
    assert compute_metrics(eq([100, 101]), [], 100)["win_rate"] is None


def test_win_rate_counts_closed_only():
    d = date(2024, 1, 1)
    trades = [
        Trade(d, d, "long", 1, 10, 12, 2),
        Trade(d, d, "long", 1, 10, 9, -1),
        Trade(d, None, "long", 1, 10, None, None),
    ]
    m = compute_metrics(eq([100, 101]), trades, 100)
    assert m["win_rate"] == 0.5 and m["trade_count"] == 3


def test_drawdown_series():
    assert list(drawdown(eq([100, 50, 100]))) == [0.0, -0.5, 0.0]


def test_zero_final_cagr_minus_one():
    assert compute_metrics(eq([100, 0]), [], 100)["cagr"] == -1
