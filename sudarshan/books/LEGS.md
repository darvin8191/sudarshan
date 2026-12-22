# Three order features, each off until the owner turns it on (v0.26.0)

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
            the claim: once per order, checked and taken under one lock (leftover_cancel.py)
            the app's own cancel (services/cancel_order_service.py)
       -> one line on Telegram: cancelled, refused, not confirmed, filled first, or left and why
```

It cancels only when all of this is true: nothing of the contract is held in any product; the
order that closed it was the owner's own stop or target (or the exit of the server's watch on that
position), filled no more than three minutes before; the order left is his own too, on the same
side and in the same product, at rest at the exchange, not changed since, no leg of a GTT; it was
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
| he closed it at market himself: the stop is told, as before | nothing | the stop |
| the stop is in the product the position was converted from: told, not cancelled | nothing | the stop: another product |
| the same contract is still held in another product: nothing is left over | nothing | |
| closed more than three minutes ago: he has seen it, so it is his | nothing | the stop |
| he is changing or cancelling it at this moment: it is his | nothing | the stop |
| two orders filled in the same second: which closed it cannot be told | nothing | |
| shares sold from what is held for delivery: never judged here | nothing | the stop |
| a plain entry with a stop: nothing has closed | nothing | |

### Defaults the owner can change

| Decision | Default |
|---|---|
| A position he closes at market himself (Exit, or in Upstox's app) | the stop left is told, not cancelled: the Exit question already says it stays |
| How long after the fill an order may be cancelled | 3 minutes (`leftover_rule.FRESH_S`) |
| Two stops (or two targets) that add up to more than was held | neither is cancelled; both are told |
| Semi-Auto mode | nothing is cancelled by itself |
| Telegram for a sandbox cancel | yes, beginning "Sandbox:"; a sandbox order that is left is shown on the phone's card only |

### What it does not do

- It never places, changes or closes anything, and never touches a GTT.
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
