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

The two share one position, and the server keeps them from meeting. When the server's level is
reached while your own stop or target rests at Upstox, the server **cancels your order first** and
sends its exit once Upstox's order book shows it gone (L15 to L20). Left resting, Upstox could
refuse the server's exit (it can count the second sell as a new short and ask margin for it), or
take it and leave your stop behind, where it would open a short at its trigger. A **GTT** of yours
on the same contract is cancelled the same way (L19): it waits at Upstox for up to a year, and left
behind it would open a new position on the day its price comes. If your order
cannot be cancelled, the server sends nothing beside it and says so at once. Your order is
cancelled only for an exit that may go now: while an earlier order of the position holds exits
back, or an order that is not yours is already closing all of it, the server sends nothing, so it
cancels nothing either (L21). The sheet says all this while both are set.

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
  day opens. Never on a timer while nothing happens, with one exception: a contract whose last
  trade is minutes old is asked about at most every 5 minutes (B9, W9).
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
| `own_orders.py` | in OpenAlgo: which resting orders of the owner's own may be cancelled before the exit, and the one claim shared with the cancel of an order left behind (`sudarshan/books/leftover_cancel.py`) |
| `own_gtts.py` | the same for a GTT of his that waits at Upstox or in the sandbox: what Upstox's GTT book says of the contract, and which one is his (cases in `tests/vectors/gtts.json`) |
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
| B9 | A contract with no trade for 3 minutes while the feed is connected | Upstox's own last price is read with your position, at most every 5 minutes, to tell a quiet contract from one the feed stopped sending |
| B10 | Your own stop, target or GTT at Upstox when the server's level is reached | cancelled first, then the exit; only one you placed yourself (in the app or in Upstox's app), on the closing side, in the position's product, for no more than is held |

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
| S10 | A change sent from a page of the other mode, or with the books of another position than the one watched | Refused as an old copy of the sheet; nothing is read for it and the levels stay |

### The position changes while it is watched

| id | Situation | What the server does |
|---|---|---|
| P1 | The entry fills in parts | Covers what is held as each part fills |
| P2 | More is bought by hand | Covers all of it and says so; stop, target and trail stay at their prices, and the sheet works out the P&L at each from the new average |
| P3 | Part is sold by hand | Covers the rest |
| P4 | The position is closed elsewhere (Exit, the Upstox app, the kill switch, a square-off) | Stops watching, sends nothing, says so once |
| P5 | The position is reversed elsewhere | Stops watching, sends nothing, says so once: the old levels mean nothing for the new side |
| P6 | The position is converted to another product | Stops watching, says which product holds it now |
| P7 | The server's exit closed the position and more was bought before the books were read | Settled by what the exit's own orders filled, not by what is held: the watch ends, and what was bought after it is another position, which is not sold and not watched |

### A level is reached

