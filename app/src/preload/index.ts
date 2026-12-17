import { contextBridge, ipcRenderer } from 'electron'

type EngineEvent = 'restarted' | 'failed'

async function api(path: string, init: RequestInit = {}): Promise<any> {
  const info = (await ipcRenderer.invoke('engine:info')) as { port: number; token: string } | null
  if (!info) throw new Error('計算エンジンが起動していません')
  const res = await fetch(`http://127.0.0.1:${info.port}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init.headers ?? {}), Authorization: `Bearer ${info.token}` }
  })
  const body = await res.json().catch(() => ({}))
  // 列の指定が必要な取り込みは例外にせず本文を返す（contextBridge は Error の独自プロパティを渡せない）
  if (res.status === 422 && body?.need_mapping) return body
  // 同じ名前のファンドがあるときも本文を返し、画面で置き換えるか確認する
  if (res.status === 409 && body?.exists) return body
  if (!res.ok) throw new Error(body?.error ?? `エラーが発生しました（${res.status}）`)
  return body
}

contextBridge.exposeInMainWorld('moshimo', {
  api,
  onEngineEvent: (cb: (e: EngineEvent) => void) => ipcRenderer.on('engine:event', (_e, ev: EngineEvent) => cb(ev)),
  openExternal: (url: string) => ipcRenderer.invoke('shell:open', url),
  saveCsv: (name: string, csv: string) => ipcRenderer.invoke('csv:save', name, csv) as Promise<boolean>
})
