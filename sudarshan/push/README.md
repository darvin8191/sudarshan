# sudarshan/push: notifications on phones

Two senders share one library and nothing else:

| | whose phones | service | account | key | record |
|---|---|---|---|---|---|
| **Your phone notifications** (M10.6, D13; `push/owner/`) | yours | `sudarshan-push`, 127.0.0.1:5589 | `sudarshan` | `/var/lib/sudarshan-push/vapid_private.pem` | `/var/lib/sudarshan-push/push.db` |
| The family view's (P6; `sudarshan/family/push.py`) | the members' | `sudarshan-family`, 127.0.0.1:5585 | `sudarshan-family` | `/etc/sudarshan-family/vapid_private.pem` | `family.db` |

A phone subscribes with one service's key, and a push signed with the other's is refused by Google,
so a message of yours cannot reach a member's phone, nor a member's yours, even if an address were
in the wrong list. `push/owner/tests/test_owner_push_separation.py` runs both senders side by side
and holds that.

The first half of this file is about yours. The library (encryption, signing, the address check, the
sender) is described from "The library" on.

## Your phone notifications

SUDARSHAN can show on your own phone what Telegram tells you: from the app itself, with a tap that
opens the order, the alert or the report. **Telegram stays exactly as it is and stays the sure
channel.** A phone notification is the quick look: it can come late, or not at all, when the phone
is offline, when Android holds Chrome back to save battery, or when Google's service has a bad day.
Nothing about Telegram waits for it, and nothing is taken away from Telegram.

### Switching it on, in order

It ships switched off, and every kind of message is off until you turn it on in the app.

1. On the server, open the settings file and set the switch:

   ```
   sudo nano /etc/sudarshan/push.env      # SUDARSHAN_PUSH='on'
   sudo systemctl restart sudarshan-push
   curl -s 127.0.0.1:5589/health          # "push": "on"
   ```

   The deploy tool made the file with the switch off, and never changes a value you chose. OpenAlgo
   and the alerts need no setting and no restart. The first start makes your signing key.
2. On your phone, open SUDARSHAN in Chrome as you always do (the icon on the home screen), then the
   menu, **Phone notifications**, and tap **Turn on**. Chrome asks once; choose Allow.
3. Tap **Send a test**. The page says when it was sent, and then that it showed on this phone, with
   the time. If it says that it has not shown, it lists what may hold it back.
4. Switch on the kinds you want:

   | switch | what comes | how late it may still come |
   |---|---|---|
   | Fills and rejections | an order filled, part filled, rejected or cancelled, a stop that triggered, an order left working after its position closed, a pause in order alerts | 30 minutes |
   | Market alerts | each alert as it fires, and checking that stopped or started again | 5 minutes |
   | Screener results | what a screen found or dropped, for the screens that send alerts | 5 minutes |
   | Automation | a TradingView alert that was not sent as an order, and why | 30 minutes |
   | Server and login | the Upstox login failing, a service that stopped or came back, a release that waits, went on or did not, the backup, the weekly summary | 12 hours |
   | Reports | the day report, the morning brief and the others, when each is ready | 12 hours |

5. Do the same on a second phone if you want one: up to five phones and computers.

To stop them: **Turn off** on that phone, or **Remove** beside it on any screen. To stop all of it,
set `SUDARSHAN_PUSH='off'` and restart `sudarshan-push`.

### On a locked phone

A notification is a short title and one line, with the rest in the app. **Hide details** is on from
the start: a message that can hold your quantities, prices or P&L (fills and rejections, automation,
reports) then says only what happened ("Order filled") and "Tap to see it in SUDARSHAN." The details
do not go to the phone at all. What you watch is hidden too (from v0.27.0): a market alert says only
"Market alert" and a screener result only "Screener", with the same "Tap to see it in SUDARSHAN.";
the instrument, the level and the screen's name show inside the app after the tap, and on Telegram
as before. Server notices hold nothing of yours and are shown as they are. With Hide details off,
an alert names its instrument and level on the phone. It is one switch for all
your phones, and it applies whether the phone is locked or not, because Chrome does not tell the app
which it is. Android has a lock-screen setting of its own for every app.