| id | Situation | What the server does |
|---|---|---|
| L1 | The stop is reached | One exit at market for what is held; Telegram says the level, the price and the quantity |
| L2 | The target is reached | The same |
| L3 | One tick is past both | Counts as the stop (the risk core's rule) |
| L4 | The price gaps past the stop (at the open, after a pause) | Exits at the first price seen in trading hours, and says how far past the stop it was |
| L5 | An exit for the position is already working or being placed | No second order; the claim is let go; the books are looked at again. If that lasts 30 seconds, the owner is told that the level is reached and an earlier exit comes first, then again as in L11 |
| L6 | A closing order that is not yours to cancel rests beside it, its trigger not reached (L20 says which) | The exit goes. That order still rests: left there it could open a new position, so the message of the exit names it and says to cancel it, and it is told again once nothing is held (Live: by `sudarshan-alerts`; sandbox: by this service) |
| L7 | Such an order is reached or triggered too | That order is the exit for what it covers: nothing is sent beside it, and when it covers less than is held only the difference is sent; if it does not fill, the owner is told what to do |
| L8 | Upstox refuses the exit, or takes it and ends it a moment later (its risk check) | The claim is released, the owner is told Upstox's words and what to do (an own order resting beside it is named, to cancel first), or that the order was taken and ended with the position still open; tried again (B5) while the price is past the level |
| L9 | No answer, or one that cannot be confirmed | Told after 15 seconds without an answer. The claim is kept, nothing is sent again until the books settle it; the owner is told to check Orders |
| L10 | The exit fills in part | Never a second order while the first works; when it ends, the rest is watched again |
| L11 | The exit rests at its protected price | Waits; after 30 seconds the owner is told it is still working and where to change it, then again every minute for 5 minutes, every 5 until 30, every 15 after |
| L12 | The trail moves the stop | Only tighter, from the best price since the watch was set; shown on the sheet; written to the file at once, so a crash a moment later never brings the looser stop back |
| L13 | Upstox's positions lag the fills | Sized from the fills, so a position already closed is not closed again |
| L14 | More than one order can carry | One freeze-sized order at a time until nothing is held, whatever the price does meanwhile and across a restart; never after the market has closed: then the owner is told what is still open |
| L15 | Your own stop or target rests at Upstox (or in the sandbox) when the server's level is reached | Under the same claim, before the exit: it is cancelled through the app's own cancel, the books are read once more, and the exit goes when they show it gone. Telegram says your order was cancelled, in its own message, whatever becomes of the exit |
| L16 | The cancel is refused, or gets no answer | The books are read once more. Gone: the exit goes. Still resting: nothing is sent beside it; the sheet and Telegram say so at once, with what to do (cancel it in Orders); tried again as B5, cancel included |
| L17 | Your order fills while it is being cancelled | Whole: the position is closed by it, nothing is sent. In part: the rest of it is cancelled and the exit is sized on what is still held. A GTT that sells while it is being cancelled is not told as cancelled, and nothing is sent until its order shows in the order book, for 15 seconds at most |
| L18 | Two orders of yours rest (a stop and a target) | Each is cancelled, one after the other, then one exit. If one of them still rests nothing is sent, and the message says which was cancelled and which was not |
| L19 | A GTT of yours waits at Upstox (or in the sandbox) on the closing side when the server's level is reached | It is in no order book, so the GTT book is read before each exit. Yours is cancelled as your resting stop is (L15 to L18), and before it: while a GTT still waits nothing is sent, so your stop at the exchange is left to protect you. The sheet names it. One for delivery is never touched: it can be the Protect of shares in Holdings, and a sale for delivery opens nothing without the shares. A GTT book that does not answer in 2 seconds holds no exit back: the message that the exit went says to look for a GTT in Orders. Once it has triggered its order is Upstox's own leg, never cancelled here: L6 and L7; one that has just triggered and shows in no book yet is an exit on its way (L5), for 15 seconds at most. One whose buy works at the exchange, its stop and target behind it, is a new entry of yours: it is left alone, and holds no exit back |
| L20 | An order or a GTT on the other side, one for more than is held, a strategy's, an alert's or a script's, or one whose sender cannot be told | Never cancelled: L6 and L7. The message that the exit went names a GTT that stays too, and says to cancel it |
| L21 | The exit is known not to go now while your own order rests: an earlier exit or order of the position is not yet seen ended (L5), or an order that is not yours is already the exit for all that is held (L7) | Nothing of yours is cancelled. Each reason is asked before the first cancel and again right before it, under the position's claim, where no new hold can be noted; the answer the cancel was held back on is the one the exit is refused with. Tried again as B5, and your order is cancelled then, when the exit goes |

### The server cannot watch

On the sheet at once, on Telegram after 20 seconds (B8), and again when it is over. Each says what
to do instead: set a stop order at Upstox, or exit from the Upstox app; for a sandbox position,
Stop or Exit on the position.

| id | Situation | What the server does |
|---|---|---|
| W1 | The price feed is down, or its service is | Says so. A price heard before the feed was lost is never judged after it, nor against levels changed meanwhile: the first trade after the loss is. Until it comes the sheet says it waits for the next price, with the last one and its time |
| W2 | The feed is connected but nothing arrives (stale) | The same: a silent feed is not a quiet market |
| W3 | This contract has not traded yet today: the feed sends an earlier day's price | Says it is waiting for the first price; an option that rarely trades is not a fault |
| W4 | OpenAlgo does not answer | Says an exit cannot be sent; a level reached meanwhile is tried again (B5) |
| W5 | The Upstox login lapsed (a sandbox exit needs it too: it fills at Upstox's quote) | Says to log in; an exit due meanwhile is not lost: it goes after the login if the price is still past the level |
| W6 | The order stream dropped | Prices are still judged; the books are read once when it is back |
| W7 | The feed refuses the claim | Says so; asked again every minute |
| W8 | The service itself is down | The sheet says "the server is not watching" (OpenAlgo says it, not the service); the server check (`sudarshan-watch`) tells it on Telegram |
| W9 | The feed is connected but stopped sending this contract (its last trade is minutes old and Upstox shows another price, B9), or has sent nothing of it for a minute since it follows it | Says it is not watching, with the last price and its time; puts its claim at the feed again; goes on at the next trade. "The server is watching." always carries the last price and its time |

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
| M6 | The order mode is Semi-Auto | The exit goes at once, in both books: it never waits in the Action Center for a tap. A close from another screen that does wait there (the scalping terminal's, by API key) has sent nothing and holds nothing: the server's exit is not refused for it |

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
| R10 | The cancel of an order left behind (`sudarshan/books`) and the server's exit look at the same order of yours at the same moment | One claim for both, taken and checked in one step: one cancel is sent, never two. While the other's cancel is on its way the server sends nothing beside an order that still rests, and its exit goes as soon as the book shows it gone; while the server's exit is being placed, the other waits. A claim is over 150 seconds after its last cancel: then the other may send its own, so an order the server once tried to cancel (L16) is still cancelled as a leftover when your target later closes the position |
| R11 | The file cannot be written when you remove a watch | Refused in words: it is still watched, and you can try again. Never "removed" for a watch that a restart would bring back |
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
   - place your own stop on the sandbox position (Stop on the sheet), then set a server target a
     little over the price: when it is reached Telegram says "Sandbox: Server watch: your order was
     cancelled", then "target reached", then "closed"; Orders shows your stop cancelled and one
     exit, and nothing is left working;
   - buy one more lot by hand: the sheet says it covers both; sell all with Exit: it says the
     position was closed elsewhere and sends nothing;
   - stop `sudarshan-feed` for a minute: the sheet says at once that the server is not watching,
     Telegram after 20 seconds, and again when it is watching;
   - restart `sudarshan-bracket` while it watches: the levels are still there;
   - switch the app to Live while the sandbox watch is open, and back: nothing goes to Upstox.
3. Only after that, `on`, first with one lot, and with a stop order resting at Upstox beside it.
   Before `on`, all of this must be true:
   - every check of step 2 was seen in Analyze mode, the cancel of your own stop among them;
   - the app's order mode is the one you trade in: the server's exit and its cancel go at once in
     Semi-Auto too (M6), they never wait for a tap;
   - Telegram reaches your phone (every fault and every cancelled order is said there);
   - with the first Live lot, at the first exit: Orders shows your own stop cancelled before the
     server's order, one exit, nothing left working, and the position flat.
4. With one Live lot and a GTT of yours on the same contract, placed in Upstox's app far from the
   price (the app has no screen that places one on a position, so the sandbox cannot show this): the
   sheet names it ("Your GTT to sell 65 at ... also waits at Upstox"); when the server's level is
   reached, Orders, GTT shows it cancelled, then the exit, and Telegram says both.

## How long cancelling your own order adds

One read of Upstox's GTT book, before every Live exit but one for delivery: Upstox says nothing of a GTT anywhere else. It
is cut off after 2 seconds. Nothing more when no order or GTT of yours is there on the closing side.
When one is, before the exit goes: one look in OpenAlgo's own order log for who placed it (and, for
an order placed in Upstox's app, one more read of the GTT book, cut off after 4 seconds), one cancel
for each, and one more read of Upstox's positions and orders (and of the GTT book, when a GTT was
cancelled). With Upstox answering as it usually
does that is well under a second for one order. At worst each call lasts as long as Upstox takes
to answer it; a cancel that gets no answer is not waited for twice: the books are read once, and
an order that still rests means nothing is sent and you are told at once.

## What is not covered

- **A GTT that is not yours to cancel stays** (L20): the message that the exit went names it. In
  Live nothing tells of it a second time once the position is flat (`sudarshan-alerts` reads the
  order book, where a GTT is not). One set for another product of the contract is not looked at.
- **The sheet names a GTT, not who placed it**: a script's reads the same there as yours, and the
  server leaves it.
- **An order that is not yours to cancel still rests after the server's exit** (L6, L20): the
  message of the exit names it. The cancel of an order left behind belongs to `sudarshan/books`;
  the server's exit is a plain order, so that rule sees it like any other exit.
- **After your own stop was cancelled, the exit can still fail** (Upstox refuses it, the books
  cannot be read a second time, a market order appears on the closing side in that moment, or
  the price comes back before it is tried again). What can be known before the cancel is asked
  before it (L21); these cannot. The position then has neither: Telegram says so in the message
  about the cancelled order, with what to do.
- **The sandbox's exit takes the claim and keeps no hold** (its book shows an exit the moment it
  is placed), so L21 there is the claim and the order that is not yours. A sandbox Exit half from
  Quick order takes no claim: the sandbox has no one-exit-at-a-time rule on that screen, and
  giving it one means a claim around the scalping terminal's sandbox close, which is upstream's
  path and is left as it is.
- A trade that came while the feed was lost is judged when the feed is back. A price the feed only
  repeats (the same trade, heard again) never is.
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
