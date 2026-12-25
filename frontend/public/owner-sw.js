/*
 * SUDARSHAN: the worker behind the owner's phone notifications (M10.6, D13).
 *
 * Plain JavaScript, copied to the root of the build and served at /owner-sw.js with no-cache. The
 * Phone notifications page registers it when the owner turns notifications on, with the scope
 * /phone-notifications/, an address no page has: it stands in front of no screen, has no fetch
 * handler and caches nothing. A push reaches a worker whatever its scope.
 *
 * It is not the family's worker (/sw.js, scope /family/): another file, another registration,
 * another subscription signed for with another key. It opens the owner's pages only, and never
 * touches a family window.
 *
 *   push                    show it: a title, one line, and the moment it happened when it comes
 *                           late. A newer one about the same thing takes the older one's place.
 *   notificationclick       go to its page in the app that is already open, else open the app.
 *   pushsubscriptionchange  the browser replaced this phone's address: tell the server now if the
 *                           session allows it (the app does it at its next opening otherwise).
 */
const BRAND = 'सुदर्शन · SUDARSHAN'
const HOME = '/dashboard'
const STATE = '/sudarshan/push/api/state'
const DEVICES = '/sudarshan/push/api/devices'
/** A message shown later than this after it happened says when it happened. */
const LATE_MS = 2 * 60 * 1000

const text = (value) => (typeof value === 'string' ? value : '')
/** The family view, in this browser too on a shared phone: never the owner's. */
const isFamily = (path) => path === '/family' || path.startsWith('/family/')

/**
 * One of the owner's own pages on this origin, else the dashboard. `act` names a confirmation in
 * the app (exit, cancel): a notification never opens one, so it is taken out here as well as
 * refused by the server, however it is written (%61ct is act once the address is read).
 */
function pageOf(value) {
  try {
    const url = new URL(text(value), self.location.origin)
    const ours = url.origin === self.location.origin && text(value).startsWith('/')
    if (ours && !isFamily(url.pathname)) {
      const acts = [...url.searchParams.keys()].filter((key) => key.trim().toLowerCase() === 'act')
      for (const key of acts) url.searchParams.delete(key)
      return url.pathname + url.search
    }
  } catch (_unreadable) {
    // the dashboard, below
  }
  return HOME
}

/** 10:42, India time. */
function clock(at) {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(at))
}

/** Every open window of this app, a page this worker does not control included. */
const windows = () => self.clients.matchAll({ type: 'window', includeUncontrolled: true })

function read(event) {
  try {
    const payload = event.data ? event.data.json() : null
    return payload && typeof payload === 'object' ? payload : {}
  } catch (_unreadable) {
    return {}
  }
}

async function show(payload) {
  const at = Number.isFinite(payload.at) ? payload.at : Date.now()
  const late = Date.now() - at > LATE_MS
  const line = text(payload.body) || 'Tap to open SUDARSHAN.'
  await self.registration.showNotification(text(payload.title) || BRAND, {
    body: late ? `${line} (at ${clock(at)})` : line,
    tag: text(payload.tag) || undefined,
    // Sound again only when the server says it is news; a tag is needed to say so.
    renotify: Boolean(payload.renotify && text(payload.tag)),
    timestamp: at,
    icon: '/images/android-chrome-192x192.png',
    badge: '/images/badge-96.png',
    lang: 'en',
    data: { url: pageOf(payload.url) },
  })
  if (payload.kind !== 'test') return
  // The page that sent the test says it arrived, and when.
  for (const client of await windows()) client.postMessage({ type: 'sd-phone-test', at: Date.now() })
}

self.addEventListener('install', (event) => event.waitUntil(self.skipWaiting()))

self.addEventListener('push', (event) => event.waitUntil(show(read(event))))

/**
 * The page in the window that is open already: focused first (that also wakes a page Android had
 * put to sleep), then told where to go; the app moves itself, so nothing is loaded again and there
 * is no second window. Only when no window of the app is open is one opened.
 */
async function open(url) {
  const mine = (await windows()).find((client) => !isFamily(new URL(client.url).pathname))
  if (mine) {
    try {
      const shown = (await mine.focus()) || mine
      shown.postMessage({ type: 'sd-phone-open', url })
      return
    } catch (_refused) {
      // that window cannot be brought forward: open one, below
    }
  }
  await self.clients.openWindow(url)
}

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  event.waitUntil(open(pageOf(event.notification.data && event.notification.data.url)))
})

async function sha256Mark(endpoint) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint))
  return [...new Uint8Array(digest)]
    .slice(0, 8)
    .map((byte) => byte.toString(16).padStart(2, '0'))
    .join('')
}

async function replaceSubscription(event) {
  const old = event.oldSubscription
  const applicationServerKey = old && old.options ? old.options.applicationServerKey : null
  if (!applicationServerKey) return
  const same = { credentials: 'same-origin', headers: { Accept: 'application/json' } }
  const state = await (await fetch(STATE, same)).json()
  const mark = await sha256Mark(old.endpoint)
  if (!state.data || state.data.removed.includes(mark)) return // he took this phone out: it stays out
  const phone = state.data.phones.find((each) => each.mark === mark)
  const made =
    event.newSubscription ||
    (await self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey }))
  const { csrf_token: token } = await (await fetch('/auth/csrf-token', same)).json()
  const { endpoint, keys } = made.toJSON()
  await fetch(DEVICES, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
    body: JSON.stringify({
      endpoint,
      keys,
      key: state.data.key,
      label: phone ? phone.label : 'This phone',
      replaces: mark,
    }),
  })
}

self.addEventListener('pushsubscriptionchange', (event) => {
  // Signed out, offline, or a browser that does not say what changed: the app puts it right the
  // next time it is opened on this phone (sudarshan/push/phone.ts).
  event.waitUntil(replaceSubscription(event).catch(() => undefined))
})
