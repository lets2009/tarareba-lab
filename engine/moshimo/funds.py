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
    v = re.split(r"[\sT]", v, maxsplit=1)[0]  # Excel で保存し直すと「2024/01/04 0:00」になる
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


_PRICE_EXCLUDE = ("再投資", "前日比", "騰落", "前日", "累計")
_DIST_EXCLUDE = ("再投資", "累計")


def _header_index(rows: list[list[str]]) -> int:
    """表の上にタイトル行などがあっても、見出し行の位置を見つける。"""
    for i, r in enumerate(rows[:20]):
        if any(_date(c) is not None for c in r):
            return max(i - 1, 0)
    for i, r in enumerate(rows[:20]):
        if any(k in c for c in r for k in PRICE_KEYS):
            return i
    return 0


def _pick(header: list[str], keys, exclude) -> list[int]:
    return [i for i, h in enumerate(header) if any(k in h for k in keys) and not any(x in h for x in exclude)]


def parse_fund_csv(data: bytes, mapping: dict | None = None) -> ParsedFund:
    rows = [r for r in csv.reader(io.StringIO(_decode(data))) if any(c.strip() for c in r)]
    if not rows:
        raise ValueError("CSV が空です")
    hi = _header_index(rows)
    header = [h.strip() for h in rows[hi]]
    body = rows[hi + 1 :]
    if not body:
        raise ValueError("基準価額の行が見つかりませんでした")
    width = max(len(header), *(len(r) for r in body[:50]))
    header += [""] * (width - len(header))

    def need() -> NeedMapping:
        return NeedMapping(header, [(r + [""] * width)[:width] for r in body[:5]])

    if mapping:
        try:
            di = header.index(mapping["date"])
            pi = header.index(mapping["price"])
            dist = mapping.get("distribution")
            xi = header.index(dist) if dist else None
        except ValueError:
            raise ValueError("指定された列が CSV にありません") from None
    else:
        prices = _pick(header, PRICE_KEYS, _PRICE_EXCLUDE)
        if len(prices) > 1:
            first = [i for i in prices if header[i].startswith("基準価額")]
            prices = first if len(first) == 1 else prices
        dists = _pick(header, DIST_KEYS, _DIST_EXCLUDE)
        sample = body[:20]
        di = next((i for i in range(width) if sample and sum(_date(r[i]) is not None for r in sample if i < len(r)) >= max(1, len(sample) // 2)), None)
        if len(prices) != 1 or di is None or len(dists) > 1:
            raise need()
        pi = prices[0]
        xi = dists[0] if dists else None
        if xi is not None:
            vals = [_num(r[xi]) for r in body if xi < len(r)]
            pos = sum(1 for v in vals if v and v > 0)
            if vals and pos * 2 >= len(vals) and len(vals) >= 2:
                raise need()  # ほぼ毎日入っている列は分配金ではない可能性が高い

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


class FundExists(Exception):
    """同じ名前のファンドが既にある（置き換えるには overwrite=True）。"""


class FundStore:
    """取り込んだ投信の保存（利用者PC内の SQLite）。"""

    def __init__(self, db_path):
        import sqlite3
        from pathlib import Path

        self._sqlite3 = sqlite3
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS funds(id TEXT PRIMARY KEY, seq INTEGER, name TEXT UNIQUE, source TEXT, imported_at TEXT)")
            c.execute("CREATE TABLE IF NOT EXISTS fund_prices(id TEXT, date TEXT, nav REAL, distribution REAL, PRIMARY KEY(id, date))")

    def _conn(self):
        return self._sqlite3.connect(self.db_path)

    def _info(self, c, fid: str) -> dict:
        name, source = c.execute("SELECT name, source FROM funds WHERE id=?", (fid,)).fetchone()
        start, end, rows, dists = c.execute(
            "SELECT MIN(date), MAX(date), COUNT(*), SUM(distribution > 0) FROM fund_prices WHERE id=?", (fid,)
        ).fetchone()
        return {"id": fid, "name": name, "source": source, "start": start, "end": end, "rows": rows, "distributions": int(dists or 0)}

    def save(self, name: str, parsed: ParsedFund, source: str, overwrite: bool = False) -> dict:
        from datetime import datetime

        name = (name or "").strip() or "名称未設定の投信"
        with self._conn() as c:
            row = c.execute("SELECT id FROM funds WHERE name=?", (name,)).fetchone()
            if row and not overwrite:
                raise FundExists(f"「{name}」は取り込み済みです")
            if row:
                fid = row[0]
                c.execute("UPDATE funds SET source=?, imported_at=? WHERE id=?", (source, datetime.now().isoformat(timespec="seconds"), fid))
            else:
                seq = (c.execute("SELECT COALESCE(MAX(seq), 0) FROM funds").fetchone()[0]) + 1
                fid = f"F{seq}"
                c.execute("INSERT INTO funds VALUES (?,?,?,?,?)", (fid, seq, name, source, datetime.now().isoformat(timespec="seconds")))
            c.execute("DELETE FROM fund_prices WHERE id=?", (fid,))
            c.executemany(
                "INSERT INTO fund_prices VALUES (?,?,?,?)",
                [(fid, d.date().isoformat(), float(v), float(parsed.distribution.get(d, 0.0))) for d, v in parsed.nav.items()],
            )
            return self._info(c, fid)

    def list(self) -> list[dict]:
        with self._conn() as c:
            ids = [r[0] for r in c.execute("SELECT id FROM funds ORDER BY seq")]
            return [self._info(c, i) for i in ids]

    def name(self, fid: str) -> str | None:
        with self._conn() as c:
            row = c.execute("SELECT name FROM funds WHERE id=?", (fid,)).fetchone()
        return row[0] if row else None

    def delete(self, fid: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM fund_prices WHERE id=?", (fid,))
            c.execute("DELETE FROM funds WHERE id=?", (fid,))

    def get(self, fid: str, start, end, reinvest: bool) -> pd.DataFrame:
        from .data import DataUnavailable

        with self._conn() as c:
            rows = c.execute("SELECT date, nav, distribution FROM fund_prices WHERE id=? ORDER BY date", (fid,)).fetchall()
        if not rows:
            raise DataUnavailable("ファンドが見つかりません（取り込み直してください）", "not_found")
        df = pd.DataFrame(rows, columns=["date", "nav", "dist"])
        df.index = pd.DatetimeIndex(pd.to_datetime(df.pop("date")))
        nav = df["nav"].astype(float)
        if reinvest:
            # 決算日（分配落ち後の基準価額 NAV_d）より前の価格に NAV_d/(NAV_d+D) を掛ける
            step = pd.Series(1.0, index=df.index)
            has = df["dist"] > 0
            step[has] = nav[has] / (nav[has] + df["dist"][has])
            factor = step[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
            nav = nav * factor
        out = pd.DataFrame({"open": nav, "high": nav, "low": nav, "close": nav})
        out = out.loc[(out.index.date >= start) & (out.index.date <= end)]
        if out.empty:
            raise DataUnavailable("指定した期間にこのファンドのデータがありません", "not_found")
        out.attrs["stale"] = False
        return out
