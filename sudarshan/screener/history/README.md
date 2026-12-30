# The days before today (M9.1 D4, M9.20 D4, M9.11 D6)

Daily candles of the indices, every F&O stock and the shares your screens look at, and their
15-minute candles of the last 90 sessions, read through the price feed's request governor, kept in
`screener.db`, and put in front of today's candle when a screen is judged. With them come weekly candles, the levels of last week, last month and the last
52 weeks, averages over days, how entries moved after 1, 2, 3 and 5 sessions with NIFTY 50 beside
them, and the option chains of NIFTY and BANKNIFTY kept once a day.

## The switch

There is none of its own: it works while the feed's request governor is on
(`SUDARSHAN_FEED_REST`, `sudarshan/feed/README.md`, off as shipped) and the screener is on. The
screener asks the feed's `/health` once a minute which it is. While it is off:

- nothing is asked for, stored or shown, and the days already stored stay for the day it is on;
- a condition that needs an earlier day says "Not checked: needs past days, which are switched
  off: 200 day candles, and today gives 1"; everything else is judged as before;
- the presets that read past days say so, and the After entry tab shows the day's own horizons.

A feed that does not answer changes nothing: the last state known is used, after a restart too
(`meta.past_days`).

## What is read, and when

| when (IST) | what |
|---|---|
| evening, from 5 minutes after the governor takes history requests again (16:10; 16:05 before 7 Dec 2026) to 23:00 | first the day's option chains, then every instrument's days up to today, then the 15-minute candles |
| morning, 06:30 to 08:30 | what is still missing up to the session before |
| a day the exchange is closed, 06:30 to 23:00 | the same |

Special sessions are read after their own hours. Every request goes to `127.0.0.1:5580/upstox/...`
as `sudarshan-screener`, priority `bulk`, with the screener's own key; never to Upstox itself.

- **Who**: NIFTY 50, NIFTY BANK, FINNIFTY, MIDCPNIFTY and India VIX, every F&O stock, the shares of
  the active screens' other universes, those a screen's entry was made on in the last sessions, and
  last the shares of a NIFTY 100, 200 or 500 an active screen checks after the close; at most 640. No
  futures and no options. One nobody asks for any more keeps its days 130 days (at
  most 400 of those), so a paused NIFTY 500 screen finds its shares' days again.
  The list comes from OpenAlgo's master contract. While that is being downloaded, after a
  download that did not end in `success`, and while it lists none of the indices (the table
  emptied and not filled again), the list held stays as it is and nobody's days are removed; it
  is looked at again ten minutes later.
- **NIFTY 50 first.** While Upstox has not published the session for it, nobody else is asked: it is
  asked again after 2 hours in the evening, 20 minutes in the morning. In trouble of its own (Upstox
  refuses it, does not answer for it, or answers with something cut or unreadable) it is stepped
  over, for the daily and the 15-minute candles alike: the next instrument without trouble leads.
- **One at a time**, 0.6 s apart: about 100 a minute of the 150 the governor gives the screener, and
  at most 500 in any half hour of its 600. The daily pass is 220 requests and about 3 minutes.
- **Each request asks for the whole range** (930 days back) and its answer takes the place of what is
  held, in one transaction with the instrument's state. Days of two readings never stand side by
  side, and a restart goes on with the next instrument.

What an answer means is `settle.py`; the states are in `day_read` and counted in `/health`:

| state | meaning, and when it is asked again |
|---|---|
| ready | complete up to the session asked for |
| waiting | Upstox had not published that session for it: after 2 hours, or 20 minutes in the morning. A share without derivatives that lacks it in the morning did not trade that day. A special session an F&O share has no candle of: below |
| failed | no answer, one cut off, or a part of the history: after 5, 15, then 60 minutes. A part never takes the place of the whole; the same part a fourth time, half a day later, is all there is. An answer of 620 sessions is whole wherever it begins: after two weeks without a read (the governor off, the server down) the newest 620 begin later than the 620 held, and are taken at once |
| none | Upstox does not know it, or has no candle of it: after half a day |

**Late, or no candle at all.** An answer without the session asked for can mean either, and the
two are told apart by the hour and by the kind of session:

- In the evening it is always late: Upstox may simply not have published yet. It is asked for
  again after 2 hours, on any session, for any instrument.
- From the next morning on Upstox had the whole night. A share without derivatives then did not
  trade that day. An index or an F&O share trades in every ordinary session, so on one of those it
  is still late: it is asked again every 20 minutes to 08:30, and reads "its past days end on ..."
  until the candle comes.
