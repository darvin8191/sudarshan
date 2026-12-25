# The days before today (M9.1 D4, M9.20 D4, M9.11 D6)

Daily candles of the indices, every F&O stock and the shares your screens look at, read through the
price feed's request governor, kept in `screener.db`, and put in front of today's candle when a
screen is judged. With them come weekly candles, the levels of last week, last month and the last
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
| evening, from 5 minutes after the governor takes history requests again (16:10; 16:05 before 7 Dec 2026) to 23:00 | first the day's option chains, then every instrument up to today |
| morning, 06:30 to 08:30 | what is still missing up to the session before |
| a day the exchange is closed, 06:30 to 23:00 | the same |

Special sessions are read after their own hours. Every request goes to `127.0.0.1:5580/upstox/...`
as `sudarshan-screener`, priority `bulk`, with the screener's own key; never to Upstox itself.

- **Who**: NIFTY 50, NIFTY BANK, FINNIFTY, MIDCPNIFTY and India VIX, every F&O stock, the shares of
  the active screens' other universes, and those a screen's entry was made on in the last sessions;
  at most 300. No futures and no options. One nobody asks for any more keeps its days 130 days.
  The list comes from OpenAlgo's master contract. While that is being downloaded, after a
  download that did not end in `success`, and while it lists none of the indices (the table
  emptied and not filled again), the list held stays as it is and nobody's days are removed; it
  is looked at again ten minutes later.
- **NIFTY 50 first.** While Upstox has not published the session for it, nobody else is asked: it is
  asked again after 2 hours in the evening, 20 minutes in the morning.
- **One at a time**, 0.6 s apart: about 100 a minute of the 150 (and 300 of the 600 in half an
  hour) the governor gives the screener. A pass is 220 requests and about 3 minutes.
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
own. The days are held in memory (about 45 KB an instrument, 13 MB at the limit of 300) and joined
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

## Storage

Step 8 of `screener.db` (`schema.py`): `day_candle` (at most 620 sessions an instrument, about
11 MB at the limit of 300), `day_read`, `chain_day` and the nullable `entry.bench`. Nothing is
backfilled.

## Health

`curl -s 127.0.0.1:5584/health`, `screener_state.parts.past`: `switch`, `up_to` (the session the days
should reach), `wanted`, `ready`, `waiting`, `failed`, `none`, `to_read`, `left_out` (past the
limit), `in_trouble` (the first five names), `requests` since the start, `option_chains`
(`sessions`, `last`, `to_keep`, `failed`).

## Tests

`tests/test_screener_past_*.py` with `tests/past_fakes.py`, a made-up feed that is slow, refuses,
answers half, cuts its answers and dies in the middle; one test goes through the feed's real
governor to a fake Upstox. Golden vectors: `past_days.json`, `past_figures.json`,
`past_conditions.json`, `past_returns.json`. No test reaches another host.
