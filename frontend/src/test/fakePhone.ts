// Test helper (M10.6, D13): a browser with a push manager of its own, for the page's tests. Nothing
// real is asked: the addresses are invented, and are the ones bridge.answers.json was recorded with,
// so a mark worked out here is the mark the real service gave.
import { webcrypto } from 'node:crypto'
import { vi } from 'vitest'
import recording from '@/sudarshan/push/bridge.answers.json'
import { keyBytes } from '@/sudarshan/push/phone'

export const ADDRESS = (n: number) => `https://fcm.googleapis.com/fcm/send/SYNTH-${n}`
export const NOW = recording.now_ms

type Answers = typeof recording.answers
/** One recorded answer of the bridge, as `webClient` gives it. */
export const recorded = (name: keyof Answers) => recording.answers[name].answer

export class FakeSubscription {
  readonly options: { applicationServerKey: ArrayBuffer }
  readonly unsubscribe: () => Promise<boolean>
  constructor(
    readonly endpoint: string,
    key: Uint8Array,
    manager: FakePhone
  ) {
    this.options = { applicationServerKey: new Uint8Array(key).buffer }
    this.unsubscribe = vi.fn(async () => {
      if (manager.held === this) manager.held = null
      return true
    })
  }
  toJSON() {
    return { endpoint: this.endpoint, keys: { p256dh: 'P256DH', auth: 'AUTH' } }
  }
}

export interface FakeOptions {
  permission?: NotificationPermission
  /** What Chrome's question ends with. */
  answer?: NotificationPermission
  /** The number of the address this browser holds already, subscribed for `heldKey`. */
  held?: number
  heldKey?: string
  /** `subscribe` fails: the phone cannot reach its notification service. */
  unreachable?: boolean
}

/** What a browser gives a page for notifications; installed on the globals until `remove`. */
export class FakePhone {
  held: FakeSubscription | null = null
  readonly registered: Array<{ url: string; scope?: string }> = []
  readonly asked = vi.fn()
  readonly subscribed = vi.fn()
  private listeners = new Set<(event: MessageEvent) => void>()
  private next: number
  private readonly before = new Map<string, PropertyDescriptor | undefined>()

  constructor(options: FakeOptions = {}) {
    const key = options.heldKey ?? recorded('empty').data.key
    this.next = options.held ? options.held + 1 : 1
    if (options.held) this.held = new FakeSubscription(ADDRESS(options.held), keyBytes(key), this)
    const registration = {
      scope: `${window.location.origin}/phone-notifications/`,
      active: { state: 'activated' },
      pushManager: {
        getSubscription: async () => this.held,
        subscribe: async (wanted: { applicationServerKey: Uint8Array }) => {
          this.subscribed(wanted)
          if (options.unreachable) throw new DOMException('push service error', 'AbortError')
          this.held = new FakeSubscription(ADDRESS(this.next), wanted.applicationServerKey, this)
          this.next += 1
          return this.held
        },
      },
    }
    this.put(navigator, 'serviceWorker', {
      register: async (url: string, how?: { scope?: string }) => {
        this.registered.push({ url, scope: how?.scope })
        return registration
      },
      getRegistration: async () =>
        this.held || this.registered.length > 0 ? registration : undefined,
      addEventListener: (_type: string, listener: (event: MessageEvent) => void) =>
        this.listeners.add(listener),
      removeEventListener: (_type: string, listener: (event: MessageEvent) => void) =>
        this.listeners.delete(listener),
    })
    this.put(window, 'PushManager', class {})
    const notification = {
      permission: options.permission ?? 'default',
      requestPermission: async () => {
        this.asked()
        notification.permission = options.answer ?? 'granted'
        return notification.permission
      },
    }
    this.put(globalThis, 'Notification', notification)
    if (window !== (globalThis as unknown as Window)) this.put(window, 'Notification', notification)
    if (!globalThis.crypto?.subtle) this.put(globalThis, 'crypto', webcrypto)
  }

  /** The owner changed the permission in Chrome's or Android's settings. */
  set permission(value: NotificationPermission) {
    ;(Notification as unknown as { permission: string }).permission = value
  }

  /** What the worker tells the open windows. */
  say(data: unknown) {
    for (const listener of [...this.listeners]) listener({ data } as MessageEvent)
  }

  get listening() {
    return this.listeners.size
  }

  private put(on: object, name: string, value: unknown) {
    const id = `${on === navigator ? 'navigator' : on === window ? 'window' : 'global'}.${name}`
    this.before.set(id, Object.getOwnPropertyDescriptor(on, name))
    Object.defineProperty(on, name, { value, configurable: true, writable: true })
  }

  remove() {
    for (const [id, descriptor] of this.before) {
      const [where, name] = id.split('.')
      const on = where === 'navigator' ? navigator : where === 'window' ? window : globalThis
      if (descriptor) Object.defineProperty(on, name, descriptor)
      else Reflect.deleteProperty(on, name)
    }
  }
}
