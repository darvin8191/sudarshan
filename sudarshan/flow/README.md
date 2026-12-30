# Order flow: who bought and who sold (`sudarshan-flow`, D17)

The Order flow page shows, for NIFTY's and BANKNIFTY's near futures and for up to 8 instruments the
owner adds (a future, an option, a share of NSE or BSE), who was the aggressor:

- **Delta**: candles; under them each bar's delta (bought less sold) as a column with its sign, and
  the **cumulative delta (CVD)** of the day as a line;
- **Footprint**: the volume sold at the bid and bought at the ask, price by price, inside each bar.

It is market data only. The service holds no broker token and no API key, reads nothing of the
owner's account and has no order path. Family members never see it. It ships switched off.

```
sudarshan-feed   127.0.0.1:5581 (pictures, health) ---> sudarshan-flow (User=sudarshan)
                 127.0.0.1:5580 (claim, snapshot)  <-->   feed.py    pictures in, the claim out
openalgo.db      the master contract, read-only    --->   master.py  which contract is meant
                                                          count.py   pictures -> minutes (pure)
                                                          engine.py  the day, who is looking
                                                          store.py   /var/lib/sudarshan-flow/flow.db
OpenAlgo's bridge /sudarshan/flow/api/*  ---sealed--->    api.py     127.0.0.1:5590; GET /health
OpenAlgo /sudarshan/flow/internal/push   <--sealed---     push.py    the forming minute
  -> Socket.IO, the owner's room only -> the page
```

## 1. What a side is worked out from

Upstox does not send trades. It sends pictures of an instrument, several a second, each with the last
price, the time it traded, the best bid and ask, and the day's volume so far (`vtt`). The page says so
in one line. So:

- the **volume** of a picture is the rise of the day's volume since the picture before it, and its
  **price** is the picture's last price;
- its **side** is told by the quotes of the picture *before* it: at or above that ask it was bought,
  at or below that bid it was sold;
- between the two, or when there is no quote to go by (one side empty, a crossed or locked quote), the
  last price tells: higher than the one before, bought; lower, sold; the same, the side of the last
  volume judged;
- several trades between two pictures go to one side together. That is the limit of the source.

## 2. What is never given to a side

Every contract or share of the day's volume is in exactly one place, and a test adds them up
(`before + bars + gaps + after = the day's volume`):

| place | what is in it | on the page |
|---|---|---|
| `before` | what had traded when counting began: at 09:15 the opening auction and the first moment, or the whole morning when order flow was switched on at 11:00. The first picture only sets the start | "Counted since 09:15:00", with the volume before it |
| a bar, `buy` and `sell` | judged volume, by price row | the delta, the CVD, the cells |
| a bar, `unjudged` | traded in that minute, side not known | "not judged" |
| a gap | traded while the service was down or the feed was cut off from Upstox: from the last picture before to the first after. It is in no bar | "Not seen 10:02 to 10:06", with the volume |
| `after` | told after the session's end: the closing auction, the post-close session | not in the day's delta |

- **A silence** of more than 5 seconds between two pictures: only a rise that is exactly the last
  trade's own quantity (`ltq`) is judged, because that is one single trade; several may have met other
  quotes than the ones last seen. So a contract that trades once a minute is judged, and a stalled
  feed is not.
- **A restart** goes on from the last write (each closed minute, and the stop). What traded since is
  a gap, unless the feed's newest picture is the very one that was taken last: then nothing came.
- **The feed's Upstox socket** dropping, coming back, or the feed restarting (its health says each at
  once) makes the next rise a gap. No quote and no side from before a gap judges anything after it.
- **A day volume lower than before** is passed over (a picture out of order must not count twice). When
  it stays lower for 10 seconds the count starts again from it.
- **Yesterday's volume** can linger beside the day's first trade; it is not taken for today's.
- **A minute** is that of the last trade (`ltt`), not of the picture. It closes with the first trade of
  a later minute, or 3 seconds after its end; what is told later goes to the minute it is told in.

A bar's open, high and low also take Upstox's own one-minute candle when the picture carries it for
that minute: it saw the prices between two pictures.

`tests/vectors/pictures.json` has each case worked out by hand.

## 3. Rows

A row is the instrument's tick times a round step (1, 2, 5, 10 ...), the one nearest to 0.02% of the
price for a future or a share and 0.3% for an option: 5 points on NIFTY's future, 10 on BANKNIFTY's,
50 paise on an option at 150. It comes from the day's first judged price and stays for that day. Row
`n` holds the prices from `n` rows up to, not including, `n + 1` rows, so rows join into wider ones
exactly. Wider rows and bars of 3, 5 and 15 minutes are sums the page makes.

## 4. The instruments and the days

- **The near future** is the one that expires first, on or after today, so it rolls on the first
  trading day after an expiry. Each kept day names the contract it was.
- **The list** is saved whole, with a version: a screen that read an older one is refused. An index is
  refused with a sentence (it is not traded), and so is anything that is not of NSE or BSE.
- **Sessions** are the ring's (`alerts/market/sessions.py`): to 15:45 for futures and options, 15:30
  for shares and for an index contract on its expiry day; a listed special session has its own hours.
- **Kept**: today and the 10 trading days before it. An instrument taken out of the list keeps its days
  until they are over their time, and goes on, with a gap, when it comes back.

## 5. The service

