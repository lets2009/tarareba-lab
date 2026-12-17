import type { StrategyMeta } from '../lib/types'

const FREQ: Record<string, string> = { M: '毎月', Q: '四半期ごと', Y: '毎年' }

export default function StrategyForm({ strategies, value, params, onStrategy, onParams }: {
  strategies: StrategyMeta[]
  value: string
  params: Record<string, number | string>
  onStrategy: (key: string) => void
  onParams: (p: Record<string, number | string>) => void
}) {
  const s = strategies.find((x) => x.key === value)
  return (
    <fieldset>
      <legend>戦略</legend>
      <label htmlFor="strategy" className="sr-only">戦略</label>
      <select id="strategy" value={value} onChange={(e) => onStrategy(e.target.value)}>
        {strategies.map((x) => <option key={x.key} value={x.key}>{x.name_ja}</option>)}
      </select>
      {s && <p className="muted">{s.description_ja}</p>}
      {s?.params.map((p) => (
        <label key={p.key} className="field">
          <span>{p.label_ja}</span>
          {p.choices ? (
            <select aria-label={p.label_ja} value={String(params[p.key] ?? p.default)} onChange={(e) => onParams({ ...params, [p.key]: e.target.value })}>
              {p.choices.map((c) => <option key={c} value={c}>{FREQ[c] ?? c}</option>)}
            </select>
          ) : (
            <input
              type="number"
              aria-label={p.label_ja}
              min={p.min}
              max={p.max}
              step={p.step}
              value={params[p.key] ?? p.default}
              onChange={(e) => onParams({ ...params, [p.key]: e.target.value === '' ? '' : Number(e.target.value) })}
            />
          )}
        </label>
      ))}
    </fieldset>
  )
}
