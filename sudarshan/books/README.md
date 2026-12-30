# sudarshan/books: what is held, and one exit at a time

The server side of the books (M6.9, M5.20): what Upstox's positions and order book say is held
(`fills.py`), the claim and the hold that keep exits of one position to one at a time
(`exit_guard.py`, `surface_exits.py`), and the rule for closing orders left working (`cover.py`).
The rules in force are in `.claude/rules/sudarshan.md` ("Sizing"); the module texts hold the
detail. This page holds the one table that crosses modules.

## A contract the positions do not list (v0.27.0)

Upstox's order book holds today's orders only, and its positions can answer with success and no
row of a contract. A row can be absent for two reasons that look the same:

- **late**: the position was opened a moment ago and the positions do not list it yet. Today's
  fills then say exactly what is held, and an exit must go at once;
- **missing**: Upstox has had the time it takes to list a trade and lists nothing. What was
  carried from yesterday is then in no book: 65 carried and 65 sold today read as "short 65"
  from the fills, and an exit sized from that buys 65.

One rule tells them apart, `fills.row_overdue`: with no row of the contract in any product, its
fills size it only while **every** fill of it today is at most `fills.SHOWS_WITHIN_S` (150 s)
old, by the order row's `exchange_timestamp`. A fill older than that, a fill with no time that
can be read, or no clock at all, and the answer is "cannot be worked out" (`None`): nothing is
sized, sent or said from the fills. The guard's second witness counts a closing fill as not yet
shown for the same 150 s, through the same constant and the same reading of a time
(`fills.age`). A share on NSE or BSE is exempt: nothing is carried there as a position (an
intraday one is closed by the evening, a delivery one becomes a holding), so today's fills are
all a position of it can be made of. A row that lists the contract, in any product and at any
quantity, is never doubted by this rule.

| Reader | Where | A missing row used to mean | Now, when the row is overdue |
|---|---|---|---|
| Exit all, the kill switch's Exit all | `order_api._unlisted_positions` (`fills.unlisted_nets`) | a position of the fills' net size, exited | named with `exit_guard.row_missing`, nothing sent, the answer is not success; the stop warning counts it (`exit_guard.left_unlisted`) |
| Exit (one position), a size-0 smart order | `order_api._held_products` | held = the fills' net, exited | 424 with `row_missing`, nothing sent |
| A smart order that reduces or crosses | `order_api._held_products` | current position = the fills' net | 424 with `row_missing` ("this order was not sent") |
| An Automation add (an order that opens) | `order_api._held_for_an_add` | current position = the fills' net | 424 with `row_missing`, **except** when today's fills of the contract come to nothing in every product (`fills.closed_out_today`): then it is sized from flat and sent |
| A smart order that only adds (no mark) | `order_api.get_open_position` | 0, from the rows alone | unchanged: it never read the fills |
| Scalping and strategy closes | `surface_exits.upstox_book` | held = the fills' net | not sized: nothing sent, `exit_guard.exit_not_sized` |
| The Automation desk's position read | `automation/desk.py` | the fills' net | not known (`None`) |
| The risk gate's rows | `guard/gate.py` `_corrected` | a made-up row of the fills' net size | a made-up row with no size |
| The gate's witness | `guard/witness.py` `first_look`, `second_look` | position = the fills' net, so a BUY read as an exit | `NOT_SIZED`: refused under the kill switch or a locked day, "use the Upstox app" |
| The alerts desk | `alerts/leftover.py` `judge` | flat or short, said on Telegram | not checked: no "Order left working", no Position line |
| The phone's leftover and cover cards | `frontend/.../books/coverBooks.ts` (`rowOverdue.ts`) | flat or short, shown on the card | not checked |
| The sandbox | its own positions table | flat (true: the table is the whole book, carried quantities included) | unchanged |

### An entry after the contract was closed out today (decided 25 Dec 2026)

The rule above rests on Upstox listing a contract that was bought and sold again today as a row at
quantity 0. What this repository knows of that: OpenAlgo's own page for the position book says
closed positions are returned with quantity 0 (`docs/api/account-services/positionbook.md`), the
Upstox mapping has a branch for a row at quantity 0, and the vectors here have such rows
(`fill_vectors.json`, "MIS closed earlier, bought again"). All of them are written by hand: there
is no row captured from Upstox for a contract closed earlier in the day, and nothing recorded
from its documentation says the row stays. So it is not known.

