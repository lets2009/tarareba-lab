# もしもバックテスト 第1弾 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 株・指数・FX の日足を自動取得し、7 種の戦略テンプレートでバックテストして結果を表示する Windows 向けフリーソフト（インストーラー＋自動更新付き）を作る。

**Architecture:** Python エンジン（データ取得・キャッシュ・計算・FastAPI）を PyInstaller で単体 exe 化し、Electron の main プロセスがサイドカーとして起動する。renderer（React+TS）は 127.0.0.1 のランダムポートへ起動ごとのトークン付き HTTP で問い合わせる。

**Tech Stack:** Python 3.12 / pandas / numpy / yfinance / FastAPI / uvicorn / pytest、Node 22 / Electron / electron-vite / React / TypeScript / electron-builder (NSIS) / electron-updater / Playwright

**Spec:** `docs/superpowers/specs/2026-12-17-moshimo-backtest-design.md`（第2弾＝投信CSV・楽天CSVは本計画の対象外）

## Global Constraints

- 対象 OS: Windows 10/11 x64。UI は日本語。
- 本体ライセンス MIT。依存は MIT/BSD/Apache 系のみ。**backtesting.py（AGPL）・vectorbt（Commons Clause）は使わない**。
- 外部通信は価格取得（Yahoo Finance）と自動更新（GitHub Releases）のみ。テレメトリなし。
- 推奨・ランキング・「おすすめ戦略」表示をしない。免責文を画面フッター・結果画面・README に常設。
- 免責文（固定文言）: 「本ソフトは過去データによる検証ツールであり、投資助言ではありません。検証結果は将来の成果を保証しません。投資判断はご自身の責任で行ってください。価格データは Yahoo Finance から利用者のPCで取得しており、個人利用の範囲でお使いください。」
- 約定はシグナル翌営業日の始値。表示通貨は円（米国株・米国指数は USDJPY 日足で換算、欠損日は直前値）。
- 既定値: 初期資金 1,000,000 円、手数料 0 円、単元株考慮あり（日本株 100 株）、調整後価格（配当込み）、FX レバレッジ 1 倍（1〜25）、FX スプレッド 0.2 pips。
- 株・指数は買いのみ。FX は 買いのみ / 売りのみ / 両方向 を選択。スワップは考慮しない（画面に明記）。
- データ保存先 `%APPDATA%\moshimo-backtest\`。appId `jp.mileage-techno.moshimo-backtest`。公開先 GitHub `lets2009/moshimo-backtest`。
- 認証情報をリポジトリに含めない。

## Review Focus

1. **存在しない銘柄コード・通信断・Yahoo 側エラー** → アプリが落ちず「銘柄が見つかりません」「価格を取得できませんでした（通信状態を確認）」を日本語で表示。キャッシュがあればそれで実行（Task 2, 6）。
2. **上場前の開始日・休場日・価格に NaN を含む行** → データのある期間に切り詰め、実際の検証期間を結果に表示。データ 2 日未満なら実行せずエラー（Task 2, 3）。
3. **資金不足で 1 単元も買えない（例: 100 株単位で株価が高い）** → 取引せず現金のまま、現金がマイナスにならない。結果に「資金不足で約定しなかった回数」を表示（Task 3）。
4. **レバレッジ FX で評価額が 0 以下** → その日の終値でロスカットとして全決済し以後取引しない。資産は 0 で止まり負にならない（Task 3）。
5. **エンジン異常終了・アプリ多重起動・終了時の取り残し** → renderer は「計算エンジンが停止しました。再起動します」を出して自動で再起動を 1 回試みる。アプリ終了時にエンジンプロセスが残らない。多重起動は既存ウィンドウを前面に（Task 7）。

---

## ファイル構成

```
engine/
  pyproject.toml
  moshimo/__main__.py          # 起動: --port 0 --token X → stdout に "READY <port>"
  moshimo/symbols.py           # 銘柄指定の正規化・プリセット
  moshimo/data.py              # 取得＋SQLite キャッシュ＋円換算
  moshimo/sim.py               # シグナル→売買シミュレーション
  moshimo/metrics.py           # 指標
  moshimo/strategies.py        # テンプレート（シグナル生成）
  moshimo/plans.py             # 積立・リバランス
  moshimo/api.py               # FastAPI
  moshimo.spec                 # PyInstaller
  tests/...
