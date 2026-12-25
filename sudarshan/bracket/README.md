# sudarshan-bracket: a stop, a target and a trailing stop kept by the server (M5.20)

The owner opens a position by hand. On that position's sheet the server can be asked to watch it: a
stop, a target, a stop that trails, or any mix. While the server watches, it judges every tick
with the one risk core OpenAlgo has (`services/risk/`), and when a level is reached it closes the
position at market through the exit path every other surface uses. It never opens a position and
never sells more than is held.

It ships **off** (`SUDARSHAN_BRACKET`). With the setting absent nothing changes anywhere: no
route answers, no screen shows it, the service holds nothing and follows nothing.

## Which kind of stop is safer

| | A stop order resting at Upstox | The server's stop |
|---|---|---|
| Where it lives | at the exchange | on this server |
| Works while this server, its internet, the price feed or the Upstox login is down | **yes** | **no** |
| Trails, or sits beside a target without a second order | no | yes |
| Lasts past today | no, Upstox cancels it after the close | yes, for a carried F&O position, until the contract stops trading |
| After a price gap | a stop-limit can be jumped over and stay unfilled | sells at market at the first price it sees |

So: **a stop resting at Upstox is the safer one.** Use the sheet's Stop for the loss that must not
be exceeded, and the server for the target and the trail. The sheet says which kind each one is,
and it says when the server is not watching and what to do then.

The two share one position. While a sell order for the whole position rests at Upstox, Upstox may
refuse the server's exit (it can count the second sell as a new short and ask margin for it). The
sheet says so when both are set, and a refusal says to cancel the resting order first.

## The switch

`SUDARSHAN_BRACKET` in OpenAlgo's `.env`, set by the release (`ops/deploy/openalgo-env.conf`).
OpenAlgo and the service each take it from there when they start, so a change needs a restart of
both; the service also hears OpenAlgo's with every answer, so a stage lowered there stops it acting
at once:

- `off` (the default, and any value it does not know);
- `sandbox`: only a sandbox position can be watched, set while the app is in Analyze mode;
- `on`: Live positions too.

## How it works

```
 Upstox feed -> sudarshan-feed (its one socket) -> ticks on 5581 -> sudarshan-bracket (5587)
                                                                      judges: services/risk
 OpenAlgo's order stream (8765) -> "an order of this position changed" ->|
                                                                      | a level is reached:
                                                                      v claim written, then
 OpenAlgo  POST /sudarshan/bracket/internal/exit  (sealed, once) <- one request
     reads the positions, then the orders; sizes by the fills; one claim per position
     (books/exit_guard.py, books/surface_exits.py) -> one MARKET order, or nothing and a sentence
```

- **The watcher is its own process**, `sudarshan-bracket` on 127.0.0.1:5587. No thread, timer or
  loop is added to OpenAlgo. It holds no broker token: it asks OpenAlgo, which decides and sends.
- **Prices** are the ticks `sudarshan-feed` already takes from Upstox. It claims the position's
  key at the feed under the name kept for it (`sudarshan-protect`, 50 keys). No new socket, no
  read of Upstox on a timer.
- **The books** (what is held) are read by OpenAlgo when something happens: a position is put under
  watch, an order of it changes, an exit was sent, the service or its order stream comes back, the
  day opens. Never on a timer while nothing happens.
- **One record per position** (book, exchange, symbol, product) in
  `/var/lib/sudarshan-bracket/bracket.db` (folder 700, file 600), with a version: a change made on
  an old copy of the sheet is refused, not merged.
- **One claim per position.** The stop and the target are two ways to close the same position, so
  one claim covers both and names the one that fired. It is taken in memory in the same step that
  decides, and written to the file before the request goes. A refusal lets it go; anything that may
  have reached the broker keeps it until the books settle it. OpenAlgo has its own claim behind it
  (`exit_guard`), shared with Exit, Exit all, the scalping terminal, the strategy module and
  TradingView, so two exits of one position never go together whoever sends them.
