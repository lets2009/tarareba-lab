import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import ActualPage from './ActualPage'
import App from '../App'
import { META } from '../lib/fixtures'

const ACTUAL = {
  summary: { actual_pnl: 988182, bench_pnl: 2626851, diff: -1638669, actual_xirr: 0.0536, bench_xirr: 0.0934, win_rate: 0.5, sells: 141, invested: 75498046, realized: 947502, compare_start: '2006-03-22' },
  curve: [['2006-03-22', 0, 0], ['2026-12-17', 988182, 2626851]],
  by_symbol: [{ code: '4680', name: 'ラウンドワン', market: 'jp', realized: 776790, unrealized: 57330, total: 834120, wins: 3, losses: 1, held_qty: 100, price_ok: true },
    { code: '4842', name: 'ＵＳＥＮ', market: 'jp', realized: -302973, unrealized: null, total: null, wins: 0, losses: 1, held_qty: 0, price_ok: false }],
  not_sold: [{ date: '2024-03-05', code: '4680', name: 'ラウンドワン', market: 'jp', qty: 1000, proceeds: 2170000, value_now: 4639150, diff: 2469150 },
    { date: '2008-01-05', code: '4842', name: 'ＵＳＥＮ', market: 'jp', qty: 50, proceeds: 100000, value_now: null, diff: null }],
  not_sold_total: 2469150,
  notes: ['投資信託は今回は対象外のため、投資信託の取引履歴は読み飛ばしました。'],
  benchmark_name: '日経平均株価',
  period: ['2006-03-22', '2026-12-17'],
  trade_count: 309
}

function mock(handler: (body: any) => any = () => ACTUAL) {
  const calls: any[] = []
  const api = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === '/meta') return META
    if (path === '/funds') return { funds: [] }
    if (path === '/actual/analyze') {
      const b = JSON.parse(String(init?.body))
      calls.push(b)
      return handler(b)
    }
    return {}
  })
  ;(window as any).moshimo = { api, onEngineEvent: vi.fn(), openExternal: vi.fn(), saveCsv: vi.fn(async () => true) }
  return calls
}

const files = () => [new File(['a'], 'tradehistory(JP)_1.csv'), new File(['b'], 'tradehistory(US)_1.csv')]

it('sends files and benchmark', async () => {
  const calls = mock()
  render(<ActualPage />)
  expect(screen.getByText(/保存も送信もしません/)).toBeInTheDocument()
  await userEvent.upload(screen.getByLabelText('取引履歴CSV'), files())
  await userEvent.selectOptions(screen.getByLabelText('比べる指数'), 'SPX')
  await userEvent.click(screen.getByRole('button', { name: '比べる' }))
  await waitFor(() => expect(calls).toHaveLength(1))
  expect(calls[0].benchmark).toBe('SPX')
  expect(calls[0].files.map((f: any) => f.filename)).toEqual(['tradehistory(JP)_1.csv', 'tradehistory(US)_1.csv'])
  expect(calls[0].files[0].content_b64.length).toBeGreaterThan(0)
})

it('default benchmark is nikkei', () => {
  mock()
  render(<ActualPage />)
  expect(screen.getByLabelText('比べる指数')).toHaveValue('N225')
})

it('shows summary, symbols and not-sold list', async () => {
  mock()
  render(<ActualPage />)
  await userEvent.upload(screen.getByLabelText('取引履歴CSV'), files())
  await userEvent.click(screen.getByRole('button', { name: '比べる' }))
  expect(await screen.findByTestId('actual-actual_pnl')).toHaveTextContent('988,182 円')
  expect(screen.getByTestId('actual-bench_pnl')).toHaveTextContent('2,626,851 円')
  expect(screen.getByTestId('actual-diff')).toHaveTextContent('-1,638,669 円')
  expect(screen.getAllByText('ラウンドワン').length).toBeGreaterThan(0)
  expect(screen.getByText('2,469,150 円', { selector: 'td' })).toBeInTheDocument()
  expect(screen.getAllByText('株価が取れません').length).toBeGreaterThan(0)
  expect(screen.getByText(/投資信託は今回は対象外/)).toBeInTheDocument()
})

it('shows error from engine', async () => {
  mock(() => { throw new Error('楽天証券の取引履歴 CSV ではないようです') })
  render(<ActualPage />)
  await userEvent.upload(screen.getByLabelText('取引履歴CSV'), files())
  await userEvent.click(screen.getByRole('button', { name: '比べる' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('楽天証券の取引履歴 CSV ではないようです')
})

it('app has tabs to switch to the actual page', async () => {
  localStorage.setItem('moshimo.firstRunAccepted', '1')
  mock()
  render(<App />)
  await userEvent.click(await screen.findByRole('tab', { name: '実際の売買と比べる' }))
  expect(screen.getByLabelText('取引履歴CSV')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('tab', { name: '戦略を試す' }))
  expect(screen.getByLabelText('戦略')).toBeInTheDocument()
})

it('tabs look like tabs: each has a description and controls a labelled panel', async () => {
  localStorage.setItem('moshimo.firstRunAccepted', '1')
  mock()
  render(<App />)
  const t1 = await screen.findByRole('tab', { name: '戦略を試す' })
  expect(t1).toHaveAttribute('aria-selected', 'true')
  expect(screen.getByText('売買ルールを過去の価格で計算')).toBeInTheDocument()
  expect(screen.getByText('楽天の取引履歴を指数と比べる')).toBeInTheDocument()
  expect(screen.getByRole('tabpanel', { name: '戦略を試す' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('tab', { name: '実際の売買と比べる' }))
  expect(screen.getByRole('tabpanel', { name: '実際の売買と比べる' })).toBeInTheDocument()
  expect(screen.getByRole('tab', { name: '実際の売買と比べる' })).toHaveAttribute('aria-selected', 'true')
})
