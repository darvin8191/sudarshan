/**
 * The watchlist's daily reads (N4.3, owner decision L2): which rows are read, at what pace, in
 * what order, and how the day's reads are kept. History and the exchange calendar are answered
 * here; every symbol and figure is made up.
 */
import { act, render } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { manualClock } from '@/test/frames'
import { weekdayCalendar } from './dailyFigures.fixtures'
import type { Figure } from './v2/types'
import {
  MAX_ENTRIES,
  OPEN_READS,
  type RowDaily,
  resetDailyFigures,
  STORE_PREFIX,
  useDailyFigures,
} from './useDailyFigures'

/** Tuesday 17 Nov 2026, 11:00 in India. */
const TUESDAY = Date.UTC(2026, 10, 17, 5, 30)
const IST = 19_800_000

interface Row {
  key: string
  symbol: string
  exchange: string
}
const option = (i: number): Row => {
  const symbol = `NIFTY24NOV26${25_000 + i * 50}CE`
  return { key: `NFO:${symbol}`, symbol, exchange: 'NFO' }
}
const share = (i: number): Row => ({ key: `NSE:SHARE${i}`, symbol: `SHARE${i}`, exchange: 'NSE' })

/** Every read asked of history, by symbol; `refuse` names symbols whose read fails. */
const history = { asked: [] as string[], refuse: new Set<string>() }

function serve() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (_url: string, init?: { body?: string }) => {
      const body = JSON.parse(String(init?.body)) as { symbol: string; end_date: string }
      history.asked.push(body.symbol)
      if (history.refuse.has(body.symbol))
        return { ok: false, status: 500, json: async () => ({ status: 'error' }) }
      const end = Date.parse(`${body.end_date}T00:00:00Z`) - IST
      const count = body.symbol.startsWith('SHARE') ? 300 : 5
      const data = Array.from({ length: count }, (_, i) => {
        const k = count - 1 - i // 0 is the last day asked
        return {
          timestamp: (end - k * 86_400_000) / 1000,
          high: 1500 + k,
          low: 1200 - k,
          close: 1300,
          oi: 1_150_000 - k * 50_000,
        }
      })
      return { ok: true, status: 200, json: async () => ({ status: 'success', data }) }
    })
  )
}

/** A stand-in for the browser's observer: the test says which rows are on screen. */
class Observer {
  static last: Observer | null = null
  readonly targets = new Set<HTMLElement>()
  constructor(readonly callback: IntersectionObserverCallback) {
    Observer.last = this
  }
  observe(target: HTMLElement) {
    this.targets.add(target)
  }
  disconnect() {
    this.targets.clear()
  }
  show(keys: readonly string[]) {
    const entries = [...this.targets].map((target) => ({
      target,
      isIntersecting: keys.includes(target.dataset.rowKey ?? ''),
    }))
    act(() => this.callback(entries as unknown as IntersectionObserverEntry[], this as never))
  }
}

let latest: ReadonlyMap<string, RowDaily> = new Map()

function Harness({
  rows,
  shown,
  listKey = 'list:1',
}: {
  rows: readonly Row[]
  shown: readonly Figure[]
  listKey?: string
}) {
  const [list, setList] = useState<HTMLElement | null>(null)
  latest = useDailyFigures({
    apiKey: 'test-key',
    rows,
    shown,
    list,
    listKey,
    now: Date.now(),
    calendarFor: async () => weekdayCalendar(),
  })
  return (
    <div ref={setList}>
      {rows.map((row) => (
        <span key={row.key} data-row-key={row.key} />
      ))}
    </div>
  )
}

