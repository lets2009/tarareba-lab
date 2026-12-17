import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import App from '../App'
import { META, RESULT } from '../lib/fixtures'

function mockApi(backtest: (body: any) => any = () => RESULT) {
  const calls: any[] = []
  const api = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === '/meta') return META
    if (path === '/backtest') {
      const body = JSON.parse(String(init?.body))
      calls.push(body)
      return backtest(body)
    }
    return { ok: true }
  })
  ;(window as any).moshimo = { api, onEngineEvent: vi.fn(), openExternal: vi.fn(), saveCsv: vi.fn(async () => true) }
  return calls
}

beforeEach(() => {
  localStorage.setItem('moshimo.firstRunAccepted', '1')
})

async function ready() {
  render(<App />)
  await screen.findByLabelText('戦略')
}

it('builds param inputs from /meta', async () => {
  mockApi()
  await ready()
  await userEvent.selectOptions(screen.getByLabelText('戦略'), 'ma_cross')
  expect(screen.getByLabelText('短期（日）')).toHaveValue(20)
  expect(screen.getByLabelText('長期（日）')).toHaveValue(75)
})

it('shows direction selector only for FX', async () => {
  mockApi()
  await ready()
  expect(screen.queryByLabelText('売買の方向')).toBeNull()
  await userEvent.click(screen.getByRole('radio', { name: 'FX' }))
  expect(screen.getByLabelText('売買の方向')).toBeInTheDocument()
  expect(screen.getByLabelText('レバレッジ（倍）')).toHaveValue(1)
})

it('posts backtest body with defaults', async () => {
  const calls = mockApi()
  await ready()
  await userEvent.type(screen.getByLabelText('銘柄コード'), '7203')
  await userEvent.click(screen.getByRole('button', { name: '検証する' }))
  await waitFor(() => expect(calls).toHaveLength(1))
  expect(calls[0]).toMatchObject({
    assets: [{ kind: 'jp_stock', code: '7203', weight: 1 }],
    initial_cash: 1000000,
    leverage: 1,
    spread_pips: 0.2,
    use_lot: true,
    adjusted: true,
    currency: 'JPY',
    direction: 'long'
  })
})

it('dca defaults initial cash to zero', async () => {
  const calls = mockApi()
  await ready()
  await userEvent.selectOptions(screen.getByLabelText('戦略'), 'dca')
  await userEvent.type(screen.getByLabelText('銘柄コード'), '7203')
  await userEvent.click(screen.getByRole('button', { name: '検証する' }))
  await waitFor(() => expect(calls).toHaveLength(1))
  expect(calls[0].initial_cash).toBe(0)
  expect(calls[0].params).toEqual({ monthly: 30000, day: 1 })
})

it('shows Japanese error from API', async () => {
  mockApi(() => {
    throw new Error('銘柄が見つかりません（9999）')
  })
  await ready()
  await userEvent.type(screen.getByLabelText('銘柄コード'), '9999')
  await userEvent.click(screen.getByRole('button', { name: '検証する' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('銘柄が見つかりません（9999）')
})

it('renders metric cards with benchmark', async () => {
  mockApi()
  await ready()
  await userEvent.type(screen.getByLabelText('銘柄コード'), '7203')
  await userEvent.click(screen.getByRole('button', { name: '検証する' }))
  const card = await screen.findByTestId('metric-final_equity')
  expect(card).toHaveTextContent('1,200,000')
  expect(card).toHaveTextContent('買い持ち')
  expect(card).toHaveTextContent('1,100,000')
  expect(screen.getByText('税金は考慮していません（税引前）。')).toBeInTheDocument()
  expect(within(screen.getByRole('table')).getAllByRole('row')).toHaveLength(3)
})

it('first-run notice shown once', async () => {
  localStorage.removeItem('moshimo.firstRunAccepted')
  mockApi()
  render(<App />)
  const dlg = await screen.findByRole('dialog')
  expect(dlg).toHaveTextContent('投資助言ではありません')
  await userEvent.click(within(dlg).getByRole('button', { name: '同意して始める' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(localStorage.getItem('moshimo.firstRunAccepted')).toBe('1')
})

it('no forbidden words in rendered UI', async () => {
  mockApi()
  await ready()
  await userEvent.type(screen.getByLabelText('銘柄コード'), '7203')
  await userEvent.click(screen.getByRole('button', { name: '検証する' }))
  await screen.findByTestId('metric-final_equity')
  expect(document.body.textContent).not.toMatch(/おすすめ|推奨|儲かる/)
})

it('disclaimer always in footer', async () => {
  mockApi()
  await ready()
  expect(screen.getByRole('contentinfo')).toHaveTextContent('投資助言ではありません')
})

it('shows engine restart message', async () => {
  mockApi()
  await ready()
  const cb = (window as any).moshimo.onEngineEvent.mock.calls[0][0]
  cb('restarted')
  expect(await screen.findByText(/計算エンジンが停止しました。再起動しました/)).toBeInTheDocument()
})


it('shows dollars when result is in USD', async () => {
  mockApi(() => ({ ...RESULT, display_currency: 'USD' }))
  await ready()
  await userEvent.click(screen.getByRole('radio', { name: '米国株' }))
  await userEvent.type(screen.getByLabelText('銘柄コード'), 'AAPL')
  await userEvent.click(screen.getByText('詳細設定'))
  await userEvent.selectOptions(screen.getByLabelText('表示通貨'), 'LOCAL')
  expect(screen.getByText('初期資金（ドル）')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: '検証する' }))
  const card = await screen.findByTestId('metric-final_equity')
  expect(card).toHaveTextContent('1,200,000 ドル')
  expect(card).not.toHaveTextContent('円')
})

it('currency selector hidden for rebalance', async () => {
  mockApi()
  await ready()
  await userEvent.selectOptions(screen.getByLabelText('戦略'), 'rebalance')
  await userEvent.click(screen.getByText('詳細設定'))
  expect(screen.queryByLabelText('表示通貨')).toBeNull()
})
