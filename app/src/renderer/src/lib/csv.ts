import type { Trade } from './types'
import { num } from './format'

const esc = (v: string) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v)

export function tradesToCsv(trades: Trade[]): string {
  const head = ['銘柄', '種別', '売買', '数量', '約定日', '約定価格', '決済日', '決済価格', '損益']
  const rows = trades.map((t) => [
    t.name,
    t.note,
    t.side === 'long' ? '買い' : '売り',
    num(t.qty),
    t.entry_date,
    num(t.entry_price),
    t.exit_date ?? '',
    num(t.exit_price),
    num(t.pnl)
  ])
  return [head, ...rows].map((r) => r.map((c) => esc(String(c))).join(',')).join('\n') + '\n'
}
