import { appendFileSync, mkdirSync, renameSync, statSync } from 'node:fs'
import { join } from 'node:path'

// 起動・終了・異常の記録（「起動してすぐ消える」などを後から調べるため）。個人情報は書かない。
let file: string | null = null

export function initLog(userData: string): void {
  const dir = join(userData, 'logs')
  try {
    mkdirSync(dir, { recursive: true })
    file = join(dir, 'main.log')
    if ((statSync(file, { throwIfNoEntry: false })?.size ?? 0) > 1_000_000) renameSync(file, join(dir, 'main.old.log'))
  } catch {
    file = null
  }
}

export function log(msg: string): void {
  if (!file) return
  try {
    appendFileSync(file, `${new Date().toISOString()} [${process.pid}] ${msg}\n`, 'utf8')
  } catch {
    // 記録できなくてもアプリは止めない
  }
}
