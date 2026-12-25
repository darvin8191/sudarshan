/**
 * Whether the alert links are fenced (M12.2), read from what a stranger would be told: nginx's own
 * "not found" (the lines are in), or any answer of the app's (they are not). Nothing else is
 * guessed.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FENCE_LOOK, FENCE_WORDS, fenceState } from './fence'

const NGINX =
  '<html>\r\n<head><title>404 Not Found</title></head>\r\n<body>\r\n<center><h1>404 Not Found</h1></center>\r\n<hr><center>nginx/1.24.0 (Ubuntu)</center>\r\n</body>\r\n</html>'
const answers = (status: number, body: string) =>
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(body, { status }))
  )

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('the look at the alert links', () => {
  it('reads nginx’s own page as fenced', async () => {
    answers(404, NGINX)
    expect(await fenceState()).toBe('up')
  })

  it('reads any answer of the app as not fenced', async () => {
    answers(405, '<!doctype html><title>405 Method Not Allowed</title>')
    expect(await fenceState()).toBe('open')
    answers(404, '{"message":"Not found","status":"error"}')
    expect(await fenceState()).toBe('open')
  })

  it('claims nothing it cannot tell', async () => {
    answers(502, '<center>nginx</center>') // the app is restarting
    expect(await fenceState()).toBe('unknown')
    answers(404, '<h1>Not here</h1>') // somebody else's page
    expect(await fenceState()).toBe('unknown')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('failed')))
    expect(await fenceState()).toBe('unknown')
  })

  it('gives up after eight seconds', async () => {
    vi.useFakeTimers()
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise((_resolve, reject) =>
            init.signal?.addEventListener('abort', () => reject(new Error('stopped')))
          )
      )
    )
    const look = fenceState()
    await vi.advanceTimersByTimeAsync(8_000)
    expect(await look).toBe('unknown')
  })

  it('asks as a stranger does: no sign-in, no strategy’s link, a read', async () => {
    answers(404, NGINX)
    await fenceState()
    expect(FENCE_LOOK).toBe('/sudarshan/tv/check')
    const [url, init] = vi.mocked(fetch).mock.calls[0]
    expect(url).toBe(FENCE_LOOK)
    expect(init).toMatchObject({ credentials: 'omit', cache: 'no-store' })
    expect(init?.method).toBeUndefined()
  })

  it('says what to do in words', () => {
    expect(FENCE_WORDS.up.ok).toBe(true)
    expect(FENCE_WORDS.open.ok).toBe(false)
    expect(FENCE_WORDS.open.sentence).toMatch(/Install the nginx lines on the server first/)
    expect(FENCE_WORDS.unknown.ok).toBe(false)
  })
})
