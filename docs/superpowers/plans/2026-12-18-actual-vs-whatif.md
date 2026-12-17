# 実際の売買 vs もしも（楽天・株） Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 楽天証券の取引履歴 CSV（日本株・米国株）を取り込み、①実際の成績 ②もしも指数だったら ③もしも売らなかったら を計算・表示する。

**Architecture:** エンジンに `rakuten.py`（CSV 解析）と `actual.py`（計算）を追加し、`PriceStore` に分割履歴のキャッシュを足す。`POST /actual/analyze` はステートレス。画面はタブで「実際の売買と比べる」ページを追加。

**Tech Stack:** 既存（Python 3.13 / pandas / FastAPI / pytest、Electron + React + Recharts / vitest / Playwright）

**Spec:** `docs/superpowers/specs/2026-12-18-actual-vs-whatif-design.md`

## Global Constraints

- 取引履歴の中身を保存・ログ出力・外部送信しない。外に出るのは株価・分割の問い合わせ（銘柄コード）だけ。
- 配当を含めない価格（adjusted=False）で実際側・指数側をそろえる。
- 本物の取引履歴をリポジトリに入れない。テストは架空データ（cp932・全項目クォート・カンマ付き数値・`2006/3/22` 形式）。
- 文言は日本語、推奨表示なし。

## Review Focus

1. 分割をまたぐ保有（分割前に買って分割後に売る／保有中）で株数と評価額が正しいこと。
2. 記録より多く売っている銘柄で、保有株数が負にならず損益が膨らまないこと。
3. 株価が取れない銘柄（上場廃止）が混ざっても全体が止まらないこと。
4. 米国株の `受渡金額［円］` が `-` のとき（ドル決済）の円換算。
5. 同じファイルを2回選んだときの重複除去、投信ファイル・無関係な CSV の扱い。

---

### Task 1: 楽天 CSV の解析 `engine/moshimo/rakuten.py`

**Files:** Create `engine/moshimo/rakuten.py`, `engine/tests/test_rakuten.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class ActualTrade: date: date; market: Literal["jp","us"]; code: str; name: str; side: Literal["buy","sell"]; qty: float; price: float; amount_jpy: float`（amount は手数料・税込みの受渡金額、常に正）
  - `@dataclass class ParsedHistory: trades: list[ActualTrade]; notes: list[str]`
  - `parse_rakuten(files: list[tuple[str, bytes]]) -> ParsedHistory`（ValueError: どのファイルも読めない）

Tests (all must fail first):
- `test_parse_jp_rows`: 架空 JP CSV 3行 → 3件、`date(2006,3,22)`、code `"1808"`、side buy/sell、qty 500、price 435.0、amount 218025。
- `test_parse_us_rows_yen_amount`: US CSV → amount_jpy 74381.0、market "us"、code "AAPB"。
- `test_us_dollar_settled_amount_converted`: `受渡金額［円］` が `-`、`約定代金` 500.00・手数料 2.25・税 0.22・レート 148.03・買付 → amount = (500+2.25+0.22)*148.03。売付なら引く。
- `test_credit_rows_excluded_with_note`: 信用区分 `制度` の行 → 除外、notes に「信用取引 1 件」。
- `test_fund_file_skipped_with_note`: 見出しに `ファンド名` → trades 空でなく他ファイルは読む、notes に「投資信託は今回は対象外」。
- `test_unknown_csv_raises_when_nothing_readable`: 無関係な CSV だけ → ValueError「楽天証券の取引履歴 CSV ではないようです」。
- `test_duplicate_file_deduped`: 同じファイル2回 → 件数は1回分。
- `test_sorted_by_date`

### Task 2: 分割履歴 `PriceStore.splits`

**Files:** Modify `engine/moshimo/data.py`, `engine/moshimo/fake.py`; Test `engine/tests/test_data.py`

**Interfaces:**
- Produces: `yahoo_splits(symbol: str) -> pd.Series`（index=日付, 値=比率 例 2.0）; `PriceStore(db_path, downloader=..., now=..., split_downloader=yahoo_splits)`; `PriceStore.splits(asset: Asset) -> tuple[pd.Series, bool]`（bool=取得失敗で空を返した）。キャッシュ6時間。`fake_splits(symbol)` は空（`"8888"` 始まりは 2020-01-06 に 2.0）。

