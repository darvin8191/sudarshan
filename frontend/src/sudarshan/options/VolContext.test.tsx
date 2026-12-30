/**
 * The IV tab's context card (N2.1): India VIX in its year from daily closes read once a day, the
 * underlying's realised volatility against ATM IV, and VIX now from the page's own ticks. History
 * is answered here; every figure is made up.
 */
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { SymbolData } from '@/lib/MarketDataManager'
import { manualClock } from '@/test/frames'
import { resetDailyCloses, STORE_PREFIX } from './useVolContext'
import { VolContext, type VolFeed } from './VolContext'

/** The daily record is switched off: the card says so (`useRecordedIv.test.tsx` has its words). */
const OFF = { state: 'off' } as const
const IST = 19_800_000
/** Tuesday 17 Nov 2026, 11:00 in India. */
const TUESDAY = Date.UTC(2026, 10, 17, 5, 30)
/** Saturday 21 Nov 2026, 10:00 in India. */
const SATURDAY = Date.UTC(2026, 10, 21, 4, 30)
const midnight = (day: string) => Date.parse(`${day}T00:00:00Z`) - IST

/** History as `/api/v1/history` answers it: one candle a day up to the last day asked. */
function serveHistory(series: Record<string, (k: number) => number>, count = 300) {
  const fetchMock = vi.fn(async (_url: string, init?: { body?: string }) => {
    const body = JSON.parse(String(init?.body)) as { symbol: string; end_date: string }
    const close = series[body.symbol]
    const end = midnight(body.end_date)
    const data = close
      ? Array.from({ length: count }, (_, i) => ({
          timestamp: (end - (count - 1 - i) * 86_400_000) / 1000,
          close: close(count - i), // k = 1 is the last day
        }))
      : []
    return { ok: true, status: 200, json: async () => ({ status: 'success', data }) }
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** India VIX closing at 10 + (k mod 10), k counted back from the last day: 10.00 to 19.00. */
const vixCloses = (k: number) => 10 + (k % 10)
/** The same, with a new high on the last day. */
const lastDayHigh = (k: number) => (k === 1 ? 30 : vixCloses(k))
/** NIFTY alternating log moves of 1%: 16.29% realised. */
const niftyCloses = (k: number) => (k % 2 === 0 ? 25_000 : 25_000 * Math.exp(0.01))

const line = (data: Record<string, number>, at: number, ws = true): SymbolData => ({
  symbol: 'INDIAVIX',
  exchange: 'NSE_INDEX',
  data,
  lastUpdate: at,
  updateSource: ws ? 'websocket' : 'rest',
})

function feedOf(over: Partial<VolFeed> = {}): VolFeed {
  const now = Date.now()
  return {
    apiKey: 'test-key',
    underlying: { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
    vix: line({ ltp: 13.42, prev_close: 13.11, last_trade_time: now - 1_000 }, now - 500),
    feed: { connected: true, fallback: false, epoch: 1 },
    marketOpen: true,
    now,
    ...over,
  }
}

async function settle() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0)
  })
}

const card = () => document.querySelector('[data-vol-context]') as HTMLElement

