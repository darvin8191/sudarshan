"""The days before today (M9.1 D4 to D6): daily candles read through the feed's REST governor, kept
in screener.db, and what the screener says from them.

Works only while the governor is on (``SUDARSHAN_FEED_REST``, off as shipped). Off, nothing here
asks, stores or shows anything, and a condition that needs an earlier day says "Needs past days,
which are switched off". The parts, each on its own:

    schema.py     step 8 of screener.db: the day candles, how each instrument's read stands, chains
    days.py       Upstox's answer as day candles, exact, or why it cannot be used (pure)
    basis.py      a split or a bonus: which earlier days stand on today's footing (pure)
    rows.py       the queries on those tables
    governor.py   the only way out: GET /upstox/... on the feed, never Upstox itself
    slots.py      when a read may be made and up to which session (pure)
    reader.py     the job: what is missing, one request at a time, resumed where it stopped
    book.py       the stored days in memory, joined with today's candle for a run
    figures.py    weekly candles and the levels of earlier days, weeks and months (pure)
    settle.py     what one answer means for one instrument (pure)
    live.py       what a run's source asks of the book (pure)
    after.py      how an entry moved over the next sessions, and NIFTY 50 beside it (pure)
    chain.py      the day's option chain, kept once after the close
    replay.py     the past days for the replay check

This file imports nothing: migrations.py reads ``schema`` before the store can open.
"""
