"""定額積立と定期リバランス。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Literal

import pandas as pd

from .sim import SimResult, Trade
from .strategies import STRATEGIES, ParamDef, StrategyDef


@dataclass
class PlanResult(SimResult):
    invested: pd.Series  # 累計投入額
    cash: pd.Series
    positions: pd.DataFrame  # 銘柄ごとの保有数量
    cashflows: list[tuple[date, float]]  # XIRR 用（投入は負、最終評価額は正）


def _dca_days(idx: pd.DatetimeIndex, day: int) -> set[pd.Timestamp]:
    out = set()
    s = pd.Series(idx, index=idx)
    for _, month in s.groupby([idx.year, idx.month]):
        last = month.iloc[-1]
        target = pd.Timestamp(last.year, last.month, min(day, last.days_in_month))
        if target < idx[0]:
            continue  # 開始月の積立日が開始日より前なら、その月は積み立てない
        cand = month[month >= target]
        out.add(cand.iloc[0] if len(cand) else last)
    return out


def simulate_dca(px: pd.DataFrame, monthly: float, day: int, lot: float, initial_cash: float = 0) -> PlanResult:
    if monthly <= 0 and initial_cash <= 0:
        raise ValueError("積立額を入力してください")
    buy_days = _dca_days(px.index, int(day))
    first = px.index[0]
    carry, qty, invested_total = 0.0, 0.0, 0.0
    trades: list[Trade] = []
    eq, inv, cash, pos = [], [], [], []
    flows: list[tuple[date, float]] = []
    for d, o, c in zip(px.index, px["open"], px["close"]):
        add = 0.0
        if d == first and initial_cash > 0:
            add += initial_cash
        if d in buy_days and monthly > 0:
            add += monthly
        if add > 0:
            carry += add
            invested_total += add
            flows.append((d.date(), -add))
            q = math.floor(carry / o / lot + 1e-9) * lot if o > 0 else 0
            if q > 0:
                carry -= q * o
                qty += q
                trades.append(Trade(d.date(), None, "long", q, float(o), None, None, note="積立買付"))
        eq.append(carry + qty * c)
        inv.append(invested_total)
        cash.append(carry)
        pos.append(qty)
    idx = px.index
    equity = pd.Series(eq, index=idx, dtype=float)
    flows.append((idx[-1].date(), float(equity.iloc[-1])))
    return PlanResult(
        equity=equity,
        trades=trades,
        skipped_for_cash=0,
        liquidated_on=None,
        period=(idx[0].date(), idx[-1].date()),
        invested=pd.Series(inv, index=idx, dtype=float),
        cash=pd.Series(cash, index=idx, dtype=float),
        positions=pd.DataFrame({"asset": pos}, index=idx, dtype=float),
        cashflows=flows,
    )


def _period_key(d: pd.Timestamp, freq: str):
    if freq == "M":
        return (d.year, d.month)
    if freq == "Q":
        return (d.year, (d.month - 1) // 3)
    return d.year


def simulate_rebalance(
    pxs: dict[str, pd.DataFrame],
    weights: dict[str, float],
    freq: Literal["M", "Q", "Y"],
    initial_cash: float,
    lot: dict[str, float],
) -> PlanResult:
    if set(weights) != set(pxs):
        raise ValueError("配分を全ての銘柄に入力してください")
    if any(w < 0 for w in weights.values()) or abs(sum(weights.values()) - 1) > 1e-6:
        raise ValueError("配分の合計は100%にしてください")
    if freq not in ("M", "Q", "Y"):
        raise ValueError("リバランスの頻度が正しくありません")
    start = max(df.index[0] for df in pxs.values())
    idx = pd.DatetimeIndex(sorted(set().union(*[set(df.index) for df in pxs.values()])))
    idx = idx[idx >= start]
    opens = pd.DataFrame({k: df["open"].reindex(idx.union(df.index)).ffill().reindex(idx) for k, df in pxs.items()})
    closes = pd.DataFrame({k: df["close"].reindex(idx.union(df.index)).ffill().reindex(idx) for k, df in pxs.items()})
    names = list(pxs)
    qty = {k: 0.0 for k in names}
    cash = float(initial_cash)
    trades: list[Trade] = []
    eq, cash_s, pos = [], [], []
    last_key = None
    for d in idx:
        key = _period_key(d, freq)
        if key != last_key:
            last_key = key
            o = opens.loc[d]
            total = cash + sum(qty[k] * o[k] for k in names)
            target = {k: math.floor(weights[k] * total / o[k] / lot[k] + 1e-9) * lot[k] if o[k] > 0 else 0 for k in names}
            for k in names:  # 先に売る
                if target[k] < qty[k]:
                    q = qty[k] - target[k]
                    cash += q * o[k]
                    qty[k] = target[k]
                    trades.append(Trade(d.date(), None, "long", q, float(o[k]), None, None, symbol=k, note="リバランス売"))
            for k in names:
                if target[k] > qty[k]:
                    q = target[k] - qty[k]
                    cash -= q * o[k]
                    qty[k] = target[k]
                    trades.append(Trade(d.date(), None, "long", q, float(o[k]), None, None, symbol=k, note="リバランス買"))
        c = closes.loc[d]
        eq.append(cash + sum(qty[k] * c[k] for k in names))
        cash_s.append(cash)
        pos.append(dict(qty))
    equity = pd.Series(eq, index=idx, dtype=float)
    return PlanResult(
        equity=equity,
        trades=trades,
        skipped_for_cash=0,
        liquidated_on=None,
        period=(idx[0].date(), idx[-1].date()),
        invested=pd.Series(float(initial_cash), index=idx),
        cash=pd.Series(cash_s, index=idx, dtype=float),
        positions=pd.DataFrame(pos, index=idx, dtype=float),
        cashflows=[(idx[0].date(), -float(initial_cash)), (idx[-1].date(), float(equity.iloc[-1]))],
    )


STRATEGIES["dca"] = StrategyDef(
    "dca",
    "定額積立",
    "毎月決まった日に決まった金額を買い付けます（端数は次回に繰り越し）。",
    None,
    [ParamDef("monthly", "毎月の積立額（円）", 30000, 1000, 10_000_000, 1000), ParamDef("day", "積立日（毎月）", 1, 1, 31)],
    kind="plan",
)
STRATEGIES["rebalance"] = StrategyDef(
    "rebalance",
    "定期リバランス",
    "複数の銘柄を決めた比率で持ち、定期的に比率を戻します。",
    None,
    [ParamDef("freq", "リバランスの頻度", "Y", 0, 0, choices=("M", "Q", "Y"))],
    kind="plan",
)
