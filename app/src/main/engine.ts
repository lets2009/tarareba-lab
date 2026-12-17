import { randomBytes } from 'node:crypto'
import { spawn, execFile, type ChildProcess } from 'node:child_process'

export type EngineEvent = 'restarted' | 'failed'
export type Spawner = (
  command: string,
  args: string[],
  opts: { cwd?: string; env: NodeJS.ProcessEnv; windowsHide: boolean; stdio: ['ignore', 'pipe', 'ignore'] }
) => ChildProcess

export interface EngineInfo {
  port: number
  token: string
}

export interface EngineOptions {
  command: string
  args: string[]
  dataDir: string
  cwd?: string
  readyTimeoutMs?: number
  spawner?: Spawner
  killTree?: (pid: number) => Promise<void>
}

/** Windows では子孫プロセスごと止める。 */
export function defaultKillTree(pid: number): Promise<void> {
  return new Promise((resolve) => {
    if (process.platform === 'win32') {
      execFile('taskkill', ['/pid', String(pid), '/T', '/F'], () => resolve())
    } else {
      try {
        process.kill(pid)
      } catch {
        /* 既に終了 */
      }
      resolve()
    }
  })
}

export class EngineProcess {
  info: EngineInfo | null = null
  private child: ChildProcess | null = null
  private stopping = false
  private restarts = 0
  private listeners: ((e: EngineEvent) => void)[] = []
  private readonly opts: Required<Omit<EngineOptions, 'cwd'>> & { cwd?: string }

  constructor(opts: EngineOptions) {
    this.opts = {
      readyTimeoutMs: 60000,
      spawner: spawn as unknown as Spawner,
      killTree: defaultKillTree,
      ...opts
    }
  }

  onEvent(cb: (e: EngineEvent) => void): void {
    this.listeners.push(cb)
  }

  private emit(e: EngineEvent): void {
    for (const l of this.listeners) l(e)
  }

  start(): Promise<EngineInfo> {
    this.stopping = false
    const token = randomBytes(32).toString('hex')
    const { command, args, dataDir, cwd, spawner, readyTimeoutMs } = this.opts
    const child = spawner(command, [...args, '--port', '0', '--data-dir', dataDir], {
      cwd,
      env: { ...process.env, MOSHIMO_TOKEN: token, PYTHONIOENCODING: 'utf-8' },
      windowsHide: true,
      // stderr は読まない（読まないパイプが満杯になるとエンジンが止まるため捨てる）
      stdio: ['ignore', 'pipe', 'ignore']
    })
    this.child = child

    return new Promise<EngineInfo>((resolve, reject) => {
      let buf = ''
      let settled = false
      const timer = setTimeout(() => {
        if (settled) return
        settled = true
        // 遅れて起動したエンジンを残さない・再起動もさせない
        if (this.child === child) this.child = null
        if (child.pid) void this.opts.killTree(child.pid)
        reject(new Error('計算エンジンを起動できませんでした'))
      }, readyTimeoutMs)

      child.stdout?.on('data', (chunk: Buffer) => {
        if (settled) return
        buf += chunk.toString()
        const m = buf.match(/^READY (\d+)\r?$/m)
        if (m) {
          settled = true
          clearTimeout(timer)
          this.info = { port: Number(m[1]), token }
          resolve(this.info)
        }
      })

      child.on('exit', () => {
        if (this.child !== child) return
        this.child = null
        if (!settled) {
          settled = true
          clearTimeout(timer)
          reject(new Error('計算エンジンを起動できませんでした'))
          return
        }
        if (this.stopping) return
        this.info = null
        if (this.restarts >= 1) {
          this.emit('failed')
          return
        }
        this.restarts += 1
        this.start().then(
          () => this.emit('restarted'),
          () => this.emit('failed')
        )
      })
    })
  }

  async stop(): Promise<void> {
    this.stopping = true
    const c = this.child
    if (c?.pid) await this.opts.killTree(c.pid)
  }
}
