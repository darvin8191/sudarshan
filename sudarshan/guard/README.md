# The risk guard

The kill switch (M5.13), the daily loss limit (M5.14) and the owner's limits on price, size and
bursts (M20.7), in front of every function that sends or changes an order. `SUDARSHAN_RISK_GUARD`
says where it acts: `off`, `sandbox` (Analyze mode only) or `on` (Live too). Each module's own
docstring holds its rules; this page holds what several of them share.

| file | what it does |
|---|---|
| `gate.py` | the one gate: admits an order, cuts it to its exit, or refuses it with a sentence |
| `rules.py` | whether an order adds risk or takes it off, from a position and what was already sent |
| `witness.py` | what is held behind an order, from Upstox's positions, order and trade lists |
| `killswitch.py` | turning it on (cancels, Exit all, the report) and off |
| `daily.py`, `band.py`, `size.py` | the day's loss, the price band, the order size limit |
| `batch.py` | a basket, a split or a multi-leg order, held whole |
| `store.py`, `schema.py` | `db/sudarshan_risk.db`: settings, the switch, day locks, the history |
| `words.py` | every sentence the owner reads |

## Whose numbers an order is held to

The daily loss limit, the price band and the order size are kept twice (`schema.LIVE_FIELDS`), for
the money behind each is another:

| | sandbox orders | Live orders |
|---|---|---|
| daily loss limit, price band, order size | the settings as they always were | Live's own (`live_...`), empty until the owner fills them in on Settings > Risk |
| burst brake, confirm phrase, AI access | one setting for both | the same |

An empty Live limit holds no Live order: it is never the sandbox's number, nor one SUDARSHAN
picked, and the page says "Live: not set yet". A Live switch is not saved as on while a number of
it is missing. The gate takes the set of the order's own pipe in one place (`Gate._guards`,
`RiskSettings.for_pipe`). Before a release sets the flag to `on`, the owner fills them in.

## Is it an exit? The table of cases

Under the kill switch, or on a locked day, an order goes only when it closes a position. A wrong
yes opens a position while new risk is refused. A wrong no leaves the owner with one SUDARSHAN will
not close. What the caller calls its order is never taken for an answer: only Upstox's lists are.

The positions list can be a minute behind a fill, the order list shows a fill at once, and the
trade list is asked only when those two leave a doubt it can settle. The cases below are
`tests/witness_vectors.json`, as raw rows; `tests/test_guard_second_witness.py` sends each through
the gate under the kill switch and on a locked day. "Not known" is a refusal that says what Upstox
did not show, what can be done now, and to use the Upstox app for an urgent exit.

| case | positions list | order list | trade list | an order that would close it |
|---|---|---|---|---|
| A1, A3 | shows it | adds up | not asked | goes, up to what is held |
| A2 | shows it, behind a sale | shows the sale | not asked | refused: nothing is held |
| A4 | behind a second buy | unread | shows both | goes, for both |
| A5 | shows it | unread | shows the stop that sold it | refused: nothing is held |
| A6 | shows it | unread | unread | goes: the row is Upstox's own word for it |
| A7 | shows nothing | unread | unread | not known |
| A8, A10, A11 | converted today, behind a sale of it | shows the sale | read or not | not known: the row counts less that sale |
| A9, A12, A15 | does not add up with the fills, nothing unseen closed it | read | read | goes, for what surely remains |
| A13 | shows it | an order beside it has no filled quantity | unread | not known: that order may have closed it |
| A14 | shows it | the same | shows no trade on that order | goes |
| B1 | does not list it yet | shows the buy | not asked | goes |
| B2 | does not list it | unread | shows the buy | goes |
| B3, B14 | does not list it | the buy has no filled quantity | shows it filled | goes |
| B4, B5 | does not list it | the buy has no filled quantity | unread, or behind | not known |
| B6, B7 | does not list it | shows the buy, and another order with no filled quantity | read | goes, for what that order left |
| B8 | does not list it | unread | unread | not known |
| B9, B10, B11 | does not list it | shows nothing held, or unread | shows nothing held | refused: it would open one |
| B12 | does not list it | unread | a trade with no quantity | not known |
| B13, B15 | does not list it | unread, or one order listed twice | one trade listed twice, or not asked | goes, once |
| C1, C3, C5 | lists the instrument in another product only | shows a fill in this one | asked only for an unread order list | not known: it may have been converted. What the listed product holds can go (C2), and the refusal says so |
| C4, C7 | the same | adds up to nothing in this product | not asked | refused: nothing is held |
| C6 | the same | shows a fill the order would add to | not asked | refused: it adds |
| E1 | anything | anything | not asked | a CNC sale goes: it can only sell shares held |
| E2, E3 | shares sold from holdings today | shows the sale | not asked | buying them back is refused: that is a new position, not a short's cover |
| E4 | an intraday short in shares | adds up | not asked | goes |

