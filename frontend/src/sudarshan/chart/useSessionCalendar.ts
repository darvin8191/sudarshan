/**
 * The exchange's hours for a screen that draws a computed chart, read again when a read fails.
 *
 * A calendar read that failed is tried again after these waits during the visit, then every five
 * minutes (v0.20.0 phone review L7). Each try is a look in the shared book, which asks the server
 * again only once its own cool-off since the failure has passed: never a tight loop. The screen
 * hands what it finds to its chart (`ComputedChart.hoursArrived`), whose own read is made once a
 * load, so candles open on the minute again without a reload.
 */
import type { SessionCalendar } from 'openalgo-charts'
import { useEffect, useState } from 'react'
import { sessionCalendarFor } from '@/lib/trading/sessionHours'

export const CALENDAR_RETRY_MS = [30_000, 60_000, 120_000, 300_000] as const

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
        const wait = CALENDAR_RETRY_MS[Math.min(tries, CALENDAR_RETRY_MS.length - 1)]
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
