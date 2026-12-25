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
can disagree with it (`sudarshan/books/expected_mode.py`, which lists the three places). A request
without the field goes exactly as before: outside platforms never send it.

The refusal answers 412, not 409: the phone reads a 409 on an exit as "an earlier exit is still
being placed" and would hold the row. Its body carries `mode_changed` and `platform_mode`.

### Tickets that could take it later (not changed now)

Each already knows the mode on its screen, and each can meet the same switch:

- the order ticket (`PlaceOrderDialog`, `sudarshan/ticket`): `/api/v1/placeorder`, the field is
  accepted there today; only the request needs it.
- the Positions page's Exit and the watchlist's and chart's exits (`books/orderSends.ts`,
  `closePositionSend` already takes the mode as its third argument).
- Exit all (`/close_all_positions`), Cancel and Cancel all, Modify: the route needs
  `@expected_mode.from_request` and the check where its service reads the toggle
  (`services/close_position_service.py`, `cancel_order_service.py`, `cancel_all_order_service.py`,
  `modify_order_service.py`).
- the scalping terminal's own Buy, Close and Close all (`/scalping/api/order`, `close_leg`,
  `close_all`): `close_leg` is ready; without the field its claim (taken for the mode read first)
  and its pipe (read again in the order's service) can still disagree across a switch.
- smart, basket, split and options orders from the app's own pages: the check is in
  `split_order_service` already; the others need it beside their own read.

An order held for approval (Semi-Auto) is queued without the field: approving it is a new
decision, made in the Action Center, in the mode of that moment. A buy waits there and the screen
says so. An Exit half in Live is not queued: the server refuses it in words ("Semi-Auto is on:
..."), because an exit that waits for a tap is no exit and one approved later would go at the
size of the moment it was pressed; Exit, which closes the whole position, goes at once in either
order mode. A half that was queued all the same (the mode was switched as it went, or in the
sandbox) is said as waiting, never as sent, and holds nothing.

## Known, and left as it is

- A strike that is also held, followed again after it left the ladder, can show the ask it had
  when it left until its next quote tick: the held list keeps its last price flowing, and the
  feed's cache marks the whole line as ticked. A limit buy then goes at that ask plus the step
  (it fills at the market's ask if that is lower, and waits if it is higher). The cure is in the
  feed manager (when the ask itself last came), an upstream file.
- In the sandbox, which has no one-exit-at-a-time guard, an Exit pressed while an earlier half
  of the same position is still unfilled can leave a sandbox position the other way.
- An order is told by its likeness only within a minute of the press by this phone's clock. A
  phone whose clock runs slow widens that minute. Such an order is now named as "An order like
  it", never as this buy.
