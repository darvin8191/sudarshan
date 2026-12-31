# SUDARSHAN trade journal and reports (M14, M15)

Skeleton written with the contract (JF0). The owner-facing sections come with the release.

## What the journal is

The journal records every fill Upstox reports, pairs the fills of one instrument and product into
round trips ("trades"), and measures them: win rate, profit factor, expectancy, R, hold time,
equity curve and drawdown, calendar, heat map, expiry split, excursions, a week against NIFTY 50.
The reports (M15) are words and files built from the same figures: the day report, the morning
brief, the week in review, the monthly statement and the tax pack.

The pure part lives in `core/` and performs no I/O of any kind. The service, the store, the
bridge and the pages are built on `core/kinds.py`, which is the one contract.

## What the journal cannot see

The journal pairs only the fills it has seen. Three kinds of trade are not finished by them. Until
what is missing is known, each is kept out of every figure (the win rate, the analytics, the Day
report's trade count, the week in review, the monthly statement and the tax pack) and listed
apart. The first two are finished once it is (`finish.py`, next section):

- **Opened before the journal started** (status `unmatched`). When the journal first sees an
  instrument in a carry product it reads, once, what the account held of it at the start of that
  day: Upstox's overnight quantity for a derivative, its holdings (settled and yesterday's) for a
  share. The fills that run that position down are one trade whose buying (or selling) price is
  not known here: until the owner types it, the trade has no average, no gross and no live P&L,
  and it is not shown as LONG or SHORT. A delivery sale is never read as a short, read or not:
  the part of a sale past what the journal saw bought is listed the same way.
- **Ended at expiry** (status `expired`). An expiry has no fill, so a contract left open to its
  expiry never closes by itself. The day's jobs end every trade whose contract can no longer
  trade (its expiry day has passed, or it is an NSE or BSE derivative expiring that day) on its
  expiry day, and look for what its underlying settled at.
- **Closing not seen** (status `unmatched`, ended holding more than its fills took off). The
  opening is read once and the catch-up reaches back 3 trading days, so after the journal was off
  for longer (a rollback and forward, or the switch off), a share trade whose sale it missed
  would stay an open LONG for ever. Each night the 22:00 catch-up holds every open delivery trade
  of a share not traded that day against Upstox's holdings (settled and yesterday's). Where the
  account holds fewer shares than the trade, the trade is ended there, out of the figures, and
  the journal goes on from what the account holds: a later sale of the rest is listed apart, a
  later purchase is a new trade. The count is kept by its day (`key_recount`, schema step 5) and
  read again each night until the share's next fill, so a read that was wrong is put right and
  the trade comes back. If the history later brings the missed sale, the trade closes with its
  result.

## Finishing them: the settlement value and the opening price (v0.26.0)

**What a contract is worth at its expiry** (`core/settle.py`, vectors `tests/vectors/settle.json`).
A call is worth what its underlying settled above the strike, a put what it settled below, a
future what it settled at, never less than nothing. Which value that is depends on the expiry day,
so the rule is one table by its first day (`RULES`) and an old expiry keeps the old rule:

| expiry day | settles on | where the journal finds it |
|---|---|---|
| to 6 Dec 2026 | the underlying's official close of the day | the feed's previous close (`cp`) while it names that day; for NIFTY the portfolio's own index closes, once the next session has settled them |
| from 7 Dec 2026 | an index: its value from its shares' volume-weighted prices of the last half hour of continuous trading, 15:00 to 15:30; a share: its own volume-weighted price of that half hour | the average of what the price feed recorded from 15:00 to 15:30, each value weighted by how long it stood |

