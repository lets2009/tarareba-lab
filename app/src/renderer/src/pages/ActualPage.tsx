import { useMemo, useState } from 'react'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { ActualResult, Benchmark } from '../lib/types'
import { pct, yen } from '../lib/format'
import { readBase64 } from '../lib/file'

const BENCHMARKS: { code: Benchmark; label: string }[] = [
  { code: 'N225', label: '日経平均株価' },
  { code: 'TOPIX', label: 'TOPIX（2009年以降）' },
  { code: 'SPX', label: 'S&P500（円換算）' },
  { code: 'ACWI', label: '全世界株 ACWI（円換算・2008年以降）' }
]
const yAxisYen = (v: number) => (Math.abs(v) >= 1e8 ? `${(v / 1e8).toFixed(1)}億` : Math.abs(v) >= 1e4 ? `${Math.round(v / 1e4)}万` : String(v))
const signed = (v: number | null | undefined) => (v == null ? '—' : v > 0 ? `+${yen(v)}` : yen(v))

export default function ActualPage() {
  const [files, setFiles] = useState<File[]>([])
  const [benchmark, setBenchmark] = useState<Benchmark>('N225')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<ActualResult | null>(null)

  const run = async () => {
    setBusy(true)
    setError(null)
    try {
      const payload = { benchmark, files: await Promise.all(files.map(async (f) => ({ filename: f.name, content_b64: await readBase64(f) }))) }
      setResult(await window.moshimo.api('/actual/analyze', { method: 'POST', body: JSON.stringify(payload) }))
    } catch (e: any) {
      setError(String(e?.message ?? e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="layout">
      <aside className="panel" aria-label="取引履歴の取り込み">
        <h2>実際の売買と比べる</h2>
        <p className="muted">
          楽天証券の取引履歴（国内株式・米国株式）を取り込み、あなたの実際の売買と「同じお金を指数に入れていたら」「売らずに持っていたら」を比べます。
        </p>
        <ol className="howto muted">
          <li>パソコンのブラウザで楽天証券にログイン</li>
          <li>「口座管理」→「取引履歴を見る」</li>
          <li>「国内株式」（米国株があれば「米国株式」も）を選び、期間を「すべて」にして表示</li>
          <li>「CSV形式で保存」</li>
        </ol>
        <label className="field">
          <span>取引履歴の CSV（複数選べます）</span>
          <input type="file" multiple accept=".csv,text/csv" aria-label="取引履歴CSV" onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
        </label>
        <label className="field">
          <span>比べる指数</span>
          <select aria-label="比べる指数" value={benchmark} onChange={(e) => setBenchmark(e.target.value as Benchmark)}>
            {BENCHMARKS.map((b) => <option key={b.code} value={b.code}>{b.label}</option>)}
          </select>
        </label>
        <button type="button" className="primary run" disabled={busy || files.length === 0} onClick={run}>{busy ? '計算中…（初回は少し時間がかかります）' : '比べる'}</button>
        <p className="muted">取り込んだ取引履歴は、この PC の中だけで計算し、保存も送信もしません（インターネットには株価の問い合わせだけを送ります）。</p>
        {error && <p className="error" role="alert">{error}</p>}
      </aside>
      <main className="main">
        {result ? <ActualView r={result} /> : <div className="empty">左で取引履歴の CSV を選んで「比べる」を押してください。<br />あなたの実際の売買と、同じお金を指数に入れていた場合を比べます。</div>}
      </main>
    </div>
  )
}

function ActualView({ r }: { r: ActualResult }) {
  const s = r.summary
  const curve = useMemo(() => r.curve.map(([d, a, b]) => ({ d, a, b })), [r])
  const cards = [
    { key: 'actual_pnl', label: 'あなたの累計損益', value: signed(s.actual_pnl), sub: `年率 ${pct(s.actual_xirr)}` },
    { key: 'bench_pnl', label: `もしも ${r.benchmark_name} だったら`, value: signed(s.bench_pnl), sub: `年率 ${pct(s.bench_xirr)}` },
    { key: 'diff', label: '差（あなた − 指数）', value: signed(s.diff), sub: s.diff >= 0 ? '指数に勝っています' : '指数に負けています' },
    { key: 'win_rate', label: '勝率', value: pct(s.win_rate, 0), sub: `売却 ${s.sells} 回` },
    { key: 'not_sold_total', label: 'もしも売らなかったら', value: signed(r.not_sold_total), sub: '今日まで持っていた場合との差の合計' }
  ]
  return (
    <section className="result" aria-label="比較結果">
      <p className="muted">
        取引 {r.trade_count} 件（{r.period[0]} 〜 {r.period[1]}）。指数との比較は {s.compare_start} から。
      </p>
      <div className="cards">
        {cards.map((c) => (
          <div className="card" key={c.key} data-testid={`actual-${c.key}`}>
            <div className="card-label">{c.label}</div>
            <div className="card-value">{c.value}</div>
            <div className="card-sub">{c.sub}</div>
          </div>
        ))}
      </div>

      <h3>累計損益の推移</h3>
      <div className="chart">
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={curve}>
            <CartesianGrid stroke="#eee" />
            <XAxis dataKey="d" minTickGap={60} />
            <YAxis tickFormatter={yAxisYen} width={60} />
            <Tooltip formatter={(v: any) => yen(v)} />
            <Legend />
            <Line name="あなたの売買" dataKey="a" stroke="#2563eb" dot={false} isAnimationActive={false} />
            <Line name={`もしも ${r.benchmark_name}`} dataKey="b" stroke="#9ca3af" dot={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>

      <h3>銘柄ごとの成績</h3>
      <div className="table-wrap">
        <table>
          <thead><tr><th>銘柄</th><th>実現損益</th><th>含み損益</th><th>合計</th><th>勝ち</th><th>負け</th><th>保有株数</th></tr></thead>
          <tbody>
            {r.by_symbol.map((x) => (
              <tr key={`${x.market}${x.code}`}>
                <td>{x.name}<span className="muted">（{x.code}）</span></td>
                <td className={`r ${x.realized < 0 ? 'neg' : ''}`}>{yen(x.realized)}</td>
                <td className={`r ${(x.unrealized ?? 0) < 0 ? 'neg' : ''}`}>{x.price_ok ? yen(x.unrealized) : '株価が取れません'}</td>
                <td className={`r ${(x.total ?? 0) < 0 ? 'neg' : ''}`}>{yen(x.total)}</td>
                <td className="r">{x.wins}</td>
                <td className="r">{x.losses}</td>
                <td className="r">{x.held_qty ? x.held_qty.toLocaleString('ja-JP', { maximumFractionDigits: 2 }) : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>もしも売らなかったら（売った株を今日まで持っていた場合）</h3>
      <div className="table-wrap">
        <table>
          <thead><tr><th>売却日</th><th>銘柄</th><th>売った株数</th><th>受け取った額</th><th>今日の価値</th><th>差</th></tr></thead>
          <tbody>
            {r.not_sold.map((x, i) => (
              <tr key={i}>
                <td>{x.date}</td>
                <td>{x.name}<span className="muted">（{x.code}）</span></td>
                <td className="r">{x.qty.toLocaleString('ja-JP')}</td>
                <td className="r">{yen(x.proceeds)}</td>
                <td className="r">{x.value_now == null ? '株価が取れません' : yen(x.value_now)}</td>
                <td className={`r ${(x.diff ?? 0) < 0 ? 'neg' : ''}`}>{x.diff == null ? '' : yen(x.diff)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">売った株数は売却時点の株数です。今日の価値は、その後の株式分割を反映して計算しています。</p>

      {r.notes.length > 0 && (
        <ul className="notes">
          {r.notes.map((n, i) => <li key={i}>{n}</li>)}
        </ul>
      )}
    </section>
  )
}
