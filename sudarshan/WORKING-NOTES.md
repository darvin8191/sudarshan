# Working notes: what whoever changes this code should know

Things that were learned the hard way while SUDARSHAN was built, kept here so that nobody learns them
twice. They are notes, not rules: the binding rules are in `.claude/rules/sudarshan.md`, how each part
works is in its own README. Each line names the file that holds the thing it speaks of.

## Orders: sending, changing, ending

- A broker function that answers for an order (place, modify, cancel) passes on the `not_confirmed` mark of
  `get_api_response`. Test each one with a timeout and with a 5xx of the broker: the answer is a 5xx with a
  sentence ("not confirmed"), never a 4xx with the exception's text, and nothing is sent again by itself.
- A change of a working order is sent only through `books/modifyHold.ts` `sendModifyHeld`; a screen that
  shows an order book calls `noteModifyBook` on each read, once the book was read in the current mode. A
  screen that offers Modify for an order it does not list opens `books/cards/ModifySheet.tsx`, never a form
  of its own.
- A stop or a target placed from a position holds its button as sent (`books/sent.ts`) until an order book
  shows the order the answer named, else 15 s after an answer and 150 s after a tap that got none. The page
  reads the order book at once after its own Place.
- Every post that changes or ends an order passes `SEND_TIMEOUT_MS`: the 150 s hold relies on the request
  ending. A read that a send schedules for later (`books/orderSends.ts`) takes the asking screen's
  `AbortSignal` when the screen can go first.
- Every order, cancel or change from an app page is built with `named()` inside `inThisMode()`
  (`namedMode.test.tsx` fails otherwise); an order may carry `expected_mode`, and the server refuses with 412
  on the read that picks its pipe. A close that may wait for approval is sent inside `kept.a_close(mode)`.
  The order mode changes only through `order_router_service`.
- Cancel all marks each row by its own answer (`books/sendOutcome.cancelAllEach`): cancelled, refused, not
  confirmed or left working. A row the answer does not name keeps its state.
- A GTT is in no order book: whatever closes a position by itself reads `own_gtts` first. New order screens
  go into `leftover_books.OWN_SCREENS`. Missing rows of the positions book are read by `fills.row_overdue`.
- A refusal that sent nothing answers 4xx.
- An order with a trigger price is a stop, whatever kind it is listed as: the broker lists one that has
  triggered as a plain limit order (`broker/upstox/mapping/order_data.py` `price_type`).
- A filter on an order's status reads its owner's own set, never a copy:
  `sandbox/order_manager._PENDING_STATUSES` ("trigger pending", with a space) for the sandbox,
  `broker/upstox/mapping/order_data._OPEN_STATUSES` for Upstox. The wide Order Book decides "working" with the
  cards' `orderState(...).working`; a new status word gets an entry in `cards/format.ts` and `statusConfig`.
- What is held is passed through `held_for_rule` / `heldForRule` before the cover rule is asked: a cash CNC
  quantity below zero is a sale from holdings, 0 held.
- An order on something already held uses its product. The rule lives in `ticket/held.ts`: a screen that
  opens the ticket for one contract provides the positions through `HeldContext`; a screen with no sheet
  before its ticket decides with `heldTicket` as the ticket opens. A held product is never set at a call site.
- An order-path switch that no release writes yet is "not written, which means off"; a release turns it on by
  listing it in `ops/deploy/openalgo-env.conf`. A switch the owner may turn off gets no old value there.
- A price the feed kept is a price of then. A decision is made only on a tick marked `current`
  (`feed/service.py` `snapshot`), or on one received after the thing it decides about was set.

## Questions and words

- A question before a destructive action says what it leaves behind, from the books as read
  (`books/cards/stays.ts`), and with the books unread it says nothing of orders. A change to the server's
  Exit all rule changes `exitAllWords` in the same commit. A question that turns an action off decides on a
  book read as it opens (`cards/PositionActions.tsx` `useAskedCover`), never on a page's kept one.
