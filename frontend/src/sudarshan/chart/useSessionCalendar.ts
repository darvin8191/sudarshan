/**
 * The exchange's hours for a screen that draws a computed chart, read again when a read fails.
 *
 * A calendar read that failed is tried again as soon as the shared book will ask the server again:
 * the book keeps a cool-off after a failed fetch, a look inside it asks nobody, so the next look is
 * timed to its end (v0.21.0 phone review L3; the waits below fell inside it, and the server was
 * next asked 510 s after a failure). Where the book has the day's hours and none for this exchange,
 * the waits below are used (v0.20.0 phone review L7). Never a tight loop. The screen
 * hands what it finds to its chart (`ComputedChart.hoursArrived`), whose own read is made once a
 * load, so candles open on the minute again without a reload.
 */
import type { SessionCalendar } from 'openalgo-charts'
import { useEffect, useState } from 'react'
import { sessionCalendarFor, sessionHoursRetryAt } from '@/lib/trading/sessionHours'

export const CALENDAR_RETRY_MS = [30_000, 60_000, 120_000, 300_000] as const
/** How long after the book's cool-off ends the next look is made, so that it asks the server. */
export const AFTER_COOL_OFF_MS = 1_000

/** The hours of `exchange`, or null while they are not known (no exchange, no key, or no answer). */
export function useSessionCalendar(
  exchange: string | null,
  apiKey: string | null
): SessionCalendar | null {
  const [found, setFound] = useState<{ exchange: string; calendar: SessionCalendar } | null>(null)
  useEffect(() => {
    if (!apiKey || !exchange) return
    let gone = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const read = (tries: number) => {
      const again = () => {
        if (gone) return
        // While a failed fetch cools off in the book, a look asks nobody: the next one is made
        // when the cool-off ends, not at 30, 90 and 210 s and then only at 510 s (v0.21.0 phone
        // review L3). The server is still asked once a cool-off at most.
        const retryAt = sessionHoursRetryAt()
        const wait =
          retryAt === null
            ? CALENDAR_RETRY_MS[Math.min(tries, CALENDAR_RETRY_MS.length - 1)]
            : Math.max(retryAt - Date.now(), 0) + AFTER_COOL_OFF_MS
        timer = setTimeout(() => read(tries + 1), wait)
      }
      void sessionCalendarFor(exchange, apiKey).then((calendar) => {
        if (gone) return
        if (calendar) setFound({ exchange, calendar })
        else again()
      }, again)
    }
    read(0)
    return () => {
      gone = true
      clearTimeout(timer)
    }
  }, [exchange, apiKey])
  return found !== null && found.exchange === exchange ? found.calendar : null
}
