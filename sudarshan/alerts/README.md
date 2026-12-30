# sudarshan-alerts (M6.8): order alerts on Telegram

A fill, a part fill, a rejection, a cancellation or a stop order that triggers reaches the owner's
Telegram as it happens, the way his broker apps tell him. Version 1 does order alerts only; price,
screener and other alerts come later in the same service.

```
Upstox Portfolio Stream Feed -> OpenAlgo's order adapter (in gunicorn) -> event bus -> ZMQ
  -> OpenAlgo's WebSocket proxy, ws://127.0.0.1:8765
  -> sudarshan-alerts: authenticate (the owner's API key), subscribe_orders
       after every subscription: the day's order book and trade book, once (resync.py)
       after a fill: positions, then the order book, once (leftover.py, M5.20): a closing
       order left working with no position behind it is told once, Live only; it is cancelled only
       while SUDARSHAN_LEFTOVER_CANCEL is on, by OpenAlgo (leftover_cancel.py, N10.4: books/LEGS.md);
       the same look says what the fill left ("Position closed: ...", N17.1), Live only
  -> orders.py: is this change worth a message? claimed once in /var/lib/sudarshan-alerts/alerts.db
  -> outbox.py: merged and paced -> POST 127.0.0.1:5000/api/v1/telegram/notify
  -> OpenAlgo's Telegram bot -> the owner's linked chat
```

A standalone asyncio process with its own unit, never inside the OpenAlgo app: no thread,
scheduler or event loop is added to gunicorn, and nothing in OpenAlgo was changed for it. The
same service also carries the server's own notices to the owner's Telegram (below).

**On by default: the owner's decision.** His rule 7 benchmark (Kite, Dhan, Upstox, Fyers) says a
fill or a rejection must show at once, in the app and on Telegram. The switch below turns it off;
the default stays on.

## What the owner receives

```
सुदर्शन / SUDARSHAN
Filled: BUY 65 NIFTY 21 OCT 25900 CE at ₹123.45 (MIS, NFO)
10:42:05 IST
```

| update | line |
|---|---|
| complete | `Filled: BUY 65 NIFTY 21 OCT 25900 CE at ₹123.45 (MIS, NFO)` |
| part fill | `Part filled: BUY 65 of 130 NIFTY 21 OCT 25900 CE at ₹98.10 (MIS, NFO)` |
| rejected | `Rejected: SELL 65 NIFTY 21 OCT 25900 CE (NRML, NFO). Broker says: ...` |
| rejected after a part fill | `Rejected: BUY 65 ... (MIS, NFO); 40 were filled at ₹121.50. Broker says: ...` |
| cancelled | `Cancelled: BUY 65 NIFTY 21 OCT 25900 CE, none filled (MIS, NFO)` |
| cancelled after a part fill | `Part filled, rest cancelled: BUY 40 of 65 NIFTY 21 OCT 25900 CE at ₹121.50 (MIS, NFO)` |
| stop triggered, not filled | `Triggered: SELL 65 NIFTY 21 OCT 25900 CE at trigger ₹120.00, not filled yet (SL, MIS, NFO)` |
| found after a pause | `Filled: BUY 65 ... (MIS, NFO) (found after a pause in order alerts)` |
| the pause itself | `Order alerts paused 10:42:05 to 10:44:10 IST; the order book was checked.` |
| the pause, the book not readable | `Order alerts paused 10:42:05 to 10:44:10 IST; the order book could not be read; open Orders in the app to check.` |

- Quantities are units, as the broker reports them; money and quantities use Indian grouping
  (₹1,23,456.50); currency contracts show four decimals.
- The price is the average fill price. The order type is shown only for stop orders (SL, SL-M).
- Upstox's carry-forward product reaches the order stream as CNC; on a derivatives exchange it is
  shown as NRML.
- The broker's reason is quoted after "Broker says:", with the Markdown characters (asterisk,
  underscore, backtick, square brackets) replaced: OpenAlgo sends with Telegram Markdown and does
  not escape.
- The time is when SUDARSHAN received the update. A merged message spanning more than a minute (a
  retry after OpenAlgo was down) shows the range.
- A burst (a basket, a multi-leg exit) becomes one message listing every order, one line per order
  with its newest state: up to 15 lines a message, the rest in the next one.
- Sandbox (Analyze mode) orders are skipped unless switched on; their lines start with "Sandbox".

**Cancellations.** OpenAlgo's order message has no field that says who cancelled an order (Upstox's
`status_message` is kept only for rejections), so an owner cancel cannot be told apart from a
broker or exchange cancel. Every cancellation is sent by default, because a cancel by the broker
(a stop order removed before the square-off) or by the exchange (an unfilled market order under
price protection, an IOC order) matters and looks the same. A cancellation after a part fill is
always sent: the position is not what was ordered. `SUDARSHAN_ORDER_ALERTS_CANCELLED=part-filled`
keeps only those. An order placed, changed or cancelled through OpenAlgo's own screens or API may
also get OpenAlgo's own Telegram line for that action (when its bot is on), next to this one.

**Broker square-off.** Upstox squares off by placing its own order, which arrives as a new order
and is told as `Filled`. The message does not say "square-off": nothing in the update says so,
and a guessed cause would mislead.