- A special session (a weekend or a holiday the extra-days file opens for its own window) is the
  one case where Upstox may give a day candle for the index and none for a share. So from the
  next morning or closed day on, once NIFTY 50's own days hold that session, an F&O share or
  another index without it is complete: its days end at the session before, and Monday's screens
  are judged. While NIFTY 50 itself lacks the session, everybody goes on waiting.

Four instruments in a row without an answer rest the whole pass for 10 minutes. So does each answer
that says the way there is closed: the governor switched off, its market hours, its share in use,
a refused token (10 minutes), the feed restarting (1 minute), the screener's key not taken (30
minutes, an ERROR in the journal).

## The 15-minute candles

A line on 15-minute candles used to warm up for hours each morning: EMA 50 needs 150 of them, and a
day gives 25. So once the daily candles are in, the same pass reads the 15-minute candles of the last
90 sessions (`m15.py`, `m15_reader.py`), and a run puts them in front of today's. Candles of 30, 60,
120 and 240 minutes are made of them. 90 sessions, because an EMA of 200 candles is ready after 600,
which is 86 sessions of 60-minute candles.

- **Who**: everybody the daily candles are kept for, but India VIX and the last two groups above, of
  which only days are read (`Want.days_only`). No futures and no options: a line on those starts
  afresh each morning.
- **How**: Upstox gives a month of them a request, so 28 days are asked for at a time, the latest
  month of everybody before the month before it. The first evening is 5 requests an instrument, about
  1,300 for 260 instruments and an hour and a half at 500 in half an hour (it goes on in the morning, or
  the next evening, where it stopped). Every evening after it is one request each, for one session.
- **On today's footing**: a session's candles are used only while two of its high, low and close are
  its day candle's (within 2%), and the day candles are kept on today's footing by the rules below. A
  split or a bonus moves the day candles that evening, so the candles from before it stop agreeing, are
  not used, and are read again whole. On the day itself nothing from before it is used at all.
- **Whole**: an index and an F&O share must have every quarter hour of a session but the last, or
  those the leading index has of it: in the others the exchange stood still. (An index with the same
  hole in its middle at its fourth try is taken as it is, so a halt costs nobody the sessions before
  it.) Another share may not trade for an hour: it has a hole when quarter hours are missing and the
  others hold under 80% of the day's volume; not compared up to a split whose volumes count the old
  shares, nor when most sessions of an answer look so. A
  session that is not there, not whole or on another footing is asked for again after 5 and 15 minutes
  and half a day; after the fourth answer without it the ones before it are left for a week and only
  the ones after it are used. The latest session is late while Upstox has none of it (asked again
  after 2 hours, NIFTY 50 first); there but not whole it is asked again like the others, and given up
  only once there is a later one. A special session Upstox has no candles of is no hole.
- **Volumes**: when Upstox adjusted the prices for a split and not the volumes, the volumes from before
  it are not read; the prices are.
- **The closing auction**: a candle that starts at the close belongs to the day's last one, as today's
  own bars have it. Whether Upstox writes the auction's price so is to be seen ("What the first live
  reads must show" below).
- **A day not watched from its open**: when a stretch of today that nobody watched holds a whole
  candle of a size (a share first followed at 11:00, a screen resumed during the day, the prices
  paused for an hour), the earlier days are not put in front of that size today
  (`live.unseen_candle`). A cross of 10:45 would otherwise be told at 12:30 as a new one. A line
  that today's own candles can carry warms up from the first one seen; another says "the screener has
  no prices of it from 09:15 to 11:00 today, so this line cannot go on from the candles of earlier
  days; it does again from tomorrow's first candle". A stretch inside one candle leaves that candle
  there, marked, and it is not judged, as before.

