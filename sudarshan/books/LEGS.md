# Three order features, each off until the owner turns it on (v0.27.0)

| Feature | Setting in OpenAlgo's `.env` | What it adds |
|---|---|---|
| A leftover order cancelled by itself (M5.20, N10.4) | `SUDARSHAN_LEFTOVER_CANCEL` | when a stop or a target fills and closes the position, the other order is cancelled |
| All the picked legs placed together (M11.7) | `SUDARSHAN_LEGS_TOGETHER` | one confirmation under the payoff, then every leg, buys first |
| A position converted (M6.9) | `SUDARSHAN_CONVERT_POSITION` | Intraday to Overnight for F&O, Intraday to Delivery for shares |

Each setting takes `off` (the default, and any word it does not know), `sandbox` (only while the
app is in Analyze mode, on the sandbox's own books) or `on` (Live too). `order_flags.py` reads them
on every call. A release writes them (`sudarshan/ops/deploy/openalgo-env.conf`); all three ship
`off`. Every order goes through the senders the app already has: there is no second way to place,
cancel or convert.

## 1. A leftover order cancelled by itself

A stop and a target placed by hand for one position are two separate orders. When one fills, the
other still works: a SELL stop left on an option no longer held opens a short. Since v0.23.0 the
app and Telegram say so. With this setting on, that order is cancelled, and Telegram says what
became of it: "Target filled; your stop on NIFTY 29 DEC 25900 CE was cancelled (SELL 65, trigger
₹88.00)."

```
a fill -> sudarshan-alerts: LeftoverDesk names the orders left (alerts/leftover.py, cover.py)
       -> LeftoverCanceller asks, once per notice (alerts/leftover_cancel.py)
       -> POST /sudarshan/books/internal/leftover, sealed (blueprints/sudarshan_books.py)
            books read fresh: positions, then orders, then trades (leftover_books.py)
            the rule: which may be cancelled (leftover_rule.py)
            the claim: once per order, checked and taken under one lock (leftover_cancel.py);
              shared with the server watch's cancel before its exit, each taking over from the
              other only 150 s after the other's last cancel
            the app's own cancel (services/cancel_order_service.py)
       -> one line on Telegram: cancelled, refused, not confirmed, filled first, or left and why
```

It cancels only when all of this is true: nothing of the contract is held in any product, and
Upstox's positions themselves list the contract in the product of the order that closed it (a row
at 0 counts; a row that is missing never reads as "nothing held", and the question is asked again
in a minute); the order that closed it was the owner's own stop or target (or the exit of the server's watch on that
position), filled no more than three minutes before; the order left is his own too, on the same
side and in the same product, at rest at the exchange (open, waiting for its trigger, or resting
after a change: Upstox's `modified`, `not modified`, `not cancelled`), not changed since the
close, no leg of a GTT; it was
placed while that position was open; and it is for no more than was held, counted together with
every other order of its kind that worked beside it. Everything else is told, never touched.

### The table of cases

Every row is a test, by this name, against the rule, against Upstox's books (also while the
positions lag the last fill) and, where the sandbox can hold it, against the sandbox
(`tests/leftover_table.py`; `test_books_leftover_docs.py` holds this table to it).

