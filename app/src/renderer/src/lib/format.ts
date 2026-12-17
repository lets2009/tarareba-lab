const yenFmt = new Intl.NumberFormat('ja-JP', { maximumFractionDigits: 0 })
export const yen = (v: number | null | undefined) => (v == null ? '—' : `${yenFmt.format(Math.round(v))} 円`)
export const pct = (v: number | null | undefined, digits = 1) => (v == null ? '—' : `${(v * 100).toFixed(digits)}%`)
export const num = (v: number | null | undefined) => (v == null ? '' : String(Math.round(v * 1e6) / 1e6))
