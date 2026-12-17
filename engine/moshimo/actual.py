"""実際の売買 vs もしも（①実際の成績 ②もしも指数だったら ③もしも売らなかったら）。

価格は配当を含めない終値（Yahoo の終値は分割調整済み）。取引の株数は「今の株数単位」に直す
（取引日より後の分割比率を掛ける）。米国株・米国指数は USDJPY で円換算する。
"""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from .data import DataUnavailable, PriceStore, fix_price_anomalies, to_jpy
from .metrics import xirr
from .rakuten import ActualTrade
from .symbols import INDEX_PRESETS, Asset, resolve

BENCHMARKS: dict[str, Asset] = {
    "TOPIX": INDEX_PRESETS["TOPIX"],
    "N225": INDEX_PRESETS["N225"],
    "SPX": INDEX_PRESETS["SPX"],
    "ACWI": Asset("index", "ACWI", "ACWI", "全世界株（ACWI）", "USD", 0.001),
}
EPS = 1e-9
MAX_POINTS = 1500  # 推移グラフの点数の上限（超えたら週ごとにまとめる）


@dataclass(eq=False)
class _Sym:
    market: str
    code: str
    name: str
    asset: Asset | None = None
    close: pd.Series | None = None  # 円・分割調整済み
    local: pd.Series | None = None  # 現地通貨（約定単価との照合用）
    splits: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    held: float = 0.0
    cost: float = 0.0
    realized: float = 0.0
    wins: int = 0
    losses: int = 0
    oversold: int = 0
    unit_steps: list = field(default_factory=list)  # 株価が取れないときの評価単価（約定ごと、以後その単価で評価）

    @property
    def price_ok(self) -> bool:
        return self.close is not None and not self.close.empty


def _jpy(df: pd.DataFrame, asset: Asset, usdjpy: pd.Series | None) -> pd.DataFrame:
    if asset.currency != "USD":
        return df
    if usdjpy is None:
        raise DataUnavailable("ドル円レートを取得できませんでした", "not_found")
    return to_jpy(df, usdjpy)


def _factor(splits: pd.Series, d: date, today: date) -> float:
    f = 1.0
    for sd, ratio in splits.items():
        if d < sd.date() <= today:
            f *= ratio
    return f


def _asof(s: pd.Series, d: date) -> float | None:
    """d 以前で最後の値（d より前に無ければ d 以降で最初の値）。"""
    ts = pd.Timestamp(d)
    before = s.loc[:ts]
    if len(before):
        return float(before.iloc[-1])
    after = s.loc[ts:]
    return float(after.iloc[0]) if len(after) else None


