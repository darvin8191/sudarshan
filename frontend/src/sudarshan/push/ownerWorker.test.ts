/**
 * The owner's notification worker (public/owner-sw.js), run as the browser runs it: its source is
 * evaluated against a fake worker scope. What a push shows, a late one saying when it happened;
 * a tap moving the window that is open, never a second one and never the family's; and a changed
 * address told to the server unless the owner took this phone out.
 */
import { webcrypto } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ADDRESS, NOW, recorded } from '@/test/fakePhone'

const SOURCE = readFileSync(join(process.cwd(), 'public', 'owner-sw.js'), 'utf8')
const ORIGIN = 'https://sudarshan.example'
const MARK = recorded('added').data.phones[0].mark

interface Shown {
  title: string
  options: Record<string, unknown> & { data: { url: string } }
}

function boot(open: Array<{ url: string; focus?: () => Promise<unknown> }> = []) {
  const handlers = new Map<string, (event: Record<string, unknown>) => void>()
  const shown: Shown[] = []
  const windows = open.map((each) => {
    const client = { url: `${ORIGIN}${each.url}`, postMessage: vi.fn(), focus: vi.fn() }
    client.focus.mockImplementation(each.focus ?? (async () => client))
    return client
  })
  const openWindow = vi.fn(async () => null)
  const matchAll = vi.fn(async () => windows)
  const subscribe = vi.fn(async () => ({
    toJSON: () => ({ endpoint: ADDRESS(2), keys: { p256dh: 'P', auth: 'A' } }),
  }))
  const fetched = vi.fn()
  const self = {
    location: { origin: ORIGIN },
    addEventListener: (type: string, handler: (event: Record<string, unknown>) => void) =>
      handlers.set(type, handler),
    skipWaiting: vi.fn(async () => undefined),
    clients: { matchAll, openWindow },
    registration: {
      showNotification: async (title: string, options: Shown['options']) => {
        shown.push({ title, options })
      },
      pushManager: { subscribe },
    },
  }
  new Function('self', 'fetch', 'crypto', SOURCE)(self, fetched, webcrypto)
  /** Dispatch, and wait for what the event was told to wait for. */
  const send = async (type: string, event: Record<string, unknown> = {}) => {
    const waits: unknown[] = []
    handlers.get(type)?.({ ...event, waitUntil: (work: unknown) => waits.push(work) })
    await Promise.all(waits)
  }
  const push = (payload: unknown) => send('push', { data: { json: () => payload } })
  const tap = (url: unknown) => {
    const close = vi.fn()
    return send('notificationclick', { notification: { close, data: { url } } }).then(() => close)
  }
  return { handlers, shown, windows, openWindow, matchAll, subscribe, fetched, send, push, tap }
}

const PAYLOAD = {
  v: 1,
  kind: 'orders',
  title: 'Order filled · सुदर्शन · SUDARSHAN',
  body: 'Tap to see it in SUDARSHAN.',
  url: '/orderbook?row=251117000000001',
  tag: 'a1b2c3',
  at: NOW,
  renotify: true,
}

beforeEach(() => {
  vi.useFakeTimers({ now: NOW + 3_000, toFake: ['Date'] })
})
afterEach(() => vi.useRealTimers())

describe('a push', () => {
  it('shows its title and line, and replaces the one before about the same thing', async () => {
    const world = boot()
    await world.push(PAYLOAD)
    expect(world.shown).toEqual([
      {
        title: PAYLOAD.title,
        options: expect.objectContaining({
          body: PAYLOAD.body,
          tag: 'a1b2c3',
          renotify: true,
          timestamp: NOW,
          icon: '/images/android-chrome-192x192.png',
          badge: '/images/badge-96.png',
          data: { url: PAYLOAD.url },
        }),
      },
    ])
    expect(world.matchAll).not.toHaveBeenCalled()
  })

  it('says when it happened if it comes late, never as if it were new', async () => {
    const world = boot()
    vi.setSystemTime(NOW + 4 * 60_000)
    await world.push(PAYLOAD)
    expect(world.shown[0].options.body).toBe('Tap to see it in SUDARSHAN. (at 10:15)')
  })

  it('shows something for a push it cannot read: Chrome wants one for each', async () => {
    const world = boot()
    await world.send('push', { data: null })
    await world.send('push', {
      data: {
        json: () => {
          throw new Error('not JSON')
        },
      },
    })
    expect(world.shown.map((each) => each.title)).toEqual(Array(2).fill('सुदर्शन · SUDARSHAN'))
    expect(world.shown[0].options).toMatchObject({ renotify: false, data: { url: '/dashboard' } })
  })

  it('tells the open page that a test arrived, and nothing about other messages', async () => {
    const world = boot([{ url: '/phone-notifications' }])
    await world.push(PAYLOAD)
    expect(world.windows[0].postMessage).not.toHaveBeenCalled()
    await world.push({ ...PAYLOAD, kind: 'test', tag: 'test' })
    expect(world.windows[0].postMessage).toHaveBeenCalledWith({
      type: 'sd-phone-test',
      at: NOW + 3_000,
    })
  })

  it('never carries a page of the family view or of another site', async () => {
    const world = boot()
    for (const url of ['/family/positions', '/family', 'https://x.example/a', '//x.example', 7]) {
      await world.push({ ...PAYLOAD, url })
    }
    expect(new Set(world.shown.map((each) => each.options.data.url))).toEqual(
      new Set(['/dashboard'])
    )
  })
})

