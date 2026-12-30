/**
 * The underlying's own IV in its last year from SUDARSHAN's daily record (M11.10, N2.2; D9), on the IV
 * tab. The record (M9.25, the screener's `day_record`) keeps NIFTY's and BANKNIFTY's ATM IV of the
 * monthly expiry five minutes before each close, and the days before it began worked out from closing
 * prices; this reads it when the tab opens and after the page's socket comes back, never on a timer,
 * and quotes the record's own last figure, never today's phone-worked IV of the expiry on screen against
 * it. While the record is off it says so: India VIX stands in.
 */
import { useEffect, useState } from 'react'
import { formatAmount } from '@/sudarshan/dashboard/format'
import { type DayRecordRead, readDayRecord } from './api'
import { ownDays, ownYear, RECORDED, workedOutWords } from './ivYear'
import { MIN_SESSIONS } from './volContext'
import { expiryDay } from './words'

export type RecordedIv = DayRecordRead | { state: 'reading' }

/** The record's last day with an IV, and where that stands in the year before it. */
function lastOf(read: RecordedIv) {
  if (read.state !== 'ok') return null
  const days = ownDays(read.record)
  const last = days.at(-1)
  return last ? { last, year: ownYear(days, last.close, last.day) } : null
}

/** The card's line for the record, or null where the record keeps nothing of this underlying. */
export function recordedWords(name: string, read: RecordedIv): string | null {
  if (!RECORDED.has(name)) return null
  if (read.state === 'reading') return `Reading ${name}'s own IV from SUDARSHAN's daily record.`
  if (read.state === 'off')
    return `SUDARSHAN's daily record is off, so ${name}'s own IV rank is not kept. India VIX above stands in for it.`
  if (read.state === 'failed')
    return "SUDARSHAN's daily record could not be read just now. It is read again when you open this tab."
  const found = lastOf(read)
  const needs = `${name}'s own IV rank needs ${MIN_SESSIONS} sessions before the last one`
  if (found === null) return `${needs}: none is kept yet.`
  const { last, year } = found
  const { place, since } = year
  if (place.kind === 'few')
    return since === null
      ? `${needs}: ${expiryDay(last.day)} is the first.`
      : `${needs}: ${place.sessions} so far, since ${expiryDay(since)}${workedOutWords(year)}.`
  const lead = last.workedOut
    ? `Worked out from the ${expiryDay(last.day)} closing prices`
    : `At the ${expiryDay(last.day)} record (five minutes before the close)`
  const rank = place.rank === null ? 'higher' : `IV rank ${place.rank}, higher`
  return (
    `${lead}, ${name}'s monthly ATM IV was ${formatAmount(last.close, 1)}%: ${rank} than on ` +
    `${place.percentile}% of its last ${place.sessions} sessions (${formatAmount(place.low, 1)}% to ` +
    `${formatAmount(place.high, 1)}%)${workedOutWords(year)}.`
  )
}

/** Beside the tab's ATM IV: "IV rank 43 at the 5 Jan record"; undefined while there is none. */
export function rankHint(name: string, read: RecordedIv): string | undefined {
  const found = RECORDED.has(name) ? lastOf(read) : null
  if (found === null || found.year.place.kind !== 'placed') return undefined
  const { rank } = found.year.place
  if (rank === null) return undefined
  return `IV rank ${rank} at the ${expiryDay(found.last.day)} ${found.last.workedOut ? 'close' : 'record'}`
}

/**
 * The record of this underlying: read when the tab first shows and again when `epoch` changes (the
 * page's socket signed in again), never on a timer. Nothing is read for an underlying the record does
 * not keep.
 */
export function useRecordedIv(name: string, exchange: string, epoch: number): RecordedIv {
  const kept = RECORDED.has(name) && exchange === 'NSE_INDEX'
  // The socket's first sign-in (0 to 1) is no reconnect: only a later one reads again.
  const reconnects = Math.max(epoch, 1)
  const [read, setRead] = useState<{ key: string; answer: RecordedIv }>({
    key: '',
    answer: { state: 'reading' },
  })
  // biome-ignore lint/correctness/useExhaustiveDependencies: `reconnects` is the trigger: a reconnect reads again
  useEffect(() => {
    if (!kept) return
    const controller = new AbortController()
    readDayRecord(name, controller.signal)
      .then((answer) => setRead({ key: name, answer }))
      .catch(() => {
        /* cancelled: the tab has gone, or another read took its place */
      })
    return () => controller.abort()
  }, [kept, name, reconnects])
  return read.key === name ? read.answer : { state: 'reading' }
}
