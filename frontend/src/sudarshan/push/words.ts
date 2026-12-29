// SUDARSHAN M10.6 (D13): what the Phone notifications page says. Plain words: the cause and the
// next step, and where Telegram stands (it stays, and it stays the sure one).

/** "this phone" on a phone or tablet, "this computer" elsewhere: the page works on both. */
export const isPhone = (ua: string = navigator.userAgent): boolean => /Android|iPhone|iPad/.test(ua)

export const LEAD =
  'Messages Telegram sends you can also show here, from the app itself. Telegram stays exactly as it is, and it stays the sure channel: a phone that is offline or saving battery can show a notification late, or not at all.'

export const HERE_WORDS = {
  on: 'On. Messages of the kinds you switch on below show on this device.',
  off: 'Off. Nothing shows on this device until you turn it on.',
  blocked: 'Blocked. Chrome or Android does not let this app show notifications on this device.',
  unsupported:
    'This browser cannot show notifications from this app. Open SUDARSHAN in Chrome on your Android phone, not in a private (Incognito) tab.',
} as const

/** Off on the server: the owner's own steps, once (sudarshan/push/README.md, "Switching it on"). */
export const SERVER_OFF_STEPS = [
  'On the server, open /etc/sudarshan/push.env and set SUDARSHAN_PUSH=on.',
  'Restart the service: sudo systemctl restart sudarshan-push',
  'Reload this page and turn notifications on.',
] as const
/** The sentence the steps above belong to; any other reason names its own way out. */
export const SERVER_OFF = 'Phone notifications are switched off on the server.'

/** Android has two places that can block, and Chrome gives the app one word for both. */
export const BLOCKED_IN_CHROME = [
  'In Chrome, tap the icon at the left end of the address bar.',
  'Tap Permissions, then Notifications, and turn them on.',
] as const
export const BLOCKED_IN_ANDROID = [
  "Open the phone's Settings, then Apps, then Chrome, then Notifications.",
  "Turn on notifications for Chrome, and for this app's address in the list of sites below it.",
] as const

/** Chrome on Android folds a message it is unsure of under this heading: the way out, once. */
export const SPAM_STEPS = [
  'Open that notification and tap Show notifications.',
  'Then tap Always allow, so Chrome shows every message of this app from then on.',
] as const
export const SPAM_TITLE = 'If Chrome says "Possible spam"'
/** What its other two buttons do: the first ends the app's notifications on the phone. */
export const SPAM_ALSO =
  'Leave the other buttons alone: Unsubscribe turns these notifications off, and "Report as not spam" sends the message and this app\'s address to Google.'

export const NOT_SHOWN = [
  'Look for a notification from Chrome that says "Possible spam": the message is behind it.',
  "Open the phone's Settings, then Apps, then Chrome, then Notifications: they must be on for Chrome and for this app's address.",
  'On the same Chrome screen, open Battery and choose Unrestricted, so Android does not hold messages back.',
  'Check that Do Not Disturb is off.',
] as const

export const NOTHING_ON =
  'Nothing is switched on yet, so no message comes. Switch on the kinds you want.'
export const NO_PHONES =
  'No phone has notifications on yet, so these switches have nothing to send to.'

export const HIDE_WORDS =
  'A message that can hold your quantities, prices or P&L then shows only what happened, such as "Order filled". A market alert and a screener result show only "Market alert" or "Screener": the instrument, the level and the screen\'s name stay off the phone. The rest is in the app after a tap. This applies whether the phone is locked or not, because Chrome does not tell the app which it is.'
export const HIDE_ALSO =
  'Android has a setting of its own for every app: Settings, Notifications, Notifications on lock screen.'

export const HIDDEN_LINE = 'Tap to see it in SUDARSHAN.'
export const EXAMPLE = {
  title: 'Order filled · सुदर्शन · SUDARSHAN',
  line: 'BUY 65 NIFTY 25 NOV 25900 CE at ₹123.45 (MIS, NFO)',
} as const

const clock = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})
/** 10:15:02, India time. */
export const secondsClock = (ms: number): string => clock.format(new Date(ms))
