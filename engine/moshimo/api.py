"""renderer から呼ばれる HTTP API（127.0.0.1 のみ・トークン必須）。"""

from __future__ import annotations

import base64
import dataclasses
import hmac
from datetime import date
from typing import Literal

import pandas as pd
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__
from .actual import analyze
from .rakuten import parse_rakuten
from .funds import FundExists, FundStore, NeedMapping, parse_fund_csv
from .data import DataUnavailable, PriceStore, fix_price_anomalies, to_jpy
from .metrics import compute_metrics, drawdown
from .plans import simulate_dca, simulate_rebalance
from .sim import SimConfig, SimResult, simulate
from .strategies import STRATEGIES, build_target, buy_and_hold, resolve_params
from .symbols import FX_PAIRS, INDEX_PRESETS, Asset, resolve

DISCLAIMER = (
    "本ソフトは過去データによる検証ツールであり、投資助言ではありません。"
    "検証結果は将来の成果を保証しません。投資判断はご自身の責任で行ってください。"
    "価格データは Yahoo Finance から利用者のPCで取得しており、個人利用の範囲でお使いください。"
)


class AssetIn(BaseModel):
    kind: str
    code: str
    weight: float = 1.0


class BacktestIn(BaseModel):
    assets: list[AssetIn] = Field(min_length=1, max_length=5)
    start: date
    end: date
    adjusted: bool = True
    strategy: str
    params: dict = {}
    initial_cash: float = Field(1_000_000, ge=0)
    commission_rate: float = Field(0.0, ge=0, le=0.1)
    commission_fixed: float = Field(0.0, ge=0)
    spread_pips: float = Field(0.2, ge=0)
    leverage: float = Field(1.0, ge=1, le=25)
    direction: Literal["long", "short", "both"] = "long"
    use_lot: bool = True
    currency: Literal["JPY", "LOCAL"] = "JPY"


class FundImportIn(BaseModel):
    filename: str = ""
    content_b64: str
    name: str | None = None
    mapping: dict | None = None
    overwrite: bool = False


class UploadFile(BaseModel):
    filename: str = ""
    content_b64: str


class ActualIn(BaseModel):
    files: list[UploadFile] = Field(min_length=1, max_length=10)
    benchmark: Literal["N225", "TOPIX", "SPX", "ACWI"] = "N225"


class BadRequest(Exception):
    pass


def _series(s: pd.Series) -> list:
    return [[d.date().isoformat(), None if pd.isna(v) else round(float(v), 6)] for d, v in s.items()]


FUND_UNIT = 10000  # 基準価額は1万口あたり。内部の数量は1万口単位


def _trade(t, names: dict[str, str], default_name: str, kinds: dict[str, str], default_kind: str) -> dict:
    d = dataclasses.asdict(t)
    for k in ("entry_date", "exit_date"):
        d[k] = d[k].isoformat() if d[k] else None
    d["name"] = names.get(d["symbol"], d["symbol"]) if d["symbol"] else default_name
    if kinds.get(d["symbol"], default_kind) == "fund":
        d["qty"] = round(d["qty"] * FUND_UNIT)
        d["qty_unit"] = "口"
        d["price_unit"] = "1万口あたり"
    return d


