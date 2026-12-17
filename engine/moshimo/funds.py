"""投資信託の基準価額 CSV の取り込みと保存。

データは利用者がブラウザでダウンロードした CSV だけ。協会サイト等へ自動アクセスはしない
（投信総合検索ライブラリーは自動取得を禁止しているため）。
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

import pandas as pd

PRICE_KEYS = ("基準価額", "価額", "NAV", "nav", "終値")
DIST_KEYS = ("分配金",)
_JP_DATE = re.compile(r"^\s*(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日\s*$")


@dataclass
class ParsedFund:
    nav: pd.Series
    distribution: pd.Series
    columns: list[str]


class NeedMapping(Exception):
    def __init__(self, columns: list[str], preview: list[list[str]]):
        super().__init__("列を判定できませんでした。日付と基準価額の列を選んでください")
        self.columns = columns
        self.preview = preview


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp932"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("文字コードを判定できませんでした（UTF-8 か Shift_JIS の CSV を選んでください）")


def _date(v: str) -> pd.Timestamp | None:
    v = (v or "").strip()
    if not v:
        return None
    m = _JP_DATE.match(v)
    if m:
        return pd.Timestamp(int(m[1]), int(m[2]), int(m[3]))
    if not re.match(r"^\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}$", v) and not re.match(r"^\d{8}$", v):
        return None
    try:
        return pd.Timestamp(v.replace(".", "-"))
    except (ValueError, TypeError):
        return None


def _num(v: str) -> float | None:
    v = (v or "").strip().replace(",", "").replace("円", "")
    if v in ("", "-", "－", "—"):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def parse_fund_csv(data: bytes, mapping: dict | None = None) -> ParsedFund:
    rows = [r for r in csv.reader(io.StringIO(_decode(data))) if any(c.strip() for c in r)]
    if not rows:
        raise ValueError("CSV が空です")
    header = [h.strip() for h in rows[0]]
    body = rows[1:]
    if not body:
        raise ValueError("基準価額の行が見つかりませんでした")

    if mapping:
        try:
            di = header.index(mapping["date"])
            pi = header.index(mapping["price"])
            dist = mapping.get("distribution")
            xi = header.index(dist) if dist else None
        except ValueError:
            raise ValueError("指定された列が CSV にありません") from None
    else:
        pi = next((i for i, h in enumerate(header) if any(k in h for k in PRICE_KEYS)), None)
        xi = next((i for i, h in enumerate(header) if any(k in h for k in DIST_KEYS)), None)
        sample = body[:20]
        di = next((i for i in range(len(header)) if sample and sum(_date(r[i]) is not None for r in sample if i < len(r)) >= max(1, len(sample) // 2)), None)
        if pi is None or di is None:
            raise NeedMapping(header, [r[: len(header)] for r in body[:5]])

    nav: dict[pd.Timestamp, float] = {}
    dist_v: dict[pd.Timestamp, float] = {}
    for r in body:
        if max(di, pi) >= len(r):
            continue
        d, p = _date(r[di]), _num(r[pi])
        if d is None or p is None or p <= 0:
            continue  # 注記行・欠損は飛ばす
        nav[d] = p  # 重複は後勝ち
        dist_v[d] = (_num(r[xi]) or 0.0) if xi is not None and xi < len(r) else 0.0
    if not nav:
        raise ValueError("基準価額の行が見つかりませんでした")
    s = pd.Series(nav, dtype=float).sort_index()
    x = pd.Series(dist_v, dtype=float).reindex(s.index).fillna(0.0)
    return ParsedFund(s, x, header)
