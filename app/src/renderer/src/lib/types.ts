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
