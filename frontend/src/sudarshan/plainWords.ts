/**
 * M1.11: what OpenAlgo's own pages say when something went wrong, in a trader's words.
 *
 * Upstream's pages speak to a developer in places: "Check the backend logs", "Request failed with
 * status code 502", the web server's error page with its tags and all, a form's errors as JSON.
 * The pages are not edited one by one. What they show passes one of these places, and each asks
 * here first:
 *
 * - the request clients (`api/client.ts`), for every request that failed;
 * - the toasts (`utils/toast.ts`);
 * - the notes on the strategy pages (`components/strategy-module/StrategyParts.tsx`) and the
 *   option chain's error (`pages/OptionChain.tsx`).
 *
 * Only what is listed below is changed, a whole sentence at a time. Every other one, the server's
 * own among them, is shown as it came. The error keeps its code, status and request, and the
 * server's log keeps the cause: only the words a person reads are different.
 */
import axios, { type InternalAxiosRequestConfig } from 'axios'

/** A read with no answer. Nothing was changed by it, so it is simply made again. */
export const NO_ANSWER = 'No answer came from OpenAlgo. Check the connection, then try again.'
/** A change with no answer, or one that says nothing: it may have been made all the same. */
export const MAY_BE_DONE =
  'OpenAlgo did not say whether this was done. Look at this page, and at Orders for an order, before you do it again.'
/** The web server answered in OpenAlgo's place, as while a release is installed. */
export const NOT_ANSWERING =
  'OpenAlgo is not answering just now. It may be starting again: try again in a minute.'
/** OpenAlgo answered that it failed, and not why. */
export const NOT_DONE = 'OpenAlgo could not do this just now. Try again in a minute.'
/** A read that was refused with no reason given. */
export const NOT_READ = 'OpenAlgo could not answer this. Reload the page and try again.'
/** A change that was refused with no reason given. */
export const REFUSED = 'OpenAlgo refused this, so nothing was done. Reload the page and try again.'
/** Seconds, not a minute: the limits on orders and prices count by the second. */
export const TOO_MANY = 'Too many requests at once. Wait a few seconds, then try again.'
export const LOGGED_OUT = 'Your login has ended. Log in again.'
/** A form's errors, which the server lists box by box for a program. */
export const NOT_ACCEPTED =
  'Something you filled in was not accepted. Check each box, then try again.'
/** A strategy's page and its form, whose way on is the list. */
export const STRATEGY_NOT_READ =
  'This strategy could not be read just now. Go back to the list and open it again in a moment.'
const NOT_SENT =
  'This page could not send that, so nothing was done. Check the connection, reload the page and try again.'
const NO_KEY = 'OpenAlgo has no key of its own yet. Open API Key in the menu and make one.'
const OWN_RECORD = "What is below is the strategy's own record."

/** Said by the server when it has nothing to say: the answer's status tells more. */
const WORDLESS: ReadonlySet<string> = new Set([
  'Internal server error',
  'An unexpected error occurred',
  'An error occurred processing your request',
])

/** Upstream's sentences, whole, and what is said in their place. */
const SAID: ReadonlyMap<string, string> = new Map([
  // The request clients, before anything is sent, and the app's refusal of an old page.
  ['CSRF token is required for this operation', NOT_SENT],
  ['Failed to fetch CSRF token. Please refresh the page and try again.', NOT_SENT],
  [
    'Security token expired or invalid. Please refresh the page and try again.',
    'This page was open too long, so nothing was done. Reload it and try again.',
  ],
  [
    'You do not have permission to access this resource',
    'OpenAlgo refused this, so nothing was done. Log out and in again, then try once more.',
  ],
  ['Rate limit exceeded. Please slow down your requests.', TOO_MANY],
  // The browser's own words for a request that never left.
  ['Failed to fetch', NO_ANSWER],
  // The key OpenAlgo's pages read prices with.
  [
    'Invalid openalgo apikey',
    'OpenAlgo did not accept the key this page holds. Log out and in again, then try once more.',
  ],
  ['No API key is configured for this user', NO_KEY],
  ['API key not found. Generate one at /apikey', NO_KEY],
  // An order that may be on its way: Orders is the page's one name.
  [
    'The connection to the broker dropped after the order was sent, so it may have been placed. Check the order book before placing it again.',
    'The connection to Upstox dropped after the order was sent, so it may have been placed. Look at Orders before you place it again.',
  ],
  [
    'This order is already being sent to your broker. Check the order book before approving it again.',
    'This order is already being sent to Upstox. Look at Orders before you approve it again.',
  ],
  // The strategy pages.
  [
    'Failed to load strategies. Check the backend logs.',
    'Your strategies could not be read just now. This page reads them again by itself every half minute.',
  ],
  [
    'Broker orderbook was not requested because no strategy run is available. Showing recorded strategy audit data, which is not broker confirmation.',
    `This strategy has not run yet, so it has no orders at Upstox. ${OWN_RECORD}`,
  ],
  [
    'Broker tradebook was not requested because no strategy run is available. Showing recorded strategy audit data, which is not broker confirmation.',
    `This strategy has not run yet, so it has no trades at Upstox. ${OWN_RECORD}`,
  ],
  [
    'Broker unavailable: showing recorded strategy audit, which may lag.',
    `Upstox's own list could not be read just now. ${OWN_RECORD} It may be behind: reload the page in a moment to read Upstox again.`,
  ],
  // The tools.
  [
    "No broker session for source='api'. Log in to your broker, or use source='db' to backtest from local history.",
    'There is no Upstox login now, so prices cannot be read from Upstox. Log in to Upstox, or choose Historify under Data source.',
  ],
  [
    'The sector map could not be built. Details are in the error log.',
    'The sector map could not be built just now. Try again in a minute.',
  ],
])

