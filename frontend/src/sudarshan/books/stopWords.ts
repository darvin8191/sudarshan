/**
 * A stop of the scalping terminal that could not be read, saved or removed (SUDARSHAN M6.9, v0.29.0).
 *
 * The page shows what he set at once, before the server has it. A save that failed was said by nothing:
 * the page went on showing a stop that nobody watches, and after a removal that failed, no stop where one
 * is still set and closes the position when it is hit.
 */
import { showToast } from '@/utils/toast'
import { contractOf } from './sandboxToast'
import { refusalReason } from './sendOutcome'

export const STOPS_NOT_READ =
  'Your stops could not be read just now, so the ones you see here may be out of date. Reload the page to look again.'

/** Where the dialog says that nothing is held: the positions were not read, which is not "none". */
export const POSITION_NOT_READ =
  'Your positions could not be read just now, so a stop cannot be set here. Close this and try again in a moment.'

/** The app said no: nothing was changed. */
const NOT_DONE = {
  saved: (stop: string) => `${stop} was not saved, so nothing watches it. Set it again.`,
  removed: (stop: string) =>
    `${stop} was not removed. It is still set, and closes the position when it is hit. Remove it again.`,
}
/** No answer came back: it may have been done. */
const NOT_CERTAIN = {
  saved: (stop: string) =>
    `${stop} may not be saved: no answer came back. Look at its position on this page, and set it again if no stop shows there.`,
  removed: (stop: string) =>
    `${stop} may still be set: no answer came back. Look at its position on this page: while a stop shows there, it is set.`,
}

/** Say that a stop was not `done` ("saved" or "removed"), or that this is not certain. */
export function sayStopNot(
  done: 'saved' | 'removed',
  stop: { symbol: string; exchange: string },
  error: unknown
): void {
  const words = refusalReason(error) === null ? NOT_CERTAIN : NOT_DONE
  showToast.error(words[done](`Your stop on ${contractOf(stop)}`), 'orders')
}
