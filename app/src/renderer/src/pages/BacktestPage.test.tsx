import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import App from '../App'
import { META, RESULT } from '../lib/fixtures'

let FUNDS: any[] = []
let importHandler: (body: any) => any = (b) => ({ id: 'F1', name: b.name, start: '2018-10-31', end: '2026-12-16', rows: 1980, distributions: 0 })

function mockApi(backtest: (body: any) => any = () => RESULT) {
  const calls: any[] = []
  const api = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === '/meta') return META
    if (path === '/funds') return { funds: FUNDS }
    if (path === '/funds/import') {
      const b = JSON.parse(String(init?.body))
      calls.push({ import: b })
      const r = importHandler(b)
      if (!r.need_mapping) FUNDS = [...FUNDS, r]
      return r
    }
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
  FUNDS = []
  importHandler = (b) => ({ id: 'F1', name: b.name, start: '2018-10-31', end: '2026-12-16', rows: 1980, distributions: 0 })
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


it('fund kind shows import button and how-to', async () => {
  mockApi()
  await ready()
  await userEvent.click(screen.getByRole('radio', { name: '投資信託' }))
  expect(screen.getByLabelText('CSVファイル')).toBeInTheDocument()
  expect(screen.getByText(/投信総合検索ライブラリー/)).toBeInTheDocument()
})

it('imports a fund csv and runs backtest with it', async () => {
  const calls = mockApi()
  await ready()
  await userEvent.click(screen.getByRole('radio', { name: '投資信託' }))
  const file = new File(['年月日,基準価額(円)\n2024年01月04日,10000\n'], 'eMAXIS全世界.csv', { type: 'text/csv' })
  await userEvent.upload(screen.getByLabelText('CSVファイル'), file)
  expect(screen.getByLabelText('ファンド名')).toHaveValue('eMAXIS全世界')
  await userEvent.click(screen.getByRole('button', { name: '取り込む' }))
  await waitFor(() => expect(screen.getByLabelText('銘柄コード')).toHaveValue('F1'))
  const imp = calls.find((c) => c.import).import
  expect(imp.filename).toBe('eMAXIS全世界.csv')
  expect(atob(imp.content_b64).length).toBeGreaterThan(10)
  await userEvent.click(screen.getByRole('button', { name: '検証する' }))
  await waitFor(() => expect(calls.some((c) => c.assets)).toBe(true))
  expect(calls.find((c) => c.assets).assets[0]).toEqual({ kind: 'fund', code: 'F1', weight: 1 })
})

it('asks for column mapping on 422 and retries', async () => {
  const calls = mockApi()
  let first = true
  importHandler = (b) => {
    if (first) {
      first = false
      // preload は 422 の need_mapping を例外にせず本文を返す（contextBridge は Error の独自プロパティを渡せないため）
      return { need_mapping: true, error: '列を判定できませんでした', columns: ['a', 'b'], preview: [['2024/01/04', '1']] }
    }
    return { id: 'F1', name: b.name, start: '2024-01-04', end: '2024-01-05', rows: 2, distributions: 0 }
  }
  await ready()
  await userEvent.click(screen.getByRole('radio', { name: '投資信託' }))
  await userEvent.upload(screen.getByLabelText('CSVファイル'), new File(['a,b\n2024/01/04,1\n'], 'x.csv'))
  await userEvent.click(screen.getByRole('button', { name: '取り込む' }))
  await userEvent.selectOptions(await screen.findByLabelText('日付の列'), 'a')
  await userEvent.selectOptions(screen.getByLabelText('基準価額の列'), 'b')
  await userEvent.click(screen.getByRole('button', { name: 'この列で取り込む' }))
  await waitFor(() => expect(screen.getByLabelText('銘柄コード')).toHaveValue('F1'))
  expect(calls.filter((c) => c.import).at(-1).import.mapping).toEqual({ date: 'a', price: 'b', distribution: null })
})

it('adjusted label mentions distributions for funds', async () => {
  FUNDS = [{ id: 'F1', name: 'X', start: '', end: '', rows: 1, distributions: 0 }]
  mockApi()
  await ready()
  await userEvent.click(screen.getByRole('radio', { name: '投資信託' }))
  await userEvent.click(screen.getByText('詳細設定'))
  expect(screen.getByText(/分配金を再投資したものとして計算する/)).toBeInTheDocument()
})

