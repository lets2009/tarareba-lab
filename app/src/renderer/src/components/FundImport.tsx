import { useState } from 'react'
import type { FundInfo } from '../lib/types'

const LIB_URL = 'https://toushin-lib.fwg.ne.jp/FdsWeb/'

function readBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onload = () => resolve(String(r.result).replace(/^data:[^,]*,/, ''))
    r.onerror = () => reject(new Error('ファイルを読み込めませんでした'))
    r.readAsDataURL(file)
  })
}

export default function FundImport({ onImported }: { onImported: (f: FundInfo) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [need, setNeed] = useState<{ columns: string[]; preview: string[][] } | null>(null)
  const [exists, setExists] = useState<string | null>(null)
  const [lastMapping, setLastMapping] = useState<{ date: string; price: string; distribution: string | null } | undefined>(undefined)
  const [map, setMap] = useState<{ date: string; price: string; distribution: string }>({ date: '', price: '', distribution: '' })

  const send = async (mapping?: { date: string; price: string; distribution: string | null }, overwrite = false) => {
    if (!file) return
    setBusy(true)
    setError(null)
    setExists(null)
    setLastMapping(mapping)
    try {
      const body = { filename: file.name, content_b64: await readBase64(file), name, ...(mapping ? { mapping } : {}), ...(overwrite ? { overwrite: true } : {}) }
      const r = await window.moshimo.api('/funds/import', { method: 'POST', body: JSON.stringify(body) })
      if (r?.need_mapping) {
        setNeed({ columns: r.columns, preview: r.preview })
        return
      }
      if (r?.exists) {
        setExists(r.error)
        return
      }
      setNeed(null)
      setFile(null)
      onImported(r as FundInfo)
    } catch (e: any) {
      setError(String(e?.message ?? e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fund-import">
      <p className="muted">
        基準価額の CSV を取り込みます。
        <a href="#" onClick={(e) => { e.preventDefault(); window.moshimo.openExternal(LIB_URL) }}>投信総合検索ライブラリー</a>
        （資産運用業協会）でファンドを検索し、ファンドのページから基準価額の CSV をダウンロードしてください。運用会社のサイトの CSV も使えます。
      </p>
      <label className="field">
        <span>CSVファイル</span>
        <input
          type="file"
          aria-label="CSVファイル"
          accept=".csv,text/csv"
          onChange={(e) => {
            const f = e.target.files?.[0] ?? null
            setFile(f)
            setNeed(null)
            setExists(null)
            if (f) setName(f.name.replace(/\.[^.]+$/, ''))
          }}
        />
      </label>
      {file && (
        <>
          <label className="field">
            <span>ファンド名</span>
            <input aria-label="ファンド名" value={name} onChange={(e) => { setName(e.target.value); setExists(null) }} />
          </label>
          {!need && <button type="button" onClick={() => send()} disabled={busy}>{busy ? '取り込み中…' : '取り込む'}</button>}
        </>
      )}
      {need && (
        <div className="mapping">
          <p className="warn">列を自動で判定できませんでした。どの列が日付・基準価額かを選んでください。</p>
          {(['date', 'price', 'distribution'] as const).map((k) => (
            <label className="field" key={k}>
              <span>{k === 'date' ? '日付の列' : k === 'price' ? '基準価額の列' : '分配金の列（なければ空欄）'}</span>
              <select aria-label={k === 'date' ? '日付の列' : k === 'price' ? '基準価額の列' : '分配金の列'} value={map[k]} onChange={(e) => setMap({ ...map, [k]: e.target.value })}>
                <option value="">（選択）</option>
                {need.columns.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </label>
          ))}
          <div className="table-wrap"><table><thead><tr>{need.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>{need.preview.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{v}</td>)}</tr>)}</tbody></table></div>
          <button type="button" disabled={busy || !map.date || !map.price} onClick={() => send({ date: map.date, price: map.price, distribution: map.distribution || null })}>この列で取り込む</button>
        </div>
      )}
      {exists && (
        <div className="exists">
          <p className="warn">{exists}（置き換えると、前に取り込んだデータは消えます。別のファンドならファンド名を変えてください）</p>
          <button type="button" disabled={busy} onClick={() => send(lastMapping, true)}>置き換える</button>
        </div>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  )
}