async function wait(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

beforeEach(() => {
  manualClock()
  vi.setSystemTime(TUESDAY)
  resetDailyFigures()
  window.localStorage.clear()
  history.asked = []
  history.refuse = new Set()
  Observer.last = null
  vi.stubGlobal('IntersectionObserver', Observer)
  serve()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe("the watchlist's daily reads", () => {
  it('reads at most 60 rows when a list opens, 4 a second, and nothing on a timer after', async () => {
    const rows = Array.from({ length: 100 }, (_, i) => option(i))
    render(<Harness rows={rows} shown={['oichg']} />)
    await wait(0)
    expect(history.asked).toHaveLength(1)
    await wait(1000)
    expect(history.asked).toHaveLength(5)
    await wait(20_000)
    expect(history.asked).toHaveLength(OPEN_READS)
    expect(history.asked).toEqual(rows.slice(0, 60).map((row) => row.symbol))
    await wait(30 * 60_000)
    expect(history.asked).toHaveLength(OPEN_READS)
  })

  it('reads the rows on screen first, and a row that comes into view past the 60', async () => {
    const rows = Array.from({ length: 100 }, (_, i) => option(i))
    render(<Harness rows={rows} shown={['oichg']} />)
    await wait(0)
    Observer.last?.show(rows.slice(80, 84).map((row) => row.key))
    await wait(1000)
    expect(history.asked.slice(1, 5)).toEqual(rows.slice(80, 84).map((row) => row.symbol))
    await wait(20_000)
    expect(history.asked).toHaveLength(OPEN_READS)
    Observer.last?.show([rows[97].key])
    await wait(500)
    expect(history.asked).toHaveLength(OPEN_READS + 1)
    expect(history.asked.at(-1)).toBe(rows[97].symbol)
  })

  it('reads only the rows a shown figure applies to: OI change for contracts, the year for shares', async () => {
    const rows = [option(0), share(0), option(1), share(1)]
    const view = render(<Harness rows={rows} shown={['oichg', 'high']} />)
    await wait(2000)
    expect(history.asked).toEqual([rows[0].symbol, rows[2].symbol])
    view.rerender(<Harness rows={rows} shown={['ylow']} />)
    await wait(2000)
    expect(history.asked.slice(2)).toEqual([rows[1].symbol, rows[3].symbol])
    view.rerender(<Harness rows={rows} shown={['oi', 'iv']} />)
    await wait(2000)
    expect(history.asked).toHaveLength(4)
    expect([...latest.keys()]).toEqual([])
  })

  it("gives a contract its previous session's open interest and a share its year", async () => {
    render(<Harness rows={[option(0), share(0)]} shown={['oichg', 'yhigh']} />)
    await wait(2000)
    // Tuesday 11:00: the session is today's, so the previous one is Monday's, the last bar read.
    expect(latest.get(option(0).key)).toEqual({ state: 'ok', prevOi: 1_150_000, listed: true })
    expect(latest.get(share(0).key)).toEqual({
      state: 'ok',
      year: { high: 1751, low: 949, since: null },
    })
  })

  it("on a Saturday, runs a contract's change from Thursday's open interest", async () => {
    vi.setSystemTime(Date.UTC(2026, 10, 21, 4, 30)) // Saturday 21 Nov, 10:00 in India
    render(<Harness rows={[option(0)]} shown={['oichg']} />)
    await wait(2000)
    // Read to Friday; Friday is the session its open interest belongs to, so Thursday's is before.
    expect(latest.get(option(0).key)).toEqual({ state: 'ok', prevOi: 1_100_000, listed: true })
  })

  it('reads nothing when the list opens again the same day', async () => {
    const rows = Array.from({ length: 10 }, (_, i) => option(i))
    const first = render(<Harness rows={rows} shown={['oichg']} />)
    await wait(5000)
    expect(history.asked).toHaveLength(10)
    first.unmount()
    resetDailyFigures() // a new visit: what is kept is in storage
    render(<Harness rows={rows} shown={['oichg']} />)
    await wait(5000)
    expect(history.asked).toHaveLength(10)
    expect([...latest.values()].every((each) => each.state === 'ok')).toBe(true)
    expect(Object.keys(window.localStorage)).toEqual([`${STORE_PREFIX}2026-11-17`])
  })

  it('keeps the reads for the visit when storage refuses them', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('quota')
    })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied')
    })
    const rows = [option(0), option(1)]
    const first = render(<Harness rows={rows} shown={['oichg']} />)
    await wait(2000)
    first.unmount()
    render(<Harness rows={rows} shown={['oichg']} />)
    await wait(2000)
    expect(history.asked).toHaveLength(2)
    expect(latest.get(option(1).key)?.state).toBe('ok')
  })

  it('says a refused read, and tries it again only when a list opens again', async () => {
    history.refuse.add(option(0).symbol)
    const view = render(<Harness rows={[option(0)]} shown={['oichg']} />)
    await wait(2000)
    expect(latest.get(option(0).key)).toEqual({ state: 'failed' })
    await wait(30 * 60_000)
    expect(history.asked).toHaveLength(1)
    history.refuse.clear()
    view.rerender(<Harness rows={[option(0)]} shown={['oichg']} listKey="list:2" />)
    await wait(2000)
    expect(history.asked).toHaveLength(2)
    expect(latest.get(option(0).key)?.state).toBe('ok')
  })

  it('reads again on a new day, and keeps no more than 600 rows', async () => {
    const full: Record<string, unknown> = {}
    for (let i = 0; i < MAX_ENTRIES; i += 1) full[`NSE:OLD${i}`] = { year: null }
    window.localStorage.setItem(`${STORE_PREFIX}2026-11-17`, JSON.stringify(full))
    window.localStorage.setItem(`${STORE_PREFIX}2026-11-16`, '{}')
    const view = render(<Harness rows={[option(0)]} shown={['oichg']} />)
    await wait(2000)
    const kept = JSON.parse(window.localStorage.getItem(`${STORE_PREFIX}2026-11-17`) ?? '{}')
    expect(Object.keys(kept)).toHaveLength(MAX_ENTRIES)
    expect(kept['NSE:OLD0']).toBeUndefined()
    expect(kept[option(0).key]).toBeDefined()
    expect(window.localStorage.getItem(`${STORE_PREFIX}2026-11-16`)).toBeNull()
    vi.setSystemTime(TUESDAY + 86_400_000)
    view.rerender(<Harness rows={[option(0)]} shown={['oichg']} />)
    await wait(2000)
    expect(history.asked).toHaveLength(2)
  })
})
