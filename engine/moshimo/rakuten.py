"""楽天証券の取引履歴 CSV（国内株式・米国株式）の読み込み。

利用者がブラウザでダウンロードしたファイルだけを読む。中身は保存もログ出力もしない。
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Literal

NOT_RAKUTEN = "楽天証券の取引履歴 CSV ではないようです（口座管理 → 取引履歴 → 国内株式／米国株式 で保存した CSV を選んでください）"


@dataclass(frozen=True)
class ActualTrade:
    date: date
    market: Literal["jp", "us"]
    code: str
    name: str
    side: Literal["buy", "sell"]
    qty: float
    price: float
    amount_jpy: float  # 手数料・税込みの受渡金額（円、常に正）


@dataclass
class ParsedHistory:
    trades: list[ActualTrade]
    notes: list[str]


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp932"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError(NOT_RAKUTEN)


def _num(v: str | None) -> float | None:
    v = (v or "").strip().replace(",", "")
    if v in ("", "-", "－"):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _date(v: str) -> date | None:
    try:
        y, m, d = (int(x) for x in (v or "").strip().split("/"))
        return date(y, m, d)
    except (ValueError, TypeError):
        return None


def _side(v: str) -> Literal["buy", "sell"] | None:
    v = (v or "").strip()
    return "buy" if v.startswith("買") else "sell" if v.startswith("売") else None


def _jp(r: dict, credit: list[int]) -> ActualTrade | None:
    if (r.get("信用区分") or "-").strip() not in ("-", ""):
        credit[0] += 1
        return None
    d, side = _date(r.get("約定日", "")), _side(r.get("売買区分", ""))
    qty, price, amount = _num(r.get("数量［株］")), _num(r.get("単価［円］")), _num(r.get("受渡金額［円］"))
    if d is None or side is None or not qty or price is None or amount is None:
        return None
    return ActualTrade(d, "jp", (r.get("銘柄コード") or "").strip(), (r.get("銘柄名") or "").strip(), side, qty, price, abs(amount))


def _us(r: dict, credit: list[int]) -> ActualTrade | None:
    if (r.get("信用区分") or "-").strip() not in ("-", ""):
        credit[0] += 1
        return None
    d, side = _date(r.get("約定日", "")), _side(r.get("売買区分", ""))
    qty, price = _num(r.get("数量［株］")), _num(r.get("単価［USドル］"))
    if d is None or side is None or not qty or price is None:
        return None
    amount = _num(r.get("受渡金額［円］"))
    if amount is None:  # ドル決済: 約定代金 ± 手数料・税 を為替レートで円換算
        gross, rate = _num(r.get("約定代金［USドル］")), _num(r.get("為替レート"))
        if gross is None or rate is None:
            return None
        cost = (_num(r.get("手数料［USドル］")) or 0.0) + (_num(r.get("税金［USドル］")) or 0.0)
        amount = (gross + cost if side == "buy" else gross - cost) * rate
    return ActualTrade(d, "us", (r.get("ティッカー") or "").strip().upper(), (r.get("銘柄名") or "").strip(), side, qty, price, abs(amount))


def parse_rakuten(files: list[tuple[str, bytes]]) -> ParsedHistory:
    merged: Counter[ActualTrade] = Counter()
    notes: list[str] = []
    credit = [0]
    fund_skipped = unknown = skipped = 0
    for _name, data in files:
        try:
            rows = list(csv.DictReader(io.StringIO(_decode(data))))
        except ValueError:
            unknown += 1
            continue
        head = rows[0].keys() if rows else []
        if "銘柄コード" in head and "売買区分" in head:
            conv = _jp
        elif "ティッカー" in head:
            conv = _us
        elif "ファンド名" in head:
            fund_skipped += 1
            continue
        else:
            unknown += 1
            continue
        before = credit[0]
        parsed = [conv(r, credit) for r in rows]
        skipped += sum(1 for t in parsed if t is None) - (credit[0] - before)
        counts = Counter(t for t in parsed if t is not None)
        # 期間が重なる別ファイル・同じファイルの選び直しで二重に数えない（ファイルごとの件数の多い方）
        for t, n in counts.items():
            merged[t] = max(merged[t], n)
    if fund_skipped:
        notes.append("投資信託は今回は対象外のため、投資信託の取引履歴は読み飛ばしました。")
    if credit[0]:
        notes.append(f"信用取引 {credit[0]} 件は対象外のため除きました。")
    if skipped:
        notes.append(f"読み取れなかった行 {skipped} 件を除きました（入出庫・現引など、買付／売付以外の取引）。記録より多く売っている銘柄があれば、これが原因のことがあります。")
    if unknown and merged:
        notes.append(f"楽天証券の取引履歴ではないファイル {unknown} 件を読み飛ばしました。")
    if not merged:
        if fund_skipped and not unknown:
            raise ValueError("投資信託は今回は対象外です。国内株式・米国株式の取引履歴 CSV を選んでください")
        raise ValueError(NOT_RAKUTEN)
    trades = sorted(merged.elements(), key=lambda t: (t.date, t.side != "buy", t.market, t.code))
    return ParsedHistory(trades, notes)