- One result, one toast: two senders that say the same thing (a page's answer and the server's event) write
  it with the same function, one sonner id and the same options: `EXIT_ALL_TOAST`, `CANCEL_ALL_TOAST`,
  `protectToastId`, `gttToastId`, `refusalToastId`, `sandboxToastId`.
- An order is named as a trader would say it: the side, the quantity, the contract as the ticket's title has
  it (`contractInWords`), the price. The order id never comes first. A MARKET or SL-M order shows no price of
  its own; a fill's average is labelled "Avg".
- An empty book says that it is empty. Its filter's words appear only when a filter hid a row.
- The sandbox's messages are sentences (`books/sandbox_words.py`); an exception's words stay in the log.
- "Yesterday" is said only of the calendar day before; otherwise the day is named, or "the last session".
- A line on Telegram that says what a fill left is said only when the books show exactly the fills told that
  day, never while a contract is long in one product and short in another, and it never holds the fill's own
  line back.
- "Server watch" keeps stops; "server check" is about health.

## Prices, charts, the option chain

- An index has no day count: never hand its volume or last quantity to the candle builder. After its cash
  close its values are its closing value ("Closing value · HH:MM"), never "Real-time".
- A previous close of 0, or equal to the level shown, measures no change; a screen keeps the last usable one
  (`dashboard/live.ts` `usableClose`).
- A strip or screen of options follows the options' own exchange hours, never an index chart's status.
- `feedLine` is given `connected` whenever a screen knows its socket: "Connecting" lasts 10 s, after that the
  line says that it is not connected, with the time of its figures.
- A chart opened after a close ends that session's last candle at its closing value until the next pre-open.
  A price inside a closing window is that day's closing value, whatever trade was noted at it.
- The charts' pre-open follows the server's `CASH_DAY` and `PRE_OPEN_MIN`; a change there changes
  `lib/trading/liveStatus.ts` too.
- A screen asks for 30 levels with `depth: 30` and for 5 when its sheet closes. The proxy holds the one key at
  the most any screen asks for.
- `/trading`: a ticket that opens in another product than its pane's switch says so in one line; the dock
  trusts only a book read since it mounted, in the mode now on; on a screen with no hover nothing is shown
  only under a hovering pointer.
- On a phone-width screen `/optionchain` opens `/options`; `?wide=1` asks for the wide table.
- MCX and currency are deliberately not in `sessions.SEGMENTS` (`alerts/market`): an alert's own `grid`,
  `per` and `Days.session_on` say its hours and its price steps.

## The sandbox

- It ends every working order when its session closes (`books/sandbox_day.py`), always through
  `OrderManager.cancel_order(reason=...)`. Anything else that ends one on a clock goes through it too.
- Its margin reconciliation counts positions, active GTTs and working orders
  (`fund_manager._held_by_working_orders`).
- A hook of ours inside a larger upstream step is guarded on its own (`logger.exception`), so a failure in it
  never skips the step around it. When an edit adds a parameter to an upstream function, look in its body for
  a local of the same name.

## Journal, reports, notices

- The journal's day figure (`journal/core/daywatch.py`) is from the journal's own live trades, before charges;
  it is never the broker's figure, and a screen that shows both says which is which. A level on it is judged
  only when every open trade is priced within 60 s while its exchange trades.
- A job that corrects a day decides from the figures, by working them out again inside its write, sends the
  report again only when a figure changed, says so in the report, and never sends one correction twice.
- Every line of a notice spool (`ops/events.py`) is on the disk before `record` returns True, and a writer
  that claims something in a database writes its line inside the claim's transaction. No service calls it on
  its event loop. A reader counts whole lines only. An id carries the row's created time: a database put back
  by a rollback uses row ids again.
- A failure of a service's own code is logged at ERROR with its traceback, at most once in 10 minutes with
  the count of tries since.
