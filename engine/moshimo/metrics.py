"""成績指標。"""

from __future__ import annotations

from datetime import date

import pandas as pd

from .sim import Trade


def xirr(cashflows: list[tuple[date, float]]) -> float | None:
    """不定期キャッシュフローの年率（365日基準）。二分法で解く。"""
    if not cashflows:
        return None
    t0 = min(d for d, _ in cashflows)

    def npv(r: float) -> float:
        return sum(v / (1 + r) ** ((d - t0).days / 365) for d, v in cashflows)

    lo, hi = -0.9999, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if f_lo * f_mid <= 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def drawdown(equity: pd.Series) -> pd.Series:
    peak = equity.cummax()
    dd = (equity / peak.where(peak > 0)) - 1
    return dd.fillna(0.0)


def compute_metrics(equity: pd.Series, trades: list[Trade], invested: float, cashflows: list[tuple[date, float]] | None = None) -> dict:
    final = float(equity.iloc[-1])
    days = (equity.index[-1] - equity.index[0]).days
    if final <= 0:
        cagr = -1.0
    elif days <= 0 or invested <= 0:
        cagr = None
    else:
        cagr = (final / invested) ** (365.25 / days) - 1
    if cashflows and final > 0:
        cagr = xirr(cashflows)
    closed = [t for t in trades if t.pnl is not None]
    return {
        "final_equity": final,
        "profit": final - invested,
        "total_return": final / invested - 1 if invested > 0 else None,
        "cagr": cagr,
        "max_drawdown": float(drawdown(equity).min()),
        "win_rate": (sum(1 for t in closed if t.pnl > 0) / len(closed)) if closed else None,
        "trade_count": len(trades),
    }