it('same-name import asks before replacing', async () => {
  const calls = mockApi()
  importHandler = (b) =>
    b.overwrite
      ? { id: 'F1', name: b.name, start: '2024-01-04', end: '2024-01-05', rows: 2, distributions: 0 }
      : { exists: true, error: '「x」は取り込み済みです。置き換えますか？', name: b.name }
  await ready()
  await userEvent.click(screen.getByRole('radio', { name: '投資信託' }))
  await userEvent.upload(screen.getByLabelText('CSVファイル'), new File(['a'], 'x.csv'))
  await userEvent.click(screen.getByRole('button', { name: '取り込む' }))
  expect(await screen.findByText(/取り込み済みです/)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: '置き換える' }))
  await waitFor(() => expect(screen.getByLabelText('銘柄コード')).toHaveValue('F1'))
  expect(calls.filter((c) => c.import).at(-1).import.overwrite).toBe(true)
})

it('deletes an imported fund after confirming', async () => {
  FUNDS = [{ id: 'F1', name: 'X', start: '2024-01-04', end: '2024-01-05', rows: 2, distributions: 0 }]
  mockApi()
  await ready()
  await userEvent.click(screen.getByRole('radio', { name: '投資信託' }))
  await userEvent.click(screen.getByRole('button', { name: 'このファンドを削除' }))
  const api = (window as any).moshimo.api
  expect(api.mock.calls.some((c: any[]) => c[1]?.method === 'DELETE')).toBe(false)
  FUNDS = []
  await userEvent.click(screen.getByRole('button', { name: '削除する' }))
  await waitFor(() => expect(api.mock.calls.some((c: any[]) => c[0] === '/funds/F1' && c[1]?.method === 'DELETE')).toBe(true))
  expect(await screen.findByText('まだ取り込んだファンドがありません。')).toBeInTheDocument()
})

it('shows fund trade quantity in 口 with price unit note', async () => {
  FUNDS = [{ id: 'F1', name: 'X', start: '2024-01-04', end: '2024-01-05', rows: 2, distributions: 0 }]
  const fundResult = { ...RESULT, trades: [{ ...RESULT.trades[0], qty: 29412, qty_unit: '口', price_unit: '1万口あたり' }] }
  mockApi(() => fundResult)
  await ready()
  await userEvent.click(screen.getByRole('radio', { name: '投資信託' }))
  await userEvent.click(screen.getByRole('button', { name: '検証する' }))
  expect(await screen.findByText('29,412 口')).toBeInTheDocument()
  expect(screen.getByText(/1万口あたり/)).toBeInTheDocument()
})

it('suggests japanese stocks by company name and picks by click', async () => {
  const calls = mockApi()
  await ready()
  await userEvent.type(screen.getByLabelText('銘柄コード'), 'とよた')
  await userEvent.click(await screen.findByRole('option', { name: /トヨタ自動車/ }))
  expect(screen.getByLabelText('銘柄コード')).toHaveValue('7203')
  expect(screen.getByText(/トヨタ自動車（輸送用機器）/)).toBeInTheDocument()
  expect(screen.queryByRole('listbox')).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: '検証する' }))
  await waitFor(() => expect(calls).toHaveLength(1))
  expect(calls[0].assets[0]).toMatchObject({ kind: 'jp_stock', code: '7203' })
})

it('picks a suggestion with arrow keys and enter', async () => {
  mockApi()
  await ready()
  const input = screen.getByLabelText('銘柄コード')
  await userEvent.type(input, 'ﾄﾖﾀ')
  await userEvent.keyboard('{ArrowDown}{Enter}')
  expect(input).toHaveValue('7203')
})

it('suggests us stocks by katakana alias', async () => {
  mockApi()
  await ready()
  await userEvent.click(screen.getByRole('radio', { name: '米国株' }))
  await userEvent.type(screen.getByLabelText('銘柄コード'), 'あっぷる')
  await userEvent.click(await screen.findByRole('option', { name: /Apple/ }))
  expect(screen.getByLabelText('銘柄コード')).toHaveValue('AAPL')
})

it('shows data source credit for the stock list', async () => {
  mockApi()
  await ready()
  expect(screen.getByText(/EDINET/)).toBeInTheDocument()
})
