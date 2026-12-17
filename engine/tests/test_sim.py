import pandas as pd
import pytest

from moshimo.sim import SimConfig, simulate

from conftest import make_px

P = make_px([105.0, 115.0, 125.0, 135.0, 145.0], opens=[100.0, 110.0, 120.0, 130.0, 140.0])
D = list(P.index.date)


def tgt(vals, px=P):
    return pd.Series(vals, index=px.index, dtype=float)


def test_buy_next_open():
    r = simulate(P, tgt([1, 1, 1, 1, 1]), SimConfig(initial_cash=1000))
    t = r.trades[0]
    assert (t.entry_date, t.entry_price, t.qty, t.side) == (D[1], 110.0, 9, "long")


def test_equity_marked_at_close():
    r = simulate(P, tgt([1, 1, 1, 1, 1]), SimConfig(initial_cash=1000))
    assert r.equity.iloc[0] == 1000
    assert r.equity.iloc[4] == pytest.approx(1000 - 990 + 9 * 145)
    assert r.trades[0].exit_date is None


def test_exit_next_open():
    r = simulate(P, tgt([1, 1, 0, 0, 0]), SimConfig(initial_cash=1000))
    t = r.trades[0]
    assert (t.exit_date, t.exit_price) == (D[3], 130.0)
    assert t.pnl == pytest.approx(9 * 20)
    assert r.equity.iloc[4] == pytest.approx(1180)


def test_lot_rounding_and_skip():
    r = simulate(P, tgt([1] * 5), SimConfig(initial_cash=1000, lot=100))
    assert r.trades == []
    assert r.skipped_for_cash == 1
    assert (r.equity == 1000).all()


def test_lot_rounding_buys_whole_lots():
    r = simulate(P, tgt([1] * 5), SimConfig(initial_cash=25000, lot=100))
    assert r.trades[0].qty == 200


def test_commission():
    r = simulate(P, tgt([1, 1, 0, 0, 0]), SimConfig(initial_cash=1000, commission_rate=0.01, commission_fixed=1))
    # 手数料込みで買えるのは8株。買い: 8×110=880 → 手数料 8.8+1、売り: 8×130=1040 → 10.4+1
    assert r.trades[0].qty == 8
    assert r.trades[0].pnl == pytest.approx(160 - 9.8 - 11.4)
    assert r.equity.iloc[4] == pytest.approx(1000 + 160 - 9.8 - 11.4)


def test_commission_reduces_qty_to_fit_cash():
    r = simulate(P, tgt([1] * 5), SimConfig(initial_cash=990, commission_fixed=5))
    assert r.trades[0].qty == 8


def test_spread():
    r = simulate(P, tgt([1] * 5), SimConfig(initial_cash=1000, spread=2))
    assert r.trades[0].entry_price == 111.0


def test_short_disallowed_becomes_flat():
    r = simulate(P, tgt([-1] * 5), SimConfig(initial_cash=1000))
    assert r.trades == []


def test_short_profit():
    down = make_px([95.0, 85.0, 75.0, 65.0], opens=[100.0, 90.0, 80.0, 70.0])
    r = simulate(down, tgt([-1, -1, 0, 0], down), SimConfig(initial_cash=1000, allow_short=True))
    t = r.trades[0]
    assert t.side == "short" and t.qty == 11
    assert t.pnl == pytest.approx(11 * (90 - 70))


def test_flip_long_to_short_same_day():
    r = simulate(P, tgt([1, -1, -1, -1, -1]), SimConfig(initial_cash=1000, allow_short=True))
    assert [t.side for t in r.trades] == ["long", "short"]
    assert r.trades[0].exit_date == r.trades[1].entry_date == D[2]


def test_liquidation():
    crash = make_px([100.0, 99.0, 90.0, 80.0, 120.0], opens=[100.0, 100.0, 98.0, 85.0, 110.0])
    r = simulate(crash, tgt([1] * 5, crash), SimConfig(initial_cash=1000, leverage=25))
    assert r.liquidated_on == crash.index[2].date()
    assert (r.equity.iloc[2:] == 0).all()
    assert r.equity.min() >= 0
    assert r.trades[0].exit_date == crash.index[2].date()


def test_period():
    r = simulate(P, tgt([0] * 5), SimConfig())
    assert r.period == (D[0], D[4])
