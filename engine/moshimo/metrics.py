"""成績指標。"""

from __future__ import annotations

import pandas as pd

from .sim import Trade


def drawdown(equity: pd.Series) -> pd.Series:
    peak = equity.cummax()
    dd = (equity / peak.where(peak > 0)) - 1
    return dd.fillna(0.0)


def compute_metrics(equity: pd.Series, trades: list[Trade], invested: float) -> dict:
    final = float(equity.iloc[-1])
    days = (equity.index[-1] - equity.index[0]).days
    if final <= 0:
        cagr = -1.0
    elif days <= 0 or invested <= 0:
        cagr = None
    else:
        cagr = (final / invested) ** (365.25 / days) - 1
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
