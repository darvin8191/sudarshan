# सुदर्शन / SUDARSHAN screener (M9)

The owner's screens, judged on the live feed's candles: a screen is a set of conditions over a
universe (F&O stocks, futures, a NIFTY list, option strikes or a watchlist), checked at every
candle close of its timeframe or once after the close, ranked, and fed into a watchlist of the
owner's choosing. Every run can raise one alert through sudarshan-alerts.

The engine is pure Python under `sudarshan/screener/` (`spec`, `engine`, `library`, `price`,
`patterns`, `options`, `bars`, `candles`, `membership`, `alerting`, `words`, `presets`), pinned
by golden vectors in `tests/vectors/*.json`. The service `sudarshan-screener` (this directory's
`service.py`, run as `python -m sudarshan.screener`) owns `screener.db` under
`/var/lib/sudarshan-screener`, listens on `127.0.0.1:5584` only and talks to the feed, OpenAlgo
and the alerts service over loopback. OpenAlgo's bridge is `blueprints/sudarshan_screener.py`.

## Switch and settings

Off by default, and v0.6.0 ships it off. `/etc/sudarshan/screener.env` (root:sudarshan 640) is
made by `sudarshan-deploy` on the first install that ships the unit, from
`sudarshan/ops/deploy/screener-env.conf`, with `SUDARSHAN_SCREENER='off'`; the deploy never
changes a value the owner wrote there and never writes `on`. Switching it on is the owner's own
edit, after the replay check on a recorded day with the screener still off (below, its second
block); the live session's checks follow on the day (`sudarshan/CHANGELOG.md`, v0.21.0, "Checks
after the install", step 9). Switched off, the service drops the instruments an earlier run
claimed at the feed.

