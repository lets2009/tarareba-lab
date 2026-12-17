// @vitest-environment node
import { EventEmitter } from 'node:events'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { EngineProcess, type Spawner } from './engine'

class FakeChild extends EventEmitter {
  stdout = new EventEmitter()
  stderr = new EventEmitter()
  pid = 4242
  killed = false
}

function setup() {
  const children: FakeChild[] = []
  const spawner: Spawner = vi.fn(() => {
    const c = new FakeChild()
    children.push(c)
    return c as never
  })
  const killTree = vi.fn(async () => {})
  const eng = new EngineProcess({ command: 'py', args: ['-m', 'moshimo'], dataDir: 'D:/data', spawner, killTree })
  return { eng, children, spawner, killTree }
}

describe('EngineProcess', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('resolves port after READY line and passes token via env', async () => {
    const { eng, children, spawner } = setup()
    const p = eng.start()
    children[0].stdout.emit('data', Buffer.from('noise\nREADY 51234\n'))
    const info = await p
    expect(info.port).toBe(51234)
    expect(info.token).toMatch(/^[0-9a-f]{64}$/)
    const opts = (spawner as any).mock.calls[0][2]
    expect(opts.env.MOSHIMO_TOKEN).toBe(info.token)
    expect((spawner as any).mock.calls[0][1]).toEqual(['-m', 'moshimo', '--port', '0', '--data-dir', 'D:/data'])
  })

  it('handles READY split across chunks', async () => {
    const { eng, children } = setup()
    const p = eng.start()
    children[0].stdout.emit('data', Buffer.from('REA'))
    children[0].stdout.emit('data', Buffer.from('DY 6000\n'))
    expect((await p).port).toBe(6000)
  })

  it('rejects when READY does not arrive in 60s and kills the child', async () => {
    const { eng, children, spawner, killTree } = setup()
    const p = eng.start()
    const assertion = expect(p).rejects.toThrow('計算エンジンを起動できませんでした')
    await vi.advanceTimersByTimeAsync(20001)
    expect(killTree).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(40000)
    await assertion
    expect(killTree).toHaveBeenCalledWith(4242)
    children[0].emit('exit', 1)
    await vi.advanceTimersByTimeAsync(0)
    expect(spawner).toHaveBeenCalledTimes(1)
  })

  it('does not pipe stderr (a full pipe would block the engine)', async () => {
    const { eng, children, spawner } = setup()
    const p = eng.start()
    children[0].stdout.emit('data', Buffer.from('READY 1\n'))
    await p
    expect((spawner as any).mock.calls[0][2].stdio).toEqual(['ignore', 'pipe', 'ignore'])
  })

  it('restarts once on unexpected exit', async () => {
    const { eng, children, spawner } = setup()
    const events: string[] = []
    eng.onEvent((e) => events.push(e))
    const p = eng.start()
    children[0].stdout.emit('data', Buffer.from('READY 1\n'))
    await p
    children[0].emit('exit', 1)
    await vi.advanceTimersByTimeAsync(0)
    expect(spawner).toHaveBeenCalledTimes(2)
    children[1].stdout.emit('data', Buffer.from('READY 2\n'))
    await vi.advanceTimersByTimeAsync(0)
    expect(events).toEqual(['restarted'])
    expect(eng.info?.port).toBe(2)
  })

  it('emits failed on second exit', async () => {
    const { eng, children, spawner } = setup()
    const events: string[] = []
    eng.onEvent((e) => events.push(e))
    const p = eng.start()
    children[0].stdout.emit('data', Buffer.from('READY 1\n'))
    await p
    children[0].emit('exit', 1)
    await vi.advanceTimersByTimeAsync(0)
    children[1].stdout.emit('data', Buffer.from('READY 2\n'))
    await vi.advanceTimersByTimeAsync(0)
    children[1].emit('exit', 1)
    await vi.advanceTimersByTimeAsync(0)
    expect(spawner).toHaveBeenCalledTimes(2)
    expect(events).toEqual(['restarted', 'failed'])
  })

  it('does not restart after stop()', async () => {
    const { eng, children, spawner, killTree } = setup()
    const p = eng.start()
    children[0].stdout.emit('data', Buffer.from('READY 1\n'))
    await p
    await eng.stop()
    expect(killTree).toHaveBeenCalledWith(4242)
    children[0].emit('exit', null)
    await vi.advanceTimersByTimeAsync(0)
    expect(spawner).toHaveBeenCalledTimes(1)
  })
})
