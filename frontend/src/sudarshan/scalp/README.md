# Quick order (D22, M5.22)

`/quick-order`: a phone screen for buying index options at the money and exiting them, with the
buttons under the thumb. It ships off (`setting.ts`): off, it reads no price and sends nothing, and
every menu names it "Quick order (off)". Turned on, it reaches Analyze mode only; Live is a second
choice in its settings.

| file | what it holds |
|---|---|
| `rules.ts` | the ATM, the limit, when a price is current, when a press asks first |
| `press.ts` | nothing changes under a finger; a press is timed by the touch, not by its handling |
| `buys.ts` | one press, one order; no answer is "Not sure if it was placed" |
| `gate.ts` | what stops a buy |
| `orders.ts` | the senders: the ticket's place order, the app's Exit, the scalping terminal's reducing close for a half |
| `words.ts` | every sentence a trader reads here |
| `menu.ts` | the entry's name while the screen is off |

## What the screen sends

| action | route | in Live |
|---|---|---|
| Buy | `/api/v1/placeorder` | only with "Live too" switched on |
| Exit, Exit all | `/close_position`, once per position | always: the app's own Exit, sized by the server |
| Exit half | `/scalping/api/close_leg` | only with "Live too" switched on (it is this screen's own order) |

Exit half is not sent when the book holds less than its button named, or the other side: its
figure would then be more than half of what is left.

## The mode an order was decided in (`expected_mode`)

Live and Analyze can be switched from another device or tab. The screen asks the server for its
mode before each order, and the app can still be switched between that look and the order. So
each request above carries `expected_mode`, "analyze" or "live", and the server refuses it with a
sentence ("The app was switched to Live meanwhile. Nothing was sent.") when the pipe the order is
about to take is the other one. The check sits on the read that picks the pipe, so no second read
can disagree with it (`sudarshan/books/expected_mode.py`, which lists the places). A request
without the field goes exactly as before: outside platforms never send it.

The refusal answers 412, not 409: the phone reads a 409 on an exit as "an earlier exit is still
being placed" and would hold the row. Its body carries `mode_changed` and `platform_mode`. For 1.5
seconds after it, and after this screen's own look has turned it, no order button sends anything
(`turnScreen`, `books/namedMode.ts`): the second tap of a finger is not a decision in the new mode.

### Every order of the app's own pages names it now (v0.28.0)

The list that stood here, of the tickets that could take the field later, is done: the order ticket,
Exit from Positions, the watchlist and the charts, Exit all, Cancel, Cancel all, Modify, a GTT's
change and cancel, Protect, the scalping terminal's Buy, Close, Close all and Cancel all, and the
app's own baskets. It is named where the request is built (`books/namedMode.ts`), so a page cannot
forget it, and `namedMode.test.tsx` refuses a page that builds an order request of its own. What each
route does with it, and the approval of an order that waited, is in `sudarshan/books/README.md`,
"The mode an order was decided in".

An Exit half never waits for approval in Live: in Semi-Auto the server refuses it in words
("Semi-Auto is on: ..."), because an exit that waits for a tap is no exit. Exit, which closes the
whole position, goes at once in either order mode. The scalping terminal's own Close uses the same
route and says that it `may_wait`. A half that was kept all the same (the order mode was switched as
it went, or in the sandbox) is said as waiting, never as sent, and holds nothing.

## The ask a limit is made from

Every quote tick of Upstox says the best bid and ask (`broker/upstox/streaming/sudarshan_payload.py`,
`best_prices`), and a price line keeps the time they are of beside the time of its last tick
(`live/tickTime.ts`). Until v0.29.0 no tick had them: the limit was the ask of the chain, read once a
minute, plus the step, and the last price ticking made it look current.

An ask is believed by who says it (`rules.ts`, `askOf`), and the time of one source never vouches for
the other's:

- a tick's stands until the next one, while no change can have been missed: the same connection, the
  contract's later ticks brought an ask along, the feed as a whole has not paused for ten seconds, and
  the tick did not come more than ten seconds later than the quickest one of the connection (on a weak
  link ticks queue up on the way, and arrive one after another as if of now);
- the chain's is good for ten seconds after it was asked for;
- anything else says from when it is, and a press asks first. So does one from before today's open.

A strike that was picked and that the money then left is followed by itself, and its price moves like
the rest. `upstoxTicks.test.ts` runs on the ticks the adapter's own test writes; ticks typed by hand
hid all this.

## Known, and left as it is

- In the sandbox, which has no one-exit-at-a-time guard, an Exit pressed while an earlier half
  of the same position is still unfilled can leave a sandbox position the other way.
- An order is told by its likeness only within a minute of the press by this phone's clock. A
  phone whose clock runs slow widens that minute. Such an order is now named as "An order like
  it", never as this buy.