A positions list that cannot be read is answered from the one last read (150 seconds at most), as
the day's fills correct it, and judges nothing that stays in doubt.

### What is assumed about Upstox

Each but the third is read the way that cannot open a position. The owner's Live checks settle
them.

1. **A conversion (Intraday to Delivery, say) leaves no order behind it, and its new row may show
   late.** So a product with fills today that the positions list only in another product is never
   taken for held (C1). If Live shows a conversion in the positions at once, C1 can go.
2. **The trade list shows a fill as soon as the order list does.** It is trusted for what it shows;
   a fill it is behind on reads as no fill, except on a complete order (B5).
3. **A row that cannot be checked is right.** With the order list and the trade list both unread, a
   listed position's exit still goes (A6), as it always did: with those lists down it is the only
   way out inside SUDARSHAN. It opens a position if the listed one was closed in the last minute by
   something SUDARSHAN did not send.
4. **The trade list's time can be five and a half hours ahead** (reported on Upstox's forum in
   November 2024). A time still to come is read as one of those.

## What can still go wrong

The gate read as an attacker would read it (v0.26.0). Each is known, none is hidden from the owner:
a refusal says what to do, and what goes is what Upstox's lists allow.

An exit that can still be refused, or that SUDARSHAN cannot send:

1. A position that may have been converted, until Upstox lists it (C1); the refusal names the
   product that can be closed now.
2. A carried position Upstox's list leaves out altogether, with no trade today to show it.
3. Positions unread, and none read in the last 150 seconds. The same when Upstox's allowance of
   reads (500 a minute, 2,000 in half an hour) is used up; that is now said at once, where an exit
   waited up to half an hour for its turn. A script that keeps sending while orders are refused no
   longer uses it up: past 20 such orders in a minute they are refused on lists shared for 5 seconds.
4. An exit sent before the order list shows the entry's fill, a moment after it; and a script's
   exit in the 5 seconds of point 3. The next try goes. The owner's own tap never waits for that.
5. An exit in a basket beside an entry: the basket goes whole or not at all, and the refusal names
   the exits to send on their own. A two-leg GTT is a new position at Upstox, so it is no exit.
6. The app's own Exit and Exit all with the order list unread: they cannot be sized, and refuse
   before the gate. An opposite order for the listed quantity goes (A4 to A6).
7. A position in a product the app cannot name (margin trading, a cover order), and anything while
   the check itself is broken: from the Upstox app.

An order that can still open a position while new risk is refused:

1. A6 above: a listed position closed in the last minute outside SUDARSHAN, with both other lists
   unread.
2. Two exits that rest together (a stop and a target; a stop left standing after a market exit), or
   GTTs beside them: each was an exit when it was sent, and Upstox fires them without asking. When
   both fill, the second opens the other side.
3. An exit from the Upstox app and one from SUDARSHAN in the same second or two, before either list
   shows the first. The same during an Exit all, which judges its sends on the order list it read
   when it began (30 seconds at most).
4. Shares for delivery: a CNC sale is not judged, because Upstox itself refuses one beyond the
   shares held.