An alert's own note ("book half") is never sent to the phone, and what a fill left of its position is
not a second notification. Telegram and the app have both.

### How a message travels

```
sudarshan-alerts (orders, market alerts, screener, notices, reports)   Telegram, as always
OpenAlgo (automation, a failed Upstox login)                            |
      |  the same message, after Telegram's, from memory: never waited for
      v
sudarshan-push, 127.0.0.1:5589: the inbox (sealed, once per message)
      |  the kinds you turned on; hidden, folded and dated as below; encrypted for each phone
      v
Google's notification service (Chrome) -> your phone -> a tap opens the page in the app
```

- **At most once.** Each message is claimed in `push.db` before it is sent and is never sent again
  after that, a restart included. A send is tried again only when Google said no or was never
  reached; one that ended without an answer may have arrived and is not repeated.
- **Never late as if new.** The time in the table above counts from when the thing happened and goes
  with the message, so a phone that was off does not get a morning's price alerts at noon. One that
  comes more than two minutes late says when it happened: "(at 10:42)".
- **Repeats collapse.** The newest message about one order, one alert, one screen or one server check
  takes the place of the one before it on the phone. More than five of a kind in a minute become one
  "7 more order updates". An alert on a whole list that sends Telegram the first at once and the
  rest in one message is told here as each symbol fires, under this same limit of five.
- **Quiet as Telegram is.** A message is handed over at the moment Telegram's own rules let it go: a
  server notice that waits for the market's close waits here too.
- **A phone that is gone is forgotten.** When Google says a phone's subscription has ended, the phone
  leaves the list by itself, and comes back when the app is opened on it. One you removed stays out.
- **Nothing waits for it.** The alerts and OpenAlgo leave the message and go on. With
  `sudarshan-push` stopped, stuck, or without the internet, Telegram's messages leave at the same
  moment as without it (`test_alerts_phone_channel.py`, `test_push_tell_eventlet.py`).

### Security

- **Why a service of its own.** The alerts service holds your order-capable API key and may talk to
  this server only. Sending to phones needs the internet, so it lives in a service that holds no API
  key, no Upstox token and no order path. Its unit hides OpenAlgo's databases, the machine keys and
  the other services' stores from it. The most it can lose is the messages themselves.
- **OpenAlgo never talks to a notification service**: it writes to the inbox on this server.
- **What Google sees**: that a message went to a phone, its size and its time. The text is encrypted
  for the phone (RFC 8291) and Google cannot read it. The service sends to the four companies' hosts
  in "The endpoint check" and to nothing else, follows no redirect and uses no proxy.
- **Who can do what**: the page's requests need your own login (a family member is refused on every
  one, reading included); the inbox takes messages from the alerts and OpenAlgo only, sealed under a
  key of its own, for 60 seconds and one use. The side that writes messages cannot read or change
  your phones, and the page's side cannot write a message.
- **A phone's address and keys** stay in `push.db` (folder 700, file 600). The page, the log and
  `/health` know a phone by a mark, never by its address. No message's text is kept or logged.
- **A tap never acts.** It opens a page; it never exits, cancels or confirms anything. An address
  that names a confirmation is refused by the service however it is written, and the phone's
  worker takes that part out again before it opens anything.
- **A lost phone**: Remove it in the list. Signing out does not stop its notifications, because they
  need no login to arrive ("Signing out every device, and a lost phone" in `sudarshan/README.md`).
  The question you answer when you log out says so too.
- **The worker** (`/owner-sw.js`) stands in front of no page: it has no fetch handler, caches nothing
  and is held to an address no page has. The family view's worker (`/sw.js`) is another file and is
  unchanged.

### Settings

In `/etc/sudarshan/push.env`; a change needs `sudo systemctl restart sudarshan-push`.

| setting | default | |
|---|---|---|
| `SUDARSHAN_PUSH` | `off` | the switch. Off: no record is opened, no key is made, nothing is sent, and the page says so |
| `SUDARSHAN_PUSH_SUBJECT` | a placeholder that names nobody | a `mailto:` or `https:` address the notification services could write to about these messages; not needed |
| `SUDARSHAN_PUSH_HTTP_PORT` | `5589` | fixed; this server only |

