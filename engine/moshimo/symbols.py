"""銘柄指定の正規化とプリセット。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

AssetKind = Literal["jp_stock", "us_stock", "index", "fx", "fund"]
Currency = Literal["JPY", "USD"]


@dataclass(frozen=True)
class Asset:
    kind: AssetKind
    code: str
    yahoo: str
    name: str
    currency: Currency
    lot: float
    pip: float | None = None


INDEX_PRESETS: dict[str, Asset] = {
    "N225": Asset("index", "N225", "^N225", "日経平均株価", "JPY", 0.001),
    "TOPIX": Asset("index", "TOPIX", "1306.T", "TOPIX連動ETF（1306）", "JPY", 1),
    "SPX": Asset("index", "SPX", "^GSPC", "S&P500", "USD", 0.001),
    "DJI": Asset("index", "DJI", "^DJI", "NYダウ", "USD", 0.001),
    "NDX": Asset("index", "NDX", "^IXIC", "ナスダック総合", "USD", 0.001),
}

FX_PAIRS = ["USDJPY", "EURJPY", "GBPJPY", "AUDJPY"]

_JP_RE = re.compile(r"^[0-9][0-9A-Z]{3}$")
_US_RE = re.compile(r"^[A-Z]{1,5}([.-][A-Z]{1,2})?$")


def resolve(kind: str, code: str) -> Asset:
    c = (code or "").strip().upper()
    if kind == "jp_stock":
        if not _JP_RE.match(c):
            raise ValueError("日本株の銘柄コードは4桁で入力してください（例: 7203）")
        return Asset("jp_stock", c, f"{c}.T", c, "JPY", 100)
    if kind == "us_stock":
        if not _US_RE.match(c):
            raise ValueError("米国株のティッカーを入力してください（例: AAPL）")
        return Asset("us_stock", c, c.replace(".", "-"), c, "USD", 1)
    if kind == "index":
        if c not in INDEX_PRESETS:
            raise ValueError("指数は一覧から選んでください")
        return INDEX_PRESETS[c]
    if kind == "fx":
        if c not in FX_PAIRS:
            raise ValueError("通貨ペアは一覧から選んでください")
        return Asset("fx", c, f"{c}=X", f"{c[:3]}/{c[3:]}", "JPY", 1, 0.01)
    if kind == "fund":
        if not re.match(r"^F\d+$", c):
            raise ValueError("投資信託は取り込み済みの一覧から選んでください")
        # 基準価額は1万口あたり。1口単位で売買する
        return Asset("fund", c, f"FUND:{c}", c, "JPY", 0.0001)
    raise ValueError("資産の種類が正しくありません")
