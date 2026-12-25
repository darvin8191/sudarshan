/**
 * This browser's side of phone notifications (D13): nothing is asked without a tap, "On" is said
 * only once the server has this phone, a phone the owner took out of the list stays out while one
 * whose subscription ended comes back by itself, and nothing of the family's is touched.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const request = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ webClient: { request } }))

import { ADDRESS, FakePhone, recorded } from '@/test/fakePhone'
import {
  deviceLabel,
  hereNow,
  keyBytes,
  markOf,
  resync,
  turnOff,
  turnOn,
  wantedHere,
} from './phone'
import type { Snapshot } from './types'

const EMPTY = recorded('empty').data as Snapshot
const ADDED = recorded('added').data as Snapshot
const MARK = ADDED.phones[0].mark
let phone: FakePhone

/** Answers each request in turn with a recorded answer; the ops asked, in order. */
function server(...names: Parameters<typeof recorded>[0][]) {
  request.mockReset()
  for (const name of names) request.mockResolvedValueOnce({ data: recorded(name) })
}
const asked = () =>
  request.mock.calls.map(([call]) => `${call.method} ${call.url.split('/').pop()}`)
const posted = (n = 0) => request.mock.calls[n][0].data

beforeEach(() => {
  localStorage.clear()
  server()
})
afterEach(() => phone?.remove())

describe('what this phone is', () => {
  it('gives an address the mark the service gives it', async () => {
    phone = new FakePhone()
    expect(await markOf(ADDRESS(1))).toBe(MARK)
  })

  it('is on only when the browser holds a subscription the server has', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    expect(await hereNow(ADDED.phones)).toEqual({ state: 'on', mark: MARK })
    expect(await hereNow([])).toEqual({ state: 'off', mark: null })
    phone.permission = 'denied'
    expect((await hereNow(ADDED.phones)).state).toBe('blocked')
    phone.permission = 'default'
    expect((await hereNow(ADDED.phones)).state).toBe('off')
    expect(phone.asked).not.toHaveBeenCalled()
  })

  it('says so where a browser has no notifications at all', async () => {
    phone = new FakePhone()
    phone.remove()
    expect((await hereNow([])).state).toBe('unsupported')
  })
})

describe('turning it on', () => {
  it('asks Chrome, subscribes with the server key and tells the server', async () => {
    phone = new FakePhone()
    server('added')
    expect(await turnOn(EMPTY)).toEqual(ADDED)
    expect(phone.asked).toHaveBeenCalledOnce()
    expect(phone.registered).toEqual([{ url: '/owner-sw.js', scope: '/phone-notifications/' }])
    const [wanted] = phone.subscribed.mock.calls[0]
    expect(wanted.userVisibleOnly).toBe(true)
    expect([...wanted.applicationServerKey]).toEqual([...keyBytes(EMPTY.key)])
    expect(asked()).toEqual(['post devices'])
    expect(posted()).toMatchObject({
      endpoint: ADDRESS(1),
      keys: { p256dh: 'P256DH', auth: 'AUTH' },
      key: EMPTY.key,
    })
    expect(posted()).not.toHaveProperty('replaces')
    expect(wantedHere()).toBe(true)
  })

  it('does nothing when Chrome is blocked or was given no answer', async () => {
    phone = new FakePhone({ answer: 'denied' })
    expect(await turnOn(EMPTY)).toBe('blocked')
    phone.remove()
    phone = new FakePhone({ answer: 'default' })
    expect(await turnOn(EMPTY)).toBe('dismissed')
    expect(phone.subscribed).not.toHaveBeenCalled()
    expect(request).not.toHaveBeenCalled()
    expect(wantedHere()).toBe(false)
  })

  it('drops the subscription again when the server refuses the phone', async () => {
    phone = new FakePhone({ permission: 'granted' })
    request.mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 400, data: recorded('too_many') },
    })
    await expect(turnOn(EMPTY)).rejects.toThrow('Five phones are in the list already.')
    expect(phone.held).toBeNull()
    expect(wantedHere()).toBe(false)
  })

  it('says it when the phone cannot reach its notification service', async () => {
    phone = new FakePhone({ permission: 'granted', unreachable: true })
    await expect(turnOn(EMPTY)).rejects.toThrow(/could not reach its notification service/)
    expect(request).not.toHaveBeenCalled()
  })

  it('makes a new subscription when the held one has ended or was made for another key', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 }) // held, and not in the list: ended
    server('added')
    await turnOn(EMPTY)
    expect(posted().endpoint).toBe(ADDRESS(2))
    phone.remove()
    phone = new FakePhone({ permission: 'granted', held: 1, heldKey: 'B'.repeat(87) })
    server('added')
    await turnOn(ADDED)
    expect(posted().endpoint).toBe(ADDRESS(2))
  })

  it('names the phone by its model when Chrome tells it, else by its kind', async () => {
    phone = new FakePhone()
    const agent = vi.spyOn(navigator, 'userAgent', 'get')
    agent.mockReturnValue(
      'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/142.0.0.0 Mobile Safari/537.36'
    )
    expect(await deviceLabel()).toBe('Android phone · Chrome')
    Object.defineProperty(navigator, 'userAgentData', {
      value: { getHighEntropyValues: async () => ({ model: 'Pixel 9' }) },
      configurable: true,
    })
    expect(await deviceLabel()).toBe('Pixel 9 · Chrome')
    Reflect.deleteProperty(navigator, 'userAgentData')
    agent.mockRestore()
  })
})

