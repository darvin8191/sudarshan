// SUDARSHAN M12.2: whether the alert links are fenced, asked the way a stranger would ask. With
// the nginx lines installed (sudarshan/README.md, "The fence around the alert links") an address
// that is not TradingView's gets nginx's own "not found" and the app never sees the request;
// without them the look reaches OpenAlgo, which answers in its own way. This phone's address is not
// TradingView's, so what it is told is what everybody is told. A look only: it names no link, sends
// no sign-in, and an alert link takes nothing from a GET.
import { AUTOMATION_LINK } from './types'

export type Fence = 'up' | 'open' | 'unknown'

/** The address looked at: no strategy's link has this shape. */
export const FENCE_LOOK = `${AUTOMATION_LINK}/check`
const WAIT_MS = 8_000

export async function fenceState(): Promise<Fence> {
  const stop = new AbortController()
  const timer = setTimeout(() => stop.abort(), WAIT_MS)
  try {
    const answer = await fetch(FENCE_LOOK, {
      cache: 'no-store',
      credentials: 'omit',
      signal: stop.signal,
    })
    // The app's answer to a GET of a link that only takes alerts, or its own words for no such link.
    if (answer.status === 405) return 'open'
    if (answer.status !== 404) return 'unknown'
    const said = await answer.text()
    if (/<center>nginx/i.test(said)) return 'up'
    return said.trimStart().startsWith('{') ? 'open' : 'unknown'
  } catch {
    return 'unknown'
  } finally {
    clearTimeout(timer)
  }
}

/** The step's line for it, in the owner's words. */
export const FENCE_WORDS: Record<Fence, { ok: boolean; sentence: string }> = {
  up: { ok: true, sentence: 'Only TradingView’s addresses reach the alert links.' },
  open: {
    ok: false,
    sentence:
      'The alert links are not fenced: whoever gets this strategy’s link can send it orders from any address. Install the nginx lines on the server first (README, "The fence around the alert links").',
  },
  unknown: {
    ok: false,
    sentence:
      'Whether the alert links are fenced could not be checked. Close this and open it again in a minute.',
  },
}