app/
  package.json, electron.vite.config.ts, electron-builder.yml
  src/main/index.ts            # ウィンドウ・単一インスタンス・更新
  src/main/engine.ts           # サイドカー起動・監視・停止
  src/preload/index.ts         # window.moshimo API
  src/renderer/src/...         # 画面
  e2e/smoke.spec.ts
README.md, LICENSE, docs/release.md
```

---

### Task 1: リポジトリ雛形と銘柄指定の正規化

**Files:**
- Create: `engine/pyproject.toml`, `engine/moshimo/__init__.py`, `engine/moshimo/symbols.py`, `LICENSE`（MIT, 著作者 lets2009）, `.gitignore`
- Test: `engine/tests/test_symbols.py`

**Interfaces:**
- Produces:
  - `AssetKind = Literal["jp_stock","us_stock","index","fx"]`
  - `@dataclass(frozen=True) class Asset: kind: AssetKind; code: str; yahoo: str; name: str; currency: Literal["JPY","USD"]; lot: float; pip: float | None`
  - `def resolve(kind: AssetKind, code: str) -> Asset`（不正は `ValueError`、メッセージ日本語）
  - `INDEX_PRESETS: dict[str, Asset]`（`N225`→`^N225` 日経平均, `TOPIX`→`1306.T` TOPIX連動ETF, `SPX`→`^GSPC`, `DJI`→`^DJI`, `NDX`→`^IXIC`）
  - `FX_PAIRS = ["USDJPY","EURJPY","GBPJPY","AUDJPY"]`（全て円クロス、pip=0.01）

- [ ] **Step 1: テストを書く**

```python
def test_jp_stock(): a = resolve("jp_stock", "7203"); assert (a.yahoo, a.currency, a.lot) == ("7203.T", "JPY", 100)
def test_jp_stock_alnum(): assert resolve("jp_stock", "130A").yahoo == "130A.T"
def test_us_stock(): a = resolve("us_stock", "aapl"); assert (a.yahoo, a.currency, a.lot) == ("AAPL", "USD", 1)
def test_index(): assert resolve("index", "N225").yahoo == "^N225"; assert resolve("index","SPX").currency == "USD"
def test_fx(): a = resolve("fx", "usdjpy"); assert (a.yahoo, a.pip, a.currency) == ("USDJPY=X", 0.01, "JPY")
@pytest.mark.parametrize("k,c", [("jp_stock","72"),("jp_stock",""),("fx","EURUSD"),("index","XXX")])
def test_invalid(k, c): 
    with pytest.raises(ValueError): resolve(k, c)
