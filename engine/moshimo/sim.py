"""シグナル（目標ポジション）から売買をシミュレーションする。

約定はシグナルが変わった翌営業日の始値。評価は日次終値。
建玉は証拠金方式で扱う（評価額 = 現金 + 含み損益）。レバレッジ 1 倍の買いでは
通常の現物売買と同じ結果になる。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import pandas as pd


@dataclass
class SimConfig:
    initial_cash: float = 1_000_000
    lot: float = 1
    commission_rate: float = 0.0
    commission_fixed: float = 0.0
    spread: float = 0.0  # 価格単位（FX は pips × pip）
    leverage: float = 1.0
    allow_short: bool = False


@dataclass
class Trade:
    entry_date: date
    exit_date: date | None
    side: Literal["long", "short"]
    qty: float
    entry_price: float
    exit_price: float | None
    pnl: float | None
    entry_cost: float = 0.0  # 新規時の手数料
    symbol: str = ""  # 複数銘柄のとき
    note: str = ""  # 積立買付・リバランス売/買 など


@dataclass
class SimResult:
    equity: pd.Series
    trades: list[Trade]
    skipped_for_cash: int
    liquidated_on: date | None
    period: tuple[date, date]


def _commission(cfg: SimConfig, notional: float) -> float:
    return notional * cfg.commission_rate + cfg.commission_fixed


def _qty(cfg: SimConfig, equity: float, price: float) -> float:
    budget = equity * cfg.leverage - cfg.commission_fixed
    if budget <= 0 or price <= 0:
        return 0
    lots = math.floor(budget / (price * (1 + cfg.commission_rate)) / cfg.lot + 1e-9)
    return max(lots, 0) * cfg.lot


def simulate(prices: pd.DataFrame, target: pd.Series, cfg: SimConfig) -> SimResult:
    t = target.reindex(prices.index).fillna(0).astype(float)
    if not cfg.allow_short:
        t = t.clip(lower=0)
    opens, closes = prices["open"].to_numpy(), prices["close"].to_numpy()
    dates = [d.date() for d in prices.index]

    cash = float(cfg.initial_cash)
    pos: Trade | None = None
    trades: list[Trade] = []
    skipped = 0
    liquidated_on: date | None = None
    prev = 0.0
    equity = []

    def close_pos(i: int, price: float) -> None:
        nonlocal cash, pos
        sign = 1 if pos.side == "long" else -1
        fee = _commission(cfg, pos.qty * price)
        pnl = sign * pos.qty * (price - pos.entry_price) - pos.entry_cost - fee
        cash += sign * pos.qty * (price - pos.entry_price) - fee
        pos.exit_date, pos.exit_price, pos.pnl = dates[i], price, pnl
        pos = None

    for i in range(len(dates)):
        if liquidated_on is not None:
            equity.append(0.0)
            continue
        if i > 0:
            want = t.iloc[i - 1]
            if want != prev:
                if pos is not None:
                    exit_px = opens[i] - cfg.spread / 2 if pos.side == "long" else opens[i] + cfg.spread / 2
                    close_pos(i, exit_px)
                if want != 0:
                    side = "long" if want > 0 else "short"
                    px = opens[i] + cfg.spread / 2 if side == "long" else opens[i] - cfg.spread / 2
                    q = _qty(cfg, cash, px)
                    if q <= 0:
                        skipped += 1
                    else:
                        fee = _commission(cfg, q * px)
                        cash -= fee
                        pos = Trade(dates[i], None, side, q, px, None, None, fee)
                        trades.append(pos)
                prev = want
        eq = cash
        if pos is not None:
            sign = 1 if pos.side == "long" else -1
            eq += sign * pos.qty * (closes[i] - pos.entry_price)
        if eq <= 0 and pos is not None:
            close_pos(i, closes[i])
            cash, eq = 0.0, 0.0
            liquidated_on = dates[i]
        equity.append(eq)

    return SimResult(
        equity=pd.Series(equity, index=prices.index, dtype=float),
        trades=trades,
        skipped_for_cash=skipped,
        liquidated_on=liquidated_on,
        period=(dates[0], dates[-1]),
    )