- **The rules** are `services/risk/position.py`, called and never copied. `rules.py` only
  translates: points or percent to a distance in ticks, the record to `PositionRisk`, the decision
  back to the record. The phone judges nothing; what its form previews (a gap in points, where the
  trail starts) is held to the same worked cases (`tests/vectors/levels.json`, read by pytest and
  by vitest).

| File | What it is |
|---|---|
| `rules.py` | the one module that asks `services/risk` |
| `engine.py` | which price reaches a level, the claim, the retries, when it must say it is not watching; no I/O and no clock of its own |
| `watched.py` | what only this process knows of a position: its hours, its last price, what was told |
| `record.py`, `store.py`, `migrations.py`, `migrate.py` | one watched position, its file, its versions |
| `gateway.py`, `feed.py`, `orders.py`, `telling.py`, `api.py` | its lines to OpenAlgo, to the price feed, to the order stream, to Telegram, and its own sealed door |
| `service.py`, `config.py`, `__main__.py` | the process |
| `sender.py` | in OpenAlgo: what the books say, and the one exit |
| `words.py`, `contract.py`, `flag.py` | what a trader reads; the names both halves share; the switch |
| `blueprints/sudarshan_bracket.py` | OpenAlgo's two doors: the owner's routes, and the service's questions |
| `frontend/src/sudarshan/bracket/` | the panel on the position's sheet, its form, the line on its card |

## Defaults the owner can change