**Triggers.** An SL order waits as "trigger pending". When it triggers, the next update says
"open"; but a modify or a cancel of a stop order also passes through "open" for a moment ("modify
pending" and "cancel pending" arrive as open). So a stop order is reported as triggered only after
it stayed working and unfilled for 3 s; a fill, a cancel or a return to trigger pending inside that
time is reported as itself (or not at all). A stop that fills at once is one `Filled` line with
`(SL, ...)`. A modify that takes longer than 3 s is told as a trigger (nothing in the updates
tells the two apart), but each trigger-pending episode has its own record, so the real trigger
that follows is still told.

**After a pause.** OpenAlgo's proxy replays nothing when a client subscribes, so whatever happened
while nothing was listening (OpenAlgo, the proxy or this service restarting, a deploy, a dropped
connection) would never be told. So after every subscription, the day's first included, the
service reads OpenAlgo's order book and trade book once and runs each order through the same
rules, marked "(found after a pause in order alerts)" and timed when it was found. What was told
before stays silent. A pause longer than 10 s inside the window gets its own line when anything
was found, or when the book still could not be read after about three minutes of tries while the
stream stays up; that line says to open Orders in the app. A pause that ends before the market's
start (the 09:00 pre-open, or a special session's own start) gets a line only when something was
found: nothing trades before then, and a restart before the opening, such as a release being
installed, is routine. Otherwise only the journal has it. A drop during the tries keeps the
pause, so the next connection's line covers it from its start. When the window closes during
the tries they go on without the stream (they read only OpenAlgo's books), because nothing
after the close looks for that pause again: the day's last pause is told like any other, and a
stop during those tries sends it as not read. A message still on its way when the service
stops is waited for (up to 5 s). The moment the stream was last up is kept in `alerts.db`, so a
restart knows its pause; the first start of a day counts from the window's opening.
- OpenAlgo's order book for Upstox carries no fill price or rejection reason: fills and prices
  come from the trade book, and a rejection found this way points to the Upstox app for the reason.
- While OpenAlgo is in Analyze mode, its REST books answer from the sandbox, so the live book
  cannot be checked from here; the pause line then says so and points to the Upstox app.

### The button that opens the app (M16.1, D25)

Each message carries one button that opens SUDARSHAN on the page it is about: Orders for a fill,
Positions, Market alerts, Screener, Reports, TRINETRA, System, Features, Family. The automation's
notices, auto-login's and the server watch's have one too.

- **The address is the server's own**: `HOST_SERVER` in OpenAlgo's `.env`, the address you open the
  app at. Without one a phone could open (none, not https, this machine itself or a private
  network) there is no button, and the message is what it always was.
- **The link says the page and nothing more**: no token, no order, no symbol, no figure.
- **Signed out, the login comes first and then that page**, also through a login code and an Upstox
  login (`frontend/src/sudarshan/openAfterLogin.tsx`: kept in that tab for a quarter of an hour).
- A button Telegram does not take never costs the message: it is sent again without the button.

This service only names the page by a word (`"open": "orders"` in its request to `/notify`); OpenAlgo
makes the button from the list in `sudarshan/alerts/app_link.py`.

**If the button opens a small browser inside Telegram** and asks you to log in although the app is
signed in: Telegram for Android opens links in a browser of its own, which does not share the
app's sign-in. Turn that off in Telegram's Settings, Chat Settings, In-App Browser (the names can
differ between versions); the button then opens your phone's own browser, or SUDARSHAN itself when
it is installed on the phone.

## When it runs

Connected on trading days from 08:45 to 16:00 IST (to 16:05 from 7 Dec 2026, when F&O trades to
15:45: the margins below are kept around each day's session), with the calendar auto-login uses
(`sudarshan/autologin/schedule.py`): weekends and the dates in `/etc/sudarshan/nse_holidays.txt`
are closed, a date in `/etc/sudarshan/nse_extra_trading_days.txt` is open. Both files are read
again when they change. Outside the window the process stays up, disconnected, and connects again
at the next opening. While a market alert on MCX or on a currency contract is Active, that market's
session is added with the same margins ("MCX and currency", below): 08:45 to midnight for MCX in
winter, and 16:45 to midnight on a holiday of NSE's on which it opens for the evening. Deleted, paused
or fired, the alert lets the window go back to what it was.

A special session gets its own window after the date: the exchange's session as its circulars
give it, from the start of the pre-open to the F&O close. For the Muhurat session on Sunday
8 Nov 2026 (NSE circulars 149/2026 and 142/2026), as `nse-calendar.conf` ships it:

```
2026-11-08 14:05-15:40  # Muhurat, NSE circulars 149/2026 (cash) and 142/2026 (F&O to 15:40)
```

The alerts keep the margins 08:45-16:00 keeps around an ordinary session (09:00-15:40; 09:00-15:45
from 7 Dec 2026): 15 minutes before its start and 20 after its end, within the day. So that
Sunday they are connected from 13:50 to 16:00, and an update after the close, such as the
exchange cancelling an open order, is told as on any day. On a weekday that trades anyway, the session's window is added to 08:45-16:00
(an evening session gives a second window; the order book read when it opens covers the hours in
between). The next trading day's catch-up counts its pause from that day's opening and reads the
order book Upstox gives that day, so it is the margins, not the catch-up, that cover the special
day's close.

Auto-login reads only the date of such a line, and the deploy tool only the date at its start, so
both work as before (a test holds each to it). A release ships these lines in
`sudarshan/ops/deploy/nse-calendar.conf` (see `sudarshan/README.md`). A listed day with no window
keeps 08:45-16:00, so a session outside those hours gets no alerts until its window is shipped.

**Upstox connections.** OpenAlgo's proxy keeps one pooled Upstox market-data connection per user
(the daily access token), opened when the first of the owner's clients signs in and kept while any
of them is connected. So from 08:45 to 16:00 this service keeps that connection open, even with no
screen open. It is the same one the owner's real-time screens use, within the proxy's budget of at
most 2. Before the day's Upstox login the proxy answers the sign-in with a broker error but still
subscribes this service to orders; the updates start with the login.

## Server notices (M18.x)

The owner is told, in one short message, what the server did with a release: **installed** (and
that a backup was taken), **could not be installed and was rolled back** (with the cause in plain
words, and whether the earlier version is running), a background service file the unit policy
**refused**, a release that is **waiting** for the market to close, and a **nightly backup that
failed** or came out incomplete. Examples:

```
सुदर्शन / SUDARSHAN
v0.3.3 installed at 18:52 IST. A backup was taken.
```

```
सुदर्शन / SUDARSHAN
Could not install v0.3.3 at 18:52 IST: the app did not come up healthy, so v0.3.2 is back. Nothing for you to do; the release will be looked at.
```

```
सुदर्शन / SUDARSHAN
The nightly backup was not made: the server's disk does not have enough free space (0.40 GB free, about 1.20 GB needed). Free some space on it. It tries again at its next scheduled time.
```

```
सुदर्शन / SUDARSHAN
The nightly backup is overdue: the last complete backup is 41 hours old. A server update was still running when it tried. It tries again at its next scheduled time; if this message comes again tomorrow, have the server looked at.
```

When the earlier version did not start either, the message is told once OpenAlgo is back, so it
says what was true at that time and not what is true now: "...so SUDARSHAN was not running at
18:52 IST. If it is still not running, the server needs attention now."

The deploy tool runs as root and holds no Telegram or OpenAlgo secret, so it only **records** each
fact as a line in `/var/lib/sudarshan/events.jsonl` (the format is in `sudarshan/ops/events.py`);
`notices.py` here looks at that file (and `/var/lib/sudarshan-backup/events.jsonl`, where the
nightly backup job records) every 20 seconds and sends through the same path as the order alerts.

- **Once.** Each notice is claimed in `alerts.db` by its event id before the message goes out, and
  marked sent after it; a restart, a second look, a second service on the same record or a
  rewritten file never repeats it. A message that could not go out gives its claim back and is
  tried again with growing pauses (30 s to 10 minutes); one Telegram did not confirm is given up
  after three tries; one OpenAlgo refuses for good (its bot stopped, the chat not linked) is
  dropped, not held back for later.
- **One message for a run.** Nothing goes out until 45 seconds have passed without a new notice,
  measured on this service's own clock, so an install and the service files it refused are one
  message. Everything waiting at a look goes out together: a service that was down for hours
  tells the owner once, in order, not once per notice (at most 20 notices a message).
- **Not after downtime.** A notice more than 12 hours old is history: it is marked and never sent.
- **A release that fails again** at each of the deploy timer's 10-minute runs is told once per
  cause, not once per try (the event id names the release, the cause and whether the earlier
  version is running).
- **Quiet while the market trades.** From 09:15 to the F&O close (15:40; 15:45 from 7 Dec 2026; a
  listed day's own window instead, on a special session) only a failure is told: a release that could not be installed, a service
  file the safety check refused, or a backup that failed. A release that is ready, or installed,
  waits for the close and goes out then, in one message, if it is still under 12 hours old. The
  phone is for fills and rejections while the market runs.
- **Paced like the order alerts.** A notice never jumps the queue for Telegram: at least 1.1
  seconds after the last message (the order alerts' own gap) and at most one message a minute, so
  a long pile goes out a minute apart. The slot is taken when the send starts, so a retry also
  waits for the minute. Once the order, market and notice lanes share one pacer (M10.5), a notice
  is the lowest priority in it and gives way while an order alert waits (`LanePace` in
  `notices.py`, wired where `service.py` builds the desk).
- **Any time of day otherwise.** Notices do not depend on the alert window: a release is
  installed in the evening or at the weekend, so the owner's key is read when a notice is due.
- **Words for a trader.** Only a release tag (`vA.B.C`), a service file name from the deploy
  tool's own pattern (worded as "the market alerts service", never as a file name) and, for a
  failed backup, a figure in gigabytes (at most two decimals), the hours an overdue backup has
  waited and the names of up to ten files or folders that could not be saved (letters, digits,
  `.`, `_`, `-` and `/`) are ever repeated from a fact; nothing else in the file reaches the
  message, and the Markdown characters Telegram would act on never do. A backup's cause is one
  of space, cap, write, source, integrity, offsite, offsite_soon, settings, lock, overdue or other
  (`ops/backup.py`); any other word reads as "could not be completed".

`SUDARSHAN_ORDER_ALERTS=off` also turns these off. The service exits only if market alerts are off too; with them on, the process stays up and only order alerts and these notices stop. `SUDARSHAN_NOTICE_SPOOLS`
(below) names the files to read. The first run of the deploy tool that records notices also tells
the install of the tool before it, which made no record, once, if it was within the last 12
hours; so v0.3.3's own install is told by the next timer run after it.

## Reports (M15.7)

The report desk (`reports_desk.py`) delivers the trade journal's reports while the journal says it
is on. There is one switch, `SUDARSHAN_JOURNAL` in OpenAlgo's `.env`, which a release sets and the
journal reads; the desk asks the journal's `GET /health` on 127.0.0.1:5586 (`journal_state.enabled`)
once a minute. While the journal is switched off nothing is delivered and the desk asks again a
minute later; while it does not answer (not running, its port held by another user's program),
nothing is delivered, one log line says so and the desk asks again after a growing pause (15 s to
5 minutes). `SUDARSHAN_JOURNAL=off` in `/etc/sudarshan/alerts.env` takes the desk and the journal's
nudges away whatever the journal says; any other value there, or none, leaves it to the journal.
The journal writes one line per report to `/var/lib/sudarshan-journal/events.jsonl` (the report's
id, its kind and the sha256 of its file; never its text). The desk claims each line once in
alerts.db, asks the journal for the text and then the file over the journal's sealed local API
(127.0.0.1:5586, key `sudarshan/journal/delivery/v1`, which opens only `report_get`, `report_file`
and `delivery`), sends the text through OpenAlgo's `/notify` and the file through
`/notify-file`, and tells the journal how it went: `sent`, `text_only` or `not_sent`, with the
reason in the owner's words ("OpenAlgo's Telegram bot is stopped", "the owner's chat is not
linked", "Telegram did not confirm it after 3 tries").

- **Paced** on the reports lane of the one pacer: no slot while order alerts or market alerts wait,
  at most 4 messages a minute (a report with a file is two), and order alerts may go between a
  report's text and its file.
- **Text first.** A 404 from `/notify-file` is an OpenAlgo without the route: the text has gone, and
  it ends with "Open the full report: SUDARSHAN > Reports" (added when the journal's text lacks it).
- **Checked.** A file whose bytes do not match the line's sha256 is never sent, and the journal is
  told why.
- **Not quiet.** A report is not due while the market trades, so the notices' quiet hours do not
  apply to it.
- **Once, across restarts.** A row in alerts.db records how far each report got, so a restart
  after the text sends only the file. A report older than a day that never went is not sent, and
  the journal is told.

With sudarshan-alerts stopped (order alerts off and market alerts off), nothing delivers reports;
with order alerts off and market alerts on, the process runs but reports have no Telegram path
either. The `report_desk` block of `/health` (below) says which, and the Reports page shows "Not
sent: the alerts service is switched off on the server" for any of them.

## On this phone (M10.6, D13)

What this service tells Telegram it also offers to your own phone, through `sudarshan-push`
(`sudarshan/push/README.md` says how to switch it on; it ships off, and each kind is off until you
turn it on in the app). Telegram's messages, their order and their pace are the same with it and
without it.

- `phone.py` is the channel. Each desk names the same thing there, after Telegram's: order news, the
  server's notices (when their quiet market hours let them go), the reports, market alerts and their
  pauses, the screener's results. Naming it only writes to memory. One task of its own posts what
  waits to the inbox on 127.0.0.1:5589, sealed, and only to a port this account holds.
- `phone_words.py` words it: a title and one line cut from Telegram's own, and the page a tap opens.
  Not offered: what a fill left of its position, an alert's own note, and TRINETRA's messages.
- A phone service that is off, stopped or stuck holds nothing up here. What waits is tried again only
  while it is still news, and nothing is kept across a restart.

Tests: `test_alerts_phone.py` (the words), `test_alerts_phone_channel.py` (the channel, against the
real `sudarshan-push`).

## Health page (M18.1)

The market alerts' local API is the only listener on 5582, and its `GET /health` returns this document
with the market fields added (`market_alerts`, `market_state`, `alerts_active`, `instruments`). It
answers whether market alerts are on or off. There is no separate health port.

```bash
curl -s 127.0.0.1:5582/health | python3 -m json.tool
```

Local clients only (bound to loopback); use `127.0.0.1`, not `localhost`. It is read-only and carries no key, user name or
message text.

| field | meaning |
|---|---|
| `release` | the release the deploy tool installed, such as `v0.3.3`, read from `/var/lib/sudarshan/deployed_tag` at every request; `null` when that file is missing or holds anything but a tag |
| `version` | this service's own code version, not the release: it does not move with a release |
| `state`, `detail` | what it is doing now: `closed` outside the alert window, `connected` while order updates arrive, `connecting`, `backoff` after a drop, `waiting` for the owner's key, `starting` |
| `window` | the alert window (`08:45-16:00 IST`), or `always on` |
| `owner_ready`, `owner_problem` | whether the owner's OpenAlgo key was found; if not, why: `no_user`, `no_key`, `unreadable_key` or `database` |
| `stats` | connections, order updates and alerts of the day's window; counted again from zero when the window closes |
| `telegram` | messages and lines sent, dropped and failed, over the same period; `null` before the sender starts |
| `telegram_positions` | the Position line's own lane (below): messages and lines sent, lines dropped (no slot within a minute, or more than 300 contracts' lines at once) and failed since the service started, and the lines waiting now; `null` before the lane starts |
| `phone` | the channel "On this phone" (below): `state` in words (on, switched off, not answering, nothing sent yet), the messages waiting, offered and dropped, and the posts that failed, since this start; `null` when it cannot be sealed |
| `night_hours` | the owner's night hours for TRINETRA's messages in words ("Night hours 22:30 to 07:00: TRINETRA's messages that can wait are sent at 07:00."), that there are none, or why the value set for them was not used |
| `report_desk` | the report desk (Reports, above): `state` `on` (delivering), `journal_off` or `journal_down` (waiting for the journal: it delivers once the journal says it is on), `off` (no desk: order alerts off, `SUDARSHAN_JOURNAL=off` here, or no key to seal with) or `starting`; `on` true only while delivering; `reason` in words; `waiting`, the reports in the journal's file not over yet (`null` without a desk); `last_delivery_ms`, when a report last went to Telegram, since this start. The journal reads it for the Reports page |

The document is built by one plain function, `health_document(service)` in `health.py`
(synchronous, changes nothing, its only I/O is reading the release record). The market alerts' API
serves the same document with its own fields beside it (its state is `market_state`, so no name is
shared). That API is the only listener on 5582; there is no separate health listener (a test pins
that the alerts service never listens on 5585, the family service's port).

| market field | meaning |
|---|---|
| `market_alerts` | `on` or `off`: whether market alerts are switched on and could start |
| `market_state` | `off` (switched off, could not start, or stopped unexpectedly), `starting`, `running` (judging alerts) or `stopped` (shut down in order) |
| `alerts_active` | how many Active alerts are being judged; 0 while off |
| `instruments` | how many instruments they need from the feed; 0 while off |

If OpenAlgo's pepper cannot be read at start (its `.env` is missing or has no pepper), market
alerts' local API is not built and nothing listens on 5582 at all: `/health` is refused, and the
Alerts page says it cannot reach the server. Order alerts are unaffected. The deploy tool's own
health check polls OpenAlgo on 5000 only, so a release does not roll back over this.

## Turning it off

To stop all messages:

```bash
echo 'SUDARSHAN_ORDER_ALERTS=off' | sudo tee -a /etc/sudarshan/alerts.env
sudo chown root:sudarshan /etc/sudarshan/alerts.env && sudo chmod 640 /etc/sudarshan/alerts.env
sudo systemctl restart sudarshan-alerts
```

The service then exits at once without reading any other setting and without contacting OpenAlgo,
and stays stopped. Remove the line and restart to turn it on again. Stopping OpenAlgo's Telegram
bot also stops these messages (OpenAlgo refuses to send while its bot is stopped); messages refused
that way are dropped, not held back for later. `systemctl stop` alone is not lasting: the deploy
tool starts ring services again after each release.

| variable | default | meaning |
|---|---|---|
| `SUDARSHAN_ORDER_ALERTS` | `on` | `off`: nothing is sent and OpenAlgo is not contacted for order alerts; the service exits only when `SUDARSHAN_MARKET_ALERTS` is off too |
| `SUDARSHAN_ORDER_ALERTS_CANCELLED` | `all` | `part-filled`: only cancellations of an order that was part filled |
| `SUDARSHAN_ORDER_ALERTS_SANDBOX` | `off` | `on`: Analyze-mode (sandbox) orders too, each line starting with "Sandbox" |
| `SUDARSHAN_ALERTS_WINDOW` | `08:45-16:00` | IST, on trading days, its margins kept around each day's session (08:45-16:05 from 7 Dec 2026); a special day's own window gets the same margins around it. A value that is not HH:MM-HH:MM (the start first) logs a warning and the usual hours are used |
| `SUDARSHAN_ALERTS_ALWAYS_ON` | `0` | `1`: ignore the window and the calendar (tests, an evening sandbox check) |
| `SUDARSHAN_ALERTS_NIGHT_HOURS` | not set: none | the owner's night hours for TRINETRA's messages, IST, such as `22:30-07:00` (the night may pass midnight). Through them a message TRINETRA marks as able to wait is held to their end, and its 30 minutes count from there: "Night hours 22:30 to 07:00: TRINETRA's messages that can wait are sent at 07:00." An `act` alert never waits, and order alerts and sign-in notices never pass this hold. A value that is not two different times of day is named on `/health` (`night_hours`) and means none; it never stops the service. Two bounds of the desk meet this setting: an item taken a few seconds before the night starts is merged for those seconds and can go just inside it, and at most 200 items wait at once, so past that the oldest are not sent (the app's timeline has them). Changes of one reading merge into one message, which goes with the first of them that may not wait. Restart sudarshan-alerts after changing it |
| `SUDARSHAN_ALERTS_STATE_DIR` | systemd's `$STATE_DIRECTORY` | `/var/lib/sudarshan-alerts` |
| `SUDARSHAN_NOTICE_SPOOLS` | the deploy tool's and the backup job's files | colon-separated files the server's notices are read from (`/var/lib/sudarshan/events.jsonl:/var/lib/sudarshan-backup/events.jsonl`) |
| `SUDARSHAN_DEPLOYED_TAG_FILE` | `/var/lib/sudarshan/deployed_tag` | where the deploy tool records the installed release; the health page shows it as `release` |
| `SUDARSHAN_JOURNAL` | (the journal decides) | `off`: no reports are delivered and the journal is not nudged after an order update, whatever the journal says (Reports, above). Any other value, or none, leaves it to the journal's own switch in OpenAlgo's `.env`; never an error |
| `SUDARSHAN_JOURNAL_SPOOL` | `/var/lib/sudarshan-journal/events.jsonl` | where the journal records the reports it made |
| `SUDARSHAN_JOURNAL_API_URL` | `http://127.0.0.1:5586` | the journal's local API; plain http on this server only, anything else is ignored |
| `SUDARSHAN_ALERTS_LOG_LEVEL` | `INFO` | |
| `SUDARSHAN_NSE_HOLIDAYS_FILE` | `/etc/sudarshan/nse_holidays.txt` | shared with auto-login and the feed |
| `SUDARSHAN_NSE_EXTRA_DAYS_FILE` | `/etc/sudarshan/nse_extra_trading_days.txt` | |
| `SUDARSHAN_OPENALGO_DIR` | the checkout | OpenAlgo's directory (`.env`, `db/`) |
| `SUDARSHAN_OPENALGO_ENV_FILE` | `<dir>/.env` | |
| `SUDARSHAN_OPENALGO_URL` | `http://127.0.0.1:5000` | loopback only (the key travels on it) |
| `SUDARSHAN_OPENALGO_WS_URL` | `ws://127.0.0.1:8765` | loopback only |

Settings go in `/etc/sudarshan/alerts.env` (root:sudarshan 640); a missing file means the
defaults; a change needs `sudo systemctl restart sudarshan-alerts`. An order-alert value the
service cannot use stops it with a plain line in the journal and exit status 2, which systemd
does not retry: fix the file, then restart. A market-alert value it cannot use never stops it:
market alerts stay off, the journal and the Alerts page say which setting to correct, and order
alerts carry on. After a crash systemd restarts it every 10 s.

## The API key and the trust boundary

The service needs the owner's OpenAlgo API key to sign in to the proxy, to read the order book
after a pause, and to ask OpenAlgo to send a Telegram message. Nobody pastes it anywhere. The
service reads it from openalgo.db exactly as OpenAlgo's TradingView page does
(`user_db.find_user_by_username`, `auth_db.get_api_key`, `auth_db.get_api_key_for_tradingview`),
decrypting it with the Fernet key OpenAlgo derives from `API_KEY_PEPPER` and `FERNET_SALT`.

- **Read-only.** The unit may write only `/var/lib/sudarshan-alerts`. openalgo.db is in WAL mode,
  which SQLite cannot open read-only unless its `-wal` file exists or can be created. So each
  read picks its way: with a `-wal` file present it opens the database read-only (`mode=ro`) and
  sees the newest data; without one, the last connection to close has written everything back, and
  it reads the main file as it is (`immutable=1`), creating nothing. If the file or its log changed
  during such a lock-free read, it is read once more; a read that fails is tried the other way
  (owner.py). OpenAlgo's own error tracebacks for a read cut short are silenced; the service logs
  one plain line instead.
- **Fresh.** The key is read again before every connection attempt and after OpenAlgo refuses it,
  so a regenerated key is used from the next reconnect. A failed read keeps the key in use. No key
  yet: one line in the journal, no message, and it starts by itself once a key is generated (it
  looks again every minute).
- **Only to OpenAlgo.** Before the key goes to 127.0.0.1:8765 or :5000, the service checks in
  `/proc/net/tcp` and `tcp6` that the listening socket on that port belongs to its own user
  (OpenAlgo runs as the same `sudarshan` user); otherwise it refuses with a plain line in the
  journal. This narrows, not closes, the moment in which another local program could take the port
  while OpenAlgo is down. The WebSocket client follows no redirect, and the HTTP client neither.
- **What it holds.** The key is order-capable. The service uses it for those calls only and never
  calls an order endpoint. It is never logged, printed or written anywhere, and the unit allows
  network traffic to this server only (`IPAddressDeny=any`, `IPAddressAllow=localhost`).
- **What it could already reach.** It runs as `sudarshan`, the user OpenAlgo runs as, so it gains
  nothing that user could not already read: OpenAlgo's `.env` and databases. It takes three values
  from `.env` (the pepper, the salt and `DATABASE_URL`) and skips the rest: OpenAlgo's logging
  module would load the whole file (broker secrets included) into the environment when imported,
  and that load is turned off here (a test in a fresh interpreter holds it). Family members'
  services must never run as this user.
- **Telegram.** OpenAlgo looks up the chat linked to the owner's username and sends with its own
  bot: this service never sees the bot token or a chat id and cannot message anyone else.
  OpenAlgo's per-user notification switch on its Telegram page is not consulted by
  `/api/v1/telegram/notify`, and not by this service either.
- **Upstream, not changed here.** OpenAlgo's ZeroMQ bus on 127.0.0.1:5555 accepts a publisher from
  any local user, so a local program could put a made-up order update on it, and this service would
  tell it like a real one. The fix belongs in OpenAlgo (an authenticated bus or a Unix socket).

## Reliability

- **Once only.** Each alert is claimed in `alerts.db` by (order id, kind, filled quantity) before
  it is queued. A reconnect, a restart, a replay, the order book after a pause, or the same update
  from both the order stream and a webhook finds the claim and stays silent. Nothing is sent for an
  order after its final state, and a part fill only when more is filled than last time. Records
  older than 7 days are pruned at start-up and when the window closes.
- **If the record fails** (a full disk, a state directory that cannot be written): the service
  goes on with a bounded copy in memory, one ERROR line says why, and alerts are still sent;
  repeats are held back for the rest of the run, only a restart might repeat earlier ones.
- **Reconnects.** Backoff with jitter, 2 s doubling to 60 s, reset only after a connection stayed
  up 60 s; a refused key waits 60 s and is read again.
- **Pace.** At least 1.1 s between messages and at most 20 a minute (Telegram asks for about one a
  second per chat; OpenAlgo allows `/notify` 30 times a minute). A message waits 0.3 s after the
  first alert of a burst, so the burst goes out as one.
- **Lanes: fills first** (M10.5). Order alerts and market alerts share that pace through one
  pacer, each lane sending from its own task. Market alerts take at most 12 messages a minute and
  no slot while order alerts wait, so order alerts always keep at least 8 a minute, a fill during
  a market storm waits at most the 0.3 s burst pause and one 1.1 s gap, and a market message slow
  on Telegram never holds a fill back. A market alert that cannot go out within 5 minutes is not
  sent late ("Not sent: OpenAlgo could not send it within 5 minutes; it is in the alert
  history"); order alerts keep their 30 minutes. What became of each market message is written
  to its alerts' history (sent, or not sent with the reason).
- **The Position line** (N17.1, Live fills only): after a fill's own message, one line saying
  what it left, "Position closed: NIFTY 21 OCT 25900 CE.", "New position: ..., you now hold
  65.", "Position larger" or "smaller", "Position turned short: ..., you are now short 65.",
  never a money figure. It is said only when the books show exactly the fills told that day
  (`leftover.py`), and goes in a lane of its own, never the order lane's minute: at most 4
  messages a minute (the lines waiting together go in one, the newest per contract), none while
  order alerts wait, so a fill's own message waits at most one gap behind them; a line that finds
  no slot within 60 s is dropped. Beside an "Order left working" notice of the same look it rides
  in that message. Nothing is said while one product of the contract is long and another short,
  before the fill or after it. Past 2,000 orders filled in a day, or 2,000 working orders whose
  fills a re-sync after a pause could not read, nothing more is said until the next day
  (`leftover_desk.lines_off_today` on `/health`, and one line in the journal saying which): one
  forgotten could no longer be counted truly. At a stop the lines waiting get the same 5 s as the
  order alerts, after them; what is still left is written in the journal.
- **Delivery.** OpenAlgo is asked to wait for Telegram's answer. Its "queued for delivery" answer
  means Telegram did not take the message (nothing in OpenAlgo sends that queue later), so it is
  tried up to 3 times; any other success counts as delivered. If OpenAlgo's wait had timed out
  after Telegram had in fact delivered, the owner may see it twice (rare). When OpenAlgo cannot be
  reached, messages are retried for up to 30 minutes, then dropped with a line in the journal.
  Telegram bot stopped, or the owner's account not linked to a chat: dropped, with one line in the
  journal every 10 minutes.
- **Bounded.** At most 300 orders wait to be sent (beyond that the oldest are dropped and the next
  message says how many could not be listed), at most 200 stop orders wait out the trigger check,
  one proxy message is at most 1 MiB and at most 64 wait to be read. Memory limit 256 MB.
- **On stop** (SIGTERM, a deploy): the stream closes cleanly within a second, waiting alerts get
  5 s to go out (the Position lines too, after them; what is left is written in the journal). A
  look at the books already under way after a fill finishes inside those 5 s, and its "Order left
  working" notice and Position line go or are counted in that journal line; no look starts after
  the stop. A crash loses only alerts that were waiting to be sent (claimed, so never sent
  twice); normally that is less than a second's worth. The next start reads the order book.

## On the server

Nothing by hand: `sudarshan-deploy` installs `sudarshan/ops/systemd/sudarshan-alerts.service` from
the release that carries it, enables and starts it like `sudarshan-feed` (outside market hours),
and systemd creates `/var/lib/sudarshan-alerts` (mode 700). The settings file is optional.

Before the first trading day, check:

1. OpenAlgo has an API key (profile menu, API Key).
2. OpenAlgo's Telegram bot is started and linked to the owner (OpenAlgo, Telegram Bot).
3. OpenAlgo's order updates are not switched off (`ORDER_UPDATES_ENABLED` is not `FALSE`).

By hand, before a release ships it (outside market hours):

```bash
sudo install -m 644 sudarshan/ops/systemd/sudarshan-alerts.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now sudarshan-alerts
journalctl -u sudarshan-alerts -f
```

An end-to-end check without real orders, outside market hours: put
`SUDARSHAN_ORDER_ALERTS_SANDBOX=on` and `SUDARSHAN_ALERTS_ALWAYS_ON=1` in the settings file,
restart, switch OpenAlgo to Analyze mode and place, then cancel, a Delivery (CNC) limit order
(the sandbox refuses an Intraday (MIS) order after 15:15): Telegram shows `Sandbox cancelled:
...`. Remove both lines and restart afterwards.

## Troubleshooting

Logs: `journalctl -u sudarshan-alerts`. One line per state change (`state connecting -> connected`)
and one per alert (`order <id>: filled`); repeated problems at most once per 5 or 10 minutes.

- **`No OpenAlgo API key yet`**: generate one in OpenAlgo; the service picks it up within a minute.
- **`OpenAlgo's WebSocket proxy refused the API key`**: the key was regenerated; it is read again.
- **`OpenAlgo's WebSocket proxy is not reachable`**: OpenAlgo is starting or stopped; it retries.
- **`The API key is not sent ...: port ... is held by another user's program`**: something other
  than OpenAlgo listens on OpenAlgo's port. Find it with `sudo ss -ltnp`.
- **`No Telegram message: OpenAlgo's Telegram bot is stopped`** or **`... not linked`**: start
  the bot or link the owner's account on OpenAlgo's Telegram Bot page.
- **`The order book could not be read after the pause`**: OpenAlgo had no working Upstox login, or
  was busy; a pause longer than 10 s is then told to the owner as not checked.
- **`The alert record ... cannot be used`**: the state directory or the disk; alerts still go out.
- **`The OpenAlgo API key cannot be decrypted ...`**: OpenAlgo's pepper or salt changed (for
  example `upgrade/rotate_pepper.py`); restart the service.
- **No alerts while connected**: `/websocket/order` in OpenAlgo shows the same stream; if it is
  silent too, OpenAlgo's order adapter is not receiving from Upstox.

## Not verified yet (needs a trading session with real orders)

- Whether Upstox's Portfolio Stream Feed sends an update for every part fill, or only some.
- The status sequence of an SL order that triggers ("trigger pending", then "open"), and of a
  modify or cancel of one; the 3 s rule is built on OpenAlgo's mapping of those statuses.
- How a broker square-off appears (expected: a new MIS order filled near the square-off time).
- Upstox's rejection wording, shown verbatim after "Broker says:".
- The order book and trade book after a pause, against a real account (the fields are read from
  OpenAlgo's code and its tests, not seen live).
- A "trigger pending" that arrived again after the order had left it (a duplicate from a webhook,
  out of order) would start a new episode, and a second trigger line could follow.

## Market alerts (M10)

Price, % move, day high or low, VWAP and time alerts the owner sets on the Alerts page, judged
tick by tick on the price feed in this same service, and told on Telegram (and, with M10.7, in the app).
Two more kinds compare with the candles before now: an indicator (EMA, RSI) at a candle's close, and
the previous day's high, low and close; one watches an open position's profit or loss; two watch an
index's option chain, its put-call ratio and its max pain; one India VIX's rank in its own last year, and
one NIFTY's or BANKNIFTY's own IV in its (their own sections below).
On a futures or option contract there are three more kinds, judged on the feed's own figures
(`market/figures.py`, vectors in `tests/vectors/figures.json`): open interest up or down by a
percent, or one of the four build-up states (the price against the previous close with open
interest's move); an option's IV against a level; an option's delta against a level, typed without
its sign. Open interest change counts from the last figure this service saw near the close of the
day before, else from the first figure of today, and every message says which, with its time. An
IV alert needs `SUDARSHAN_FEED_IV_UNIT` (below). None of the three is judged at candle close. Each can
be set on a list too ("List alerts follow their list", below).
A volume spike (`market/volume.py`, vectors in `tests/vectors/volume.json`) is judged on the
feed's day volume on a stock or a contract, never an index, in one of two ways. The last 1, 5,
15 or 30 minutes against the mean of the six windows before them: it needs seven windows of this
session behind it, so its card says "Warming up until 09:50", and again after a restart or a
pause in checking. Or the day's volume against the mean of the last 20 complete sessions, which
this service reads from OpenAlgo's own `/api/v1/history` on 127.0.0.1 (`market/history.py`) from
09:05, each instrument once a session and one call a second; until that read succeeds the card
says "Waiting for the 20-day average" and nothing fires. A read that fails (no answer, no
earlier session in the answer, a row that cannot be read) is that instrument's alone and is
tried again after 5 minutes; when OpenAlgo does not answer at all the round ends there and every
instrument still due waits the same 5 minutes. Neither is judged at candle close, and the evening
replay check has no history, so it never tells a day's-volume alert.
Off until `SUDARSHAN_MARKET_ALERTS=on`; with it on, `SUDARSHAN_ORDER_ALERTS=off` stops only order
alerts, and the service exits only when both are off. A market setting it cannot use (a mistyped
switch, a limit out of range) keeps market alerts off with the reason on the Alerts page, and
never stops order alerts. Off touches nothing but one thing: on each start the service sends one
`DELETE /claims/sudarshan-alerts` to the feed on 127.0.0.1:5580, so keys an earlier run held are let
go. It only releases, never claims, and is harmless to repeat; if the feed does not answer it is
tried again after 5 s, 30 s, 2 min and 10 min. No price subscription, book, market.db writer or
other port is opened.

```
sudarshan-feed (one Upstox socket) -> ZMQ 127.0.0.1:5581 (ticks, __health__)
  -> market/feedlink.py: only the keys of Active alerts, claimed at the feed as sudarshan-alerts
  -> market/book.py and engine.py: the pure engine (golden vectors in tests/market_vectors.json)
  -> market.db through one writer thread: each fire once, under its claim
  -> market/lane.py: merged and paced behind the order alerts -> OpenAlgo /notify -> Telegram
```

- **The gate.** A value is judged only inside its segment's session on a trading day, with the
  exchange's status open (pushed by the feed as it changes), a feed connected, live and heard in
  the last 12 s, and the value fresh (5 s). A stock with futures closes by auction from 15:15
  (from 7 Dec 2026 from 15:30, still only a stock with derivatives; `sessions.py`): its print is
  told as the closing auction's. A stock without derivatives trades to 15:30 and keeps its usual
  close.
- **Pauses.** The feed down, unheard or silent on the whole socket for more than 10 s inside a
  session, or this service not running (from the last moment it was known checking), is a pause
  in market.db. A crossing first seen after one is told "seen after a pause"; one over a minute
  with Active alerts gets a line each way on Telegram.
- **Telegram.** Fills go first: market alerts take at most 12 messages a minute and no slot while
  an order alert waits, and a market alert not sent within 5 minutes is not sent late (the
  history keeps it). Lines still waiting at a restart go if they are under 5 minutes old.
- **Claims.** The service claims only what its Active alerts need, each key in the mode they need
  (bid and ask need full), renews every 10 minutes and again at once when the feed restarts. Off,
  it asks the feed to drop them.
- **The Alerts page's local API.** OpenAlgo's bridge reaches market alerts only on
  127.0.0.1:5582 (`market/api.py`): `GET /health` (counts, and whether market alerts are on: the
  page says "Switched off on the server" from it) and `POST /v1/<op>`, each body sealed under a key
  derived from OpenAlgo's pepper, good for 60 s and once, at most 64 KiB, for the owner only. A new
  or changed alert is checked, kept within the limits and claimed at the feed before it is saved
  (a refusal is said in words and nothing is saved), and reaches the engine only after market.db
  took it (`market/desk.py`). The API runs whenever the service does, with market alerts off too;
  a port that is taken keeps market alerts off, and order alerts carry on.
- **The bridge in OpenAlgo** (`blueprints/sudarshan_alerts.py`, two marked lines in `app.py`):
  `/sudarshan/alerts/api/*` for the Alerts page, each route behind the session, CSRF, the owner
  himself (a family viewer gets 403 everywhere, reads included) and a limiter. A new or edited
  alert takes its instrument key, tick size and expiry from the master contract, with an Upstox
  login only. It forwards through OpenAlgo's shared HTTP client with explicit timeouts (3 s, 10 s
  for a change of an alert, 12 s for the test) after checking who listens on 5582, and learns whether market
  alerts are on from the service's `/health`. It holds no thread, loop or scheduler. The list alert
  routes (`POST /api/groups`, `PATCH` and `DELETE /api/groups/<id>`, `POST /api/groups/sync`) are
  each route written out beside the others (the bridge is not generic over the service's ops), with
  the same checks and a limit of 30 a minute (60 for the sync a pushed list change makes); the page
  sets the group's ref, name, condition and delivery and never its members, and their waits are 10
  to 12 s because a group reads its list before it claims.
- **The app** (M10.7). A fire, a card that changed, the line under "Alerts", and a fire's Telegram
  delivery once it is sent or refused (for History) are pushed at once to OpenAlgo's
  `/sudarshan/alerts/internal/push` (sealed under its own key, every 50 ms, at most 50 items and
  128 KiB), which emits them to the Socket.IO room `sudarshan:alerts:owner` only: an open app joins
  it when its session is the owner's. The answer is the room's size, recorded as the app delivery
  ("Shown on 2 open screens", "No app was open"). A push is never retried; an app that reconnects
  reads what it missed. The room is closed (its sockets disconnected) when the owner's session ends:
  a logout, a forced logout (password change or reset) or OpenAlgo's daily expiry; the app
  reconnects and its join is checked again.

| variable | default | meaning |
|---|---|---|
| `SUDARSHAN_MARKET_ALERTS` | `off` | `on`: market alerts run in this service |
| `SUDARSHAN_ALERTS_HTTP_PORT` | `5582` | the Alerts page's sealed local API (127.0.0.1) |
| `SUDARSHAN_ALERTS_API_URL` | `http://127.0.0.1:` + the port above | OpenAlgo's `.env`: where the bridge calls the service; read only when it is plain http on this server. Leave it out unless the port above was changed in the service's file and OpenAlgo's `.env` cannot carry the same `SUDARSHAN_ALERTS_HTTP_PORT` |
| `SUDARSHAN_ALERTS_FEED_URL` | `http://127.0.0.1:5580` | the feed's HTTP API, loopback only |
| `SUDARSHAN_ALERTS_FEED_ZMQ` | `tcp://127.0.0.1:5581` | the feed's ZMQ, loopback only |
| `SUDARSHAN_ALERTS_PORTFOLIO_URL` | `http://127.0.0.1:5583` | the portfolio's API, loopback only: splits and bonuses, so a price alert set before one stops (below) |
| `SUDARSHAN_ALERTS_SCREENER_URL` | `http://127.0.0.1:5584` | the screener's API, loopback only: NIFTY's and BANKNIFTY's own IV of the last year (below) |
| `SUDARSHAN_MARKET_ALERTS_MAX_INSTRUMENTS` | `200` | instruments followed at once (the feed's quota is 300); an index with a put-call ratio or max pain alert counts as 43, one with an alert on its own IV rank as 11 |
| `SUDARSHAN_MARKET_ALERTS_MAX_ACTIVE` | `500` | Active alerts at once |
| `SUDARSHAN_MARKET_ALERTS_KEEP_DAYS` | `100` | days of history kept (never under 90). An alert that fired is also kept until the end of the April after its financial year, so the year's records pack lists the whole year (about 13 months at most) |
| `SUDARSHAN_ALERTS_MARKET_DAYS_FILE` | `/var/lib/sudarshan-feed/market_days.json` | MCX's and currency's days, as the price feed keeps them; read only |
| `SUDARSHAN_FEED_IV_UNIT` | not set | the unit Upstox's feed sends an option's IV in: `fraction` (0.185) or `percent` (18.5). Not set, an IV alert is refused when it is saved, with the reason on the form; nothing guesses the unit. Set it after reading one option's IV on a trading day, then restart the service ("The IV unit", below). `/health` names it (`feed_iv_unit`) |
| `SUDARSHAN_MARKET_ALERTS_REPLAY` | `0` | tests only: trust a replay's health and judge on its ticks' clock (`python -m sudarshan.feed.replay`) |

### Switching market alerts on

The release ships the switch off in the service's own settings file: the deploy makes
`/etc/sudarshan/alerts.env` (root:sudarshan 640) from `sudarshan/ops/deploy/alerts-env.conf` with
`SUDARSHAN_MARKET_ALERTS='off'`, and never changes a value the owner set there. OpenAlgo needs no
setting and no restart: the Alerts page asks the service whether market alerts are on.

On the day, outside market hours (the restart stops order alerts for a few seconds):

```bash
sudo grep -n '^SUDARSHAN_MARKET_ALERTS=' /etc/sudarshan/alerts.env      # shows 'off'
sudo sed -i "s/^SUDARSHAN_MARKET_ALERTS=.*/SUDARSHAN_MARKET_ALERTS='on'/" /etc/sudarshan/alerts.env
sudo systemctl restart sudarshan-alerts
curl -s http://127.0.0.1:5582/health | python3 -m json.tool   # "market_alerts": "on", "market_state": "running"
journalctl -u sudarshan-alerts -n 20        # "market alerts running (0 alerts checking)"
```

Then, in the app: the Market alerts page (profile menu) says "Market closed · checks from 09:15" under
its title instead of "Switched off on the server"; the settings button's test sends one line to
Telegram and one toast to the open app, and History shows both as sent. Set one alert and look at
its card. To go back: the same lines with `'off'`; alerts and history stay in `market.db`.

On the first trading day: before 09:15 the line reads "Market closed · checks from 09:15", and
"Watching · Real-time" from the open. Keep one alert each on a cash stock, an index and a future,
with levels close to the price, and see each on Telegram once, as a toast in the open app, and in
History with its Telegram and App marks. A time alert at 09:20 shows the feed's own trades. Cash
and index alerts stop at 15:30 (a stock with futures then says "Closing auction · price at about
15:40"), F&O alerts check until 15:45, and an index's closing value may still be told until 15:45.
In the evening the replay check below, run on the day's recording with `--all`, should print the
same fires as History, except a day's-volume alert, which never appears there.

**The IV unit**, once, before the first IV alert (no other alert needs it). On a trading day, keep
one alert that makes the feed follow an option with its figures (an open interest or delta alert
on any option does), then read the IV the feed holds for each option it follows, during market
hours or after the close the same evening:

```bash
sudo sed 's/^/Authorization: Bearer /' /etc/sudarshan/feed-clients/sudarshan-app | curl -s -H @- http://127.0.0.1:5580/snapshot/all | python3 -c 'import json, sys; [print(k, t["iv"]) for k, t in json.load(sys.stdin)["ticks"].items() if k.startswith(("NSE_FO|", "BSE_FO|")) and (t or {}).get("iv")]'
```

Each line is an option's key and its raw IV. A figure under 1 (such as `0.1852`) is `fraction`; one
such as `18.52` is `percent`. No line means the feed follows no option with its figures yet. Then,
outside market hours (the restart stops order alerts for a few seconds), add the unit you read
(`fraction` here) and restart:

```bash
echo "SUDARSHAN_FEED_IV_UNIT='fraction'" | sudo tee -a /etc/sudarshan/alerts.env
sudo systemctl restart sudarshan-alerts
curl -s http://127.0.0.1:5582/health | python3 -m json.tool   # "feed_iv_unit": "fraction"
```

If the file already holds a `SUDARSHAN_FEED_IV_UNIT` line, change that line instead. From then an
IV alert is accepted when it is saved.

`market.db` lives beside `alerts.db` in the state directory (directory 700, file 600) and is
migrated by the service itself at start. To see its version without touching it:

```bash
cd /opt/sudarshan/apps/openalgo && sudo -u sudarshan .venv/bin/python -m sudarshan.alerts.market.migrate --status
```

Any evening, what market alerts would have told on a day the feed recorded, offline: it reads
market.db and openalgo.db only, sends nothing, and prints each fire with its time and words. It
writes nothing in OpenAlgo's directory either: OpenAlgo's database module it reads the master
contract with loads no .env and logs to its own temporary directory, as the service's does. Its
clock is the recording's, its gate the calendar's, and each alert starts the day fresh, so compare
it with the day's History:

```bash
cd /opt/sudarshan/apps/openalgo && sudo -u sudarshan .venv/bin/python -m sudarshan.alerts.market.check \
    /var/lib/sudarshan-feed/ticks/$(date +%F).jsonl.gz --openalgo-db db/openalgo.db --all
```

`--all` judges the Paused and Stopped alerts too, as if Active. Without it, an alert that fired
once today and so stopped is left out, and its fire with it. With it, an alert that was already
Paused or Stopped this morning can print a fire History does not have: leave those out when you
compare. A day's-volume alert never appears there: the check reads no history, so it has no
20-day average to judge against. Nor does an indicator, or a break of the previous day's high or
low: the last line says how many alerts it could not judge for that reason.

A record that cannot be opened turns market alerts off with a line in the journal; order alerts
carry on. A record from a newer release (after a rollback) does the same until that release is
back.

### Time alerts (M10.2 type 9)

At a clock time on trading days, or on the instrument's expiry days, a time alert says the last
trade with its own time, the change on the day and today's high and low ("Alert: 09:20 NIFTY:
25,901.20 at 09:19:59, up 0.10% on the day · today's high 25,940.10, low 25,812.35 (index)"). It
has no price condition and reads no positions (`market/timed.py`).

- **Its reading** is the feed's own trades (the alerts' claim, in full mode for the day candle),
  judged 5 s after the time on the last trade made before it: no REST, no timed read.
- **Expiry days** are the dates in the contract list's NFO and BFO symbols, by underlying, read
  with the closing-auction list (at start and after 09:00, a failed read tried again every 5
  minutes, the last good one kept); a contract's own expiry day for a contract. An underlying with
  none is refused once the list has been read.
- **Special days** keep the clock time; a time outside that day's session is not sent, and the card
  says so. A time missed while the service was down is sent up to 5 minutes late, marked late;
  after that it is not sent, and the card says so. Set or changed after today's time, it starts
  the next day.
- **Figures withheld**: with the feed down ("prices not shown"), with no trade today, and in a
  stock's closing auction or a segment the exchange closed (its last trade only, with its time).
- A time alert is set on one instrument only, never on a list. An older release skips a time
  alert's row (it cannot read the kind), so a rollback is safe.

### Indicator alerts (M10.2 type 3)

The price crossing an EMA, an EMA crossing a longer one, or the RSI crossing a level, above, below
or either way, on 5, 15 or 60-minute candles or the day's (`market/kinds/indicator.py`, the figures in
`market/indicators.py`, vectors in `tests/vectors/indicators.json`). It is judged only when the
candle closes, never inside it, and a crossing is a chart's: this close strictly past the line, the
close before it not. "Alert: NIFTY EMA 9 crossed above EMA 21 on the 15-min candle: EMA 9 25,903.15,
EMA 21 25,899.40, close 25,910.00 (10:15 to 10:30) (index)".

- **Its candles** are made from the ticks the alert already gets, counted from 09:15 (the last
  60-minute candle is 15:15 to 15:30). A stock's closing-auction price closes its last candle, as an
  index's closing value does, so that candle is told when the price comes, up to 15:45.
- **The candles before** come from OpenAlgo's own `/api/v1/history` on 127.0.0.1
  (`market/warmup.py`, `market/past.py`): five times an EMA's length, ten times an RSI's. One read
  an instrument and candle size: each trading day from 09:05, at once for an alert set later or a
  service that started again, and after a pause in checking, since what traded inside it was not
  seen. One call a second, in turn with the daily volumes, and never on a timer. A read that fails
  is tried again after 1, 2, then 5 minutes and more.
- **Waiting.** Until enough closed candles are there (three times an EMA's length, five times an
  RSI's; one more than the length for an instrument listed since) the card says "Waiting for enough
  candles", with how many it has, and nothing fires. A stock whose last close in the history is
  more than 5% from today's previous close (a split or a bonus the history was not adjusted for) is
  not checked that day, and its card says so.
- **A pause.** A candle a pause touched is not judged, and the card names it; the next candle is
  compared with the last one judged, and its message says it was seen after the pause.

To compare one with a TradingView chart: open the same symbol on the same exchange, at 5 minutes,
15 minutes, 1 hour or 1 day, in the regular session. Add EMA with the alert's length and source
"close", or RSI with its length and source "close" (its smoothing line is another figure). Read the
value on the candle the message names ("10:15 to 10:30"), after it has closed. Both work the same
way: an EMA's first value is a simple average and RSI smooths Wilder's way. These differences are
normal: a few hundredths of a percent on a long EMA, since the chart starts from an older candle; a
day's last candle, where a chart may leave out the closing auction's price; and the days after a
split, when the chart is adjusted before the history is. For any other, keep the symbol, the
candle's time and both figures: the check above, given that day's recording, shows what was judged.

### The previous day's high, low and close (M10.2 type 2b)

The price breaking the previous session's high or low, or crossing its close
(`market/kinds/prev_day.py`, vectors in `tests/vectors/prev_day.json`), once a day unless another
frequency is picked. The previous session is the one the calendar gives: Friday on a Monday, the day
before a holiday after it, and a Muhurat evening too, which is a day candle on a chart. After a
session the calendar does not list (a special Saturday missing from the day files) the level is
still the newest day candle's, and the words name that candle's own day ("Sat 12 Dec's high"),
not the calendar's older one.

- **The high and the low** are that day candle's, read from the same history from 09:05, once a day
  for each instrument. Until it is read the card says "Waiting for the previous day's candle" and
  nothing fires; then the alert's own page says "Today's level: ₹812.40, yesterday's high". A
  contract that did not trade in that session has no such candle, so its alert waits all day.
- **The close** is the feed's previous close, the figure behind every "change on the day" in the
  app. It comes with each tick and needs no reading.
- **What is a break.** Equal is not one. An open beyond the high or the low is told ("SBIN opened
  above yesterday's high ₹812.40"). One broken before the alert was set, changed or resumed that
  day is not told until the price has been back inside. For the close, the day's first trade only
  says which side the price starts on.
- **Late.** When the candle could be read only after the open, or market alerts were not running
  then, the message says from when it was checked, or names the pause.
- A stock more than 5% away from its last close in the history (a split, a bonus) is not checked
  that day, and its card says so.

### One position's profit or loss (M10.2, D9)

"NIFTY 29 DEC 26000 CE position at a profit of ₹5,000 or more", "... at a loss of ₹2,000 or more"
(`market/kinds/position.py`, the figure and the position in `market/held.py`, the reads of the books in
`market/positions.py`, cases in `tests/vectors/position.json`). Set from an open position's own sheet
("Alert on profit or loss") or from the Alerts page, once or once a day.

**What is judged.** The figure the Positions page shows for that position's own row: the book's own
profit or loss, moved by what the price has done since the book was read (`books/prices.ts`; the phone's
tests run the same cases through the page's code). What was booked on the row today is in it, as on
the page. **On which value, of which time.** The last trade of the contract, at its own time, through the
same gate as a price alert (a stock's closing auction price too); the row is that of the last read of
the books that settled, which the alert's sheet names: "Read at 10:42: long 65, a profit of ₹3,120.00 at
₹98.40". When a read of the books settles, the last trade of today's session is judged once more on what
it says: after an own fill in a quiet contract no other trade may come for minutes. So a level already
reached when the alert is set is told at once, and the form says so first.

**When the books are read.** Through OpenAlgo's own API on 127.0.0.1, only while such an alert is
Active and the order stream is up: at the start, on a new day, when the stream comes back, a second
after a fill (a burst as one) and again until the books show it, and every 15 seconds from ten minutes
before the open to the close, the positions alone. A price is never read. The 15 seconds are for a fill
that nobody hears: OpenAlgo's own stream from Upstox can be reconnecting while the service's link to
OpenAlgo is up. So two reads are compared by all that a fill moves (the quantity, the average price, what
was bought and sold today, the figure booked), and any difference reads the orders and the trades too.
Until then, at most 15 seconds, the alert is judged on what was held before that fill.

**When it is not judged, and what the card says then:**

| the card | when |
|---|---|
| "Waiting for your positions to be read" | before the day's first read, or the service's |
| "Reading your position again after an order" | from a fill of the contract until the books are read again |
| "Waiting for your positions to show your last order" | the books were read and one of them lags the fill |
| "Not checking: what you hold could not be worked out from the order book ..." | a fill quantity Upstox left out, or rows that do not add up |
| "Not checking since 10:32: your positions could not be read ..." | two reads failed; a row with nothing traded since is used for 1 minute first |
| "Not checking: your positions do not list this one now ..." | the row is missing and no order closed it; for 2 minutes of the session, then the alert ends |
| "Not checking: the app is in Analyze mode, so your Live positions cannot be read" | the alert is on a Live position |
| "Not checking: this alert is on a sandbox position and the app is in Live mode" | the other way round; it is seen within a minute of the switch |
| "Not checking: order updates are reconnecting ..." or "... order alerts are switched off ..." | a fill would not be heard |
| "Not checking: no average price came with this position ..." | its figure cannot be followed |

**When it ends.** An alert is on one position: one contract in one product, in the book it was set in,
for as long as it is never flat. Adding to it or closing a part keeps it. It stops, and its card says
why, when the position is closed (by any way: Exit, the Upstox app, a square-off), when it is turned to
the other side, when it was closed and opened again (also between two reads, or while the service was
down), when it is no longer listed and no order closed it (converted to another product, or moved to
holdings), and at the contract's expiry. When enough was traded to have closed it and nobody heard in
which order, it stops too: an alert never carries over to what may be a new position. One last seen on
an earlier day says only what can be known: "after 15:05 on 28 Dec it was squared off, or converted to
another product". Telegram says so when something is still held ("Alert ended: ... It watches nothing now;
set it again if you still want it."), and once for a close no order update told of ("... Position closed;
no order update came for it."); a close that was heard is told by the order alerts. Resume and Restart
set it on what is held then, or refuse in words.

What it last knew of its position (the quantity, and what was bought and sold in it that day) is in
market.db (`alert_position`, step 4). A list alert cannot be one of these, and the evening replay
check does not judge them: a recording has no positions.

### Put-call ratio and max pain (M10.2, D9)

"NIFTY put-call ratio of the 21 strikes nearest the money crosses above 1.20", and "NIFTY max pain ...
moves to another strike and stays there for 3 minutes" (`market/kinds/pcr.py`, `market/kinds/max_pain.py`;
the chain in `market/chain.py`, its window and figures in `market/strikes.py`, what is followed in
`market/chains.py`, cases in `tests/vectors/chain.json`). On NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, SENSEX
and BANKEX, always the nearest expiry; never on a list.

**On which value.** The open interest of the calls and the puts of the 21 strikes nearest the money: 42
options, followed on the price feed in `option_greeks` mode. The window, when it is placed again, the
ratio and max pain are the screener's own functions (`screener/universe.py`, `chains.py`,
`options.py`), so a screen and an alert on the same strikes agree. It is not the whole chain's: the
option chain page counts every strike it has loaded, so its PCR and max pain can differ, and every
sentence of these alerts says "of the 21 strikes nearest the money". A strike where one side has no
open interest is left out on both sides, and the sentence then counts those that are in.

**Of which time.** Once a second inside the index's session (09:15 to 15:30), all 42 figures as they
stand that second; at candle close (the ratio only), the candle's last reading. The alert's sheet (tap its
card) says the last one: "Put-call ratio 1.12 at 10:42, strikes 25,500 to 26,500, expiry 29 Dec". No price is asked for
over REST, but for the feed's own snapshot of an option it followed already.

**When it is told.**

- *Put-call ratio:* when it reaches the level or goes past it from the other side. The day's first
  reading only says on which side it stands, so nothing is told for where it opens. While the ratio stands
  past a level it had passed at such a first reading (the open, the strikes placed again, the alert just
  set), the card says so: "Above 1.20 since these strikes were first read at 09:15: that is not told. It
  alerts when it comes back and crosses again". The form says it before.
- *Max pain:* when it has stood at another strike for 3 minutes without a break, against the strike it
  stood at before for as long: "NIFTY max pain moved from 26,000 to 26,100: it has stood there since
  10:42". A flicker to the next strike and back is not told, nor one that walks on.
- *The money moves.* The window stays until the index is within three strikes of its outermost one (for
  NIFTY about 350 points from where it was placed), then it is placed again around the index. Figures of
  other strikes are another number, so nothing is ever told for the change itself: the next reading only
  says where it stands, and max pain's 3 minutes start again. The sheet says from when the new strikes are
  followed. The same when a strike gets its first open interest.
- *Expiry day:* the chain is that day's until 15:30, and the next trading day it is the next expiry's.
- *A stretch it was not checked in* (the feed away, this service restarted, an option without a figure) of
  more than 10 seconds: a crossing first seen after it is told as "seen after a pause", with the times;
  max pain's 3 minutes start again; a candle whose close fell into it is not judged, and the card says
  which. The strikes and the strike max pain stood at are in market.db with the alert's state
  (`alert_state.base`, no new column), so a restart goes on from them while the index is still inside
  that window.

**When it is not judged**, and what the card says. Upstox sends an option only when something in it changes,
so one that has sent a frame since it is followed may be silent for 10 minutes while the feed is unbroken
(`chain.QUIET_MS`); IV and delta alerts keep their own bounds.

| card | when |
|---|---|
| "Looking up the options nearest the money" | the contract list is being read |
| "Not checking: the options of this index could not be read from the contract list. ..." | it could not be read, is being downloaded or lists none; read again every 5 minutes |
| "Waiting for a fresh price of the index, which picks the strikes" | no trade of the index today, or none for 2 minutes |
| "Waiting for 12 of the 42 options nearest the money to send their figures" | after the window is placed (an option that stays in it has been followed all along; the feed's snapshot of one it followed before counts for 2 minutes), and after a pause of the feed: each option must have sent since |
| "Not checking: 1 of the 42 options nearest the money has sent nothing for 10 minutes" | a sum without it would be another figure, not a move |
| "Not checking: 6 of the 21 strikes nearest the money have no open interest yet" | more than 4 of them |
| "Not checking: the price feed cannot take 42 more options now. ..." | the feed refused them; every other alert's instruments are claimed without them, and it is asked again every 10 minutes |

**The limit.** An index with such an alert counts as 43 instruments (itself and its 42 options) against
`SUDARSHAN_MARKET_ALERTS_MAX_INSTRUMENTS`, from the moment it is saved; the form says so before that. A
second alert on the same index adds none. The evening replay check does not judge them: a recording has no
contract list.

### Alerts that cannot be judged (M10.2, D9)

The market is open, the price feed is up, and still an alert has nothing to be judged on: the app is in the
other mode, its position's books cannot be read, one of an index's options is silent, its earlier candles
are not there (`market/unjudged.py`). Three places say so:

- **The card**, at once and with the reason.
- **The page's head line**, at once: "Watching 5 · not checking 1", never "Watching · Real-time" alone while
  a card says that its alert waits. The dashboard's Alerts card shows the same line.
- **Telegram**, after 5 minutes of it in the session: "Not checked: 2 alerts on NIFTY 29 DEC 26000 CE since
  10:00 IST: the app is in Analyze mode, so your Live positions cannot be read. You are told once when they
  are checked again.", and once more when they have been judged again for a minute. One message for one
  cause, naming how many alerts it holds up, and at most one such pair per cause a day; a later stretch
  stands on the cards and in the head line only. An index's option chain is a cause of its own, and reasons
  that turn into each other (a position being read again, then lagging a fill) are one. What was told, and
  the second messages still owed, are in market.db (`meta`, no new table), so a restart repeats none.

The 5 minutes count only inside the alert's own session with the feed up: a pause of the feed has its own two
messages. Nothing is told, on Telegram, of a reason with nothing missing: no trade or no bid yet today, a
volume spike's warming up, a level the price cannot reach today. `/health` gives the whole minutes of today's
session each index's chain could not be judged (`chain_unjudged_minutes`; `NIFTY IV` for its own IV), for
the first weeks of these alerts.

### IV rank: India VIX in its last year (M10.2, D9)

"INDIAVIX rank in its last year crosses above 80", or its percentile (`market/kinds/vix_rank.py`, cases in
`tests/vectors/vix_rank.json`). On India VIX only.

**On which value.** The rank is where India VIX sits between the lowest and the highest close of the year,
0 to 100; the percentile the share of the year's closes that were below it. Both are the whole numbers the
IV tab shows, worked out step for step as it does (`frontend/src/sudarshan/options/volContext.ts`; the
tests run that file's own cases). The year is the closes of the last 252 sessions before today, from India
VIX's day candles in OpenAlgo's history, read from 09:05 each trading day, or at once for an alert set
later (`market/warmup.py`); at least 60, and every message says how many and from what to what.

**Of which time.** Every value India VIX sends between 09:15 and 15:30, at its own time, and its closing value
after 15:30 as the day's last. The year stands for the whole day, so the level is a range of India VIX
itself, and the alert's sheet says it: "Rank 80 today: 18.42 or more · of its last 252 sessions (10.12 to 22.40)".

**When it is told.** When it crosses the level. The day's first value is compared with yesterday's close, both
against today's year, so an open past the level is told ("rank opened above 80") and a year that moved
on by a day never makes a crossing of its own. Set, changed or resumed inside today's session with India VIX
past the level, it waits for it to come back and cross again. Read only after the open, or after a pause, the
message says from when it was checked, or names the pause.

**When it is not judged**, and what the card says: "Waiting for India VIX's daily closes of the last year"
until they are read (a read that fails is tried again after a growing wait); "Not checking: India VIX's
history has 41 daily closes, and its place in the year needs 60"; "Not checking: India VIX's closes of
the last year are all the same, so it has no rank".

### IV rank: NIFTY's and BANKNIFTY's own (M10.2, D9)

"NIFTY IV rank in its last year crosses above 80", or its percentile (`market/kinds/iv_rank.py`; the year and
the words in `market/ownyear.py`, what is followed in `market/ivs.py`, today's IV in `market/ivstrikes.py`,
cases in `tests/vectors/iv_rank.json`, which the phone runs too). On those two only: theirs is the IV the
screener's closing record keeps.

**On which value.** The mean of the at-the-money call's and put's IV of the nearest month-end expiry at least
two sessions away: the figure the record measures at 15:25, on the same expiry and by the same functions
(`screener/record.py`, `options.py`), so like is placed among like. The five strikes nearest the index are
followed, ten options, and placed again when the money reaches the outermost one. The feed's unit does not
matter here: an index's IV is never under 3% nor over 300%, so a figure up to 3 is read as a fraction
(`record.hundredths`), and `SUDARSHAN_FEED_IV_UNIT` is not needed.

**In which year.** The last 252 sessions before today that the record holds an IV of. It began when it was
switched on, so the screener works out the days before from Upstox's closing prices (`screener/history/`,
README there). The two kinds of days are never taken for one: every sentence says how many sessions the
place stands on and how many of them were worked out: "of its last 126 sessions (9.80% to 21.40%), 120 worked
out from closing prices". The service asks the screener on 127.0.0.1:5584, sealed under a purpose of its own
that opens that one read (`SCREENER_ALERTS_API_INFO`, the op `iv_year`: public figures, nothing of the
owner's), at start, each day from 08:35, every 10 minutes while it cannot be had, and when an alert is
being set; the last answer serves three days at most.

**It cannot be set under 60 sessions.** Save is refused with how many there are and from when it can be: "NIFTY's
own IV rank needs 60 sessions of its IV, and 8 are kept so far. One is added each trading day, so it can be set
from Wed 10 Mar 2027.", and, while the screener still has days to read, that the evening may bring it forward.
The same when the record is switched off. The form says where the IV stood at the last record, and the IV the
typed level stands at today.

**Of which time, and when it is told.** As the put-call ratio: once a second inside the index's session, or at
candle close on the candle's last reading. The day's first reading, and the first after the month-end or the
year changed, only says on which side it stands, and the card says so for as long as it stands past the level.
The strike at the money moving with the index is no such change.

**When it is not judged**, and what the card says: "Waiting for the call and the put at the money to send their
first figures" (after they are followed, and after a pause of the feed); "Not checking: the call or the put at
the money has sent nothing for 2 minutes" (shorter than the ratio's 10: an IV moves with every tick of the
index); "Not checking: Upstox gives no IV for the call or the put at the money now"; the year's reasons, as at
Save; the contract list's and the feed's, as the ratio's. An index counts as 11 instruments with it.

### A price alert after a split or a bonus (M10.2)

A price level set before a split or a bonus is another price's: after a 1:2 split a share that closed
at ₹2,900 opens near ₹1,450, and "crosses below 2,800" would fire on nothing. So a price alert on an
NSE or BSE share (`market/splits.py`) stops itself, Active or Paused, and its card says why: "RELIANCE
was split 1:2 on 5 Jan; this alert was set before it. Set its level again, or restart it to keep this
one". The owner gets one line on Telegram a share. There are two checks:

- **In the morning, from the portfolio.** It reads Upstox's corporate actions each night for the
  shares the owner holds, has traded, keeps in a tab or on a watchlist. This service asks it on
  127.0.0.1:5583, sealed under a purpose of its own that opens nothing else
  (`PORTFOLIO_ALERTS_API_INFO`, the op `splits`), at start and each day from 08:05, and again every 10
  minutes while it cannot be had. An alert last set, changed or resumed before the ex-date stops on
  that morning, before the open. This needs `SUDARSHAN_PORTFOLIO_INSIGHTS=on`, which is what makes the
  portfolio read them; without it only the second check works. No new call leaves this server.
- **At the first trade, from the feed.** When today's previous close is more than 9% from the last
  price the alert saw in the last half hour of the session before, the exchange has adjusted it. The
  alert stops before it is judged, and its words give both prices: "It last saw ₹2,900.00 and today's
  previous close is ₹1,450.00, as after a split or a bonus. ...".

A % move counts from the adjusted close by itself, and an indicator or a break of the previous day's
high is not judged on a day its history does not match. A future's or an option's own contract is
adjusted by the exchange and is not covered: look at its alerts on the ex-date.

### MCX and currency (M10.2, D10)

An alert is set on a future or an option of MCX (`MCX`) and of the currency markets (`CDS`, `BCD`) as on
any contract, and watched for the whole of that market's session, also after NSE has closed, on Telegram
and the phone like every other. Every kind that makes sense there: price (last, bid, ask), % move, day high
or low, VWAP, the previous day's high, low and close, EMA and RSI, volume, open interest, IV and delta, a
time. Not there: the put-call ratio, max pain and IV rank (an index of NSE's or BSE's), and a position's
profit or loss (how Upstox counts a lot of theirs is not checked; the refusal says to set a price alert).

**Until when** (`market/evening.py`, cases in `tests/vectors/evening.json`). MCX from 09:00 to 23:30, and to
23:55 while New York is on winter time; mentha oil and cardamom to 17:00, cotton, kapas and crude palm oil
to 21:00; currency from 09:00 to 17:00, a cross-currency pair to 19:30. Candles are counted from 09:00. The form
says it: "MCX trades until 23:55." A contract whose hours are in doubt has the longer ones.

**On which days.** Their own, never NSE's: Upstox's calendar, which the price feed reads once a day and keeps in
`/var/lib/sudarshan-feed/market_days.json` (`sudarshan/feed/README.md`, "MCX and currency"). The alerts read that
file, so an alert is judged by the calendar the socket is held by. Friday 25 Dec 2026: NSE closed, MCX from
17:00 to 23:55, and Monday's gap, "yesterday's" high and open interest count from that evening. An evening
alone may leave no day candle in the history: the previous day's level is then the day before it, and
the words name its day. Until the list is read, NSE's trading days stand in; `/health` (`other_markets`) and
the form say so.

**Nothing of it without such an alert.** NSE's sessions stay in the table the screener, the journal and the portfolio
read too (`sessions.SEGMENTS`), which does not hold these segments; `clock.Market` is given theirs only while an
alert on one of them is held.

**Currency is counted finer.** Its prices move in 0.0025, so the engine counts them in ten-thousandths of a rupee
(`grain.per_rupee`) and the words have four decimals (₹84.2575; EURUSD 1.0850, with no rupee sign). Everything
else is counted in paise as before: a stored row, a fire's record and the golden vectors of an NSE or BSE
alert are what they were. The record's `value_paise` and `level_paise` are empty for a currency fire (paise could
not hold it); `value` and `level` have it in words.

**An evening alert never goes quiet without saying so.**

- *A silence of prices* is usual there, so it is no pause: the feed says when a frame of any kind last came (its own
  pings are answered every 20 s). Nothing for 45 seconds, or a feed that is down, is a pause, dated back to
  the last frame: "Market alerts paused since 20:14:05 IST: the price feed is reconnecting." after a minute,
  the card at once, and a crossing first seen after it says so. In NSE's hours NSE's rule stands (10 s).
- *A socket that answers but went deaf* is found by the feed within two minutes on a busy contract and
  within 15 on any (its watchdog).
- *An install or a backup in the evening* (from 16:00; 16:30 and 22:30) restarts the feed and the alerts, and both
  come back by themselves within a minute. The side the price stood on is in market.db. The first frame the
  feed sends of the contract is its last trade, so a level crossed inside the gap is judged on that first price, and
  told once: "crossed above ₹1,31,000.00: now ₹1,31,050.00 (MCX) (seen after a pause in market alerts, 20:00
  to 20:03)". One crossed and crossed back inside the gap is not seen; the message about the pause says that.
- *Night hours* (`SUDARSHAN_ALERTS_NIGHT_HOURS`) hold back only those of TRINETRA's messages that can wait. A market
  alert goes at once at any hour. A list alert's lines keep the way picked for it: the first at once, those that
  follow in one message a few minutes later.

**On the phone.** The form's search offers MCX and currency contracts beside NSE's and BSE's, each result in words over
two lines ("GOLDM 131000 CE", "MCX · 5 Feb 2027"; `FoundRows.tsx`), and under the picked one it says until when that
contract trades and what is not known of its calendar. Of the kinds a contract of NSE's has, only "Profit or loss" is
not among the choices. An hour's volume window, too long for a day of NSE's, can be picked. In the page's state, `markets`
has those words by exchange (`words`, `open`, `calendar`, and `own` for contracts with other hours), and `segments` a line
of its own for such a contract (`MCX_FO+farm`), which its alert names as `session`.

The feed does not record these segments, so the evening replay check judges no alert on them.

To confirm on the first live read: the mode a contract's price, volume and open interest come in; the
stamp of MCX's day candle and that its 60-minute candles start at 09:00; the status Upstox gives `MCX_FO` in
the evening; and whether an expiring currency contract stops before 17:00 (NSE's specification is said to
have it at 12:30): its alert ends at the session's close until then.

### Adding a kind of alert

Each new kind is one small module on each side, so two can be built without touching the same lines:

1. `market/kinds/<name>.py` with the names `kindbase.KindModule` lists (its check and defaults, its
   edges, its words, what it reads first), and one line in `MODULES` (`market/kinds/__init__.py`).
   It takes nothing from the engine but the state and the frame, and does no I/O.
2. Its golden vectors in `tests/vectors/<name>.json`, run on the engine and as a recording
   (`check.judge_day`), and its own test file.
3. On the phone: the kind and its params in `frontend/src/api/marketAlerts.ts`, its part in a module
   with one line in `kinds.ts`, and its fields in a component with one line in `KindFields.tsx`. The
   type check fails until all are there.

A kind that only some instruments have says so itself: `Kind.refuses(symbol, segment)` answers why
an alert cannot be set there, in the owner's words, and None where it can (`pcr`, `max_pain`,
`vix_rank` and `iv_rank` do). The service refuses it on every way in; on the phone the part's `off` gives the same
words, and `rare: true` keeps the kind out of the row of choices for every other instrument.

A release that does not know a kind skips its rows and leaves them as they are, so a rollback is
safe.

### List alerts follow their list (M8.14)

A list alert (a group of alerts, one per symbol of a watchlist) keeps its members equal to the
list's. The desired members come from OpenAlgo's sealed members route (`market/members.py`: the
seal and the loopback call in one small module, the contract in its docstring, a stub in the tests
until the route is built). `market/groups.py` decides, purely, what to add, remove and keep; the
desk (`sync` in `desk.py`) translates: it asks the route outside the change lock, then claims the
new keys at the feed in one request, and writes the adds, the removes and the group's words in one
transaction. A removed member's key is released at the feed only when no other alert holds it.
A sync runs on the `group_sync` op (the watchlist page calls it at once when its push names a
list that has a group; the op takes `ref` or a group `id`), on the first clock tick of each day
and at the service start (the morning build), when a current-month future's end passes, and as a
backstop once a minute inside a session when the lists' version differs from the group's. These ride on
the existing one-second clock job: no timer of their own, and one sync task at a time, cancelled
with the other jobs at a stop. When the watchlist feature is switched off the route answers `off`
and the group freezes with its last members and the card's words, never an error and never an empty
list; a deleted list stops the group; a route that cannot be asked changes nothing. A list that
outgrows the 200 instruments or 500 Active alerts is covered in list order as far as both allow.
A group remembers the list's own identity (`list_key`, OpenAlgo's `created_at` text for the list,
taken at creation from the members route's answer): OpenAlgo gives a deleted list's id to the next
list made, so when the route's value differs from the stored one the sync stops the group with the
deleted-list words and never follows the other list (review M4). A sync whose adds do not fit the
limits (its numbers were stale) still applies every removal, then plans once more on fresh numbers
(review L13).

The group ops (A5) are the owner's way to make and change one, all through the API's sealed
channel: `group_add`, `group_edit`, `group_pause`, `group_resume`, `group_delete`, beside
`group_sync`. `group_add` takes a ref (an own list, a section of one, a built-in list or a flag
list; a ranked list is refused with "A ranked list changes with every read. Set the alert on a list
or a built-in list instead."), the kind (`groups.KINDS`: a % move, a day high or low break, a VWAP
cross, a volume spike, an open interest change or build-up, a break of the previous day's high or low
or a crossing of its close, and an option's IV or delta against a level, one for all the list's options; a
price level is per symbol, and the other kinds are set on one symbol), the usual condition fields, a name and the delivery. It reads the list first,
claims the keys at the feed, then writes the group and its members in one transaction that checks
both limits, so two groups made at once cannot both take the last room. It answers both numbers
either way: "This alert needs 24 instruments and 24 alerts. In use now: 150 of 200 instruments and
310 of 500 Active alerts. It fits." or "It does not fit: it needs 180 alerts and 140 of the 500 are
free. Nothing was made." (409, code `limit`, never partly made). `group_edit`, `group_pause` and
`group_resume` apply to every member in one transaction, each from the group's version; a resume
and a changed condition add Active alerts and are held to the limits in the same way ("Nothing was
changed."); an edit or a resume then follows the list at once. `group_delete` removes the group and
its members together; their history stays. A list that is switched off, deleted or not answering
makes nothing, in words. The state answer carries `groups` (each group's card: its fields, its
words and its member count) and `groups_by_ref` (`{ref: [group ids]}`, which the watchlist page
reads to call `group_sync` for a pushed ref); each alert row carries its `group_id`; a push carries
changed group cards and `removed_groups`.

A row the kind has no figure for is left out before the limits are looked at, so it takes no room of
one that can be followed, and the card counts it with its reason: "Indices have no traded volume and
are left out: 2." (volume, VWAP), "Only futures and options have open interest; the other rows are left
out: 10.", "Only options have IV and delta; the other rows are left out: 12.". A list that gives no alert at
all is refused in the same words. An IV alert on a list is refused until `SUDARSHAN_FEED_IV_UNIT` is set, as
one on a single option is. What each option is judged on, when, and what its card says while it is not are
those of a single option's alert (above): the list's ATM and strike rows, which change contract during
the day, are left out for these kinds too. The previous day's high or
low and the day's volume read each symbol's history once in the morning, one call a second, so on a
list of 180 they are ready within about 3 minutes of 09:05 (6 for both).

On Telegram a list alert goes as its form says. `first_then_digest`: the first symbol's alert at once,
and those that follow within `digest_min` (5 minutes) of it as one message under the list's name and
check; `each`: every one as it fires. The runtime reads the group when it tells a fire
(`_digest_of`), so an edit counts from the next one, and `market/lane.py` keeps the window. The app
shows each at once either way.

Until the members route is built the client meets a 404 and says nothing to anyone: the sync
changes nothing, the log gets one INFO line in five minutes, and the group's card carries `follow`:
"The list could not be read just now, so this alert keeps its last 24 symbols and asks again in a
minute." The runtime builds its members client from `members_fernet`, which the service derives from
the pepper under `WATCHLISTS_INTERNAL_INFO`.

The morning build runs on the first tick of a day, before the day's contract master is loaded
(about 09:00), so a current-month future would resolve against yesterday's. The runtime already
knows when it has read the master at or after 09:00 (`master_loaded`), so the groups are synced
once more on the first tick after that, on the same clock job and without a timer.

### The Alerts page: list mode and the group card (A6)

The page draws each list alert (a group) as one card, ahead of the ordinary alerts of its tab:
"Swing · % move 2% · 24 symbols · Active · follows the list", with the service's words as sent
(`status_reason`, `follow`, `left_out`) and Pause or Resume, Edit and Delete for the whole group.
Its member alerts (rows with `group_id`) are not cards of their own: they show inside the card
when it is expanded, and their prices are followed only then, counted inside the page's 100
instruments (the page says how many symbols of the opened lists show no price when the cap stops
some). Pause and Resume send the group's `version`; a stale version, a refusal at the limits and a
group already gone are shown in the service's words and the state is read again; Delete asks first,
names how many alerts go and sends once (their history stays). A push's changed group cards and
`removed_groups` are applied in place (`stateCache.applyStatePush`); a card the page does not hold,
or a newer version, is read again.

The form in list mode (`ListAlertForm.tsx`) offers a % move, a Day high or low break, a VWAP cross, a
volume spike, open interest and the previous day, each with the fields one symbol's form has
(`KindSection.tsx`, on the model in `form.ts`); a price level is per symbol and is not offered. Telegram
is "Alerts that follow within 5 minutes go as one message" (`first_then_digest`, the default) or
"Each alert at once" (`each`). After Save the form shows what the service answered, as it came: the
fit sentence with both numbers, the card's words and what is left out; a refusal (409 `limit`, a
ranked list, a stale version) is shown as sent and nothing is made. Editing opens on the group's own
settings and keeps its kind.

The address contract the watchlist's menus use (`useAlertOverlay.ts`; build it with
`listAlertAddress`):

- `/market-alerts?sheet=list&ref=<ref>&name=<list or section name>&count=<rows>` opens the form for
  a new list alert; `&fed=1` adds "A screen feeds this list. Its own alerts may suit better." The
  name and count are only the form's heading ("Every symbol of Swing (24)"); the service's answer
  is the truth.
- `/market-alerts?sheet=group&group=<id>` opens a group's own form.

Both follow the Back rules of the other overlays: opening pushes an entry, closing goes back, and
one the page did not open is closed by replacing the entry.

### Members change only through their group (A7)

A member alert (a row with `group_id`) is changed only through its group. A member changed alone
would be undone by the group's next edit or sync, and a deleted member would come back at the next
sync while the list still holds its symbol, which reads as the app ignoring the owner. So the
desk's single-alert ops that write a row the owner chose (`update` with edit, pause, resume or
restart, and `delete`) refuse a member in one sentence naming its group: "This alert is part of the
list alert Swing. Change it from the list alert's card." The answer is a 409 with the code
`group_member` (the bridge passes it through as it does the other codes) and nothing is changed.
The group ops, the sync, the engine's own transitions (a once-only alert firing and stopping,
expiry, a member removed by the sync) and history are untouched, and an alert with no group works
as before. On the phone a member's sheet shows "Part of the list alert Swing" and a button "Open the
list alert" that closes the sheet and expands that group's card (on the tab the card is on), and
hides Edit, Pause, Resume, Restart and Delete; its condition, last trigger, chart and history stay.

## Tests

`uv run pytest -q sudarshan/alerts` (no network: a fake WebSocket proxy and a fake OpenAlgo on
127.0.0.1, an openalgo.db written with OpenAlgo's own models, and runs of the real entry point as a
child process). Contract tests read OpenAlgo's own sources for every behaviour the fakes assume
(the proxy's sign-in and subscription, the Telegram answers, the order stream's statuses, the
books' sandbox marker), so an upstream change fails a test. The unit is checked against the deploy
tool's own `unit_ok` policy and with `systemd-analyze verify` when it is installed.
