import { dialog, type BrowserWindow } from 'electron'
import { autoUpdater } from 'electron-updater'

/** 起動10秒後に GitHub Releases を確認。通信失敗は黙って無視する。 */
export function setupAutoUpdate(getWin: () => BrowserWindow | null): void {
  autoUpdater.autoDownload = true
  autoUpdater.on('error', () => {})
  autoUpdater.on('update-downloaded', async (info) => {
    const win = getWin()
    const opts = {
      type: 'info' as const,
      buttons: ['再起動して更新', 'あとで'],
      defaultId: 0,
      cancelId: 1,
      title: 'もしもバックテスト',
      message: `新しいバージョン（${info.version}）があります。再起動して更新しますか？`
    }
    const r = win ? await dialog.showMessageBox(win, opts) : await dialog.showMessageBox(opts)
    if (r.response === 0) autoUpdater.quitAndInstall()
  })
  setTimeout(() => autoUpdater.checkForUpdates().catch(() => {}), 10_000)
}
