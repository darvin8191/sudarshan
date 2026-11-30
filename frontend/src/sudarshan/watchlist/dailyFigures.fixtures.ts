/** A made-up trading calendar for the daily figures' tests. Not a test file. */
import type { SessionSource } from './dailyFigures'

const IST_MS = 19_800_000

/**
 * Sessions on weekdays from 09:15 to 15:30 in India, none on the dates in `closed`: what
 * `sessionFrom` answers is the session open at an instant, or else the next one to open.
 */
export function weekdayCalendar(closed: readonly string[] = []): SessionSource {
  return {
    sessionFrom(utcSeconds: number) {
      for (let ahead = 0; ahead < 30; ahead += 1) {
        const day = new Date(utcSeconds * 1000 + IST_MS + ahead * 86_400_000)
          .toISOString()
          .slice(0, 10)
        const weekday = new Date(`${day}T12:00:00Z`).getUTCDay()
        if (weekday === 0 || weekday === 6 || closed.includes(day)) continue
        const open = Date.parse(`${day}T09:15:00+05:30`) / 1000
        const close = Date.parse(`${day}T15:30:00+05:30`) / 1000
        if (close > utcSeconds) return { date: day, open, close }
      }
      return null
    },
  }
}
