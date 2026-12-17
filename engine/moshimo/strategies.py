"""戦略テンプレート。

各関数は日付ごとの目標ポジション（1=買い, 0=なし, -1=売り）を返す。
判定はその日の終値までの情報だけで行い、約定は sim 側で翌営業日の始値になる。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Literal

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class ParamDef:
    key: str
    label_ja: str
    default: float
    min: float
    max: float
    step: float = 1
    choices: tuple[str, ...] | None = None  # 選択式のとき


@dataclass(frozen=True)
class StrategyDef:
    key: str
    name_ja: str
    description_ja: str
    fn: Callable[..., pd.Series] | None
    params: list[ParamDef] = field(default_factory=list)
    kind: Literal["signal", "plan"] = "signal"


def _stateful(enter_long, exit_long, enter_short=None, exit_short=None) -> np.ndarray:
    n = len(enter_long)
    out = np.zeros(n)
    state = 0
    for i in range(n):
        if state == 1 and exit_long[i]:
            state = 0
        elif state == -1 and exit_short is not None and exit_short[i]:
            state = 0
        if state == 0:
            if enter_long[i]:
                state = 1
            elif enter_short is not None and enter_short[i]:
                state = -1
        out[i] = state
    return out


def buy_and_hold(px: pd.DataFrame) -> pd.Series:
    return pd.Series(1.0, index=px.index)


def ma_cross(px: pd.DataFrame, short: int = 20, long: int = 75) -> pd.Series:
    short, long = int(short), int(long)
    if short >= long:
        raise ValueError("短期の日数は長期の日数より小さくしてください")
    c = px["close"]
    s, l = c.rolling(short).mean(), c.rolling(long).mean()
    t = np.where(s > l, 1.0, np.where(s < l, -1.0, 0.0))
    t[l.isna().to_numpy()] = 0.0
    return pd.Series(t, index=px.index)


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder の平滑化による RSI。最初の period 日は NaN。"""
    d = close.diff().to_numpy()[1:]
    g, l = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
    out = np.full(len(close), np.nan)
    if len(d) < period:
        return pd.Series(out, index=close.index)
    ag, al = g[:period].mean(), l[:period].mean()

    def val(ag, al):
        return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)

    out[period] = val(ag, al)
    for i in range(period, len(d)):
        ag = (ag * (period - 1) + g[i]) / period
        al = (al * (period - 1) + l[i]) / period
        out[i + 1] = val(ag, al)
    return pd.Series(out, index=close.index)


def rsi_reversal(px: pd.DataFrame, period: int = 14, buy_below: float = 30, sell_above: float = 70) -> pd.Series:
    period = int(period)
    if period < 2:
        raise ValueError("RSI の期間は2以上にしてください")
    if buy_below >= sell_above:
        raise ValueError("買いの基準は売りの基準より小さくしてください")
    r = rsi(px["close"], period).to_numpy()
    with np.errstate(invalid="ignore"):
        t = _stateful(r < buy_below, r > sell_above)
    return pd.Series(t, index=px.index)


def bollinger(px: pd.DataFrame, period: int = 20, sigma: float = 2.0) -> pd.Series:
    period = int(period)
    if period < 2 or sigma <= 0:
        raise ValueError("期間は2以上、σは0より大きくしてください")
    c = px["close"]
    mid = c.rolling(period).mean()
    sd = c.rolling(period).std(ddof=0)
    lo, hi = mid - sigma * sd, mid + sigma * sd
    t = _stateful((c < lo).to_numpy(), (c >= mid).to_numpy(), (c > hi).to_numpy(), (c <= mid).to_numpy())
    return pd.Series(t, index=px.index)


def breakout(px: pd.DataFrame, entry: int = 20, exit: int = 10) -> pd.Series:
    entry, exit = int(entry), int(exit)
    if entry < 2 or exit < 1:
        raise ValueError("日数は1以上（新値の日数は2以上）にしてください")
    c = px["close"]
    hi_e = px["high"].rolling(entry).max().shift(1)
    lo_e = px["low"].rolling(entry).min().shift(1)
    lo_x = px["low"].rolling(exit).min().shift(1)
    hi_x = px["high"].rolling(exit).max().shift(1)
    t = _stateful((c > hi_e).to_numpy(), (c < lo_x).to_numpy(), (c < lo_e).to_numpy(), (c > hi_x).to_numpy())
    return pd.Series(t, index=px.index)


STRATEGIES: dict[str, StrategyDef] = {
    "buy_and_hold": StrategyDef("buy_and_hold", "一括購入して保有", "最初に買って最後まで持ち続けます（比較の基準）。", buy_and_hold),
    "ma_cross": StrategyDef(
        "ma_cross",
        "移動平均クロス",
        "短期の移動平均が長期を上回ったら買い、下回ったら売ります。",
        ma_cross,
        [ParamDef("short", "短期（日）", 20, 2, 200), ParamDef("long", "長期（日）", 75, 5, 400)],
    ),
    "rsi": StrategyDef(
        "rsi",
        "RSI 逆張り",
        "RSI が買いの基準を下回ったら買い、売りの基準を上回ったら売ります。",
        rsi_reversal,
        [ParamDef("period", "期間（日）", 14, 2, 100), ParamDef("buy_below", "買いの基準", 30, 1, 99), ParamDef("sell_above", "売りの基準", 70, 1, 99)],
    ),
    "bollinger": StrategyDef(
        "bollinger",
        "ボリンジャーバンド",
        "終値が下のバンドを割ったら買い、中心線に戻ったら手仕舞います（上のバンドは売り）。",
        bollinger,
        [ParamDef("period", "期間（日）", 20, 2, 200), ParamDef("sigma", "σ", 2.0, 0.5, 4.0, 0.1)],
    ),
    "breakout": StrategyDef(
        "breakout",
        "ブレイクアウト",
        "直近の高値を超えたら買い、直近の安値を割ったら手仕舞います（逆は売り）。",
        breakout,
        [ParamDef("entry", "新値の日数", 20, 2, 250), ParamDef("exit", "手仕舞いの日数", 10, 1, 250)],
    ),
}


def resolve_params(key: str, params: dict) -> dict:
    if key not in STRATEGIES:
        raise ValueError("戦略が正しくありません")
    out = {}
    for p in STRATEGIES[key].params:
        v = params.get(p.key, p.default)
        if p.choices is not None:
            if v not in p.choices:
                raise ValueError(f"{p.label_ja}の値が正しくありません")
        else:
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{p.label_ja}は数値で入力してください") from None
            if not (p.min <= v <= p.max):
                raise ValueError(f"{p.label_ja}は{p.min:g}〜{p.max:g}の範囲で入力してください")
        out[p.key] = v
    return out


def build_target(key: str, px: pd.DataFrame, params: dict) -> pd.Series:
    s = STRATEGIES.get(key)
    if s is None or s.kind != "signal":
        raise ValueError("戦略が正しくありません")
    return s.fn(px, **resolve_params(key, params))
