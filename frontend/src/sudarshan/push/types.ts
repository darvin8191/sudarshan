// SUDARSHAN M10.6 (D13): what the Phone notifications page and OpenAlgo's bridge say to each other
// (sudarshan/push/owner/contract.py). The answers themselves are recorded in bridge.answers.json,
// and sudarshan/tests/test_push_page_registrations.py holds the addresses here to the contract's.

export const API_PREFIX = '/sudarshan/push/api'
export const PAGE = '/phone-notifications'
export const WORKER_URL = '/owner-sw.js'
/** An address no page has, so the worker stands in front of no screen. */
export const WORKER_SCOPE = '/phone-notifications/'

/** One kind of message and its switch. */
export interface KindState {
  kind: string
  label: string
  what: string
  /** Its messages can hold the owner's quantity, price or P&L. */
  money: boolean
  on: boolean
  last_sent_ms: number | null
}

/** One phone or computer in the list. `mark` names it; its address never leaves the server. */
export interface PhoneRow {
  mark: string
  label: string
  added_ms: number
  seen_ms: number
  last_ok_ms: number | null
  /** Why its messages do not arrive, in words, or null. */
  words: string | null
}

export interface Snapshot {
  /** The service's public key: a subscription is made for it. */
  key: string
  kinds: KindState[]
  hide: boolean
  version: number
  phones: PhoneRow[]
  /** The marks of phones the owner took out of the list: such a phone does not put itself back. */
  removed: string[]
  server_ms: number
}

export interface TestAnswer {
  sent: boolean
  at_ms: number
  words: string
  /** The subscription had ended: this phone is out of the list. */
  gone: boolean
}

/** What this browser posts about its own subscription. */
export interface DeviceArgs {
  endpoint: string
  keys: { p256dh: string; auth: string }
  key: string
  label: string
  replaces?: string
}

export interface PushOps {
  state: { args: undefined; data: Snapshot }
  settings_set: {
    args: { version: number; kinds?: Record<string, boolean>; hide?: boolean }
    data: Snapshot
  }
  device_put: { args: DeviceArgs; data: Snapshot }
  device_remove: { args: { mark: string }; data: Snapshot }
  test: { args: { mark: string }; data: TestAnswer }
}
export type OpName = keyof PushOps

/** The op's data, or that phone notifications are off on the server, with why. */
export type Answer<T> = { enabled: true; data: T } | { enabled: false; message: string }