describe('an address that names a confirmation', () => {
  /** However `act` is written, it is `act` once the app reads the address: it never gets there. */
  const WRITTEN = [
    ['/positions?act=exitall', '/positions'],
    ['/positions?%61ct=exitall', '/positions'],
    ['/positions?row=7&%41CT=exit', '/positions?row=7'],
    ['/orderbook?a%63t=cancelall&row=7', '/orderbook?row=7'],
    ['/positions?+act=exitall', '/positions'],
    ['/positions?act', '/positions'],
    ['/orderbook?row=251117000000001', '/orderbook?row=251117000000001'],
    ['/market-alerts?tab=history&fact=1', '/market-alerts?tab=history&fact=1'],
  ] as const

  it('is shown without it', async () => {
    const world = boot()
    for (const [url] of WRITTEN) await world.push({ ...PAYLOAD, url })
    expect(world.shown.map((each) => each.options.data.url)).toEqual(WRITTEN.map((each) => each[1]))
  })

  it('is opened without it, even from a notification that was shown with it', async () => {
    for (const [url, opens] of WRITTEN) {
      const world = boot()
      await world.tap(url)
      expect(world.openWindow).toHaveBeenCalledWith(opens)
    }
  })
})

describe('a tap', () => {
  it('moves the window that is open: focused first, then told where to go', async () => {
    const world = boot([{ url: '/family/' }, { url: '/trading' }, { url: '/dashboard' }])
    const close = await world.tap('/market-alerts?alert=7')
    const [family, first, other] = world.windows
    expect(close).toHaveBeenCalled()
    expect(first.focus).toHaveBeenCalledOnce()
    expect(first.postMessage).toHaveBeenCalledWith({
      type: 'sd-phone-open',
      url: '/market-alerts?alert=7',
    })
    expect(first.focus.mock.invocationCallOrder[0]).toBeLessThan(
      first.postMessage.mock.invocationCallOrder[0]
    )
    for (const untouched of [family, other]) {
      expect(untouched.focus).not.toHaveBeenCalled()
      expect(untouched.postMessage).not.toHaveBeenCalled()
    }
    expect(world.openWindow).not.toHaveBeenCalled()
    expect(world.matchAll).toHaveBeenCalledWith({ type: 'window', includeUncontrolled: true })
  })

  it('opens the app when only the family view, or nothing, is open', async () => {
    for (const open of [[], [{ url: '/family/positions' }]]) {
      const world = boot(open)
      await world.tap('/reports?report=41')
      expect(world.openWindow).toHaveBeenCalledExactlyOnceWith('/reports?report=41')
    }
  })

  it('opens the app when the window cannot be brought forward', async () => {
    const refused = async () => {
      throw new Error('not allowed')
    }
    const world = boot([{ url: '/dashboard', focus: refused }])
    await world.tap('/screener?screen=4')
    expect(world.openWindow).toHaveBeenCalledExactlyOnceWith('/screener?screen=4')
  })
})

describe('an address the browser changed', () => {
  const json = (body: unknown) => ({ json: async () => body })
  const change = {
    oldSubscription: { endpoint: ADDRESS(1), options: { applicationServerKey: 'KEY' } },
  }

  it('is told to the server, with the session of the app and its page protection', async () => {
    const world = boot()
    world.fetched
      .mockResolvedValueOnce(json(recorded('added')))
      .mockResolvedValueOnce(json({ csrf_token: 'token' }))
      .mockResolvedValueOnce(json(recorded('added')))
    await world.send('pushsubscriptionchange', change)
    expect(world.subscribe).toHaveBeenCalledWith({
      userVisibleOnly: true,
      applicationServerKey: 'KEY',
    })
    const [url, how] = world.fetched.mock.calls[2]
    expect(url).toBe('/sudarshan/push/api/devices')
    expect(how).toMatchObject({ method: 'POST', credentials: 'same-origin' })
    expect(how.headers['X-CSRFToken']).toBe('token')
    expect(JSON.parse(how.body)).toEqual({
      endpoint: ADDRESS(2),
      keys: { p256dh: 'P', auth: 'A' },
      key: recorded('added').data.key,
      label: 'Pixel 9 · Chrome',
      replaces: MARK,
    })
  })

  it('is left alone for a phone the owner took out, and signed out it waits for the app', async () => {
    const world = boot()
    const removed = { ...recorded('empty'), data: { ...recorded('empty').data, removed: [MARK] } }
    world.fetched.mockResolvedValueOnce(json(removed))
    await world.send('pushsubscriptionchange', change)
    world.fetched.mockResolvedValueOnce(json(recorded('unauthorized')))
    await world.send('pushsubscriptionchange', change)
    await world.send('pushsubscriptionchange', { oldSubscription: null })
    expect(world.subscribe).not.toHaveBeenCalled()
    expect(world.fetched).toHaveBeenCalledTimes(2)
  })
})

describe('what it is', () => {
  it('has no fetch handler and keeps no cache: it stands in front of no screen', () => {
    const world = boot()
    expect([...world.handlers.keys()].sort()).toEqual([
      'install',
      'notificationclick',
      'push',
      'pushsubscriptionchange',
    ])
    expect(SOURCE).not.toMatch(/caches\./)
  })

  it('is not the family worker, which knows nothing of the owner', () => {
    const theirs = readFileSync(join(process.cwd(), 'public', 'sw.js'), 'utf8')
    expect(SOURCE).not.toContain('/family/api')
    expect(theirs).not.toMatch(/sd-phone|\/sudarshan\/push|phone-notifications/)
  })
})
