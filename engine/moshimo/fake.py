"""通しテスト用の合成価格（MOSHIMO_FAKE_DATA=1 のとき使う）。ネットに出ない。"""

from __future__ import annotations

import zlib
from datetime import date

import numpy as np
import pandas as pd

from .data import COLS


def fake_downloader(symbol: str, start: date, end: date, adjusted: bool) -> pd.DataFrame:
    if symbol.startswith("9999"):
        return pd.DataFrame(columns=COLS)
    idx = pd.bdate_range("2000-01-03", "2030-12-31")
    rng = np.random.default_rng(zlib.crc32(symbol.encode()))
    base = 150.0 if symbol.endswith("=X") else 1000.0
    close = base * np.exp(np.cumsum(rng.normal(0.0002, 0.012, len(idx))))
    open_ = close * (1 + rng.normal(0, 0.003, len(idx)))
    df = pd.DataFrame({"open": open_, "high": np.maximum(open_, close) * 1.005, "low": np.minimum(open_, close) * 0.995, "close": close}, index=idx)
    return df.loc[(df.index.date >= start) & (df.index.date <= end)]


def fake_splits(symbol: str) -> pd.Series:
    if symbol.startswith("8888"):
        return pd.Series([2.0], index=pd.DatetimeIndex(["2020-01-06"]))
    return pd.Series(dtype=float)
