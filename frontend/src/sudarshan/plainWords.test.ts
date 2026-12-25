import { AxiosError } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient, webClient } from '@/api/client'
import { refusalReason, thrownOutcome } from '@/sudarshan/books/sendOutcome'
import { answer } from '@/test/axiosAnswer'
import vectors from '../../../sudarshan/books/tests/unanswered_vectors.json'
import {
  andNext,
  LOGGED_OUT,
  MAY_BE_DONE,
  NO_ANSWER,
  NOT_ACCEPTED,
  NOT_ANSWERING,
  NOT_DONE,
  NOT_READ,
  plainWords,
  REFUSED,
  STRATEGY_NOT_READ,
  TOO_MANY,
} from './plainWords'

/** What only a developer reads something into. "API Key" is the menu's own name for a page. */
const DEVELOPER =
  /backend|\blogs\b|(?:error|server) log|status code|\bHTTP|\bAPI\b(?! Key in the menu)|endpoint|JSON|CSRF|\btoken|apikey|source=|webhook|orderbook|tradebook|\baudit|<[a-z!/]|\b[45]\d\d\b|[{}[\]]/i

/** nginx's own page, as the phone gets it while OpenAlgo restarts. */
const NGINX =
  '<html>\r\n<head><title>502 Bad Gateway</title></head>\r\n<body>\r\n<center><h1>502 Bad Gateway</h1></center>\r\n<hr><center>nginx/1.24.0 (Ubuntu)</center>\r\n</body>\r\n</html>'

describe("OpenAlgo's sentences in a trader's words (M1.11)", () => {
  it.each([
    // The first is pinned to the server's own constant by test_books_unanswered_place.py.
    [
      vectors.unanswered_message,
      'The connection to Upstox dropped after the order was sent, so it may have been placed. Look at Orders before you place it again.',
    ],
    [
      'This order is already being sent to your broker. Check the order book before approving it again.',
      'This order is already being sent to Upstox. Look at Orders before you approve it again.',
    ],
    [
      'Failed to load strategies. Check the backend logs.',
      'Your strategies could not be read just now. This page reads them again by itself every half minute.',
    ],
    [
      'Broker orderbook was not requested because no strategy run is available. Showing recorded strategy audit data, which is not broker confirmation.',
      "This strategy has not run yet, so it has no orders at Upstox. What is below is the strategy's own record.",
    ],
    [
      'Broker tradebook was not requested because no strategy run is available. Showing recorded strategy audit data, which is not broker confirmation.',
      "This strategy has not run yet, so it has no trades at Upstox. What is below is the strategy's own record.",
    ],
    [
      'Broker unavailable: showing recorded strategy audit, which may lag.',
      "Upstox's own list could not be read just now. What is below is the strategy's own record. It may be behind: reload the page in a moment to read Upstox again.",
    ],
    [
      'The sector map could not be built. Details are in the error log.',
      'The sector map could not be built just now. Try again in a minute.',
    ],
    [
      "No broker session for source='api'. Log in to your broker, or use source='db' to backtest from local history.",
      'There is no Upstox login now, so prices cannot be read from Upstox. Log in to Upstox, or choose Historify under Data source.',
    ],
    [
      'API key not found. Generate one at /apikey',
      'OpenAlgo has no key of its own yet. Open API Key in the menu and make one.',
    ],
    ['Rate limit exceeded. Please slow down your requests.', TOO_MANY],
    ['Internal server error', NOT_DONE],
    ['Failed to fetch', NO_ANSWER],
    [
      'Failed to fetch expiry dates',
      'Expiry dates could not be read just now. Try again in a moment.',
    ],
    ['Failed to fetch GEX data', 'GEX data could not be read just now. Try again in a moment.'],
    [
      'Failed to load vol surface',
      'Vol surface could not be read just now. Try again in a moment.',
    ],
    [
      'Failed to calculate Max Pain',
      'Max Pain could not be worked out just now. Try again in a moment.',
    ],
    ['HTTP error! status: 502', NOT_ANSWERING],
    ['HTTP error! status: 404', NOT_READ],
  ])('%s', (said, shown) => {
    expect(plainWords(said)).toBe(shown)
    expect(plainWords(said)).not.toMatch(DEVELOPER)
  })

  it.each([
    'A strategy named "Iron condor" already exists',
    'Stop the strategy before editing it',
    // An order's failure is worded by the order screens, never as something to simply repeat.
    'Failed to cancel order',
    'Failed to close position',
    'Failed to create strategy',
    // A page file that did not come is the app's own reload, and its reader looks for this text.
    'Failed to fetch dynamically imported module: https://example.test/assets/Chart.js',
    'Cancel sent. The order shows as cancelled once Orders has it.',
    '',
  ])('leaves every other sentence as it came: %s', (said) => {
    expect(plainWords(said)).toBe(said)
  })

  it('writes nothing of its own that speaks to a developer', () => {
    for (const words of [
      LOGGED_OUT,
      MAY_BE_DONE,
      NO_ANSWER,
      NOT_ACCEPTED,
      NOT_ANSWERING,
      NOT_DONE,
      NOT_READ,
      REFUSED,
      STRATEGY_NOT_READ,
      TOO_MANY,
    ])
      expect(words).not.toMatch(DEVELOPER)
  })
})