```

- [ ] **Step 2: `cd engine && pip install -e .[dev] && pytest tests/test_symbols.py -v` → FAIL（未定義）**
- [ ] **Step 3: `symbols.py` を実装**（日本株は 4 桁英数字、`.T` 付与。米国株は英字 1〜5＋`.`/`-` を大文字化）
- [ ] **Step 4: 同コマンドで PASS**
- [ ] **Step 5: Commit** `feat(engine): 銘柄指定の正規化`

---

### Task 2: 価格取得・キャッシュ・円換算

**Files:**
- Create: `engine/moshimo/data.py`
- Test: `engine/tests/test_data.py`

**Interfaces:**
- Consumes: `Asset`
- Produces:
  - `Downloader = Callable[[str, date, date, bool], pd.DataFrame]`（yahoo シンボル, 開始, 終了, adjusted → 列 `open,high,low,close`、index=日付 `DatetimeIndex`）
  - `def yahoo_downloader(symbol, start, end, adjusted) -> pd.DataFrame`（yfinance `history(auto_adjust=adjusted)`）
  - `class PriceStore: __init__(self, db_path: Path, downloader: Downloader = yahoo_downloader)`
    - `get(self, asset: Asset, start: date, end: date, adjusted: bool) -> pd.DataFrame` — キャッシュ範囲外のみ取得して保存。NaN 行を除去。0 行なら `DataUnavailable("銘柄が見つかりません")`。取得例外時はキャッシュ分があればそれを返し `stale=True` を `df.attrs` に、無ければ `DataUnavailable("価格を取得できませんでした（通信状態を確認してください）")`
  - `class DataUnavailable(Exception)`
  - `def to_jpy(df: pd.DataFrame, usdjpy: pd.Series) -> pd.DataFrame` — OHLC に同日の USDJPY 終値を掛ける（欠損は ffill、先頭欠損は bfill）

- [ ] **Step 1: テストを書く**（フェイク downloader で呼び出し回数を数える）

```python
def test_second_call_hits_cache(tmp_path): fake=Fake(); s=PriceStore(tmp_path/"p.db", fake); s.get(A,d1,d2,True); s.get(A,d1,d2,True); assert fake.calls == 1
def test_extends_range_fetches_only_missing(tmp_path): ...; s.get(A,d1,d2,True); s.get(A,d1,d3,True); assert fake.ranges[-1][0] > d2
def test_drops_nan_rows(tmp_path): assert not s.get(...).isna().any().any()
def test_empty_raises(tmp_path): with pytest.raises(DataUnavailable, match="銘柄が見つかりません"): ...
def test_network_error_uses_stale_cache(tmp_path): ...; assert df.attrs["stale"] is True
def test_network_error_no_cache(tmp_path): with pytest.raises(DataUnavailable, match="通信"): ...
def test_adjusted_and_raw_cached_separately(tmp_path): ...
def test_to_jpy_ffill(): px close=[10,10,10] on d1..d3, usdjpy {d1:150, d3:160} → close == [1500,1500,1600]
```

- [ ] **Step 2: `pytest tests/test_data.py -v` → FAIL**
- [ ] **Step 3: 実装**（SQLite テーブル `prices(symbol, adjusted, date, open, high, low, close, PRIMARY KEY(symbol,adjusted,date))` と `ranges(symbol, adjusted, start, end)`）
- [ ] **Step 4: PASS**
- [ ] **Step 5: Commit** `feat(engine): 価格取得とキャッシュ、円換算`

---

### Task 3: 売買シミュレーションと指標

**Files:**
- Create: `engine/moshimo/sim.py`, `engine/moshimo/metrics.py`
- Test: `engine/tests/test_sim.py`, `engine/tests/test_metrics.py`

**Interfaces:**
- Produces:
  - `@dataclass class SimConfig: initial_cash: float = 1_000_000; lot: float = 1; commission_rate: float = 0.0; commission_fixed: float = 0.0; spread: float = 0.0  # 価格単位（FX は pips×pip）; leverage: float = 1.0; allow_short: bool = False`
  - `@dataclass class Trade: entry_date: date; exit_date: date | None; side: Literal["long","short"]; qty: float; entry_price: float; exit_price: float | None; pnl: float | None`
  - `@dataclass class SimResult: equity: pd.Series; trades: list[Trade]; skipped_for_cash: int; liquidated_on: date | None; period: tuple[date, date]`
  - `def simulate(prices: pd.DataFrame, target: pd.Series, cfg: SimConfig) -> SimResult` — `target` は日付ごとの目標ポジション `{-1,0,1}`（当日終値で判定）。変化した翌営業日の `open` で約定。買いは `open + spread/2`、売りは `open - spread/2`。数量 = `floor(現金×leverage / 約定価格 / lot) × lot`（lot=1 の FX は小数可にせず整数通貨単位）。0 なら `skipped_for_cash += 1`。評価額は日次終値。評価額 ≤ 0 の日は終値で全決済し `liquidated_on` を記録、以後 0 で固定。`allow_short=False` のとき target の -1 は 0 として扱う。最終日の建玉は未決済のまま評価（`exit_date=None`）。
  - `def compute_metrics(equity: pd.Series, trades: list[Trade], invested: float) -> dict` → キー `final_equity, profit, total_return, cagr, max_drawdown, win_rate, trade_count`（`cagr=(final/invested)^(365.25/日数)-1`、`max_drawdown` は負の比率、`win_rate` は決済済み取引の pnl>0 割合、取引 0 件なら `None`）
  - `def drawdown(equity: pd.Series) -> pd.Series`

