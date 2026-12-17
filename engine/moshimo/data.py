"""価格データの取得・ローカルキャッシュ・円換算。"""

from __future__ import annotations

import sqlite3
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

import pandas as pd

from .symbols import Asset

COLS = ["open", "high", "low", "close"]
Downloader = Callable[[str, date, date, bool], pd.DataFrame]


class DataUnavailable(Exception):
    """価格データを用意できないとき。メッセージは利用者向けの日本語。"""

    def __init__(self, message: str, kind: str = "not_found"):
        super().__init__(message)
        self.kind = kind  # "not_found" | "offline"


NOT_FOUND = "銘柄が見つかりません"
OFFLINE = "価格を取得できませんでした（通信状態を確認してください）"


def _yahoo_reachable() -> bool:
    try:
        urllib.request.urlopen("https://query1.finance.yahoo.com", timeout=5)
        return True
    except urllib.error.HTTPError:
        return True  # 応答があれば通信はできている
    except Exception:
        return False


def yahoo_downloader(symbol: str, start: date, end: date, adjusted: bool) -> pd.DataFrame:
    import yfinance as yf

    raw = yf.Ticker(symbol).history(start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(), auto_adjust=adjusted, actions=False)
    if raw is None or raw.empty:
        if not _yahoo_reachable():
            raise ConnectionError("Yahoo Finance に接続できません")
        return pd.DataFrame(columns=COLS)
    df = raw.rename(columns=str.lower)[COLS]
    idx = df.index.tz_localize(None) if df.index.tz is not None else df.index
    df.index = pd.DatetimeIndex(idx.normalize())
    return df


class PriceStore:
    def __init__(self, db_path: Path, downloader: Downloader = yahoo_downloader):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.downloader = downloader
        with self._conn() as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS prices(symbol TEXT, adjusted INTEGER, date TEXT, open REAL, high REAL, low REAL, close REAL,"
                " PRIMARY KEY(symbol, adjusted, date))"
            )
            c.execute("CREATE TABLE IF NOT EXISTS ranges(symbol TEXT, adjusted INTEGER, start TEXT, end TEXT, PRIMARY KEY(symbol, adjusted))")

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _covered(self, sym: str, adj: int) -> tuple[date, date] | None:
        with self._conn() as c:
            row = c.execute("SELECT start, end FROM ranges WHERE symbol=? AND adjusted=?", (sym, adj)).fetchone()
        return (date.fromisoformat(row[0]), date.fromisoformat(row[1])) if row else None

    def _save(self, sym: str, adj: int, df: pd.DataFrame, start: date, end: date) -> None:
        cov = self._covered(sym, adj)
        new_start, new_end = (min(start, cov[0]), max(end, cov[1])) if cov else (start, end)
        rows = [(sym, adj, d.date().isoformat(), *map(float, r)) for d, r in zip(df.index, df[COLS].itertuples(index=False))]
        with self._conn() as c:
            c.executemany("INSERT OR REPLACE INTO prices VALUES (?,?,?,?,?,?,?)", rows)
            c.execute("INSERT OR REPLACE INTO ranges VALUES (?,?,?,?)", (sym, adj, new_start.isoformat(), new_end.isoformat()))

    def _load(self, sym: str, adj: int, start: date, end: date) -> pd.DataFrame:
        with self._conn() as c:
            rows = c.execute(
                "SELECT date, open, high, low, close FROM prices WHERE symbol=? AND adjusted=? AND date BETWEEN ? AND ? ORDER BY date",
                (sym, adj, start.isoformat(), end.isoformat()),
            ).fetchall()
        df = pd.DataFrame(rows, columns=["date", *COLS])
        df.index = pd.DatetimeIndex(pd.to_datetime(df.pop("date")))
        return df.astype(float)

    def get(self, asset: Asset, start: date, end: date, adjusted: bool) -> pd.DataFrame:
        sym, adj = asset.yahoo, int(adjusted)
        cov = self._covered(sym, adj)
        if cov is None:
            missing = [(start, end)]
        else:
            missing = []
            if start < cov[0]:
                missing.append((start, cov[0] - timedelta(days=1)))
            if end > cov[1]:
                missing.append((cov[1] + timedelta(days=1), end))
        stale = False
        for s, e in missing:
            try:
                df = self.downloader(sym, s, e, adjusted)
            except Exception:
                stale = True
                continue
            df = df[COLS].dropna() if len(df) else df
            self._save(sym, adj, df, s, e)
        out = self._load(sym, adj, start, end)
        if out.empty:
            if stale:
                raise DataUnavailable(OFFLINE, "offline")
            raise DataUnavailable(NOT_FOUND, "not_found")
        out.attrs["stale"] = stale
        return out


def to_jpy(df: pd.DataFrame, usdjpy: pd.Series) -> pd.DataFrame:
    rate = usdjpy.sort_index().reindex(df.index.union(usdjpy.index)).ffill().bfill().reindex(df.index)
    out = df.copy()
    for col in COLS:
        out[col] = df[col] * rate.values
    return out


_TOL = 0.015  # 整数分の1（または整数倍）からのずれの許容
_REVERT_WINDOW = 5  # この営業日数以内に元へ戻る急変は異常値として除く


def _split_factor(ratio: float) -> float | None:
    """前日比が 1/n または n（n=2..100 の整数）に近ければ ratio を返す。"""
    if ratio <= 0:
        return None
    inv = 1 / ratio if ratio < 1 else ratio
    n = round(inv)
    if n >= 2 and abs(inv / n - 1) <= _TOL:
        return ratio
    return None


def fix_price_anomalies(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """分割未反映の段差を補正し、数日で戻る桁違いの異常値を除く。

    Yahoo のデータは一部の ETF 等で分割が反映されていないことがあるため。
    """
    out = df.copy()
    notes: list[str] = []
    i = 1
    while i < len(out):
        c = out["close"].to_numpy()
        ratio = c[i] / c[i - 1] if c[i - 1] > 0 else 1.0
        if 0.5 <= ratio <= 2.0:
            i += 1
            continue
        # 桁違いに飛んで数日で元の水準へ戻るものは異常値
        back = None
        for j in range(i + 1, min(i + 1 + _REVERT_WINDOW, len(out))):
            if abs(c[j] / c[i - 1] - 1) <= 0.1:
                back = j
                break
        if back is not None:
            d0, d1 = out.index[i].date(), out.index[back - 1].date()
            out = out.drop(out.index[i:back])
            notes.append(f"価格データの異常値を除外しました（{d0.isoformat()}〜{d1.isoformat()}）。")
            continue
        f = _split_factor(ratio)
        if f is None:
            i += 1
            continue
        n = round(1 / f) if f < 1 else round(f)
        out.iloc[:i, out.columns.get_indexer(COLS)] *= f
        label = f"1:{n}" if f < 1 else f"{n}:1"
        notes.append(f"株式分割（{label}）が反映されていない価格を補正しました（{out.index[i].date().isoformat()}）。")
        i += 1
    return out, notes
