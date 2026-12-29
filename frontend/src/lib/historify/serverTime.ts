/**
 * The times Historify's page writes: when a symbol was added, when a schedule ran and runs next.
 *
 * The server sends its own clock, which is India's, and names no zone; a schedule's next run comes
 * with its zone. Read by `new Date`, the first is the device's clock, so a phone or a laptop set to
 * another zone moved it, and `toLocaleString` with no locale wrote it the American way round.
 */
import { formatDateTimeIst, formatIstLabel } from '@/lib/trading/format'

const ZONED = /(Z|[+-]\d\d:?\d\d)$/

const momentOf = (iso: string): number => Date.parse(ZONED.test(iso) ? iso : `${iso}+05:30`)

/** 29 Dec 2026; empty where the server sent no time that can be read. */
export const serverDay = (iso: string): string => formatIstLabel(momentOf(iso), 'date')

/** 29 Dec 2026, 20:05. */
export const serverMoment = (iso: string): string => formatDateTimeIst(momentOf(iso))