beforeEach(() => {
  manualClock()
  vi.setSystemTime(TUESDAY)
  resetDailyCloses()
  window.localStorage.clear()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('volatility in context on the IV tab', () => {
  it("places India VIX in its last year, and NIFTY's realised volatility against ATM IV", async () => {
    const history = serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses })
    render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    expect(card().querySelector('[data-vix-now]')).toHaveTextContent('India VIX13.42+0.31 (+2.36%)')
    expect(card().querySelector('[data-vix-now] [data-direction="up"]')).not.toBeNull()
    expect(card().querySelector('[data-feed="live"]')).toHaveTextContent('Real-time')
    expect(card().querySelector('[data-vix-year]')).toHaveTextContent(
      '40th percentile of the last year · rank 38 · year 10.00 to 19.00'
    )
    expect(card()).toHaveTextContent('India VIX closed lower on 40% of the last 252 sessions.')
    expect(card().querySelector('[data-realised]')).toHaveTextContent(
      'NIFTY realised (20 sessions) 16.3% · ATM IV 18.0%, 1.7 points above'
    )
    expect(card()).toHaveTextContent(
      "India VIX is NIFTY's 30-day implied volatility. The year is from yesterday's closes; VIX is real-time."
    )
    // One read each, 400 days to yesterday.
    expect(history).toHaveBeenCalledTimes(2)
    const asked = history.mock.calls.map((call) => JSON.parse(String(call[1]?.body)))
    expect(asked.map((body) => body.symbol).sort()).toEqual(['INDIAVIX', 'NIFTY'])
    for (const body of asked)
      expect(body).toMatchObject({
        interval: 'D',
        start_date: '2025-10-13',
        end_date: '2026-11-16',
      })
  })

  it('reads once a day: never on a timer, and not again when the tab opens again that day', async () => {
    const history = serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses })
    const first = render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30 * 60_000)
    })
    expect(history).toHaveBeenCalledTimes(2)
    first.unmount()
    render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    expect(history).toHaveBeenCalledTimes(2)
    expect(card().querySelector('[data-vix-year]')).toHaveTextContent('40th percentile')
    expect(Object.keys(window.localStorage)).toEqual([`${STORE_PREFIX}2026-11-17`])
  })

  it('reads again on a new day in India, and drops the earlier day', async () => {
    const history = serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses })
    render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    vi.setSystemTime(TUESDAY + 86_400_000)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000) // the day in India is looked at once a minute
    })
    expect(history).toHaveBeenCalledTimes(4)
    expect(JSON.parse(String(history.mock.calls[3][1]?.body)).end_date).toBe('2026-11-17')
    expect(Object.keys(window.localStorage)).toEqual([`${STORE_PREFIX}2026-11-18`])
  })

  it('keeps the closes for the visit when storage refuses them', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('quota')
    })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied')
    })
    const history = serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses })
    const first = render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    first.unmount()
    render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    expect(history).toHaveBeenCalledTimes(2)
    expect(card().querySelector('[data-vix-year]')).toHaveTextContent('40th percentile')
  })

  it('says a refused read, and reads again only when the tab is opened again', async () => {
    const failing = vi.fn(async () => ({
      ok: false,
      status: 500,
      json: async () => ({ status: 'error', message: 'An error occurred' }),
    }))
    vi.stubGlobal('fetch', failing)
    const first = render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    expect(card().querySelector('[data-vix-year]')).toHaveTextContent(
      'The year could not be read just now. It is read again when you open this tab.'
    )
    expect(card().querySelector('[data-realised]')).toHaveTextContent(
      "NIFTY's daily closes could not be read just now. They are read again when you open this tab."
    )
    expect(card()).not.toHaveTextContent(/500|error/i)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30 * 60_000)
    })
    expect(failing).toHaveBeenCalledTimes(2)
    first.unmount()
    const history = serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses })
    render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    expect(history).toHaveBeenCalledTimes(2)
    expect(card().querySelector('[data-vix-year]')).toHaveTextContent('40th percentile')
  })

  it("takes the change from the frame's previous close, signed, and greys VIX while it is not real-time", async () => {
    serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses })
    const now = Date.now()
    const view = render(
      <VolContext
        {...feedOf({ vix: line({ ltp: 12.8, prev_close: 13.11 }, now - 500) })}
        atmIv={null}
        record={OFF}
      />
    )
    await settle()
    const vix = card().querySelector('[data-vix-now]') as HTMLElement
    expect(vix).toHaveTextContent('12.80−0.31 (−2.36%)')
    expect(vix.querySelector('[data-direction="down"]')).not.toBeNull()
    expect(card().querySelector('[data-realised]')).toHaveTextContent(
      'NIFTY realised (20 sessions) 16.3% · ATM IV not worked out yet'
    )
    view.rerender(
      <VolContext
        {...feedOf({
          vix: line({ ltp: 12.8, prev_close: 13.11 }, now - 40_000),
          feed: { connected: false, fallback: false, epoch: 1 },
        })}
        atmIv={null}
        record={OFF}
      />
    )
    expect(card().querySelector('[data-feed="live"]')).toBeNull()
    expect(card()).toHaveTextContent('Reconnecting')
    expect(card()).not.toHaveTextContent('real-time')
    expect(vix.querySelector('.text-muted-foreground')).not.toBeNull()
  })

  it("on a Saturday, places Friday's close among the sessions before it, and says it is a close", async () => {
    vi.setSystemTime(SATURDAY)
    serveHistory({ INDIAVIX: lastDayHigh, NIFTY: niftyCloses })
    const friday = Date.UTC(2026, 10, 20, 10, 0) // 15:30 in India
    render(
      <VolContext
        {...feedOf({
          vix: line({ ltp: 13.42, prev_close: 13.11, last_trade_time: friday }, Date.now() - 500),
          marketOpen: false,
        })}
        atmIv={18}
        record={OFF}
      />
    )
    await settle()
    expect(card().querySelector('[data-feed="closed"]')).toHaveTextContent('Market closed')
    expect(card().querySelector('[data-feed="live"]')).toBeNull()
    // The year ends on Thursday: Friday's own close (30.00, a new high) is not part of its year.
    expect(card().querySelector('[data-vix-year]')).toHaveTextContent(
      '40th percentile of the last year · rank 38 · year 10.00 to 19.00'
    )
    expect(card()).toHaveTextContent(
      'The year is from the closes up to 19 Nov; VIX is at the 20 Nov close.'
    )
  })

  it("after today's close, says VIX is at today's close", async () => {
    vi.setSystemTime(Date.UTC(2026, 10, 17, 11, 0)) // 16:30 in India
    serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses })
    const close = Date.UTC(2026, 10, 17, 10, 0)
    render(
      <VolContext
        {...feedOf({
          vix: line({ ltp: 13.42, prev_close: 13.11, last_trade_time: close }, Date.now() - 500),
          marketOpen: false,
        })}
        atmIv={18}
        record={OFF}
      />
    )
    await settle()
    expect(card()).toHaveTextContent(
      "The year is from yesterday's closes; VIX is at today's close."
    )
  })

  it("names India VIX as context only for another underlying, and works realised from that one's own closes", async () => {
    const history = serveHistory({ INDIAVIX: vixCloses, BANKNIFTY: niftyCloses })
    render(
      <VolContext
        {...feedOf({ underlying: { symbol: 'BANKNIFTY', exchange: 'NSE_INDEX' } })}
        atmIv={15.5}
        record={OFF}
      />
    )
    await settle()
    expect(card()).toHaveTextContent("India VIX is NIFTY's; here it is context only.")
    expect(card().querySelector('[data-realised]')).toHaveTextContent(
      'BANKNIFTY realised (20 sessions) 16.3% · ATM IV 15.5%, 0.8 points below'
    )
    expect(
      history.mock.calls.map((call) => JSON.parse(String(call[1]?.body)).symbol).sort()
    ).toEqual(['BANKNIFTY', 'INDIAVIX'])
  })

  it('says how many sessions it read when there are too few, and how many the figures stand on below 200', async () => {
    serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses }, 43)
    const first = render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    expect(card().querySelector('[data-vix-year]')).toHaveTextContent(
      "Too few sessions to place today's VIX: 43 read."
    )
    first.unmount()
    resetDailyCloses()
    window.localStorage.clear()
    serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses }, 14)
    const second = render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    expect(card().querySelector('[data-realised]')).toHaveTextContent(
      'Realised volatility needs 21 daily closes; 14 read.'
    )
    second.unmount()
    resetDailyCloses()
    window.localStorage.clear()
    serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses }, 143)
    render(<VolContext {...feedOf()} atmIv={18} record={OFF} />)
    await settle()
    expect(card().querySelector('[data-vix-year]')).toHaveTextContent('· from 143 sessions')
  })

  it("says the daily record is off for NIFTY's own IV rank, and nothing of it for a share (N2.2)", async () => {
    serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses })
    const view = render(<VolContext {...feedOf()} atmIv={13.1} record={OFF} />)
    await settle()
    expect(card().querySelector('[data-recorded-iv]')).toHaveTextContent(
      "SUDARSHAN's daily record is off, so NIFTY's own IV rank is not kept. India VIX above stands in for it."
    )
    view.unmount()
    serveHistory({ INDIAVIX: vixCloses, RELIANCE: niftyCloses })
    render(
      <VolContext
        {...feedOf({ underlying: { symbol: 'RELIANCE', exchange: 'NSE' } })}
        atmIv={null}
        record={OFF}
      />
    )
    await settle()
    expect(card().querySelector('[data-recorded-iv]')).toBeNull()
  })

  it('shows the last close, said as a close, before the first frame', async () => {
    serveHistory({ INDIAVIX: vixCloses, NIFTY: niftyCloses })
    render(<VolContext {...feedOf({ vix: undefined })} atmIv={18} record={OFF} />)
    await settle()
    expect(card().querySelector('[data-feed="live"]')).toBeNull()
    expect(card()).toHaveTextContent('Waiting for prices')
    expect(card().querySelector('[data-vix-now]')).toHaveTextContent(
      'India VIX11.00at the 16 Nov close'
    )
    expect(card()).not.toHaveTextContent('real-time')
    expect(screen.queryByText(/\+0\.31/)).toBeNull()
  })
})