If Upstox drops the row, the contract has no row and old fills from then on, and the rule reads
that as "missing": every later entry of that contract through Automation would be refused for the
rest of the day, after its first round trip. So one reader is let past the rule:

- **which**: only `order_api._held_for_an_add`, the Automation intake's order that only adds as
  the rows say (`add_sizing`). With no row of the contract, every order of it telling its side,
  product and fill, something filled, and the buys equal to the sells in each product, the
  position is read as flat and the entry is sent at its own size;
- **why that is safe enough**: the one case it gets wrong is a position carried from yesterday,
  traded round today, whose row Upstox does not show. The entry then goes beside it: more than
  was meant, or less, never an order nobody asked for. That is what every smart order without the
  mark has always done (it reads the rows alone and finds 0), and what this one did before
  v0.27.0. Refusing instead would be certain to stop a strategy's second entry of the day if
  Upstox drops the row;
- **why nothing else**: an exit, a size-0 alert, a reducing or crossing order, a scalping or
  strategy close and Exit all are sized on what is held. Sized from flat on a guess they send
  nothing where a position is open, and sized from the fills they open one. They stay refused
  with `row_missing`, and Exit all still names the contract and does not answer success
  (`test_books_row_missing.py`). The Automation desk's own read of a position, the risk gate and
  the alerts desk are unchanged too: they say "not known".

Owner check that settles it: after one round trip in a contract (buy, then sell all), does
Positions in the Upstox app, and the app's own Positions, still show the row at 0 an hour later.
If it does, this exception is never reached.

`exit_guard.unlisted_in_another_product` is the neighbouring case and is unchanged: a product
with fills and no row, of a contract the positions list in another product, may be a conversion
and is named, never sent. The leftover cancel (`leftover_rule.judge`, the legs lane) answers
unchecked unless the positions list the contract in the closing order's product.

## Upstox says that a book changed (D27, v0.31.0)

Upstox's order stream is asked for `order,holding,position,gtt_order`. The orders are read as they always
were; each of the other three is one word, "this book changed" (`book_changed.py`). No figure is taken
from it: the owner's screens get the Socket.IO event `book_changed` with the book's name (`holdings`,
`positions` or `gtt`), and a page that names that book in `useBookSync` reads it again from Upstox. So a
delivery that arrived, a pledge, a conversion made in Upstox's own app or a GTT that fired shows within
seconds and not at the 45 second (Portfolio: 5 minute) re-sync.

- **How often.** One read 0.4 s after the word and one when Upstox's REST has caught up (2.5 s), at least 2 s
  apart however many words come. A read an order event has made or is about to make counts, so a fill
  costs what it did (`readBudget.test.tsx`). The portfolio service answers these reads with figures at most
  2 s old.
- **What is no change.** A message that differs from the last one of its row only in prices, P&L or time.
  More than 10 changes of one book in a row are passed on once a minute.
- **The orders come first.** When Upstox refuses the longer list (any 4xx but a 401 or a 429), or a stream
  opened with it does not live for a minute, or is refused at the door, the adapter asks for `order` alone
  until the next login. An ask with no answer is given up after three. A dead token is still found out on
  the stream of orders, as before. OpenAlgo's log says which list is in use.

To see on the first live day: that the log has no "asking for orders alone", and that a sale of shares in
Upstox's app moves the Holdings page within about 3 seconds.

## At once, or after an approval (v0.28.0)

In Semi-Auto OpenAlgo keeps an order for the owner's approval in the Action Center. The door is one
question (`services/order_router_service.py`): did the request come with an API key alone? An
alert, a script and the app's own order ticket do; the owner's own Exit, Cancel and Modify come with
his login. What each route does, read from the code and run
(`tests/route_world.py`, `test_books_route_matrix.py`; "waits" is kept in the Action Center and sends
nothing, "refused" is 403 in words):

