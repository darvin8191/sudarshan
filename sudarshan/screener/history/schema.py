"""Steps 8 to 10 of screener.db (migrations.py): the days before today and the day's option chains, the
15-minute candles of earlier days, and where a day of the closing record comes from.

Step 8:

- ``day_candle``: one row an instrument and session, prices in paise. A read replaces an
  instrument's rows whole (rows.replace), so days on two price footings are never mixed. At most
  ``book.KEEP_SESSIONS`` rows an instrument.
- ``day_read``: how each instrument's read stands: its state, the last session it is complete up
  to, why earlier days are not used (``why``), why the last try gave nothing (``trouble``), how
  many failed in a row and when it may be asked again. A restart goes on from here.
- ``chain_day``: one row an underlying, session and expiry: the whole chain after the close,
  packed, with the figures worked out from it. At most ``chain.KEEP_SESSIONS`` sessions.
- ``entry.bench``: NIFTY 50's level when a screen's entry was made (paise), what the index's move
  over the same days is measured from; NULL for an entry made before, or when it was not known.

Step 9:

- ``m15_day``: one row an instrument and session, its 15-minute candles packed (m15.pack, about 400
  bytes); an empty pack is a special session Upstox has no candle of. At most
  ``m15.KEEP_SESSIONS`` sessions an instrument.
- ``m15_read``: how each instrument's reading stands: why the last try gave nothing new
  (``trouble``) and at which session (``stuck_at``), how often in a row, when it may be asked
  again, and the session at and before which Upstox has nothing usable (``floor``, since
  ``floor_at``).

Step 10:

- ``iv_daily.source``: NULL for a day the record measured at 15:25 (every row there is), ``close``
  (``record.CLOSE``) for one worked out later from closing prices (iv_reader.py). A worked-out day never
  takes a measured one's place.

New tables and two nullable columns: nothing is backfilled, nothing existing is changed.
"""

from __future__ import annotations

from sqlalchemy.engine import Connection

from sudarshan.alerts.market import migrations as shared

V8 = (
    """CREATE TABLE IF NOT EXISTS day_candle (
        key TEXT NOT NULL,
        session INTEGER NOT NULL,
        o INTEGER NOT NULL,
        h INTEGER NOT NULL,
        l INTEGER NOT NULL,
        c INTEGER NOT NULL,
        v INTEGER NOT NULL,
        PRIMARY KEY (key, session)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS day_read (
        key TEXT PRIMARY KEY,
        symbol TEXT NOT NULL,
        state TEXT NOT NULL,
        why TEXT,
        trouble TEXT,
        complete_to INTEGER NOT NULL DEFAULT 0,
        usable_from INTEGER,
        old_shares_to INTEGER,
        seen_session INTEGER,
        seen_close INTEGER,
        tries INTEGER NOT NULL DEFAULT 0,
        next_at INTEGER NOT NULL DEFAULT 0,
        read_at INTEGER,
        updated_at INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS chain_day (
        underlying TEXT NOT NULL,
        session INTEGER NOT NULL,
        expiry INTEGER NOT NULL,
        spot INTEGER,
        strikes INTEGER NOT NULL,
        ce_oi INTEGER,
        pe_oi INTEGER,
        pcr TEXT,
        max_pain INTEGER,
        packed BLOB NOT NULL,
        read_at INTEGER NOT NULL,
        PRIMARY KEY (underlying, session, expiry)
    )""",
    "CREATE INDEX IF NOT EXISTS chain_day_session ON chain_day (session)",
)

V9 = (
    """CREATE TABLE IF NOT EXISTS m15_day (
        key TEXT NOT NULL,
        session INTEGER NOT NULL,
        packed BLOB NOT NULL,
        PRIMARY KEY (key, session)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS m15_read (
        key TEXT PRIMARY KEY,
        symbol TEXT NOT NULL,
        state TEXT NOT NULL,
        trouble TEXT,
        stuck_at INTEGER NOT NULL DEFAULT 0,
        floor INTEGER NOT NULL DEFAULT 0,
        floor_at INTEGER NOT NULL DEFAULT 0,
        old_shares_to INTEGER NOT NULL DEFAULT 0,
        tries INTEGER NOT NULL DEFAULT 0,
        next_at INTEGER NOT NULL DEFAULT 0,
        read_at INTEGER,
        updated_at INTEGER NOT NULL
    )""",
)


def step9(conn: Connection) -> None:
    """The 15-minute candles of earlier days: two new tables, empty until the first evening."""
    for statement in V9:
        conn.exec_driver_sql(statement)


def step10(conn: Connection) -> None:
    """Where each day of the closing record comes from; NULL is what every row held is: measured."""
    shared.add_column(conn, "iv_daily", "source", "TEXT")


def step(conn: Connection) -> None:
    """Idempotent, as every step: tables and the index only when missing, the column likewise."""
    for statement in V8:
        conn.exec_driver_sql(statement)
    shared.add_column(conn, "entry", "bench", "INTEGER")