- At a stop, a producer that can still queue is closed first, then the lanes flush, and what is left is
  counted last. Disk work whose loss matters goes to the executor through `asyncio.shield`.
- A plain cancel of an asyncio job can be lost: end jobs with `sudarshan.tasks.cancel_and_wait`.

## Alerts

- An alert on a position never judges between a fill and the read that shows it, and never mixes Live and
  Analyze. A figure made of many instruments is judged only when each has a fresh frame.
- An alert that cannot be judged is never only on its card: the head line counts it at once, and Telegram
  says it once per cause a day.
- Nothing `sudarshan-alerts` imports may load pandas (its limit is 256 MB).

## The family view

- A family screen reads only through the viewer's own routes; new addresses go into
  `family/tests/route_classes.py`.
- Its account passes through folders closed to others by an access-list entry that the set-up gives it. Python
  finds no code in a folder it cannot list, so the app's own folder needs r-x, not --x.

## Phone screens

- 384 x 636 is the owner's phone with Chrome's bars. On a sheet, Enter or Go never sends an order: the send
  button is `type="button"` and the form spreads `ticket/keypadDone`.
- A bar that sticks inside a page sticks below the app's header (`layout/headerHeight.ts`).
- Nothing that renders with every frame of ticks names every row; a question's words are worked out inside
  the question (`renderCost.test.tsx`).
- A read that is on only while a sheet is open forgets its rows when it is switched off. A page that needs
  another component's query only to decide something reads it from the cache.
- A form that folds its less-used fields opens the fold for an edit, and when a refusal names a folded field.
- Colours come only through `--buy`, `--sell`, `--profit` and `--loss`; titles from `PageStrip` and `navPlace`.

## Tests

- Run a test in a network namespace of its own (`unshare -n`, loopback up), with
  `GIT_CONFIG_GLOBAL=/dev/null`.
- A test must be seen to fail without the change it is for. It must not depend on today's date or hour, nor
  on a sleep; a helper that waits keeps its longest wait within half the per-test limit.
- The release build runs every service's tests in one process without eventlet or gunicorn: a test that
  needs them uses `importorskip`. A file under `sudarshan/*/tests/` never imports eventlet.
- A test that loads `broker.upstox.api` takes in `fresh_pacer`. A bridge's test app closes every session
  `app.py` closes and imports `restx_api` at the top of the file.
- A test that types a one-time code reads it right before the request, and waits out a window with less than
  2 s left. One that waits for the nth read of a book counts from the reads before its own step.
- A test that waits on what a fake server received holds the answer before it reads the sender's own counts.
- A phone spec measures a sheet after its opening animation, turns motion off, taps with a finger, and asks
  what a finger meets over a word (`elementFromPoint`), not whether boxes cross. A page that adds a read on
  open adds its fixture to every spec that opens the page.
- A `beforeEach` in vitest must not return a mock. `biome check --write` is given file names, never a folder.
- Two runs of one workflow on one branch cancel each other.
- After `fold_status.py --write` during a merge, `git add sudarshan/STATUS.md` before the merge commit.

## Installing and running

- A new service takes the next free port (5591 now) and a row in the table of `sudarshan/README.md`; a service
  never opens a second listener.
- A Python package that must leave the server is named, with its reason, in `ops/deploy/packages-out.conf`.
  A new line works from the install after the release that brings it, because the deploy tool is one install
  behind.
- A new service's folder goes into `InaccessiblePaths` of `sudarshan-push.service`. A new kind of automatic
  sign-in goes into `_ISSUING_LOGINS`. A reader of the price feed sends its client key.
- Work started on a thread outside a request runs inside `utils.db_sessions.session_cleanup()`.
- `npm ci` runs with `OPENUI_TELEMETRY_DISABLED=1`, and the update check stays off.
- What is set up on the server by hand is tried first on a copy that has the server's own accounts, folders and
  rights: a test folder is always more open than the server.
