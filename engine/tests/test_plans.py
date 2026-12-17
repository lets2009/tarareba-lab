from datetime import date

import pandas as pd
import pytest

from moshimo.metrics import compute_metrics, xirr
from moshimo.plans import simulate_dca, simulate_rebalance
from moshimo.strategies import STRATEGIES

from conftest import make_px


def flat(price, start, periods):
    idx = pd.bdate_range(start, periods=periods)
    return pd.DataFrame({"open": price, "high": price, "low": price, "close": price}, index=idx, dtype=float)


def test_dca_buys_monthly_next_business_day():
    # 2024-06-01 は土曜 → 6/3(月) に買う
    px = flat(100.0, "2024-05-01", 60)
    r = simulate_dca(px, 10000, 1, 1)
    days = [t.entry_date for t in r.trades]
    assert days[:2] == [date(2024, 5, 1), date(2024, 6, 3)]


def test_dca_day_beyond_month_end_uses_last_business_day():
    px = flat(100.0, "2024-02-01", 25)  # 2月の最終営業日は 2/29
    r = simulate_dca(px, 10000, 31, 1)
    assert r.trades[0].entry_date == date(2024, 2, 29)


def test_dca_carry_cash():
    px = flat(300.0, "2024-01-01", 30)
    r = simulate_dca(px, 1000, 1, 1)
    assert [t.qty for t in r.trades] == [3, 3]
    assert r.equity.iloc[-1] == pytest.approx(6 * 300 + 200)


def test_dca_invested_series():
    px = flat(100.0, "2024-01-01", 70)
    r = simulate_dca(px, 5000, 1, 1)
    assert r.invested.iloc[-1] == 5000 * len(r.trades)
    assert r.invested.is_monotonic_increasing


def test_dca_initial_cash_bought_first_day():
    px = flat(100.0, "2024-01-15", 10)
    r = simulate_dca(px, 5000, 1, 1, initial_cash=10000)
    assert r.trades[0].entry_date == date(2024, 1, 15) and r.trades[0].qty == 100


def test_xirr_known():
    cf = [(date(2023, 1, 1), -1000.0), (date(2024, 1, 1), 1100.0)]
    assert xirr(cf) == pytest.approx(0.10, abs=1e-4)


def test_metrics_with_cashflows_uses_xirr():
    e = pd.Series([1000.0, 1100.0], index=pd.to_datetime(["2023-01-01", "2024-01-01"]))
    m = compute_metrics(e, [], 1000, cashflows=[(date(2023, 1, 1), -1000.0), (date(2024, 1, 1), 1100.0)])
    assert m["cagr"] == pytest.approx(0.10, abs=1e-4)


def test_rebalance_weights_restored():
    a = make_px([100.0 * 1.01**i for i in range(300)], start="2022-01-03")
    b = make_px([100.0 * 0.995**i for i in range(300)], start="2022-01-03")
    r = simulate_rebalance({"A": a, "B": b}, {"A": 0.6, "B": 0.4}, "Y", 1_000_000, {"A": 1, "B": 1})
    rb = [t for t in r.trades if t.entry_date == date(2023, 1, 2)]
    assert rb, "2023年最初の営業日にリバランスしている"
    d = pd.Timestamp("2023-01-02")
    pos = r.positions.loc[d]
    va, vb = pos["A"] * a.loc[d, "open"], pos["B"] * b.loc[d, "open"]
    total = va + vb + r.cash.loc[d]
    assert abs(va - 0.6 * total) <= a.loc[d, "open"]
    assert abs(vb - 0.4 * total) <= b.loc[d, "open"]


def test_rebalance_never_negative_cash():
    a = make_px([100.0 * 1.01**i for i in range(300)], start="2022-01-03")
    b = make_px([50.0] * 300, start="2022-01-03")
    r = simulate_rebalance({"A": a, "B": b}, {"A": 0.5, "B": 0.5}, "M", 100_000, {"A": 1, "B": 1})
    assert (r.cash >= -1e-9).all()


def test_rebalance_weight_sum_error():
    a = make_px([100.0] * 10)
    with pytest.raises(ValueError, match="100%"):
        simulate_rebalance({"A": a, "B": a}, {"A": 0.5, "B": 0.4}, "Y", 1000, {"A": 1, "B": 1})


def test_rebalance_start_when_all_available():
    a = make_px([100.0] * 40, start="2024-01-01")
    b = make_px([100.0] * 20, start="2024-01-29")
    r = simulate_rebalance({"A": a, "B": b}, {"A": 0.5, "B": 0.5}, "Y", 1000, {"A": 1, "B": 1})
    assert r.equity.index[0] == pd.Timestamp("2024-01-29")


def test_registry_has_plans():
    assert STRATEGIES["dca"].kind == "plan" and STRATEGIES["rebalance"].kind == "plan"
    assert len(STRATEGIES) == 7