What is said while they are not there: where a condition is built, under the candle chips (the
service's `past.words`); on a run, "Not checked: its 15-minute candles of earlier days are not read
yet; they are read after the close and before 08:30", or that they end on a day, or that past days are
switched off; on a dashboard card, how many candles are read so far. A line that today's own candles
can carry (an average of 10 candles at 12:00) is judged on those when the earlier ones cannot be used.

What it costs, measured on made-up data of the real size (300 instruments, 90 sessions of 25
candles): 18 MB of memory (60 KB an instrument, beside 13 MB for the days), 11 MB in `screener.db`, 0.7 s to
load at a start, one instrument at a time; 2 ms to read and keep an answer of 37 KB; a run of the
15-minute EMA cross over 215 shares takes 0.16 s and the Supertrend turn 0.36 s (0.17 s for a
10-candle average on today's candles alone), never more than 16 ms at a time before the prices have
their turn. The server's own processor is slower than the one this was measured on: expect about twice
the time.

## A split, a bonus or rights

A share that splits opens at a fraction of yesterday's close, and every average over earlier days
is then false. A day before today is used only while it is known to be on today's footing
(`basis.py`); when it is not, the instrument reads "Not checked" with the reason.

1. **On the day**: the exchange's own previous close (the feed's, adjusted from the first frame) is
   held against the last stored close, and the day's open against it. More than 2% apart, or an open
   under 72% or over 140% of it, and no earlier day is used today. So it is when the portfolio's
   corporate actions list a split, a bonus or rights for today, unless both agree with the stored
   close.
2. **That evening**: the new answer must agree with the previous close seen that day; until one does,
   only the days from the ex-date on are used. Unless the answer's own days run on across that
   day, its open within 2% of the close before it: then the exchange's previous close and
   Upstox's close of one day only differed (an official close against a last trade, in a thin
   share), no split or bonus moved the price (the smallest bonus moves it 4.8%), and every day
   is used again from the next morning.
3. **In any answer**: a jump that size between one session's close and the next one's open, a hole of
   more than 14 days, or three of the index's sessions missing in a row for an F&O stock: only the
   days after it are used.
4. **Volumes**: when an answer's prices were adjusted and its volumes were not, the volumes before
   the ex-date are not read; the prices are.

Why the two closes differ is not known on the day, so the page names no cause: "Not checked:
today's previous close and the stored close do not match; earlier days are used again once they
agree". An open under 72% or over 140% of the stored close reads "today's open is far from the last
stored close", and a listed action "a split, a bonus or rights is listed for it today". Each ends
with the day. One case stays until Upstox's history agrees: the closes differed and the share
also opened more than 2% from its close that day, which a small bonus not yet adjusted looks like
too. Its days from that day on are used; the earlier ones are not.

What it cannot see: a bonus smaller than about one for three (the price falls less than 28%) in a
share no screen followed on that day and the portfolio does not read, if Upstox does not adjust its
history for it. Upstox's documents do not say whether it does, so nothing here relies on it.
Such a share is judged, on mixed prices, and no "Not checked" line names it; so the page says it
where a condition is built, under the candle chips while Day or Week is picked
(`PAST_DAYS_NOTE` in `frontend/src/sudarshan/screener/operandForm.ts`).

## What a screen can say with it

Day and week candles for every field and indicator (up to 620 sessions, about 123 weeks; an EMA of
200 days is ready after 600), and:

| condition | definition |
|---|---|
| Yesterday's high, low, close | the last session's candle; "no candle" when the share did not trade in it |
| Last week's, last month's high, low, close | the last Monday to Sunday week and the last calendar month before today's that traded; known only when an earlier day is held too, so its first session is |
| 52-week high, low | the 364 days before today, widened by today; not known for a share with less |
| Average turnover | close times volume, averaged over the candles, in rupees (no delivery figure) |
| Opening gap % | today's open against the exchange's previous close |

A week candle is "forming" until the week's last session is over. A run never reads a day after its
own. The days are held in memory (about 45 KB an instrument, 13 MB for 300 of them, 28 MB at the
limit of 640) and joined
with today's candle there: a slice of 25 shares with six lines each takes 15 to 25 ms of the loop
(`test_screener_past_conditions.py` holds it under 50).

