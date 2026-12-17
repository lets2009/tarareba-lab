import { useState } from 'react'
import type { AssetInput, AssetKind, FundInfo, Meta } from '../lib/types'
import FundImport from './FundImport'

const KINDS: { kind: AssetKind; label: string }[] = [
  { kind: 'jp_stock', label: '日本株' },
  { kind: 'us_stock', label: '米国株' },
  { kind: 'index', label: '指数' },
  { kind: 'fund', label: '投資信託' },
  { kind: 'fx', label: 'FX' }
]

export const defaultCode = (kind: AssetKind, meta: Meta, funds: FundInfo[] = []) =>
  kind === 'index' ? meta.index_presets[0]?.code ?? '' : kind === 'fx' ? meta.fx_pairs[0] ?? '' : kind === 'fund' ? funds[0]?.id ?? '' : ''

function FundDelete({ fund, onDelete }: { fund: FundInfo; onDelete: (id: string) => Promise<void> }) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  if (!asking) return <button type="button" className="link" onClick={() => setAsking(true)}>このファンドを削除</button>
  return (
    <span className="confirm">
      「{fund.name}」を削除しますか？
      <button type="button" disabled={busy} onClick={async () => { setBusy(true); try { await onDelete(fund.id) } finally { setBusy(false); setAsking(false) } }}>削除する</button>
      <button type="button" onClick={() => setAsking(false)}>やめる</button>
    </span>
  )
}

function CodeInput({ asset, meta, funds, onChange, id, onFundDelete }: { asset: AssetInput; meta: Meta; funds: FundInfo[]; onChange: (a: AssetInput) => void; id: string; onFundDelete?: (id: string) => Promise<void> }) {
  if (asset.kind === 'fund') {
    const cur = funds.find((f) => f.id === asset.code)
    return funds.length ? (
      <>
        <select id={id} aria-label="銘柄コード" value={asset.code} onChange={(e) => onChange({ ...asset, code: e.target.value })}>
          {funds.map((f) => <option key={f.id} value={f.id}>{f.name}（{f.start}〜{f.end}）</option>)}
        </select>
        {cur && onFundDelete && <FundDelete key={cur.id} fund={cur} onDelete={onFundDelete} />}
      </>
    ) : (
      <p className="muted">まだ取り込んだファンドがありません。</p>
    )
  }
  if (asset.kind === 'index')
    return (
      <select id={id} aria-label="銘柄コード" value={asset.code} onChange={(e) => onChange({ ...asset, code: e.target.value })}>
        {meta.index_presets.map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}
      </select>
    )
  if (asset.kind === 'fx')
    return (
      <select id={id} aria-label="銘柄コード" value={asset.code} onChange={(e) => onChange({ ...asset, code: e.target.value })}>
        {meta.fx_pairs.map((p) => <option key={p} value={p}>{p.slice(0, 3)}/{p.slice(3)}</option>)}
      </select>
    )
  return (
    <input
      id={id}
      aria-label="銘柄コード"
      value={asset.code}
      placeholder={asset.kind === 'jp_stock' ? '例: 7203' : '例: AAPL'}
      onChange={(e) => onChange({ ...asset, code: e.target.value })}
    />
  )
}

function KindRadios({ asset, meta, funds, onChange, name, allowFx = true }: { asset: AssetInput; meta: Meta; funds: FundInfo[]; onChange: (a: AssetInput) => void; name: string; allowFx?: boolean }) {
  return (
    <div className="radios" role="radiogroup" aria-label="資産の種類">
      {KINDS.filter((k) => allowFx || k.kind !== 'fx').map((k) => (
        <label key={k.kind}>
          <input type="radio" name={name} checked={asset.kind === k.kind} onChange={() => onChange({ ...asset, kind: k.kind, code: defaultCode(k.kind, meta, funds) })} />
          {k.label}
        </label>
      ))}
    </div>
  )
}

export default function AssetPicker({ assets, meta, funds, multi, onChange, onFundImported, onFundDelete }: {
  assets: AssetInput[]
  meta: Meta
  funds: FundInfo[]
  multi: boolean
  onChange: (a: AssetInput[]) => void
  onFundImported: (f: FundInfo, index: number) => void
  onFundDelete?: (id: string) => Promise<void>
}) {
  if (!multi) {
    const a = assets[0]
    const set = (x: AssetInput) => onChange([{ ...x, weight: 1 }])
    return (
      <fieldset>
        <legend>銘柄</legend>
        <KindRadios asset={a} meta={meta} funds={funds} onChange={set} name="kind0" />
        <CodeInput asset={a} meta={meta} funds={funds} onChange={set} id="code0" onFundDelete={onFundDelete} />
        {a.kind === 'fund' && <FundImport onImported={(f) => onFundImported(f, 0)} />}
      </fieldset>
    )
  }
  const update = (i: number, x: AssetInput) => onChange(assets.map((a, j) => (j === i ? x : a)))
  const total = assets.reduce((s, a) => s + (Number(a.weight) || 0), 0)
  return (
    <fieldset>
      <legend>銘柄と配分（最大5件）</legend>
      {assets.map((a, i) => (
        <div className="asset-row" key={i}>
          <KindRadios asset={a} meta={meta} funds={funds} onChange={(x) => update(i, x)} name={`kind${i}`} allowFx={false} />
          <CodeInput asset={a} meta={meta} funds={funds} onChange={(x) => update(i, x)} id={`code${i}`} onFundDelete={onFundDelete} />
          {a.kind === 'fund' && <FundImport onImported={(f) => onFundImported(f, i)} />}
          <label>
            配分（%）
            <input type="number" min={0} max={100} value={Math.round(a.weight * 1000) / 10} onChange={(e) => update(i, { ...a, weight: Number(e.target.value) / 100 })} />
          </label>
          {assets.length > 1 && <button type="button" onClick={() => onChange(assets.filter((_, j) => j !== i))}>削除</button>}
        </div>
      ))}
      {assets.length < 5 && (
        <button type="button" onClick={() => onChange([...assets, { kind: 'index', code: defaultCode('index', meta), weight: 0 }])}>銘柄を追加</button>
      )}
      <p className={Math.abs(total - 1) > 1e-6 ? 'warn' : 'muted'}>配分の合計: {Math.round(total * 1000) / 10}%</p>
    </fieldset>
  )
}
