from datetime import date

import pandas as pd
import pytest


def make_px(closes, start="2024-01-01", opens=None):
    idx = pd.bdate_range(start, periods=len(closes))
    opens = opens if opens is not None else closes
    return pd.DataFrame(
        {"open": opens, "high": [max(o, c) for o, c in zip(opens, closes)], "low": [min(o, c) for o, c in zip(opens, closes)], "close": closes},
        index=idx,
        dtype=float,
    )


class FakeDownloader:
    """全期間の価格表から要求範囲を切り出して返す。呼び出しを記録する。"""

    def __init__(self, table: dict[str, pd.DataFrame] | None = None, error: Exception | None = None):
        self.table = table or {}
        self.error = error
        self.calls = 0
        self.ranges: list[tuple[date, date]] = []

    def __call__(self, symbol, start, end, adjusted):
        self.calls += 1
        self.ranges.append((start, end))
        if self.error:
            raise self.error
        df = self.table.get(symbol)
        if df is None:
            return pd.DataFrame(columns=["open", "high", "low", "close"])
        return df.loc[(df.index.date >= start) & (df.index.date <= end)].copy()


@pytest.fixture
def px_factory():
    return make_px
