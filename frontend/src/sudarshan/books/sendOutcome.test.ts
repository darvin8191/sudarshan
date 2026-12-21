/**
 * What an exit's or a cancel's answer says about the order (M6.9): anything
 * that may have reached the broker is not confirmed; only a 4xx the app gives
 * before anything was sent, or a request that never left, is a refusal.
 */
import { AxiosError, AxiosHeaders } from 'axios'
import { describe, expect, it } from 'vitest'
import {
  appAnswered,
  cancelAllEach,
  cancelAllSettled,
  NOT_CONFIRMED,
  notConfirmed,
  refusalReason,
  thrownOutcome,
  withoutCode,
} from './sendOutcome'

function answered(status: number, data: unknown) {
  return new AxiosError('Request failed', 'ERR_BAD_RESPONSE', undefined, undefined, {
    status,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
    data,
  })
}

describe('a send that threw', () => {
  it('was refused when the app answered no with a 4xx: nothing was sent', () => {
    for (const status of [400, 401, 403, 404, 409, 422, 429]) {
      expect(thrownOutcome(answered(status, { status: 'error', message: 'No' }))).toBe('refused')
    }
  })

  it('reads the rate limit on an exit or cancel as a refusal, with its sentence (verify N4)', () => {
    // What the orders routes answer when the limit stops a send: the app's JSON under 429.
    const limited = answered(429, {
      status: 'error',
      message: 'Too many tries. Wait a moment, then try again.',
    })
    expect(thrownOutcome(limited)).toBe('refused')
    expect(refusalReason(limited)).toBe('Too many tries. Wait a moment, then try again.')
  })

  it('never reads a 4xx that is not the app’s own answer as a refusal (review M2)', () => {
    // A web server whose error page is missing answers 404 for the app's "bad gateway" while
    // the app restarts: the exit may have gone, and a refusal would release its hold.
    const notFound = '<html><head><title>404 Not Found</title></head><body>nginx</body></html>'
    expect(thrownOutcome(answered(404, notFound))).toBe('unanswered')
    // Any status, any body that is not the app's JSON with its status word.
    const bodies = [notFound, '', undefined, null, 'Not Found', [], { detail: 'Not Found' }, 404]
    for (const status of [404, 405, 408, 409, 413, 422, 429, 499]) {
      for (const body of bodies) {
        expect(thrownOutcome(answered(status, body)), `${status} ${String(body)}`).toBe(
          'unanswered'
        )
      }
    }
    // A gate before the order view (the security token page, the login check, the web server
    // refusing the request) answers 400, 401 or 403 with a page: nothing was sent, a refusal.
    const tokenPage =
      '<!doctype html><title>400 Bad Request</title><p>The CSRF token is missing.</p>'
    for (const status of [400, 401, 403]) {
      for (const body of [tokenPage, '', undefined, null, 'Forbidden']) {
        expect(thrownOutcome(answered(status, body)), `${status} ${String(body)}`).toBe('refused')
      }
    }
    // The app's own 404 (an order or a position it does not have) is still its refusal.
    expect(thrownOutcome(answered(404, { status: 'error', message: 'No open position' }))).toBe(
      'refused'
    )
  })

  it('is not confirmed on any 5xx, the app’s own JSON too: it may have reached the broker', () => {
    // A read timeout after Upstox took the order is the app's JSON 500; a broker answer
    // naming no order is its 502.
    for (const status of [500, 502, 503, 504]) {
      expect(thrownOutcome(answered(status, { status: 'error', message: 'timed out' }))).toBe(
        'unconfirmed'
      )
    }
  })

  it('is not confirmed when the app marks it so, whatever the code', () => {
    const someSent = { status: 'error', message: '1 of 2 not squared off', not_confirmed: true }
    expect(thrownOutcome(answered(429, someSent))).toBe('unconfirmed')
    expect(notConfirmed(someSent)).toBe(true)
    expect(notConfirmed({ status: 'error', not_confirmed: 'yes' })).toBe(false)
    expect(notConfirmed({ status: 'error' })).toBe(false)
  })

  it('was refused when it never left: the security token step before it failed', () => {
    expect(thrownOutcome(new Error('Failed to fetch CSRF token.'))).toBe('refused')
  })

  it('has no answer when none of the app’s own came back: the server may still be at it', () => {
    expect(thrownOutcome(new AxiosError('Network Error', AxiosError.ERR_NETWORK))).toBe(
      'unanswered'
    )
    expect(thrownOutcome(new AxiosError('timeout', AxiosError.ECONNABORTED))).toBe('unanswered')
    // A page from something in between (nginx gave up, or the app was restarting).
    for (const status of [500, 502, 503, 504]) {
      expect(thrownOutcome(answered(status, '<h1>Gateway Time-out</h1>'))).toBe('unanswered')
    }
    // The app's own 5xx: its view ended, and the order may have gone.
    for (const status of [502, 503, 504]) {
      expect(thrownOutcome(answered(status, { status: 'error', message: 'x' }))).toBe('unconfirmed')
    }
  })
})