- [ ] **Step 1: テストを書く**（手計算できる 5 日系列）

```python
P = df(open=[100,110,120,130,140], close=[105,115,125,135,145])  # d1..d5
def test_buy_next_open(): r=simulate(P, tgt([1,1,1,1,1]), SimConfig(initial_cash=1000)); t=r.trades[0]; assert t.entry_date==d2 and t.entry_price==110 and t.qty==9
def test_equity_marked_at_close(): assert r.equity[d5] == 1000-990 + 9*145
def test_exit(): r=simulate(P, tgt([1,1,0,0,0]), cfg); assert r.trades[0].exit_date==d3 and r.trades[0].exit_price==120
def test_lot_rounding_and_skip(): r=simulate(P, tgt([1]*5), SimConfig(initial_cash=1000, lot=100)); assert r.trades==[] and r.skipped_for_cash==1 and (r.equity==1000).all()
def test_commission(): rate=0.01 → 現金が手数料分減る（約定代金×0.01＋fixed）
def test_spread(): spread=2 → entry_price==111
def test_short_disallowed_becomes_flat(): target -1, allow_short=False → trades==[]
def test_short_profit(): 下落系列で allow_short=True → pnl>0
def test_liquidation(): leverage=25, 暴落系列 → liquidated_on 設定、以後 equity==0、min(equity)>=0
def test_metrics_known(): equity [100,120,90,135] → max_drawdown==-0.25, total_return==0.35
def test_win_rate_none_without_trades(): assert compute_metrics(eq, [], 100)["win_rate"] is None
```

- [ ] **Step 2: `pytest tests/test_sim.py tests/test_metrics.py -v` → FAIL**
- [ ] **Step 3: 実装**（日次ループで可。速度は 30 年×日足で 1 秒未満なら十分）
- [ ] **Step 4: PASS**
- [ ] **Step 5: Commit** `feat(engine): 売買シミュレーションと指標`

---

### Task 4: 戦略テンプレート（シグナル型 5 種）

**Files:**
- Create: `engine/moshimo/strategies.py`
- Test: `engine/tests/test_strategies.py`

**Interfaces:**
- Consumes: なし（価格 DataFrame のみ）
- Produces:
  - `def buy_and_hold(px) -> pd.Series`（全日 1）
  - `def ma_cross(px, short: int = 20, long: int = 75) -> pd.Series`（短期 SMA>長期 SMA で 1、未満で 0 または -1。`allow_short` は sim 側で処理するため -1 を返す）
  - `def rsi_reversal(px, period: int = 14, buy_below: float = 30, sell_above: float = 70) -> pd.Series`（RSI<buy で 1 に入り、>sell で 0 へ。状態保持）
  - `def bollinger(px, period: int = 20, sigma: float = 2.0) -> pd.Series`（下限割れで 1、中心線回帰で 0。上限超えで -1、中心線回帰で 0）
  - `def breakout(px, entry: int = 20, exit: int = 10) -> pd.Series`（前日までの entry 日高値を終値が超えたら 1、exit 日安値割れで 0。逆も -1）
  - `STRATEGIES: dict[str, StrategyDef]`、`StrategyDef(name_ja: str, fn, params: list[ParamDef])`、`ParamDef(key, label_ja, default, min, max, step)` — 画面のフォームはこれから生成。キー: `buy_and_hold, ma_cross, rsi, bollinger, breakout`（積立・リバランスは Task 5 が同じ辞書に `dca`, `rebalance` を追加）
  - 指標が計算できない初期期間は 0。パラメータ不正（short>=long 等）は `ValueError`（日本語）

- [ ] **Step 1: テストを書く**

