export const META = {
  strategies: [
    { key: 'buy_and_hold', name_ja: '一括購入して保有', description_ja: '最初に買って持ち続けます。', kind: 'signal', params: [] },
    {
      key: 'ma_cross', name_ja: '移動平均クロス', description_ja: '移動平均の交差で売買します。', kind: 'signal',
      params: [
        { key: 'short', label_ja: '短期（日）', default: 20, min: 2, max: 200, step: 1, choices: null },
        { key: 'long', label_ja: '長期（日）', default: 75, min: 5, max: 400, step: 1, choices: null }
      ]
    },
    {
      key: 'dca', name_ja: '定額積立', description_ja: '毎月買い付けます。', kind: 'plan',
      params: [
        { key: 'monthly', label_ja: '毎月の積立額（円）', default: 30000, min: 1000, max: 10000000, step: 1000, choices: null },
        { key: 'day', label_ja: '積立日（毎月）', default: 1, min: 1, max: 31, step: 1, choices: null }
      ]
    },
    {
      key: 'rebalance', name_ja: '定期リバランス', description_ja: '比率を戻します。', kind: 'plan',
      params: [{ key: 'freq', label_ja: 'リバランスの頻度', default: 'Y', min: 0, max: 0, step: 1, choices: ['M', 'Q', 'Y'] }]
    }
  ],
  index_presets: [{ code: 'N225', name: '日経平均株価' }, { code: 'SPX', name: 'S&P500' }],
  fx_pairs: ['USDJPY', 'EURJPY'],
  disclaimer: '本ソフトは過去データによる検証ツールであり、投資助言ではありません。'
}

const metrics = (f: number) => ({ final_equity: f, profit: f - 1000000, total_return: f / 1000000 - 1, cagr: 0.05, max_drawdown: -0.2, win_rate: 0.5, trade_count: 2 })

export const RESULT = {
  period: ['2020-01-01', '2020-01-03'],
  metrics: metrics(1200000),
  benchmark_metrics: metrics(1100000),
  equity: [['2020-01-01', 1000000], ['2020-01-02', 1100000], ['2020-01-03', 1200000]],
  benchmark: [['2020-01-01', 1000000], ['2020-01-02', 1050000], ['2020-01-03', 1100000]],
  drawdown: [['2020-01-01', 0], ['2020-01-02', 0], ['2020-01-03', 0]],
  price: [['2020-01-01', 100], ['2020-01-02', 110], ['2020-01-03', 120]],
  trades: [
    { entry_date: '2020-01-02', exit_date: '2020-01-03', side: 'long', qty: 100, entry_price: 110, exit_price: 120, pnl: 1000, entry_cost: 0, symbol: '', note: '', name: '7203' },
    { entry_date: '2020-01-03', exit_date: null, side: 'short', qty: 50, entry_price: 120, exit_price: null, pnl: null, entry_cost: 0, symbol: '', note: '', name: '7203' }
  ],
  skipped_for_cash: 0,
  liquidated_on: null,
  stale: false,
  notes: ['税金は考慮していません（税引前）。'],
  asset_names: { '7203': '7203' }
}