describe('a failed request, through the real clients', () => {
  const adapters = { web: webClient.defaults.adapter, api: apiClient.defaults.adapter }

  beforeEach(() => {
    // webClient asks for the page's token before every change.
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ csrf_token: 'test' })))
    )
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    webClient.defaults.adapter = adapters.web
    apiClient.defaults.adapter = adapters.api
  })

  const serve = (status: number, data: unknown) => {
    webClient.defaults.adapter = answer(status, data)
    apiClient.defaults.adapter = answer(status, data)
  }
  const noAnswer = (text: string, code: string) => {
    const lost: typeof webClient.defaults.adapter = async (config) => {
      throw new AxiosError(text, code, config)
    }
    webClient.defaults.adapter = lost
    apiClient.defaults.adapter = lost
  }
  const failure = async (request: Promise<unknown>) => {
    const error = await request.then(
      () => null,
      (cause) => cause
    )
    expect(error).toBeInstanceOf(Error)
    return error as AxiosError<{ message?: unknown }>
  }

  const read = () => webClient.get('/arbitrage/api/universe')
  const change = () => webClient.post('/strategy/api/strategies/3/start', { mode: 'sandbox' })
  /** Under /api/v1 a read is a POST as well. */
  const readByPost = () => apiClient.post('/sector-rotation', { apikey: 'k' })
  const order = () => apiClient.post('/basketorder', { apikey: 'k' })

  it("never shows the web server's page or a status code", async () => {
    for (const [status, data] of [
      [502, NGINX],
      [504, ''],
      [500, '500 Internal Server Error: something broke'],
      [500, { status: 'error', message: 'Internal server error' }],
      [404, { error: '' }],
      [400, '400 Bad Request: The browser sent a request that this server could not understand.'],
      [400, NGINX],
    ] as const) {
      serve(status, data)
      for (const ask of [read, change, readByPost, order]) {
        const { message } = await failure(ask())
        expect(message, `${status} ${String(data).slice(0, 30)}`).not.toMatch(DEVELOPER)
        expect(message).toMatch(/\.$/)
      }
    }
  })

  it('says of a read what happened and to try again', async () => {
    serve(502, NGINX)
    expect((await failure(read())).message).toBe(NOT_ANSWERING)
    expect((await failure(readByPost())).message).toBe(NOT_ANSWERING)
    // Some tools show the error, some the answer's own message: both say the same.
    serve(500, { status: 'error', message: 'An unexpected error occurred' })
    for (const ask of [read, readByPost]) {
      const error = await failure(ask())
      expect(error.message).toBe(NOT_DONE)
      expect(error.response?.data.message).toBe(NOT_DONE)
    }
    serve(404, '')
    expect((await failure(read())).message).toBe(NOT_READ)
    serve(429, '')
    expect((await failure(read())).message).toBe(TOO_MANY)
    noAnswer('Network Error', AxiosError.ERR_NETWORK)
    expect((await failure(read())).message).toBe(NO_ANSWER)
    noAnswer('timeout of 30000ms exceeded', AxiosError.ECONNABORTED)
    expect((await failure(readByPost())).message).toBe(NO_ANSWER)
  })

  it('never says that a change with no answer was not made', async () => {
    noAnswer('Network Error', AxiosError.ERR_NETWORK)
    expect((await failure(change())).message).toBe(MAY_BE_DONE)
    expect((await failure(order())).message).toBe(MAY_BE_DONE)
    serve(504, NGINX)
    expect((await failure(change())).message).toBe(MAY_BE_DONE)
    expect((await failure(order())).message).toBe(MAY_BE_DONE)
    serve(500, { status: 'error', message: 'Internal server error' })
    for (const ask of [change, order]) {
      const error = await failure(ask())
      expect(error.message).toBe(MAY_BE_DONE)
      expect(error.response?.data.message).toBe(MAY_BE_DONE)
    }
    // A refusal is one: the request was answered, and with a no.
    serve(400, '')
    expect((await failure(change())).message).toBe(REFUSED)
  })

  it("keeps the server's own sentence, for the pages that read the answer too", async () => {
    const said = 'Stop the strategy before editing it'
    serve(409, { status: 'error', message: said })
    for (const ask of [read, change, readByPost, order]) {
      const error = await failure(ask())
      expect(error.message).toBe(said)
      expect(error.response?.data.message).toBe(said)
    }
    serve(403, { status: 'error', message: 'Invalid openalgo apikey' })
    const error = await failure(readByPost())
    expect(error.response?.data.message).toBe(
      'OpenAlgo did not accept the key this page holds. Log out and in again, then try once more.'
    )
  })

  it("says a tool's form errors in one sentence, and leaves an order's to the order screens", async () => {
    const boxes = { holdings: { '0': { symbol: ['Length must be between 1 and 64.'] } } }
    serve(400, { status: 'error', message: boxes })
    const tool = await failure(apiClient.post('/portfolio/backtest', {}))
    expect(tool.message).toBe(NOT_ACCEPTED)
    expect(tool.response?.data.message).toBe(NOT_ACCEPTED)
    const errors = { quantity: ['Not a valid integer.'] }
    serve(400, { status: 'error', message: errors })
    const sent = await failure(order())
    expect(sent.response?.data.message).toEqual(errors)
    expect(sent.message).toBe(REFUSED)
  })

  it('changes nothing the order screens decide by', async () => {
    noAnswer('timeout of 45000ms exceeded', AxiosError.ECONNABORTED)
    expect(thrownOutcome(await failure(order()))).toBe('unanswered')
    serve(502, NGINX)
    expect(thrownOutcome(await failure(order()))).toBe('unanswered')
    serve(500, { status: 'error', message: 'Internal server error' })
    expect(thrownOutcome(await failure(order()))).toBe('unconfirmed')
    serve(400, { status: 'error', message: 'Quantity must be a multiple of the lot size, 65.' })
    const refused = await failure(order())
    expect(thrownOutcome(refused)).toBe('refused')
    expect(refusalReason(refused)).toBe('Quantity must be a multiple of the lot size, 65.')
    serve(400, { status: 'error', message: '' })
    expect(refusalReason(await failure(order()))).toBeNull()
  })

  it('says that nothing was sent when the page could not get ready to send', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    const sent = vi.fn()
    webClient.defaults.adapter = sent
    expect((await failure(change())).message).toBe(
      'This page could not send that, so nothing was done. Check the connection, reload the page and try again.'
    )
    expect(sent).not.toHaveBeenCalled()
  })

  it('leaves a request the page called off as it was', async () => {
    const stop = new AbortController()
    webClient.defaults.adapter = async (config) => {
      stop.abort()
      config.signal?.throwIfAborted?.()
      throw new Error('not called off')
    }
    stop.abort()
    const error = await failure(webClient.get('/x', { signal: stop.signal }))
    expect(error.code).toBe(AxiosError.ERR_CANCELED)
    expect(error.message).toBe('canceled')
  })
})

it('words a failed read the same when upstream added "Please try again" to it', () => {
  expect(plainWords('Failed to load PnL data. Please try again.')).toBe(
    'PnL data could not be read just now. Try again in a moment.'
  )
})

describe('a sentence and what to do next', () => {
  it('has one full stop between the two, whether the sentence brought its own or not', () => {
    expect(andNext('Could not read the skills')).toBe('Could not read the skills. Try again.')
    expect(andNext('The broker returned no bars.', 'Try another interval.')).toBe(
      'The broker returned no bars. Try another interval.'
    )
  })
  it('does not say "try again" twice', () => {
    expect(andNext(NOT_ANSWERING)).toBe(NOT_ANSWERING)
    expect(andNext('Too many at once: try again in a minute')).toBe(
      'Too many at once: try again in a minute.'
    )
  })
})