Sources, read on 23 Dec 2026: SEBI's circular of 15 October 2026 on the pre-open and closing
auction sessions, paragraph 4.9.1, as reported by Moneylife ("SEBI introduces 10-minute closing
auction session, revises expiry settlement rules") and by the law firm K S & K ("SEBI closing
auction session: derivatives expiry settlement"), which also says that the circular of 16 January
2026 had named the auction's own closing price for expiries from 3 August. The text of the two
circulars should be checked against this table once by a person: the summaries were read here, not
every word. The value of the closing auction, which an index's official close is now, is **not**
the settlement value from 7 December.

**An estimate, and said to be one.** The exchange weighs that half hour by volume and the feed
does not carry the shares' volumes, so the journal's average can be a few points away. The trade,
the Day report, the statement (`*`) and the CSV say "estimated". One case is certain and is not
marked: an option that would be worth nothing at every value the half hour had, with a quarter of
a per cent to spare. The average is used only when the recording covers nine tenths of the half
hour with no gap over two minutes. On an expiry day the journal claims the underlying of every
contract it holds at the feed, so another index or a share is recorded too.

**The owner's value comes first** and is never replaced: the "Settlement" box on the trade's
sheet, one value for every contract of that underlying and day, live and sandbox (table
`settlement`, kept by source). A value more than three times off the contract's own level is
refused as a slip. An unknown value is asked for, never guessed: no last price, no closing auction
price, no theoretical value stands in.

**The exercise is part of the cost.** The holder of an option that is worth something pays
securities transaction tax on that worth (the rate card's `options_exercise`: 0.125%, 0.15% from
1 April 2026). That tax is the whole estimate: **no brokerage is estimated for an exercise or an
assignment** (v0.26.0 review). Nobody places an order at one, Upstox prices its plans "per
executed order", and no rule of Upstox's for an exercise was found (looked for on 25 Dec 2026 by
search; its charges page could not be read), so Rs 30 and its GST would have been a guess. The
trade's sheet says the exercise charge is an estimate and what it holds. A worthless option, a
writer's assignment and a future have no such charge. When Upstox's actual charges for the day
arrive, the exercise takes its share of them like any order, brokerage included if Upstox took
any. To check once against a contract note of an exercised option: what Upstox charges.

**A share contract settles by delivery** since October 2019, so its result here is the contract's
own; the shares that came or went are a trade of their own, which Upstox reports as holdings.

**Opened before the journal**: the owner types what a unit was opened at and the day, once
(`own_open_u`, `own_open_day`). The trade's result is worked out from it, for the units held then;
what that opening cost in charges is not in it, and the sheet says so. It counts on the day it
ended, by its days in the hold table, and in no cell of the heat map (its hour is not known).