**Switching it on.** Before 09:00 on a trading day that is not an expiry day: not a Tuesday
(NIFTY's weekly expiry, and the monthly one of every NSE index and stock) and not a Thursday
(SENSEX's weekly expiry); a holiday on either day moves that expiry to the trading day before,
which is then the one to avoid. In the SSH session:

```bash
sudo grep -n '^SUDARSHAN_SCREENER=' /etc/sudarshan/screener.env      # shows 'off'
sudo sed -i "s/^SUDARSHAN_SCREENER=.*/SUDARSHAN_SCREENER='on'/" /etc/sudarshan/screener.env && sudo systemctl restart sudarshan-screener
curl -s 127.0.0.1:5584/health | python3 -m json.tool      # "enabled": true, "store": "open", "record": "on"
```

The second line changes the switch alone: `SUDARSHAN_SCREENER_RECORD` stays as it is (the day's
closing record runs whenever the screener is on). If the first line shows nothing, run
`sudo sudarshan-deploy` once (it adds the missing line, switched off) and start again. To go back,
the same second line with `'off'`; the screens and their runs stay in screener.db.
A start after 09:15 is not lost, but every instrument a screen follows was not watched from the
open, so each screen's first candles read "Not checked" (Storage, below), and the evening compare
prints those runs as `explained:`.

The deploy installs the unit and the ring's `sudarshan.slice` (CPU weight 100, the ring's share
before the slice named one: at most half the CPU when the box is busy), logs `migrate --status` before each start, checks
`127.0.0.1:5584/health` after it (a WARNING in its log when it does not answer, never a rollback),
copies `screener.db` into every backup and puts it back on a rollback.
`sudarshan-deploy --remove-ring sudarshan-screener.service` takes the service out (the unit goes,
its claims at the feed are dropped, its database is copied to a backup folder, the state folder
and this file stay). A plain `systemctl stop` keeps the claims for the restart, as market alerts
do: to stop the screener for good, switch it off or remove it.

| setting | default |
|---|---|
| `SUDARSHAN_SCREENER` | `off` |
| `SUDARSHAN_SCREENER_RECORD` | `off` (the day's closing record while the screener is off) |
| `SUDARSHAN_SCREENER_HTTP_PORT` | `5584` |
| `SUDARSHAN_SCREENER_FEED_URL`, `SUDARSHAN_SCREENER_FEED_ZMQ` | `http://127.0.0.1:5580`, `tcp://127.0.0.1:5581` |
| `SUDARSHAN_SCREENER_OPENALGO_URL` | `http://127.0.0.1:5000` |
| `SUDARSHAN_SCREENER_ALERTS_URL` | `http://127.0.0.1:5582` |
| `SUDARSHAN_SCREENER_PORTFOLIO_URL` | `http://127.0.0.1:5583` (the ex-dates) |
| `SUDARSHAN_SCREENER_MAX_KEYS` | `320` (at most 700) |
| `SUDARSHAN_SCREENER_MAX_ACTIVE` | `12` intraday screens |
| `SUDARSHAN_SCREENER_OPTION_STRIKES` | `10` each side of the money |
| `SUDARSHAN_SCREENER_STOCK_IV` | `on` |
| `SUDARSHAN_SCREENER_KEEP_DAYS` | `100` (never under 90) |
| `SUDARSHAN_SCREENER_LOG_LEVEL` | `INFO` |

The first line below reports the database's version without touching it; the second shows the
release, the state, the store's counts and each job:

```bash
cd /opt/sudarshan/apps/openalgo && sudo -u sudarshan .venv/bin/python -m sudarshan.screener.migrate --status
curl -s 127.0.0.1:5584/health | python3 -m json.tool
```

## API: the contract between the service, the bridge and the page

The page calls OpenAlgo at `/sudarshan/screener/api/...` with its session; the bridge checks the
session (401 in the envelope), that it is the owner's (403 for any other session, reads
included), CSRF on writes and a limiter per class (reads 120 a minute, writes 60, previews 6),
then forwards one sealed request to the service and passes its answer back. The table is
`sudarshan/screener/contract.py` (`OPS`); the page's copy is
`frontend/src/sudarshan/screener/types.ts`.

| route | method | op | args |
|---|---|---|---|
| `/state` | GET | `state` | - |
| `/screens` | POST | `create` | `{spec, status?: "active" or "paused", request_id?}` |
| `/screens/<id>` | PATCH | `update` | `{version, action: "edit" (+ `spec`), "pause", "resume", "alerts_on", "alerts_off"}` |
| `/screens/<id>` | DELETE | `delete` | `?remove_added=1` |
| `/preview` | POST | `preview` | `{spec}` |
| `/screens/<id>/results` | GET | `results` | - |
| `/screens/<id>/runs` | GET | `runs` | `?before=&limit=` |
| `/runs/since` | GET | `runs_since` | `?after=&limit=` |
| `/runs/<id>` | GET | `run` | - |
| `/runs/<id>/csv` | GET | `run_csv` | - |
| `/alerts/seen` | POST | `alerts_seen` | `{screen_id?, through?}` |
| `/membership` | GET | `membership` | `?list=&screen=` (one at least) |
| `/membership/<id>` | PATCH | `membership_update` | `{version, action: "pin", "unpin", "dismiss", "restore"}` |
| `/presets`, `/universes`, `/today` | GET | `presets`, `universes`, `today` | - |
| `/lists/check` | POST | `list_check` | `?list=NIFTY500`, the file's bytes; the op gets `{list, symbols, bad_lines, bad, repeated}` |
| `/lists` | POST | `list_keep` | `{list, symbols, as_of}` |
| `/screens/<id>/returns` | GET | `returns` | `?days=10\|30\|100&all=1` |
| `/breadth` | GET | `breadth` | - |

Every answer is one envelope:

```json
{"status": "success", "enabled": true, "data": {...}}
{"status": "success", "enabled": false, "data": null, "message": "The screener is switched off on the server."}
{"status": "error", "error": {"code": "refused", "message": "Type a number, like 55 or 2500.50.", "field": "c1.right"}}
```

The page acts on `error.code`, never on the HTTP status: `not_ready` (501), `bad_request` (400),
`not_found` (404), `version_conflict` (409), `refused` (422, `field` names the line of the
screen), `unavailable` (503), `not_confirmed` (504: a write was sent and no answer came back),
`unauthorized` (401), `forbidden` (403), `rate_limited` (429). The sentences shared word for word
are `contract.WORDS`.

What the data carries (the shapes of `types.ts`):

- `state`: `enabled`, `engine` (`state`, `line`: the words under the header, `real_time`,
  `next_at`), `screens` (each a `ScreenRow`: `id`, `version`, `name`, `status`, `status_reason`,
  `where` (the conditions in words), `spec`, `matches`, `entered_today`, `added_count`,
  `target_name`, `list_id`, `next_check`, `last_run_id`, `alerts`, `alerts_paused`,
  `unseen_alerts` (its runs that raised an alert he has not looked at), `updated_at`), `limits` (`active`, `active_used`, `max_keys`), `last_run_id` (the newest run
  the service holds, for the catch-up), `server_time`, `past` (`on`, `sessions_15`: the earlier sessions
  of 15-minute candles read so far, and `words`: what a line rests on, `quarter` for candles of 15, 30,
  60, 120 and 240 minutes and `other` for the rest, said under the candle chips where it is built).
- `create` and `update`: one `ScreenRow`; `delete`: `deleted` (the id) and `removed_from_list`
  (with `remove_added`: the screener's items in the list that no other screen wants, which the
  queued list sync then takes out; the screen's membership rows stay for the history).
- `results`: `screen_id`, `run` (a `RunRow`: `id`, `screen_id`, `at`, `candle` ("10:00 to
  10:15"), `matches`, `entered`, `exited`, `missing`, `not_checked`, `status`, `marks` (words),
  `alerts`), `rows` (each a `ResultRow`: `member_id`, `key`, `symbol`, `exchange`, `rank`,
  `values` ("Close 120.00 · RSI 61.2"), `forming`, `chip` (icon, text, tone, name, note),
  `ltp`, `change_pct`), `not_checked` (`count`, `reasons`, and `groups`: each a `reason` in
  words, its `count` and its first five `symbols`, the largest group first). Rows are the run's matches best
  ranked first as the screen ranks them; matches the list could not take are counted in the
  run's marks ("2 more matched, waiting for the next check (at most 1 added a check)").
- `runs`: `runs` (`RunRow`s, newest first) and `more`; `run`: `screen_id`, `run`, `rows` (that
  run's whole match set: from its values while they are kept, else replayed from the day's first
  run and its changes), `not_checked`, `values_note` ("Values are kept for 7 days; the list for
  100 days." once the values are gone, else null); `runs_since`: `runs` (oldest first) and `more`.
- `run_csv`: `filename` and `text`, the shape every SUDARSHAN export answers and the page hands
  to the phone: that run's match set as the screen ranks it, with the prices of the run, then
  what was not checked, grouped. The name is ASCII whatever the screen is called
  (`SUDARSHAN_Screener_<screen>_<YYYY-MM-DD>_<HHMM>.csv`, the candle's close in IST; a name with
  no Latin letter or digit becomes `screen<id>`); a text cell a spreadsheet would run as a
  formula is written as text; lines end CRLF after a byte-order mark.
- `alerts_seen`: `seen` (how many were marked) and `unseen_alerts` (how many are left). It marks
  a screen's alerts looked at, or every screen's without `screen_id`, up to run `through` (the
  newest the page showed, so an alert that came after stays new). The page sends it when a
  screen is opened and when a run raises an alert while its page is on screen.
- `preview`: `label` ("Preview on the 10:15 to 10:30 candle, not saved"), `count`, `first` (at
  most 25 `ResultRow`s), `not_checked`, `needs`, and `spec`: the screen as the compiler took it, complete
  (what the page fills the rule builder with when the draft came from outside, below).
- `membership`: `rows` (each a `MemberRow`: the membership fields with `chip`);
  `membership_update`: the row.
- `presets`: `presets` (the Library cards: `key`, `name`, `about`, `usable`, `where`, `spec`,
  `reason`; seven are always usable, the others say what they wait for: the day's closing record,
  the past days and their 15-minute candles (`history/README.md`), the NIFTY 500 list (the card then
  has `list`, and the page offers to take its file), or
  the daily delivery file); `universes`: `universes` (each `kind`, `label`, `note`, plus `id`,
  `underlying` or `list_id`; the owner's own watchlists are not listed, the page has them) and
  `given`: NIFTY 100, 200 and 500, each `id`, `name`, `as_of`, `shares`, `old` and its `line`;
  `list_check`: `found`, `missing`, `lines` and `cost` in words, `symbols`, `today` and `kept` (the
  list there is now); `list_keep`: `given` again;
  `today`: `screens` (`id`, `name`, `entered`, `exited`, `matches`),
  `recent` (`symbol`, `exchange`, `kind`, `at`, `screen`: the day's real entries and exits, from
  the membership), `unseen_alerts` (runs that raised an alert and were not opened since, of the
  screens still there; a digest dropped for good is not one), `session`.
- `breadth`: `at` (the minute it is read at), `line` (the sentence the page shows) and `figures`
  (each `what`, `label`, and `n`, `of`, `total`, `pct`, or `why` in words); `at` and `line` are
  null while no Active screen follows the F&O stocks or their futures.

Units everywhere (cross-design X3): prices in paise as integers, percentages as decimal strings,
instants in epoch milliseconds, a trading day as `YYYYMMDD`.

Live updates reach an open app over Socket.IO: the app emits `sudarshan_screener_join` (the owner
only) and then receives `sudarshan_screener_run` (`{screen_id, run_id, run_key, at, candle, counts: {matches,
entered, exited, missing, not_checked}, entered, exited, more_entered, more_exited, marks, alert}`: at most 40 names a
side, the counts carry the rest; `alert` says the run raised one), `sudarshan_screener_lists` (`{list_id}`: a target list changed) and
`sudarshan_screener_state` (`{engine, screens: [], removed: []}`, sent whenever the engine line's state or
words change, so an open page never keeps "Real-time" after the feed stops). `sudarshan_screener_breadth`
carries the whole answer of `breadth` once a minute, 5 s after the minute's end, and only when it
says something else than the last one. The service's two internal routes
(`/sudarshan/screener/internal/watchlist?op=watchlist_read|watchlist_apply` and
`/sudarshan/screener/internal/push`) are sealed under their own purpose, refused with 404 when
nginx forwarded them, and never called by the page.

**A draft from outside (D35).** `/screener?new=1#draft=<letters>` opens the editor filled in with a
screen written elsewhere: the assistant's link (`sudarshan/assistant/draftlink.py`), or the same draft
pasted under New, Paste a draft (the link or its JSON). The letters are the draft's JSON, compressed,
with a checksum, so a link with a wrong letter is refused; what stands after `#` is in no request, so
no draft is in a log of the server, and a login on the way keeps it (`openAfterLogin.tsx`). A draft is
untrusted: the page (`draftLink.ts`, `NewScreen.tsx`) unpacks at most 32 KB, sends the object to
`preview`, and fills the builder from the `spec` that comes back, never from the draft itself. One
the compiler refuses says why in its words. Nothing is saved or runs before Save.

## Dashboards

**The dashboard (lane B, M9.16).** The Dashboard view's layout lives in `screener.db` (step 4: `dashboard`
and `dashboard_widget`), behind one version that every write names; the first change (version 0) turns
the suggestion (a table for each Active screen, newest first) into the stored layout and then applies
itself. A widget is addressed by its screen and its kind, never by an id (the route's one `<id>` is the
screen id): `GET /dashboard` (`dashboard`: `version`, `suggested`, `widgets`, `limits`, `last_run_id`),
`GET /dashboard/widgets/<id>?kind=` (`widget`: one card; its `line` is the card's own: the next check is its screen's, and a count card says "Checking", never "Real-time"), `POST /dashboard/widgets` (`widget_add`:
`{version, screen_id | preset, kind?, rows?, sort_by?, value_clauses?, start?, when?}`; a preset makes its
screen and the widget in one transaction, a screen that would pass the Active limit is added Paused and the
answer's `notice` says so), `PATCH /dashboard/widgets/<id>` (`widget_update`: `{version, kind, set}`, `kind`
the widget's kind now and `set` any of `kind`, `rows`, `sort_by`, `value_clauses`),
`DELETE /dashboard/widgets/<id>?kind=&version=` (`widget_remove`) and `POST /dashboard/order`
(`widget_order`: `{version, keys: [[screen_id, kind], ...]}`, the whole layout).
A card (`dashboard.py`, pure) carries the screen's name and state, how it is checked, the latest run's
rows in the widget's order (ties by symbol), and a `line` and `not_live_words` that say why it is not live in the engine
line's own words; the `dashboard` read works cards out in position order against a 1.5 s budget and the
cards past it answer `rows_pending` with no rows, which the page reads with `widget`. Every write queues a
`sudarshan_screener_dashboard` push (`{version}`) in its own transaction, so another screen reads the
layout again; the bridge forwards every event in `contract.PUSH_EVENTS`, so a new one needs no bridge edit.
A run's push patches only a card's counts and run line: rows move once, from the card's own read.

**The Dashboard tab (lane C, M9.16).** `/screener` opens on the Dashboard, or on Screens while the dashboard
holds no card (N16.4: decided once, when the page opens on its home with nothing else asked for; the Dashboard
tab still opens it): the tab row is Dashboard, Screens,
Library, the Dashboard has no `tab` in the address, Screens is `?tab=screens` and the Library `?tab=library`,
and moving between them replaces the history entry. The sheets are in the address so Back closes them first:
`?sheet=add`, and one widget's settings at `?sheet=widget&s=<screen id>&k=<kind>` (a widget is a screen and a
kind, never an id, so a suggested layout at version 0 has addresses too); a widget row's symbol sheet is
`?sheet=symbol&k=EXCHANGE:SYMBOL&s=<screen id>&wk=<kind>`. The view reads `dashboard` once when it opens and never
on a timer; it is read again only when another screen changes the layout (`sudarshan_screener_dashboard` with a
newer version), on every reconnect's catch-up (whether or not a run moved), when the engine's state changes, and,
while the layout is only a suggestion, when a screen is added, removed, paused or resumed. Cards past the read's budget (`rows_pending`) are read one
by one with `widget`, in card order. A table card shows the screen's rows (5, 10 or 20) with the price and the
change, at most two clause values, "and N more" and the screen's automatic list as 48 dp links. One live
subscription serves the whole dashboard (the shown rows of every card in card order, at most 100 prices), so a
card says "Real-time" only while its own rows tick, and says "Prices at the run" when none of its rows is
followed. A card's status, next check and engine line come from the shared state cache, so a state push
changes every card; its own words are used only while the state still agrees with them. A pushed run changes a
card's run line and counts at once and the rows move once, from that card's own `widget` read.
Adding, arranging and removing (C2): the Add sheet (`?sheet=add`) offers a screen of yours not yet on the
dashboard for the chosen kind, or a ready-made one that makes the screen and the widget in one step, shows the
screen's conditions as sentences, the rows, "When it checks" for a screen that reads day candles alone and the
"Start checking after adding" switch (off, with the screen added Paused, when the Active limit is used). A widget's
options (`?sheet=menu&s=&k=`) move it up or down (the whole order is sent at once, as `[screen id, kind]` pairs),
open its screen or remove it after asking. Settings (`?sheet=widget&s=&k=`) show the screen's full name and send
each choice (kind, rows, sort, up to two values) as one write; "When it checks" is a normal edit of the screen.
Every write names the dashboard version; a version conflict, or a widget gone while its screen is still held,
reads the dashboard again and says the dashboard was changed on another screen. With all 50 of OpenAlgo's
watchlists in use, a ready-made screen is first made on a list the owner chooses.
The count widget (C3) shows the matches now as one big figure, the day's entries and exits, the run line, the mode
chip for a day-only screen and a strip of matches at each check (one bar for each, the latest labelled; the
service's sentence is its text for a screen reader). Its line says "Checking" with the next check and never
"Real-time", since it shows no prices; a pushed run adds its point to the strip at once and the card's own read
corrects it.

## Alerts

A run worth telling (alerting.py decides) is one digest, sealed under the alerts' screener-digest
purpose and posted to sudarshan-alerts at `POST 127.0.0.1:5582/v1/screener_digest` by the outbox
(retried with backoff for 5 minutes). The alerts service records it once under
`scr:<screen_id>:<run_key>` (a retried post answers "already told"), composes the Telegram line
itself ("Screener: 15-min EMA cross, 10:30 to 10:45 candle: 3 entered: RELIANCE ₹1,428.25
(+1.20%), ...; 7 match now"), sends it through the market lane (12 a minute, fills first, 5-minute
age limit) and pushes a toast whose View opens the screen; its History tab shows the row with its
delivery chips. Pause and not-checked notes stay in the app, never on Telegram. A digest market
alerts refuse for good (switched off on the server, their shipped default: 409) is not tried
again, and a dropped digest turns the run's "Alert raised" into the reason ("No alert sent:
market alerts are switched off on the server").

## The replay check (the owner's check 7.4, after the close)

On the server, after a trading day the feed recorded, as the `sudarshan` user (`sudo -u
sudarshan`: the recording, screener.db and the calendar files are that account's to read, and
from your own login the check cannot read them):

```sh
cd /opt/sudarshan/apps/openalgo
sudo -u sudarshan .venv/bin/python -m sudarshan.screener.check \
    /var/lib/sudarshan-feed/ticks/$(date +%F).jsonl.gz --from-db --compare \
    --db /var/lib/sudarshan-screener/screener.db
```

It opens screener.db read-only (nothing is written, the service may keep running), replays the
day's ticks through the same bars, runs, membership and alert policy with each tick's own clock,
prints one line per run (`10:00  15-min EMA cross  3 matched  1 entered (SBIN)  0 left  digest:
Alert raised: 1 entered; 3 match now`) and compares each with the run the service recorded.

Passing looks like this, and the command exits 0:

```
N runs replayed from 2026-10-28.jsonl.gz
Replay check: N runs compared, all match
```

A difference on a run the service marked `late` (a restart) or `repaired` (a pause), or on a run
of a screen that counts days to an ex-date (the portfolio's ex-dates are not in a recording, so
the replay reads that line "Not checked"), is printed as `explained: ...` and still passes. So is
a difference in who entered or left, with the same number matched, on a screen that had members
from an earlier day or ones you pinned or removed: the replay starts each such member as matching
with no miss counted, reads one that left and came back that day as never carried, and knows
nothing of a pin, where the service knew how each stood (a different number matched is never
explained by this, and a screen in its first day that you did not touch is compared in full).
A run after the feed or the service paused that day is explained the same way when the service
left instruments Not checked in it or the same number matched. So is a run after the service
began to follow the screen's own instruments late that day: switched on after the open, the
screen made or resumed later, or a restart for an instrument the store held no bar of (each such
instrument's stretch from the open is its own pause, Storage below), or followed again after it
was let go; on such a day the compare holds that screen to its counts, as from the second day. A
screen made or changed after the replayed day is not replayed on it. The replay walks the clock on from the recording's last tick to the day's
last check, so the 16:05 after-close checks and a last candle held for the closing auction are
made and compared too, for the candles that had closed when the recording ended; and it reads
from screener.db what a run reads from the day's closing record (yesterday's open interest, the
stored IV days). Any other line starting `DIFFERENT:` fails the check (exit 1):
read the journal (`journalctl -u sudarshan-screener --since today`) for that run's time. Exit 2
means the check could not run (no recording, no screener.db, no universe yet); the message says
which. Each screen starts the day with the members it carried from earlier days (one a check or
the owner touched that day is taken as matching at the start, or as dismissed if the owner
dismissed it), and only that day's runs are compared.

Before the screener was ever switched on there is no screener.db (switched off it never makes
one), so the first replay check runs one preset over the stocks the feed recorded that day, with
`--spec` (one screen as JSON) and `--keys` (what CI runs on synthetic recordings):

```sh
cd /opt/sudarshan/apps/openalgo
DAY=/var/lib/sudarshan-feed/ticks/$(date +%F).jsonl.gz
sudo -u sudarshan .venv/bin/python -c "import json; from sudarshan.screener.presets import preset; print(json.dumps(preset('vwap_reclaim').spec))" > /tmp/screen.json
KEYS=$(sudo -u sudarshan .venv/bin/python -c "import sys; from pathlib import Path; from sudarshan.feed.replay import read_ticks; print(','.join(sorted({k for k, _, _ in read_ticks(Path(sys.argv[1])) if k.startswith('NSE_EQ|')})))" "$DAY")
sudo -u sudarshan .venv/bin/python -m sudarshan.screener.check "$DAY" --spec /tmp/screen.json --keys "$KEYS"
```

It passes when it prints a line for each 5-minute close of the session and ends with "N runs
replayed from ...", exit 0. Nothing is compared yet, since the service has made no run, and each
stock is named by the end of its key (its ISIN): the comparison with TradingView is the live
session's, on the phone.

## Storage

`screener.db` (schema 9, `migrations.py`; step 2 adds each bar's running volume `cum` and last
trade time `last_trade`, step 3 a pause's `key`, step 4 the dashboard and its widgets, step 5 a
run's `alerted` and `alert_seen_at`: whether it raised an alert and when the owner looked at it;
runs recorded before are filled in from their own alert line and taken as looked at; step 6 the
`entry` table, M9.20: one row for each entry a run made (membership's ENTERED, never a match back
inside its grace, the day's first run's baseline or a match that waited for room in the list),
with the price at its check, its candle and timeframe, and the screen's conditions then as
`forward.rule_of` (sha256 of its universe, run and conditions), its exits once worked out, kept
as long as the runs; nothing is backfilled, and `meta.entries_since` says when the file began
keeping them; step 7 the day's closing record, M9.25: `iv_daily` made again so that a figure not
measured is empty with its reason (`missed`), with the monthly `expiry` its ATM IV is of, the
nearest expiry's `near_iv` and `near_expiry` and `measured_at`, and `oi_daily` gains `at`, the time
of the frame its open interest came in, and an index on its session; step 8 the days before today
(`history/README.md`): `day_candle`, `day_read`, `chain_day` and `entry.bench`; step 9 their 15-minute
candles: `m15_day` and `m15_read`): screens and their
state, runs with their changes and values (kept 100
and 7 days; an instrument a run could not judge has no row of its own: the run keeps them
grouped by reason in one value row, `*not_checked`, and a not-checked instrument is never an
"out" or a miss), membership per screen, list and instrument (`first_seen`, `last_seen`, `exited_at`,
`pinned`, never pruned, kept when a screen is deleted), the list as last seen (each add recorded
before it is sent), the alert marks per session and the pauses (kept 7 days), the outbox (list
syncs, digests, pushes), universes, today's bars, history coverage, the daily OI and IV stores, and
the seen mark (every 10 s). One writer thread, `BEGIN IMMEDIATE` on every write, versions on every
owner edit and run.

The service runs the steps on the file when it starts. `upgrade/migrate_sudarshan_screener.py`
runs the same steps from `upgrade/migrate_all.py` (listed, not required) and reports them with
`--status`; it changes nothing, and says why, when there is no file yet (the screener never
switched on), when the file is not the upgrading user's to write, when the file is from a newer
release, and while the service is running (it has migrated the file already).

`bar_today` holds one trading day: a start or midnight clears every earlier day and restores only
today's bars, each with its running volume, so a restart's first bar carries its own volume. A
restart opens a pause from the last seen mark: a candle that holds minutes the screener did not see
is "Not checked", never judged whole. An instrument no screen followed for a while (a screen paused
and resumed, a watchlist that could not be read, the key limit) counts its volume again from when
it comes back, and the stretch is kept as that instrument's own pause (with its key, written open
when the instrument is let go and closed when it comes back, so a restart in between keeps it
from the let-go): its candles that hold the stretch are "Not checked" too. A start that cannot follow
anything at once (OpenAlgo's master contract downloading) counts the wait the same way for every
instrument it had bars of. An instrument first followed after 09:15 (the first screen on its
universe made or resumed later, or a restart for an instrument the store holds no bar of) was not
watched from the open either: that stretch is its own pause too, so its first candle reads "Not
checked" while its later candles are judged. A stretch before the open, or of 10 s or less, changes
nothing.

The day candle is the exchange's: its open, high and low come from the day candle every full-mode
frame carries (the pre-open price is the open, as on every broker's chart), as it stood at the
latest trade judged, and its volume is the exchange's running total there, the pre-open included.
Until a frame has carried that candle (after a restart, until the next trade) they read "Not
checked: the day's open, high and low are not known yet", never the first trade's. A stretch
nobody watched earlier in the day no longer blanks the day once a trade after it has come; a
pause after the latest trade still does. A start before the open that hears no pre-open frame
(Upstox sends none from 09:08 to 09:15) takes the first trade of the session as its baseline, so
the pre-open volume is in no bar.

## The day's closing record (M9.25)

Upstox keeps no history of implied volatility to read back, so the screener records each session
from the feed's ticks (`record.py`), in two writes a day, at instants taken from the market
clock's sessions:

- five minutes before the cash close (15:25), one `iv_daily` row each for NIFTY and BANKNIFTY:
  the ATM IV of the nearest monthly expiry at least 2 sessions away (the series a rank reads), the
  nearest expiry's ATM IV, its ATM straddle, and PCR and max pain of its 21 strikes nearest the
  money (not of the whole expiry, as the Options page's PCR is);
- five minutes after the F&O close (15:45 until 6 Dec 2026, 15:50 from 7 Dec; a special session
  by its own close), one `oi_daily` row for each futures or option contract the screener follows
  that does not expire that day: the last open interest the feed delivered by then, with its last
  price and volume (the feed's figure, not the exchange's published one), and India VIX's last
  value by the cash close on the IV rows. Each underlying's nearest future is kept a second time
  under its underlying (`near:RELIANCE` in the key column, no new column): a contract's key says
  nothing once it has expired, and the OI percentile ranks today among months of days. The first
  record of this release fills the days recorded before it from the contracts still listed, each
  from the first day of the month it expires in: a future is the nearest only from the last
  expiry day on, and its rows from before that day (kept when a screen or the index sets followed
  it as next month's) are another contract's open interest. That expiry day is not known once
  its contract has left the master, so the sessions between it and the month's first day, five
  at most, stay unfilled and the 20-day wait is that much longer. The fill first ran in v0.26.0
  with this limit, so no database holds a fill without it.

From 15:10 to a minute after the second instant it follows the two indices, India VIX, each
underlying's nearest expiry (21 strikes), its monthly expiry's ATM strike and one each side, the
futures of the nearest two expiries, and the nearest future not expiring that day of every
underlying on NFO and of BFO's indices (about 210, the build-up board's yesterday: on an expiry
day the next month), beside the screens' instruments and outside their key limit (about 310 keys
inside the screener's feed quota of 700; a key a screen follows too counts once); outside that
window, nothing. What the quota cannot hold is cut from the futures first, then the index sets,
and the journal and `/health` (`parts.record.left_out`, by set) say how many, and name the first five
contracts of each set (`left_out_first`). A figure
that cannot be measured is left empty with its reason (`missed`); an instant the service was not
running at stays empty, and `/health`'s `record` part says so. A holiday writes nothing.

The record runs whenever the screener is on. With the screener off, `SUDARSHAN_SCREENER_RECORD`
on runs it alone: the store opens, only the feed job runs, no screen is judged, and the API
answers `state` as off (the service adds `record: "on"`, but OpenAlgo's bridge hands the page only
the off answer, so the Screener page reads switched off; `/health`'s `screener_state.record` says
`on`), `day_record` (one underlying's recorded
sessions, its IV rank and percentile once 20 are recorded, and the days worked out from closing prices
below, each marked `worked_out`) and `oi_record` (the build-up
board's yesterday: the futures' open interest of the newest recorded session before today, with
`expected`, the trading session before today; the rows come only when the two are the same, each
with today's OpenAlgo symbol, so a missed session is named and never measured from). It ships
off; with both switches off the board says the record is not kept.

A run reads the record: "OI since yesterday's close" takes the previous session's row, IV rank and
percentile the stored sessions before today, India VIX's rank its recorded closes, IV change
over a day candle the nearest expiry's ATM IV of the session before, and OI percentile each
underlying's nearest future on the days before.

**The days before the record began** (D9, v0.31.0). Upstox keeps no IV, but it gives the day candles of
expired options (Upstox Plus), so the ATM IV of each of the last 252 sessions the table holds no row of
is worked out from that day's closing prices by the record's own rule, in the evening, one request at a
time (`history/iv_past.py` and `iv_reader.py`; history/README.md says when and how). It works while the
feed's request governor is on, with the screener on or with the record alone. Such a row holds the ATM IV
and its expiry only, and says what it is: `iv_daily.source` is `close`, a measured day's is empty (step 10
of `screener.db`). It never takes a measured row's place, one whose IV could not be measured included.
The market alerts ask for the year under a key and a principal of their own (`iv_year`, api.py; answered
with the record alone too): each index's days before today, the IV in hundredths of a per cent and
whether it was worked out, and whether the evening job still has days to read. No route of OpenAlgo's
bridge reaches that op.
A screen, a preset's wait of 20 sessions and the replay check read the measured days alone, as before:
their lines have no place to say what a day is. The Options page's IV tab and the IV rank alert (alerts/
README.md) read both, and say how many of the year's days were worked out.

IV rank and percentile compare like with like: the stored days are the monthly expiry's ATM IV,
so today's figure is read on the same expiry. A screen with such a line follows that expiry's ATM
strike and one each side (six keys an underlying, `monthly:NIFTY` in `/health`) and its index,
inside the key limit and counted when the screen is saved; it does not follow the nearest
expiry's window for it. The legs are placed on the index's price and placed again once the index
has moved three quarters of a strike from the strike they were placed on. ATM IV, IV change, the
straddle, PCR and max pain stay the nearest expiry's.

## What the screener follows, and when

- Today's sessions come from the calendar files (`/etc/sudarshan/nse_holidays.txt` and
  `nse_extra_trading_days.txt`), asked again every 30 s, as market alerts ask them: a holiday
  taken out or an extra trading day written in while the screener runs moves its price gate, its
  checks and the day's record within half a minute, with no restart.
- Universes and the claim at the feed are built when the day starts, again after 09:00 and
  whenever OpenAlgo finishes a master download (asked once a minute), and at the feed job's next
  tick (about a second) after a screen is made, edited, resumed, paused or deleted. Never while
  OpenAlgo says the download is running or its symbol table is empty: that is tried again every
  5 minutes. A screen whose universe is empty or not built yet is "Not checked: the instruments
  of this screen are not loaded yet": no member counts as a miss, nothing is taken out of a list.
- A watchlist universe is the owner's list, read through the bridge when the universes are built
  and again before each run of a screen that looks at it (once a close for the screens that
  share a list). An instrument added is followed from then, so its first candle reads "Not
  checked" as for any instrument first followed after the open; one taken out is let go. A list
  that cannot be read stays as it was last read; one that could not be read at the build is
  loaded at the next run.
- An option window waits for its index's first price, follows that index, and is built at the
  next tick after it, `SUDARSHAN_SCREENER_OPTION_STRIKES` each side of the money. One placed
  before 09:16 (on the last close or a pre-open price) is placed again at 09:16, on a price of
  the session; and any window is placed again when the index comes within three strikes of its
  outermost strike, unless the chain ends there. The strikes left behind are let go and the new
  ones are followed from then (their first candle reads "Not checked"). A window that cannot be
  read again (the master being downloaded) stays where it was and is tried again after a minute.
- A NIFTY list is offered only when it is here: NIFTY 50 and NIFTY BANK come with the release
  (`universes/<id>.txt`), NIFTY 100, 200 and 500 from the owner's own file (below). A screen on a
  list that is not here is refused when it is saved, previewed or resumed ("NIFTY 500 cannot be
  used yet: its list of stocks is not here. Give its file on the Library tab, under NIFTY lists, or
  choose ..."), and a stored one costs only itself: its universe is left out with one line in the
  journal, and every other screen is checked as usual.
- A screen that would take the screener past `SUDARSHAN_SCREENER_MAX_KEYS` is refused when it is
  saved Active, resumed, or edited to another universe: "With this screen the screener would
  follow 350 instruments tick by tick, 30 over its limit of 320. Pause another screen, or choose
  a smaller list for this one." A screen that adds no instrument is never refused, a Paused one
  is judged when it is resumed, a ready-made screen added from the dashboard is added Paused
  with the reason, and nothing is refused when the count cannot be worked out (the master being
  downloaded, a list that cannot be read). Keys past the limit all the same (a list that grew,
  a limit lowered) are not claimed and read "Not checked: past the 320 instruments the screener
  can follow tick by tick".
- A screen made, resumed or edited during the session has one check, on the latest candle closed
  by then (on time), and then follows its schedule: the day's earlier checks are never run at once,
  so no list change or alert comes for a candle that closed before the latest one. An edit within
  5 s after a close waits for that candle's check and runs no older one. A first check that a
  restart delayed, and every check a restart missed after it, is made late and marked so. A screen
  changed in the evening has one check on the day's last candle, at the change. A screen whose lines read only
  day candles is judged on the forming day candle at each close of its run's timeframe.
- From 7 Dec 2026 the 15:30 check of a screen whose members include stocks that close by auction
  waits for their prints (until 15:45:05 at the latest), and that of a screen whose members include
  an index waits until 15:45:05 for its closing value; the members decide, so a watchlist screen
  without either checks at 15:30:05. A held check holds the screen's later checks, which then run
  in order, and it is marked late only when made more than a minute after its hold ended.

- A screen checks at every close of its candles, of 1, 2, 3, 5, 10, 15, 20, 30, 60, 120 or 240
  minutes, or once a day: at market open (09:16:05, on the day's first minute), at market close (on
  the finished day, when the last of its instruments closes and its closing prints are in: 15:30:05
  to 15:45:05), or after the close (16:05, day and week candles only). Candles of every size start
  at 09:15. A size that does not divide the day leaves a short last candle (15:15 to 15:30 of 60
  minutes, 13:15 to 15:30 of 240), which is judged as it is and marked on that check: "short last
  candle: 15 of 60 minutes". Of 240-minute candles the screener keeps 180 (90 sessions): a cross fits
  there with TEMA up to 19, ADX up to 17 and EMA up to 59, and a longer one is refused in words.

- The event lines (M9.13). "Days to expiry" counts the sessions to a future's or an option's
  expiry, read from its symbol; an expiry on a holiday is the session before it. "Days to
  ex-date" counts the sessions to a share's next ex-date of the kind chosen; one on a weekend or a
  holiday takes effect at the next session. The ex-dates come from the portfolio
  (`exdates.py`): its nightly corporate-actions read covers the shares the owner holds and those
  on his watchlists, inside its own Upstox budget, and the screener reads them through the
  portfolio's sealed screener purpose (`ex_dates`, `PORTFOLIO_SCREENER_API_INFO`) at start and
  after 08:05 each day, every 10 minutes while it cannot, never on a run and never from Upstox.
  A share the portfolio has not read is "Not checked: ex-dates come from the portfolio's nightly
  read, ...", never a miss; one read with nothing listed counts "none listed". `/health` shows
  the read's state, when the portfolio last read and how many shares (`parts.exdates`).

## NIFTY 100, 200 and 500: the owner's own file (M9.2 D4)

The owner downloads an index's constituents (a CSV) from the index's own page and gives the file on
the Library tab, under NIFTY lists, from the preset that waits for it, or where a screen says where
it looks. SUDARSHAN never fetches it.

1. **The file** is somebody else's bytes. The bridge reads it (`listfile.py`) and passes on symbols
   only: at most 200 KB whatever length is claimed, UTF-8 without a NUL, a header with a column
   called Symbol, symbols of capitals, digits, `&`, `_` and `-`, and within a tenth of as many shares
   as the list has. A workbook, a web page or the file of another index is refused for what it is.
   No other column and no line of the file is passed on, kept or shown; an unreadable line is counted
   and named by its number.
2. **The look** (`list_check`): the list must hold nine in ten of the shipped NIFTY 50, which all
   three hold whole, so the file of another index of the same size (Midcap 100 for NIFTY 100) is
   refused. Then each symbol in today's contract list; how many are there, which are not, and what a
   screen on the list costs. Nothing is kept. A file older than the list that is here says so on the
   page before he agrees, and the button reads "Keep the older list".
3. **Keep this list** (`list_keep`), with the day it was downloaded (the file's own date, which he can
   change): everything is checked again and kept in `screener.db` (`meta`, no table of its own), so
   the nightly backup has it. A copy as a typed file in the state folder's `universes/` is what the
   watchlist's built-in lists of the same names read. A list older than 200 days says so everywhere
   it is shown. A share the contract list lacks stays in the list and is looked for each morning.

What 500 shares cost, measured on made-up data of the real size (500 shares, 620 sessions of days;
the server's own processor takes about twice the time):

| | |
|---|---|
| Subscriptions | none, and none of `SUDARSHAN_SCREENER_MAX_KEYS`. A screen on these lists checks once a day, after the close, on day and week candles, so its shares are not followed tick by tick (`LiveSource.listed`); one that another screen follows is judged on its ticks |
| Today's prices | one call of the feed's governor (`/v3/market-quote/quotes`, bulk) for up to 500 shares, at the first check after 16:05 (`closes.py`): 0.5 MB, 6 ms to parse and 2 ms to read. Its previous closes are held against the stored ones: a share or two that differ are splits, many at once are another day's and the stored close is used. When the answer does not come the check waits and it is asked again every minute, for 25 minutes; then the check is made and says why these shares are not checked |
| Memory | 13 MB for the earlier days of the 290 or so that are no F&O stocks (45 KB each); no 15-minute candles, which nothing on these lists reads |
| A run | Volume spike over 500 shares 0.15 s; four lines with averages of 50 and 200 days, RSI and ATR 0.16 s; never more than 9 ms before the loop has its turn |
| The evening | one request a share after everybody else's days: about 290 more, which takes the reading past the 500 it may ask in half an hour, so it ends up to half an hour later. Only while an Active screen uses the list |

## Figures on options, open interest and the market

**Greeks (M9.10).** Upstox works out each option's delta, gamma, theta and vega and sends them with
its frames; the screener computes none. A screen over option strikes reads each strike's own
(`{"opt": "delta"}`), and any screen reads the ATM call's or put's of NIFTY, BANKNIFTY or the row's own
underlying (`{"opt": "atm_delta", "underlying": "NIFTY", "side": "PE"}`): the strike nearest the index
in the nearest expiry's followed window. The sign convention is one, held in `chains.greeks_of`
whatever the feed sends, and said on the phone where the figure is picked (`catalog.OPT[...].about`,
the page's copy held to it by `test_ui_catalog_matches.py`): a call's delta is 0 to 1 and a put's
-1 to 0; gamma and vega are above 0 for both; theta is below 0 for both. Theta and vega are rupees a
share (a day; one point of implied volatility), held in paise, so they compare with a price and
divide by one. A frame over 2 minutes old is not read, and four zeros with no implied volatility
beside them are "not sent": "Not checked: no Greeks from Upstox yet". After the F&O close they read
as they stood at the close.

**Open interest over the day (M9.9).** A row's build-up, its open interest change in percent
(`oi_change_pct`) and as a quantity (`oi_change`) can be measured from yesterday's close
(`{"kind": "day"}`, the day's closing record), from the open (`{"kind": "open"}`), over the last 15,
30 or 60 minutes (`{"kind": "minutes", "n": 30}`), or over some candles. The two in the middle read the
day's own sealed minutes (`moments.py`), which carry each strike's open interest as its last trade
left it, are kept in `screener.db` and come back after a restart: what a strike stood at a moment is
its last minute that closed by then. "Since the open" is against the first minute the strike
traded in, by 09:20 at the latest. A strike first followed later ("the screener first has it at
11:02, so what it stood at just after the open is not known"), a stretch longer than the day so far
("needs 30 minutes of today, 14 so far") and a moment inside a pause are "Not checked", never
measured from another moment.
Any screen can add up the calls or the puts around the ATM (`{"opt": "atm_oi_change", "underlying":
"NIFTY", "side": "PE", "strikes": 2, "window": {"kind": "open"}}`, and `atm_oi_change_pct`): the strike
nearest the index and 0 to 3 strikes each side in the followed window, summed before the percent is
taken; one strike without its figure leaves the sum "Not checked". A window always holds three
strikes beyond the money before it is placed again, so three is the most each side.

**F&O breadth (M9.9, `breadth.py`).** One figure for every row of a run: the percent of the F&O stocks
above their VWAP (`{"breadth": "above_vwap"}`), above yesterday's close (`above_close`), or whose nearest
future is in long or short build-up since yesterday's close (`long_buildup`, `short_buildup`, by the
build-up board's own least moves: price 0.1% and open interest 1%). It is read at the run's own
candle close. A stock is counted when it traded in the last 5 minutes and its figure is known, and
the share is of those counted; with fewer than 9 of 10 it is "Not checked: only 120 of the 209 F&O
stocks have a price from the last 5 minutes", never a share of whatever happened to tick. After the
cash close it stands as at the close. A line on it makes the screener follow every F&O stock, or
every stock's nearest future, which the key limit counts when the screen is saved.

The Screener page shows the same count as one small line, "F&O breadth at 10:15: 128 of 205 above VWAP,
...", for the halves an Active screen already follows: the line itself never claims an instrument.
A dashboard card reads it the same way: `useBreadth` (`BreadthLine.tsx`) for the `breadth` op, and
`useScreenerPush` for its push; there is no timer in either.

**Rollover (M9.9, `rollover.py`).** `{"oi": "rollover"}`: next month's open interest out of this
month's and next month's together, in percent, for a row's underlying (a future's, an index's, or
the share itself), at the run's candle close. It is counted in the last 5 sessions before the
nearest monthly future expires and on that day; before that it is "Not checked: rollover is counted
in the last 5 sessions before the monthly expiry, 12 sessions away". The line makes the screener
follow both futures of every row (`{"kind": "roll", "id": "fno_futures"}` in `chains.needs`), the
whole month, and the key limit counts them when the screen is saved: at the usual limit of 320 a
screen of every F&O future does not fit ("With this screen the screener would follow 418 instruments
tick by tick, 98 over its limit of 320. 209 of them are futures for its Rollover line. ..."), one of
the NIFTY 50 list does. A future that has not traded yet today is read from the feed's frame of today.

**OI percentile (M9.9, the day's record).** `{"oi": "oi_pctile"}`, on F&O and index futures: the
share of the days recorded on which the underlying's nearest future closed with less open interest
than the row holds at the run's candle close. It needs 20 days ("Not checked: needs 20 stored days
for a rank, 7 so far") and reads up to the 120 kept. Two things it cannot tell apart, both said
where it is picked: in the week before the monthly expiry positions move to next month's future, so
the nearest one reads low on its own; and a split or a bonus changes how many shares a position is,
so the days before one are not on the same footing.

**Unusual activity (M9.11, `unusual.py`).** `{"opt": "unusual"}`, on option strikes: how many times
its usual pace a strike traded in the last 15 minutes, their volume against an average 15 minutes of
the hour before them. It reads 0, nothing unusual, unless all three hold:

- at least 1 crore rupees of premium changed hands in those 15 minutes;
- the day's volume is above the strike's open interest;
- the pace is at least twice that of the strikes on each side of it (the middle one of the 3 below
  it and of the 3 above it, call with call and put with put), so what speeds the whole chain up
  (the open, news, the last half hour, the afternoon before an expiry, an index on the move) does
  not count; the outermost strike of the window, with one side only, is held against the fastest
  on it.

Volume and open interest are the feed's `vtt` and `oi` of the same frame, read as shares
(quantity), not lots, for index and stock options alike: the volume-above-open-interest test holds
in either unit, the 1 crore floor multiplies volume by price with no lot size (in lots it would be
a lot size too strict, never too loose), and the option chain's own "42.1 L" and "1.12 Cr" read
the same figure the same way; nothing in this repository records Upstox saying so, so it is one
check on a live strike (its `oi` against the broker app's, and a multiple of the lot size).

It is "Not checked" until a strike has 75 minutes of the day behind it (10:30 at the earliest), on
the day the strike expires, when prices did not arrive in the last 15 minutes, and with fewer than 3
known strikes beside it. The definition is on the phone where the figure is picked and on the
ready-made screen "Unusual option activity" (NIFTY, at least 3 times). `test_screener_unusual.py`
runs it over whole synthetic days, each with something that is not unusual, and asks for no match.

## After entry: how a screen's entries moved (M9.20)

Each entry is kept with the price at its check (step 6 above). Its exits are worked out from the
screener's own 1-minute bars of that day, never from REST or history (`forward.py`, pinned by
`tests/vectors/forward.json`): after 1, 3, 5 and 10 of the screen's candles, the close of the
candle that ends there (carried from the last trade before when that candle had none), and the
day's close (which holds a closing auction's print and, from 7 Dec 2026, an index's closing value;
an expiring contract's day ends at its own stop). A horizon is not measured, and says why, when it
ends after the close or the check came after it (`after_close`), when it ended before a late
check (`late`), when a pause over 10 s (the feed's, the service's or the instrument's own gap)
touched the time from the check to it or its candle is not whole (`paused`), when the run kept no
price (`no_price`), when the day's bars were gone (`no_bars`), and for a screen that checks at
market close or after it, whose exits need the next days' prices (`next_day`). Today's horizon whose
candle has not closed is pending, never measured. A screen that checks at market open is judged on
a 1-minute candle, so its horizons are 1, 3, 5 and 10 minutes and the close.

The job `forward` (`forward_job.py`) keeps each day's exits from 16:15 on a trading day (after
the 16:05 checks), and looks again each half minute that evening; a start or midnight first keeps
the exits of every earlier day not measured yet, from the bars about to be cleared, with a stop of
the service that day as a pause from its last seen mark. An entry with a horizon still pending is
never kept.

The op `returns` (`returns_ops.py`, the pure `forward.report`, pinned by
`tests/vectors/forward_report.json`) answers a screen's entries in its last 10, 30 or 100 sessions
(30 when none is named, never older than the runs kept; anything else is refused with "Pick 10, 30
or 100 sessions."), made under its current conditions (the earlier ones are counted and shown with
`all`), newest first, at most 5,000 read. Today's entries are measured on the fly from `bar_today`
by the same rule, so only candles already closed count. Per horizon: `n` measured, `rose`, `fell`,
`flat` (by the move as shown), `average`, `median`, `p25` and `p75` as decimal strings (null under
10 measured), `missed` by reason, `pending`, and `note`: under 10 measured "6 measured: too few to
work out a rate.", 10 to 29 "Few entries: a rough guide only.", and for a horizon that no check of
the day can reach "Never measured: the day is over before 3 candles of 240 minutes pass after a
check.". With `screen_id`, `days`, `all`,
`tf`, `from_session`, `to_session`, `sessions`, `entries`, `counting_since` (when the file began
keeping entries), `rule_since`, `earlier`, `rows` (the newest 50: `entry_id`, `session`, `at`,
`symbol`, `exchange`, `price` in paise, `moves` and `pending`) and `words` (`title`, `sample`,
`caution`, `line`). While past days are switched on (`history/README.md`) the horizons after 1, 2, 3
and 5 sessions follow (`s1`, `s2`, `s3`, `s5`, with `sessions`; `missed` by `no_price`, `split` and
`no_days`), alone for a screen that checks after the close, and `words.sessions` says what they are;
`words.notes` are the sentences under it on what they leave out (a close that could no longer be
bought for a screen that checks after it, a day without a trade, a share that changed its code,
dividends).
Any horizon whose entries have NIFTY 50's level at both ends carries `index`: `n`, `average` (null
under 10) and `ahead` (how many did better); a row carries `index` by horizon. The moves are price
moves (a rise is +), before charges and slippage; the caution says it is not a backtest. It reads
the store, the past days in memory and the calendar files only, within 1 s, else "This took too
long to work out. Try again in a minute."

On the phone a screen's tabs are Results, History, After entry and Edit (`?screen=<id>&tab=returns`;
four fit one row at 360 px and wrap on a narrower phone or with Larger text). The After entry tab
(`screener/Returns.tsx`, words in `returnsWords.ts`) shows the server's title, the line under it
("Worked out at 14:02 from the screener's own prices.", never "Real-time"), the sample line, the
period chips (10, 30 or 100 sessions), "Show earlier entries too" when there are some, the caution,
one card a horizon (stacked upright, two columns from 40rem) with each figure signed and in
`--up` or `--down`, and the newest 50 entries. It is read when the tab opens and again 2 s after
the screen's own `sudarshan_screener_run` push or a reconnect (`useReturns.ts`), never on a timer.
A screen that checks at market close or after it shows only its sentence while past days are off.
While they are on, "In the sessions after" holds the session horizons, each with NIFTY 50 over the
same time, and an entry's line goes on with Day 1, 2, 3 and 5.

## Not built yet

What only a live read can show, and where to look for it: `history/README.md`, "What the first live
reads must show".

- Candles of 1, 2, 3, 5, 10 and 20 minutes of earlier days: only 15-minute ones are kept, so a line
  on a smaller size (or 20) starts afresh each morning. One that needs more than a day gives reads
  "Not checked: needs 151 candles of 5 minutes; a day gives 75, and of earlier days only candles of 15
  minutes are kept: use 15, 30 or 60 minutes, or a shorter length".
- The missed morning of a share first followed during the day (`history/README.md`): its 15, 30 and
  60-minute lines wait for the next day. The reader's own source cannot fill it in: the feed's
  governor takes history requests (bulk) from 16:05 to 08:30 only. It would take one interactive
  request a share as a screen is switched on (215 at once for the F&O stocks), its own queue and a
  way into the day's bars.
- NIFTY 100, 200 and 500 at each candle close: their screens check after the close only. The same
  rules work through the day on F&O stocks.
- A screen for the day's option chains (`history/README.md`): they are kept and not shown.
