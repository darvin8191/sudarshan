/**
 * The underlying's own IV percentile from SUDARSHAN's daily record (M11.10, N2.2), on the IV tab's
 * context card. The record (M9.25, the screener's `day_record`) keeps NIFTY's and BANKNIFTY's ATM
 * IV of the monthly expiry five minutes before each close; this reads it when the tab opens and
 * after the page's socket comes back, never on a timer, and quotes the record's own figure, never
 * today's phone-worked IV against it. While the record is off it says so: India VIX stands in.
 */
import { useEffect, useState } from 'react'
import { formatAmount } from '@/sudarshan/dashboard/format'
import type { DayRecordAnswer } from '@/sudarshan/screener/types'
import { type DayRecordRead, readDayRecord } from './api'
import { expiryDay } from './words'

/** The underlyings the record keeps (owner decision R2), as the feed names their index. */
export const RECORDED = new Set(['NIFTY', 'BANKNIFTY'])
/** Sessions the percentile needs, the last one included (the screener's `MIN_RANK_DAYS`). */
export const MIN_SESSIONS = 20

export type RecordedIv = DayRecordRead | { state: 'reading' }

/** YYYYMMDD as the record keeps a session, in the card's words: "28 Nov". */
const sessionDay = (session: number) => {
  const text = String(session)
  return expiryDay(`${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`)
}

/**
 * An IV as the feed reports it, in per cent: the unit is the feed's own and not yet checked against
 * a live session (M11.3). An index's IV is never under 3% nor over 300%, so a figure up to 3 is a
 * fraction and anything above it is already per cent.
 */
export const ivPercent = (iv: number) => (iv <= 3 ? iv * 100 : iv)

/** The card's line for the record, or null where the record keeps nothing of this underlying. */
export function recordedWords(name: string, read: RecordedIv): string | null {
  if (!RECORDED.has(name)) return null
  if (read.state === 'reading') return `Reading ${name}'s own IV from SUDARSHAN's daily record.`
  if (read.state === 'off')
    return `SUDARSHAN's daily record is off, so ${name}'s own IV percentile is not kept. India VIX above stands in for it.`
  if (read.state === 'failed')
    return "SUDARSHAN's daily record could not be read just now. It is read again when you open this tab."
  return placed(name, read.record)
}

function placed(name: string, record: DayRecordAnswer): string {
  const kept = record.rows.filter((row) => row.atm_iv !== null)
  const last = kept.at(-1)
  if (!last || last.atm_iv === null)
    return `${name}'s own IV percentile needs ${MIN_SESSIONS} recorded sessions: none recorded yet.`
  if (record.iv_percentile === null || kept.length < MIN_SESSIONS)
    return `${name}'s own IV percentile needs ${MIN_SESSIONS} recorded sessions: ${kept.length} so far, since ${sessionDay(kept[0].session)}.`
  return `At the ${sessionDay(last.session)} record (five minutes before the close), ${name}'s monthly ATM IV was ${formatAmount(ivPercent(last.atm_iv), 1)}%, higher than on ${Math.round(record.iv_percentile)}% of ${kept.length - 1} recorded sessions.`
}

/**
 * The record of this underlying: read when the card first shows (the IV tab opening) and again when
 * `epoch` changes (the page's socket signed in again), never on a timer. Nothing is read for an
 * underlying the record does not keep.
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
        /* cancelled: the card has gone, or another read took its place */
      })
    return () => controller.abort()
  }, [kept, name, reconnects])
  return read.key === name ? read.answer : { state: 'reading' }
}