/** "Failed to fetch GEX data" and its kin: what the tools say of a read that did not come. */
const UNREAD = /^Failed to (?:fetch|load|get) ([\w&' -]{2,40})\.?(?: Please try again\.)?$/
const NOT_WORKED_OUT = /^Failed to calculate ([\w&' -]{2,40})\.?$/
/** The option chain's own status line. */
const STATUS_LINE = /^HTTP error! status: (\d{3})$/

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

/** What an answer's status says when the answer itself says nothing. */
function wordsForStatus(status: number | undefined, sent: boolean): string {
  if (status === 401) return LOGGED_OUT
  if (status === 429) return TOO_MANY
  if (status !== undefined && status < 500) return sent ? REFUSED : NOT_READ
  if (sent) return MAY_BE_DONE
  if (status === undefined) return NO_ANSWER
  return status === 500 ? NOT_DONE : NOT_ANSWERING
}

/** One of upstream's sentences in a trader's words; any other text as it came. */
export function plainWords(text: string): string {
  // A caller can hand over what is no text at all: an error's `message` is typed, not checked.
  if (typeof text !== 'string') return text
  const said = text.trim()
  const known = WORDLESS.has(said) ? NOT_DONE : SAID.get(said)
  if (known) return known
  const unread = UNREAD.exec(said)
  if (unread) return `${capital(unread[1])} could not be read just now. Try again in a moment.`
  const unworked = NOT_WORKED_OUT.exec(said)
  if (unworked)
    return `${capital(unworked[1])} could not be worked out just now. Try again in a moment.`
  const status = STATUS_LINE.exec(said)
  return status ? wordsForStatus(Number(status[1]), false) : text
}

/**
 * A sentence and what to do next, for a page that puts the two together: one full stop between
 * them, and no second "try again" after a sentence that has said it.
 */
export function andNext(sentence: string, next = 'Try again.'): string {
  const said = sentence.trim()
  const ended = /[.!?]$/.test(said) ? said : `${said}.`
  return /\btry again\b/i.test(said) ? ended : `${ended} ${next}`
}

/**
 * Whether a request may have changed something, so that a lost answer does not mean "not done".
 * A page's own route changes something unless it is a GET. Under /api/v1 prices, history and
 * backtests are asked for with a POST too: there, only an order, a cancel or a close does.
 */
function sends(config: InternalAxiosRequestConfig | undefined): boolean {
  if ((config?.method ?? 'get').toLowerCase() === 'get') return false
  if (!(config?.baseURL ?? '').endsWith('/api/v1')) return true
  return /(?:order|closeposition)$/.test(config?.url ?? '')
}

/** What the request library says of a request that failed: never meant for a reader. */
const TRANSPORT =
  /^(?:Network Error|Request aborted|timeout of \d+ ?ms exceeded|Request failed with status code \d+)$/
/** A page with its tags, or a status line ("400 Bad Request: ..."), where a sentence should be. */
const MACHINE = /^\s*<|^\s*\d{3} [A-Z]/

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null

/** The text when it was written for a reader, in a trader's words; null when it was not. */
function readable(text: unknown): string | null {
  if (typeof text !== 'string' || !text.trim() || WORDLESS.has(text.trim())) return null
  return TRANSPORT.test(text) || MACHINE.test(text) ? null : plainWords(text)
}

/**
 * A failed request in a trader's words, wherever a page takes them from: the error's `message`,
 * or the `message` of the answer itself. A request the page called off is left alone. The order
 * screens word a send that may have gone themselves, by the answer and its status
 * (`books/sendOutcome.ts`), never by these words.
 */
export function sayPlainly(error: unknown): void {
  if (!(error instanceof Error) || axios.isCancel(error)) return
  const failed = axios.isAxiosError(error) ? error : null
  const sent = sends(failed?.config)
  const byStatus = wordsForStatus(failed?.response?.status, sent)
  const body: unknown = failed?.response?.data
  let own: string | null = null
  if (isRecord(body)) {
    // A form's errors stay as they are for a send: the order ticket reads them for itself.
    own = isRecord(body.message) && !sent ? NOT_ACCEPTED : readable(body.message)
    if (own !== null) body.message = own
    // "An unexpected error occurred" is all most routes say of a fault of their own. An empty
    // reason stays empty: the order screens have their own words for a refusal without one.
    else if (typeof body.message === 'string' && body.message.trim()) body.message = byStatus
  }
  // Upstream's client may have put anything here: the answer's text, or a form's errors.
  error.message = readable(error.message) ?? own ?? byStatus
}
