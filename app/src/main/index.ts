import { app, BrowserWindow, ipcMain, dialog, shell } from 'electron'
import { join } from 'node:path'
import { writeFile } from 'node:fs/promises'
import { EngineProcess } from './engine'
import { setupAutoUpdate } from './updater'
import { initLog, log } from './log'

const isDev = !app.isPackaged
// 通しテスト用: 設定・キャッシュの保存先を差し替える
if (process.env.MOSHIMO_USER_DATA) app.setPath('userData', process.env.MOSHIMO_USER_DATA)
initLog(app.getPath('userData'))
log(`起動 version=${app.getVersion()} packaged=${app.isPackaged}`)
process.on('uncaughtException', (e) => log(`予期しないエラー: ${e?.stack ?? e}`))
process.on('unhandledRejection', (e: any) => log(`未処理のエラー: ${e?.stack ?? e}`))
let win: BrowserWindow | null = null
let engine: EngineProcess | null = null
let engineReady: Promise<unknown> | null = null

const ALLOWED_EXTERNAL = [/^https:\/\/mileage-techno\.com\//, /^https:\/\/github\.com\/lets2009\/moshimo-backtest/, /^https:\/\/finance\.yahoo\.com\//, /^https:\/\/toushin-lib\.fwg\.ne\.jp\//, /^https:\/\/disclosure2\.edinet-fsa\.go\.jp\//, /^https:\/\/www\.digital\.go\.jp\/resources\/open_data\//]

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
    title: 'タラレバラボ',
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
  win.webContents.on('render-process-gone', (_e, d) => log(`画面のプロセスが終了: ${d.reason} code=${d.exitCode}`))
  win.webContents.on('did-fail-load', (_e, code, desc) => log(`画面の読み込みに失敗: ${code} ${desc}`))
  win.on('closed', () => log('ウィンドウを閉じた'))
  if (isDev && process.env['ELECTRON_RENDERER_URL']) win.loadURL(process.env['ELECTRON_RENDERER_URL'])
  else win.loadFile(join(__dirname, '../renderer/index.html'))
}

// 既に開いているウィンドウを確実に前に出す（Windows は他アプリの前面化を制限することがあるため、
// 一瞬だけ最前面にし、それでも前に出なければタスクバーで点滅させる）
function bringToFront(w: BrowserWindow): void {
  if (w.isMinimized()) w.restore()
  if (!w.isVisible()) w.show()
  w.setAlwaysOnTop(true)
  w.focus()
  w.setAlwaysOnTop(false)
  if (!w.isFocused()) w.flashFrame(true)
}

if (!app.requestSingleInstanceLock()) {
  log('すでに起動中のため、こちらは終了して先に開いているウィンドウを前に出します')
  app.quit()
} else {
  app.on('second-instance', () => {
    log('2つ目の起動を検出、ウィンドウを前に出します')
    if (win && !win.isDestroyed()) bringToFront(win)
  })
  app.on('child-process-gone', (_e, d) => log(`子プロセスが終了: ${d.type} ${d.reason} code=${d.exitCode}`))

  app.whenReady().then(() => {
    engine = new EngineProcess({ ...engineCommand(), dataDir: app.getPath('userData') })
    engine.onEvent((e) => {
      log(`エンジン: ${e}`)
      win?.webContents.send('engine:event', e)
    })
    engineReady = engine.start().then(() => log('エンジン準備完了'), (err) => {
      log(`エンジンの起動に失敗: ${err?.message ?? err}`)
      win?.webContents.send('engine:event', 'failed')
      dialog.showErrorBox('タラレバラボ', String(err?.message ?? err))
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
    log('終了')
    engine.stop().finally(() => app.quit())
  })
  app.on('window-all-closed', () => app.quit())
}