def create_app(store: PriceStore, token: str, funds: FundStore | None = None) -> FastAPI:
    app = FastAPI(title="moshimo-engine", version=__version__)
    funds = funds or FundStore(store.db_path.parent / "funds.db")
    expected = f"Bearer {token}".encode()

    @app.middleware("http")
    async def auth(request: Request, call_next):
        got = request.headers.get("authorization", "").encode()
        if not hmac.compare_digest(got, expected):
            return JSONResponse({"error": "認証に失敗しました"}, status_code=401)
        return await call_next(request)

    # CORS は認証より外側（プリフライトはトークンなしで通す）
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST", "DELETE"], allow_headers=["authorization", "content-type"])

    @app.exception_handler(BadRequest)
    @app.exception_handler(ValueError)
    async def bad(_req, exc):
        return JSONResponse({"error": str(exc)}, status_code=400)

    @app.exception_handler(DataUnavailable)
    async def unavailable(_req, exc: DataUnavailable):
        return JSONResponse({"error": str(exc)}, status_code=503 if exc.kind == "offline" else 404)

    @app.get("/health")
    def health():
        return {"ok": True, "version": __version__}

    @app.get("/meta")
    def meta():
        return {
            "strategies": [
                {"key": s.key, "name_ja": s.name_ja, "description_ja": s.description_ja, "kind": s.kind, "params": [dataclasses.asdict(p) for p in s.params]}
                for s in STRATEGIES.values()
            ],
            "index_presets": [{"code": a.code, "name": a.name} for a in INDEX_PRESETS.values()],
            "fx_pairs": FX_PAIRS,
            "disclaimer": DISCLAIMER,
        }

    @app.post("/backtest")
    def backtest(req: BacktestIn):
        return run_backtest(store, req, funds)

    @app.post("/funds/import")
    def fund_import(req: FundImportIn):
        try:
            data = base64.b64decode(req.content_b64)
        except Exception:
            raise BadRequest("ファイルを読み込めませんでした") from None
        try:
            parsed = parse_fund_csv(data, req.mapping)
        except NeedMapping as e:
            return JSONResponse({"need_mapping": True, "error": str(e), "columns": e.columns, "preview": e.preview}, status_code=422)
        name = req.name or req.filename.rsplit(".", 1)[0]
        try:
            return funds.save(name, parsed, req.filename, overwrite=req.overwrite)
        except FundExists as e:
            return JSONResponse({"exists": True, "error": f"{e}。置き換えますか？", "name": name}, status_code=409)

    @app.post("/actual/analyze")
    def actual_analyze(req: ActualIn):
        # 取引履歴は保存もログ出力もしない（この関数の中だけで使う）
        files = []
        for f in req.files:
            try:
                files.append((f.filename, base64.b64decode(f.content_b64)))
            except Exception:
                raise BadRequest("ファイルを読み込めませんでした") from None
        hist = parse_rakuten(files)
        out = analyze(store, hist.trades, req.benchmark, date.today())
        out["notes"] = hist.notes + out["notes"]
        return out

    @app.get("/funds")
    def fund_list():
        return {"funds": funds.list()}

    @app.delete("/funds/{fid}")
    def fund_delete(fid: str):
        funds.delete(fid)
        return {"ok": True}

    return app


def _load(store: PriceStore, asset: Asset, req: BacktestIn, notes: list[str], flags: dict, funds: FundStore | None = None) -> pd.DataFrame:
    if asset.kind == "fund":
        px = funds.get(asset.code, req.start, req.end, reinvest=req.adjusted)
        if not req.adjusted:
            notes.append(f"{asset.name}: 分配金を含まない基準価額で計算しています。")
        return px
    try:
        px = store.get(asset, req.start, req.end, req.adjusted)
    except DataUnavailable as e:
        if e.kind == "not_found":
            raise DataUnavailable(f"{e}（{asset.code}）", e.kind) from None
        raise
    flags["stale"] |= bool(px.attrs.get("stale"))
    # 分割の取り漏れ補正は指数・ETF だけ（個別株の本物の急騰を書き換えないため）
    px, fixes = fix_price_anomalies(px, split_fix=asset.kind == "index")
    notes.extend(f"{asset.name}: {n}" for n in fixes)
    if asset.currency == "USD" and req.currency == "JPY":
        fx = store.get(resolve("fx", "USDJPY"), req.start, req.end, False)
        flags["stale"] |= bool(fx.attrs.get("stale"))
        px = to_jpy(px, fx["close"])
        if "米ドル建ての価格はドル円レートで円換算しています（為替の変動を含みます）。" not in notes:
            notes.append("米ドル建ての価格はドル円レートで円換算しています（為替の変動を含みます）。")
    return px


def unit_for(asset: Asset, use_lot: bool) -> float:
    """売買単位。株は単元株を考慮しないとき1株単位。指数は理論値なので常に最小単位。"""
    if asset.kind in ("jp_stock", "us_stock"):
        return asset.lot if use_lot else 1
    return asset.lot