The daily RSI and EMA are held to the market alerts' own cases. The two services seed an EMA
differently (the alerts with a simple average, the screener's library with the first close), so
they differ for the first candles; a screen reads an EMA only after three lengths, where they
agree to the paisa in those cases.

## After an entry

`after.py`: after 1, 2, 3 and 5 sessions, the close of that session. The sessions are the ones NIFTY
50 traded in, so a holiday is none; a day not closed or not read yet is still to come. An entry whose
price no longer agrees with its own day (a split since) is not measured, nor is a future or an
option. Each run notes NIFTY 50's level with its entries (`entry.bench`; the index is followed for
it, one key outside the screens' limit), and every horizon shows the index over the same span. An
entry made before that has no index beside its horizons; a screen that checks after the close is
measured from that day's closes.

What the horizons leave out is said on the tab itself, under "In the sessions after"
(`forward.WORDS`, the answer's `words.notes`):

- for a screen that checks after the close: "its entries are measured from that day's closing
  price, which could no longer be bought by then" (the first price to be had is the next open);
- for every screen: a share that did not trade on a day is taken at its last close before it,
  and dividends are not added back. The same holds for a share that stops trading under its
  code: a split or a merger that gives it a new ISIN ends the old instrument's days, so the
  horizons after it repeat its last close and show no move. Nothing here follows a share from
  one code to the next.

## The day's option chains

`chain.py`: for NIFTY and BANKNIFTY the next two expiries after today and the last of the nearest
month, at 16:10 on trading days, before the daily candles. The governor refuses history requests
until 16:05, so not at 15:55. Each chain is one `chain_day` row: the spot, the open interest of each
side, PCR and max pain over the whole chain (the day's closing record has them near the money), and
every strike packed (`chain.unpack`). At most 400 strikes and 250 sessions, under 5 MB. A chain that
did not come is asked for again the same evening only. No screen shows them yet.

A chain call never holds the candles back. When the way there refuses one (the governor's share
in use, a refused token, a route it does not take), the chains alone rest for as long as the
whole pass would have, and the candles are asked next; a way that is closed to them as well says
so to the first candle request, and then the pass rests. The chain is asked for again after its
rest, the same evening.

## The IV of days nobody measured (M9.25, D9)

The closing record measures NIFTY's and BANKNIFTY's ATM IV at 15:25 since it was switched on, and a place
in the year needs a year. `iv_reader.py` works out the days it was not there for from what Upstox still
gives of them; the job runs with the screener on, and with the record alone.

- **Which days**: the last 252 sessions, by the index's own day candles, that `iv_daily` has no row of. In
  the evening up to the session before today, so Upstox has had a night to publish each day; today's is
  the record's to measure.
- **Which expiry**: the one the record would have ranked that day on, the nearest month-end at least two
  sessions away (`record.monthly`). Upstox's list of expired expiries can begin or end in the middle of a
  month, and the evening after an expiry it may not be on it yet, nor in the master contract any more: an
  expiry counts as its month's last when it falls in the month's last seven days, is listed today, or its
  contracts say they are not weekly. A day whose month-end is not known is out of reach, never ranked on
  another series.
- **Which IV**: the ATM strike at the index's close, its call's and put's closes, the forward by put-call
  parity at rate 0 and OpenAlgo's own solver (`opengreeks.black76`), whole days to the expiry over 365,
  the mean of the two. The ATM strike neither option of which traded: the nearest beside it, one step at
  most, as the record follows them. One that did not trade, or two prices that are no pair (a forward over
  2% off the index, and what the time left can carry): no IV, kept with its reason, not asked for again.
- **How it asks**: the index's candles and the expired expiries, then per expiry its contracts and, for
  each strike that was at the money, the call's and the put's candles once for all their days; the live
  month's by the ordinary history route. 0.6 s apart, at most 500 in half an hour, `bulk`. The first time
  is about 650 requests, 40 minutes with the half-hour share; a night after that, 4 to 8.
- **A restart** goes on: each strike's days are in the store before the next strike is asked for.
- **Trouble**: the way there closed (hours, share, token) rests the pass, and it goes on. A request that
  gave nothing leaves its days for the next pass, half an hour later, never as "no IV"; four in a row end
  the pass; four passes a session, and the rest waits for the next one.

A worked-out row says so in `iv_daily.source` (`close`) and never takes the place of a row that is there.
`/health`, `parts.past_iv`: `state` (`off`, `waiting`, `reading`, `resting`, `done`, or `part` when four
passes left something), `up_to`, `requests`, and for each index `held` (of its last 252 sessions),
`out_of_reach` (before Upstox's list) and `failed`.

## Storage

Step 8 of `screener.db` (`schema.py`): `day_candle` (at most 620 sessions an instrument, about
11 MB at the limit of 300), `day_read`, `chain_day` and the nullable `entry.bench`. Step 9: `m15_day`
(a packed row an instrument and session, at most 90, about 11 MB) and `m15_read`. Step 10: the nullable
`iv_daily.source`. Nothing is backfilled.

## Health

`curl -s 127.0.0.1:5584/health`, `screener_state.parts.past`: `switch`, `up_to` (the session the days
should reach), `wanted`, `ready`, `waiting`, `failed`, `none`, `to_read`, `left_out` (past the
limit), `in_trouble` (the first five names), `requests` since the start, `candles_15` (`wanted`,
`ready`: how many lack nothing, `sessions`: how many earlier sessions nine in ten of them hold,
`in_trouble`, `requests`), `option_chains` (`sessions`, `last`, `to_keep`, `failed`).

## What the first live reads must show

Everything here was built and tested on made-up answers in Upstox's documented shape. What the
documents do not say is written below with where it shows; each has a rule that holds until then. To
be looked at on the first two trading evenings after v0.29.0, and the next morning, in `/health`
(`screener_state.parts`), the journal and on a run.

| to be seen | where | what holds until then |
|---|---|---|
| **Whether `prev_close_price` is still yesterday's close at 16:05**, when a NIFTY 100, 200 or 500 screen reads its closing prices, or already today's | `closes.previous_differs`: 0 to 3 is yesterday's, dozens is not | more than one share in 50 that differ from the stored close (and at least 3) are taken for another day's: one journal line, and the stored close is used for all. Otherwise every share that moved over 2% would read "Not checked: today's previous close and the stored close do not match", and one that opened over 2% off as well would lose its earlier days for good. A small bonus on such an evening is not seen |
| Whether the full quote gives `last_trade_time` or `ohlc.ts` | a share that had no trade today reads "did not trade today", and `closes.candles` is lower than `closes.shares` | without either, a share with volume counts as traded today, so an untraded one would be judged on its last day again |
| Whether today's 15-minute candles are there from 16:10 | `past.candles_15.ready` during the evening | NIFTY 50 is asked first, again after 2 hours, and the rest is read from 06:30 |
| Whether every F&O share has all 25 quarter hours of an ordinary day | `past.candles_15.ready` against `wanted` once an evening is through: a handful apart at most, the first names in `in_trouble` | a missing one is a hole: asked for three times more, then the sessions before it are left for a week. If Upstox leaves out a quarter hour without a trade, thin F&O shares would lose theirs, and the rule must be the other shares' (volume) |
| How the closing auction is written: in the 15:15 candle, in one of its own from 15:30, or not at all, and whether its volume is in the day's only | a session's last candle against the day's close, and the sum of the quarter hours against the day's volume | a candle that starts at the close joins the last one; prices agree within 2%; for shares without derivatives 80% of the volume is enough |
| Whether 15-minute prices **and** volumes follow a split as the day candles do | the first split among the followed shares: its 15-minute sessions are read again that evening | sessions that do not agree with their day candle are not used; volumes from before the ex-date are not read while they count the old shares |
| Whether 28 days a request pass, and how long the first evening takes | `past.candles_15.requests`, about 5 an instrument; a refusal of the range shows as every instrument in trouble | nothing is shown that was not read; the pass goes on the next morning |

And of the expired contracts (v0.31.0), on the first evening after it:

| to be seen | where | what holds until then |
|---|---|---|
| Whether the Analytics Token may read them at all, and how far back they go ("up to six months", in practice from October 2024) | `parts.past_iv`: `held` and `out_of_reach` of each index | refused, the days of the live month are filled and the rest is asked for four times a night; the alert says how many sessions it stands on |
| The unit of the feed's own IV (0.13 or 13) | a measured row of `iv_daily` | a figure up to 3 is read as a fraction, anything above as per cent: an index's IV is never under 3% nor over 300% |
| How far a worked-out day is from a measured one | one measured session's own closes, put through `iv_past.closes_iv` by hand, against its row | the two are never taken for one: every place in the year says how many of its days are worked out |
| Whether `weekly` is in the contracts' answer | a month whose last expiry was moved ahead of a holiday | without it, only an expiry in its month's last seven days counts as the last |

## Tests

`tests/test_screener_past_*.py` with `tests/past_fakes.py`, a made-up feed that is slow, refuses,
answers half, cuts its answers and dies in the middle; one test goes through the feed's real
governor to a fake Upstox. Golden vectors: `past_days.json`, `past_figures.json`,
`past_conditions.json`, `past_returns.json`. The 15-minute candles have `test_screener_past_15*.py`: the
pure part, the reader's evenings and the runs. The IV of days nobody measured has `past_iv.json`, checked
against Black-76 written apart from the code, `test_screener_past_iv.py` and `test_screener_past_iv_job.py`
with `iv_fakes.py`. No test reaches another host.