**Counted once.** `Tx._finished` is the one condition every figure asks: closed by its fills, or
finished here. The day report of the expiry day has its own line ("Held to expiry: 1 contract,
net ..."), because Upstox's unrealised figure of that afternoon still holds the contract. A value
that arrives later (the 22:00 catch-up, the owner) puts that day's kept report right and says so
at its end; nothing is sent again. The tax working paper has its own rule for a contract held to
expiry (`sudarshan/tax/business.py`: Upstox's own profit and loss pair, counted once).

**A trade that expired before v0.26.0** carries the day it expired on and no closing instant (the
older release wrote none). It ends at the instant its contract stopped trading whenever its result
is asked for (`finish.apply`), so the value the owner types, or the one the night's job finds,
finishes it like any other. Schema step 12 lists the instruments to pair again once after the
upgrade (table `replay_due`; `book.replay_due`, run by the day's jobs before a trade is ended at
an expiry): each such trade, and each running trade opened before the journal, whose `held_qty`
step 9 could only put at the least it held (130 held, 65 sold and bought back, read as 65).

Schema step 9 adds the columns and the table. Tests: `tests/test_journal_settle.py` (the rule),
`tests/test_journal_expiry.py` (end to end).

## Pictures on a trade (M14.4, v0.26.0)

Up to 4 on a trade (`photos.py`, `ops/photo_ops.py`, table `trade_photo`, schema step 10): a photo
or a screenshot from the phone, or SUDARSHAN's own chart from the line above it when it was opened
from the trade ("Save to this trade"). The phone makes each one smaller first (1,600 pixels on the
longest side, JPEG). The service takes a JPEG, PNG or WebP **by its bytes**, reads its size from
the header before it unfolds anything, and **draws it again** as a plain JPEG of at most 400 KB:
turned upright, on white, with nothing else the file carried (where it was taken, which phone,
bytes after its end). Limits: `kinds.LIMITS` (`photos_per_trade`, `photo_side`, `photo_bytes`,
`photos_total_mb`: 100 MB in all).

They live in `journal.db`, so **the deploy's copy and every nightly archive hold them**; at the
limit that is about half of the backups' 10 GB. A picture goes when the owner removes it and with
its trade, and what is deleted from `journal.db` is written over (`PRAGMA secure_delete` on every
connection, v0.26.0 review), so its bytes do not stay in the file's free pages or in any copy or
archive made after that; an archive made while the picture was there keeps it until the archives'
own rotation drops that archive. a trade with a picture survives a replay as one with a note does. Adding or removing
one does not move the trade's version, so a form open on another screen can still be saved. The
same request sent twice keeps one.

`photo_add` is the one op with a larger request (800 KiB sealed; every other stays at 64 KiB). The
three ops open under the owner's purpose only: the family service has no way to ask for one. The
bridge shows a picture in place, checked against its digest and its first bytes, with `nosniff`, a
content policy that loads and runs nothing, same-origin and `no-store`.

## The market's regime at entry (J1, J2, v0.26.0)

While the TRINETRA view is on (`SUDARSHAN_SIGNALS`), each trade keeps what TRINETRA's regime was
when it was opened (`context.py`, table `trade_context`, schema step 11): its reader is asked for
the readings in effect at that moment (`signals_ro.py`, `state_at`), every five minutes, for the
trades that have no row yet, live and sandbox. BANKNIFTY's contracts take BANKNIFTY's regime, every
other share or contract on NSE or BSE takes NIFTY's, as the market's; a commodity or currency trade
takes none. Where no fresh document stood, where the regime had lapsed, and for a trade rebuilt
from Upstox's history (a day and no time) the row says "not known" and stays so.

The trade's sheet says it in one sentence with TRINETRA's own label; the analytics split the
results by it, the largest group first, with each group's count of trades, the trades with no
reading counted apart, and a group under 20 trades marked as too few to go by. With the switch off
nothing is asked and nothing of what was kept is shown.

## Names in Gujarati and Hindi in a PDF (M15.6, v0.26.0)

A strategy named in Gujarati or Hindi used to be `?????` in the monthly statement and the Tax pack.
Now (`render/names.py`) it is drawn in its own letters: Pillow joins them (conjuncts, the short i
before its consonant, the marks over it) with the system's `libfribidi`, from Noto Sans Gujarati
and Noto Sans Devanagari, Regular (SIL OFL 1.1, 146 KB and 193 KB, unpacked from the packages the
app's pages already carry: `render/tools/unpack_script_fonts.py`). Each word is a small picture on
the line, with the word as its text for a screen reader; it cannot be searched for in the PDF.

On a server without `libfribidi` the name is spelled in Latin letters the way it is said
("Nifti Stredal") and the report says why at its end. No system library is installed for this, and
fpdf2's own shaping was not taken, because it needs a package this project does not carry
(`uharfbuzz`). To see which one a server does:

    uv run python -c "from PIL import features; print(features.check('raqm'))"

The CSV and the Telegram text always carry the name as it was typed. Any other script stays `?`.

## Actual charges and the tax working paper (`SUDARSHAN_TAX`)

One switch, the portfolio's too, read from OpenAlgo's `.env`; off in code.

- **Charges, night by night** (`jobs/charges.py`, a step of the 22:00 catch-up). Upstox's own
  charges are read through the portfolio (`pnl_report`, part `charges`, with `from` and `to`) for
  the last 3 trading days, for each ended month from the 3rd of the next, and then walking back
  5 earlier days a night to the journal's first fill; at most 20 reads a night. An answer that is
  all zero or empty while the journal holds fills is "not ready" and asked again, 7 nights in
  all; after that the month's row, less the days that did answer, answers for the day.
  Upstox's month is the whole account's, so it answers only in a month the journal covers
  whole: every trading day of it, from the first, checked against Upstox's list by the close
  check or rebuilt from the history (`actual.covers`). In any other month (the journal's
  first, or one with a day it was down) the trades keep the estimate and the trade sheet says
  "Upstox gave only the month's total, and the journal does not cover the whole month".
- **Into orders and trades** (`actual.py`, pure rule in `core/spread.py`). A day's row is shared
  among that day's orders (`charges_order`, schema step 6) and each order among the trades that
  hold its fills, so a day's trades add up to Upstox's total to the paisa. A trade carries the
  actual, and its net is gross less the actual, only once every order of it has a share. A
  replay keeps it; a late fill is shared again from the kept row. Live journal only.
- **Estimate against actual** (`charges_reconcile(fy)`, `core/reconcile.py`): per month and
  Upstox segment, flagged above 5%, with the part that is off most named in a sentence. A
  month the journal does not cover whole is not compared and never marked "Check".
- **A card that moves for days already held** (E95, v0.31.2: an order sent through Upstox's API
  is priced at Upstox's own figure for one, on the Plus plan too): a trade keeps the estimate it
  was written with, and its sheet works the parts out afresh, so schema step 13 leaves every
  instrument that has a trade to be paired again once (`replay_due`), which prices each trade on
  the card as it is. Kept reports are not rewritten: their figures are as they were when made.
- **The order ticket's line** (`charges_estimate`, B6, M5.10; bridge `GET
  /sudarshan/journal/api/charges/estimate`): one order as the ticket holds it (exchange,
  symbol, side, quantity, `price_u`, product) priced on the card of today as one executed order
  on the owner's plan, sent through Upstox's API as every order of the ticket is (the card's
  `API_ORDER_PAISE` up to `API_RATE_LAST`, the plan's own price after it). Read only; a segment
  the card does not cover answers `modelled: false`, never a figure; a delivery sale names the
  depository charge as left out.
- **The records pack** (report kind `records`, M19.10; `jobs/fypack.py`) is the year's zip:
  the Tax pack, `trades.csv`, `orders.csv`, `risk-history.csv`, `alerts.csv`,
  `assistant-calls.csv` (`sudarshan/assistant/calls.py`),
  `server-diary.jsonl` and a one-page `00-read-first.pdf` with the checklist of what the owner
  adds from Upstox and his bank. The fy job builds it straight after the Tax pack, on 1 April
  and again on 4 April at 07:00, so it is in the year's archive; `report_build` with kind
  `records` builds it on request for `FY2627`, or for the year running. It reads OpenAlgo's
  order log, the risk layer's file, the alerts' `market.db` (`SUDARSHAN_JOURNAL_ALERTS_DIR`)
  and the watch's diary (`SUDARSHAN_JOURNAL_WATCH_DIR`), each read-only and a page at a time.
  A store that is not on the server gives its file with the header alone; one that cannot be
  read puts the scheduled build off. It is never announced to the report desk: the Reports
  page downloads it (the bridge passes a zip only when its name, type and first bytes say so).
- **The Tax pack** asks the portfolio for the tax working paper (`tax_pack`) and prints it
  (`taxpack.py`). The journal works out no tax figure and holds no lot matching of its own; the
  paper printed is kept whole in the archive row, so an archived pack never changes until it is
  built again. Without the paper (switch off, portfolio not answering) the pack says why and
  holds the journal's own blocks.

Every period report and the tax pack carry one line when the period has any: "Not in these
figures: N positions opened before the journal started, M contracts that ended at expiry, K
trades the journal did not see closed. Type the opening price or the settlement value on a trade's
sheet and it counts; Upstox's own report has them." The Day report says the same of its trade
count. A trade finished since is no longer in that line.

Limits: a read that does not happen (the portfolio service down) is tried again at the next
replay of the instrument, so a derivative first seen on a day the portfolio could not be asked
can read as a short until it is. A contract that expired before the first read says nothing of
what was held of it, so a position opened before the journal and closed on a day rebuilt from
Upstox's history after its expiry shows as ended at expiry, not as opened before; either way it
is out of the figures.

The nightly count covers shares only, runs at 22:00 (so a trade whose sale was missed reads as
open until the first 22:00 after the journal is back), and leaves a share traded that day for
another night. More shares than the trade (a bonus, a transfer in) change nothing; fewer for a
reason other than a sale (a reverse split, a transfer out) end the trade the same way. A
derivative is not counted again: one whose closing was missed ends at its expiry.

A day rebuilt from Upstox's trade history (the journal was down, or the three trading days
before the install) has no products. A derivative trade is taken as carried. A share's trades of
one day are taken as intraday when that day's bought and sold quantities are equal (nothing of
it was carried either way), else as delivery. So an intraday short on such a day is one closed
short, and a delivery sale of shares held before is still listed apart. Limit: a day that mixes
both in one share with unequal quantities (shorted intraday and also bought for delivery) is
taken as delivery whole; check that share against the Upstox app.

## The day's P&L, recorded (N12, M16.6)

Inside the journal service, behind no switch of its own (`daywatch.py`; the rule is
`core/daywatch.py`, vectors `tests/vectors/daywatch.json`). It needs no new socket, client or
claim: it reads the ticks the journal already follows for MAE and MFE.

- **The figure** is from the journal's own live trades, before charges: what was sold today, what
  is still open at the last price, less what was bought today and what was held at the previous
  close. A trade carried from an earlier day counts only what it moved today. Sandbox trades
  never count, and neither do positions the journal did not see opened. It is not Upstox's own
  figure: the two can differ by a carried position's mark and by positions the journal left out.
- **The previous close** is the price feed's (`cp` on a tick), kept in `day_base` the first time
  it is seen after the instrument's session started. Without one a carried trade is measured
  from its entry average and the figure is marked approximate.
- **A day starts with its market.** Nothing is recorded or judged for a carried trade between
  midnight and its exchange's open.
- **Fresh.** While an exchange trades, a figure counts as complete only when each open trade's
  price is at most 60 s old: sent by the feed in that time, or vouched for by the feed's health
  message (its market data connection heard from Upstox within 60 s, the key in the claim the
  feed accepted). Otherwise the minute is kept as incomplete and `/health` says
  `day_watch: "waiting for a price on N open trades"`. The journal claims at most 50 keys at the
  feed; with more open trades than that the rest have no price and the figure stays incomplete.
- **Rows.** `day_minute` (schema step 7) gets a row for a minute whose figure changed: the last
  fresh figure, the count of open trades, the complete mark and the minute's high and low.
  400 days are kept, and the levels' `day_level` rows in the report archive go with them (no
  schema change). A restart reads the day's rows and previous closes back.
- **Levels** (`day_levels_get`, `day_levels_set`; bridge `GET` and `PUT
  /sudarshan/journal/api/day/levels`, owner only). A loss level, a profit level and "gave back"
  (a share of the day's best, once the best has passed a sum) sit in the owner's settings
  document; none is set until he types one, and nothing is sent while none is set. A level is
  judged on a fresh figure only, once the day has started, and speaks once an India date: its
  message is a `day_level` row in the report archive (`<day>-<name>-<level>`), announced to the
  alerts' report desk by the reports' own claim, so a restart never repeats it; the claim and
  its line for the desk are written in one transaction, so a stop as it is told never loses it
  (the line is written first, under an id the next try writes again). A level changed
  that day speaks again only when the new one is further out. The message goes in the reports
  lane (the desk looks every 15 s and gives way to order and market alerts) and carries the
  instant of the figure. A `day_level` row is never listed on the Reports page.
- **The record on the phone** (`day_curve`, `GET /sudarshan/journal/api/day`): today's kept
  minutes, the best and the worst, and the figure of this instant.
- **The Day report** gains one line from the record when the day has one: "Day's path: best
  +₹4,200.00 at 10:42 · worst −₹1,150.00 at 09:31 · 12 minutes below zero" (complete minutes
  that ended below zero).

## Reports a stop left claimed but never sent (v0.25.0)

Before v0.24.0 a report's claim for the alerts' report desk (`announced_ms`) was committed first and
its line in the spool written after it, so a stop between the two (a restart, a crash, a power cut)
left a report, or a day's P&L message, read as announced that the desk never heard of: never sent,
and nothing said so. v0.24.0 writes the line inside the claim's transaction and v0.25.0 puts it on
the disk before the claim commits, so none is made now. At each start the journal looks for the
ones left (job `unsent`, which ends once it has looked; a look that fails is tried again a minute
later): a report claimed after the oldest line the spool still holds, with no line naming it and
no outcome told by the desk. In one transaction each is marked not sent, with the reason the
Reports page shows, and one message lists them ("Reports not sent: Morning brief, Tue 10 Nov ...
Read them on the Reports page."), kept as an `unsent` row (a notice: never listed on the Reports
page) and announced to the desk, which sends it once. A line that cannot be written rolls all of it
back, and the look is tried again a minute later, for as long as that lasts; the log gives the
cause, with its details, at most once in 10 minutes. A report whose part period went and whose
whole announcement was cut off reads as sent and is not found.

A line names its report by the row's id and by when the row was made
(`report-<id>-<made>-whole`, or `-part`). A deploy's rollback, or a restore from a backup, puts
`journal.db` back with its id counter and leaves the spool as it is, so the next report can take
the id of a row the rollback undid. With the id alone its line was taken as there already (the
undone row's, which the desk had settled), and the report was never sent. Lines written before
v0.25.0 keep their old ids and are read as before.

## The evening read corrects the day report (v0.25.0)

The 22:00 catch-up reads the day's trades once more (step 1 of `jobs/catchup.py`). Before v0.25.0
a fill it found (a cash post-close trade, or one Upstox listed late) went into the journal and the
next reports, but neither the day's close nor that day's Day report: the report still said what
15:50 and the 16:05 close check had counted. Now, after the read, one write works out again the
close's figures that follow from the fills, as the close check does (`day.recount`: the charges
estimate, the trade counts, and realised when Upstox's positions were not read at the close;
Upstox's own realised and unrealised from the close stay as read), and when they differ from the
kept close it corrects the day, whichever read recorded the fills that moved them: this one, or
one after 16:05 (the read after a fill, Check now, a restart), or this one before a stop that came
before its correction (review 2, M1: the first version decided from what that one read found new,
so those left the day at the 16:05 figures, said as checked and agreed). A fill this read found
that changes no figure is said too. The write records when (`day_close.corrected_at`, schema step
8) and rewrites the Day report from them. Its title then reads "Mon 9 Nov · Day report ·
corrected at 22:04" and its last line counts the fills recorded after the close check ("Corrected
at 22:04: 1 more fill was recorded after the close check; the figures above count it."). The
check marks the day (`reconciled_at`) at its own write, after its read, so the fills it recorded
are not counted again. With no close check yet, or nothing to count (an order's label or the
charges plan moved the figures), the line says only that the figures were worked out again.

A Day report already announced whose figures that changed (realised, unrealised, the charges
estimate, the trade counts) is announced once more, so Telegram gets the corrected report, which
says it is a correction. The correction is marked due in the write that makes it
(`report.correction_due`), and its line for the desk (`report-<id>-<made>-fix-<corrected at>`)
is written in the transaction that clears the mark: the same correction is never sent twice, and
a line that cannot be written fails the run, whose retry announces it. Every catch-up run, on any
day, announces each correction left due (review 2, L1: only a run of the same day did, so one
whose line could not be written before midnight never went), its line dated when it is written,
since the desk sends nothing a day old. Nothing goes again when no figure changed, when the Day
report is switched off, or for the close check's own rewrite at 16:05, which stays in the archive
only. A day with no close yet is not corrected: its close counts the fill when it is made.

## Units

| what | unit | name |
|---|---|---|
| money | integer paise | `*_paise` |
| quantity | integer units | `qty` |
| price | integer rupees x 10^4 (Y31: currency ticks at 0.0025) | `price_u`, `*_avg_u` |
| ratio | Decimal string, fixed places | `win_rate` "60.00", `beta` "2.0000" |
| instant | epoch milliseconds | `*_ms` |
| day | integer YYYYMMDD in IST | `day`, `open_day`, `close_day` |

`qty x price_u` is exact in 10^-4 rupee; it becomes paise once, half-up to the paisa.

## Service

| | |
|---|---|
| service | `sudarshan-journal` |
| port | 5586 (loopback, one listener, one `/health`) |
| switch | `SUDARSHAN_JOURNAL` (off in code) |
| bridge | `/sudarshan/journal/api` (owner only) |

## Op names

state, trips, trip_get, trip_update, photo_add, photo_get, photo_remove, tags_list, tag_create,
tag_update, playbooks_list, playbook_create, playbook_update, analytics, reports_list, report_get,
report_file, report_build, settings_get, settings_set, reconcile_now, day_curve, day_levels_get,
day_levels_set, delivery, family_day. The table with methods, routes,
requests and answers is `OPS` in `core/kinds.py`.

## The TypeScript twin

`frontend/src/sudarshan/journal/types.ts` is generated: change `core/kinds.py`, then run

    uv run python -m sudarshan.journal.gentypes

`--check` writes nothing and exits 1 when the file differs; a test asserts the same.

## Vectors

`tests/vectors/*.json` are plain JSON, synthetic, money in paise and prices in `price_u`. The
TypeScript side reads `pairing.json` and `metrics.json` for the live open-trade figures.
