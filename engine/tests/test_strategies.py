import numpy as np
import pandas as pd
import pytest

from moshimo.strategies import STRATEGIES, bollinger, breakout, build_target, buy_and_hold, ma_cross, rsi, rsi_reversal

from conftest import make_px


def wave(n=300, seed=1):
    rng = np.random.default_rng(seed)
    closes = 100 + np.cumsum(rng.normal(0, 1.5, n))
    return make_px(list(closes), start="2020-01-01")


def ref_rsi(closes, period):
    d = np.diff(closes)
    g, l = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
    ag, al = g[:period].mean(), l[:period].mean()
    out = [np.nan] * period
    out.append(100 - 100 / (1 + ag / al) if al else 100.0)
    for i in range(period, len(d)):
        ag = (ag * (period - 1) + g[i]) / period
        al = (al * (period - 1) + l[i]) / period
        out.append(100 - 100 / (1 + ag / al) if al else 100.0)
    return np.array(out)


def test_buy_and_hold_all_one():
    assert (buy_and_hold(wave()) == 1).all()


def test_ma_cross_switch():
    up = list(np.linspace(100, 200, 100))
    down = list(np.linspace(199, 50, 100))
    px = make_px(up + down)
    t = ma_cross(px, 5, 20)
    assert t.iloc[50] == 1
    assert t.iloc[-1] == -1
    first_neg = t[t == -1].index[0]
    assert px.index.get_loc(first_neg) > 100


def test_warmup_zero():
    t = ma_cross(wave(), 20, 75)
    assert (t.iloc[:74] == 0).all() and t.iloc[74] != 0


def test_rsi_known_value():
    px = wave()
    got = rsi(px["close"], 14).to_numpy()
    exp = ref_rsi(px["close"].to_numpy(), 14)
    np.testing.assert_allclose(got[14:], exp[14:], atol=1e-6)
    assert np.isnan(got[:14]).all()


def test_rsi_state_hold():
    px = wave(600, seed=3)
    r = rsi(px["close"], 14)
    t = rsi_reversal(px, 14, 30, 70)
    entries = t[(t == 1) & (t.shift(1, fill_value=0) == 0)].index
    assert len(entries) > 0
    for e in entries:
        assert r[e] < 30
    exits = t[(t == 0) & (t.shift(1, fill_value=0) == 1)].index
    for x in exits:
        assert r[x] > 70
    assert set(t.unique()) <= {0, 1}


def test_bollinger_entries_and_exits():
    px = wave(400, seed=5)
    t = bollinger(px, 20, 2.0)
    c = px["close"]
    mid = c.rolling(20).mean()
    sd = c.rolling(20).std(ddof=0)
    for d in t[(t == 1) & (t.shift(1, fill_value=0) != 1)].index:
        assert c[d] < mid[d] - 2 * sd[d]
    for d in t[(t == -1) & (t.shift(1, fill_value=0) != -1)].index:
        assert c[d] > mid[d] + 2 * sd[d]


def test_breakout_long_entry():
    closes = [100.0] * 25 + [120.0] * 5
    t = breakout(make_px(closes), 20, 10)
    assert t.iloc[24] == 0 and t.iloc[25] == 1


def test_no_lookahead():
    px = wave()
    px2 = px.copy()
    px2.iloc[-1] = px2.iloc[-1] * 1.5
    for key in ["buy_and_hold", "ma_cross", "rsi", "bollinger", "breakout"]:
        a = build_target(key, px, {})
        b = build_target(key, px2, {})
        pd.testing.assert_series_equal(a.iloc[:-1], b.iloc[:-1])


def test_invalid_params():
    with pytest.raises(ValueError):
        ma_cross(wave(), 75, 20)
    with pytest.raises(ValueError):
        build_target("rsi", wave(), {"period": 1})
    with pytest.raises(ValueError):
        build_target("nope", wave(), {})


def test_registry_complete():
    assert set(STRATEGIES) >= {"buy_and_hold", "ma_cross", "rsi", "bollinger", "breakout"}
    for s in STRATEGIES.values():
        assert s.name_ja
        for p in s.params:
            if p.choices:
                assert p.default in p.choices
            else:
                assert p.min <= p.default <= p.max