```python
def test_ma_cross_switch(): 上昇→下降の合成系列で、交差日の翌日以降に 1→-1 に変わる日付を固定値で assert
def test_rsi_known_value(): 既知系列で RSI(14) を Wilder 平滑化で計算した参照値と一致（小数 2 桁）
def test_rsi_state_hold(): 30 割れ後、70 超えまで 1 を保持
def test_no_lookahead(): 各戦略で px の末尾 1 行を変えても、それ以前の target が変わらない
def test_warmup_zero(): ma_cross の先頭 74 日は 0
def test_invalid_params(): with pytest.raises(ValueError): ma_cross(px, 75, 20)
def test_registry_complete(): set(STRATEGIES) >= {"buy_and_hold","ma_cross","rsi","bollinger","breakout"}
```

- [ ] **Step 2: FAIL 確認** `pytest tests/test_strategies.py -v`
- [ ] **Step 3: 実装**
- [ ] **Step 4: PASS**
- [ ] **Step 5: Commit** `feat(engine): 戦略テンプレート5種`

---

### Task 5: 定額積立と定期リバランス

**Files:**
- Create: `engine/moshimo/plans.py`
- Test: `engine/tests/test_plans.py`

**Interfaces:**
- Consumes: `SimResult`, `Trade`, `compute_metrics`, `STRATEGIES`
- Produces:
  - `def simulate_dca(px: pd.DataFrame, monthly: float, day: int, lot: float, initial_cash: float = 0) -> SimResult` — 毎月 `day` 日（休場なら翌営業日、月末超えは月末最終営業日）の始値で買う。端数は現金として繰越し、次回合算。`SimResult.equity` は評価額。追加属性として `df.attrs` ではなく戻り値に `invested: pd.Series`（累計投入額）を持たせるため `@dataclass class PlanResult(SimResult): invested: pd.Series` を定義
  - `def simulate_rebalance(pxs: dict[str, pd.DataFrame], weights: dict[str, float], freq: Literal["M","Q","Y"], initial_cash: float, lot: dict[str, float]) -> PlanResult` — すべて円換算済み価格を受け取る。日付は全銘柄の和集合、欠損は ffill、全銘柄が揃う最初の日から開始。初日と各期初営業日の始値で目標比率に売買。weights 合計が 1±1e-6 以外は `ValueError("配分の合計は100%にしてください")`
  - 積立の `cagr` は XIRR（入金フロー＝各投入日の負、最終日の評価額を正）。`compute_metrics` に `cashflows: list[tuple[date,float]] | None = None` 引数を追加し、与えられたら XIRR（二分法）で `cagr` を計算
  - `STRATEGIES` に `dca`（params: monthly 既定 30000, day 既定 1）, `rebalance`（UI 側で銘柄と比率を指定、params: freq 既定 "Y"）を登録

- [ ] **Step 1: テストを書く**

```python
def test_dca_buys_monthly_next_business_day(): 1日が休日の月は2日の始値で買う
def test_dca_carry_cash(): monthly=1000, 価格 300 → 3株＋100繰越、翌月 1100 で 3 株＋200
def test_dca_invested_series(): invested 最終値 == monthly × 回数
def test_xirr_known(): -1000 at t0, +1100 at t0+365d → cagr≈0.10 (abs 1e-4)
def test_rebalance_weights_restored(): 年次リバランス直後の各銘柄評価比率が目標±1単位以内
def test_rebalance_weight_sum_error(): with pytest.raises(ValueError, match="100%"): ...
def test_rebalance_start_when_all_available(): 片方の上場が遅い場合、開始日はその上場日
```

- [ ] **Step 2: FAIL 確認** `pytest tests/test_plans.py -v`
- [ ] **Step 3: 実装**
- [ ] **Step 4: PASS（全テストも）** `pytest -q`
- [ ] **Step 5: Commit** `feat(engine): 定額積立と定期リバランス`

---

### Task 6: エンジン API と起動口

**Files:**
- Create: `engine/moshimo/api.py`, `engine/moshimo/__main__.py`
- Test: `engine/tests/test_api.py`（FastAPI TestClient、フェイク downloader を注入）