describe('turning it off', () => {
  it('tells the server first, then drops the subscription', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    const sub = phone.held
    request.mockImplementationOnce(async () => {
      expect(sub?.unsubscribe).not.toHaveBeenCalled()
      return { data: recorded('empty') }
    })
    expect(await turnOff(MARK)).toEqual(EMPTY)
    expect(posted()).toEqual({ mark: MARK })
    expect(sub?.unsubscribe).toHaveBeenCalledOnce()
    expect(wantedHere()).toBe(false)
  })
})

describe('when the app is opened', () => {
  const NOON = Date.UTC(2026, 10, 17, 6, 30)
  /** On in this browser since `day`, the server last told of address 1. */
  const since = (day: string) => {
    localStorage.setItem('sd-phone-notifications', 'on')
    localStorage.setItem('sd-phone-notifications-last', `${MARK}|${day}`)
  }

  it('asks nothing where the owner never turned them on', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    expect(await resync(NOON)).toBe('none')
    expect(request).not.toHaveBeenCalled()
  })

  it('reads the list where he did, and posts the address once a day', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    since('2026-11-17')
    server('added')
    expect(await resync(NOON)).toBe('none')
    expect(asked()).toEqual(['get state'])
    since('2026-11-16')
    server('added', 'added')
    expect(await resync(NOON)).toBe('told')
    expect(asked()).toEqual(['get state', 'post devices'])
    expect(posted(1).endpoint).toBe(ADDRESS(1))
  })

  it('takes the new key at once after the server made one', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1, heldKey: 'B'.repeat(87) })
    since('2026-11-17')
    server('empty', 'added')
    expect(await resync(NOON)).toBe('told')
    expect(posted(1)).toMatchObject({ endpoint: ADDRESS(2), key: EMPTY.key, replaces: MARK })
  })

  it('tells the server the new address when the browser lost or changed it', async () => {
    phone = new FakePhone({ permission: 'granted' })
    since('2026-11-17')
    server('added', 'added')
    expect(await resync(NOON)).toBe('told')
    expect(posted(1)).toMatchObject({ endpoint: ADDRESS(1) })
    phone.remove()
    phone = new FakePhone({ permission: 'granted', held: 2 })
    since('2026-11-17')
    server('empty', 'added')
    expect(await resync(NOON)).toBe('told')
    expect(posted(1)).toMatchObject({ endpoint: ADDRESS(3), replaces: MARK })
  })

  it('comes back by itself when the notification service ended its subscription', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    since('2026-11-17')
    server('empty', 'added') // the server forgot it: the service had said it is gone
    expect(await resync(NOON)).toBe('told')
    expect(posted(1).endpoint).toBe(ADDRESS(2))
  })

  it('stays out when the owner took this phone out of the list', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    since('2026-11-16')
    request.mockResolvedValueOnce({
      data: { ...recorded('empty'), data: { ...EMPTY, removed: [MARK] } },
    })
    expect(await resync(NOON)).toBe('removed')
    expect(asked()).toEqual(['get state'])
    expect(phone.held).toBeNull()
    expect(wantedHere()).toBe(false)
  })

  it('never throws, whatever the server does', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    since('2026-11-16')
    request.mockRejectedValueOnce(new Error('offline'))
    expect(await resync(NOON)).toBe('failed')
    server('off')
    expect(await resync(NOON)).toBe('none')
    expect(wantedHere()).toBe(true)
  })
})

it('shares nothing with the family view: no import, no worker, no record in the browser', () => {
  const folder = join(process.cwd(), 'src', 'sudarshan')
  const ours = ['phone.ts', 'api.ts', 'AppPhone.tsx', 'PhoneNotifications.tsx', 'types.ts']
    .map((name) => readFileSync(join(folder, 'push', name), 'utf8'))
    .join('\n')
  const theirs = readFileSync(join(folder, 'pwa', 'push.ts'), 'utf8')
  expect(ours).not.toMatch(/from '@\/sudarshan\/(pwa|family)/)
  expect(theirs).not.toMatch(/sudarshan\/push/)
  expect(ours).not.toContain("'/sw.js'")
  expect(ours).not.toContain('sd-family')
  expect(theirs).not.toContain('sd-phone')
})
