import { test, expect, _electron as electron, type ElectronApplication } from '@playwright/test'
import { execFileSync, spawn } from 'node:child_process'
import { mkdtempSync, existsSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

// 起動中のアプリでファイルが使えないときは MOSHIMO_E2E_DIST で別の出力先を指定できる
const EXE = join(__dirname, '..', process.env.MOSHIMO_E2E_DIST ?? 'dist', 'win-unpacked', 'タラレバラボ.exe')

function engineRunning(): boolean {
  const out = execFileSync('tasklist', ['/FI', 'IMAGENAME eq moshimo-engine.exe', '/NH'], { encoding: 'utf8' })
  return out.toLowerCase().includes('moshimo-engine.exe')
}

async function launch(userData: string): Promise<ElectronApplication> {
  return electron.launch({ executablePath: EXE, env: { ...process.env, MOSHIMO_FAKE_DATA: '1', MOSHIMO_USER_DATA: userData } })
}

test.beforeAll(() => {
  expect(existsSync(EXE), `パッケージ版が見つかりません: ${EXE}`).toBe(true)
})

test('launch → run ma_cross on fake data → result cards visible', async () => {
  const app = await launch(mkdtempSync(join(tmpdir(), 'moshimo-e2e-')))
  const w = await app.firstWindow()
  await w.getByRole('button', { name: '同意して始める' }).click()
  await w.locator('#code0').fill('7203')
  await w.getByRole('button', { name: '検証する' }).click()
  await expect(w.getByTestId('metric-final_equity')).toContainText('円', { timeout: 60_000 })
  await expect(w.getByRole('contentinfo')).toContainText('投資助言ではありません')
  await app.close()
})

test('engine process gone after app close', async () => {
  const app = await launch(mkdtempSync(join(tmpdir(), 'moshimo-e2e-')))
  const w = await app.firstWindow()
  await expect(w.locator('#strategy')).toBeVisible({ timeout: 60_000 })
  expect(engineRunning()).toBe(true)
  await app.close()
  await expect.poll(engineRunning, { timeout: 15_000 }).toBe(false)
})

test('second launch exits and keeps the first window', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'moshimo-e2e-'))
  const app = await launch(dir)
  const w = await app.firstWindow()
  await expect(w.locator('#strategy')).toBeVisible({ timeout: 60_000 })
  const second = spawn(EXE, [], { env: { ...process.env, MOSHIMO_FAKE_DATA: '1', MOSHIMO_USER_DATA: dir } })
  const code = await new Promise<number | null>((resolve) => second.on('exit', resolve))
  expect(code).toBe(0)
  await expect(w.locator('#strategy')).toBeVisible()
  await app.close()
})

test('second launch brings a hidden or minimized first window back', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'moshimo-e2e-'))
  const app = await launch(dir)
  const w = await app.firstWindow()
  await expect(w.locator('#strategy')).toBeVisible({ timeout: 60_000 })
  for (const hide of ['hide', 'minimize'] as const) {
    await app.evaluate(({ BrowserWindow }, h) => { const b = BrowserWindow.getAllWindows()[0]; h === 'hide' ? b.hide() : b.minimize() }, hide)
    const second = spawn(EXE, [], { env: { ...process.env, MOSHIMO_FAKE_DATA: '1', MOSHIMO_USER_DATA: dir } })
    await new Promise((resolve) => second.on('exit', resolve))
    await expect
      .poll(() => app.evaluate(({ BrowserWindow }) => { const b = BrowserWindow.getAllWindows()[0]; return b.isVisible() && !b.isMinimized() }), { timeout: 5_000 })
      .toBe(true)
  }
  await app.close()
})

test('startup steps and second launch are written to the log file', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'moshimo-e2e-'))
  const app = await launch(dir)
  const w = await app.firstWindow()
  await expect(w.locator('#strategy')).toBeVisible({ timeout: 60_000 })
  const second = spawn(EXE, [], { env: { ...process.env, MOSHIMO_FAKE_DATA: '1', MOSHIMO_USER_DATA: dir } })
  await new Promise((resolve) => second.on('exit', resolve))
  await app.close()
  const log = readFileSync(join(dir, 'logs', 'main.log'), 'utf8')
  expect(log).toContain('起動')
  expect(log).toContain('エンジン準備完了')
  expect(log).toContain('すでに起動中')
  expect(log).toContain('終了')
})

test('window cannot navigate away from the app', async () => {
  const app = await launch(mkdtempSync(join(tmpdir(), 'moshimo-e2e-')))
  const w = await app.firstWindow()
  await expect(w.locator('#strategy')).toBeVisible({ timeout: 60_000 })
  const before = w.url()
  await w.evaluate(() => { location.href = 'https://example.com/' }).catch(() => {})
  await w.waitForTimeout(1500)
  expect(w.url()).toBe(before)
  await app.close()
})

test('import a fund csv (kyokai format, Shift_JIS) and run monthly investing', async () => {
  const app = await launch(mkdtempSync(join(tmpdir(), 'moshimo-e2e-')))
  const w = await app.firstWindow()
  await w.getByRole('button', { name: '同意して始める' }).click()
  await w.locator('#strategy').selectOption('dca')
  await w.getByRole('radio', { name: '投資信託' }).click()
  await w.getByLabel('CSVファイル').setInputFiles(join(__dirname, 'fixtures', 'sample-fund.csv'))
  await w.getByLabel('ファンド名').fill('サンプル投信')
  await w.getByRole('button', { name: '取り込む' }).click()
  await expect(w.locator('#code0')).toContainText('サンプル投信')
  await w.getByRole('button', { name: '検証する' }).click()
  await expect(w.getByTestId('metric-final_equity')).toContainText('円', { timeout: 60_000 })
  await expect(w.locator('table')).toContainText('サンプル投信')
  await app.close()
})

test('import rakuten csv and compare with index', async () => {
  const app = await launch(mkdtempSync(join(tmpdir(), 'moshimo-e2e-')))
  const w = await app.firstWindow()
  await w.getByRole('button', { name: '同意して始める' }).click()
  await w.getByRole('tab', { name: '実際の売買と比べる' }).click()
  await w.getByLabel('取引履歴CSV').setInputFiles(join(__dirname, 'fixtures', 'rakuten-jp.csv'))
  await w.getByRole('button', { name: '比べる' }).click()
  await expect(w.getByTestId('actual-actual_pnl')).toContainText('円', { timeout: 60_000 })
  await expect(w.getByText('テスト廃止').first()).toBeVisible()
  await expect(w.getByText(/株価が取れない銘柄（上場廃止/)).toBeVisible()
  await app.close()
})
