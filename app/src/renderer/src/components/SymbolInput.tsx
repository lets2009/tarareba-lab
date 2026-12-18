import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { searchSymbols, type SymbolEntry } from '../lib/symbolSearch'
import JP from '../data/symbols-jp.json'
import US_LIST from '../data/symbols-us.json'
import US_ALIASES from '../data/us-aliases.json'

// 米国株: SEC の一覧に、日本語の別名（カタカナ）を重ねる
const US: SymbolEntry[] = (() => {
  const m = new Map<string, SymbolEntry>((US_LIST as SymbolEntry[]).map((e) => [e.c, e]))
  for (const a of US_ALIASES as SymbolEntry[]) m.set(a.c, { ...(m.get(a.c) ?? {}), ...a })
  return [...m.values()]
})()

export default function SymbolInput({ id, market, value, onChange }: { id: string; market: 'jp' | 'us'; value: string; onChange: (code: string) => void }) {
  const list = market === 'jp' ? (JP as SymbolEntry[]) : US
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const listId = useId()
  const closeTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const show = () => {
    // 離れた直後に戻って入力したとき、閉じる予約で候補が消えないようにする
    if (closeTimer.current) clearTimeout(closeTimer.current)
    closeTimer.current = null
    setOpen(true)
  }
  const hits = useMemo(() => (open ? searchSymbols(list, value) : []), [list, value, open])
  const chosen = useMemo(() => list.find((e) => e.c === value.trim().toUpperCase()), [list, value])
  useEffect(() => setActive(-1), [value])

  const pick = (e: SymbolEntry) => {
    onChange(e.c)
    setOpen(false)
  }

  return (
    <div className="symbol-input">
      <input
        id={id}
        aria-label="銘柄コード"
        role="combobox"
        aria-expanded={hits.length > 0}
        aria-controls={listId}
        aria-autocomplete="list"
        autoComplete="off"
        value={value}
        placeholder={market === 'jp' ? '会社名かコード（例: トヨタ、7203）' : '会社名かティッカー（例: アップル、AAPL）'}
        onChange={(e) => {
          onChange(e.target.value)
          show()
        }}
        onFocus={show}
        onBlur={() => {
          closeTimer.current = setTimeout(() => setOpen(false), 150)
        }}
        onKeyDown={(e) => {
          if (!hits.length) return
          if (e.key === 'ArrowDown') {
            e.preventDefault()
            setActive((a) => Math.min(a + 1, hits.length - 1))
          } else if (e.key === 'ArrowUp') {
            e.preventDefault()
            setActive((a) => Math.max(a - 1, 0))
          } else if (e.key === 'Enter' && active >= 0) {
            e.preventDefault()
            pick(hits[active])
          } else if (e.key === 'Escape') {
            setOpen(false)
          }
        }}
      />
      {hits.length > 0 && (
        <ul id={listId} role="listbox" className="symbol-list">
          {hits.map((h, i) => (
            <li
              key={h.c}
              role="option"
              aria-selected={i === active}
              className={i === active ? 'active' : ''}
              onMouseDown={(e) => {
                e.preventDefault() // 入力欄のフォーカスを外さない
                pick(h)
              }}
            >
              <span className="sym-code">{h.c}</span> {h.n}
              {h.i && <span className="muted">（{h.i}）</span>}
            </li>
          ))}
        </ul>
      )}
      {chosen && !hits.length && <div className="muted sym-chosen">{chosen.n}{chosen.i ? `（${chosen.i}）` : ''}</div>}
    </div>
  )
}