describe('an answer', () => {
  it('is the app’s own only as a JSON object with its status word', () => {
    expect(appAnswered({ status: 'error', message: 'No' })).toBe(true)
    expect(appAnswered({ message: 'No' })).toBe(false)
    expect(appAnswered('<html></html>')).toBe(false)
    expect(appAnswered(null)).toBe(false)
  })

  it('gives the app’s reason for a refusal, when it gave one', () => {
    expect(refusalReason(answered(400, { status: 'error', message: '  Market is closed ' }))).toBe(
      'Market is closed'
    )
    expect(refusalReason(answered(400, { status: 'error', message: '' }))).toBeNull()
    expect(refusalReason(answered(400, '<p>page</p>'))).toBeNull()
    expect(refusalReason(new Error('x'))).toBeNull()
  })

  it('when not confirmed, never tells the trader the order failed, nor why it broke', () => {
    for (const text of Object.values(NOT_CONFIRMED)) {
      expect(text).toMatch(/not confirmed: (it|some \w+) may have gone through/)
      expect(text).not.toMatch(/fail|answer|timed out|error/i)
    }
  })
})

describe('Upstox’s words without its code (B1)', () => {
  it('drops each code as the server does, and keeps the words', () => {
    expect(withoutCode('UDAPI1150: GTT order is not in a modifiable state')).toBe(
      'GTT order is not in a modifiable state'
    )
    expect(withoutCode('UDAPI1141: Entry rule needed; UDAPI1137 : Two or three rules')).toBe(
      'Entry rule needed; Two or three rules'
    )
    expect(withoutCode('RMS:Margin Exceeds')).toBe('RMS:Margin Exceeds')
    expect(withoutCode('UDAPI1150: ')).toBe('')
    expect(withoutCode(undefined)).toBe('')
  })
})

/**
 * v0.25.0 (livecancel): Cancel all held every order the page counted as working, and marked them
 * all "Cancel sent", whatever its answer said. Upstox's own Cancel all leaves an after-market
 * order (and ten more of the statuses the book shows as open) without a cancel, so those read as
 * cancelled while they still worked. Each order the answer names now settles by its own outcome,
 * and one it does not name keeps its state.
 */
describe('what a Cancel all’s answer says of each order (v0.25.0)', () => {
  it('holds the ones cancelled, and lets go the refused and the ones it did not name', () => {
    const answer = {
      status: 'success',
      canceled_orders: ['A1', 2],
      failed_cancellations: [],
      skipped_orders: ['A3'],
    }
    expect(cancelAllEach(answer)).toEqual({ A1: { outcome: 'sent' }, '2': { outcome: 'sent' } })
    expect(cancelAllSettled('sent', answer)).toEqual({
      outcome: 'refused',
      each: { A1: { outcome: 'sent' }, '2': { outcome: 'sent' } },
    })
  })

  it('says which may have gone when the answer is not confirmed', () => {
    const exact = {
      status: 'error',
      not_confirmed: true,
      canceled_orders: ['A1'],
      failed_cancellations: ['A2', 'A3'],
      not_confirmed_cancellations: ['A3'],
    }
    expect(cancelAllEach(exact)).toEqual({
      A1: { outcome: 'sent' },
      A2: { outcome: 'refused' },
      A3: { outcome: 'unconfirmed' },
    })
    // An answer marked not confirmed that does not say which: every refused one may have gone.
    const { not_confirmed_cancellations: _which, ...vague } = exact
    expect(cancelAllEach(vague)).toEqual({
      A1: { outcome: 'sent' },
      A2: { outcome: 'unconfirmed' },
      A3: { outcome: 'unconfirmed' },
    })
  })

  it('reads the sandbox’s refused orders, which carry their reason', () => {
    expect(
      cancelAllEach({
        canceled_orders: ['S1'],
        failed_cancellations: [{ orderid: 'S2', message: 'This order was already cancelled.' }],
      })
    ).toEqual({ S1: { outcome: 'sent' }, S2: { outcome: 'refused' } })
  })

  it('settles as before when the answer names no orders', () => {
    expect(cancelAllEach({ status: 'success', message: 'Done' })).toBeNull()
    expect(cancelAllSettled('sent', { status: 'success', message: 'Done' })).toBe('sent')
    expect(cancelAllSettled('unconfirmed', { status: 'error', not_confirmed: true })).toBe(
      'unconfirmed'
    )
    expect(cancelAllSettled('unanswered', undefined)).toBe('unanswered')
    expect(cancelAllEach('<html>Bad gateway</html>')).toBeNull()
  })
})