**Interfaces:**
- Consumes: Task 1〜5 の全関数
- Produces（renderer が使う HTTP。全リクエストに `Authorization: Bearer <token>` 必須、無し/不一致は 401）:
  - `GET /health` → `{"ok": true, "version": "<pkg version>"}`
  - `GET /meta` → `{"strategies": [{key,name_ja,params:[ParamDef...]}], "index_presets": [{code,name}], "fx_pairs": [...], "disclaimer": "<Global Constraints の固定文言>"}`
  - `POST /backtest` body:
    ```json
    {"assets":[{"kind":"jp_stock","code":"7203","weight":1.0}],
     "start":"2010-01-01","end":"2026-12-17","adjusted":true,
     "strategy":"ma_cross","params":{"short":20,"long":75},
     "initial_cash":1000000,"commission_rate":0,"commission_fixed":0,
     "spread_pips":0.2,"leverage":1,"direction":"long","use_lot":true,"currency":"JPY"}
    ```
    `direction`: `long|short|both`（FX 以外は `long` 強制）。`currency`: `JPY|LOCAL`。`assets` は rebalance のみ複数可。
    → `{"period":[s,e],"metrics":{...},"benchmark_metrics":{...},"equity":[[date,v]...],"benchmark":[[date,v]...],"drawdown":[[date,v]...],"price":[[date,close]...],"trades":[Trade...],"skipped_for_cash":n,"liquidated_on":null|date,"stale":bool,"notes":["スワップは考慮していません",...]}`
    benchmark は同じ資産・期間・初期資金の買い持ち（積立は同額一括投資）。
  - エラーは `{"error":"<日本語メッセージ>"}` と 400（入力不正・ValueError）/ 404（DataUnavailable の銘柄なし）/ 503（通信不可でキャッシュ無し）
  - `python -m moshimo --port 0 --token <t> --data-dir <dir>` → 空きポートで待受、待受開始後に stdout へ `READY <port>` を 1 行出力して flush。`127.0.0.1` のみにバインド
- データ期間が 2 営業日未満なら 400「検証期間のデータが足りません」

- [ ] **Step 1: テストを書く**

```python
def test_requires_token(): assert client.get("/health").status_code == 401
def test_meta_has_strategies_and_disclaimer(): j=get("/meta"); assert len(j["strategies"])==7 and "投資助言ではありません" in j["disclaimer"]
def test_backtest_happy(): 合成データで ma_cross → 200、metrics/equity/benchmark/trades キーあり、period がデータ範囲に切り詰め
def test_unknown_symbol_404(): fake が空 → 404 & "銘柄が見つかりません"
def test_offline_503(): fake が例外 → 503
def test_short_ignored_for_stock(): jp_stock + direction=both → trades に short なし
def test_us_stock_converted_to_jpy(): USD 資産で currency=JPY → equity が USDJPY 倍のスケール
def test_too_short_period_400(): 
def test_main_prints_ready(): subprocess で起動→ stdout 1 行目が r"READY \d+"、/health が 200、terminate
```

- [ ] **Step 2: FAIL 確認** `pytest tests/test_api.py -v`
- [ ] **Step 3: 実装**
- [ ] **Step 4: PASS（全テスト）**
- [ ] **Step 5: Commit** `feat(engine): HTTP API と起動口`

---

### Task 7: Electron シェルとエンジン管理

**Files:**
- Create: `app/package.json`（electron-vite テンプレート react-ts ベース）, `app/src/main/index.ts`, `app/src/main/engine.ts`, `app/src/preload/index.ts`
- Test: `app/src/main/engine.test.ts`（vitest、子プロセスはモック）

**Interfaces:**
- Consumes: Task 6 の起動口と `READY <port>`
- Produces:
  - `class EngineProcess { start(): Promise<{port: number, token: string}>; stop(): Promise<void>; onExit(cb: (code: number|null) => void): void }`
    - 開発時: `python -m moshimo`（`engine/` を cwd）。製品版: `process.resourcesPath/engine/moshimo-engine.exe`
    - token は `crypto.randomBytes(32).toString("hex")`。`--data-dir` は `app.getPath("userData")`
    - `READY` を 20 秒待って来なければ reject（エラー表示「計算エンジンを起動できませんでした」）
    - 予期しない終了時は 1 回だけ自動再起動し、renderer へ `engine:restarted` を通知。2 回目の終了は `engine:failed`
    - `app.on("before-quit")` で stop（Windows は `taskkill /pid <pid> /T /F` で子孫ごと停止）
  - preload が公開: `window.moshimo = { api(path: string, init?: RequestInit): Promise<any>; onEngineEvent(cb: (e: "restarted"|"failed") => void): void; openExternal(url: string): void; saveCsv(name: string, csv: string): Promise<boolean> }` — `api` は main 経由ではなく renderer から直接 `http://127.0.0.1:<port>` に Bearer 付きで fetch（port と token は preload が `ipcRenderer.invoke("engine:info")` で取得）
  - `app.requestSingleInstanceLock()` で多重起動防止、2 つ目は既存ウィンドウを前面に
  - `contextIsolation: true`, `nodeIntegration: false`、CSP で接続先を `http://127.0.0.1:*` と GitHub に限定