| Case | Cancelled | Left, and told why |
|---|---|---|
| the target fills and closes the position: the stop is cancelled | the stop | |
| the stop fills and closes the position: the target is cancelled | the target | |
| a short option bought back at its target: the buy stop is cancelled | the stop | |
| a position carried from yesterday closes at today's target: its stop is cancelled | the stop | |
| both orders placed in Upstox's own app are his too | the stop | |
| intraday shares: the stop is cancelled as an option's is | the stop | |
| the target has filled in part and the rest works: something is still held | nothing | |
| the target fills in two parts: the stop is cancelled after the last | the stop | |
| the target filled in part, then the stop closed the rest: the rest of the target goes | the rest of the target | |
| the closing order was for more and its rest still works: nothing is touched | nothing | the stop: it may still fill |
| the target's rest was cancelled after a part fill, and the stop closed what was left | the second target | |
| two stops for a half each: both are cancelled when the target closes the whole | both stops | |
| two stops for the whole each: which is the position's cannot be told, so neither | nothing | both stops: more than was held |
| one of two whole stops fills: the target goes, the second stop is left and told | the target | the second stop: more than was held |
| scaled out at two targets under one stop: the stop goes with the last | the stop | |
| a reversal: the sell for twice the position leaves a short, so nothing is left over | nothing | |
| a stop for twice the position is a stop and a new short: left and told | nothing | the stop: more than was held |
| after a reversal is itself closed, the first round's sell stop is not on that side | nothing | |
| a GTT's leg: Upstox ends it itself, so it is left | nothing | the GTT's leg |
| a sell limit placed before the position was opened is a trade of its own | the stop | the limit: placed before |
| a sell stop placed after the close is a new trade | nothing | the new stop: placed after |
| a second limit beside the target that filled: more than was held, left and told | nothing | the limit: more than was held |
| a stop he changed after the close is his to keep | nothing | the stop: changed since |
| a stop from an earlier round is not this position's | nothing | the stop: placed before |
| the order left is a strategy's or an alert's: its sender looks after it | nothing | that order |
| a strategy's or an alert's order closed the position: his stop is told, not cancelled | nothing | the stop |
| nobody can say who placed the order left: it is told, not cancelled | nothing | that order |
| the server's watch sold at his target: the stop resting at Upstox is cancelled | the stop | |
| a strategy's order closed it at market: his stop is told, not cancelled | nothing | the stop |
| nobody can say who placed the order that closed it: his stop is told, not cancelled | nothing | the stop |
| he closed it at market himself: the stop is told, as before | nothing | the stop |
| the stop is in the product the position was converted from: told, not cancelled | nothing | the stop: another product |
| the same contract is still held in another product: nothing is left over | nothing | |
| closed more than three minutes ago: he has seen it, so it is his | nothing | the stop |
| he is changing or cancelling it at this moment: it is his | nothing | the stop |
| two orders filled in the same second: which closed it cannot be told | nothing | |
| shares sold from what is held for delivery: never judged here | nothing | the stop |
| a plain entry with a stop: nothing has closed | nothing | |

### Whose order it is

"His own" is read from the name an order was placed under: the app's ticket names the screen it
was opened on (Positions, Orders, Holdings, Options, OptionChain, Payoff, Build-up, Watchlist,
Screener, chart-trading), and the quick-order screen itself (Quick order). Those names, and the
server watch's, are kept for the app
(`own_names.py`): an order sent to the API under one of them without the owner's own logged-in
session is recorded as "Options (outside sender)", and is a strategy's or an alert's from then on.
The order itself goes exactly as it was asked; nothing is refused over a name. A sender inside
the app (Flow, the strategy module) keeps the name it gives itself.

### Defaults the owner can change

