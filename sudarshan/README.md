# sudarshan/ — the ring around OpenAlgo

Everything सुदर्शन / SUDARSHAN adds lives here as **separate processes** (systemd units named
`sudarshan-<svc>.service`, all in `sudarshan.slice`), never inside the OpenAlgo app (eventlet,
single worker, no in-app schedulers). They talk to OpenAlgo over `http://127.0.0.1:5000/api/v1`
(the `openalgo` Python SDK) and `ws://127.0.0.1:8765`, and to Upstox directly only through the
read-only Analytics Token (market data, portfolio reads) — never with an order-capable token.

| dir | service | what it is |
|---|---|---|
| `feed/` | `sudarshan-feed` | The **single** Upstox Feed V3 WebSocket for all of SUDARSHAN (the socket budget is below). Subscribes once, keeps a tick snapshot, republishes over local ZMQ, records ticks (gzip JSON lines) for replay, exposes `/snapshot` over HTTP, and (with M18.1's claims) takes each ring service's subscriptions. The REST governor for Upstox market-data reads is built here (below) and off by default. |
| `alerts/` | `sudarshan-alerts` | **Today (M6.8): order alerts.** Fills, part fills, rejections (with the broker's reason), cancellations and stop-order triggers from OpenAlgo's order stream (`ws://127.0.0.1:8765`, `subscribe_orders`) to the owner's Telegram through OpenAlgo `/api/v1/telegram/notify`; once only (claims in `/var/lib/sudarshan-alerts/alerts.db`), the order book read again after any pause, bursts merged, trading days 08:45-16:00 IST (16:05 from 7 Dec 2026); `SUDARSHAN_ORDER_ALERTS=off` turns it off (the service exits only when market alerts are off too); `127.0.0.1:5582/health` names the installed release and what the service is doing. **Also (M10, off until `SUDARSHAN_MARKET_ALERTS=on`):** the market alert engine, which judges price, % move, day high or low, VWAP, bid/ask and candle-close alerts on the feed's ticks, not in a browser tab, with the Alerts page, history and delivery on Telegram and in the app; it stays off unless switched on, and `alerts/README.md` says how. **Planned:** volume, OI change/build-up, IV, indicator cross, Greeks, time, P&L, screener hit, feed health and rollover alerts; the family bot separately, Web Push later. |
| `screener/` | `sudarshan-screener` | Scheduled scans (1/5/15 min, EOD) over universes (NIFTY 50/100/200/500, F&O list, custom watchlists, option chains) with a rule builder (price action, indicators via TA-Lib, OI build-up classes, IV rank/percentile, PCR, basis, bhavcopy fields). Results feed **membership-table watchlists** (first_seen / last_seen / hits / exited / pinned / score) in OpenAlgo's watchlist DB and raise digest alerts; every run is stored for rewind and forward-return backtests. |
| `portfolio/` | `sudarshan-portfolio` | Upstox tab (holdings, positions, MTF, funds tree, trade history, trade-wise P&L + charges, GTT, MF, portfolio stream) on the Analytics Token + daily snapshots, dividends from corporate actions, sector tags; and the **custom manual portfolio engine**: activity model (BUY/SELL/DIVIDEND/FEE/INTEREST/TRANSFER/SPLIT/BONUS), any asset, tags, imports (CSV/tradebook), FIFO lots, STCG/LTCG (ITA 2025 sections, "verify with CA"), XIRR/TWR, allocation, goals, custom tab layouts. |
| `journal/` | `sudarshan-journal` | **The trade journal and reports (M14, M15).** Every fill Upstox reports, paired into trades (long, short, flips split, carried across days), with the journal's figures (win rate, profit factor, expectancy, R, drawdown, calendar, heat map, expiry split, how far each trade went for and against) on the Journal page; and the reports (day report, morning brief, week in review, monthly statement with its CSV, tax pack) built on the journal's own schedule, kept in its archive on the Reports page and delivered on Telegram by `sudarshan-alerts`' report desk. It reads the account only through `sudarshan-portfolio`, prices from `sudarshan-feed` and OpenAlgo's own records read-only; it places no order and reaches nothing off this server. Off until `SUDARSHAN_JOURNAL` is on in OpenAlgo's `.env`, which the release sets (below); `127.0.0.1:5586/health` names the installed release and what it is doing. `journal/README.md` has the rest. |
| `signals/` | `sudarshan-signals` | **The TRINETRA view (M13).** Reads the readings TRINETRA chooses to publish, from its letterbox only (`/var/spool/sudarshan-signals/in`, set up once with `ops/signals/bootstrap.sh`), keeps them with their timeline in `signals.db` and serves them on 127.0.0.1:5588 to OpenAlgo's bridge and the journal, with how fresh they are. It never opens, asks, restarts or signals anything of TRINETRA's, holds no API key and places no order. Off until the release turns `SUDARSHAN_SIGNALS` on. Docs: `signals/README.md`. |
| `push/` | `sudarshan-push` | **Notifications on your own phone (M10.6).** The messages Telegram gets (fills and rejections, market alerts, screener results, automation, server and login problems, reports), beside Telegram and never in its place: OpenAlgo and `sudarshan-alerts` put them in its inbox on 127.0.0.1:5589, it encrypts each for the phone and gives it to the browser's notification service. It is the only one of the owner's services that talks to those, and it holds no API key, no Upstox token and no order path. The library beside it (`push/webpush.py`) is shared with the family view, whose notifications keep their own service, account, key and phones. Off until `SUDARSHAN_PUSH=on` in `/etc/sudarshan/push.env`, and each kind is off until it is switched on in the app. Docs: `push/README.md`. |
| `bracket/` | `sudarshan-bracket` | **The server watch (M5.20).** A stop, a target and a trailing stop the server keeps for a position opened by hand. It judges the feed's prices with the one risk core (`services/risk/`) and, when a level is reached, asks OpenAlgo to close the position through the exit path every other surface uses; it holds no broker token and sends no order itself. It says on the sheet and on Telegram when it is not watching. Off until `SUDARSHAN_BRACKET` is `sandbox` or `on` in OpenAlgo's `.env`. A stop order resting at Upstox is safer than a server's stop: `bracket/README.md` says why, and holds the table of cases. |
| `flow/` | `sudarshan-flow` | **Order flow (D17).** Who bought and who sold, minute by minute, for NIFTY's and BANKNIFTY's near futures and up to 8 instruments the owner adds: it counts the feed's ticks into one-minute bars of volume at the bid and at the ask, keeps the last 10 trading days in `flow.db` and serves them on 127.0.0.1:5590 to OpenAlgo's bridge for the Order flow page (delta, cumulative delta, footprint). What cannot be known is shown as not judged, never given to a side. Market data only: no broker token, no API key, no order path. Off until `SUDARSHAN_ORDER_FLOW` is on (the Features page). Docs: `flow/README.md`. |
| `family/` | `sudarshan-family` | View-only layer for family members: own users/sessions/TOTP, privacy mode, invitations, per-user watchlists/alerts, audit log, viewer UI variants, family Telegram bot. Backed by the Analytics-Token data plane only; every OpenAlgo write/admin/bot route must answer 401/403 to a viewer. |
| `autologin/` | `sudarshan-autologin` (oneshot + timer) | The daily Upstox login with TOTP + PIN (Upstox's TOTP token API) at 08:35/08:45/08:55 IST on trading days, and "Test now" from the Auto login page. Fetches the token, then hands it to OpenAlgo, which stores it exactly as a manual login does (its in-memory caches only refresh in its own process); never ends a login Upstox still accepts, and pauses after any refusal until the key or PIN is saved again. The one ring process that receives an order-capable token: it passes it to OpenAlgo and never uses it. Result on the page and in Telegram. |
| `vault/` | (library) | Owner vault `db/sudarshan-vault/sudarshan_vault.db` (directory 700, file 600; the auto-login unit may write only there): small secrets entered on the phone, Fernet under a key derived (HKDF) from OpenAlgo's pepper; write-only over HTTP. Also holds the auto-login status. |
| `switches/` | `sudarshan-switches` (root, path + timer + oneshot; the owner installs it once) | **Features on and off from the phone (D25).** The Features page asks, a small program of root's own judges the request by its own list, writes the one line, restarts the services it names and puts the old line back when one does not come up. Read-only features and notices only; until it is installed the page says so. Design and install steps: [`switches/README.md`](switches/README.md). |
| `ops/deploy/` | `sudarshan-deploy` (root, timer) | The server's deploy tool: installs the latest release outside market hours (backup, checksum, migrations, the `.env` settings below, health check, rollback), keeps the NSE day files in step with the release's calendar lines (below), records what it did for the owner's Telegram (below) and updates itself from each release. |
| `ops/` | `sudarshan-ops` (timers) | Daily-rollover guard (03:35 / 08:45 checks, TOTP token sidecar), backups to OCI Object Storage, health checks (healthchecks.io), EOD file jobs (bhavcopy, index constituents — once a day, outside the trading core), kill switch. The reports are not timers here: `sudarshan-journal` builds them on its own schedule and `sudarshan-alerts` delivers them. |

## The ring: sockets, ports, feed keys and REST (cross-design X2, X10, G1-G8)

**Upstox sockets.** The owner is on the Plus plan: 5 WebSocket connections per user, and a stale
socket counts until Upstox times it out.

| holder | sockets | token |
|---|---|---|
| TRINETRA (not part of SUDARSHAN; never touched from here) | 1 | Analytics Token |
| `sudarshan-feed`, for every ring service | 1 | Analytics Token |
| OpenAlgo's WebSocket proxy (the owner's screens, /trading, the tools; one pooled connection per user) | at most 2 | daily access token |
| kept free for reconnects | 1 | - |

**Ports.** Every one is bound to 127.0.0.1 and fixed: a taken port is an error in plain words,
never a move to another port.

| port | what |
|---|---|
| 5000 | OpenAlgo (REST `/api/v1`, the pages, the bridges to the ring) |
| 8765 | OpenAlgo's WebSocket proxy |
| 5555 | OpenAlgo's own ZMQ bus (its proxy's SUB binds; publishers connect) |
| 5580 | `sudarshan-feed` HTTP: `/health`, open; `/snapshot`, `/subscriptions`, `/claims` (M18.1) and the REST governor under `/upstox/` (M18.9, off by default), with a client's key |
| 5581 | `sudarshan-feed` ZMQ PUB: ticks and `__health__` (open to any account on the server) |
| 5582 | `sudarshan-alerts`: the market alerts' sealed local API, and `GET /health` (the release installed and what the service is doing; the one listener, no other port) |
| 5583 | `sudarshan-portfolio`: its sealed local API, and `GET /health` (the release installed and what the service is doing; the one listener, no other port; a taken port is tried again every minute) |
| 5584 | `sudarshan-screener`: its sealed local API |
| 5585 | `sudarshan-family` (P6, shipped switched off; `family/README.md` says how to switch it on): the family view's one listener: the viewer API and its WebSocket that nginx forwards (`/family/api/`, `/family/ws`), the sealed admin and nudge routes, and `GET /health`. It runs as its own account, `sudarshan-family` |
| 5586 | `sudarshan-journal`: its sealed local API (OpenAlgo's bridge for the Journal and Reports pages, the alerts' report desk and their nudges), and `GET /health` (the release installed and what the journal is doing, `journal_state`; the one listener, no other port; a taken port is tried again every minute while its jobs carry on) |
| 5587 | `sudarshan-bracket` (M5.20, shipped switched off; `bracket/README.md`): the server watch's sealed local API (OpenAlgo's bridge for the position's sheet), and `GET /health` (the release installed, whether the watch is switched on, how many positions are watched and how each is doing in one word, never a position or a price; the one listener, no other port; a taken port is tried again every minute while the watching carries on) |
| 5588 | `sudarshan-signals`: the TRINETRA view's sealed local API (OpenAlgo's bridge for the TRINETRA page, the journal's reads), and `GET /health` (the release installed, whether the view is switched on and set up, how fresh TRINETRA's readings are, never TRINETRA's text; the one listener, no other port; a taken port is tried again every minute while the letterbox is still read) |
| 5589 | `sudarshan-push`: the owner's phone notifications: its sealed local API (the Phone notifications page through OpenAlgo's bridge, and the inbox `sudarshan-alerts` and OpenAlgo put messages in), and `GET /health` (the release installed, whether it is switched on, how many phones and how many messages wait, never an address or a message; the one listener, no other port; a taken port is tried again every minute) |
| 5590 | `sudarshan-flow` (D17, shipped switched off; `flow/README.md`): order flow's sealed local API (OpenAlgo's bridge for the Order flow page), and `GET /health` (the release installed, whether it is switched on, how many instruments are counted and how each is doing in one word, never an instrument, a price or a volume; the one listener, no other port; a taken port is tried again every minute while the counting carries on) |