Tests: `test_splits_cached_and_refreshed`（2回目はダウンローダーを呼ばない、6時間後は呼ぶ）、`test_splits_failure_returns_empty_flag`。

### Task 3: 計算 `engine/moshimo/actual.py`

**Files:** Create `engine/moshimo/actual.py`, `engine/tests/test_actual.py`

**Interfaces:**
- Consumes: `ActualTrade`, `PriceStore.get/splits`, `resolve`, `INDEX_PRESETS`, `to_jpy`, `fix_price_anomalies`, `metrics.xirr`
- Produces: `BENCHMARKS = {"TOPIX","N225","SPX","ACWI"}`; `analyze(store: PriceStore, trades: list[ActualTrade], benchmark: str, today: date) -> dict` with keys
  `summary{actual_pnl, bench_pnl, diff, actual_xirr, bench_xirr, win_rate, sells, invested}`, `curve[[date, actual, bench]]`, `by_symbol[{code,name,market,realized,unrealized,total,wins,losses,held_qty,price_ok}]`, `not_sold[{date,code,name,qty,proceeds,value_now,diff}|value_now None]`, `not_sold_total`, `notes[]`, `benchmark_name`, `period[start,end]`

Tests（価格は FakeDownloader で決め打ち）:
- `test_realized_pnl_moving_average`: 100株@1000(受渡100,000)、100株@1200(120,000)、売100株受渡130,000 → 実現 +20,000、残100株 平均1,100。
- `test_unrealized_uses_latest_close`: 残100株、最新終値1,500 → 含み +40,000。
- `test_split_adjusts_quantity`: 分割 2.0 が買付後 → 保有200株として評価、③の今日の価値も×2。
- `test_oversell_clamped_with_note`: 買100・売150 → 保有0、実現は100株分だけ、notes に記録より多い売却。
- `test_missing_price_symbol_does_not_fail`: 価格が空の銘柄 → by_symbol.price_ok False、③ value_now None、notes に銘柄名。
- `test_benchmark_same_cashflows`: 指数価格一定100 → bench_pnl 0、actual_pnl は株の値動き分。
- `test_benchmark_insufficient_units_note`: 指数が半値になった後に大きく売る → 全部売り＋注記。
- `test_acwi_before_start_excluded`: ACWI 開始前の取引は比較から除外して注記。
- `test_not_sold_sorted_desc`
- `test_win_rate`

### Task 4: API `POST /actual/analyze`

**Files:** Modify `engine/moshimo/api.py`; Test `engine/tests/test_api.py`

- 本文 `ActualIn{files: list[{filename, content_b64}] (1〜10件), benchmark: Literal[...]="TOPIX"}`。ValueError → 400（既存 BadRequest と同様）。
- Tests: `test_actual_analyze_ok`（架空 JP CSV→200、summary/curve あり）、`test_actual_analyze_bad_csv_400`。

### Task 5: 画面

**Files:** Create `app/src/renderer/src/pages/ActualPage.tsx`, `ActualPage.test.tsx`; Modify `App.tsx`（タブ）, `lib/types.ts`, `styles.css`

- タブ「戦略を試す」「実際の売買と比べる」。ActualPage: 取り方の説明、`<input type=file multiple aria-label="取引履歴CSV">`、指数選択 `aria-label="比べる指数"`、「比べる」ボタン、結果（カード・推移グラフ・銘柄別表・「売らなかったら」表・注記）、「この PC の中だけで計算し、保存も送信もしません」。
- Tests: `sends files and benchmark`（api 呼び出し本文に files 2件・benchmark）、`shows summary and not-sold list`、`shows error from engine`、App のタブ切替。

### Task 6: 通しテスト

**Files:** `app/e2e/fixtures/rakuten-jp.csv`（架空・cp932）, `app/e2e/smoke.spec.ts`

- `import rakuten csv and compare with index`: タブ→CSV→比べる→「実際の累計損益」が表示。
- `scripts/build.ps1` → `npx playwright test --trace off` 全通過。