def run_backtest(store: PriceStore, req: BacktestIn, funds: FundStore | None = None) -> dict:
    if req.start >= req.end:
        raise BadRequest("開始日は終了日より前にしてください")
    sdef = STRATEGIES.get(req.strategy)
    if sdef is None:
        raise BadRequest("戦略が正しくありません")
    if req.strategy != "rebalance" and len(req.assets) != 1:
        raise BadRequest("複数の銘柄を指定できるのは定期リバランスだけです")
    assets = [resolve(a.kind, a.code) for a in req.assets]
    for i, a in enumerate(assets):
        if a.kind == "fund":
            n = funds.name(a.code) if funds else None
            if n is None:
                raise DataUnavailable("ファンドが見つかりません（取り込み直してください）", "not_found")
            assets[i] = dataclasses.replace(a, name=n)
    currencies = {a.currency for a in assets}
    if req.currency == "LOCAL" and len(currencies) > 1:
        raise BadRequest("通貨の異なる銘柄を組み合わせるときは、円表示だけ使えます")
    display_currency = "USD" if req.currency == "LOCAL" and currencies == {"USD"} else "JPY"
    names = {a.code: a.name for a in assets}
    notes: list[str] = []
    flags = {"stale": False}
    pxs = {a.code: _load(store, a, req, notes, flags, funds) for a in assets}
    if any(len(p) < 2 for p in pxs.values()):
        raise BadRequest("検証期間のデータが足りません（期間を広げてください）")

    a0 = assets[0]
    px0 = pxs[a0.code]
    lot = (lambda a: unit_for(a, req.use_lot))
    is_fx = a0.kind == "fx"
    out: dict = {}

    if sdef.kind == "signal":
        target = build_target(req.strategy, px0, req.params)
        if is_fx and req.direction == "short":
            target = target.clip(upper=0)
        allow_short = is_fx and req.direction in ("short", "both")
        spread = req.spread_pips * (a0.pip or 0) if is_fx else 0.0
        cfg = SimConfig(req.initial_cash, lot(a0), req.commission_rate, req.commission_fixed, spread, req.leverage if is_fx else 1.0, allow_short)
        res: SimResult = simulate(px0, target, cfg)
        bench = simulate(px0, buy_and_hold(px0), dataclasses.replace(cfg, leverage=1.0, allow_short=False))
        invested = req.initial_cash
        metrics = compute_metrics(res.equity, res.trades, invested)
        if res.skipped_for_cash:
            notes.append(f"資金不足で約定しなかった回数: {res.skipped_for_cash} 回")
        if res.liquidated_on:
            notes.append(f"{res.liquidated_on.isoformat()} に評価額が0以下になったため、ロスカットとして全決済しました。")
        if is_fx:
            notes.append("スワップポイントは考慮していません。")
    elif req.strategy == "dca":
        p = resolve_params("dca", req.params)
        res = simulate_dca(px0, p["monthly"], int(p["day"]), lot(a0), initial_cash=req.initial_cash)
        if res.equity.iloc[-1] == 0 and not res.trades:
            raise BadRequest("積立額では1単元も買えませんでした（単元株の設定を確認してください）")
        invested = float(res.invested.iloc[-1])
        metrics = compute_metrics(res.equity, res.trades, invested, cashflows=res.cashflows)
        bench = simulate(px0, buy_and_hold(px0), SimConfig(invested, lot(a0)))
        out["invested"] = _series(res.invested)
        notes.append("積立では手数料を計算していません。比較の「買い持ち」は同じ総額を最初に一括で買った場合です。")
    else:  # rebalance
        p = resolve_params("rebalance", req.params)
        weights = {a.code: w.weight for a, w in zip(assets, req.assets)}
        res = simulate_rebalance(pxs, weights, p["freq"], req.initial_cash, {a.code: lot(a) for a in assets})
        invested = req.initial_cash
        metrics = compute_metrics(res.equity, res.trades, invested)
        px0 = px0.loc[res.equity.index[0]:]
        bench = simulate(px0, buy_and_hold(px0), SimConfig(req.initial_cash, lot(a0)))
        notes.append(f"リバランスでは手数料を計算していません。比較の「買い持ち」は {a0.name} だけを持ち続けた場合です。")

    bench_metrics = compute_metrics(bench.equity, bench.trades, invested)
    if flags["stale"]:
        notes.append("通信できなかったため、保存済みのデータで計算しました（最新の価格が反映されていない可能性があります）。")
    notes.append("税金は考慮していません（税引前）。")

    out.update(
        {
            "period": [res.period[0].isoformat(), res.period[1].isoformat()],
            "metrics": metrics,
            "benchmark_metrics": bench_metrics,
            "equity": _series(res.equity),
            "benchmark": _series(bench.equity),
            "drawdown": _series(drawdown(res.equity)),
            "price": _series(px0["close"]),
            "trades": [_trade(t, names, a0.name, {a.code: a.kind for a in assets}, a0.kind) for t in res.trades],
            "skipped_for_cash": res.skipped_for_cash,
            "liquidated_on": res.liquidated_on.isoformat() if res.liquidated_on else None,
            "stale": flags["stale"],
            "notes": notes,
            "asset_names": names,
            "display_currency": display_currency,
        }
    )
    return out
