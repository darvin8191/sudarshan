# Market today (M3.12)

The page `/market` (menu, Analyse) and its card on the Dashboard: what FIIs and DIIs did in the last
published session, what FIIs hold in futures and options, what moves NIFTY 50 or NIFTY Bank, and how
many of its shares are up. Reads only; it is on as shipped, and it belongs to the owner's sign-in.

| part | from | when |
|---|---|---|
| FII and DII, cash and futures and options | Upstox's market-information API (`GET /v2/market/fii`, `/v2/market/dii`), read inside OpenAlgo with the day's login | once a session: from 18:00 of its day, when the page or the Dashboard is opened, at most every 15 minutes until it is there |
| the index and its shares | ticks, one subscription of at most 65 instruments | only while the page is open |
| which shares, and their weights | typed files | with a release, or your own copy (below) |

- `client.py`: the one call. `mapping.py`: what is asked, what each field means, which page of
  Upstox's documents says so, and what is still to confirm on the first live read. `flows.py`: what
  is due, what is held, one read for every device. `days.py`: the calendar. `index_shares.py`: the
  typed files. `words.py`: every sentence.
- The bridge is `blueprints/sudarshan_market.py`; the page is `frontend/src/sudarshan/market/`.
- Nothing is ever fetched from NSE.

## New weights

NSE's index company publishes "Top constituents by weightage" on each index's factsheet, once a
month. The page names the day of the weights it uses. To use newer ones without a release, type them
on the server into `/etc/sudarshan/universes/NIFTY50-weights.txt` (`NIFTYBANK-weights.txt` for
NIFTY Bank), the folder the built-in lists already use:

```
# as of 2026-12-31
# from NSE Indices' factsheet
HDFCBANK 11.09
ICICIBANK 9.99
```

One share and its weight in per cent a line; ten are enough. The page picks it up at its next open.
A file with a wrong line is not used at all (the log names the line) and the release's stands.
When a share joins or leaves an index, the list beside it is `NIFTY50.txt` or `NIFTYBANK.txt`.
