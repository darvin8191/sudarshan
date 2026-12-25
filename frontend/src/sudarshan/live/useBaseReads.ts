/**
 * The daily candles behind a change whose previous close was not seen in its own session
 * (v0.26.0, `sessionBase.ts`): a row or a tile first opened after the close or before the open.
 *
 * One read per instrument and session, kept on the phone with the bases, so a list followed while
 * the market was open reads nothing in the evening, and a weekend's reads serve on Monday morning.
 * At most 60 for a list, four a second (the pace of the 52-week figures, owner decision L2), the
 * ones with no change to show first. Nothing is read while the page is hidden, and nothing on a
 * timer once every row has been asked for; a read that fails is tried again when the list opens
 * again.
 */
import { useEffect, useRef, useState } from 'react'
import { loadDailyBars } from '@/sudarshan/chart/api'
import { keyOf } from '@/sudarshan/dashboard/live'
import { shiftDay } from '@/sudarshan/watchlist/dailyFigures'
import { closeBefore, sessionBases } from './sessionBase'

export const MAX_READS = 60
export const READS_PER_SECOND = 4
/** How far back the candles are read: a long weekend and more. */
const BACK_DAYS = 10

/** One change to settle: the instrument, the session it is the change of, and whether none is shown. */
export interface BaseAsk {
  symbol: string
  exchange: string
  session: string
  missing: boolean
}

const idOf = (ask: BaseAsk) => `${keyOf(ask.symbol, ask.exchange)}|${ask.session}`

/**
 * Reads what `asks` needs and draws the caller again as each lands. `scope`: the day and the list.
 * `perSecond` (D24): a screen whose answer needs every row of a short, fixed list may ask faster.
 */
export function useBaseReads(
  apiKey: string | null,
  asks: readonly BaseAsk[],
  scope: string,
  perSecond: number = READS_PER_SECOND
): void {
  const [, setLanded] = useState(0)
  const asked = useRef({ scope, ids: new Set<string>() })
  if (asked.current.scope !== scope) asked.current = { scope, ids: new Set() }
  const queue = useRef(asks)
  queue.current = asks
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const { ids } = asked.current
  const due = apiKey !== null && ids.size < MAX_READS && asks.some((ask) => !ids.has(idOf(ask)))
  // biome-ignore lint/correctness/useExhaustiveDependencies: another list starts its own reads
  useEffect(() => {
    if (!due || apiKey === null) return
    const step = () => {
      if (document.visibilityState === 'hidden') return
      const { ids } = asked.current
      if (ids.size >= MAX_READS) return
      const waiting = queue.current.filter((ask) => !ids.has(idOf(ask)))
      const ask = waiting.find((each) => each.missing) ?? waiting[0]
      if (!ask) return
      ids.add(idOf(ask))
      const day = ask.session.slice(-10)
      void loadDailyBars(
        apiKey,
        ask.symbol,
        ask.exchange,
        shiftDay(day, -BACK_DAYS),
        shiftDay(day, -1)
      ).then(
        (bars) => {
          const close = bars === null ? null : closeBefore(bars, ask.session)
          if (close === null) return
          sessionBases.settle(keyOf(ask.symbol, ask.exchange), ask.session, close)
          if (alive.current) setLanded((n) => n + 1)
        },
        () => {} // not read: the row keeps what it shows
      )
    }
    step()
    const timer = setInterval(step, 1000 / perSecond)
    return () => clearInterval(timer)
  }, [due, apiKey, scope, perSecond])
}