def analyze(store: PriceStore, trades: list[ActualTrade], benchmark: str, today: date) -> dict:
    if not trades:
        raise ValueError("取引が見つかりませんでした")
    if benchmark not in BENCHMARKS:
        raise ValueError("比べる指数が正しくありません")
    trades = sorted(trades, key=lambda t: (t.date, t.side != "buy"))
    start = trades[0].date
    notes: list[str] = []
    flags = {"stale": False}

    # --- 銘柄ごとの株価・分割
    syms: dict[tuple[str, str], _Sym] = {}
    for t in trades:
        syms.setdefault((t.market, t.code), _Sym(t.market, t.code, t.name))
    no_price, no_split, mismatch = [], [], []

    # ドル円は最初に1回だけ取る（銘柄ごとに別の期間で取り合うと、キャッシュの置き換えが競合するため）
    usdjpy = None
    if any(k[0] == "us" for k in syms) or BENCHMARKS[benchmark].currency == "USD":
        try:
            fx = store.get(resolve("fx", "USDJPY"), start, today, False)
            flags["stale"] |= bool(fx.attrs.get("stale"))
            usdjpy = fx["close"]
        except DataUnavailable:
            usdjpy = None

    def load(key: tuple[str, str], s: _Sym) -> tuple[bool, bool]:
        """(古いデータを使った, 分割が取れなかった)。例外は銘柄ごとに閉じ込める。"""
        first = next(t.date for t in trades if (t.market, t.code) == key)
        try:
            s.asset = resolve("jp_stock" if s.market == "jp" else "us_stock", s.code)
            px = store.get(s.asset, first, today, False)
            s.local = px["close"]
            s.close = _jpy(px, s.asset, usdjpy)["close"]
            s.splits, failed = store.splits(s.asset)
            return bool(px.attrs.get("stale")), failed
        except Exception:  # 上場廃止・コード不正・保存先の一時的なロックなど
            s.close = None
            return False, False

    # 銘柄が多いと1件ずつでは時間がかかるので並行して取得する
    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(lambda kv: load(*kv), syms.items()))
    for s, (stale, failed) in zip(syms.values(), results):
        flags["stale"] |= stale
        if failed and s.price_ok:
            no_split.append(f"{s.name}（{s.code}）")

    # 約定単価と株価が大きく違う銘柄（コードの再利用・分割の取り漏れなど）は、株価を使わない
    for s in syms.values():
        if not s.price_ok:
            continue
        for t in trades:
            if (t.market, t.code) != (s.market, s.code):
                continue
            ref = _asof(s.local, t.date)
            f = _factor(s.splits, t.date, today)
            if ref and not 0.6 < (t.price / f) / ref < 1.6:
                mismatch.append(s)
                s.close, s.splits = None, pd.Series(dtype=float)
                break
    no_price.extend(f"{s.name}（{s.code}）" for s in syms.values() if not s.price_ok and s not in mismatch)

    # --- ① 実際の成績（移動平均法）と ③ 売らなかったら
    not_sold = []
    events: dict[date, list[tuple[_Sym, float]]] = defaultdict(list)  # 日付 → (銘柄, 株数の増減)
    cash_events: dict[date, float] = defaultdict(float)
    for t in trades:
        s = syms[(t.market, t.code)]
        f = _factor(s.splits, t.date, today) if s.price_ok else 1.0
        q = t.qty * f
        if q:
            s.unit_steps.append((t.date, t.amount_jpy / q))
        if t.side == "buy":
            s.held += q
            s.cost += t.amount_jpy
            events[t.date].append((s, q))
            cash_events[t.date] -= t.amount_jpy
            continue
        matched = min(q, s.held)
        if q > s.held + EPS:
            s.oversold += 1
        if matched > EPS:
            avg = s.cost / s.held
            pnl = t.amount_jpy * matched / q - avg * matched
            s.realized += pnl
            s.cost -= avg * matched
            s.held -= matched
            if s.held < EPS:
                s.held, s.cost = 0.0, 0.0
            s.wins += pnl > 0
            s.losses += pnl <= 0
        events[t.date].append((s, -matched))
        # 記録より多く売った分（期間前の買い・入庫など）は取得額が分からないので、比較の現金にも入れない
        cash_events[t.date] += t.amount_jpy * matched / q if matched > EPS else 0.0
        latest = float(s.close.iloc[-1]) if s.price_ok else None
        value_now = q * latest if latest is not None else None
        not_sold.append(
            {"date": t.date.isoformat(), "code": s.code, "name": s.name, "market": s.market, "qty": t.qty, "proceeds": t.amount_jpy, "value_now": value_now, "diff": None if value_now is None else value_now - t.amount_jpy}
        )
    not_sold.sort(key=lambda x: (x["diff"] is None, -(x["diff"] or 0)))

    by_symbol = []
    for s in syms.values():
        latest = float(s.close.iloc[-1]) if s.price_ok else None
        if s.held < EPS:
            unreal = 0.0
        else:
            unreal = s.held * latest - s.cost if latest is not None else None
        by_symbol.append(
            {"code": s.code, "name": s.name, "market": s.market, "realized": s.realized, "unrealized": unreal, "total": None if unreal is None else s.realized + unreal,
             "wins": s.wins, "losses": s.losses, "held_qty": s.held, "price_ok": s.price_ok}
        )
    by_symbol.sort(key=lambda x: -(x["total"] if x["total"] is not None else x["realized"]))

    # --- 日々の評価（実際）
    days = pd.bdate_range(start, today)
    days = days.union(pd.DatetimeIndex([pd.Timestamp(d) for d in events]))
    held_df = pd.DataFrame(0.0, index=days, columns=range(len(syms)))
    sym_list = list(syms.values())
    idx_of = {id(s): i for i, s in enumerate(sym_list)}
    for d, evs in events.items():
        for s, dq in evs:
            held_df.loc[pd.Timestamp(d):, idx_of[id(s)]] += dq
    value = pd.Series(0.0, index=days)
    for i, s in enumerate(sym_list):
        if s.price_ok:
            p = s.close.reindex(days.union(s.close.index)).ffill().bfill().reindex(days)
        else:
            steps = pd.Series({pd.Timestamp(d): u for d, u in s.unit_steps})
            steps = steps.groupby(level=0).last()
            p = steps.reindex(days.union(steps.index)).ffill().bfill().reindex(days)
        value += held_df[i].clip(lower=0) * p
    # --- ② もしも指数だったら
    b = BENCHMARKS[benchmark]
    try:
        bpx = store.get(b, start, today, False)
    except DataUnavailable as e:
        raise DataUnavailable(f"比べる指数（{b.name}）の価格を取得できませんでした: {e}", e.kind) from None
    flags["stale"] |= bool(bpx.attrs.get("stale"))
    bpx, fixes = fix_price_anomalies(bpx, split_fix=True)
    notes.extend(f"{b.name}: {n}" for n in fixes)
    bclose = _jpy(bpx, b, usdjpy)["close"]
    b_start = bclose.index[0].date()
    t0 = max(start, b_start)
    if t0 > start:
        notes.append(f"{b.name} は {b_start.isoformat()} からしかデータがないため、それより前は比べられない期間として、{t0.isoformat()} 時点の評価額から比べています。")
    cmp_days = days[days >= pd.Timestamp(t0)]
    bp = bclose.reindex(cmp_days.union(bclose.index)).ffill().bfill().reindex(cmp_days)
    # 比較開始日より前の取引は、開始日時点の評価額 v0 にまとめて、両方ともそこから始める（開始日当日の取引も v0 に含む）
    v0 = float(value.loc[cmp_days[0]]) if t0 > start else 0.0
    in_cmp = lambda dd: dd in cash_events and (dd > t0 or t0 == start)  # noqa: E731
    units = v0 / float(bp.iloc[0]) if v0 else 0.0
    a_cash = b_cash = 0.0
    a_flows: list[tuple[date, float]] = [(t0, -v0)] if v0 else []
    b_flows: list[tuple[date, float]] = list(a_flows)
    short = 0
    a_vals, b_vals = [], []
    for d in cmp_days:
        dd = d.date()
        p = float(bp.loc[d])
        if in_cmp(dd):
            flow = cash_events[dd]  # 同じ日の買いと売りは相殺した金額で指数を売買
            a_cash += flow
            a_flows.append((dd, flow))
            if flow < 0:
                units += -flow / p
                got = flow
            else:
                want = flow / p
                if want > units + EPS:
                    short += 1
                    want = units
                units -= want
                got = want * p
            b_cash += got
            b_flows.append((dd, got))
        a_vals.append(float(value.loc[d]) + a_cash - v0)
        b_vals.append(units * p + b_cash - v0)
    actual_cmp = pd.Series(a_vals, index=cmp_days)
    bench_cmp = pd.Series(b_vals, index=cmp_days)
    if short:
        notes.append(f"指数側の持ち分が足りず、売却額の全額を受け取れなかった日が {short} 日あります（指数が値下がりした後に大きく売った場合）。")
    end_d = cmp_days[-1].date()
    actual_x = xirr([*a_flows, (end_d, float(value.iloc[-1]))])
    bench_x = xirr([*b_flows, (end_d, units * float(bp.iloc[-1]))])

    # --- 注記
    if no_price:
        notes.append("株価が取れない銘柄（上場廃止・コード変更など）: " + "、".join(no_price) + "。実現損益は計算していますが、含み損益と「売らなかったら」は出せません。保有中の評価は最後の約定単価で置いています。")
    if no_split:
        notes.append("株式分割の情報が取れなかった銘柄: " + "、".join(no_split) + "。分割をまたぐ株数がずれている可能性があります。")
    if mismatch:
        notes.append("約定単価と株価が大きく違う銘柄: " + "、".join(f"{s.name}（{s.code}）" for s in mismatch) + "。銘柄コードの再利用や分割の取り漏れの可能性があるため、株価を使わず、株価が取れない銘柄と同じ扱いにしました。")
    over = [f"{s.name}（{s.code}）" for s in syms.values() if s.oversold]
    if over:
        notes.append("記録より多く売っている銘柄: " + "、".join(over) + "。取引履歴の期間より前に買った株や、移管・入庫の株と思われます。多い分の損益は計算していません。")
    if flags["stale"]:
        notes.append("通信できなかったため、保存済みのデータで計算しました（最新の価格が反映されていない可能性があります）。")
    notes.append("配当金は実際・指数とも含めていません。指数側には手数料・税金をかけていません。損益は移動平均法で計算しているため、楽天証券の表示と少し違う場合があります。")

    curve = pd.DataFrame({"a": actual_cmp, "b": bench_cmp})
    if len(curve) > MAX_POINTS:
        curve = curve.resample("W").last().dropna()
    sells = sum(s.wins + s.losses for s in syms.values())
    wins = sum(s.wins for s in syms.values())
    return {
        "summary": {
            "actual_pnl": float(actual_cmp.iloc[-1]),
            "bench_pnl": float(bench_cmp.iloc[-1]),
            "diff": float(actual_cmp.iloc[-1] - bench_cmp.iloc[-1]),
            "actual_xirr": actual_x,
            "bench_xirr": bench_x,
            "win_rate": wins / sells if sells else None,
            "sells": sells,
            "invested": float(sum(t.amount_jpy for t in trades if t.side == "buy")),
            "realized": float(sum(s.realized for s in syms.values())),
            "compare_start": t0.isoformat(),
        },
        "curve": [[d.date().isoformat(), round(float(a), 2), round(float(bv), 2)] for d, a, bv in curve.itertuples()],
        "by_symbol": by_symbol,
        "not_sold": not_sold,
        "not_sold_total": float(sum(x["diff"] for x in not_sold if x["diff"] is not None)),
        "notes": notes,
        "benchmark_name": b.name,
        "period": [start.isoformat(), today.isoformat()],
        "trade_count": len(trades),
    }
