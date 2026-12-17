import { useMemo } from 'react'
import { Area, AreaChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Metrics, Result } from '../lib/types'
import { money, pct } from '../lib/format'
import { tradesToCsv } from '../lib/csv'

const cards = (yen: (v: any) => string): { key: keyof Metrics; label: string; fmt: (v: any) => string }[] => [
  { key: 'final_equity', label: '最終資産', fmt: yen },
  { key: 'profit', label: '損益', fmt: yen },
  { key: 'cagr', label: '年率リターン', fmt: (v) => pct(v) },
  { key: 'max_drawdown', label: '最大ドローダウン', fmt: (v) => pct(v) },
  { key: 'win_rate', label: '勝率', fmt: (v) => pct(v, 0) },
  { key: 'trade_count', label: '取引回数', fmt: (v) => `${v} 回` }
]

const C_STRAT = '#2563eb'
const C_BENCH = '#9ca3af'
const yAxisYen = (v: number) => (Math.abs(v) >= 1e8 ? `${(v / 1e8).toFixed(1)}億` : Math.abs(v) >= 1e4 ? `${Math.round(v / 1e4)}万` : String(v))

export default function ResultView({ result }: { result: Result }) {
  const yen = money(result.display_currency ?? 'JPY')
  const CARDS = cards(yen)
  const curve = useMemo(() => {
    const b = new Map(result.benchmark)
    const inv = new Map(result.invested ?? [])
    return result.equity.map(([d, v]) => ({ d, s: v, b: b.get(d) ?? null, i: inv.get(d) ?? null }))
  }, [result])
  const dd = useMemo(() => result.drawdown.map(([d, v]) => ({ d, v: v == null ? null : v * 100 })), [result])
  const price = useMemo(() => {
    const buys = new Map<string, number>()
    const sells = new Map<string, number>()
    for (const t of result.trades) {
      if (t.symbol) continue // 複数銘柄（リバランス）は価格チャートに出さない
      ;(t.side === 'long' ? buys : sells).set(t.entry_date, t.entry_price)
      if (t.exit_date && t.exit_price != null) (t.side === 'long' ? sells : buys).set(t.exit_date, t.exit_price)
    }
    return result.price.map(([d, v]) => ({ d, p: v, buy: buys.has(d) ? v : null, sell: sells.has(d) ? v : null }))
  }, [result])

  const save = () => window.moshimo.saveCsv(`売買履歴_${result.period[0]}_${result.period[1]}.csv`, tradesToCsv(result.trades))

  return (
    <section className="result" aria-label="検証結果">
      <p className="muted">検証期間: {result.period[0]} 〜 {result.period[1]}</p>
      <div className="cards">
        {CARDS.map((c) => (
          <div className="card" key={c.key} data-testid={`metric-${c.key}`}>
            <div className="card-label">{c.label}</div>
            <div className="card-value">{c.fmt(result.metrics[c.key])}</div>
            <div className="card-sub">買い持ち: {c.fmt(result.benchmark_metrics[c.key])}</div>
          </div>
        ))}
      </div>

      <h3>資産の推移</h3>
      <div className="chart">
        <ResponsiveContainer width="100%" height={280}>
          <LineChart data={curve}>
            <CartesianGrid stroke="#eee" />
            <XAxis dataKey="d" minTickGap={60} />
            <YAxis tickFormatter={yAxisYen} width={60} />
            <Tooltip formatter={(v: any) => yen(v)} />
            <Legend />
            <Line name="この戦略" dataKey="s" stroke={C_STRAT} dot={false} isAnimationActive={false} />
            <Line name="買い持ち" dataKey="b" stroke={C_BENCH} dot={false} isAnimationActive={false} />
            {result.invested && <Line name="投入額" dataKey="i" stroke="#f59e0b" strokeDasharray="4 4" dot={false} isAnimationActive={false} />}
          </LineChart>
        </ResponsiveContainer>
      </div>

      <h3>ドローダウン（最高値からの下落率）</h3>
      <div className="chart">
        <ResponsiveContainer width="100%" height={160}>
          <AreaChart data={dd}>
            <CartesianGrid stroke="#eee" />
            <XAxis dataKey="d" minTickGap={60} />
            <YAxis unit="%" width={60} />
            <Tooltip formatter={(v: any) => `${Number(v).toFixed(1)}%`} />
            <Area dataKey="v" name="ドローダウン" stroke="#dc2626" fill="#fecaca" isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>

      <h3>価格と売買ポイント</h3>
      <div className="chart">
        <ResponsiveContainer width="100%" height={240}>
          <LineChart data={price}>
            <CartesianGrid stroke="#eee" />
            <XAxis dataKey="d" minTickGap={60} />
            <YAxis domain={['auto', 'auto']} width={60} />
            <Tooltip />
            <Legend />
            <Line name="終値" dataKey="p" stroke="#374151" dot={false} isAnimationActive={false} />
            <Line name="買い" dataKey="buy" stroke="#16a34a" strokeWidth={0} dot={{ r: 4, fill: '#16a34a' }} isAnimationActive={false} legendType="circle" />
            <Line name="売り" dataKey="sell" stroke="#dc2626" strokeWidth={0} dot={{ r: 4, fill: '#dc2626' }} isAnimationActive={false} legendType="circle" />
          </LineChart>
        </ResponsiveContainer>
      </div>

      {result.notes.length > 0 && (
        <ul className="notes">
          {result.notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      )}

      <div className="trades-head">
        <h3>売買履歴（{result.trades.length} 件）</h3>
        <button onClick={save} disabled={result.trades.length === 0}>CSVで保存</button>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>銘柄</th><th>種別</th><th>売買</th><th>数量</th><th>約定日</th><th>約定価格</th><th>決済日</th><th>決済価格</th><th>損益</th></tr>
          </thead>
          <tbody>
            {result.trades.map((t, i) => (
              <tr key={i}>
                <td>{t.name}</td>
                <td>{t.note}</td>
                <td>{t.side === 'long' ? '買い' : '売り'}</td>
                <td className="r">{t.qty.toLocaleString('ja-JP', { maximumFractionDigits: 3 })}{t.qty_unit ? ` ${t.qty_unit}` : ''}</td>
                <td>{t.entry_date}</td>
                <td className="r">{t.entry_price.toLocaleString('ja-JP', { maximumFractionDigits: 3 })}</td>
                <td>{t.exit_date ?? '保有中'}</td>
                <td className="r">{t.exit_price?.toLocaleString('ja-JP', { maximumFractionDigits: 3 }) ?? ''}</td>
                <td className={`r ${t.pnl != null && t.pnl < 0 ? 'neg' : ''}`}>{t.pnl == null ? '' : yen(t.pnl)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {result.trades.some((t) => t.price_unit) && <p className="muted">投資信託の約定価格・決済価格は1万口あたりの基準価額です。</p>}
    </section>
  )
}
