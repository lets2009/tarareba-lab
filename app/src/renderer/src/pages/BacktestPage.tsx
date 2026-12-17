import { useEffect, useMemo, useState } from 'react'
import AssetPicker, { defaultCode } from '../components/AssetPicker'
import StrategyForm from '../components/StrategyForm'
import ResultView from '../components/ResultView'
import type { AssetInput, FundInfo, Meta, Result } from '../lib/types'

const today = () => new Date().toISOString().slice(0, 10)
const defaults = (meta: Meta, key: string) =>
  Object.fromEntries((meta.strategies.find((s) => s.key === key)?.params ?? []).map((p) => [p.key, p.default]))

export default function BacktestPage({ meta }: { meta: Meta }) {
  const [strategy, setStrategy] = useState('ma_cross')
  const [params, setParams] = useState<Record<string, number | string>>(() => defaults(meta, 'ma_cross'))
  const [assets, setAssets] = useState<AssetInput[]>([{ kind: 'jp_stock', code: '', weight: 1 }])
  const [start, setStart] = useState('2010-01-01')
  const [end, setEnd] = useState(today())
  const [initialCash, setInitialCash] = useState(1_000_000)
  const [commissionPct, setCommissionPct] = useState(0)
  const [commissionFixed, setCommissionFixed] = useState(0)
  const [spread, setSpread] = useState(0.2)
  const [leverage, setLeverage] = useState(1)
  const [direction, setDirection] = useState<'long' | 'short' | 'both'>('long')
  const [useLot, setUseLot] = useState(true)
  const [adjusted, setAdjusted] = useState(true)
  const [currency, setCurrency] = useState<'JPY' | 'LOCAL'>('JPY')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<Result | null>(null)
  const [funds, setFunds] = useState<FundInfo[]>([])

  useEffect(() => {
    window.moshimo.api('/funds').then((j) => setFunds(j.funds ?? []), () => {})
  }, [])

  const fundImported = async (f: FundInfo, index: number) => {
    const j = await window.moshimo.api('/funds').catch(() => ({ funds: [f] }))
    setFunds(j.funds ?? [f])
    setAssets((prev) => prev.map((a, i) => (i === index ? { ...a, kind: 'fund', code: f.id } : a)))
  }

  const fundDelete = async (id: string) => {
    try {
      await window.moshimo.api(`/funds/${encodeURIComponent(id)}`, { method: 'DELETE' })
    } catch (e: any) {
      setError(String(e?.message ?? e))
      return
    }
    const j = await window.moshimo.api('/funds').catch(() => ({ funds: funds.filter((f) => f.id !== id) }))
    const rest: FundInfo[] = j.funds ?? []
    setFunds(rest)
    setAssets((prev) => prev.map((a) => (a.kind === 'fund' && a.code === id ? { ...a, code: rest[0]?.id ?? '' } : a)))
  }

  const multi = strategy === 'rebalance'
  const isFx = !multi && assets[0].kind === 'fx'
  const hasUsd = assets.some((a) => a.kind === 'us_stock' || (a.kind === 'index' && ['SPX', 'DJI', 'NDX'].includes(a.code)))
  const hasStock = assets.some((a) => a.kind === 'jp_stock' || a.kind === 'us_stock')
  const strategies = useMemo(() => meta.strategies, [meta])
  const allUsd = assets.every((a) => a.kind === 'us_stock' || (a.kind === 'index' && ['SPX', 'DJI', 'NDX'].includes(a.code)))
  const effCurrency = !multi && allUsd && currency === 'LOCAL' ? 'LOCAL' : 'JPY'
  const unit = effCurrency === 'LOCAL' ? 'ドル' : '円'
  const hasFund = assets.some((a) => a.kind === 'fund')
  const adjustLabel = hasFund && assets.every((a) => a.kind === 'fund') ? '分配金を再投資したものとして計算する' : hasFund ? '配当・分配金を再投資したものとして計算する' : '配当・分割を調整した価格を使う'

  const changeStrategy = (key: string) => {
    setStrategy(key)
    setParams(defaults(meta, key))
    setInitialCash(key === 'dca' ? 0 : 1_000_000)
    if (key === 'rebalance') setAssets([{ kind: 'index', code: defaultCode('index', meta), weight: 0.5 }, { kind: 'index', code: meta.index_presets[1]?.code ?? '', weight: 0.5 }])
    else if (multi) setAssets([{ kind: 'jp_stock', code: '', weight: 1 }])
    if (key !== 'rebalance' && assets[0].kind === 'fx' && key === 'dca') setAssets([{ kind: 'jp_stock', code: '', weight: 1 }])
  }

  const run = async () => {
    setError(null)
    if (assets.some((a) => !a.code.trim())) {
      setError('銘柄コードを入力してください')
      return
    }
    setBusy(true)
    try {
      const body = {
        assets: assets.map((a) => ({ kind: a.kind, code: a.code.trim(), weight: multi ? a.weight : 1 })),
        start,
        end,
        adjusted,
        strategy,
        params,
        initial_cash: initialCash,
        commission_rate: commissionPct / 100,
        commission_fixed: commissionFixed,
        spread_pips: spread,
        leverage: isFx ? leverage : 1,
        direction: isFx ? direction : 'long',
        use_lot: useLot,
        currency: effCurrency
      }
      setResult(await window.moshimo.api('/backtest', { method: 'POST', body: JSON.stringify(body) }))
    } catch (e: any) {
      setResult(null)
      setError(String(e?.message ?? e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="layout">
      <aside className="panel">
        <StrategyForm strategies={strategies} value={strategy} params={params} onStrategy={changeStrategy} onParams={setParams} />
        <AssetPicker assets={assets} meta={meta} funds={funds} multi={multi} onChange={setAssets} onFundImported={fundImported} onFundDelete={fundDelete} />
        <fieldset>
          <legend>期間</legend>
          <div className="row">
            <input type="date" aria-label="開始日" value={start} onChange={(e) => setStart(e.target.value)} />
            <span>〜</span>
            <input type="date" aria-label="終了日" value={end} onChange={(e) => setEnd(e.target.value)} />
          </div>
        </fieldset>
        <details>
          <summary>詳細設定</summary>
          <label className="field"><span>{strategy === 'dca' ? `最初にまとめて投資する額（${unit}）` : `初期資金（${unit}）`}</span>
            <input type="number" aria-label="初期資金" min={0} step={10000} value={initialCash} onChange={(e) => setInitialCash(Number(e.target.value))} />
          </label>
          {strategy !== 'dca' && strategy !== 'rebalance' && (
            <>
              <label className="field"><span>手数料（約定代金の%）</span>
                <input type="number" aria-label="手数料率" min={0} max={10} step={0.01} value={commissionPct} onChange={(e) => setCommissionPct(Number(e.target.value))} />
              </label>
              <label className="field"><span>手数料（1回あたり円）</span>
                <input type="number" aria-label="手数料（固定）" min={0} value={commissionFixed} onChange={(e) => setCommissionFixed(Number(e.target.value))} />
              </label>
            </>
          )}
          {isFx && (
            <>
              <label className="field"><span>スプレッド（pips）</span>
                <input type="number" aria-label="スプレッド" min={0} step={0.1} value={spread} onChange={(e) => setSpread(Number(e.target.value))} />
              </label>
              <label className="field"><span>レバレッジ（倍）</span>
                <input type="number" aria-label="レバレッジ（倍）" min={1} max={25} value={leverage} onChange={(e) => setLeverage(Number(e.target.value))} />
              </label>
              <label className="field"><span>売買の方向</span>
                <select aria-label="売買の方向" value={direction} onChange={(e) => setDirection(e.target.value as any)}>
                  <option value="long">買いのみ</option>
                  <option value="short">売りのみ</option>
                  <option value="both">買いと売りの両方（ドテン）</option>
                </select>
              </label>
            </>
          )}
          {hasStock && (
            <label className="check"><input type="checkbox" checked={useLot} onChange={(e) => setUseLot(e.target.checked)} /> 単元株（日本株は100株単位）で売買する</label>
          )}
          <label className="check"><input type="checkbox" checked={adjusted} onChange={(e) => setAdjusted(e.target.checked)} /> {adjustLabel}</label>
          {hasUsd && !multi && (
            <label className="field"><span>表示通貨</span>
              <select aria-label="表示通貨" value={currency} onChange={(e) => setCurrency(e.target.value as any)}>
                <option value="JPY">円（ドル円で換算）</option>
                <option value="LOCAL">現地通貨（ドル）</option>
              </select>
            </label>
          )}
        </details>
        <button className="primary run" onClick={run} disabled={busy}>{busy ? '計算中…' : '検証する'}</button>
        {error && <p className="error" role="alert">{error}</p>}
      </aside>
      <main className="main">
        {result ? <ResultView result={result} /> : <div className="empty">左で条件を選んで「検証する」を押してください。<br />過去の価格で、その売買ルールを続けていたらどうなったかを計算します。</div>}
      </main>
    </div>
  )
}
