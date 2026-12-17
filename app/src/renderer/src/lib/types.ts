export interface ParamDef {
  key: string
  label_ja: string
  default: number | string
  min: number
  max: number
  step: number
  choices: string[] | null
}
export interface StrategyMeta {
  key: string
  name_ja: string
  description_ja: string
  kind: 'signal' | 'plan'
  params: ParamDef[]
}
export interface Meta {
  strategies: StrategyMeta[]
  index_presets: { code: string; name: string }[]
  fx_pairs: string[]
  disclaimer: string
}
export type Point = [string, number | null]
export interface Trade {
  entry_date: string
  exit_date: string | null
  side: 'long' | 'short'
  qty: number
  entry_price: number
  exit_price: number | null
  pnl: number | null
  symbol: string
  note: string
  name: string
  qty_unit?: string | null
  price_unit?: string | null
}
export interface Metrics {
  final_equity: number
  profit: number
  total_return: number | null
  cagr: number | null
  max_drawdown: number
  win_rate: number | null
  trade_count: number
}
export interface Result {
  period: [string, string]
  metrics: Metrics
  benchmark_metrics: Metrics
  equity: Point[]
  benchmark: Point[]
  drawdown: Point[]
  price: Point[]
  invested?: Point[]
  trades: Trade[]
  notes: string[]
  display_currency?: 'JPY' | 'USD'
}
export type AssetKind = 'jp_stock' | 'us_stock' | 'index' | 'fx' | 'fund'
export interface FundInfo {
  id: string
  name: string
  start: string
  end: string
  rows: number
  distributions: number
}
export interface AssetInput {
  kind: AssetKind
  code: string
  weight: number
}

export type Benchmark = 'N225' | 'TOPIX' | 'SPX' | 'ACWI'
export interface ActualSymbol {
  code: string
  name: string
  market: 'jp' | 'us'
  realized: number
  unrealized: number | null
  total: number | null
  wins: number
  losses: number
  held_qty: number
  price_ok: boolean
}
export interface NotSold {
  date: string
  code: string
  name: string
  market: 'jp' | 'us'
  qty: number
  proceeds: number
  value_now: number | null
  diff: number | null
}
export interface ActualResult {
  summary: {
    actual_pnl: number
    bench_pnl: number
    diff: number
    actual_xirr: number | null
    bench_xirr: number | null
    win_rate: number | null
    sells: number
    invested: number
    realized: number
    compare_start: string
  }
  curve: [string, number, number][]
  by_symbol: ActualSymbol[]
  not_sold: NotSold[]
  not_sold_total: number
  notes: string[]
  benchmark_name: string
  period: [string, string]
  trade_count: number
}