### Troubleshooting

| what you see | why, and what to do |
|---|---|
| "Phone notifications are switched off on the server." | step 1 above |
| "Blocked." on the page | Chrome or Android does not allow them. The page lists both places; come back and tap Check again |
| the test is sent and does not show | Android's settings, Apps, Chrome: Notifications on for Chrome and for this app's address; Battery, Unrestricted; Do Not Disturb off |
| Chrome shows "Possible spam" in place of a message | Chrome on Android judges each message on the phone itself and folds the ones it is unsure of. Open it, tap Show notifications, then Always allow, once on each phone. Unsubscribe there turns this app's notifications off, and "Report as not spam" sends the message and the app's address to Google |
| "The phone notifications service is not answering." | `systemctl status sudarshan-push`, and its line on the System page. It restarts by itself |
| "The last 5 messages could not be delivered to this phone." | the phone's subscription is refused: Turn off and Turn on again on that phone |
| a phone left the list by itself | its subscription ended (Chrome's data cleared, a long time off): open the app on it |
| "The key that signs your phone notifications cannot be read" | make a new one: `sudo rm /var/lib/sudarshan-push/vapid_private.pem`, then restart `sudarshan-push`. Each phone takes the new key when the app is next opened on it |
| after the server was rebuilt from a backup | nothing to do: the key is not in the backup, a new one is made, and each phone comes back when the app is opened on it |

`journalctl -u sudarshan-push` holds states and counts, never an address or a message.
`curl -s 127.0.0.1:5589/health` says whether it is on, how many phones and messages wait, and what
became of the sends; the alerts' own `/health` (5582, `phone`) says how their side is doing. The
watch tells you on Telegram when the service is on and has not answered for 4 minutes.

### What it does not do

- It does not replace Telegram, and does not say when Telegram fails.
- TRINETRA's messages, and the kill switch's own report, come on Telegram only.
- The server watch's own messages also come on Telegram only.
- Chrome does not give the app a window of its own (the home-screen icon opens a Chrome tab, because
  the daily Upstox login needs one, M1.3). A tap uses the SUDARSHAN tab that is open, else opens one.
- Whether Android shows a message at once while the phone sleeps is Android's to decide; messages
  that matter in the market are sent with high priority.

### Where the code is

`push/owner/`: `service.py` (the process), `api.py` (the listener), `contract.py` (kinds, pages, ops,
words), `policy.py` (lives, folding), `store.py` and `migrations.py`, `keys.py`, `inbox.py` (what the
writers share), `tell.py` (OpenAlgo's side). `alerts/phone.py` and `phone_words.py` are the alerts'
side, `blueprints/sudarshan_push.py` the page's bridge, `frontend/src/sudarshan/push/` the page and
`frontend/public/owner-sw.js` the worker. Unit: `ops/systemd/sudarshan-push.service`.

# The library

Message encryption (RFC 8291 over RFC 8188's `aes128gcm`), VAPID (RFC 8292), the endpoint check and a
small async sender, built on `cryptography` and `httpx`, both already pinned in `pyproject.toml`;
nothing else is added, and `pywebpush` is not used. Both services above use it.

## Using it

```python
from sudarshan.push import DEFAULT_SUBJECT, HIGH, LOW, Outcome, PushSender, Subscription, Vapid

# At start: the pair the deploy's provision step made (root:sudarshan-family 640).
vapid = Vapid.from_files(
    "/etc/sudarshan-family/vapid_private.pem",
    "/etc/sudarshan-family/vapid_public.txt",  # optional; refused in words if it is another key's
    subject=setting or DEFAULT_SUBJECT,  # the contact, below
)
vapid.public_key  # 87 characters: the applicationServerKey the page subscribes with

# When a phone posts its subscription (PushSubscription.toJSON()): checked whole, or refused.
subscription = Subscription.from_json(posted)  # InvalidSubscription / EndpointRefused, in words
# A stored row: Subscription(endpoint, p256dh_text, auth_text) is checked again the same way.

# Sending: one request, never retried here.
sender = PushSender(client, vapid)  # the service's one httpx.AsyncClient
result = await sender.send(
    subscription, payload_json, ttl=21600, urgency=LOW, topic="digest-20261114"
)
```

- `payload` is bytes or text (sent as UTF-8), at most 3993 bytes: one record of 4096 (RFC 8291
  section 4). A longer one comes back as `TOO_LARGE` with no request made. Render the text at send
  time and keep only the result row afterwards (Y44): the library keeps no payload.
- `ttl` (required) is in seconds, 0 to 28 days. `urgency` is `very-low`, `low`, `normal` (the
  default) or `high`. `topic`, when given, is 1 to 32 letters, digits, `-` or `_` (RFC 8030
  section 5.4); a waiting message with the same topic is replaced, so `digest-<YYYYMMDD>` and
  `security-<kind>` fit. A wrong value is a `ValueError` before any request.
- `PushSender.stats` counts the outcomes, for `/health` (no names, endpoints or ids in it).
- Run sends in tasks stopped with `sudarshan.tasks.cancel_and_wait`: httpx can swallow a cancel
  while it connects (see `sudarshan/tasks.py`).

## Outcomes

| outcome | when | what the outbox does |
|---|---|---|
| `SENT` | any 2xx: 201, 202, and 200 (Microsoft's service) | done; the device's failures start again at 0 |
| `GONE` | 404, 410 | delete the subscription; the phone subscribes again when the app opens |
| `TOO_LARGE` | 413, or over 3993 bytes here (no request) | drop the message, keep the subscription |
| `SLOW_DOWN` | 429, and 406 from Microsoft (its documented throttle answer) | back off that endpoint; `retry_after` when the service gave one |
| `FAILING` | 5xx, a timeout, no connection (`status` is then None) | back off that endpoint and try later (`retry_after` from a 503 when given) |
| `REFUSED` | any other answer, a redirect included (never followed) | drop the message; it counts towards "Notifications may not arrive on this phone" |

`retry_after` is in seconds (from `Retry-After` as seconds or as a date), at most a day; F10 keeps
its own 10 minutes then 1 hour when there is none. `reason` is a sentence naming the push service
by its company ("Google's notification service did not answer in time; try again later."),
never an endpoint, a key or a status code; `status` keeps the code for the log.

## The endpoint check

An endpoint is data from a family member's phone, or from whoever holds a stolen family cookie, so
it is checked when a `Subscription` is built, before anything is stored or sent. It must:

- start with `https://`, carry no user name (`@`) and no fragment (`#`), and hold no space,
  control character, backslash or non-ASCII character, in at most 2048 characters;
- name port 443 or none, and a lowercase host name, never an IP literal (`127.0.0.1`, `[::1]`,
  `127.1`, `2130706433`);
- have a path, and name a host one of the services below serves;
- read the same way to `httpx.URL`, which is what sends it.

The four services, and why each is there:

| company | hosts | browsers | from |
|---|---|---|---|
| Google | `fcm.googleapis.com` | Chrome on Android and computers, and Chromium browsers on Google's service | Chrome's "Web Push Interoperability Wins": a subscription made with an `applicationServerKey` has the origin `fcm.googleapis.com` |
| Mozilla | `updates.push.services.mozilla.com` | Firefox on Android and computers | Mozilla's autopush documentation, "HTTP Endpoints for Notifications" |
| Apple | one label in front of `push.apple.com` (`web.push.apple.com`) | Safari 16 on macOS 13 and later; home-screen web apps on iOS 16.4 and later | Apple, "Sending web push notifications in web apps and browsers": allow `https://*.push.apple.com` |
| Microsoft | one label in front of `notify.windows.com` (`wns2-bl2p.notify.windows.com`) | Edge on Windows (Windows Push Notification Services) | Microsoft Q&A, a question about Edge web push that Microsoft answered, with endpoints `https://*.notify.windows.com/w/?token=*`; WNS's response codes page for 406 and `Retry-After` |

Left out on purpose: `android.googleapis.com` (the old GCM form, never given for a subscription
made with a VAPID key, and every SUDARSHAN subscription is); `jmt17.google.com` (in Pushpad's list
of hosts seen in about 200 million subscriptions, but in no browser's documentation: add it here
if a family phone's subscription is ever refused for naming it); Mozilla's staging and development
hosts (`updates-autopush.stage.mozaws.net`, `updates-autopush.dev.mozaws.net`). The family view is
for Android phones, so only the first two matter in v1; the other two cover the common desktop
browsers. A change to this list is a change to `PUSH_SERVICES` and to the test that pins it.

The sender builds each request itself and sends it as it is (`client.send(..., auth=None,
follow_redirects=False)`): none of the client's default headers, cookies, authentication or base
URL reach a push service, and a redirect is never followed. The client should still be made with
`trust_env=False` and no event hook that logs request addresses.

## VAPID

- The key pair is made once by root (`openssl ecparam -name prime256v1 -genkey -noout`, a SEC1
  PEM; `vapid_public.txt` is the uncompressed point as urlsafe base64 without padding, 87
  characters and a newline). `Vapid.from_files` also takes a PKCS 8 PEM, and refuses a key that is
  not P-256, a protected one, or a public file that is not this key's, each in words naming the
  file.
- Tokens are ES256 JWTs with `aud` the push service's origin, `exp` 12 hours ahead (RFC 8292: at
  most 24) and `sub` the contact. The signature is R and S side by side, 64 bytes, as JOSE wants,
  not DER. A token is reused for its origin until less than an hour of it is left (Apple asks for
  a new one no more than once an hour); at most 32 origins are kept.
- The contact (`sub`) defaults to `mailto:push@example.invalid`, a placeholder that names nobody
  (`.invalid` never resolves, RFC 2606). The owner may set his own `mailto:` or `https:` address
  through a setting of the family service (the design names `SUDARSHAN_FAMILY_PUSH_SUBJECT` in
  `/etc/sudarshan-family/family.env`; F2 or F10 reads it). No real address is ever written in the
  repository. Mozilla requires a `sub`, and Apple refuses one that is not a URL or `mailto:`.

## What it never does

- Log an endpoint, a key, a token, the contact or the payload (RFC 8030 section 8.5). It logs at
  debug only: the company, the outcome and the status. An exception's text is never logged (it can
  hold the address), only its kind. `test_push_hygiene.py` reads the names every log call in the
  package passes, the family modules' list included, and runs every outcome at debug looking for
  each secret. `repr()` of a `Subscription` names its push service only; of a `Vapid`, neither
  the contact nor a token.
- Retry, make an HTTP client, or close the one it is given.
- Wait without a limit: connect and pool 5 s, read and write 10 s, the whole send 20 s.

## Tests and vectors

`tests/vectors/` holds RFC 8291 section 5 and Appendix A, RFC 8188 section 3 and RFC 8292 section
2.4, typed by hand from the RFC texts (never produced by the code). The tests check every
intermediate value of RFC 8291's example, its body byte for byte, the JWT signing input of RFC
8292's example byte for byte, and a round trip through a receiver written in
`tests/push_testkit.py` from RFC 8188 and RFC 8291's user-agent side, which is first held to RFC
8188's own examples. Two lengths in the RFC texts are wrong and the vectors keep the corrected
ones: RFC 8291's body is 144 bytes (erratum 5230, reported by the RFC's author; the text says
145), and RFC 8188's first example is 53 (erratum 5516; the text says 54).

## Not modelled, and open

- Only one record and only `aes128gcm`, as RFC 8291 requires; no padding beyond the delimiter; no
  push message receipts (RFC 8030 section 5.1).
- Mozilla's documentation says a body may be limited to 2744 bytes on its bridged connections
  (how it reaches Firefox on Android), so about 2640 bytes of payload; the design's payloads stay
  under 3 KB, and under 2.6 KB they fit everywhere. A longer one to such a phone comes back
  `TOO_LARGE`.
- Whether Chrome fires `pushsubscriptionchange` reliably, what FCM answers in each case, and Doze
  with `Urgency: high` against `normal` are phone tests (P6 section 10, U16).
