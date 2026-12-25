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
| A smart order that reduces or crosses, or an Automation add | `order_api._held_products` | current position = the fills' net | 424 with `row_missing` ("this order was not sent") |
| A smart order that only adds (no mark) | `order_api.get_open_position` | 0, from the rows alone | unchanged: it never read the fills |
| Scalping and strategy closes | `surface_exits.upstox_book` | held = the fills' net | not sized: nothing sent, `exit_guard.exit_not_sized` |
| The Automation desk's position read | `automation/desk.py` | the fills' net | not known (`None`) |
| The risk gate's rows | `guard/gate.py` `_corrected` | a made-up row of the fills' net size | a made-up row with no size |
| The gate's witness | `guard/witness.py` `first_look`, `second_look` | position = the fills' net, so a BUY read as an exit | `NOT_SIZED`: refused under the kill switch or a locked day, "use the Upstox app" |
| The alerts desk | `alerts/leftover.py` `judge` | flat or short, said on Telegram | not checked: no "Order left working", no Position line |
| The phone's leftover and cover cards | `frontend/.../books/coverBooks.ts` (`rowOverdue.ts`) | flat or short, shown on the card | not checked |
| The sandbox | its own positions table | flat (true: the table is the whole book, carried quantities included) | unchanged |

`exit_guard.unlisted_in_another_product` is the neighbouring case and is unchanged: a product
with fills and no row, of a contract the positions list in another product, may be a conversion
and is named, never sent. The leftover cancel (`leftover_rule.judge`, the legs lane) answers
unchecked unless the positions list the contract in the closing order's product.

Vectors: `tests/fill_vectors.json` (raw Upstox rows, cases marked `row: overdue`),
`tests/vectors/row_overdue.json` (shared with the phone), `guard/tests/witness_vectors.json`
(B11). Through the real Exit all: `tests/test_books_row_missing.py`.