- [ ] **Step 1: テストを書く**（vitest）

```ts
it("resolves port after READY line", ...)            // stdout に "READY 51234\n" → {port:51234}
it("rejects when READY does not arrive in 20s", ...) // fake timers
it("restarts once on unexpected exit", ...)          // exit 1 回目 → start 再呼び出し・"restarted"
it("emits failed on second exit", ...)
it("does not restart after stop()", ...)
```

- [ ] **Step 2: `cd app && npm i && npx vitest run` → FAIL**
- [ ] **Step 3: 実装**
- [ ] **Step 4: PASS。`npm run dev` で起動しウィンドウが開き、DevTools から `await window.moshimo.api("/health")` が `{ok:true}`**
- [ ] **Step 5: Commit** `feat(app): Electron シェルとエンジン管理`

---

### Task 8: 画面（検証条件フォームと結果表示）

**Files:**
- Create: `app/src/renderer/src/App.tsx`, `pages/BacktestPage.tsx`, `components/AssetPicker.tsx`, `components/StrategyForm.tsx`, `components/ResultView.tsx`, `components/Disclaimer.tsx`, `components/FirstRunNotice.tsx`, `lib/csv.ts`
- Test: `app/src/renderer/src/**/*.test.tsx`（vitest + Testing Library、`window.moshimo.api` をモック）

**Interfaces:**
- Consumes: `/meta`, `/backtest`, `window.moshimo`
- Produces: なし（最終画面）

画面構成（1 画面、左に条件・右に結果）:
```
[資産種別: 日本株|米国株|指数|FX] [コード入力 or 選択]  [期間 開始〜終了]
[戦略 ▼] (パラメータは /meta の ParamDef から自動生成)
[詳細設定 ▸ 初期資金 / 手数料 / スプレッド / レバレッジ / 売買方向(FXのみ) / 単元株 / 調整後価格 / 表示通貨]
[検証する]
──────────── 結果 ────────────
[最終資産][損益][年率][最大DD][勝率][取引回数]   ※買い持ちの値を各カードに併記
資産推移（戦略 vs 買い持ち） / ドローダウン / 価格＋売買ポイント
売買履歴テーブル  [CSVで保存]
注記（スワップ非考慮・キャッシュ使用・資金不足で約定せずN回・ロスカット日）
──────────── フッター: 免責文 ・ mileage-techno.com へのリンク ────────────
```
- グラフライブラリは MIT/Apache 系から実装者が選ぶ（例: Recharts, lightweight-charts）。
- リバランス選択時は資産を最大 5 件まで追加でき、比率（%）入力欄が出る。
- 初回起動時のみ `FirstRunNotice`（免責文＋「データは Yahoo Finance から取得、個人利用の範囲で」）を表示し、同意で閉じる（`localStorage`）。
- 文言に「おすすめ」「推奨」「儲かる」を使わない。
- フッターのリンクは `openExternal("https://mileage-techno.com/ai-shain/")`。

- [ ] **Step 1: テストを書く**

```tsx
it("builds param inputs from /meta", ...)                 // ma_cross 選択で 短期/長期 の入力が出る
it("shows direction selector only for FX", ...)
it("posts backtest body with defaults", ...)             // initial_cash 1000000, leverage 1, spread_pips 0.2
it("shows Japanese error from API", ...)                 // 404 {"error":"銘柄が見つかりません"} → 画面に表示
it("renders metric cards with benchmark", ...)
it("csv has header and one row per trade", ...)          // lib/csv.ts 単体
it("first-run notice shown once", ...)
it("no forbidden words in rendered UI", ...)             // おすすめ|推奨|儲かる が document.body.textContent に無い
it("disclaimer always in footer", ...)
```