- **Switch** `SUDARSHAN_ORDER_FLOW` in OpenAlgo's `.env` (the release ships it `off`; off in code; the
  Features page turns it on and restarts this service). Off, the service runs, claims nothing at the
  feed, opens no record and answers every op `{"enabled": false, "message": ...}`.
- **Port** 127.0.0.1:5590, one HTTP listener: `GET /health` and `POST /v1/<op>`. A taken port is said in
  words and tried again every minute.
- **Claim** at the feed: at most 10 keys in `full`, as `sudarshan-flow` (quota 10), with its own key.
- **Store** `flow.db` in `/var/lib/sudarshan-flow` (folder 750, file 640), in every nightly backup and
  every deploy's by the ring's rule; migrations at start; `python -m sudarshan.flow.migrate --status`.
  One row an instrument and minute, its price rows packed. About 0.9 MB a day at ten instruments
  (measured on invented prices), so about 10 MB when all its days are kept.
- **`GET /health`** (open on loopback): states and counts, never an instrument, a price or a volume:
  `service`, `release`, `version`, `state`, `flow` (`on`, `off`), `instruments`, `states`, `feed`,
  `claim_refused`, `last_picture_ms`, `gaps_today`, `days_kept`, `screens`, `pushed`.

## 6. The sealed local API and the bridge

Each `POST /v1/<op>` body is one Fernet token (`sudarshan.autologin.handoff.seal`), valid 60 s, once:
`{"op", "nonce", "principal": "owner", "args"}` under `sudarshan/flow/api/v1`, at most 16 KiB. OpenAlgo's
bridge (`blueprints/sudarshan_flow.py`) checks the session (401), the owner himself (403 for anybody
else, reading included), CSRF on the writes and a limiter, and seals one op.

| route under `/sudarshan/flow/api` | op | what it answers |
|---|---|---|
| `GET /instruments` | `instruments_get` | the list in the page's order, each with its state now, and the list's version |
| `PUT /instruments` | `instruments_set` | `{version, items: [{symbol, exchange}]}`: the whole list anew |
| `GET /bars?id=&day=&after=` | `bars` | a day: every minute since the open, the day's figures, the gaps, the days kept. Without `day`: today from its open on, else the last day kept. `after`: only the minutes after that one |
| `POST /watch` | `watch` | `{screen, id}`: an open page holds the instrument for 30 s; `id` null lets go |

A minute is `[start in epoch seconds, open, high, low, close, not judged, [[row, sold, bought], ...]]`,
prices in rupees, `row` the row's number. Codes and sentences: `contract.py`.

**The push** (`sudarshan/flow/push/v1`, principal `sudarshan-flow`, at most 128 KiB): while a page holds an
instrument, the forming minute at most twice a second, and each closed one once. Each push names the
last closed minute before its own (`prev`); a page that has another one reads what it lacks. OpenAlgo
emits `sudarshan_flow_update` to the room `sudarshan:flow:owner` only, joined with the owner's session.

## 7. The page

`/order-flow` (`frontend/src/sudarshan/pages/OrderFlow.tsx`, parts in `frontend/src/sudarshan/flow/`), in
the menu under Analyse and from the phone chart's settings; the owner's sessions only.

- **The address** is its state: `?i=<id>&view=delta|footprint&m=1|3|5|15&day=YYYY-MM-DD`; the last
  instrument, view, timeframe and width of rows are kept on the phone, never the day. `?symbol=&exchange=`
  (the chart's link) opens that instrument, or offers to add it; a link by itself adds nothing.
- **Reading**: the day once, then the pushes (`day.ts`). A push whose `prev` is later than the last
  closed minute the page holds shows a hole: what is after that minute is read. The same after a lost
  connection and when the phone wakes. Nothing is asked for on a timer but the hold (every 12 s, and only
  while the session is on and the page is in sight).
- **Drawing** (`flowChart.ts`): the chart library's candles, columns and line for Delta, its own footprint
  tier for Footprint, loaded when that view is first opened. The page adds what tells a cell without its
  colour: a frame around the row of most volume and a triangle at each imbalance (one side at least 3
  times the other, one row apart, and no smaller than an average cell).
- **Sums**: bars of 3, 5 and 15 minutes and wider rows (`bars.ts`), held by `tests/vectors/sums.json`,
  worked out by hand and tied to the service's own minutes. Rows are joined until the figures of the bars
  in sight can be read, unless the owner picked a width.
- **Real-time** is said only in the room and while the newest price is under 10 s old, by the server's
  clock (the phone's may be minutes off).

## 8. Files

| what | where |
|---|---|
| the names, limits, ops and words | `contract.py`; the page's copy `frontend/src/sudarshan/flow/contract.json` (`python -m sudarshan.flow.gencontract`) |
| unit, port, backup | `sudarshan/ops/systemd/sudarshan-flow.service`; 5590; `/var/lib/sudarshan-flow/flow.db` |
| tests | `sudarshan/flow/tests/`; the bridge `sudarshan/tests/test_flow_bridge.py`, `test_flow_push_route.py`; the page's answers, recorded from both, `test_flow_page_answers.py` (after a change on purpose: `SUDARSHAN_WRITE_ANSWERS=1`); the page `frontend/src/sudarshan/flow/*.test.ts`, `pages/OrderFlow.test.tsx`, `frontend/e2e/sd-order-flow.spec.ts`; `sudarshan/ops/tests/test_deploy_flow_ops.py` |
