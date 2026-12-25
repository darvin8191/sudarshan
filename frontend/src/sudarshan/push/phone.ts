// SUDARSHAN M10.6 (D13): this browser's own side of phone notifications. Nothing here is the
// family's: another worker file and scope, another subscription, another key, another record.
//
//  - `turnOn`: on a tap only. Asks Chrome's permission, subscribes with the service's key, and
//    tells the server; if the server refuses, the subscription is dropped, so "On" is never untrue.
//  - `resync`: when the app is opened on a phone that has them on (AppPhone): one read of the list,
//    and the address posted again when it changed, ended or was made for an older key, and once a
//    day. Chrome does not always say when it replaces one.
//  - `turnOff`: tells the server, then drops the subscription.
//
// The address and its keys go to the server and nowhere else. What stays in this browser is whether
// the owner turned them on here, and which subscription the server was last told of, by its mark.
import { PhoneError, pushCall } from './api'
import { type PhoneRow, type Snapshot, WORKER_SCOPE, WORKER_URL } from './types'

const FLAG = 'sd-phone-notifications'
const LAST = 'sd-phone-notifications-last'
const ACTIVATE_MS = 10_000

export type HereState = 'unsupported' | 'blocked' | 'off' | 'on'
export interface Here {
  state: HereState
  /** This phone's mark in the server's list, while it is on. */
  mark: string | null
}

export const PHONE_WORDS = {
  dismissed:
    'Chrome asked and got no answer, so nothing was turned on. Tap Turn on and choose Allow.',
  noService:
    "Chrome could not reach its notification service. Check this phone's internet connection, then try again.",
  noWorker:
    'Chrome could not start notifications for this app. Close the app, open it again, then try again.',
  unusable: 'Chrome gave this phone an address that cannot be used. Turn it on again.',
} as const

function read(name: string): string | null {
  try {
    return window.localStorage.getItem(name)
  } catch {
    return null
  }
}

function write(name: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(name)
    else window.localStorage.setItem(name, value)
  } catch {
    // Not kept: the page still says how it is, and the owner can turn them on again.
  }
}

const forget = () => {
  write(FLAG, null)
  write(LAST, null)
}

/** Whether the owner turned them on in this browser (what AppPhone asks before anything else). */
export const wantedHere = (): boolean => read(FLAG) === 'on'

export function supported(): boolean {
  return (
    typeof navigator !== 'undefined' &&
    'serviceWorker' in navigator &&
    typeof window !== 'undefined' &&
    'PushManager' in window &&
    'Notification' in window
  )
}

/** The service's key, URL-safe base64, as the bytes `subscribe` wants. */
export function keyBytes(key: string): Uint8Array<ArrayBuffer> {
  const padded = key.replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(padded.padEnd(Math.ceil(key.length / 4) * 4, '='))
  const out = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i)
  return out
}

function madeFor(sub: PushSubscription, key: Uint8Array): boolean {
  const held = sub.options?.applicationServerKey
  if (!held) return false
  const bytes = new Uint8Array(held)
  return bytes.length === key.length && bytes.every((byte, i) => byte === key[i])
}

/** The mark the server's list gives an address: the first 16 hex digits of its SHA-256. */
export async function markOf(endpoint: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint))
  return [...new Uint8Array(digest)]
    .slice(0, 8)
    .map((byte) => byte.toString(16).padStart(2, '0'))
    .join('')
}

/** The worker, running. */
async function worker(): Promise<ServiceWorkerRegistration> {
  const reg = await navigator.serviceWorker.register(WORKER_URL, { scope: WORKER_SCOPE })
  const next = reg.installing ?? reg.waiting ?? reg.active
  if (!next || next.state === 'activated' || reg.active) return reg
  await new Promise<void>((resolve, reject) => {
    const late = setTimeout(() => reject(new Error('the worker did not start')), ACTIVATE_MS)
    next.addEventListener('statechange', () => {
      if (next.state !== 'activated') return
      clearTimeout(late)
      resolve()
    })
  })
  return reg
}

/** The subscription this browser holds for the owner's notifications, without asking for one. */
async function held(): Promise<PushSubscription | null> {
  const reg = await navigator.serviceWorker.getRegistration(WORKER_SCOPE)
  return reg?.scope.endsWith(WORKER_SCOPE) ? await reg.pushManager.getSubscription() : null
}

/** What this phone is called in the list: its model when Chrome tells it, and the browser. */
export async function deviceLabel(): Promise<string> {
  const ua = navigator.userAgent
  const hints = (
    navigator as {
      userAgentData?: { getHighEntropyValues?: (names: string[]) => Promise<{ model?: string }> }
    }
  ).userAgentData
  let model = ''
  try {
    model = (await hints?.getHighEntropyValues?.(['model']))?.model?.trim() ?? ''
  } catch {
    // Chrome may keep it to itself
  }
  const system =
    model ||
    (/Android/.test(ua)
      ? /Mobile/.test(ua)
        ? 'Android phone'
        : 'Android tablet'
      : /iPhone/.test(ua)
        ? 'iPhone'
        : /iPad/.test(ua)
          ? 'iPad'
          : /Windows/.test(ua)
            ? 'Windows computer'
            : /Mac OS/.test(ua)
              ? 'Mac'
              : 'Computer')
  const browser = [
    [/SamsungBrowser/, 'Samsung Internet'],
    [/Edg/, 'Edge'],
    [/Firefox|FxiOS/, 'Firefox'],
    [/Chrome|CriOS/, 'Chrome'],
    [/Safari/, 'Safari'],
  ].find(([pattern]) => (pattern as RegExp).test(ua))?.[1]
  return [system, browser].filter(Boolean).join(' · ').slice(0, 40)
}