| Pressed or sent | Route | Live: Auto, Semi-Auto | Analyze: Auto, Semi-Auto |
|---|---|---|---|
| Exit (Positions, dashboard, watchlist, charts, Quick order, payoff) | `/close_position` | at once, at once | at once, at once (**waited** until v0.28.0, and the phone said "Exit sent") |
| Exit all | `/close_all_positions` | at once, at once | at once, at once |
| Cancel, Cancel all, Modify, a GTT's cancel and change | `/cancel_order`, `/cancel_all_orders`, `/modify_order`, `/cancel_gtt_order`, `/modify_gtt_order` | at once, at once | at once, at once |
| The scalping terminal's Cancel all | `/scalping/api/cancel_all` | at once, at once (**refused** until v0.28.0; still so for a request that names no mode) | at once, at once |
| The `/trading` chart's line: x and drag of an order, x of the position | the three routes above (an API key's until v0.28.0: **refused**, **refused**, **waited**) | at once, at once | at once, at once |
| The order ticket, a basket, a new Protect, the terminal's Buy and Sell | `/api/v1/placeorder`, `basketorder`, `placegttorder`, `/scalping/api/order` | at once, waits; one order that closes, and a Protect, go at what is held when it is approved | the same |
| The terminal's Close, Close all | `/scalping/api/close_leg`, `close_all` | at once, waits, and goes at what is held when it is approved | the same |
| A stop, a target or a trail of the terminal that is hit | the server's own watch | at once, waits as a Close does (at once with `SUDARSHAN_SCALP_STOP_AT_ONCE`, off) | the same |
| Quick order's Exit half | `/scalping/api/close_leg` | at once, refused | at once, waits |
| An alert or a script: an order, a smart order, a basket, a split, options | `/api/v1/...` | at once, waits | at once, waits |
| An alert or a script: a cancel, a change, a close | `/api/v1/...` | at once, refused | at once, at once |

An order that waits answers "success" and names no order. Every screen that sends one reads that
(`approval.waits`, `waitsForApproval` on the phone, one file of cases) and says it waits: never sent,
placed or set, no hold kept for it, no stop set for a position that is not there, and the ticket
closes so a second press leaves no second order. The `/trading` chart's x on a position was a
plain market order of the size drawn there, outside the claim below; it is the app's Exit now.

## The mode an order was decided in (D22, v0.28.0)

Live and Analyze can be switched on another phone while a screen still shows the old one. An exit
then went to the sandbox and read as sent, or a practice order went to Upstox. So every order, cancel
and change of the app's own pages carries `expected_mode`, the mode on the screen that sent it, and
the server refuses it in words (412, "The app was switched to Live meanwhile. Nothing was sent.") when
the pipe it is about to take is the other one. The screen says the sentence, lets its "sent" mark go
as for any refusal, and shows the server's mode from then on.

- **Where it is asked** (`expected_mode.py`): in each service, on the read that picks the sandbox or
  the broker, never on a read of its own. An order in several parts is asked again for each: a switch
  in the middle refuses the rest, each part in words.
- **Who names it**: the phone, in the one place each request is built (`books/namedMode.ts`). The
  routes: the ten of the app's own pages, and `/api/v1/` placeorder, placesmartorder, basketorder,
  splitorder, optionsorder, optionsmultiorder and placegttorder. A cancel, a change and a close by API
  key are not among them: no page of the app uses them, and they answer 400 to a field they do not know.