| # | Decision | Default |
|---|---|---|
| B1 | How much an exit closes | the whole position in that product, whatever it is then (as the sheet's Exit) |
| B2 | More bought, or part sold, by hand | the prices set stay where they are; the server covers the new quantity and says so |
| B3 | What percent is counted from | the average price at the moment the watch was set |
| B4 | How an exit is sent | at market, like Exit; a contract over the exchange's freeze quantity goes in parts, one after the other |
| B5 | An exit Upstox refused | tried again after 5, 10, 20, 40, then every 60 seconds, only while the price is still past the level |
| B6 | Shares bought today for delivery (CNC) | watched until today's close; from tomorrow they are in Holdings, where Protect is |
| B7 | Telegram for a sandbox watch | yes, each message begins "Sandbox:", so the Analyze check can be done whole |
| B8 | How long a fault lasts before Telegram says it | 20 seconds; on the sheet at once |

## Table of cases

Every row has at least one test named after its id (`test_p4_...`); `tests/test_bracket_readme.py`
fails when a row has none or a test names no row.

### Setting it

| id | Situation | What the server does |
|---|---|---|
| S1 | The setting is absent, off or unknown | The routes answer as switched off and nothing is read; the service opens no store, follows no price, drops its claim at the feed |
| S2 | Stage `sandbox` and the app is Live | Refused: "only in Analyze mode for now" |
| S3 | A stop or a target on the wrong side of the last price | Refused in words, nothing saved |
| S4 | Nothing held, or a sale from holdings (a CNC quantity below zero) | Refused: there is no position to close |
| S5 | What is held cannot be worked out from Upstox's books | Refused: nothing saved, try again in a minute |
| S6 | The contract stopped trading, or its hours are not known | Refused |
| S7 | A second watch on the same position, or a change made on an old copy of the sheet | Refused with the current one shown; never two records |
| S8 | More positions than the feed's quota allows | Refused, naming the limit |
| S9 | A trail with a gap of nothing, over 99%, or finer than a tick | Refused, or snapped to the tick and shown as it will be |

### The position changes while it is watched

| id | Situation | What the server does |
|---|---|---|
| P1 | The entry fills in parts | Covers what is held as each part fills |
| P2 | More is bought by hand | Covers all of it and says so; stop, target and trail stay at their prices, and the sheet works out the P&L at each from the new average |
| P3 | Part is sold by hand | Covers the rest |
| P4 | The position is closed elsewhere (Exit, the Upstox app, the kill switch, a square-off) | Stops watching, sends nothing, says so once |
| P5 | The position is reversed elsewhere | Stops watching, sends nothing, says so once: the old levels mean nothing for the new side |
| P6 | The position is converted to another product | Stops watching, says which product holds it now |

### A level is reached

| id | Situation | What the server does |
|---|---|---|
| L1 | The stop is reached | One exit at market for what is held; Telegram says the level, the price and the quantity |
| L2 | The target is reached | The same |
| L3 | One tick is past both | Counts as the stop (the risk core's rule) |
| L4 | The price gaps past the stop (at the open, after a pause) | Exits at the first price seen in trading hours, and says how far past the stop it was |
| L5 | An exit for the position is already working or being placed | No second order; the claim is let go; the books are looked at again. If that lasts 30 seconds, the owner is told that the level is reached and an earlier exit comes first, then again as in L11 |
| L6 | The owner's own stop order rests beside it, its trigger not reached | The exit goes. The owner's order still rests: left there it could open a new position, so the sheet says so while both are set, the message of the exit names it and says to cancel it, and it is told again once nothing is held (Live: by `sudarshan-alerts`; sandbox: by this service) |
| L7 | The owner's own stop or target is reached or triggered too | That order is the exit: nothing is sent beside it; if it does not fill, the owner is told what to do |
| L8 | Upstox refuses the exit, or takes it and ends it a moment later (its risk check) | The claim is released, the owner is told Upstox's words and what to do (an own order resting beside it is named, to cancel first), or that the order was taken and ended with the position still open; tried again (B5) while the price is past the level |
| L9 | No answer, or one that cannot be confirmed | Told after 15 seconds without an answer. The claim is kept, nothing is sent again until the books settle it; the owner is told to check Orders |
| L10 | The exit fills in part | Never a second order while the first works; when it ends, the rest is watched again |
| L11 | The exit rests at its protected price | Waits; after 30 seconds the owner is told it is still working and where to change it, then again every minute for 5 minutes, every 5 until 30, every 15 after |
| L12 | The trail moves the stop | Only tighter, from the best price since the watch was set; shown on the sheet, kept across a restart |
| L13 | Upstox's positions lag the fills | Sized from the fills, so a position already closed is not closed again |
| L14 | More than one order can carry | One freeze-sized order at a time until nothing is held, whatever the price does meanwhile and across a restart; never after the market has closed: then the owner is told what is still open |

### The server cannot watch

On the sheet at once, on Telegram after 20 seconds (B8), and again when it is over. Each says what
to do instead: set a stop order at Upstox, or exit from the Upstox app; for a sandbox position,
Stop or Exit on the position.

| id | Situation | What the server does |
|---|---|---|
| W1 | The price feed is down, or its service is | Says so; judges the first price after it comes back |
| W2 | The feed is connected but nothing arrives (stale) | The same: a silent feed is not a quiet market |
| W3 | No price has come for this contract yet | Says it is waiting for the first price; an option that rarely trades is not a fault |
| W4 | OpenAlgo does not answer | Says an exit cannot be sent; a level reached meanwhile is tried again (B5) |
| W5 | The Upstox login lapsed (a sandbox exit needs it too: it fills at Upstox's quote) | Says to log in; an exit due meanwhile is not lost: it goes after the login if the price is still past the level |
| W6 | The order stream dropped | Prices are still judged; the books are read once when it is back |
| W7 | The feed refuses the claim | Says so; asked again every minute |
| W8 | The service itself is down | The sheet says "the server is not watching" (OpenAlgo says it, not the service); the server check (`sudarshan-watch`) tells it on Telegram |

### The clock

| id | Situation | What the server does |
|---|---|---|
| T1 | Before the open, in the pre-open, on a holiday | Nothing is judged; yesterday's last price is never taken for today's |
| T2 | The market closes (15:30 for shares and for an index contract on its expiry day, 15:45 for F&O) | Nothing is judged after the instrument's own close; a carried position is watched again at the next open, and the sheet says when |
| T3 | The 15:15 square-off of MIS (the sandbox's own; Upstox's at its own time) | Seen as P4: nothing left to close, stops watching |
| T4 | An expiry day | Ends when the contract stops trading, and says the exchange settles what is left |
| T5 | Shares bought today for delivery, at the close | Ends (B6), and names Protect in Holdings |
| T6 | A special session | Its own hours, from OpenAlgo's calendar |

### Modes, the kill switch, the guard

| id | Situation | What the server does |
|---|---|---|
| M1 | The app goes to Analyze while a Live position is watched | The exit still goes to Upstox (`force_live`) |
| M2 | The app goes Live while a sandbox position is watched | The exit still goes to the sandbox |
| M3 | The kill switch is on, or the day is locked | An exit always goes; if the kill switch closed the position it is P4 |
| M4 | The setting is lowered while positions are watched | At once nothing is acted on, and the sheet and Telegram say so. At the service's next start they are let go, told once in one message: levels set on another day never come back by themselves when the setting does |
| M5 | A sandbox position | Judged on the same ticks; closed in the sandbox under its own claim; every message says what to do in the sandbox, never in the Upstox app |
| M6 | The order mode is Semi-Auto | The exit goes at once, in both books: it never waits in the Action Center for a tap |

### Races and restarts

| id | Situation | What the server does |
|---|---|---|
| R1 | Ticks, a change and a removal arrive together | One claim, one request. A change is refused in words while an exit is out; a removal only until the exit's request is answered (after that the order is in Orders whatever happens here) |
| R2 | The app's Exit and the server's exit arrive together | One order (`exit_guard`), whichever came first |
| R3 | The same request delivered twice | The second is refused (one use) |
| R4 | A restart while watching | Read back from the file; the books are read before the first tick is judged |
| R5 | A restart after the claim was written and before the answer | Treated as "may have gone" (L9): the books settle it, never a blind repeat |
| R6 | A restart after a refusal | Watching again |
| R7 | The file cannot be written when a level is reached, or takes longer than a second | The exit still goes, held by the claim in memory; the owner is told the server could not record it |
| R8 | The file was written by a newer release, or will not open | The service stays up, watches nothing and says so |
| R9 | Something nobody planned for fails: while the claim is written or a message made, in the exit request, in a read of the books, or while one position is judged | Nothing that fails before the request keeps the exit from going. The claim is never left behind: it is read as "may have gone" and the books settle it. The other positions stay watched; that one says the server is not watching it, and what to do |

## Switching it on, and what the owner checks

1. Set `SUDARSHAN_BRACKET=sandbox` in OpenAlgo's `.env`; restart OpenAlgo and
   `sudarshan-bracket`.
2. In Analyze mode, during market hours, with one lot of an option in the sandbox:
   - set a stop a little under the price: the sheet says "The server is watching."; when the price
     gets there Telegram says "Sandbox: Server watch: stop reached" and then "closed", and the
     sandbox position is flat with one order, never two;
   - the same with a target, and with a trail (gap 5 points, from a profit of 0): the stop on the
     sheet follows the price up and never comes back down;
   - buy one more lot by hand: the sheet says it covers both; sell all with Exit: it says the
     position was closed elsewhere and sends nothing;
   - stop `sudarshan-feed` for a minute: the sheet says at once that the server is not watching,
     Telegram after 20 seconds, and again when it is watching;
   - restart `sudarshan-bracket` while it watches: the levels are still there;
   - switch the app to Live while the sandbox watch is open, and back: nothing goes to Upstox.
3. Only after that, `on`, first with one lot, and with a stop order resting at Upstox beside it.

## What is not covered

- **A stop at Upstox is not cancelled before the server's exit goes.** If the owner's own stop was
  jumped over by a gap and rests unfilled, the server does not send a second sell beside it: it
  says to cancel or change it. The cancel of an order left behind belongs to
  `sudarshan/books`; the server's exit is a plain order, so that rule sees it like any other exit.
- **The sandbox closes with Analyze mode's own Exit**, which takes its price from Upstox's quote:
  the fill can differ from the price that reached the level.
- A peak made while the service was down is not known to the trail.
- **After a restore from the nightly backup** the watches are those of that night: one removed or
  changed since is back as it was. A position that is gone ends its watch by itself; look at the
  sheet of each one still held.
- **The wide Positions table (a computer) does not show it**: the sheet on the phone, its card and
  the chart's line sheet do.
- A price is Upstox's last traded price. A single odd trade in a thin option can reach a stop, as it
  can at the exchange.
- Holdings, currency and commodity contracts are not watched.