**Sealed routes.** Each has its own key purpose in `sudarshan/vault/keys.py` (HKDF from OpenAlgo's
pepper; a seal of one purpose never opens another's), a 60 s seal, a nonce accepted once, and a
size limit of its own. A route's `NonceBook` (`sudarshan/autologin/handoff.py`) holds at least
2 x 60 s x its peak requests a second and answers busy (503) when full, rather than forgetting a
nonce that could still be replayed.

| route | purpose | limit |
|---|---|---|
| auto-login worker to OpenAlgo | `sudarshan/autologin/handoff/v1` | 16 KiB |
| OpenAlgo to the market alerts API | `sudarshan/alerts/api/v1` | 64 KiB |
| market alerts to OpenAlgo's owner room | `sudarshan/alerts/push/v1` | 128 KiB |
| screener digests to the market alerts | `sudarshan/alerts/screener-digest/v1` | 64 KiB |
| OpenAlgo to the portfolio API | `sudarshan/portfolio/api/v1` | 64 KiB (an import 2 MiB: a 1.2 MB file seals to 1.5 to 1.9 MiB, see `portfolio/core/kinds.py`) |
| OpenAlgo to the screener API | `sudarshan/screener/api/v1` | 64 KiB |
| the screener to OpenAlgo | `sudarshan/screener/internal/v1` | 16 KiB |
| OpenAlgo to the journal API | `sudarshan/journal/api/v1` | 64 KiB; 800 KiB for the one op that carries a picture (a report's file comes back in the answer, at most 8 MiB) |
| the alerts' report desk to the journal (`report_get`, `report_file`, `delivery` only) | `sudarshan/journal/delivery/v1` | 16 KiB |
| the alerts' "orders changed" nudge to the journal | `sudarshan/journal/nudge/v1` | 4 KiB |
| the family service to the journal (P6, counts only) | `sudarshan/journal/family/v1` | 4 KiB |
| the journal to the portfolio API (account reads only) | `sudarshan/portfolio/api/journal/v1` | 64 KiB |
| the screener to the portfolio API (`ex_dates` only, M9.13) | `sudarshan/portfolio/api/screener/v1` | 64 KiB |
| the market alerts and the portfolio to OpenAlgo's watchlists route (reads only) | `sudarshan/watchlists/internal/v1` | 16 KiB |
| OpenAlgo to the TRINETRA view's API (M13) | `sudarshan/signals/api/v1` | 16 KiB |
| the journal to the TRINETRA view (`state_at`, `state` only) | `sudarshan/signals/journal/v1` | 4 KiB |
| the TRINETRA view to OpenAlgo's owner room | `sudarshan/signals/push/v1` | 32 KiB |
| the TRINETRA view to the alerts' signals desk | `sudarshan/alerts/signals/v1` | 16 KiB |
| OpenAlgo to the owner's phone notifications (M10.6) | `sudarshan/push/api/v1` | 16 KiB |
| the alerts and OpenAlgo to the inbox of the owner's phone notifications (messages in, nothing out) | `sudarshan/push/inbox/v1` | 32 KiB |
| OpenAlgo to the server watch's API (M5.20) | `sudarshan/bracket/api/v1` | 16 KiB |
| the server watch to OpenAlgo: `look`, `ready` and `exit` (closes a watched position the owner's own books show held, and nothing else) | `sudarshan/bracket/internal/v1` | 16 KiB |
| OpenAlgo to order flow's API (D17) | `sudarshan/flow/api/v1` | 16 KiB |
| order flow to OpenAlgo's owner room (`push`: the forming minute while a page is open) | `sudarshan/flow/push/v1` | 128 KiB |

**Keys on the one feed socket (U9).** Upstox allows ltpc 5,000, full 2,000 and option_greeks
3,000 keys per connection; once more than one mode is in use the feed reads "combined" as 1,500
in all. Each ring service claims its keys from the feed (`PUT /claims/<client>`, M18.1) and keeps
under its own ceiling before it asks; the feed refuses a claim over the client's quota with 409,
naming the client. A key two clients hold counts once. Until the claims change is deployed, only
the base file subscribes.

| client | its own ceiling now | later | feed quota |
|---|---|---|---|
| base file (`feed/default_keys.txt`) | 12 | - | - |
| `sudarshan-alerts` | 200 | 300 | 300 |
| `sudarshan-portfolio` | 200 (ltpc) | - | 200 |
| `sudarshan-screener` | 320 (full, option_greeks) | 700 | 700 |
| `sudarshan-family` (P6) | - | 100 | 100 |
| `sudarshan-journal` | 50 (ltpc, its open trades, and on an expiry day what its contracts settle on) | - | 50 |
| `sudarshan-protect` (the name the feed keeps for `sudarshan-bracket`, M5.20) | 40 (ltpc, its watched positions) | - | 50 |
| `sudarshan-flow` (D17) | 10 (full: two near futures and the owner's eight) | - | 10 |
| any other client (one slot) | - | - | 50 |
| the ring in all | 792 at worst | 1,422 | 1,460 |

U9 is the open Upstox report of drops near 600 s with 500 or more keys. It is judged on the
socket's total (`/health` `subscribed.total`), never on one client's count, and the first session
over 500 keys is its test for every client. The alerts' 300 and the screener's 700 wait for one
clean session at a total of at least 600 keys: no drop near 600 s in
`last_disconnect.socket_age_s` and `reconnects` 0. If drops come, the screener drops its live
claims that evening and the owner chooses whether cash stocks or stock futures are followed tick
by tick.

**REST to Upstox (the governor, M18.9).** Built and off by default (`SUDARSHAN_FEED_REST=off` answers every `/upstox/` request 503; the owner switches it on at G7). Upstox allows 50 requests a
second, 500 a minute and 2,000 per 30 minutes per API per user. The governor lives in
`sudarshan-feed` (`GET /upstox/<path>` on 5580), passes market-data reads only, and holds
SUDARSHAN to these shares; the other 60% stays for OpenAlgo's daily-token calls and TRINETRA.

| client | share | per second | per minute | per 30 minutes |
|---|---|---|---|---|
| SUDARSHAN in all | 40% | 20 | 200 | 800 |
| `sudarshan-screener` | 30% | 15 | 150 | 600 |
| `sudarshan-portfolio` | 5% | 2 | 25 | 100 |
| `sudarshan-alerts` | 5% | 2 | 25 | 100 |
| `sudarshan-journal` | 2.5% to 6.25% | 1 | 10 | 50 |

The clients' own ceilings may add up to more than SUDARSHAN's 40% (with the journal's they do,
at the minute and the 30-minute windows); the 40% then binds first come within a priority, and a
client's own ceiling still stops it taking the others' room (G3b, `feed/rest.py`).

Until it is switched on and `/health` shows it (`rest`), no ring service makes bulk or warm-start REST calls
to Upstox: prices come from the feed's snapshot or the last closing record, with their time.
Account reads (holdings, positions, funds) never pass through it; they stay in
`sudarshan-portfolio` at its own budget.

Conventions: one package per service (`sudarshan/<svc>/`), `pyproject`-managed with the repo's `uv`
environment, tests in `sudarshan/<svc>/tests/`, unit files in `sudarshan/ops/systemd/`, config in
`/etc/sudarshan/<svc>.env` (root:sudarshan 640; never in the repo). Feature ids from the
feature list (e.g. `M9.4`) go in PR titles and in `sudarshan/STATUS.md`.
[`WORKING-NOTES.md`](WORKING-NOTES.md) holds what was learned the hard way, for whoever changes the code
next.

## OpenAlgo settings that ship with a release (M18.2)

Nobody edits the server's OpenAlgo `.env` by hand. A release that needs a setting lists it in
`ops/deploy/openalgo-env.conf`, one line per key (`KEY  VALUE  OLD_VALUE...`; the file's header
gives the format). On every deploy, after the release is checked out and before OpenAlgo starts,
`sudarshan-deploy`:

- reads the list from GitHub at the release tag, never from the server's copy of the code, and
  only whole: a list cut off in transit stops the deploy before anything is touched, while an
  empty list, or none at all, sets nothing;
- copies `.env` into that deploy's backup folder as `openalgo.env` (mode 600, same owner);
- adds a missing key as `KEY='VALUE'`, and replaces a value only while it is one of the
  `OLD_VALUE`s (a default an earlier release shipped), so a value the owner chose stays;
- keeps every other line byte for byte, and the file's owner, group and mode;
- logs the names of the keys it changed and the values the release sets, never anything else
  from `.env`;
- puts the previous `.env` back, together with the databases, if the deploy rolls back.

`sudarshan-deploy --check` lists what the latest release would change, without changing it.
Tests: `sudarshan/ops/tests/test_deploy_env.py`.

`UPSTOX_ORDER_MAX_PER_SECOND  5` (M5.14) paces order calls to Upstox at 5 a second, half the 10
Upstox allows. Under the gthread worker only, an order call waits at most 10 s for its turn
(`utils/broker_backpressure.py`) and is refused after that, so at 5 a second the queue holds 50
order calls before refusing, where it held 80 at upstream's default of 8. A cancel or an Exit all sent behind a burst
waits its turn the same way. The eventlet worker (the default) has no such ceiling: its calls wait
however long the queue is.

`SUDARSHAN_JOURNAL  on` (M14, M15) turns the trade journal on: `sudarshan-journal` answers every
request as switched off until it is, and the alerts' report desk delivers reports only while the
journal says it is on (the desk reads it from the journal's `/health`). The line has no old value,
so an owner who sets it to `off` keeps it off through later deploys.

`SUDARSHAN_SIGNALS  off` (M13) ships the TRINETRA view switched off: `sudarshan-signals` reads
nothing and answers every request as switched off until it is on, and once on it reads nothing
until the letterbox's set-up has been run ("The TRINETRA view" below). The line has no old
value, so an owner who turns it on keeps it on through later deploys.

`SUDARSHAN_SCALP_STOP_AT_ONCE  off` (M6.9): in Semi-Auto the close of a scalping stop that is hit waits
for approval, as it always did, and the owner is told at once. `on` lets it go without one, `sandbox`
only in Analyze mode (`books/README.md`, "A stop of the scalping terminal in Semi-Auto"). It is order
code, so only the owner turns it on, `sandbox` first; the line has no old value and his own stays.

`SUDARSHAN_BRACKET  off` (M5.20) ships the server watch switched off: `sudarshan-bracket` follows no
price and opens no record, no screen shows it, and OpenAlgo's routes for it answer that it is
switched off ("The server watch" below). Its order code closes positions, so only the owner turns
it on, `sandbox` first. The line has no old value: the owner's own value stays through later deploys.

`SUDARSHAN_ORDER_FLOW  off` (D17) ships order flow switched off: `sudarshan-flow` follows no price,
opens no record and answers every request as switched off. The Features page turns it on. The line has
no old value: the owner's own value stays through later deploys.

`VALID_BROKERS  upstox` (M18.2) makes Select Broker list Upstox alone: SUDARSHAN logs in to no
other broker, and nothing it runs loads another broker's plugin. Its old values are the full lists
OpenAlgo's `.sample.env` shipped from 8 Oct 2026, so an `.env` made from any of them gets `upstox`,
and a list the owner wrote himself stays. An upstream merge that adds a broker to `.sample.env`
adds the new list to the line; `test_deploy_env.py` fails until it does.

## Python packages a release takes off the server (M0.1)

`sudarshan-deploy` installs a release's `requirements-nginx.txt` with `uv pip install -r`, which adds
and changes packages and never removes one. A package that must not stay is named, with the reason,
in `ops/deploy/packages-out.conf` (one line each; orjson since v0.28.0). Inside the install, before
OpenAlgo starts, the tool takes out those and nothing else, and only where they are installed and
neither requirement list of the release asks for them. What went is noted as `name==version` in that
install's backup folder (`packages-out.txt`), and a rollback installs it again. The tool that installs
a release is the one the release before it brought, so a new line works from the install after, or at
once with `sudarshan-deploy --redeploy`. `ops/tests/test_deploy_packages.py` also holds every locked
package to a ready Linux ARM64 wheel for Python 3.12.

## NSE calendar lines that ship with a release (M0.1)

Nobody edits the server's day files by hand either. `/etc/sudarshan/nse_holidays.txt` (days NSE is
closed) and `/etc/sudarshan/nse_extra_trading_days.txt` (a session on a day that is otherwise
closed, with that session's own `HH:MM-HH:MM` window) drive the deploy tool's market gate,
auto-login's trading days, the order alerts' window and the feed's hours. A release
lists the lines it needs in `ops/deploy/nse-calendar.conf` (a `[FILE]` line, then `line TEXT`,
`was EARLIER_TEXT` for the same date, and `drop TEXT`; the file's header gives the format).
`sudarshan-deploy`:

- reads the list from GitHub at the release tag, never from the server's copy of the code, and
  takes it only when it arrived whole; the installed release's list is kept in
  `/var/lib/sudarshan/calendar-lists` once it arrived whole, and one GitHub did not find or that
  did not arrive whole keeps nothing and is asked for again on the next run;
- applies the list of the installed release on every run, also when it installs nothing and in
  market hours, because each reader picks up a changed file by itself; an install applies the
  list of the release it brings;
- adds a shipped line whose date the file does not list yet, and replaces a line only while it is
  a version an earlier release shipped for that date (a `was`); a date the owner wrote in his own
  words stays, and so does his removal of a line this tool added
  (`/var/lib/sudarshan/calendar_applied` records those lines); a `drop` takes out only a line
  this tool added;
- never changes today in a way that could open the market gate: a holiday is added only before
  its day; a run that installs nothing changes no line dated today or earlier (it only adds a
  special session for today); and the gate holds a release if the day files say trading as the
  run found them, after its calendar step, or as the release's own list would leave them (a
  release that announces today's session, or takes back today's holiday, waits);
- keeps every other byte and the file's owner, group and mode, creates a missing file
  root:sudarshan 640 (and writes only while `/etc/sudarshan` is root's and closed to others), and
  renames the new file into place in one step; a temporary file a killed run left is cleared;
- logs a change once it is written and each note (a line left alone, a failure) once while it
  holds; an install keeps the files it changes in its backup folder and puts them back if it rolls
  back; a list or a write that fails never stops an install.

The first release that carries the list is installed by the tool before it, which does not read
the list; the tool that install puts in place applies it on its first run, the next timer tick.
The deploy tool also asks the market gate again right before it stops OpenAlgo, in case the
window opened during the download. `sudarshan-deploy --check` shows what the latest release
would change. Tests: `sudarshan/ops/tests/test_deploy_calendar.py`.

### Each year's trading holidays

NSE publishes the next year's trading holidays in the second half of December. A release carries
them in two places, and one change writes both (`sudarshan/tests/test_nse_holidays.py` holds them
equal):

- `[nse_holidays.txt]` in `ops/deploy/nse-calendar.conf`, for the day file the deploy tool,
  auto-login, the feed, the alerts, the backups and the other ring services read;
- `sudarshan/nse_holidays.py`, for OpenAlgo's own market calendar (the sandbox's sessions,
  scheduled strategies, the chart's hours, the phone's day line). OpenAlgo seeds only an empty
  calendar, so the app adds the list at its next start and `upgrade/migrate_nse_holidays_2027.py`
  adds it on the upgrade (`--status` shows what it would do). A date with an entry of yours on the
  Holidays page is left as you wrote it, and one you removed after the list came stays removed.

Whether a year's list has come to a calendar is stored with it (one row of
`market_holiday_exchanges` that belongs to no holiday, `LIST2027`, which nothing that reads the
calendar sees; no table or column is added), written in the same transaction as the days. What a
start or the migration does, the first time and every time after:

| the calendar's 2027 before | what is done | 2027 after |
|---|---|---|
| none of the list's days | all ten added | the ten |
| one or a few of its days typed by you, under any name (the list's own words too) | yours left as written, the rest added | the ten |
| all ten typed by you | nothing added | your ten |
| all ten, the list came | nothing | the ten |
| some removed by you after it came | nothing: they stay out | the rest |
| all ten removed by you after it came | nothing: they stay out | none |

The add checks and inserts under SQLite's write lock (`BEGIN IMMEDIATE`), so the migration and a
starting app at the same moment write each day once: the second waits, then finds them there.
`sudarshan/tests/test_nse_holidays.py` runs every row at a start and by the migration, twice
each, and two starters held at their first insert. An empty calendar is still left to OpenAlgo's
seed, and no released version added the list without its mark.

**2027** (NSE circular NSE/FAOP/78112 of 22 December 2026, F&O): 26 January, 10, 22 and 26 March,
14, 15 and 19 April, 17 May, 16 June and 29 October. Three reports of that day agree with it on
all ten weekdays, and on the nine holidays that fall on a weekend and close nothing extra: ANI's
(as Punjab Kesari carried it), INDmoney's (NSE and BSE) and Univest's (BSE's list). January's
monthly contracts expire on Monday the 25th, because the last Tuesday is Republic Day, and
SENSEX's contracts of the week of 15 April on Tuesday the 13th; both days come from the master
contract, never from a weekday. Still to come, each with a later release:

- **29 October, Diwali Laxmi Pujan.** NSE holds a Muhurat session that day and has not announced
  its hours, so the day is closed everywhere until then. The release that brings them adds
  `line 2027-10-29 HH:MM-HH:MM  # Muhurat ...` under `[nse_extra_trading_days.txt]` and a migration
  that turns OpenAlgo's entry into a special session, as `upgrade/migrate_muhurat_2026.py` did.
- **MCX.** On 23 December 2026 no report carried an official 2027 list from MCX (the pages that
  name its days call them tentative). OpenAlgo's calendar therefore says nothing about MCX on
  these days and gives it its usual hours, 09:00 to 23:55, as in any year it has no list for.

## The ring's databases in a deploy's backup (M18.11)

Each ring service keeps its state in `/var/lib/sudarshan-<service>/` (`alerts.db`, `market.db`,
`portfolio.db`, `screener.db`, `journal.db`, `flow.db`), not in OpenAlgo's `db/` folder, so the deploy
tool treats them apart from the databases it has always backed up:

- the ring is stopped before an install; then every `*.db` in every `/var/lib/sudarshan-*/` folder
  is copied with SQLite's online backup (rows still in the write-ahead log come with it; a plain
  file copy would lose them) into `<backup>/ring/<folder>/<name>`. The copy is made by the account
  that owns the folder (`stat -c %U`), `sudarshan`, or `sudarshan-family` for the family view's own
  folder, and streamed to the tool (next section); a folder any other account owns is left out with
  a warning, and nothing there is ever done as root. `sudarshan-family-export` holds only the family
  store's copy for the nightly backup, not a store, and is left out. Never at the top of the backup
  folder: a rollback puts every top-level `*.db` there into OpenAlgo's `db/` by name, and
  `market.db` exists in both places;
- a rollback puts each copy back in its own folder before OpenAlgo or any ring service starts
  again: the folder's own account writes it as a new file beside the database (mode 600), removes
  the old `-wal`, `-shm` and `-journal` files and renames the new file over the database. A folder
  that is gone is not made up. A database that cannot be put back is logged and left as it was
  found, and the rollback carries on;
- the sealed owner vault (`db/sudarshan-vault/`) is in neither direction: the deploy backup does
  not hold it, and a rollback never replaces what the owner saved after the backup was made;
- only plain names are used (`sudarshan-<name>` folders, file names of letters, digits, `.`, `_`
  and `-`) and no link is followed, so a file name cannot become a command or a path;
- before a ring service starts, in an install and in a rollback, the tool logs what
  `python -m sudarshan.<service>.migrate --status` says for each migrate module of that service
  (run as the account that owns the service's state folder, 60 s at most, the first 30 lines, each
  cut at 300 characters). No module, no line; no state folder yet (so no store), no line; a status
  that fails is one log line and never stops the install;
- a failure in any of this costs the copy or the line, never the install or the rollback.

The tool that does an install is the one already on the server (it updates itself from each
release, so a new tool acts from the next run). The first install that brings these steps is made
by the tool before them: it makes no ring copy, and a rollback of that install leaves the ring's
databases as they are. Tests: `sudarshan/ops/tests/test_deploy_ring_databases.py`.

## What an install does as root, and what it leaves to `sudarshan` (M18.11)

`sudarshan-deploy` runs as root in folders that belong to the service user: OpenAlgo's `db/` and
`frontend/`, and each ring service's `/var/lib/sudarshan-<service>/`. `sudarshan`, and anything
that runs as it (OpenAlgo included), can plant a link or swap a name there at any moment, and a
copy, a rename or a change of owner that root makes by such a path lands wherever the link leads: a
link planted at `alerts.db.restoring` was enough to overwrite, and take over, any file on the
server during a rollback. So:

- root opens, copies, renames and re-owns nothing by a path in those folders. OpenAlgo's
  databases, the ring's, the market history file (`historify.duckdb`) and the frontend are taken
  out and put back by the account that owns them (`sudo -u sudarshan`, or `sudo -u sudarshan-family`
  for the family view's store); the data crosses through a pipe
  from or to a file in the backup folder, which only root opens. A file put back is written whole
  as a new file beside its place and renamed over it, and a rename replaces a link and follows
  none;
- the install's backup folder, `/opt/sudarshan/backups/<time>-<tag>`, is root's alone, mode 700,
  and nothing in it is readable by others, not even for a moment (read it with `sudo`). What a
  rollback restores from cannot be changed by anyone who can write OpenAlgo's folders;
- of folders named like that (`YYYYMMDD-HHMMSS-vA.B.C`) the tool keeps the newest ten, and it
  removes no other folder in `/opt/sudarshan/backups`;
- a stop by the system, `^C` or a hangup between stopping OpenAlgo and its health check is a
  failure like any other: the install is rolled back, OpenAlgo and the ring start again and the
  owner is told. Only a failing command did that before; the services stayed stopped until the
  next run;
- every download has a time limit (a list or a checksum 60 s, the release's frontend 15 minutes,
  the fetch of the code 10 minutes), so a connection that stalls cannot hold an install up for
  ever;
- the lock, `/var/lib/sudarshan/deploy.lock`, is mode 644 and the state folder can be walked by
  others, whatever the service's umask, so the nightly backup (it runs as `sudarshan`) can open
  the lock and see that an install is running. The log writer does not hold the lock either: it
  outlived the tool now and then and kept the next run out;
- a notice goes on a line of its own: a line a crash cut off is closed first, and a cut-off line
  does not count as told.

Tests: `sudarshan/ops/tests/test_deploy_hardening.py`, and for the planted links
`test_deploy_ring_databases.py`.

## Nightly backups (M18.11)

`sudarshan-backup.timer` starts `sudarshan-backup.service` at 16:30 and 22:30 IST, every day. The
program (`python -m sudarshan.ops.backup`; code in `ops/backup.py`, the keeping rules in
`ops/retention.py`) decides for itself whether anything is to be done. It makes one archive a night
of what the server cannot rebuild:

| In the archive | What it is |
| --- | --- |
| `db/*.db` | OpenAlgo's databases (`openalgo.db`, `sandbox.db`, `logs.db`, ...) |
| `db/sudarshan-*/` | SUDARSHAN's own folders under `db/`, the sealed owner vault included, with their modes kept (folder 700, files 600) |
| `ring/sudarshan-*/*.db` | the ring's databases from `/var/lib` (alerts, market state, later portfolio and screener); the family view's store as the copy it leaves for this job, `sudarshan-family-export/family-copy.db` (the only file taken from that folder). The family view's own folder belongs to its own account and is closed to this job: it is passed over by name, never counted as a folder that could not be read |
| `etc/sudarshan/` | the machine keys, the settings and the NSE day files |
| `app/openalgo.env` | OpenAlgo's `.env`: without its keys a restored `openalgo.db` and the vault cannot be read |
| `MANIFEST.json` | written last: every file with its size and SHA-256, the release installed, anything that could not be saved |

Left out on purpose: `historify.duckdb` (market history, fetched again; DuckDB has no online
backup), nginx and the certificates (root's, issued again in minutes), `/var/lib/sudarshan-update`
(root's own folder with the notes of the laptop kit's server scripts, passed over by name), and
links, which are never followed (a link could lead into another system's files). The archive holds
the keys that protect it (the `.env` is in it), so keep it as private as the `.env` itself and
encrypt it before it leaves the server (the offsite step below does, to the owner's public
certificate).

**Never left out quietly.** Inside the places the job takes whole (`/etc/sudarshan`, the sealed
folders under `db/`, the `.env`), and for a database, what it does not take is named, not skipped:
a name with anything but letters, digits, `.`, `_` and `-` (or over 128 characters), a file over
32 MB (the `.env`: over 1 MB), more than 64 MB of files in `/etc/sudarshan` in all, folders nested
more than four deep (or any folder inside a sealed one), and a folder the job cannot list at all
(named with a closing slash, `etc/sudarshan/`: everything in it is missing). The archive is then
called partial and says so in its record, and the owner is told (cause `source`), so a key file
with a stray space in its name is found on the first night, not on the day it is needed.
`--check` lists them under "not taken". An editor's leftover (`feed.env~`) is such a file: remove
it, or the backup stays partial.

**Copied safely.** A database is copied with SQLite's own online backup, from a read-only
connection (the source is never written), into a private work folder, checked with SQLite's
quick check and only then packed. A plain copy of a live file can be caught half written and loses
the rows still in the write-ahead log (a test shows that). Any other file is copied to the work
folder first and packed from there, so a file that changes while it is read cannot damage the
archive. The archive is written under a temporary name, read back against its manifest and only
then renamed into place: a stop or a full disk leaves nothing that looks like an archive.

**When it runs, and when it does not:**

- Never from 08:30 to 16:00 on a trading day (to 16:05 from 7 Dec 2026, 20 minutes after the F&O
  close, which moves to 15:45 that day). A listed special day (a Muhurat evening) is kept
  for its session's own window widened by the margins the order alerts and the feed use, 30
  minutes before and 20 after: 13:35 to 16:00 for a session from 14:05 to 15:40. (The deploy tool
  is stricter and keeps a listed day for the market all day.) A run the timer or a boot starts
  earlier stops quietly; one still going when the market opens cleans up and leaves it for the
  next time.
- Not in the hour before those hours begin. A morning install (06:30 to 08:30) restarts the job,
  and a full backup would be cut off at 08:30: a run that the market hours would reach in less
  than 60 minutes stops quietly and leaves the night to the next timer. `--force` is no
  exception.
- Once a night: a complete archive less than 8 hours old ends a run at once, so the 22:30 timer
  is a second chance after a failure and nothing more, and the restart the deploy tool gives the
  service after an install costs nothing. A partial archive does not count as a night done.
- Not with an install. The deploy tool holds `/var/lib/sudarshan/deploy.lock` for the whole of an
  install; the job takes the same lock shared for as long as it copies and for the offsite upload
  that follows, waits up to 20 minutes for an install to end, and steps aside after that. A
  migration therefore never meets an open copy of the database it is changing, and an install
  that finds a backup running waits for the next timer tick (10 minutes) with the tool's usual
  "another deploy is running" line. A lock the job cannot open at all is not read as "no install":
  no archive is made and the owner is told (cause `lock`).
- Never twice at once (its own lock). A stop by the system (a deploy restarting the unit) cleans up
  and is not a failure: the unit is not left marked as failed.
- A night left undone is told. When a run stood aside (the market hours, another run, an install
  that would not end) and the newest complete archive is more than 30 hours old, the owner is told
  once a day how many hours that is and why the run stood aside (cause `overdue`). With no
  complete archive on the server at all nothing is said: there is nothing to be late against, and
  the first one comes from "Before the first night", below.

**Where the archives are, and who owns them.** In the unit's own state folder,
`/var/lib/sudarshan-backup/archive/` (folder 700, files 600, owner `sudarshan`), as
`sudarshan-backup-YYYYMMDD-HHMMSS.tar.gz` (`-partial` before the extension when something could
not be saved). Not under `/opt/sudarshan/backups`: the deploy tool keeps the newest 10 there and
removes the rest. **Not root-owned.** The deploy tool's unit policy refuses any unit that runs as
root, on purpose (nothing in the ring may be able to ask root for anything), so the job runs as
`sudarshan`. That keeps the archives from every other user on the server but not from a process
running as `sudarshan`: OpenAlgo and the ring do, and a compromise of the app could delete them.
The protection against that is the offsite copy; a root-side step in the deploy tool that moves
each night's archive into a root-owned folder is possible later and is the owner's decision.

**Keeping them.** 30 daily and 12 monthly archives: the newest of each of the 30 most recent
nights that have one, and the newest of each of the 12 most recent months, so a month is still
represented a year after its nights are gone. A night is represented by its newest *complete*
archive. The newest complete archive is never removed, whatever else is true: a run of partial
archives cannot push the last good one out.

**One archive per financial year, kept 8 years (M19.10).** The first complete archive made from
4 April, 08:00 on is the archive of the financial year that ended on 31 March, whatever the
counts above say: normally the nightly backup of 4 April at 16:30. One made more than 92 days
later (from 5 July, 08:00) is never taken for it. It waits those four days so that the year's
own papers are in it: the journal builds the year's Tax pack on 1 April at 07:00, Upstox's
charges for the last trading days arrive two nights after each, and March's charges are read
from 3 April. An archive of 31 March's evening would hold none of them.

The Tax pack of 1 April is printed before those last charges arrive, so the journal builds the
year's Tax pack again by itself on 4 April at 07:00, in the same job, with nothing for you to
press. If the tax working paper cannot be read just then, it keeps the pack it has and tries
again every 15 minutes, for up to three days; it never puts a pack without the paper in its
place. The first backup of 4 April runs at 16:30, after it, so the archive kept 8 years holds
the complete pack.
Telegram does not get the new pack a second time, and the copy it got on 1 April has estimates
for the charges of the year's last days: give your CA the Tax pack from the Journal's Reports
on or after 4 April. (If the journal was not running at all on 4 April, it builds the pack at
its next start within three days, and that year's archive may then hold the pack of 1 April:
build the Tax pack once more from the Journal's Reports and keep that file with the year's
papers.)

The newest 8 of these archives are kept (`SUDARSHAN_BACKUP_KEEP_YEARLY`), for the years the tax
records must be kept. A year's archive goes offsite under a name of its own,
`sudarshan-fy-2026-27-YYYYMMDD-HHMMSS-<release>.tar.gz.cms`,
so that the bucket's delete rules, which name the nightly prefix (step 3 below), never remove
it. The System page shows the newest year's archive and its size: eight of them must fit the
size cap and the bucket.

If the upload of a year's archive fails on its night, the job remembers it (`status.json`,
`fy_owed`) and sends it again under the year's name at the next backup whose own upload works,
night after night until it has gone. Until then the System page's backup line reads "to look at"
and says "The 2026-27 year's archive has no offsite copy yet", the Sunday summary says the same,
and each failed try is a Telegram notice. With a command hook of your own
(`SUDARSHAN_BACKUP_OFFSITE_CMD`) the hook sends every copy and nothing of this applies.

Then a size cap (10 GB for all of them), which never takes a monthly or a year's archive:

- before anything is written, what is outside the counts goes, and then the oldest nights, never a
  month's archive, never the three newest and never the newest complete one, until the new
  archive (estimated at 60% of the size of what is saved) fits. If it cannot fit, nothing more is
  removed, nothing is written and the owner is told (cause `cap`);
- then the disk is checked: room for that estimate, for the largest database staged beside the
  archive, and 2 GB left over. If not, nothing is written and the owner is told (cause `space`);
- after the write, the real size is held to the cap too; an archive bigger than its estimate that
  breaks the cap is kept and the owner is told.

**When something goes wrong,** the owner is told on Telegram once a day per cause (the notice
path above; a backup failure is told even while the market trades), in words like "The nightly
backup is incomplete: junk.db could not be saved. Everything else was saved. It tries again at
its next scheduled time; if it is incomplete again, have the server looked at." The message names
up to ten files, all or none (a longer list says "some files" and the archive's record has every
one). The causes: `source` (a file could not be copied, or was not taken for the reasons above: a
partial archive is made without it; a database that fails SQLite's check is kept, called out and
also makes the archive partial, cause `integrity`),
`space`, `cap`, `write` (the disk refused the archive or it did not read back whole), `offsite`
(the offsite copy failed, or its command did; the archive is safe on the server), `offsite_soon` (not a failure: the offsite upload link's expiry date is 15 days away or less), `lock` (the deploy tool's lock
cannot be opened, so an install cannot be told from none: nothing is saved until it can),
`overdue` (a run stood aside and the newest complete archive is more than 30 hours old) and
`settings` (a setting in `backup.env` cannot be used: the job exits with status 2 and changes
nothing). The job runs as
`sudarshan` and cannot write root's notice file, so it records in
`/var/lib/sudarshan-backup/events.jsonl`; `sudarshan-alerts` reads both files. `status.json`
beside it says how the last run that did something went.

**Settings** (optional, `/etc/sudarshan/backup.env`, owner `root`, group `sudarshan`, mode 640; a
value that cannot be used is refused by name and the owner is told):

| Variable | Default | Meaning |
| --- | --- | --- |
| `SUDARSHAN_BACKUP_KEEP_DAILY` | 30 | nights kept (1 to 366) |
| `SUDARSHAN_BACKUP_KEEP_MONTHLY` | 12 | months kept (0 to 120) |
| `SUDARSHAN_BACKUP_KEEP_YEARLY` | 8 | financial-year archives kept (0 to 50; 0 keeps none) |
| `SUDARSHAN_BACKUP_MAX_GB` | 10 | size cap for all archives (0.01 and up) |
| `SUDARSHAN_BACKUP_MIN_FREE_GB` | 2 | free space to leave beyond the archive (0 and up) |
| `SUDARSHAN_BACKUP_MIN_GAP_HOURS` | 8 | a complete archive newer than this ends a run (0 to 72) |
| `SUDARSHAN_BACKUP_DEPLOY_WAIT_MIN` | 20 | how long to wait for an install to end (0 to 600) |
| `SUDARSHAN_BACKUP_OFFSITE_CMD` | empty | an own offsite command (below); empty uses the built-in upload when `offsite.json` exists |
| `SUDARSHAN_BACKUP_OFFSITE_TIMEOUT_MIN` | 60 | the offsite command is stopped after this (1 to 720) |

**Offsite (from M18.11 part 2; does nothing until the owner has done the console steps below).**
After each good archive the job encrypts a copy on the server and uploads it to one OCI Object
Storage bucket of the owner's, which keeps every version (what that costs is in the table). Code:
`ops/offsite.py`.

| Choice | What and why |
| --- | --- |
| Encryption | `openssl cms -encrypt` to the owner's public X.509 certificate: AES-256-CBC, key wrapped with RSA-OAEP. openssl is on every Ubuntu, so nothing is installed and nothing can be "missing" but openssl itself (then the notice says so). It streams: a 300 MB archive takes about 13 MB of memory. |
| The key | The private key is made on the owner's laptop and never reaches the server (a second copy offline), so a server that is taken over cannot read the offsite copies. |
| A taken-over server | It holds the upload link, so it can still upload: new objects under any name, junk or a forged archive (the certificate is public, so a forged copy decrypts with the owner's key and passes `--verify`), and also under the name of a copy already there. With versioning on (step 2), such an upload becomes the newest version and the copy that was there stays, as a previous version, for 30 days after it was replaced (step 3). The link cannot read, list or delete anything, so it cannot remove or replace a copy already uploaded. A restore takes a version by the time Oracle shows it was uploaded, from before anything suspicious happened, and so ignores whatever was uploaded later ("Restoring from the offsite copy"). |
| What is inside | The same archive as the local one, `.env` included. A restore needs OpenAlgo's `APP_KEY` and `API_KEY_PEPPER`: without them `openalgo.db`'s encrypted columns and the vault cannot be read, and a second secret kept elsewhere is one more thing to lose. The copy that leaves the server can only be opened with the private key. The upload link itself (`offsite.json`) is not in any archive: it is a write credential, and a restore makes a new one. |
| Integrity | CBC does not authenticate by itself; after decrypting, `backup --verify` checks every file against the archive's SHA-256 manifest. That catches a damaged file, not a forged one: whoever holds the upload link can make an archive whose manifest matches. The upload time Oracle shows is what tells your copies from one uploaded later. |
| Upload | One `PUT` to a write-only pre-authenticated request (PAR) address for one bucket. The server holds no OCI credential. The address is in `/etc/sudarshan/offsite.json` only, never in a log, a notice, `status.json`, a process argument or an archive. |
| The file | `/etc/sudarshan/offsite.json`, mode 600, owner `sudarshan` (not root: the job runs as `sudarshan`, because the unit policy refuses root units, so a root-only file could not be read by it; no group or other can). It holds `par_url`, `expires` (`YYYY-MM-DD`) and `certificate` (public, PEM). A private key in it is refused. The set-up (step 9) has root make it empty with `install`, a standard system tool, and then `sudarshan` writes the settings into it in place, never replacing it or changing its owner or mode. Root never runs Python from the app folder for this: `sudarshan`, and anything that runs as it, can change what is there. A file that is there but cannot be used (another owner, a link, a folder, settings that cannot be read) is told as a failure, never taken for "not set up". |
| Names | `sudarshan-backup-YYYYMMDD-HHMMSS-<release>.tar.gz.cms`: the date and the release, no host name. |
| Retention | Two OCI lifecycle rules the owner sets (step 3): the newest version of a copy becomes a previous version after 30 days, and a previous version is deleted 30 days after it stopped being the newest, so a copy is kept about 60 days in all. The job never deletes an object, and the upload link could not. |
| What it costs | About 60 nights of copies are stored at a time (above). Oracle's Always Free allowance is 20 GB of Object Storage. On a Pay As You Go account that is an allowance, not a cap: storage past it is billed, and so is whatever someone holding the upload link uploads. Set a budget alert at a small amount (console: Billing, Budgets), look at the bucket's size after the first weeks, and shorten both rules of step 3 if about 60 nights of copies would pass 20 GB. |
| Expiry | The date in the file is the expiry date the console shows for the link. The console gives it a time of day, so the link may stop at any time on that date: the job takes that date as the first day the link is not used, and the last copy goes the day before. From 15 days before the date, the owner is told once a day on Telegram (cause `offsite_soon`) and the copies still go. From the date on, nothing is tried and the owner is told why (cause `offsite`, "the upload link has reached its expiry date"). |
| Failure | One notice: "Tonight's offsite backup did not upload: <reason>. The local backup is fine." The reasons are in words, with the next step where there is one: no encryption tool; could not reach Oracle's storage; storage refused the file (if the upload link is no longer listed in the bucket, make a new one with steps 4, 5 and 9); storage busy; the link has reached its expiry date (steps 4, 5 and 9); settings unusable or the backup could not be encrypted (run step 9 again). An answer the storage gives before it has read the whole file counts as what it says, so a link that is gone is told as a refusal and tried once. A busy or unreachable bucket is tried 3 times, 30 seconds apart; the local archive is never touched, and the next night uploads the next archive (the missed night's archive stays on the server for the local retention). Success is one journal line. |
| Not set up | Without the file, or with the empty file the set-up makes before the settings are typed in, the step is off: one journal line a day says so, and the local backup is unaffected. `--check` prints `offsite: not set`. |

`SUDARSHAN_BACKUP_OFFSITE_CMD` (the older hook below) still works for anyone who prefers their own
tool; when it is set it is used instead of the built-in upload, not as well as it. It is a command
line, run without a shell after each good archive with `{archive}` (the file's full path), `{name}`
and `{dir}` replaced in it, and it must name `{archive}` or `{dir}`. It runs as `sudarshan` with
nothing from the job's environment but `PATH`, `HOME` (the state folder) and `LANG`, in the state
folder, under the same shared deploy lock as the copy; its output goes to `offsite.log` there
(mode 600) and a failure is told to the owner.

### Setting up the offsite copy: the owner's steps

You need the OCI console in a browser, PowerShell on the laptop with Git for Windows (it brings
openssl) or OpenSSL for Windows, and the SSH login you already use for the server. Step 9 is one
`.bat` file that does the server's part: it sends only the public certificate, shows its
fingerprint on the laptop and again on the server, saves nothing until you type `yes`, and asks
for the upload link (the PAR address) in a hidden prompt on the server, so the link never appears
on a screen, in a file on the laptop or in the shell history. On the server, root only makes the
empty settings file, with `install`; the settings are written by `sudarshan`, the job's own user.

1. In the OCI console, open Storage, then Object Storage (Buckets), in the region the server uses.
2. Choose Create Bucket: any name, Standard tier, Private, and tick **Enable object versioning**.
   Versioning is what keeps the copies safe if the server is ever taken over: an upload under a
   name already in the bucket then becomes a new version and the copy that was there stays, so
   whoever holds the upload link cannot replace or remove a copy already uploaded. Open the
   bucket: under Features, Object versioning must read Enabled. (For a bucket made earlier,
   choose Enable there, then Enable versioning.)
3. In the bucket, open Policies, then Lifecycle policy rules, and make two rules with Create rule.
   Each has Lifecycle action Delete, Number of days 30 (or what you like, the same in both), the
   State switch on, and under Object name filters one filter of the kind **Include by prefix**
   with the text `sudarshan-backup-` (so the rule deletes the nightly copies only, and never a
   financial year's archive, whose name starts `sudarshan-fy-`; if you made the two rules
   without this filter, edit both and add it before 4 April, the day the year's archive is made
   and uploaded):
   - Target **Latest version of objects**: after 30 days the newest version of a copy becomes a
     previous version;
   - Target **Previous versions of objects**: a previous version is deleted 30 days after it
     stopped being the newest.

   These two rules are the only thing that ever deletes. A copy is kept about 60 days in all, and
   a copy that a later upload under its name replaced is kept 30 days after that upload. Then set
   a budget alert in the console (Billing, Budgets) at a small amount: see "What it costs" above.
4. In the bucket, open Management, then Pre-authenticated requests, and choose Create
   pre-authenticated request: target Bucket, access type **Permit object writes** (not reads; leave
   Enable object listing off), and an expiration date. Pick the furthest date the console allows.
5. Copy the address the console shows (the pre-authenticated request URL) into your password
   manager, and write the expiration date beside it as year-month-day, for example 2027-11-12.
   The console shows the address only once.
6. On the laptop, open PowerShell and make a folder for the key: `mkdir $HOME\sudarshan-backup-key`
   then `cd $HOME\sudarshan-backup-key`.
7. Make the key pair. Git for Windows ships openssl at `C:\Program Files\Git\usr\bin\openssl.exe`;
   OpenSSL for Windows (`winget install ShiningLight.OpenSSL.Light`) puts it at
   `C:\Program Files\OpenSSL-Win64\bin\openssl.exe`, and then that path goes in the line below
   (and in the restore steps) instead:
   `& "C:\Program Files\Git\usr\bin\openssl.exe" req -x509 -newkey rsa:4096 -keyout sudarshan-backup.key -out sudarshan-backup.crt -days 36500 -subj "/CN=sudarshan-backup"`
   It asks for a passphrase twice. Choose one and keep it in your password manager, not with the
   key: a passphrase kept beside the key protects nothing if the USB stick is lost.
8. Copy `sudarshan-backup.key` to a second place that is not the server and not this laptop (a
   USB stick kept offline). Without the key no backup in the bucket can ever be opened. Never copy
   it to the server.
9. In the same folder, save the lines below as `sudarshan-offsite.bat` (in Notepad: Save as, then
   Save as type "All files"). Change `USER@SERVER` in its fourth line to the login you already use
   for the server, then double-click the file:

   ```bat
   @echo off
   setlocal
   cd /d "%~dp0"
   set "SERVER=USER@SERVER"
   set "OPENSSL=C:\Program Files\Git\usr\bin\openssl.exe"
   if not exist "%OPENSSL%" set "OPENSSL=C:\Program Files\OpenSSL-Win64\bin\openssl.exe"
   if not exist "%OPENSSL%" (
     echo openssl was not found. Install Git for Windows, or OpenSSL as step 7 says. Nothing was changed.
     goto stop
   )
   if not exist sudarshan-backup.crt (
     echo sudarshan-backup.crt is not in this folder. Save this file next to it. Nothing was changed.
     goto stop
   )
   echo The certificate on this laptop:
   "%OPENSSL%" x509 -noout -fingerprint -sha256 -in sudarshan-backup.crt
   if errorlevel 1 (
     echo sudarshan-backup.crt is not a certificate. Make the key pair again, step 7. Nothing was changed.
     goto stop
   )
   scp sudarshan-backup.crt %SERVER%:sudarshan-backup.crt
   if errorlevel 1 (
     echo The certificate was not copied to the server. Nothing was changed.
     goto stop
   )
   ssh -t %SERVER% "cd /opt/sudarshan/apps/openalgo && { sudo test -e /etc/sudarshan/offsite.json || sudo install -o sudarshan -g sudarshan -m 600 /dev/null /etc/sudarshan/offsite.json; } && sudo -u sudarshan .venv/bin/python -m sudarshan.ops.offsite --configure < ~/sudarshan-backup.crt; code=$?; rm -f ~/sudarshan-backup.crt; exit $code"
   if errorlevel 1 (
     echo The set-up did not finish: read the lines above, fix what they name and run this file again.
     goto stop
   )
   pause
   exit /b 0
   :stop
   pause
   exit /b 1
   ```

   It stops at the first step that fails and says so. The certificate goes to your home folder on
   the server, is read from there by your own login, and is removed at the end, whatever happened.
   What you should see, in this order:
   - `The certificate on this laptop:` and a line that starts `sha256 Fingerprint=`, then 32 pairs
     of letters and digits such as `4D:E1:53:...`.
   - scp and ssh may first ask for your SSH password or key passphrase, as when you log in; then
     `[sudo] password for ...:` from the server: your own password there, typed once.
   - `The certificate the server received has this SHA-256 fingerprint:` and 32 pairs, then
     `Type yes if the two are the same, or press Enter to stop:`. The pairs must be the same as
     the laptop's line. If they are, type `yes` and press Enter. If they are not, press Enter:
     nothing is saved. Then do not go on, and have the server looked at, because the file was
     changed on its way.
   - `Expiry date of the upload link, as the console shows it (YYYY-MM-DD):` type the date you
     wrote down in step 5, for example `2027-11-12`.
   - `Upload link (nothing shows as you paste or type it; press Enter after it):` paste the address
     from step 5 (a right-click pastes in this window) and press Enter. Nothing shows as you paste;
     that is how it should be.
   - `Saved.`, the command for step 10, then `Press any key to continue . . .`.

   A line that starts with `Not saved:` says why and what to do, and nothing was changed: fix what
   it names and double-click the file again.
10. On the server, check it as the job's own user: `cd /opt/sudarshan/apps/openalgo && sudo -u
    sudarshan .venv/bin/python -m sudarshan.ops.backup --check`. The last line should say
    `offsite: set (the link stops working in N days, on <the date you typed>)`. If it says
    `not set`, step 9 did not save: double-click the `.bat` again and read its last lines.
11. The next night's backup uploads one object. Look for it in the bucket the next morning
    (Objects: one `sudarshan-backup-...-v0.8.0.tar.gz.cms`), and check that Object versioning
    still reads Enabled.
12. From 15 days before the link's expiry date you are told on Telegram, every day until it is
    renewed: repeat steps 4, 5 and 9 (the certificate stays the same, and the `.bat` writes the
    new link over the old one). Then delete the old link in the console (Management,
    Pre-authenticated requests): until its date, anyone who copied it could still upload with it.

### Restoring from the offsite copy

1. In the console, open the bucket, then Objects. Each copy's name carries its date and release
   (`sudarshan-backup-YYYYMMDD-HHMMSS-v0.8.0.tar.gz.cms`), but a name proves nothing: whoever
   holds the upload link can upload under any name. Pick the copy by the time Oracle shows it was
   uploaded (Oracle's clock, not the name and not the server's):
   - If the server may have been taken over, or anything about it looks wrong, first delete the
     upload link (Management, Pre-authenticated requests, then Delete from its menu), so nothing
     more can be uploaded. Then, from the copy's Actions menu (the three dots), choose View
     versions: the newest version is at the top. Download a version uploaded before anything
     suspicious happened. A copy uploaded after that may have been made by whoever had the upload
     link, even if it decrypts and passes `--verify`. A copy that an upload replaced stays there
     30 days after that upload (step 3), so do this within that time.
   - Otherwise, download the copy for the day wanted.
2. On the laptop, decrypt it with the private key (it asks for the passphrase). Decrypting needs
   free memory of about three times the file's size:
   `& "C:\Program Files\Git\usr\bin\openssl.exe" cms -decrypt -inform DER -in <the .cms file> -inkey sudarshan-backup.key -recip sudarshan-backup.crt -out sudarshan-backup-restore.tar.gz`
3. Copy the `.tar.gz` to the server into a private folder (mode 700), and `--verify` it there
   (`python -m sudarshan.ops.backup --verify FILE`).
4. Restore from it with the manual steps under "Restoring" above. Then delete the decrypted file
   from the laptop and the server: it holds the `.env`.

**Looking at them.** `python -m sudarshan.ops.backup --check` says what a run would do now and
changes nothing: the hours (open, blocked, or not started this close to the market), the sources,
what would not be taken (`not taken:`), what the user it runs as cannot open (`cannot be read:`),
the archives and the offsite command. `--verify FILE` reads an archive back against the record it
carries (0 sound, 1 something wrong, 2 not an archive) and says whether it is complete. `--force`
makes an archive although a recent one exists.

**Before the first night.** On the server, from the app folder, run the check as the job's own
user:

```sh
sudo -u sudarshan .venv/bin/python -m sudarshan.ops.backup --check
```

It should print neither a `cannot be read:` nor a `not taken:` line. Run as root the check would
see everything; as `sudarshan` it sees what the nightly job sees, and a file in `/etc/sudarshan`
only root can open would otherwise make every archive partial, and the first sign would be the
notice after the first night. Fix what it names, then let the first night run (or start
`sudarshan-backup.service` by hand outside the market hours) and read the archive with
`--verify`: from then on a late night is told.

**Restoring** is a manual step, done with care and not by a rollback (a rollback uses the deploy
tool's own backup, and never puts the vault back):

1. `--verify` the archive, then unpack it into an empty private folder, not over live files.
2. Stop SUDARSHAN's services that use the files (never TRINETRA's).
3. Put each file back where its name says: `db/...` into OpenAlgo's `db/`, `ring/<folder>/<name>`
   into `/var/lib/<folder>/`, `etc/sudarshan/...` into `/etc/sudarshan/`, `app/openalgo.env` as
   OpenAlgo's `.env`; owner and modes as in the archive; remove the old `-wal` and `-shm` files
   beside each restored database first. The one exception is the family view's store: its copy,
   `ring/sudarshan-family-export/family-copy.db`, goes back as `/var/lib/sudarshan-family/family.db`
   (`family/README.md`, "Backing up and restoring the family data", says how and what a new
   server loses).
4. Restore the vault and `openalgo.env` of the same archive together (the vault's key comes from
   the `.env`), start the services and look at `/health`.

Tests: `sudarshan/ops/tests/test_backup_retention.py`, `test_backup_run.py`,
`test_backup_policy.py`, `test_backup_command.py` and `test_backup_unit.py`, with the notice
wording in `sudarshan/alerts/tests/test_alerts_notices.py`.

### The restore drill (M19.8)

A backup that has never been restored is not a backup. `sudarshan-drill` reads the newest
complete archive back, by itself, on the first Sunday of each month at 11:00
(`sudarshan-drill.timer`; never on a listed trading day, never in or just before market hours),
and tells you the result on Telegram. It restores nothing over live files, stops no service and
uses no network. In a private scratch folder inside the backup's own folder
(`/var/lib/sudarshan-backup/drill`, removed again on every outcome) it:

1. reads the archive back against the record it carries, and refuses an incomplete one;
2. unpacks it;
3. opens every database read-only, runs SQLite's own check on it, and refuses a store that is
   newer than this release understands;
4. checks that OpenAlgo's database holds exactly one owner account, an API key and an Upstox
   login;
5. checks that the archive's `.env` has the keys the app cannot start without (never printed);
6. opens the vault of sealed sign-in details with the key derived from that same `.env` (one
   sealed record of each key the vault names): the step that proves the two restore together.
   While nothing is sealed yet (you have not saved your Upstox sign-in details on the Auto login
   page) there is no record to open, and the result says "the vault holds nothing sealed yet"
   instead of "the vault opens": run the drill again after you save them.

The result is on the System page, with the first thing that failed in plain words, and in
`/var/lib/sudarshan-backup/drill.json`. The watch tells you when the last drill is over 100 days
old. What it proves: the archive can be read back into a working set of files; it does not
prove that a new server boots ("If the server is lost" below).

To run it by hand, outside market hours, as the service user from the app folder:

```sh
cd /opt/sudarshan/apps/openalgo && sudo -u sudarshan .venv/bin/python -m sudarshan.ops.drill
```

It prints one line (`restore drill: passed ...`, or `FAILED:` and the cause) and sends the same
on Telegram. Without a file name it does nothing on a trading day; give it an archive to test
that one on any day after the close:
`sudo -u sudarshan .venv/bin/python -m sudarshan.ops.drill /var/lib/sudarshan-backup/archive/<name>`.
The deploy tool restarts the unit after an install like every other, so an install on a day
without trading runs one more drill.

**Your own drill, once a quarter.** The monthly drill never touches the bucket, the encryption
or your private key. Once a quarter: download a copy from the bucket, decrypt it on the laptop
and copy it to the server ("Restoring from the offsite copy" above, steps 1 to 3, into a folder
only `sudarshan` can read), then run the drill on that file with the line above and delete the
decrypted file from the server and the laptop. This is the only test of the bucket, the
encryption and the key together.

## Server notices on Telegram (M18.x)

After an install, a rollback, a service file the unit policy refused, a release that waits for
the market to close, a nightly backup that failed, or (once the family set-up below has been run) a
family check that failed, the owner gets one short message on Telegram
in trader language (examples in `sudarshan/alerts/README.md`). The deploy tool runs as root, so it
holds no Telegram or OpenAlgo secret and cannot be made to send anything:

- it only **records** the fact, one JSON line, in `/var/lib/sudarshan/events.jsonl` (mode 644, the
  folder made traversable; `ops/events.py` has the format and `ops/files.py` the safe reader);
  `sudarshan-alerts` reads it, words it, and sends it once per event id (`alerts/notices.py`);
- the nightly backup runs as `sudarshan` and cannot write root's file, so it records its failures
  the same way in `/var/lib/sudarshan-backup/events.jsonl` (`ops/events.py` `record()`); both
  files are read;
- the watch (`sudarshan-watch`, "Watching the server" below) records each change of a check in
  `/var/lib/sudarshan-watch/events.jsonl`, read the same way: a failure and the recovery from one
  are told at once, in market hours too; a warning waits for the close;
- recording is best effort, in its own subshell with its own error handling: a missing `jq`, a full
  disk or an unwritable folder costs the notice, never an install or a rollback; the file keeps its
  newest 200 lines; `--check` records nothing;
- a line that was written stays: each one is synced to the disk before the writer goes on, and the
  writers that share a file (the backup and the monthly restore test) take turns by a lock on it,
  so shortening the file never loses a line another one is adding;
- a release that fails at every timer run is recorded once per release and cause; a release that
  waits is recorded once; the facts of one run share a run id and are told in one message;
- the owner's phone stays quiet while the market trades: from 09:15 to the F&O close (15:40;
  15:45 from 7 Dec 2026) only a failure
  (a rollback, a refused service file, a failed backup) is told, the rest goes out after the close,
  and no more than one message a minute ever goes out;
- the tool of the release before this one made no record, so the first run of a tool that records
  tells the install it finds (once, if the tag file is under 12 hours old, at the time it
  happened). The tool that does the install acts from the *next* run (self-update), so a release's
  own install is silent when the tool in place predates it.

Tests: `sudarshan/ops/tests/test_deploy_notices.py` (the whole tool on a fake server),
`test_ops_events.py`, and `sudarshan/alerts/tests/test_alerts_notices.py`.

Tests: `sudarshan/ops/tests/test_ops_docs.py`.

## Features on and off from the phone (M20.8, D25)

Menu, Features (`/system/switches`): market alerts, the screener, the watchlist sections, the journal,
the TRINETRA view, the family view, phone notifications and the like, one card each, turned on or off
with your password. What can send, change or cancel an order, or guards one, is listed there with
its state and is changed on the server only.

It needs a one-time install on the server, four commands: `sudarshan/switches/README.md`,
"Installing it, once". They are read there, at GitHub, never from a page of the app, which shows none.
Without the install nothing is different: the page shows what is on and says "This server cannot change
settings from the phone yet".

- Every change comes on Telegram, also one that was put back; from 08:30 to 15:45 on trading days
  nothing can be turned on, and nothing restarts OpenAlgo or the price feed.
- A change that a power cut or a kill stopped half way is finished by itself: at once, or after the
  market's close when it would restart OpenAlgo or the price feed.
- The install tool keeps the installed program at each release. It never installs it by itself, does
  not start it where the watcher is turned off, and never replaces its units (`switches_keep` and
  `unit_ok` in `ops/deploy/sudarshan-deploy`).
- A setting changed by hand on the server works as before, and the page shows it.

## Watching the server (M19.5)

`sudarshan-watch` looks at the server every 2 minutes, day and night, and tells you on Telegram
when something stops working and again when it works. It is a small program that a timer starts
and that ends a second or two later (`sudarshan-watch.timer`, `sudarshan-watch.service`; the
deploy tool installs both with the release). Nothing needs setting up for it.

| it looks at | it tells you when | when you are told |
|---|---|---|
| each SUDARSHAN service: price feed, alerts, portfolio, screener, family view, journal | one has not answered for two looks in a row (about 4 minutes) | at once |
| the TRINETRA reader (`sudarshan-signals`), which runs whether its view is switched on or off | while the view is on: it has not answered for two looks in a row. While the view is off it is fine as long as it answers, and its silence is not told | at once, while the view is on |
| the phone notifications service (`sudarshan-push`), which runs whether it is switched on or off | while it is on: it has not answered for two looks in a row. Off, its silence is not told | at once, while it is on (on Telegram, which does not need it) |
| the server watch (`sudarshan-bracket`), which runs whether it is switched on or off | while it is switched on: it has not answered for two looks in a row, so no position is being watched | at once, while it is on |
| order flow (`sudarshan-flow`), which runs whether it is switched on or off | while it is switched on: it has not answered for two looks in a row, so nothing is counted | at once, while it is on |
| the Upstox read-only token (the Analytics Token), as the portfolio service found it when it last read your holdings or positions with it (the Upstox tab, the family view and the closing record after each trading day read them). Only those reads decide it. The watch asks Upstox nothing and never sees the token | Upstox did not accept the token at that read | at once |
| the last day of that token, as the token itself names it: Upstox makes it valid for a year. The portfolio service reads the day out of the token on the server and publishes the day alone | it is 14 days away or nearer while Upstox still accepts the token (a warning, with what a new token takes); one reminder when it is 3 days away | after the market closes |
| the Upstox login | from 08:58 on a trading day there is no login for today; later in the day, order updates have stopped arriving for 4 minutes | at once |
| the price feed's connection to Upstox | not connected for 4 minutes while the market is open | at once |
| the instrument list | it was not refreshed today by 09:00 on a trading day | at once |
| the server's disk | under 15 GB free (a warning); under 5 GB free (a failure) | the warning after the market closes, the failure at once |
| the server's memory | under 1 GB available for three looks in a row | after the market closes |
| the security certificate | under 48 hours left and not renewed | at once |
| OpenAlgo itself | it has not answered for two looks in a row | only through the outside heartbeat, because Telegram notices go through OpenAlgo |
| AI connections (OpenAlgo's own tables, read-only) | one more approved AI client, or one more live AI sign-in, than at the last look | at once: "press Disconnect the assistant on the System page" if it was not you |
| Telegram accounts linked to your bot | one was linked or unlinked | at once (a linked account can run the bot's commands) |
| the server's posture, once an hour: the assistant's safety settings, OpenAlgo's debug setting, the settings folder, the vault and the `.env` closed to other accounts, every SUDARSHAN port listening inside the server only | any of them is not as it should be | after the market closes, once per cause |
| the restore test of the backups ("The restore drill" below) | the last one is over 100 days old | after the market closes (the drill tells its own pass or failure) |
| Historify's downloaded history | it has reached 3 GB | after the market closes |
| shown only, on the System page and in the Sunday summary: the nightly backup's age and its offsite copy, operating-system updates waiting, a restart the system asks for | never a notice of their own: the backup job tells its own late night, and updates are applied by you, by hand, on a non-trading day | - |

- **The Analytics Token's line.** It is judged only from the reads the token is known to make:
  your holdings and positions, which SUDARSHAN reads anyway. Whether Upstox lets this token
  read your orders is not known, so the portfolio's start-up line about the order pages is a
  line in its log and never makes this one fail. A refusal says to open the Upstox developer
  page (My Apps) and see whether the token is still there and active, and not to create a new
  one before you have looked: a new token ends the old one for everything else that uses it.
  After the token file on the server is replaced the line reads "not checked yet" until the
  next read of your holdings or positions; the old token's result is never shown for the new
  one.
- **The Analytics Token's last day** (v0.31.2). The System page's line says "It is valid until"
  and the day, read from the token on the server; the assistant's answer about the server
  names it too. From 14 days before that day the line is a warning and you are told once,
  after the market closes, with what a new token takes; one reminder comes 3 days before. A
  refusal after that day says the token has run out, not to look for a fault. A new token in
  place is told once, with its own day. When the line says the day could not be read from the
  token, no warning can come: keep the day in your own calendar.
- **Once per cause.** A failure is told once and its recovery once, however long it lasts. A
  service that was never set up on this server (the family view before its set-up) is not a fault.
- **While a release is being installed** the watch stands aside: the deploy tool stops and starts
  every service, and none of that is told.
- **It only reads and records.** It never restarts, stops or changes a service, holds no Telegram
  or OpenAlgo key, and sends nothing itself: it writes what changed to
  `/var/lib/sudarshan-watch/events.jsonl`, and `sudarshan-alerts` words and sends it ("Server
  notices on Telegram" above). It looks only at SUDARSHAN's own services and files and at
  OpenAlgo; nothing else that runs on the server is read, asked or named, and no outside site is
  called.
- **What it cannot tell you.** If the alerts service or OpenAlgo is down, a notice cannot go out
  until it is back; if the whole server is down, nothing here runs at all. The outside heartbeat
  below is for those two cases.

**The Sunday summary.** On Sunday from 18:00 one message sums the week up: what needs you (or
"Nothing needs you."), how many checks are fine, free disk space and the sizes of OpenAlgo's
databases and logs, Historify, SUDARSHAN's own stores and the backups, the newest backup's age
and the last restore test, system updates waiting and whether the system asks for a restart, and
how busy the server was: the level its processor and its memory stayed under for 95% of the
week. Those two are the whole server's figures, as the kernel gives them to every program (the
tenancy's idle rule is about them); the size of the system's own journal is not in it, because
that journal is not SUDARSHAN's to read.

**The server diary.** The notice files keep their newest 200 lines. The watch copies every
notice of every producer (installs, rollbacks, backups, drills, family sign-ins, reports made,
its own) once into `/var/lib/sudarshan-watch/log/<year>.jsonl`, one small text file a year,
keeps 8 years of them and never anything secret, and the nightly backup takes the folder. It is
the server's part of the "Records to keep each year".

To see what it sees, at any time, as the service user from the app folder (it writes nothing):

```
cd /opt/sudarshan/apps/openalgo && sudo -u sudarshan .venv/bin/python -m sudarshan.ops.watch --check
```

One line per check: `fine`, `warning`, `failing`, `unread` (could not be read just now) or `off`
(not expected now: the market is closed, or the service is not set up). It judges by the watch's own
settings in `/etc/sudarshan/watch.env`, as the timer's runs do, so run it as the `sudarshan` user:
another account may not read them, and the heartbeat's line then says so. The last look is also in
`/var/lib/sudarshan-watch/report.json` (`sudo cat` it), and on the System page.

**The System page (M20.8).** Menu, System (`/system`, the owner's account only) shows the last
look in one list, each line with an icon, a word and what to do: the services, the market day's
connections, the disk, memory, the certificate, updates, the outside heartbeat, the nightly
backup and the year's archive, the last restore test with the first thing that failed, the
safety settings, AI connections, Telegram links and your signed-in devices. It says so when the
watch has not looked for over 10 minutes. It is the page a support session asks you to open.
**Disconnect the assistant** on it ends every AI connection at once: every sign-in is revoked
and every token already handed out is refused at its next call. Use it whenever an AI
connection should end and trading should go on: the kill switch ends it too, and stops your
orders with it. The card also says which AI app is connected, since when, and when it last read
something (v0.27.0). Nothing comes back by itself; you connect and approve again.

**After the release that brings the watch is installed, once:** run the `--check` line above and
read it; then, outside market hours, stop the screener for 5 minutes
(`sudo systemctl stop sudarshan-screener`, wait for the Telegram message, then
`sudo systemctl start sudarshan-screener` and wait for the second one).

### The outside heartbeat: the owner's steps

The watch runs on the server, and its notices go through OpenAlgo. If the whole server stops, or
OpenAlgo does, nothing on the server can tell you. An outside heartbeat can: a service on the
internet that expects a call from the server every 2 minutes and tells you, through its own
channel, when the calls stop. Without it the watch does everything else, and its report says "No
outside heartbeat is set up: nobody is told if the whole server stops."

SUDARSHAN creates no account anywhere. These are your steps, once, about ten minutes:

1. **Pick a heartbeat service** (they are also called "dead man's switch" or "cron monitoring"
   services) that gives each check a secret web address to call and alerts you when the calls
   stop. Healthchecks.io is one whose free plan is enough for one check; any service that works
   the same way will do. Create the account yourself, with your own email address.
2. **Create one check.** Name it something plain such as `server`; do not put your name, the
   broker or the server's address in it. Set **Period 2 minutes** and **Grace 8 minutes**, so you
   are told when nothing has arrived for 10 minutes.
3. **Choose how it tells you:** email at least, and the service's own phone or Telegram
   notification if it has one (that is the service's bot, not SUDARSHAN's).
4. **Copy the check's address** (it starts with `https://`). Treat it as a secret: whoever has it
   can keep the check green or raise a false alarm. Never paste it in a chat or a screenshot.
5. **Put it on the server,** in a file only root and the service user can read:

   ```
   sudo install -m 640 -o root -g sudarshan /dev/null /etc/sudarshan/watch.env
   sudo nano /etc/sudarshan/watch.env
   ```

   The file holds one line, with your address in place of the example:

   ```
   SUDARSHAN_WATCH_PING_URL=https://hc.example/your-check-address
   ```

6. **See it arrive.** Within 2 minutes the service's page shows the check as up. On the server,
   the `--check` line above ends with `heartbeat set`.
7. **Test it once,** outside market hours: `sudo systemctl stop sudarshan-watch.timer`, wait for
   the service's message (a little over 10 minutes), then
   `sudo systemctl start sudarshan-watch.timer` and see the check come back up.

How it behaves:

- While notices can go out, each look calls your address. While OpenAlgo or the alerts service has
  not answered for two looks in a row, or the watch cannot write its own files, it calls the
  address with `/fail` added, which Healthchecks.io and services like it read as "failing now",
  so you are told at once and not after 10 minutes. If your service uses a different address for
  failure, add a second line, `SUDARSHAN_WATCH_PING_FAIL_URL=https://...`.
- While a release is being installed the plain address is still called: the server is alive.
- Nothing is sent with the call: no figure, no name, no account. The service sees the server's
  address and the time, nothing else. The address is never written to a log, the report or
  Telegram, and it is in the nightly backup with the rest of `/etc/sudarshan`.
- An address that does not start with `https://`, or that carries a user name or a `?`, is not
  used; `--check` then says `bad_link`.

Tests: `sudarshan/ops/tests/test_watch_checks.py` (the vectors), `test_watch_run.py`,
`test_watch_reach.py`, `test_watch_unit.py`, `test_watch_heartbeat.py` and
`sudarshan/alerts/tests/test_alerts_notices_watch.py`.

## The family view's one-time set-up (P6)

The family view (family members see the books, view only, with no way to place an order) runs as
its own account on the server, `sudarshan-family`, which can read none of the owner's secrets:
not OpenAlgo's `.env`, `db/` or `log/`, not the sealed vault and not `/etc/sudarshan`. The
service itself ships switched off; switching it on is `family/README.md`, "Switching the family
view on", whose step 2 is the set-up below. On a server where the set-up has not been run, none of
these pieces does anything:

- `ops/family/bootstrap.sh`, the set-up the owner runs once (below);
- `python -m sudarshan.family.derive`, which the deploy tool runs as `sudarshan` to get the family
  account's seal keys (root never runs the app's Python: it checks each key it is handed and writes
  it itself);
- `python -m sudarshan.family.check`, which the deploy tool runs as `sudarshan-family`: it passes
  only when that account cannot open OpenAlgo's `.env`, any file in `db/`, `log/` or the vault,
  anything in `/etc/sudarshan`, the alerts' or the portfolio's state, or the feed's claims; can open
  every file in `/etc/sudarshan-family`; and is refused by the firewall when it tries OpenAlgo's
  market-data bus (port 5555) or its WebSocket proxy (port 8765), while the portfolio's port (5583)
  stays open to it. One line per check, PASS or FAIL, never a secret;
- in the deploy tool: the unit policy lets the family view's own service run as that account (and
  no other service, and only once its check has passed); the ring's databases are copied and put
  back by the account that owns their folder; and the provision step below;
- in the nightly backup: the family view's own folder is passed over, and the copy of its store it
  will leave for the backup is taken.

**The price feed's client tokens (every server, from this release).** The deploy tool makes one
token per ring client of the price feed, once, in `/etc/sudarshan/feed-clients/` (folder root,
group `sudarshan`, mode 750; each file mode 640): `sudarshan-alerts`, `sudarshan-screener`,
`sudarshan-portfolio`, `sudarshan-journal`, `sudarshan-family`, `sudarshan-protect`, and from
v0.26.0 `sudarshan-signals` and `sudarshan-app` (OpenAlgo's own pages). Each holds
32 random bytes as 43 characters on one line. They are what a ring client shows the feed when it
changes the instruments the feed follows for it, so one client can no longer drop or replace
another's (the feed starts asking for them with its own change), and from v0.26.0 when it reads a
price or the list of what the feed follows, which no other account on the server can then read
over HTTP (`sudarshan/feed/README.md`, "Client tokens"). A token that is there is never
written again; one that is deleted is made again, new, at the next run. The feed reads them all;
the family account reads only its own copy in `/etc/sudarshan-family/feed-token`. They are the
only new files a server without the family set-up gets, and making them is not logged.

### Running the set-up, once this release is installed

1. On the laptop, open the SSH session to the server, as for the offsite set-up.
2. Paste this line and press Enter (`sudo` asks for your password on the server). It fetches the
   set-up from GitHub at the release installed on the server, as the deploy tool fetches its own
   code, into a folder only root can read, runs it as root and removes it. It never runs a copy
   from the app's folder, which the service account can change.

   ```sh
   sudo bash -c 'd="$(mktemp -d)" && . /etc/sudarshan/deploy.env && curl -fsSL "https://raw.githubusercontent.com/${REPO#https://github.com/}/$(cat /var/lib/sudarshan/deployed_tag)/sudarshan/ops/family/bootstrap.sh" -o "$d/bootstrap.sh" && bash "$d/bootstrap.sh"; rc=$?; rm -rf "$d"; exit $rc'
   ```

   To see first what it would do, without changing anything, put ` --dry-run` after
   `"$d/bootstrap.sh"`.
3. What it does, saying each step: makes the account `sudarshan-family` (no home, no login shell,
   not in the group `sudarshan`) and, where a folder on the way to the app is closed to other
   accounts, lets this account alone pass through it, and see the names in the app's own folder (an
   access-list entry; that needs the package `acl`, and the set-up says so when it is missing);
   makes `/etc/sudarshan-family` (root, group `sudarshan-family`, 750) and
   `/var/lib/sudarshan-family-export` (`sudarshan-family`, group `sudarshan`, 2750); installs the account's allow-list of outgoing connections, an nftables table
   of its own (`sudarshan_family`) loaded at every boot by `nft-sudarshan-family.service` (the
   account may reach this server only on the ports the family view uses and the local name
   resolver, and elsewhere only HTTPS); then runs the deploy tool's provision step
   (`sudarshan-deploy --family-provision`): the seal keys, a storage key and a Web Push key pair
   made once, copies of the NSE day files and of its feed token, and then the check, as the account
   itself. Nothing else on the server is touched: no other firewall table, not nginx, no other
   service.
4. What you should see: lines starting `changed:` (or `in place:` on a later run), the provision
   step's lines starting `family:`, and at the end `PASS.`. If it lists `chmod o-rwx ...` lines,
   other accounts can read some of OpenAlgo's files: run those lines yourself (nothing that runs
   needs those files open to others), then the set-up again. A line starting `FAIL` says what is
   wrong; fix it and run the set-up again. `an install was running` means wait ten minutes and run
   it again.
5. Running it again is safe at any time: a second run changes nothing and says so (`PASS. Nothing
   was changed`).

From then on the deploy tool keeps the keys and copies in place at every run (every ten minutes),
makes the family view's settings file `family.env` if it is missing (with the view switched off;
a value you chose in it is never changed), and runs the check again; a check that fails stops the family view until it passes again and is
told on Telegram once. The install backup keeps a copy of `/etc/sudarshan-family` (a rollback never
puts it back, as for the vault). The family view itself, its bot and its nginx lines are in the
release, switched off: `family/README.md` has the steps that follow this one.

To take it out again: `systemctl disable --now nft-sudarshan-family.service`, `nft delete table
inet sudarshan_family`, remove `/etc/systemd/system/nft-sudarshan-family.service`,
`/etc/nftables-sudarshan-family.nft` and the folder `/etc/sudarshan-family` (the deploy tool then
stops at once), `setfacl -x u:sudarshan-family /opt/sudarshan /opt/sudarshan/apps
/opt/sudarshan/apps/openalgo` if the set-up let it through them, and `userdel sudarshan-family`.

Tests: `sudarshan/ops/tests/test_family_bootstrap.py` (the set-up, and its allow-list loaded in a
network namespace of its own), `test_deploy_family.py` (the deploy tool's side, and that a server
without the set-up gets nothing but the tokens), `test_backup_family.py`, and
`sudarshan/family/tests/`.

## Automation: TradingView alerts (M12.1)

A TradingView alert of one of your strategies reaches `POST /sudarshan/tv/<token>`, and SUDARSHAN
decides whether it becomes one order. It adds no way of its own to send an order: an alert that
passes becomes one smart order through OpenAlgo's own service, so the exit holds, the sizing from
positions and fills, and the risk guard all apply as they do to an order you place yourself.

- **The alert carries no secret.** Each strategy has its own link; the link's token is the
  credential and is kept on the server only as a hash. The API key no longer goes into TradingView.
- **Every alert says where the strategy should be after it** (long, short or flat). A repeated
  alert finds the position already there; a missed one is put right by the next.
- **One alert, one order.** The same alert delivered twice is handled once. An alert that fired
  before a newer one was applied is not applied. A late alert (30 s by default, per strategy)
  that would open, add or reverse is not sent; a late exit still goes.
- **The size is yours.** A fixed number of lots or shares per strategy, or (scaled size) the
  chart's own position size times your multiplier, in whole lots and never above your cap. A
  size that is not whole lots, or is above the cap, sends nothing and says why.
- **A strategy can trade options, and then it only buys** (M12.10). A long alert buys a call, a
  short alert buys a put, a flat alert sells what was bought. Turning the other way is two
  orders: the held option's sale is placed first, and the other is bought only if that sale's
  order was accepted (placed, which is not yet filled: the log says so, and the order alert
  tells you when each fills).
  On expiry day no new option is bought in a contract's last 15 minutes.
- **An exit goes to the contract that was entered**, whatever the expiry rule gives today. **A
  strategy only closes what it opened**: a flat alert while it holds nothing sends nothing, so it
  never closes a position you opened by hand.
- **An intraday strategy starts each day holding nothing.** Its position was squared off before
  the close, so the first alert of a later day says so and picks today's contract. Until that
  alert the Automation page and `/auto` say the position was closed at the session's end; they
  never show it as held.
- **Nothing is sent while the exchange is closed** (C6), a holiday, a weekend or the hours outside
  its session: NSE and BSE cash to 15:30, NSE and BSE F&O to 15:45 (15:40 before 7 Dec 2026), and a
  special session such as Muhurat in its own window. The hours are OpenAlgo's market calendar, so
  a time you change there counts here too. At 09:15:00 the exchange is open, at the closing
  second it is not, whatever the alert's own time says.
  - One exception, on purpose: an alert whose own time is up to 5 seconds ahead of the server's
    clock is taken at its own time, because TradingView's clock can run a little ahead. So the
    opening bar's alert can be sent from 09:14:55 by the server's clock. Upstox may refuse an
    order that reaches it before the open, and you read that on its line. In the Sandbox such an
    order fills at the last price the Sandbox has, which before the open is yesterday's, so a
    Sandbox result that leans on trades in the opening seconds flatters or hurts the strategy.
  - An alert that would open, add or turn is refused, with its sentence in the log. The first of
    each closed time is told on Telegram, the rest are only in the log, and none counts towards
    the day's most alerts.
  - **An exit alert is not sent either, and it is never sent later by itself.** It is told on
    Telegram each time the chart and the position part, and the strategy's card says what is
    still held and that you have to close it, until an alert is applied or the position is gone.
    An intraday position is squared off before the close, so there the sentence says to check
    Positions.
  - If the calendar cannot be read, an entry is refused with that reason and an exit goes. A
    year the calendar has no dates for at all reads the same way: the calendar would give every
    weekday of it ordinary hours, holidays included. Dates for the next year come with a release
    before it begins; if a server missed that, add the year's holidays under Admin,
    Holidays, and entries go again.
- **A share bought for Delivery (CNC) can be sold by its alert only on the day it was bought.**
  From the next day it is in your Holdings and no longer a position, so the exit alert finds
  nothing to close and sells nothing. It says so on its line and on Telegram, with how many
  shares are in Holdings: sell them yourself from Holdings if you want them sold. No alert sells
  a holding in this release. For a swing strategy whose exit an alert must carry out, use a
  future with Carry (NRML).
- **Sandbox or Live is the strategy's own**, never the app's mode or its order mode. Stopped or
  Active is one switch per strategy; `/auto` on Telegram shows and moves it.
- **A strategy you no longer use can be deleted** (C6): Edit, then Delete this strategy, and one
  question. Its link stops working at once (remove its alert in TradingView too), its name, its
  contract and its place among the 50 are free, and its log can still be read under Deleted
  strategies, as long as the log keeps a line of it. Its trades stay in the journal under its name.
  The name can be used again from the next day: on the day of the delete a new strategy of that
  name would show the deleted one's trades of that day as its own.
  - It is not deleted while a position is open in a contract it traded, while an order it sent
    today, an entry or an exit, could still fill, or while either cannot be read: with the
    strategy gone, no alert would close the position. Positions and Orders decide, not the
    strategy's own note: a position you closed by hand does not hold it back, and an exit that
    was placed and has not filled does. The contracts looked at are the one on its note, each one
    its orders of today named, and the one it held coming into the day. A position of your own in
    one of those, in the same product, holds it back as well: the book cannot tell them apart.
  - Shares it bought for Delivery that are in Holdings by now do not hold it back, because no
    alert sells a holding. The answer, and Telegram, name them and say that they stay. Holdings
    carry no mark of who bought them, so shares of the same company that you bought yourself are
    counted in. If Holdings cannot be read, the strategy is not deleted and the sentence says so.
- **An alert's own time is never trusted more than 5 s ahead of the server's clock.** New link,
  or Stop and then Start, begins the order of alerts again.
- **If an order went and its result could not be recorded**, you are told at once on Telegram,
  and the next alert reads the strategy's position again before anything is sent. While
  Positions cannot be read, or the result still cannot be recorded, the strategy sends no new
  entry and says so; an exit alert still goes. You are told again after each further day. Only
  after Positions has stayed unreadable for 16 hours, counted from the first read that failed,
  is the alert closed as not confirmed: then check Positions yourself.

**Which chart names a strategy can trade** (M12.10, C6). "Its chart" trades the contract the chart
shows, found in today's contract list by the name TradingView gives the chart:

| the chart | example | what it trades | a real alert has confirmed the name |
|---|---|---|---|
| a share | `NSE:RELIANCE`, `BSE:RELIANCE`, `NSE:M_M`, `NSE:BAJAJ_AUTO` | the share (`_` stands for `&` or `-`) | not yet |
| NIFTY's or BANKNIFTY's future | `NSE:NIFTY1!`, `NSE:BANKNIFTY2!` | this month's (`1!`) or next month's (`2!`) | not yet |
| another NSE index's future | `NSE:FINNIFTY1!`, `NSE:MIDCPNIFTY1!`, `NSE:NIFTYNXT501!` | the same | not yet |
| a stock's future | `NSE:RELIANCE1!`, `NSE:M_M1!` | the same | not yet |
| one month's future | `NSE:NIFTYZ2026`, `NSE:RELIANCEZ2026` | that month's, and nothing after it stops | not yet |
| a BSE index's future | `BSE:BSX1!` (SENSEX), `BSE:BKX1!` (BANKEX), `BSE:SX501!` (SENSEX 50), `BSE:BSXZ2026` | the index's future on BSE F&O | not yet |
| an NSE option | `NSE:NIFTY261124C25000`, `NSE:BAJAJ_AUTO261124C9000` | that option, bought only | not yet |

The month letters are the exchanges' own: F January, G February, H March, J April, K May, M June,
N July, Q August, U September, V October, X November, Z December. The names are TradingView's, from
its help pages and its symbol pages. When the first real alert from a chart arrives, the strategy's
log shows whether the name was read; until then, send one from each new chart in the Sandbox first.

- TradingView calls SENSEX's future `BSE:BSX1!`, not `SENSEX1!`. Either may be typed in the form:
  the alert is matched to it.
- A dated chart never moves on. Past its contract's stop, or before the list has it, its alert sends
  nothing and the sentence names the `1!` chart to use. A carry strategy opens nothing in a dated
  contract on its last day (a stock's future still held at its end is settled in shares).
- **Not read, and refused when you save the strategy, with what to choose instead:** a BSE stock's
  future (BSE's charts name the share by a code, `BSE:RELI1!`), and a BSE option
  (`BSE:BSX261231C82000`; a list's import reads it, a strategy does not trade it yet). Choose "A
  future" or "An option", name the underlying and BFO; the alert may still come from any chart.
- A stock has futures and options on NSE and on BSE with different expiry days. Each strategy reads
  the expiry days of its own exchange. (Up to v0.25 the two were read as one list, and a stock's
  future on NSE could be refused as "not in today's contract list".)

**Before a strategy goes Live** (C6) the page shows one step in front of the button, "Before Live",
from Stop or Start, Where its orders go. It is there in every stage, so you can read it now:

- how it did in the Sandbox: orders sent and on how many market days, how many were exits, the
  alerts that had nothing to do and the ones that sent nothing, and the result the journal has
  under its name (its closed trades, after estimated charges). It counts from the day it was made
  or from the day you last changed what it trades (its contract, product, size or side; a new
  name or limit does not start it again);
- what is still missing for a sound decision: fewer than 3 market days with an order, no exit
  alert seen, alerts that sent nothing and why, an order that was not confirmed, the risk guard's
  stage, and whether the alert links are fenced. That last one your own phone checks, as a
  stranger's would: it asks for an alert link that does not exist and looks whether nginx or the
  app answers;
- what its orders will be: the lots and the quantity, the product, and the double order of a turn
  from long to short.

It informs and holds nothing back. Only what the server refuses is refused: the stage, the risk
guard, a held position, a contract another strategy trades, and a wrong phrase.

`SUDARSHAN_AUTOMATION` in OpenAlgo's `.env` (set by the release, above):

| value | what it does |
|---|---|
| `off` (in code) | the alert links answer as links nobody made; nothing is opened or sent |
| `sandbox` | every strategy sends to the sandbox, whatever the app's mode; Live cannot be chosen |
| `on` | a strategy may be set to Live, with your confirm phrase, while `SUDARSHAN_RISK_GUARD` is `on` too |

What it needs on the server:

1. The nginx lines of the next section, so only TradingView's addresses reach the links.
2. `TRUST_PROXY_HEADERS` on in OpenAlgo's `.env`. Behind nginx the app otherwise sees every
   caller as this server itself, and refuses every alert as coming from an address that is not
   TradingView's. The Automation page says so when that has happened. Turn it on only with the
   nginx lines installed: they are what makes the header trustworthy for these links. The
   setting applies to the whole site, so when you turn it on also put these three lines into the
   site's own `location /` block (and `/socket.io/`), or a visitor could name any address as his
   own to the login limit and the ban list:

   ```
   proxy_set_header CF-Connecting-IP "";
   proxy_set_header True-Client-IP "";
   proxy_set_header X-Client-IP "";
   ```
3. Semi-auto order mode off. In that mode an order waits in the Action Center and is then sent
   wherever the app's mode points at that moment, so Automation does not use it and says so. An
   alert already being handled when the mode is switched is not queued either: its order goes
   where its strategy sends it.

TradingView's own addresses are never put on the ban list by the app's automatic bans (anyone
with a TradingView account could otherwise get them banned); a ban you set by hand still works,
and the Automation page says when one is in the way.

The alert log keeps 90 days, and at most 20,000 lines per strategy. Older lines are removed when
you open the Automation page.

What it does not do: sell options, limit orders, rolling a held position to the next contract,
replaying a missed alert, sending an alert of a closed market when it opens, or noticing an order
that the exchange rejects after Upstox accepted it ("sent" means the order was placed, not that it
filled: the order alert tells you the rest). While a strategy holds a position, your own trades in
the same contract and product are part of that position: its next alert will "correct" a manual
trade there.

## Protect: one sell order on a holding (M5.6)

On a holding's sheet, **Protect** places one GTT at Upstox: "sell these shares if the price
falls to X" (or rises to X). It is for shares held for delivery only, one per holding, never on
futures or options and never the two-leg kind, which on Upstox opens a position first.

- The question says what is sent. The side (falls or rises) is the one you confirmed: the server
  places that side, and refuses with a sentence when the price has already reached your price,
  instead of choosing a direction itself.
- Upstox places a limit order at your price when it is reached; in a fast fall it may not fill.
  It stays for up to a year, or until you remove it. Sell on a protected holding asks about the
  Protect first. The kill switch cancels it with every other GTT.

`SUDARSHAN_GTT_PROTECT` in OpenAlgo's `.env` (set by the release, above):

| value | what it does |
|---|---|
| `off` (in code) | Protect is on no screen |
| `sandbox` | shown only in Analyze mode, and a Protect goes to the sandbox whatever the app's mode is when it arrives |
| `on` | in Live too (a later release, after the Analyze-mode session) |

Code: `frontend/src/sudarshan/books/protect/`, `sudarshan/books/protect_check.py`,
`sudarshan/books/protect_flag.py`. Tests beside each.

Code: `sudarshan/automation/` (rules and sentences are pure: `rules.py`, `payload.py`,
`symbols.py`, `words.py`), `blueprints/sudarshan_automation.py`. Tests:
`sudarshan/automation/tests/`.

## Three order features, off until you turn each on (M5.20, M11.7, M6.9)

| what it adds | setting in OpenAlgo's `.env` |
|---|---|
| when your stop or your target closes a position, the other order is cancelled by itself and Telegram says so | `SUDARSHAN_LEFTOVER_CANCEL` |
| all the legs picked on the option chain are placed from one confirmation, bought legs first | `SUDARSHAN_LEGS_TOGETHER` |
| a position is converted from Intraday to NRML, or shares to Delivery | `SUDARSHAN_CONVERT_POSITION` |

Each takes `off` (as shipped), `sandbox` (only in Analyze mode) or `on` (Live too). Turn one on at
`sandbox` first and go through its checks. The address and the fields of Upstox's conversion call
are its documentation's own; keep `SUDARSHAN_CONVERT_POSITION` at `off` or `sandbox` until the
points still listed in the document have been compared too. After a conversion, exits of that
contract wait until Upstox's positions and the day's orders add up, and the app says so. What each
does in every case, what it never does, its defaults and its checks:
[`sudarshan/books/LEGS.md`](books/LEGS.md).

## The server watch: a stop, a target and a trail kept by the server (M5.20)

On an open position's sheet the owner can ask the server to watch it: a stop, a target, a stop that
trails behind the best price, or any mix. `sudarshan-bracket` judges the prices the feed already
takes and, when a level is reached, asks OpenAlgo to close the whole position at market, through the
same guarded exit as the app's own Exit. It never opens a position and never sells more than is held.

When your own stop or target rests at Upstox as the server's level is reached, the server cancels
it first and sends its exit once it is gone, so the two never both fill; if it cannot be cancelled
the server sends nothing beside it and says so.

**A stop order resting at Upstox is safer.** The server's stop works only while the server, its
internet, the price feed and the Upstox login work. When one of them does not, the sheet says so at
once and Telegram after 20 seconds, with what to do instead.

`SUDARSHAN_BRACKET` in OpenAlgo's `.env` (set by the release, above; a change needs a restart of
OpenAlgo and of `sudarshan-bracket`):

| value | what it does |
|---|---|
| `off` (as it ships) | nothing: no screen, no price followed, no record |
| `sandbox` | only positions of Analyze mode's sandbox, closed in the sandbox |
| `on` | Live positions too, after the owner's Analyze checks |

The table of cases, the checks to make in Analyze mode and what is not covered:
`sudarshan/bracket/README.md`.

## The fence around the alert links (M12.2)

OpenAlgo has three addresses that take an alert without a login: the strategy module's
(`/strategy/webhook/`), Flow's (`/flow/webhook/`) and Chartink's (`/chartink/webhook/`). Until the
lines below are installed, all three can be reached from any address on the internet. SUDARSHAN's
own alert links (`/sudarshan/tv/`, the Automation page) are fenced by the same lines.

Two files in `ops/nginx/` do it. nginx then:

- lets only TradingView's four sender addresses reach the alert links, and answers everyone else
  "not found" before the app sees the request. This is a filter, not proof of who sent an alert:
  every TradingView customer's alerts come from the same four addresses, so the token in a link is
  still the secret. Keep a link as private as a password;
- tells the app the sender's address itself and clears the headers a sender could use to name
  another address;
- keeps the links, and so their tokens, out of its logs;
- finishes an alert even when TradingView has stopped waiting (it hangs up after 3 seconds);
- holds one address to 2 alerts a second (10 at once), and refuses an alert larger than 8 KiB;
- refuses Chartink's webhook for everyone, because Chartink is not used on this server.

The deploy tool never edits nginx. Install the lines once, as root, from the app folder the deploy
tool installs into:

```
cd /opt/sudarshan/apps/openalgo/sudarshan/ops/nginx
sudo install -m 644 sudarshan-webhooks-zones.conf /etc/nginx/conf.d/sudarshan-webhooks-zones.conf
sudo install -m 644 sudarshan-webhooks.conf /etc/nginx/snippets/sudarshan-webhooks.conf
```

Then open the site's file (the one in `/etc/nginx/sites-available/` with `listen 443 ssl`) and add
one line inside that `server { ... }` block, before its first `location`:

```
    include snippets/sudarshan-webhooks.conf;
```

Check and load it. `nginx -t` must say "test is successful"; if it does not, take the line out
again and nothing has changed:

```
sudo nginx -t && sudo systemctl reload nginx
```

After that:

- From a phone browser, open `https://<your address>/strategy/webhook/x`. It must say "404 Not
  Found" in nginx's plain page.
- A TradingView alert must still arrive. Its sender address in the app's record must be one of
  TradingView's four, never 127.0.0.1.
- If a file in `ops/nginx/` changes in a later release, its release notes say so; copy the two
  files again and reload.

After each install the deploy tool looks for these lines in `/etc/nginx`. While they are missing it
writes a warning in its log and you get one notice on Telegram per release. It is only a reminder:
it never stops or undoes an install.

To use Chartink after all, replace the last block of `snippets/sudarshan-webhooks.conf` as the
comment above it says, with Chartink's own sender addresses.

Tests: `sudarshan/ops/tests/test_nginx_webhooks.py`.

## The risk layer's confirm phrase, if it is forgotten (M5.13)

The kill switch cannot be turned off, and no limit can be loosened, without the confirm phrase,
and the app never shows it once saved. If it is forgotten, it is set back to the default (STOP)
on the server, as the service user, from the app folder the deploy tool installs into:

```
cd /opt/sudarshan/apps/openalgo && sudo -u sudarshan .venv/bin/python -m sudarshan.guard.phrase --reset
```

- `--status` says whether the phrase is the default. It never prints the phrase.
- The reset writes a line to Settings > Risk > History ("The confirm phrase was set back to the
  default on the server.") and sends the owner a notice on Telegram, so a reset nobody asked for
  is seen. The command's output says whether the notice went; when the Telegram bot is off or no
  account is linked, it says so and the reset stands.
- It applies at the next try, within seconds, and nothing needs restarting: the app reads the
  phrase from the database each time it is asked for, never from what it kept a minute earlier.
- Change it again afterwards from Settings > Risk. A phrase that is already the default is left
  alone: the command says so and writes and sends nothing.
- Every wrong phrase is in History as well (turning the kill switch on or off, changing a limit),
  with what was being asked and how many tries, never with what was typed: tries in a row within
  a minute, from one place (the app or Telegram), share one line, counted up. A box left empty
  is asked for again and not recorded.

Tests: `sudarshan/guard/tests/test_guard_phrase.py`.

## Signing out every device, and a lost phone (M2.3)

A logout, a password change or a password reset on one device signs every device out at its next
page, read or reconnect, a phone that was asleep at the time included (v0.8.0). The server keeps
that moment (`session_revocations`, OpenAlgo's own record; SUDARSHAN's second one was folded into it
in v0.26.0) and refuses a session that signed in before it. A second device's login never signs the
first one out.

What they do not change:

- **The API key.** TradingView, Amibroker and the strategy host place orders with it, and those
  orders go out from the server's own registered address, so the static IP rule does not stop
  them. A logout or a password change leaves the key working, and every signed-in screen could
  read it. The app keeps a copy in the browser and removes it as soon as a screen learns that its
  session has ended (a logout, a read the server refuses, a live connection refused after a
  logout elsewhere).
- **The Upstox login**, on a password change or a reset: orders keep working. A logout ends it,
  as it always has.

If a phone is lost, or a session may have been copied:

1. On another device, change your password: Profile, Account, Change Password. Every device is
   signed out; log in again with the new password. If the lost phone also had your authenticator
   app, or somebody may have seen the key it makes the login codes from, give the codes a new key
   too: "A new key for the login codes" below.
2. Open API Key in the profile menu, choose Regenerate and confirm, then Copy the new key.
3. Put the new key into every TradingView alert (and into Amibroker and your strategies, if you
   use them). From now on an alert that still carries the old key is refused.
4. If the lost phone had phone notifications on: menu, Phone notifications, and Remove beside it.
   Signing out does not stop them, because they need no login to arrive (the logout question says
   so too). With Hide details on, which it is unless you turned it off, what still arrives there
   names no instrument, quantity or price.

A logout, a password change or a reset also ends the AI assistant's access at once (see "The AI
assistant" below): its consent was given by a session that has now ended.

If the answer to a logout, a password change or a reset says that your other devices could not be
signed out, the server could not record the time: log in and log out once more.

Tests: `sudarshan/alerts/tests/test_sessions_valid_after.py`, `test/test_gthread_sessions_valid_after.py`
and `frontend/src/sudarshan/signout.test.tsx`.

## A new key for the login codes (M2.1)

The key that your authenticator app makes the 6-digit codes from is on Profile, TOTP, "Key of your
login codes". It is shown for your password only, and not even then as text until you ask for it:
with a picture of it, and your mail address, anyone can set a new password. **Never send a
screenshot of it to anybody.** Telegram tells you when it was shown.

1. Profile, TOTP, **Make a new key**. Type your password and, while 2FA is on, the code your app
   shows now.
2. **Open in the authenticator app** adds it there; or **Copy the key** and, in Google
   Authenticator, tap +, Enter a setup key, and paste it.
3. Come back and type the code that the new entry shows, then **Use the new key**. From that moment
   the old entry's codes are refused; delete it. The new one has the day and time it was made in its
   name, as in "28 Dec 16.40", so the two are told apart. Telegram tells you of the change.

Until step 3 the old key works as before, and a new key waits 10 minutes for its first code. When
that time is over, or an answer was lost on the way, the page does not guess which entry is the right
one: type the code of an entry there, and it says whether to keep it.

More than one SUDARSHAN entry in your authenticator app, now or a year later? Profile, TOTP, **Check
an entry**: type the code one of them shows, and the page says whether it is from the key in use. It
changes nothing, whatever you type. Never delete an entry before that answer.

If the app with the old key is gone, there is no code for step 1. While a phone or computer is still
signed in, **Get the key** there gives you the one in use for your password: put it into the new app,
then make a new key. If none is, the kit on the laptop has `login_key.bat`, which makes a new key on
the server and switches 2FA off until you switch it on with the new one.

Tests: `sudarshan/tests/test_login_key.py`, `frontend/src/sudarshan/account/LoginKey.test.tsx` and
`frontend/e2e/sd-login-key.spec.ts`.

## nginx lines for the AI assistant (M19.3)

Do this only when you decide to use the AI assistant, before you turn Remote MCP on. Until then
nothing here is needed: with Remote MCP off, the assistant's addresses answer "not found".

nginx is the server's front door and is not SUDARSHAN's alone: other sites on this server may go
through it. So the deploy tool never touches nginx, SUDARSHAN never reads nginx's files, and these
lines are yours to install, once, into SUDARSHAN's own site and nowhere else. They let the
addresses an AI app calls be reached only from the ranges Anthropic publishes for its own calls
(`160.79.104.0/21` and `153.61.208.0/20` on 30 Dec 2026; read Anthropic's page again before
installing, and whenever a connection that worked stops), leave the consent page open to your own
browser, and keep the health line for the server itself.

On the server, from the app folder (`cd /opt/sudarshan/apps/openalgo`):

1. Copy the two files into nginx's folders, owned by root. Never point nginx at the app folder
   itself: the service user can write there, and nginx runs with root's rights.

   ```
   sudo install -m 644 -o root -g root sudarshan/ops/nginx/sudarshan-mcp-zone.conf /etc/nginx/conf.d/sudarshan-mcp-zone.conf
   sudo install -m 644 -o root -g root sudarshan/ops/nginx/sudarshan-mcp.conf /etc/nginx/snippets/sudarshan-mcp.conf
   ```

2. Open SUDARSHAN's own site file in nginx (the one whose `server { }` block serves the app on
   port 443) and add one line inside that block, above its `location /` line. Add it to no other
   site:

   ```
   include snippets/sudarshan-mcp.conf;
   ```

3. Test, then reload. `nginx -t` reads every site's file and changes nothing; if it reports an
   error, undo step 2 and stop. Always `reload`, never `restart`: a reload keeps every open
   connection of every site.

   ```
   sudo nginx -t
   sudo systemctl reload nginx
   ```

4. Check that the lines are in effect, with the app's address as you type it in the browser. It
   asks nginx on the server itself, reads only whether each address is refused or let through,
   opens no nginx file and changes nothing:

   ```
   sudo -u sudarshan .venv/bin/python -m sudarshan.ops.nginx_check --host <the app's address>
   ```

   Each line starts with `ok`; the last says "The assistant's nginx lines are in effect." A line
   starting with `NO` names the address that is not as it should be.

After a release, compare the two files in the app folder with your copies
(`diff sudarshan/ops/nginx/sudarshan-mcp.conf /etc/nginx/snippets/sudarshan-mcp.conf`); the
changelog says when they changed. To take the lines out again, remove the `include` line, then
`sudo nginx -t` and `sudo systemctl reload nginx`.

The watch's certificate check reads SUDARSHAN's own certificate and never another site's, even
where nginx serves more than one site on this server. It asks nginx by the app's own address,
taken from `HOST_SERVER` in OpenAlgo's `.env` (the address you open the app at), and judges the
certificate only when it is issued for that address. If `HOST_SERVER` does not hold the app's
address, add a line to `/etc/sudarshan/watch.env`: `SUDARSHAN_WATCH_CERT_HOST` followed by `=`
and the app's address. To see what it uses, run the watch's check:

```
sudo -u sudarshan .venv/bin/python -m sudarshan.ops.watch --check
```

- The line `certificate site` says `set` and the address it asks by, or `unknown`: then no
  certificate is checked until the line above is added. The System page then reads "Not being
  checked" beside Security certificate, with the reason.
- The line `certificate` says `fine` with the hours left. `unread cause=no_name` means the
  address is not known; `unread cause=other_site` means nginx answered that address with another
  site's certificate (the address is wrong, or the app's site is not set up in nginx under it).
  After two days of either it reads `warning` with the same cause.
  (With a number for an address instead of a name, nginx cannot be asked by it and gives its
  first site's certificate: it is judged only when it is issued for that number.)

A certificate that is not checked cannot warn you before it runs out. So when the check has
judged no certificate for two days in a row, for either of those two reasons, you are told once
on Telegram, with the line to add to `/etc/sudarshan/watch.env`; and once more, "is being
checked again", when it is set right. A look that merely failed (nginx not answering for a
moment) does not count towards the two days and does not end them.

Tests: `sudarshan/ops/tests/test_ops_nginx.py`.

## The security audit (M19)

Three things look at the security of the install, each where it can see:

- **Before every release and after every rebase on upstream**, a Claude session runs the
  repository's `security-audit` skill on the release branch and reads its report, failures
  first. The report stays on that machine.
- **Once a month on GitHub** (`.github/workflows/sudarshan-security.yml`, the 3rd at 03:10 IST,
  and by hand from the Actions page) the same script runs on the default branch. This
  repository is public, so the run shows only whether the audit passed and the counts per sheet
  (`python -m sudarshan.ops.audit_counts`): the script's own output and its report are never
  published, and a failed run opens nothing. A red run means: ask a session to reproduce it
  privately with the skill.
- **On the server, every hour**, the watch's posture checks ("Watching the server") look at what
  GitHub cannot see: the real settings, the assistant's locks, the private folders, the ports.

## The restart page (M1.17)

While a deploy restarts the app, a page load is answered by nginx alone for some seconds, with
its bare "502 Bad Gateway". SUDARSHAN ships one page for that moment,
`frontend/public/images/restarting.html`: the name in both scripts, "SUDARSHAN is restarting. It
is back within a minute.", and it tries the same address again by itself every 15 seconds. It is
one plain file with no script, font or image of its own, because the app that would serve those
is what is down.

Two things show it:

- **The family app, with no step of yours.** Its service worker keeps the page on the phone and
  shows it when a page load is answered 502 or 504 (and 503 when that is not the web server's
  "too many requests" answer, which it says as that). It applies from the release that carries
  it, on phones that have opened the family view since.
- **nginx, once you install the lines below.** They cover the owner's pages too, and a family
  phone that has not kept the page yet. Until then nginx's own error page is shown, as today.

The lines carry the page inside them (`sudarshan/ops/nginx/sudarshan-restart.conf`, written from
the page by `python -m sudarshan.ops.restart_page --write`; a test fails when the two differ).
nginx reads no file for it, so nothing can go missing: "502 Bad Gateway" stays 502 and "504
Gateway Time-out" stays 504, for a page load and for an order alike, each with the page as its
body. An order sent in the second the app was down is therefore never answered "not found"; the
phone says it could not confirm the order and keeps its hold, and TradingView sees the gateway
error it would have seen without these lines.

As for the assistant's lines above: nginx is not SUDARSHAN's alone, the deploy tool never touches
it, and these lines go into SUDARSHAN's own site and nowhere else. On the server, from the app
folder (`cd /opt/sudarshan/apps/openalgo`):

1. Copy the lines into nginx's own folder. nginx never reads the app folder itself.

   ```
   sudo install -m 644 -o root -g root sudarshan/ops/nginx/sudarshan-restart.conf /etc/nginx/snippets/sudarshan-restart.conf
   ```

   After a release that changes the page, run this line again and reload nginx (step 3); until
   then nginx shows the earlier page, which is harmless.

2. Open SUDARSHAN's own site file in nginx and add one line inside its `server { }` block, above
   its `location /` line (below the family view's and the assistant's `include` lines, if they are
   there). Add it to no other site:

   ```
   include snippets/sudarshan-restart.conf;
   ```

   If that block already has an `error_page` line naming 502 or 504, take those two numbers out
   of it first, or nginx keeps the older line.

   Before you add the line, look for one more setting, in that same file and in nginx's main
   file: `sudo grep -n proxy_intercept_errors /etc/nginx/nginx.conf <SUDARSHAN's site file>`.
   Nothing printed, or only `off`, is as it should be. If a line reads `on`, read "When nginx
   takes over the app's errors" below before you go on.

3. Test, then reload; never restart. If `nginx -t` reports an error, undo step 2 and stop.

   ```
   sudo nginx -t
   sudo systemctl reload nginx
   ```

4. See it at the next deploy: open any page while the app restarts. It keeps the same address,
   says it is restarting, and becomes the app by itself within about 15 seconds of it being back.

What the lines do not change: the answer keeps its status (a restart never reads as success to
TradingView or to the app's own order calls), anything the app itself answers is passed on as it
is, and the family view's API keeps its own "did not answer" sentence. After a release that
changes the page (the changelog says so), run the `install` line of step 1 again, then step 3:
the page is part of the lines, so nginx takes it up at the reload. To take the lines out, remove
the `include` line, then `sudo nginx -t` and `sudo systemctl reload nginx`.

**When nginx takes over the app's errors.** "Anything the app itself answers is passed on as it
is" holds only while `proxy_intercept_errors` is off for SUDARSHAN's site, which is nginx's own
default; SUDARSHAN's lines never turn it on. With it on (in SUDARSHAN's site, or in nginx's main
file with no `off` in SUDARSHAN's site), nginx replaces the app's own 502 and 504 answers with
the restart page as well. The app answers 502 when Upstox took an order without naming it, with
the sentence that the order may have been placed. That sentence is then lost, on the phone and
for TradingView, which sees only the gateway error. The phone still holds the exit or cancel: an
answer that is not the app's own is read as "no answer came", never as a refusal, so its hold
stays as it does for an answer that never came. To keep the sentence, set that line in
SUDARSHAN's site to `proxy_intercept_errors off;`, or, when only the main file turns it on, add
that line inside SUDARSHAN's `server { }` block (none of SUDARSHAN's lines needs it on). Or leave
the restart lines out.

Tests: `sudarshan/ops/tests/test_ops_restart_page.py`, `frontend/src/sudarshan/pwa/restartPage.test.ts`
and `frontend/src/sudarshan/pwa/sw.test.ts`.

## Secrets: where each one lives and what changing it breaks (M19.4)

Every secret the server holds, in one place. Nothing here is a value: this table says where a
value lives, who can read it and what you must redo when it changes. Change a secret because
something happened (a lost phone, a laptop given away, a session that may have been copied, a
log or a screenshot that showed it), not by the calendar.

| secret | where it lives | what changing it breaks | how to change it |
|---|---|---|---|
| OpenAlgo's `APP_KEY` and `API_KEY_PEPPER` | OpenAlgo's `.env` in the app folder | The pepper is the root of everything sealed: the owner vault (auto-login's TOTP key and PIN), every sealed route between the services, the stored Upstox token and the API key. A new pepper orphans all of them | **Do not change it.** It is restored with the archive it came from, never typed anew. If it ever must change, that is a planned evening with a support session |
| OpenAlgo API key | `db/openalgo.db`, sealed | Every TradingView alert, Amibroker and your own strategies carry it; the Telegram bot was linked with it. The SUDARSHAN services read the new one by themselves | API Key in the profile menu, Regenerate; then steps 2 and 3 of "Signing out every device, and a lost phone" |
| Your SUDARSHAN password | `db/openalgo.db`, hashed | Every device is signed out and the AI assistant is disconnected. The login codes stay as they are | Profile, Account, Change Password |
| The key of your login codes (2FA) | `db/openalgo.db`, sealed, and your authenticator app | Codes made from the old key are refused at sign-in, password reset and the 2FA switches. No device is signed out | Profile, TOTP, Make a new key ("A new key for the login codes") |
| Upstox app key and secret | OpenAlgo's `.env` (`BROKER_API_KEY`, `BROKER_API_SECRET`) | The daily Upstox login, until the new values are in place | Make new ones in Upstox's My Apps, put them where the old ones are, restart OpenAlgo, then "Test now" on the Auto login page |
| Auto-login's TOTP key and Upstox PIN | the owner vault, `db/sudarshan-vault/` (sealed with a key derived from the pepper) | Auto-login pauses until both are saved again | The Auto login page; they are never shown again once saved |
| Upstox Analytics Token | `/etc/sudarshan/upstox_analytics_token` (root-provisioned), and the family account's own copy in `/etc/sudarshan-family/feed-token` | The price feed, the Portfolio page and the family view. **It is shared with TRINETRA: making a new one in Upstox ends the old one for TRINETRA too.** Never make a new one casually. Upstox makes it valid for a year: the System page names its last day and the server warns 14 days and 3 days before it | Only together with TRINETRA's operators: new token in Upstox, then the file here and TRINETRA's own copy by its own runbook |
| The owner's Telegram bot token | OpenAlgo's database, sealed (Telegram page) | All Telegram messages and commands until the new token is saved and the bot started | BotFather, `/revoke`; then the Telegram page in the app |
| The family bot's token and the family service's keys | `/etc/sudarshan-family/` (the family account only) | The family view's Telegram messages or sign-ins | "The family view's one-time set-up": run the set-up again from the laptop |
| The key your phone notifications are signed with | `/var/lib/sudarshan-push/vapid_private.pem` (the `sudarshan` account only), made by the service the first time it is switched on | Your phones get nothing until each is switched on again on the Phone notifications page. The family's phones have another key and are not affected | `sudarshan/push/README.md`, "Troubleshooting" |
| The feed's client keys | `/etc/sudarshan/feed-clients/` (one file per service) | Nothing you see: a deleted key is made again, new, at the deploy tool's next run | Delete the file; wait for the next run |
| The backup certificate | public half in `/etc/sudarshan/offsite.json`; **the private key only on your laptop and on one offline copy** | Offsite copies made with the old certificate still open only with the old private key: keep it until those copies have expired | "Setting up the offsite copy", steps 6 to 9 |
| The offsite upload link | `/etc/sudarshan/offsite.json` (mode 600) | Offsite copies stop. It also expires by itself; you are told 15 days ahead | The same steps 4, 5 and 9 |
| The assistant's signing key | `keys/` in the app folder | Every AI connection ends; each must connect and be approved again | Stop OpenAlgo, move the key file away, start OpenAlgo (it makes a new one). Normally you never need to: "Ending its access, at once" does the same job |
| The outside heartbeat's link | `/etc/sudarshan/watch.env` (root:sudarshan, mode 640) | The heartbeat service stops hearing from the server and alerts you | Make a new check address in the heartbeat service and replace the line ("The outside heartbeat: the owner's steps") |
| The risk layer's confirm phrase | `db/sudarshan_risk.db` | Nothing; it is asked for at the next change | Settings > Risk; if forgotten, "The risk layer's confirm phrase, if it is forgotten" |

All of these except the private backup key are inside the nightly archive (`/etc/sudarshan`,
the `.env`, the databases, the vault), which is why an archive is as secret as the server.

## If the server is lost (M19.8)

For the day the server cannot be brought back: deleted, broken beyond repair, or taken over. Do
the steps in order. What you need before that day: the private backup key and its passphrase
(laptop and one offline copy), the login to the cloud console, and this README.

1. **A new server of the same shape, in the same cloud account, with the same reserved public
   address attached.** The address is what the phones' installed apps, every TradingView alert
   and Upstox's registered address all point at; with it kept, none of them changes. If the
   address cannot be kept, do "Changing the server's registered address" below as well.
2. **Install OpenAlgo and SUDARSHAN at the release the archive names** (`MANIFEST.json` inside
   the archive says which).
3. **Restore from the newest good offsite copy:** "Restoring from the offsite copy" above, then
   the manual steps under "Restoring". The vault and the `.env` of the same archive go back
   together.
4. **Issue the security certificate again** (a few minutes; the app's address is unchanged).
5. **Run the family set-up again** ("The family view's one-time set-up"): it makes the family
   account, its firewall rules and its files again; the keys come from the restored files.
6. **Start, then check:** `python -m sudarshan.ops.watch --check` (every line `fine` or `off`),
   "Test now" on the Auto login page, one test alert from TradingView in Analyze mode, and the
   heartbeat service showing the check up again.
7. **What is lost:** at most the day since the last archive of SUDARSHAN's own records. The
   journal reads the day's fills from Upstox again at its next reconcile; market alerts,
   watchlists and settings come back as of the archive. Your orders, positions and holdings are
   at Upstox and were never only here.
8. **Other systems on the server are not restored by any of this.** TRINETRA is restored by its
   own operators from its own runbook; nothing here touches it.

What has not been proven: an archive has not yet been restored onto a new server from end to end.
The restore drill of a later release proves an archive reads back; do one full restore onto a
spare server when you can.

## Changing the server's registered address (M19.9)

Since 1 April 2026 an order sent through the API is accepted only from an address registered with
the broker. Upstox lets you register a primary and a secondary address and change them **once in
a calendar week**, and says that a change ends the access tokens in use. The server's reserved
address is therefore something to keep (step 1 above). If it must change:

1. Pick a day the market is closed. Check that the registered address was not already changed
   this calendar week; if it was, API orders from the new address must wait for next week, and
   the Upstox app is your way to trade until then.
2. Ask Upstox support first whether the change also ends the Analytics Token. If it does,
   TRINETRA is affected and its operators must be ready the same evening.
3. Change the address in Upstox's My Apps.
4. Every Upstox login in use has ended: press "Test now" on the Auto login page and see it
   succeed. Then check that prices arrive (the feed uses the Analytics Token).
5. While the app's own address is this address, everything that names it changes too: the
   security certificate, every phone's installed app (remove and add again), every TradingView
   alert's webhook address, and `MCP_PUBLIC_URL` if the assistant is in use. A name for the server
   in place of the number makes this step disappear; that is worth settling before family phones
   install the app.
6. Note the date: the next change is possible from the next calendar week.

If a second reserved address costs nothing in your cloud account, registering it at Upstox ahead
of time as the secondary turns a forced move into no wait at all. Whether a secondary may sit
registered and unused for months is a question for Upstox support.

SUDARSHAN sends at most 5 orders a second (`UPSTOX_ORDER_MAX_PER_SECOND`), half of the 10 a
second above which an algo must be registered with the exchange.

## The Telegram bot's name and picture (M16.2)

Five minutes in Telegram, in your chat with BotFather, once. Nothing on the server changes.

1. Send `/mybots` and choose your SUDARSHAN bot.
2. Edit Bot, Edit Name: `सुदर्शन · SUDARSHAN`.
3. Edit Bot, Edit About: `Personal trading alerts. Private.` Edit Description: the same line.
   Do not put your name, the broker or the server's address in either.
4. Edit Bot, Edit Botpic: send the app's icon as a photo. It is `android-chrome-512x512.png` in
   the app's `frontend/public/images/` folder; the same picture is at
   `https://<your app's address>/images/android-chrome-512x512.png`.
5. Edit Bot, Edit Commands: send the list below as one message, so the bot's menu shows them.

```
status - Connection and mode
positions - Open positions
orders - Today's orders
trades - Today's trades
holdings - Holdings
funds - Funds
pnl - Today's P&L
quote - A quote: /quote SYMBOL EXCHANGE
chart - A chart: /chart SYMBOL EXCHANGE
killswitch - Stop new orders, or resume
server - The server's health checks
trinetra - TRINETRA's readings
menu - Buttons for the above
help - What the bot can do
```

`/closeall`, `/mode`, `/stoppython`, `/link` and `/unlink` work too and are left out of the menu
on purpose, so they are not one tap away. The bot answers only an account that was linked with
your API key, and `/killswitch`, `/server` and `/trinetra` only in your private chat with it.
`/server` says what the server check last saw and `/trinetra` TRINETRA's readings; neither
changes anything. `/orderbook` and `/tradebook`, the names before v0.28.0, still work. If the menu
was set before v0.28.0, send step 5's list again.

## Records to keep each year (M19.10)

SUDARSHAN's books are your working record. The statements Upstox issues are the record the
regulator and the tax office recognise: keep both. How many years the tax rules require is a
question for your CA; this list assumes 8 financial years.

Each April, for the year just ended:

| record | where it comes from | who keeps it |
|---|---|---|
| contract notes, ledger, tradebook, P&L statement and tax statement for the year | Upstox, by email and from its reports pages | you: download them and file them with the year |
| bank statements and every transfer to and from the broker | your bank, Upstox | you |
| the strategy behind each automated order: the TradingView alert's name and the Pine script as it was | TradingView; the order's strategy name in the journal | you: export the scripts with the year |
| every fill, paired into trades, with charges; the monthly statements and the tax pack | the journal (`journal.db`, the Reports page) | SUDARSHAN, for ever; download the tax pack and the year's statements |
| every order request and the broker's answer | OpenAlgo's order log (`order_logs` in `db/openalgo.db`) | SUDARSHAN, for ever |
| what the risk layer refused, and the kill switch's history | `sudarshan_risk.db` (Settings > Risk > History) | SUDARSHAN, through the financial year and the whole year after it; the year's records pack holds all of the year |
| market alerts that fired | the alerts' history | SUDARSHAN, through the financial year and until the end of the April after it |
| one full archive of the server from just after the year's end, with the year's Tax pack, its records pack and March's charges in it | the nightly backup: the first complete archive made from 4 April on, and its offsite copy under a name starting `sudarshan-fy-` ("Nightly backups") | SUDARSHAN, for 8 years on the server and in the bucket (once both delete rules carry the prefix filter of step 3); a copy with the year's papers costs nothing |
| installs, rollbacks, backup failures, restore drills, family sign-ins and every notice the watch told | the server diary, `/var/lib/sudarshan-watch/log/<year>.jsonl` ("Watching the server"), which the nightly backup takes | SUDARSHAN, for 8 years |

### The records pack (one zip a year)

On 1 April at 07:00, and again on 4 April at 07:00 once the year's last charges have arrived,
the journal builds the Tax pack and, straight after it, the **records pack** for the year just
ended. It is one zip in the Journal's Reports, "Records pack", and "Build the records pack now"
on that page builds it at any time (for the year running, to today). It is not sent to
Telegram: download it from Reports. The first backup of 4 April runs at 16:30, after it, so the
archive kept 8 years holds it. It follows the Tax pack's switch in the report settings: with
the Tax pack off, neither is built.

| file | what it holds |
|---|---|
| `00-read-first.pdf` | one page: SUDARSHAN's books are your working record and Upstox's statements are the record the tax office and the regulator recognise; what each file covers; and the checklist of what you add yourself (Upstox's contract notes, ledger, tradebook, P&L and tax statements; your bank's statements with every transfer to and from Upstox; the TradingView alert names and scripts) |
| `SUDARSHAN_Tax-pack_FY….pdf` | the year's Tax pack as Reports keeps it (left out, with a line saying so, when none was built) |
| `trades.csv` | the journal's closed trades of the year, with charges |
| `orders.csv` | every request that placed, changed or cancelled an order and what was answered, live and sandbox. Never the API key |
| `risk-history.csv` | orders the risk layer refused, the kill switch, the days a daily loss limit was reached. The whole year: the risk layer keeps each line through its financial year and the year after (its first line is from November 2026, when it came). One limit: of refused orders it keeps the newest 50,000 lines, so after that many the oldest refusals are missing; the kill switch's and the settings' lines never are |
| `alerts.csv` | the market alerts that fired, and where each was sent |
| `assistant-calls.csv` | what the AI assistant asked: when, which app, which tool, a hash of the question and what became of it. Never the question or the answer |
| `server-diary.jsonl` | every server notice of the year |

Each file says on the first page how many rows it holds and from which day to which, so a store
that keeps less than a year shows it there. A store this server does not have (alerts never
switched on) gives its file with the header alone. A store that is there but cannot be read puts
the build off, tried again every 15 minutes, until 15:30 of that day; from then (and on a later
day's catch-up) the pack is built with what could be read, and its first page names the store
that could not be, so the year's archive always holds a pack. The page downloads a pack of up to
about 6 MB; a larger one says so on its first lines, and the download says it too: it is copied
from the server's backups.

## What is kept, and for how long (M18.12)

Each store keeps its own limit. This table states the limit the code enforces today; where a
setting changes it, the setting is named. "For ever" means nothing in the code removes it.

| store | what | kept for | set where |
|---|---|---|---|
| `db/openalgo.db` | users, keys, tokens, settings; the order log (`order_logs`, `analyzer_logs`) | for ever | OpenAlgo; nothing removes order log rows |
| `db/sudarshan_watchlists.db`, `db/sudarshan_charts.db` | your watchlists; your chart layouts and drawings | for ever | - |
| `db/sudarshan_automation.db` | strategies and their links for ever; the lines of alerts that arrived from TradingView | 90 days, and at most 20,000 lines for one strategy | `sudarshan/automation/store.py` |
| `db/logs.db` | requests to the app (traffic) | 30 days, cleared when OpenAlgo starts | `TRAFFIC_LOG_RETENTION_DAYS` |
| `db/latency.db` | timings: an order's timings for ever; every other request's 7 days | 7 days (orders: for ever) | OpenAlgo |
| `db/health.db` | health samples | 7 days | `HEALTH_RETENTION_DAYS` |
| `log/` | OpenAlgo's log files; `log/errors.jsonl` | 14 days; the newest 1,000 errors, cut when OpenAlgo starts | `LOG_RETENTION` |
| `log/assistant-calls/` | a line a question of the AI assistant, one file a year. Not in the nightly backup: the year's records pack holds them | for ever, at most 64 MB a year (some 300,000 questions) | `sudarshan/assistant/calls.py` |
| `db/historify.duckdb` | market history you download | no limit; the watch warns from 3 GB and you delete on the Historify page | - |
| `db/sudarshan_risk.db` | risk limits, the kill switch's state, the days a daily loss limit was reached | for ever | - |
| `db/sudarshan_risk.db`, history | orders refused, kill switch and settings changes | the financial year and the whole year after it: 24 months at most; of the lines refused orders write, the newest 50,000 (beyond them the oldest go, inside the 24 months) | `sudarshan/guard/store.py` |
| `db/sudarshan-vault/` | sealed sign-in details | for ever; the list of auto-login tries 30 days | `sudarshan/vault/store.py` |
| feed recording (`/var/lib/sudarshan-feed/ticks`) | every tick, compressed | 7 days, and at most 1,024 MB a day | `SUDARSHAN_FEED_RECORD_KEEP_DAYS`, `SUDARSHAN_FEED_RECORD_MAX_MB` |
| feed snapshot | the last tick of each instrument | 30 days after nothing follows it | `sudarshan/feed/service.py` |
| `alerts.db` | which order alerts and messages were sent | 7 days; server notices and ended TRINETRA messages 60 days | `sudarshan/alerts/store.py` |
| `market.db` | alert definitions | for ever | - |
| `market.db`, history | market alerts that fired, where each was sent, and pauses | 100 days (never under 90), and never less than the financial year and the April after it: about 13 months at most | `SUDARSHAN_MARKET_ALERTS_KEEP_DAYS` |
| `market.db`, baselines | volume baselines | 10 days | `sudarshan/alerts/market/store.py` |
| `screener.db` | screens and watchlist memberships | for ever | - |
| `screener.db`, runs | each run and its matches; the values behind a run; messages sent | runs 100 days (never under 90); values 7 days; sent messages 2 days | `SUDARSHAN_SCREENER_KEEP_DAYS` |
| `screener.db`, closing record | each session's NIFTY and BANKNIFTY IV, straddle, near-money PCR and max pain (five minutes before the cash close), India VIX's close, and the open interest of the contracts followed (five minutes after the F&O close) | IV 600 days; open interest the newest 120 recorded sessions | `sudarshan/screener/store.py` |
| `portfolio.db` | entries, closing records, Upstox's reports as read, job rows | for ever (no rule removes job rows) | - |
| `journal.db` | fills, trades, notes, pictures on trades (100 MB in all at most), settlement values, every report and its file (the Tax pack and the records pack among them) | for ever; the job log 400 days | `sudarshan/journal/jobs/catchup.py` |
| `family.db` | members, the audit | for ever; ended sign-ins 90 days; sent messages 7 days; instrument names 30 days | `sudarshan/family/` |
| `bracket.db` | positions the server watches, and what happened to each | while it is watched, then 14 days | `sudarshan/bracket/store.py` |
| `flow.db` | order flow: each minute's volume by price and side, and the owner's list of instruments | minutes: today and the 10 trading days before; the list for ever | `sudarshan/flow/contract.py` |
| `signals.db` | TRINETRA's timeline, alerts and marks | for ever; the documents as received 30 days; daily counters 40 days | `sudarshan/signals/store.py` |
| `push.db` | your phones and the switches of the Phone notifications page; which messages were already taken, never their text | phones until you remove them or the browser ends them; the marks of messages 7 days | `sudarshan/push/owner/store.py` |
| notice files (`events.jsonl`) | what each producer told | the newest 200 lines each | `sudarshan/ops/events.py` |
| server diary | every notice, one file a year | 8 years | `sudarshan/ops/watch/diary.py` |
| backups | the nightly archives | 30 daily, 12 monthly, one for each of 8 financial years, inside a 10 GB cap | `SUDARSHAN_BACKUP_KEEP_DAILY`, `_KEEP_MONTHLY`, `_KEEP_YEARLY`, `SUDARSHAN_BACKUP_MAX_GB` |
| the system's journal | every service's output | the system's own limit, shared with everything else on the server | not SUDARSHAN's to set |

The watch tells you when the disk has under 15 GB free (a warning) or under 5 GB (a failure),
and the Sunday summary carries the sizes.

## The AI assistant (M17)

SUDARSHAN's assistant is your own AI app connected to OpenAlgo's remote MCP, read-only. It ships
**switched off** and stays off until you turn Remote MCP on yourself (Admin, Remote MCP). From
v0.27.0 it can read your journal, portfolio, risk layer, alerts, screens, TRINETRA's published
readings and the server's health beside OpenAlgo's prices and books. **How to add it in Claude,
what it can and cannot see and how to end it: [`sudarshan/assistant/README.md`](assistant/README.md).**
It can never place, change or cancel an order, and its access ends the moment you want it to.

**It cannot be switched on with order tools (M17.9).** Every deploy writes three settings into
OpenAlgo's `.env` (the list in "OpenAlgo settings that ship with a release"):

| setting | value | what it does |
|---|---|---|
| `OPENALGO_MCP_READ_ONLY` | `1` | no tool that places, changes or cancels an order, switches the trading mode or sends a Telegram message exists in the MCP server at all |
| `MCP_OAUTH_WRITE_SCOPE_ENABLED` | `False` | the right to trade is never offered to an AI app and never granted |
| `MCP_OAUTH_REQUIRE_APPROVAL` | `True` | an AI app that registers itself waits for your approval on the Remote MCP page, once for each name and sign-in address: one that comes again with a name and address you approved, and have not revoked, does not wait a second time. What it may read is still asked of you on SUDARSHAN's own page at every connect |

When SUDARSHAN starts with Remote MCP on, it checks the first two. If either would allow orders,
the app starts as usual **without** the assistant (its address answers "not found") and the log
says: "The assistant is switched off: its settings would allow orders. Set
OPENALGO_MCP_READ_ONLY=1 and MCP_OAUTH_WRITE_SCOPE_ENABLED=False." An AI setting never stops
trading. Under these locks nothing else changed: every order from any source still meets the risk
guards and the kill switch. A third lock needs no setting (v0.27.0): SUDARSHAN names every tool
that may run, and one that is not on its list is not registered, not listed and not answered.

**Ending its access, at once.** Each of these ends every AI connection on its next request, not
after the 15 minutes its pass would otherwise last, and closes any connection it holds open:

- the kill switch, at every stage of the risk guard (from v0.27.0; before that only once the guard
  covered Live orders);
- Disconnect the assistant on the System page;
- the Remote MCP page's own kill switch ("Revoke all MCP tokens");
- a logout, a password change or a password reset.

Turning the kill switch off, or logging in again, brings nothing back: connect the assistant
again in your AI app and give consent again. To end one app only, use Revoke beside it on the
Remote MCP page: that app is refused at its next request too, and its open connection closes,
while every other app keeps its access (from v0.27.0; before that its pass could still work for
up to 15 minutes). The same app added again is a new one to SUDARSHAN: the pass it held before
stays refused.

**The Agent page** (`/agent`) is OpenAlgo's own chat, which needs a paid model key. SUDARSHAN
leaves it as it ships: not set up, with its trading switch off. The kill switch stops it too.

**From a laptop instead (M17.2).** OpenAlgo's MCP server can also run on a laptop
(`mcp/mcpserver.py`, started by Claude Desktop or Claude Code). Use it only if the connector
cannot be added, and then:

- set `OPENALGO_MCP_READ_ONLY=1` in that client's settings for the server. Without it the laptop
  is offered every tool, the order tools included;
- the API key you give it is an order-capable secret now sitting on that laptop: treat a lost or
  lent laptop as a lost phone ("Signing out every device, and a lost phone" above, steps 2 and 3);
- reach the server through SSH only, never by opening a port:
  `ssh -N -L 5000:127.0.0.1:5000 <you>@<server>`, with `http://127.0.0.1:5000` as the host.

**Under the gthread worker** (`OPENALGO_WORKER_CLASS`; eventlet is the default) the app reads a
request's body of up to 64 KB before it answers (`sudarshan/small_body.py`, for every route).
gunicorn 25.3 otherwise loses the next request of a connection on which the app refused one without
reading it, and an AI app keeps its connection open. A longer body, or one sent without its length,
is gunicorn's own to mend.

Tests: `sudarshan/assistant/tests/`, `sudarshan/tests/test_small_body.py`,
`sudarshan/guard/tests/test_guard_migration.py`.

## Order flow: who bought and who sold (D17)

The Order flow page (the menu, and "Order flow" in the phone chart's settings) shows, for NIFTY's and
BANKNIFTY's near futures and up to 8 instruments of your own, who was the aggressor: each bar's delta
and the cumulative delta under the candles, or the footprint, the volume sold at the bid and bought at
the ask at each price. `sudarshan-flow` counts it all day from the prices the feed already takes,
whether a page is open or not, and keeps today and the 10 trading days before.

It is worked out from Upstox's prices, several a second, not from every trade: the volume of a price is
the rise of the day's volume, and its side is told by the quotes just before it. What cannot be known
(the opening auction, a restart, a cut in the feed) is counted as not judged and shown as such.

It ships **switched off**: turn it on under Menu, Features. Turned on before 09:15 it has the whole
day; later, from that moment. It places no order and reads nothing of your account. How it counts and
what it does in each case: `sudarshan/flow/README.md`.

## The TRINETRA view (M13)

TRINETRA's readings reach SUDARSHAN only through a letterbox: a folder SUDARSHAN owns
(`/var/spool/sudarshan-signals/in`), into which TRINETRA's operators add one small publisher.
`sudarshan-signals` (127.0.0.1:5588) reads it once a second, keeps the readings and their
timeline in `/var/lib/sudarshan-signals/signals.db`, and shows them on your screens with how old
they are. Nothing of TRINETRA's is ever opened, asked, restarted or changed from here; the whole
contract, and the page to hand TRINETRA's operators, is `sudarshan/signals/README.md` (section
1). The view ships **switched off** (`SUDARSHAN_SIGNALS off` in "OpenAlgo settings that ship with
a release"); while it is on and the set-up below has not been run, the TRINETRA page says
"TRINETRA is not connected yet" with the line to run.

### When TRINETRA runs on a server of its own (B9)

It cannot write a file here, so it hands its documents in over ssh, with a key that can do nothing else.
On this server, in the app's folder, with TRINETRA's public key in a file and the address its server calls
from:

1. `sudo sudarshan/ops/signals/remote.sh --key <file.pub> --from <address>` (add `--dry-run` first to see
   what it would do). It makes the account `trinetra-post` (no password, in no group but its own), puts
   the one program that key may run into `/usr/local/lib/sudarshan/`, writes the key with nothing else
   allowed, runs the letterbox's set-up below with that account, tries it and says `PASS.` sshd's own
   settings are read and never changed. Running it again is safe; with a new key or address it takes the
   old one's place.
2. Its last line is this server's own host key: TRINETRA's operators put it into their known hosts.
3. From TRINETRA's server the command `check` answers `ready` (section 1 of `sudarshan/signals/README.md`).
4. Turn the TRINETRA view on under Menu, Features.

To shut the way: `sudo sudarshan/ops/signals/remote.sh --remove`. The key goes first, then the account, its
files and the letterbox's number. After a server is rebuilt, run step 1 again.

### The letterbox's one-time set-up (M13.3)

For a TRINETRA on this same server; the set-up above runs it by itself.

1. Ask TRINETRA's operators which account TRINETRA runs as, and give them section 1 of
   `sudarshan/signals/README.md`. Their publisher stays behind a switch of their own until they
   choose.
2. On the server, in the app's folder:
   `sudo sudarshan/ops/signals/bootstrap.sh --publisher <that account>`
   (add `--dry-run` first to see what it would do). It makes the letterbox (owner `sudarshan`,
   mode 1733) and writes the account's number to `/etc/sudarshan/signals.env`, then says
   `PASS.` It reads the system's account list for that number and nothing else; it touches
   nothing of TRINETRA's. Running it again is safe ("Nothing was changed").
3. Check it as SUDARSHAN's account: `sudo -u sudarshan .venv/bin/python -m sudarshan.signals.check`.
   It writes one file into the letterbox as an account that is not TRINETRA's and sees it refused,
   then says `PASS.`
4. Nothing needs a restart: the service notices the set-up within a minute.

After a server is rebuilt, run step 2 again: the letterbox is a queue and is not backed up
(`signals.db` is). Tests: `sudarshan/signals/tests/`, `sudarshan/ops/tests/test_signals_bootstrap.py`,
`sudarshan/ops/tests/test_signals_remote.py`.

## The date sentinel (CI)

A test that mixes the real clock with a fake one passes for days and then fails when the calendar
moves on (the store stamped with the wall clock, the view judged on a clock fixed at an earlier
day). The date sentinel finds the next one before it goes off. It runs the SUDARSHAN backend tests
(the four shards of `sudarshan/tests/ci_shards.py`) and upstream's `test/test_strategy_module_*.py`
and the frontend's vitest suite (three shards; not the phone specs, which need a real browser) under
libfaketime with the clock shifted ahead by 1, 7, 30 and 100 days, plus a control run at 0.

- **Where:** `.github/workflows/sudarshan-date-sentinel.yml`, nightly at 02:47 IST (21:17 UTC) and
  by hand (`gh workflow run sudarshan-date-sentinel.yml --ref <branch>`). A schedule only fires
  from the repository's default branch; a dispatch works from any branch that has the file. It is
  never on push or pull request and is not a required check. It opens no issue and posts nowhere:
  a red run is the signal.
- **Locally:** `sudo apt-get install -y faketime`, then `scripts/date_sentinel.sh <days> [1|2|3|4|upstream|fe1|fe2|fe3|all]`
  (`PYTHON=` picks the interpreter; results land in `date-sentinel-out/`).
- **Reading a run:** one job per offset and part, named `+<days>d, <part>`. Each uploads an artifact
  `failing-tests-<days>d-<part>` holding `failing-<days>d-<part>.txt` (one failing test id per line),
  the junit file and the log. The job summary names the real date of the run and the date the
  tests saw; only the pytest process is shifted, so the steps around it report the real date.
- **A bomb** is a test that fails at +N days and passes at +0 (the control). A test that fails at
  every offset including +0 is an ordinary failure. A test that fails at +100 only, or at +30 and
  +100, names the day it goes off: work out the date from the real date plus the offset. The fix
  goes in the test (put the store and the view on one injected clock, and give every timed test a
  named moment), not in the product, unless the product itself gets the date wrong.
- **What it cannot judge:** libfaketime shifts the times `stat` reports but not the kernel's own, so
  the sentinel's pytest plugin corrects `os.utime` for the shift; a shell tool that reads file ages
  with coreutils `stat` or `find` still sees the real ones. A test that cannot run under libfaketime for a reason unrelated
  to dates is listed with its reason in `sudarshan/tests/date_sentinel_skips.txt`; the run's summary
  prints every such skip (`date sentinel: tests skipped by name`), and nothing is skipped silently.
