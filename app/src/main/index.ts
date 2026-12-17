import { app, BrowserWindow, ipcMain, dialog, shell } from 'electron'
import { join } from 'node:path'
import { writeFile } from 'node:fs/promises'
import { EngineProcess } from './engine'
import { setupAutoUpdate } from './updater'

const isDev = !app.isPackaged
// 通しテスト用: 設定・キャッシュの保存先を差し替える
if (process.env.MOSHIMO_USER_DATA) app.setPath('userData', process.env.MOSHIMO_USER_DATA)
let win: BrowserWindow | null = null
let engine: EngineProcess | null = null
let engineReady: Promise<unknown> | null = null

const ALLOWED_EXTERNAL = [/^https:\/\/mileage-techno\.com\//, /^https:\/\/github\.com\/lets2009\/moshimo-backtest/, /^https:\/\/finance\.yahoo\.com\//, /^https:\/\/toushin-lib\.fwg\.ne\.jp\//]

function engineCommand(): { command: string; args: string[]; cwd?: string } {
  if (isDev) {
    const cwd = join(app.getAppPath(), '..', 'engine')
    return { command: join(cwd, '.venv', 'Scripts', 'python.exe'), args: ['-m', 'moshimo'], cwd }
  }
  const dir = join(process.resourcesPath, 'engine', 'moshimo-engine')
  return { command: join(dir, 'moshimo-engine.exe'), args: [], cwd: dir }
}

function createWindow(): void {
  win = new BrowserWindow({
    width: 1320,
    height: 900,
    minWidth: 1000,
    minHeight: 700,
    title: 'もしもバックテスト',
    autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  })
  // アプリ外のページへ移動させない（ドロップや悪意あるリンクで preload の API を外部ページに渡さないため）
  win.webContents.on('will-navigate', (e, url) => {
    if (url !== win?.webContents.getURL()) e.preventDefault()
  })
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (ALLOWED_EXTERNAL.some((r) => r.test(url))) shell.openExternal(url)
    return { action: 'deny' }
  })
  if (isDev && process.env['ELECTRON_RENDERER_URL']) win.loadURL(process.env['ELECTRON_RENDERER_URL'])
  else win.loadFile(join(__dirname, '../renderer/index.html'))
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (!win) return
    if (win.isMinimized()) win.restore()
    win.focus()
  })

  app.whenReady().then(() => {
    engine = new EngineProcess({ ...engineCommand(), dataDir: app.getPath('userData') })
    engine.onEvent((e) => win?.webContents.send('engine:event', e))
    engineReady = engine.start().catch((err) => {
      win?.webContents.send('engine:event', 'failed')
      dialog.showErrorBox('もしもバックテスト', String(err?.message ?? err))
    })

    ipcMain.handle('engine:info', async () => {
      await engineReady
      return engine?.info ?? null
    })
    ipcMain.handle('shell:open', (_e, url: string) => {
      if (ALLOWED_EXTERNAL.some((r) => r.test(url))) return shell.openExternal(url)
    })
    ipcMain.handle('csv:save', async (_e, name: string, csv: string) => {
      const r = await dialog.showSaveDialog(win!, { defaultPath: name, filters: [{ name: 'CSV', extensions: ['csv'] }] })
      if (r.canceled || !r.filePath) return false
      await writeFile(r.filePath, '\ufeff' + csv, 'utf8') // Excel で文字化けしないよう BOM 付き
      return true
    })

    createWindow()
    if (!isDev && process.env.MOSHIMO_FAKE_DATA !== '1') setupAutoUpdate(() => win)
  })

  let quitting = false
  app.on('before-quit', (e) => {
    if (quitting || !engine) return
    e.preventDefault()
    quitting = true
    engine.stop().finally(() => app.quit())
  })
  app.on('window-all-closed', () => app.quit())
}