const today = (now: number): string =>
  new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date(now))

const lastMark = (): string | null => read(LAST)?.split('|')[0] ?? null

/** How it stands on this phone: the permission, a subscription held, and the server's list. */
export async function hereNow(phones: readonly PhoneRow[]): Promise<Here> {
  if (!supported()) return { state: 'unsupported', mark: null }
  if (Notification.permission === 'denied') return { state: 'blocked', mark: null }
  if (Notification.permission !== 'granted') return { state: 'off', mark: null }
  const sub = await held().catch(() => null)
  const mark = sub ? await markOf(sub.endpoint) : null
  return mark !== null && phones.some((phone) => phone.mark === mark)
    ? { state: 'on', mark }
    : { state: 'off', mark: null }
}

/**
 * Subscribe and tell the server. A subscription held already is used only when the server's list
 * has it and it was made for the key in use: any other has ended, or was made for an older key.
 */
async function tell({ key, phones }: Pick<Snapshot, 'key' | 'phones'>): Promise<Snapshot> {
  const reg = await worker().catch(() => {
    throw new PhoneError('no_worker', PHONE_WORDS.noWorker)
  })
  const wanted = keyBytes(key)
  let sub = await reg.pushManager.getSubscription()
  if (sub) {
    const mark = await markOf(sub.endpoint)
    if (!madeFor(sub, wanted) || !phones.some((phone) => phone.mark === mark)) {
      await sub.unsubscribe()
      sub = null
    }
  }
  const mine =
    sub ??
    (await reg.pushManager
      .subscribe({ userVisibleOnly: true, applicationServerKey: wanted })
      .catch(() => {
        throw new PhoneError('no_service', PHONE_WORDS.noService)
      }))
  const { endpoint, keys } = mine.toJSON()
  const [p256dh, auth] = [keys?.p256dh, keys?.auth]
  try {
    if (!endpoint || !p256dh || !auth) throw new PhoneError('unusable', PHONE_WORDS.unusable)
    const mark = await markOf(endpoint)
    const before = lastMark()
    const answer = await pushCall('device_put', {
      endpoint,
      keys: { p256dh, auth },
      key,
      label: await deviceLabel(),
      ...(before && before !== mark ? { replaces: before } : {}),
    })
    if (!answer.enabled) throw new PhoneError('off', answer.message)
    write(FLAG, 'on')
    write(LAST, `${mark}|${today(Date.now())}`)
    return answer.data
  } catch (cause) {
    if (!sub) await mine.unsubscribe().catch(() => false)
    throw cause
  }
}

/** From a tap: this is what makes Chrome ask. The list as it is afterwards, or why not. */
export async function turnOn(
  list: Pick<Snapshot, 'key' | 'phones'>
): Promise<Snapshot | 'blocked' | 'dismissed'> {
  const asked =
    Notification.permission === 'default'
      ? await Notification.requestPermission()
      : Notification.permission
  if (asked === 'denied') return 'blocked'
  if (asked !== 'granted') return 'dismissed'
  return tell(list)
}

/** Off on this phone: the server first, so a message on its way finds nobody. */
export async function turnOff(mark: string): Promise<Snapshot> {
  const answer = await pushCall('device_remove', { mark })
  forget()
  const sub = await held().catch(() => null)
  await sub?.unsubscribe().catch(() => false)
  if (!answer.enabled) throw new PhoneError('off', answer.message)
  return answer.data
}

/**
 * When the app is opened on a phone that has them on. `none`: the server has it as it is. `told`:
 * it was told again. `removed`: the owner took this phone out of the list on another screen, so it
 * stays out. It never throws: the next opening tries again.
 */
export async function resync(now = Date.now()): Promise<'none' | 'told' | 'removed' | 'failed'> {
  try {
    if (!supported() || Notification.permission !== 'granted' || !wantedHere()) return 'none'
    const sub = await held()
    const answer = await pushCall('state')
    if (!answer.enabled) return 'none'
    const { key, phones, removed } = answer.data
    const before = lastMark()
    if (before !== null && removed.includes(before)) {
      forget()
      await sub?.unsubscribe().catch(() => false)
      return 'removed'
    }
    const mark = sub ? await markOf(sub.endpoint) : null
    const asItIs =
      sub !== null && madeFor(sub, keyBytes(key)) && phones.some((phone) => phone.mark === mark)
    if (asItIs && read(LAST) === `${mark}|${today(now)}`) return 'none'
    await tell(answer.data)
    return 'told'
  } catch {
    return 'failed'
  }
}

/** What the worker tells the app's open windows. Returns how to stop listening. */
export function onWorkerMessage(handler: (data: Record<string, unknown>) => void): () => void {
  const workers = typeof navigator === 'undefined' ? undefined : navigator.serviceWorker
  if (!workers) return () => undefined
  const listen = (event: MessageEvent) => {
    if (event.data && typeof event.data === 'object') handler(event.data)
  }
  workers.addEventListener('message', listen)
  return () => workers.removeEventListener('message', listen)
}