| Decision | Default |
|---|---|
| A position he closes at market himself (Exit, or in Upstox's app) | the stop left is told, not cancelled: the Exit question already says it stays |
| How long after the fill an order may be cancelled | 3 minutes (`leftover_rule.FRESH_S`) |
| Two stops (or two targets) that add up to more than was held | neither is cancelled; both are told |
| Semi-Auto mode, or a mode that could not be read | nothing is cancelled by itself; asked again right before the cancel (`approval.py`) |
| Telegram for a sandbox cancel | yes, beginning "Sandbox:"; a sandbox order that is left is shown on the phone's card only |

### What it does not do

- It never places, changes or closes anything, and never touches a GTT.
- While Upstox's positions do not list the contract in the closing order's product, nothing is
  cancelled: after the second look a minute later the order is only told, as with the setting off.
- A new entry in the same contract sent in the second between its read and its cancel is not seen:
  the stop is cancelled and Telegram says so, and the new position has no stop until one is placed.
- An order whose cancel Upstox refused is not tried again by itself: Telegram says to cancel it.
- Only while `sudarshan-alerts` listens (trading days, 08:45 to 16:00).

### Checks in Analyze mode (the owner, with the setting at `sandbox`)

1. Buy one lot of a NIFTY option at market. On its sheet place **Stop** (below the price) and
   **Target** as a limit a little above the price, so that it fills soon.
2. When the target fills: Positions shows it closed; Orders shows the stop as cancelled within a
   few seconds; Telegram says "Sandbox: target filled; your stop on ... was cancelled".
3. The same with the stop filling first: the target is cancelled.
4. Buy one lot, place a stop, then press **Exit**: the stop stays working and the card at the top
   of Orders names it, as before.
5. Buy one lot, place a stop for two lots and a target for one: when the target fills, the stop
   stays and the card names it.
6. Set the setting back to `off`: step 1 leaves the stop working, as before.

## 2. All the picked legs placed together

Up to four legs are picked on the option chain, each with its side and lots, and the payoff shows
what they make together. **Trade the legs** opens the order ticket for one leg after another. With
this setting on, **Place all legs together** stands under it: one confirmation, then every leg.

The confirmation shows, before anything is sent: every leg in the order it goes; one price rule for
the set (at market, or a limit price for each leg, which he can edit); the product (a leg already
held goes in the product that holds it, and says so); the margin for the set, with a warning when it
is more than is available; and what happens when one leg does not go. In Analyze mode it says that
nothing goes to Upstox.

```
one tap -> POST /sudarshan/books/api/legs (options/legsRun.ts, blueprints/sudarshan_books.py)
        -> checked whole, nothing sent on a refusal (books/legs.py): the setting, the app's mode
           against the mode on screen, the login, Semi-Auto, whole lots of a listed contract, the
           price on its tick, no exit of a leg's position on its way
        -> claimed under one lock: this request, this book, the same legs a moment ago
        -> the kill switch and the owner's limits, for the whole set (guard/batch.py, a basket's)
        -> one leg at a time, bought legs first, each through the app's own place_order_with_auth;
           each is looked up in the order book before the next
        -> what became of each leg, on the screen as it happens (GET .../<request>)
```

### Where a set stops

Two bought and two sold legs. Nothing after the leg it stops at is sent, and nothing before it is
undone. A set also stops when an exit of one of its contracts, or an Exit all, is sent from another
screen while it runs: what was bought to hedge a sold leg may be gone. Every row is a test by this name (`tests/test_books_legs.py`; `test_books_leftover_docs.py`
holds this table to it).

| Case | Orders sent | What the screen says |
|---|---|---|
| the first bought leg is refused | 1 | that leg was refused, with Upstox's reason |
| the second bought leg is refused | 2 | the first is filled, with its Exit |
| a bought leg is taken, then rejected for margin | 1 | as a refusal |
| the first sold leg is refused | 3 | both bought legs are filled, with their Exits |
| the first sold leg is taken, then rejected for margin | 3 | as a refusal |
| the last leg is refused | 4 | the other three are filled, with their Exits |
| no answer comes for a leg | 1 | not confirmed: check Orders |
| the answer names no order | 3 | not confirmed: check Orders |
| a bought leg waits for its price | 2 | no sold leg was sent; its order still waits in Orders |
| a bought leg fills in part | 2 | no sold leg was sent; how much of it filled |
| the rest of a bought leg is cancelled | 1 | it ended before it filled whole |
| a bought leg ends as complete with less than asked | 1 | it ended before it filled whole |
| the order book does not show a leg | 1 | check Orders |
| a sold leg waits for its price: the hedge is there, the next one goes | 4 | every leg was sent; which one still waits |

### Defaults the owner can change

| Decision | Default |
|---|---|
| Price rule the confirmation opens with | Market, as the ticket does; Limit starts at each leg's last price |
| Product | the one last picked for F&O on this phone, else Intraday (MIS); a held leg keeps its own |
| How long the bought legs may take to fill before the first sold one | 10 seconds (`legs.FILL_S`), then the set stops with their orders left working |
| How long one leg's own result is waited for | 3 seconds (`legs.SETTLE_S`) |
| When no further leg is sent, however it goes | 45 seconds after the first (`legs.SENDS_FOR_S`) |
| The same legs again within two minutes | asked about first: the next confirmation says when they were placed |
| Semi-Auto mode, or a mode that could not be read | refused whole: a leg held for approval cannot be followed by the next. Asked again before each leg, so a switch in the middle sends no further one |
| The margin is more than is available | said, never held back |

### What it does not do

- It never cancels, exits or retries anything by itself.
- It does not go through the basket service, which sends every leg at once: that cannot stop at a
  refusal or wait for a hedge.
- A leg claims its position while its order is sent, as an exit does: an Exit tapped in the same
  instant is refused with a sentence, or the leg is not sent and the set stops, never both sent.
  After a leg that closes what is held (a sell of a long, a buy of a short), the next exit or
  order on that contract waits until the order book shows the leg's order ended. A leg that adds
  holds nothing back: its order resting does not keep an Exit, or the server watch's stop, from
  going. Which it is is read from Upstox's books right before the leg; when they cannot say, the
  leg is taken for one that closes.
- A restart of the server in the middle sends no further leg. The screen then says the set is not
  confirmed; Orders has every leg that went.
- The Exit it offers is the Positions page's: it closes all that is held of the contract in that
  product, and says so when that is more than the set bought.
- Futures and options of NSE and BSE only, as the payoff.

### Checks in Analyze mode (the owner, with the setting at `sandbox`)

1. On the NIFTY chain pick one call to buy and a higher one to sell. Open **Payoff**, then
   **Place all 2 legs together**. The confirmation lists the bought leg first, each with its
   product and "At market", and the margin.
2. Press **Place 2 legs**. Both legs read "Filled at ₹...", and Positions shows both.
3. Pick the same two legs again within two minutes and place them: it says when they were placed.
   Press Done, open it again: the confirmation says "This places them a second time".
4. Pick two other legs. Choose **Limit**, set the bought leg's price well below its last price and
   place: after about ten seconds it says the bought leg has not filled and no sold leg was sent.
   Orders shows one order waiting. Cancel it there.
5. Pick a leg you hold in NRML with one you do not hold: the confirmation says the held one goes in
   NRML.
6. In Settings, Risk, turn the kill switch on and place a set: it is refused whole. Turn it off.
7. Switch OpenAlgo to Semi-Auto mode and place a set: it is refused whole and the Action Center
   stays empty. Switch back to Auto.
8. Set the setting back to `off`: the button is gone and **Trade the legs** is as before.

## 3. A position converted from Intraday

An Intraday (MIS) position is squared off before the close. To keep it, it has to be converted, and
until now that meant Upstox's own app. With this setting on, a position's sheet on the phone has
**Convert to NRML** (a future or an option of NSE or BSE, bought or sold) or **Convert to Delivery**
(shares that were bought). Nothing else is converted, and nothing back to MIS.

The sheet says first: what changes; how much of the position (all of it, or whole lots of it; shares
one by one); the margin it needs in the new product beside what it needs now, with a warning when the
difference is more than is available; and each stop or target that stays in MIS.

```
one tap -> POST /sudarshan/books/api/convert (books/convert/ConvertEntry.tsx, blueprints/sudarshan_books.py)
        -> the setting, the app's mode against the mode on screen, the login, the kill switch
        -> claimed: this request once, and the position (exit_guard.converting), so no exit of it is
           sized from a row that is about to move, and none on its way is overtaken
        -> the contract's books read fresh inside the claim: the side shown is still held, no more than
           is held, whole lots, no market order at work on it, not held the other way in NRML
        -> Upstox asked once, never again (broker/upstox/api/convert_api.py); in Analyze mode the
           sandbox moves it on its own positions and funds, in one commit (convert_sandbox.py)
        -> the books looked at for three seconds: "converted" only when the positions show it and
           what every exit is sized from (the rows corrected by the order book's fills) says the
           same as the rows; otherwise exits of the contract stay held, in MIS and in the product
           it took, and are looked at again when the next one asks (at most every 5 seconds)
```

### What each answer becomes

Every row is a test by this name (`tests/test_books_convert.py`; `test_books_leftover_docs.py` holds
this table to it).

| Case | What the owner is told | Exits of the position |
|---|---|---|
| converted, and the positions show it | converted | go |
| converted, and the day's figures move with it | converted | go |
| converted, and the row it moved to shows no day's figure | accepted | held until the books add up |
| converted, and the emptied row is gone | accepted | held until the books add up |
| taken, and the positions lag | accepted | held until they show it and add up |
| refused for margin | refused | go |
| no connection was made | refused | go |
| no answer, and nothing moved | unconfirmed | held for a minute, then until the books add up |
| no answer, and the positions show it | converted | go |
| Upstox broke | unconfirmed | held for a minute, then until the books add up |
| an answer of another shape, nothing moved | unconfirmed | held for a minute, then until the books add up |
| an answer of another shape, the positions show it | converted | go |

Why exits are held: Upstox's positions can lag. An Exit of the old MIS row after the quantity has moved
to NRML would sell in MIS what is no longer there and leave both open.

Why "the books add up" is a gate (v0.27.0): every exit, Exit all and reducing order is sized from the
positions rows corrected by the order book's fills (`fills.py`). If Upstox leaves the day's figures
on the MIS row, or moves them with the quantity, that correction stays right. If the NRML row shows
the quantity and no day's figure, it reads 65 carried in NRML and 65 bought today in MIS: twice the
position. Which of these Upstox does is not documented. So after a conversion the rows and the
corrected figures are compared, in one read; while they differ the answer says so ("Upstox's positions
show ... as NRML now, but they do not add up with today's orders for it yet"), no exit, Exit all or
reducing order of the contract is sent by this app in either product, and each refusal says to exit
in the Upstox app if it still says so after a minute. The hold ends at the first look that finds them
equal; it is kept in this process, for 16 hours at most, and a restart of the app forgets it.

### To confirm from Upstox's documentation before `on`

Confirmed on 25 Dec 2026 from Upstox's own documentation page and its official SDKs:

1. The method and the address: `PUT https://api.upstox.com/v2/portfolio/convert-position` (singular).
2. The names of the fields: `instrument_token`, `old_product`, `new_product`, `transaction_type`,
   `quantity`.
3. The product letters: `I` for Intraday and `D` for Delivery, which is NRML for a future or an option.

Still taken for granted, each in one function, `_upstox_conversion` in
`broker/upstox/api/convert_api.py`, and to be compared with the page; until then use `off` or
`sandbox`:

4. `transaction_type`: `BUY` for a position that was bought, `SELL` for one that was sold (the
   position's side, not the side that would close it).
5. `quantity`: units, not lots, and a part of the position is allowed.
6. The answer when it is done: `{"status": "success", "data": {"status": "complete"}}`, and whether any
   other word than `complete` can come with `success`. Another answer is read as "not confirmed" and
   settled from the positions, never as done.
7. Whether the call needs the registered static IP, as an order does, and which rate limit it counts in
   (it takes its turn in the order budget here).
8. Until what time an Intraday position can be converted, and whether one carried from another day can.

If a point differs, only that function changes; the tests name it.

Not in any documentation, so found out on the first Live use (one lot, with the Upstox app open):

9. What the two positions rows show after a conversion: `quantity`, `day_buy_quantity` and
   `day_sell_quantity` of both, and whether the emptied MIS row stays. The app reads this itself: when
   the answer says the positions "do not add up with today's orders", the rows are of the kind
   `fills.py` cannot correct, exits of that contract go through the Upstox app that day, and
   `fills.held_by_product` needs a rule for it before Convert is used in Live again.
10. Whether an order changed at Upstox keeps the status `modified` while it rests, and whether its
    `order_timestamp` stays the time it was placed (the leftover rule reads both).

### Defaults the owner can change

| Decision | Default |
|---|---|
| A stop or a target resting in MIS | stays, and is named before and after; nothing is cancelled or placed for it |
| The kill switch is on | refused: a converted position stays open overnight |
| Semi-Auto mode | converts: it is the owner's own tap on the screen, as his Exit is, and no order |
| The same contract held the other way in NRML | refused |
| MCX, currency, NRML to MIS, Delivery to MIS | not offered |
| How long before a conversion with no answer is looked at again | 60 seconds (`exit_guard.CONVERSION_SHOWS_WITHIN_S`) |
| How often a held conversion is looked at again when exits ask | every 5 seconds at most (`exit_guard.CONVERSION_CHECK_EVERY_S`) |
| Rows and corrected figures that never add up | exits of that contract stay held in this app until the app restarts or 16 hours pass: use the Upstox app |

### Checks in Analyze mode (the owner, with the setting at `sandbox`)

1. Buy two lots of a NIFTY option as MIS and place a stop for both. Open the position:
   **Convert to NRML** stands under Stop, Target and Exit part.
2. Open it: the margin line shows figures and the stop is named as staying in MIS. Lower it to one
   lot and press **Convert 65**: the message says one lot is converted; Positions shows one lot in MIS
   and one in NRML; the funds have not changed by more than the difference of the two margins.
3. Convert the other lot: the MIS row is gone. Cancel the MIS stop in Orders and place a new one from
   the NRML position.
4. Buy a few shares as MIS and convert them to Delivery: the available funds fall by about four
   fifths of their value.
5. With little cash left, try the same with more shares: it is refused, the words say how much more
   it needs, and nothing changed.
6. Exit a position that was converted: it closes in NRML.
7. Set the setting back to `off`: the button is gone.