- **After such a refusal nothing goes for 1.5 seconds** (`turnScreen` in `namedMode.ts`, one clock
  that every order button's request asks). The screen has just turned to the other mode, and the
  second tap of the same finger sent the practice order it had refused to Upstox. A press in that
  time answers with the same sentence, and the order ticket, the basket and the spread form close.
  Quick order's own look at the mode starts the same clock. A question he has to answer again is
  left as it is, and the kill switch never asks the clock.
- **The `/trading` chart takes the server's word** (`chartFetch.ts`, `chartOrders`): every order, cancel
  and change of its feed goes through that module and names its mode, so the feed's own look is off
  (`verifyMode`). It answered first, in a program's words, and the chart stayed in the old mode.
- **In Analyze a refusal of the app's own is said** (`saidBySandbox`): only what the sandbox itself
  answered is left to its event. An exit already on its way, or a login that has ended, was said by
  nobody in the dock and on the chart's x.
- **Nobody else is touched.** A request without the field does, byte for byte, what v0.27.0 did on
  every route in every state (`test_books_route_matrix.py`; recorded on v0.27.0 in
  `vectors/unnamed_requests.json`).
- **An order that waits keeps it** (`kept.py`). One decided in the other mode is refused at the door,
  not kept. Approved after a switch, it sends nothing and waits on ("This order was placed in Analyze
  mode, and the app is in Live now ..."); the Action Center names the mode beside it. An approval
  pressed on a page that shows the other mode approves nothing. An alert's order has no such note
  and goes, as always, in the mode of the moment it is approved.
- **What an approval did is said** (`approved.py`), to the app's own page: why nothing was placed, or
  that it is not confirmed, or that only two of a basket's three went, where OpenAlgo says "execution
  failed" or "executed successfully". In the Approved list such an order says "Nothing sent" or "Not
  confirmed". With no answer at all the page says that the order may have gone, and to look at Orders
  first; it read "Failed to approve order". A second phone that approves the same order is told that
  it was approved already (409), under every worker.

## A close that is approved later (M6.9, v0.28.0, v0.29.0)

An order that closes a position waits in Semi-Auto as a plain order for what was held as it was
pressed. Approved after an Exit, a second Close or a stop had already closed the position, it opened
one the other way round, outside the claim every exit takes. Such an order is kept as a close
(`kept.py`), and its approval goes through that claim and reads what is held under it (`approved.py`).

**Which orders.** The scalping terminal's Close, Close all and stops say it themselves
(`kept.a_close`). For every other single order of the app's own (Exit part, a stop, a target, a Sell in
the ticket, the chart's) the server looks as it is kept (`compared.at_the_door`): it only closes or
reduces what is held then, and it is a close; it opens, adds or would turn the position, and it is a
plain order, approved as it was placed; what is held could not be read, and it is **not compared**. An
order v0.28.0 kept reads as not compared. An alert's or a script's order is not looked at, and is kept
byte for byte as before.

**At market** (`tests/vectors/approved_close.json`, the same cases in Live and in Analyze):

| Held when it is approved | What goes | What the page says |
|---|---|---|
| as much as was asked, or more | what was asked, never more | OpenAlgo's own words |
| less | only that | "Approved. Only 65 of the 130 was still held, so 65 went out." |
| nothing, or the other side | nothing | "Approved, but nothing was sent. NIFTY 25900 CE is no longer held as MIS." |
| it cannot be read | nothing | "... could not be read just now. Use Exit in Positions if it is still open." |
| Upstox's positions do not list it, though it was traded today | nothing | "... do not list NIFTY 25900 CE just now ... Look in the Upstox app, and close it there with a market order if it is still open." |
| another exit is being placed, is not seen ended, or a market order works | nothing | that sentence |

**A stop, a target, a limit order, a Protect, and one not compared** (`approved_rests.json`):

| Approved | What goes |
|---|---|
| A stop, a target or a limit order that closes | placed for no more than is still held, in whole lots; nothing held, and it ends with "nothing was sent" |
| the same, when what is held cannot be read | nothing, and it **waits on**: approve it again in a moment |
| the same, while an exit of the position is being placed, is not seen ended, a market order that closes it still works, or a conversion to another product holds it | nothing, and it **waits on**, with words that name the stop, the target or the Protect and what is in its way: approved again once that exit has ended, it is sized on what is left. Ended there, a stop for what a part close leaves was gone with nothing placed |
| A Protect | set for no more than stands in Holdings, less what was sold today |
| One not compared | it goes only if it closes what is held now; where it would open, add to or turn a position, nothing goes and it waits on, with what to do |

- **In Live** it is `surface_exits.exit_once`, with the terminal's own reader: the claim, the hold of
  an earlier exit, Upstox's positions corrected by the order book's fills, the hold noted after. In
  the sandbox, which `exit_once` leaves alone, it is the claim the app's Exit takes there and the
  sandbox's own positions, with a market order still open counted as an exit on its way. A resting
  order takes the claim only while it is placed, and leaves no hold.
- **An approval is one attempt.** Whatever came of it, the row in the Action Center ends (`left`):
  "Nothing sent" in the Approved list, except where the tables say that it waits on. The claim is let
  go with it. So each approval reads the books for itself (`exit_once(fresh=True)`): what a close
  before it was refused for, up to 2 s ago, is never its answer, and its own refusal is nobody else's.
- **An order approved a moment ago** that Upstox's order book does not list yet (`compared.SENT`) makes
  the next one for the contract wait on, or the position would be counted twice.
  No other close of that contract is sized meanwhile either: the terminal's Close, a strategy's exit and a
  scalping stop send nothing and say to look at Orders (`surface_exits.APPROVED_NOT_LISTED`,
  `scalp_stops.held_now`), because an approved limit order that fills as it is placed leaves no hold.
  The app's own Exit does not ask this yet (as in v0.28.0).
- **Approve all** sends the orders on one contract and side in the order in which each could fill
  (`kept.Press`; `approve_all_pairs.json`): an alert's market order before the close, closes at market,
  limit orders nearest the price first, stops, a Protect. An alert's resting order that comes after one
  which may have closed the position goes only if it still closes something. Then the baskets that close
  something (below), the oldest first. Everything else goes last, newest first as before.
  A basket that is known to have closed nothing, because its position is gone or smaller, does not hold back
  the stop of a new entry (`Press.answered`): one of the app's own that opened when it was compared goes, and
  an alert's when another order in the press may open what it closes. Without one it was for the position that
  is gone, and waits on. A single close that found its position gone still holds both back, as since v0.29.0:
  the stop of a new entry of the same contract waits on and says so, though the entry goes.
- **A close larger than one order may be** goes as several. Every part refused is a refusal, with
  Upstox's reason and no hold (`split_close.py`); one part placed, or one whose answer is not known,
  is held as any close that may have gone. While a part's answer is not known the hold does not end with
  the parts that were named: that one can fill after them (`surface_exits.PARTS_UNKNOWN`).
- **Approved in the other mode it waits on**, whoever asked: the stop's close, which comes with no
  request, is kept with its mode too.
- **The words follow the approval's own rule** (`approved.terms`): the row in the Action Center and the
  notice after Place say what an approval will do (`tests/vectors/approval_words.json`).
- **Shares for delivery.** A Sell of a holding stays a plain order: Upstox and the sandbox refuse a
  delivery sell with nothing behind it, so it can open nothing. Only today's CNC position is compared.
- **Not matched:** an options order that holds the same contract as a waiting close.

**A basket** (v0.30.0; `approved_basket.py`, `test_books_approved_basket.py`). One placed on the app's own
pages (the Strategy Builder, the Arbitrage page) is compared order by order as it is kept, and the ones that
only close are noted. When what is held cannot be read then, it is not kept, and he is asked to place it
again. Approved, each of those has to close what is held as it did then, read under the claim every exit
takes. If one does not, or an exit of it is on its way, nothing of the basket goes: it waits on, and the
words name the contract. It is never made smaller, because a spread with one side less is another trade.
What of it closed at market leaves the hold of any exit. One that only opens, one from an outside program or
Flow, and an options order go as they were placed.

## A stop of the scalping terminal in Semi-Auto (M6.9, v0.29.0)

The server watches the terminal's stops, targets and trails and sends the close when one is hit
(`services/scalping_risk_monitor_service.py`). In Semi-Auto that close waits for approval, and the watch
ends with it: kept, it would leave another close waiting on every tick. So nobody watches the position
until the owner approves (`scalp_stops.py`):

- **It is said before**: in Semi-Auto the terminal says so above its positions while a stop is set, under
  the stop and target for every entry, and in the sheet where one is set (`closes_wait` in the answers of
  `/scalping/api/sl`).
- **It is said at once when it happens**, on Telegram and on whatever page is open: what was hit, at which
  price and when, that nothing has gone out, and that Exit in Positions is the way to be out now
  (`stop_told.py`).
- **`SUDARSHAN_SCALP_STOP_AT_ONCE`** (`off`, `sandbox`: Analyze mode only, `on`) lets that close go at once,
  as the owner's own Exit does: with his login, through the same claim, books and hold. Refused or not
  answered, it is what it is in Auto: the stop stays and tries again. In Auto the switch changes nothing.
- **In the mode it was set in, or not at all.** Switched at any point between the tick and the order, the
  stop sends nothing, leaves nothing waiting and stays set.

## When a stop of the scalping terminal is let go (M6.9, v0.29.0)

In every order mode, a stop, a target or a trail ends only when the book says that nothing is held, or when
its close went out whole or waits for approval. Otherwise it stays set and tries again with the next price,
three seconds on, for what the book says is held then (`scalp_stops.lets_go`, `test_books_stop_stays.py`).
There is no switch for this: in Auto and Live a stop that was dropped without a word before v0.29.0 now stays
and sends its close.

- **A book that could not be read is not a flat position.** What is held is read as the close itself is
  sized: Upstox's positions with the order book's fills, or the sandbox's book, whichever the stop was set
  in, each of Upstox's reads cut off after 4 seconds (`held_now`). So a position bought a moment ago, which
  the positions do not list yet, is closed too.
- **A close above the freeze quantity** goes as several orders. With one of them refused the stop stays, and
  the next try closes what is left. With one whose answer was lost it stays too, and nothing goes beside
  that one while it may still be on its way (150 seconds, then as long as it works at Upstox).
- **What fills as the close is sized**, the rest of an entry, is not in what the close asked for. The book
  read under the claim shows it, and the stop stays for it (`surface_exits.MORE_HELD`).
- **How often it tries.** Each try reads Upstox's positions and orders. Every 3 seconds without end, one stop
  whose close was refused used about 1,800 of the 2,000 reads Upstox allows in half an hour, which the
  owner's own Exit needs. So: every 3 seconds for the first half minute, then every 10, after five minutes
  every 30 (about 260 reads in half an hour; `scalp_stops.Pace`, `test_books_stop_pace.py`). It is quick
  again when the reason changes (a figure in Upstox's sentence that moves with the price is no other
  reason), and when an exit is asked for that position by anyone: his Exit, Exit all, the terminal's
  Close, an alert (`exit_guard.presses`). The next price is then tried, never less than 3 seconds after
  the last try. What ends by itself (an exit that was in the way, a login) is seen by the next try only: up
  to 30 seconds later, when the stop could not go for more than five minutes.
- **Never a position of the other side.** A stop's row stays when its position is closed another way, and
  it is for one contract, not for one position. A long's stop that finds a short held (or the reverse)
  sends nothing, is done, and he is told so (`scalp_stops.other_side`); before, it bought the short back.
  A later position of the same side is still closed by the old levels, as OpenAlgo built it.
  The terminal's stop for every entry was set after any order, so a Sell of one lot of two put a short's stop
  in the place of the long's own, and the lot that was left had none that would act. An order that leaves some
  of what is held the other way sets none now (`frontend/src/sudarshan/books/stopOfTheRest.ts`).
- **One that was just set** is not let go of because the books show nothing held, or the other side. The
  terminal sets its stop for an entry as the order has gone, and in that second both of Upstox's books can be
  that order behind. For 15 seconds it stays and looks again (`scalp_stops.just_set`); nothing is sent for it
  meanwhile unless its own position is there.
- **Only that very stop.** As the order leaves, the watch looks whether it is still set: one removed or
  changed while the books were read sends nothing. One set in its place meanwhile stays, saved and watched,
  and is not moved by the old one's trail (`scalping_db.same_stop`).
- **The table of the stops.** One that cannot be read is not an empty one: the watch keeps what it has, and
  the page keeps what it shows and says so. A save or a removal that failed is said there, and what is set is
  read again (`frontend/src/sudarshan/books/stopWords.ts`).
- **He is told** (`stop_told.py`, `test_books_stop_told.py`), on Telegram and on whatever page is open, once
  a hit and cause and never once a try. At once when the close or a part of it was refused; after about ten
  seconds when it could not be sent (what is held cannot be read, another exit is in the way, the app is not
  logged in), or when Upstox has not answered it; once more when it has gone out after all (in Live: has
  filled), or the position is held no more. Each message names the contract, the price and the time of the hit, that the position is
  or may still be open, and the way out: Exit in Positions, or the Upstox app where the app itself can
  neither read nor send. A stop whose position is held in another product now ends, as before, and he is
  told that too.
- **A close that could not be kept for approval** (Semi-Auto, the app's own table not writable) is a refusal,
  not an order that may have gone (`kept.or_refused`): it held every exit of the position back for 150
  seconds. The answer to any other order stays OpenAlgo's.
- **A restart, and the other mode.** The watch takes its stops from the table again and asks for the feed
  until it is there (after 5 seconds, then longer, a minute at most); before, it asked once. Each time
  it asks while there is none (no broker login yet) it makes a new client, and under eventlet every client
  that ended left a descriptor open for good; it closes its thread's hub now
  (`services/websocket_client.py`, `_close_loop`; `test_books_stop_eventlet.py`). A switch
  between Live and Analyze makes it take up the stops of the mode the app is in.
- **An order that Upstox takes and rejects a moment later** (Live, v0.30.0; `stop_done.py`,
  `test_books_stop_done.py`). The stop is let go of with the order's number, so one set for his next position
  acts at once. The worker that sent the close then looks in the order book, after 1, 2, 5 and 10 seconds and
  every ten after that. Rejected, or never listed, with the position still held: the stop is set again as it
  was, with its trail where it stood last, he is told at once and why, and the next price past it tries
  again. Not when he has gone on himself since it was hit: he has removed it or set one there
  (`scalp_stops.ACTS`), or the order book shows more filled on the side that opens the position, so that
  what is held may be his next one. Cancelled, by him or by the exchange: it is not set again, because he may
  be getting out another way and two orders would turn the position. Whenever it is not set again he is told
  that nothing looks after what he holds, or that the stop he has set there since does. Still working after
  about ten seconds: he is told, and nothing goes beside it. Not looked after: the sandbox, whose orders end
  as they are placed, another broker's orders, and a close that was out when the app stopped.
- **Not covered:** a try, or a word about one, comes with a price: for a contract that does not trade there is
  neither.
  Only what the feed's answer names as taken counts as watched: OpenAlgo's client never raises, and "not
  connected", an answer that came too late and a refused contract were all marked as subscribed and never
  asked for again. The watch's own next tries ask the feed only and read no table, so a trail that moved
  since it was last written stays; they go on, a minute apart at most, for as long as the stop is set.
  The same after a reconnect, whose own subscribe nobody looked at (`_subscribe_or_ask_again`).
  A stop that nothing has watched for about a minute while its market is open is told to him once, on
  Telegram and on the open page (`stop_told.unwatched`).
  One on a contract that has expired is left alone: nothing of it is held, and the feed takes it no more
  (`scalp_stops.expired`). That is about the watch's own subscription; a feed that is down as a whole is the
  operations watch's (`sudarshan/ops/watch`).

## One exit at a time: what the review of v0.27.0 changed

- **An order that waits for approval is not an exit.** In Semi-Auto an order that comes by API
  key is kept in the Action Center and answers success with no order. `surface_exits.exit_once`
  notes no hold for such an answer (`queued`), whatever surface sent it: nothing reached Upstox,
  and a hold for it refused Exit, Exit all and the server watch's stop for 150 seconds and
  longer. Quick order's Exit half in Live is refused before that, in words ("Semi-Auto is on:
  ...", `approval.exit_refusal`, asked in `blueprints/scalping.close_leg` for every request that
  names its mode and does not say that it `may_wait`). The scalping terminal's own Close says so: it
  is still queued, as upstream's, and sized when it is approved (above). A phone with v0.27.0's page
  still open names its mode and nothing else, and is refused in those words as it was
  (`tests/vectors/named_requests_v0270.json`, recorded on v0.27.0).
- **A refusal is repeated only to a surface that reads the books the same way.** The 2 s memory
  (`surface_exits.REFUSALS`) is shared by the scalping terminal and the strategy module, which use
  one reader; the server watch's reader also judges the owner's own resting orders, so its
  refusals are kept under its own name (`_refusal_key`) and nobody else is answered from them. An
  approval in the Action Center is neither answered from it nor kept in it (above).
- **A reader that is about to do something it cannot take back asks the hold first**
  (`Book.earlier`): the server watch, before it cancels the owner's own order
  (`sudarshan/bracket/README.md`, L21). `exit_once` answers with the reader's own verdict.
- **The sandbox's Exit half takes no claim.** The sandbox is left alone by `exit_once` on purpose
  (its book shows an exit the moment it is placed), and a claim there would change the scalping
  terminal's sandbox close too. Not done; the phone reads the position before a sandbox half
  instead (`scalp/orders.ts`, `stillThere`).

Vectors: `tests/fill_vectors.json` (raw Upstox rows, cases marked `row: overdue`),
`tests/vectors/row_overdue.json` (shared with the phone), `guard/tests/witness_vectors.json`
(B11). Through the real Exit all: `tests/test_books_row_missing.py`.