- [ ] **Step 2: `npx vitest run` → FAIL**
- [ ] **Step 3: 実装**
- [ ] **Step 4: PASS。`npm run dev` で 7203 / 2010-01-01〜 / ma_cross を実行し、結果とグラフが表示される（実データ・目視）**
- [ ] **Step 5: Commit** `feat(app): 検証画面と結果表示`

---

### Task 9: パッケージング・自動更新・通しテスト・公開文書

**Files:**
- Create: `engine/moshimo.spec`, `app/electron-builder.yml`, `app/e2e/smoke.spec.ts`, `README.md`, `docs/release.md`, `scripts/build.ps1`
- Modify: `app/src/main/index.ts`（electron-updater の組み込み）

**Interfaces:**
- Consumes: Task 6 の起動口、Task 7 の `EngineProcess`
- Produces: `dist/もしもバックテスト-Setup-<version>.exe`

- `moshimo.spec`: onedir、出力名 `moshimo-engine`、console なし。`scripts/build.ps1` が engine ビルド → `app/resources/engine/` へコピー → `electron-builder --win nsis`。
- `electron-builder.yml`: `appId: jp.mileage-techno.moshimo-backtest`、`productName: もしもバックテスト`、`extraResources: resources/engine → engine`、NSIS `oneClick: false`・`perMachine: false`・インストール先変更可、`publish: github (owner lets2009, repo moshimo-backtest)`。
- 自動更新: 起動 10 秒後に `autoUpdater.checkForUpdates()`。更新があれば「新しいバージョンがあります。再起動して更新しますか？」ダイアログ。通信失敗は黙って無視。署名なしのため `verifyUpdateCodeSignature: false` を NSIS 設定に。
- README（日本語）: 概要・スクリーンショット・ダウンロード・**SmartScreen 警告の回避手順（「詳細情報」→「実行」）**・免責文・データ出典・ライセンス・作者（mileage-techno.com / AI社員ページへのリンク）。
- `docs/release.md`: バージョン更新 → `scripts/build.ps1` → Gitea へ push → GitHub へ手動 push（`git push github main --tags`）→ GitHub Release に exe と `latest.yml` を添付。**Gitea の push mirror は設定しない**ことを明記。

- [ ] **Step 1: 通しテストを書く**（Playwright `_electron`、パッケージ版 exe を起動。価格取得は環境変数 `MOSHIMO_FAKE_DATA=1` でエンジンが同梱の合成データを返すようにし、ネット非依存にする）

```ts
test("launch → run ma_cross on fake data → result cards visible", ...)
test("engine process gone after app close", ...)   // 終了後 tasklist に moshimo-engine.exe が無い
test("second launch focuses existing window", ...)
```

- [ ] **Step 2: `pwsh scripts/build.ps1 && cd app && npx playwright test --trace off` → 初回は FAIL（fake data 未対応）**
- [ ] **Step 3: エンジンに `MOSHIMO_FAKE_DATA` の合成 downloader 切替を追加、ビルド設定を実装**
- [ ] **Step 4: PASS。加えてクリーンな Windows ユーザー（管理者権限なし）でインストール → 起動 → 7203 で実データ検証 → アンインストール後に `%LOCALAPPDATA%\Programs\もしもバックテスト` が残らないことを手で確認**
- [ ] **Step 5: Commit** `build: インストーラーと自動更新、通しテスト、README`

GitHub への公開（public リポジトリ作成・初回 Release）は外部公開にあたるため、**オーナーの明示承認後**に `docs/release.md` の手順で行う。

## 本計画の対象外（後続）
- mileage-techno.com の紹介・ダウンロードページ（初回 Release 後、WP 運用手順に従い別作業。アイキャッチ必須）。
- 第2弾（投信 CSV・楽天 CSV 比較）は楽天 CSV サンプル受領後に別計画。
