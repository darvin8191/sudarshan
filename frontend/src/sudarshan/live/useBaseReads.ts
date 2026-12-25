/**
 * The daily candles behind a change whose previous close was not seen in its own session
 * (v0.26.0, `sessionBase.ts`): a row or a tile first opened after the close or before the open.
 *
 * One read per instrument and session, kept on the phone with the bases, so a list followed while
 * the market was open reads nothing in the evening, and a weekend's reads serve on Monday morning.
 * At most 60 for a list, four a second (the pace of the 52-week figures, owner decision L2), the
 * ones with no change to show first. Nothing is read while the page is hidden, and nothing on a
 * timer once every row has been asked for; a read that fails is tried again when the list opens
 * again, or in the same visit where the screen asks for that (`tries`).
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

/** How a screen may ask, where the watchlist's way does not suit it (D24). */
export interface Asking {
  /** Reads a second. OpenAlgo releases one history read each 0.35 s: more only queue there. */
  perSecond?: number
  /** How often a read that was refused or got no answer is made in one visit, the first included. */
  tries?: number
}

interface Asked {
  scope: string
  /** Every change asked for, and how many times. */
  ids: Map<string, number>
  /** Refused or not answered, and to be asked for once more, after the ones not asked for yet. */
  again: Set<string>
  /** Answered, or given up. */
  over: Set<string>
}

const nothingAsked = (scope: string): Asked => ({
  scope,
  ids: new Map(),
  again: new Set(),
  over: new Set(),
})

/**
 * Reads what `asks` needs and draws the caller again as each lands. `scope`: the day and the list.
 * True while a change that is not shown yet may still come from here.
 */
export function useBaseReads(
  apiKey: string | null,
  asks: readonly BaseAsk[],
  scope: string,
  { perSecond = READS_PER_SECOND, tries = 1 }: Asking = {}
): boolean {
  const [, setLanded] = useState(0)
  const asked = useRef<Asked>(nothingAsked(scope))
  if (asked.current.scope !== scope) asked.current = nothingAsked(scope)
  const queue = useRef(asks)
  queue.current = asks
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const { ids, again, over } = asked.current
  const waits = (ask: BaseAsk) => {
    const id = idOf(ask)
    return ids.has(id) ? again.has(id) : ids.size < MAX_READS
  }
  const due = apiKey !== null && asks.some(waits)
  // biome-ignore lint/correctness/useExhaustiveDependencies: another list starts its own reads
  useEffect(() => {
    if (!due || apiKey === null) return
    const step = () => {
      if (document.visibilityState === 'hidden') return
      const mine = asked.current
      const fresh =
        mine.ids.size < MAX_READS ? queue.current.filter((ask) => !mine.ids.has(idOf(ask))) : []
      const ask =
        fresh.find((each) => each.missing) ??
        fresh[0] ??
        queue.current.find((each) => mine.again.has(idOf(each)))
      if (!ask) return
      const id = idOf(ask)
      mine.ids.set(id, (mine.ids.get(id) ?? 0) + 1)
      mine.again.delete(id)
      const landed = (bars: Awaited<ReturnType<typeof loadDailyBars>>) => {
        const close = bars === null ? null : closeBefore(bars, ask.session)
        if (close !== null) sessionBases.settle(keyOf(ask.symbol, ask.exchange), ask.session, close)
        // No answer (null) is asked for again while tries are left; no candle is an answer.
        if (bars === null && (mine.ids.get(id) ?? 0) < tries) mine.again.add(id)
        else mine.over.add(id)
        if (alive.current && (close !== null || tries > 1)) setLanded((n) => n + 1)
      }
      const day = ask.session.slice(-10)
      void loadDailyBars(
        apiKey,
        ask.symbol,
        ask.exchange,
        shiftDay(day, -BACK_DAYS),
        shiftDay(day, -1)
      ).then(landed, () => landed(null))
    }
    step()
    const timer = setInterval(step, 1000 / perSecond)
    return () => clearInterval(timer)
  }, [due, apiKey, scope, perSecond])
  return apiKey !== null && asks.some((ask) => ask.missing && !over.has(idOf(ask)))
}
