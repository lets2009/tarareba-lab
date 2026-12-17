/// <reference types="vite/client" />
export {}

declare global {
  interface Window {
    moshimo: {
      api(path: string, init?: RequestInit): Promise<any>
      onEngineEvent(cb: (e: 'restarted' | 'failed') => void): void
      openExternal(url: string): Promise<void>
      saveCsv(name: string, csv: string): Promise<boolean>
    }
  }
}
