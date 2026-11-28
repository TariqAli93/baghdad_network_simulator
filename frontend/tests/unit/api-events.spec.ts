import { QueryClient } from '@tanstack/vue-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { HIDDEN_CLOSE_MS, eventStreamState, keysFor, startEventStream } from '@/api/events'

/** A stand-in for the browser's EventSource: the test opens, fails and sends events by hand. */
class FakeSource {
  static CONNECTING = 0
  static OPEN = 1
  static CLOSED = 2
  static all: FakeSource[] = []
  readyState = FakeSource.CONNECTING
  onopen: (() => void) | null = null
  onerror: (() => void) | null = null
  listeners = new Map<string, ((e: MessageEvent) => void)[]>()
  closed = false
  constructor(readonly url: string) {
    FakeSource.all.push(this)
  }
  addEventListener(name: string, fn: (e: MessageEvent) => void): void {
    this.listeners.set(name, [...(this.listeners.get(name) ?? []), fn])
  }
  close(): void {
    this.closed = true
    this.readyState = FakeSource.CLOSED
  }
  open(): void {
    this.readyState = FakeSource.OPEN
    this.onopen?.()
  }
  fail(closed = false): void {
    this.readyState = closed ? FakeSource.CLOSED : FakeSource.CONNECTING
    this.onerror?.()
  }
  send(name: string, id: number, data: unknown): void {
    const e = new MessageEvent(name, { data: JSON.stringify(data), lastEventId: String(id) })
    for (const fn of this.listeners.get(name) ?? []) fn(e)
  }
}

const job = (seq: number, type: string, payload: Record<string, unknown> = {}) => ({ seq, topic: 'job', type, entity_id: 'j', revision: 1, payload, ts: '' })

describe('the server event stream', () => {
  let client: QueryClient
  let invalidated: unknown[][]

  beforeEach(() => {
    vi.useFakeTimers()
    FakeSource.all = []
    vi.stubGlobal('EventSource', FakeSource)
    client = new QueryClient()
    invalidated = []
    vi.spyOn(client, 'invalidateQueries').mockImplementation(async (filters) => {
      invalidated.push(filters ? [...((filters as { queryKey: unknown[] }).queryKey ?? [])] : ['*']) // '*': every query
    })
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('maps topics to the queries they make stale', () => {
    expect(keysFor({ topic: 'job', type: 'job.progress', payload: {} })).toEqual([['api', 'v1', 'jobs']])
    expect(keysFor({ topic: 'job', type: 'job.state', payload: { to: 'completed' } })).toContainEqual(['api', 'v1', 'runs'])
    expect(keysFor({ topic: 'experiment', type: 'experiment.updated', payload: {} })).toContainEqual(['api', 'v1', 'experiments'])
    expect(keysFor({ topic: 'migration', type: 'migration.finished', payload: {} })).toContainEqual(['api', 'v1', 'runs'])
    expect(keysFor({ topic: 'system', type: 'x', payload: {} })).toEqual([])
  })

  it('invalidates per event, merges bursts and refetches everything after a reset or a reconnection', async () => {
    const stop = startEventStream(client)
    const s = FakeSource.all[0]!
    expect(s.url).toBe('/api/v1/events')
    expect(eventStreamState.value).toBe('connecting')
    s.open()
    expect(eventStreamState.value).toBe('open')
    s.send('hello', 4, { after: 4, last_seq: 4 })
    s.send('job', 5, job(5, 'job.progress'))
    s.send('job', 6, job(6, 'job.progress'))
    await vi.advanceTimersByTimeAsync(250)
    expect(invalidated).toEqual([['api', 'v1', 'jobs']]) // two events, one refetch
    invalidated = []
    s.send('job', 7, job(7, 'job.state', { to: 'completed' }))
    await vi.advanceTimersByTimeAsync(250)
    expect(invalidated).toContainEqual(['api', 'v1', 'runs'])
    invalidated = []
    s.fail() // the browser reconnects by itself (Last-Event-ID)
    expect(eventStreamState.value).toBe('lost')
    s.open()
    await vi.advanceTimersByTimeAsync(250)
    expect(invalidated).toContainEqual(['api', 'v1', 'experiments'])
    invalidated = []
    s.send('reset', 9, { requested: 1, oldest_seq: 8, last_seq: 9 })
    await vi.advanceTimersByTimeAsync(250)
    expect(invalidated.length).toBeGreaterThanOrEqual(4)
    stop()
    expect(s.closed).toBe(true)
  })

  it('opens a new stream from the last id when the browser gives up', async () => {
    const stop = startEventStream(client)
    const s = FakeSource.all[0]!
    s.open()
    s.send('job', 12, job(12, 'job.progress'))
    s.fail(true) // e.g. the server answered 503
    expect(FakeSource.all).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(5000)
    expect(FakeSource.all).toHaveLength(2)
    expect(FakeSource.all[1]!.url).toBe('/api/v1/events?after=12')
    stop()
  })

  it('refetches every query when a new server process answers (a restored database may repeat ids)', async () => {
    const stop = startEventStream(client)
    const s = FakeSource.all[0]!
    s.open()
    s.send('hello', 3, { after: 3, last_seq: 3, instance: 'server-a' })
    await vi.advanceTimersByTimeAsync(250)
    expect(invalidated).toEqual([]) // the first instance seen: nothing to refetch
    s.fail()
    s.open()
    await vi.advanceTimersByTimeAsync(250)
    invalidated = []
    s.send('hello', 3, { after: 3, last_seq: 3, instance: 'server-a' }) // the same server reconnected
    await vi.advanceTimersByTimeAsync(250)
    expect(invalidated).toEqual([])
    s.send('hello', 3, { after: 3, last_seq: 3, instance: 'server-b' }) // restarted (perhaps on a restored copy)
    await vi.advanceTimersByTimeAsync(250)
    expect(invalidated).toEqual([['*']])
    stop()
  })

  it('a tab hidden for a minute closes its stream and reopens it from the last id when shown', async () => {
    let hidden = false
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden })
    const stop = startEventStream(client)
    const s = FakeSource.all[0]!
    s.open()
    s.send('job', 21, job(21, 'job.progress'))
    hidden = true
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(HIDDEN_CLOSE_MS - 1000)
    expect(s.closed).toBe(false) // a short switch away keeps the stream
    await vi.advanceTimersByTimeAsync(2000)
    expect(s.closed).toBe(true)
    expect(eventStreamState.value).toBe('paused')
    hidden = false
    document.dispatchEvent(new Event('visibilitychange'))
    expect(FakeSource.all).toHaveLength(2)
    expect(FakeSource.all[1]!.url).toBe('/api/v1/events?after=21')
    invalidated = []
    FakeSource.all[1]!.open()
    await vi.advanceTimersByTimeAsync(250)
    expect(invalidated).toContainEqual(['api', 'v1', 'study-areas']) // refetched after the pause
    stop()
    expect(FakeSource.all[1]!.closed).toBe(true)
    delete (document as { hidden?: boolean }).hidden
  })
})
