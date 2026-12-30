"""screener.db's schema in numbered steps, run by the screener service itself at start (M9.1, 6.1).

The same shape as market.db's and portfolio.db's: each step is idempotent (CREATE ... IF NOT
EXISTS; a column is added only when PRAGMA table_info lacks it) and runs in one IMMEDIATE
transaction with ``PRAGMA user_version = N`` at its end, so a step that fails leaves the file as
it was and two openers of a new file queue instead of colliding (cross-design X7). The helpers
that run the steps are the market alerts' (``sudarshan.alerts.market.migrations``); only the
steps and the owner's sentence for a newer file are this module's.

A file whose user_version is newer than this code (a release rolled back after a newer one had
migrated it) is refused with ``SchemaTooNew``: the screener stays off, in the owner's words, and
an older release never writes to a schema it does not know.

Schema 1 is frozen: its SQL never changes, and a later change is a new step. Every owner-data
table carries ``principal`` (``'owner'`` in this release) so a family read-only layer later adds
principals and no columns (6.5). Step 2 adds a sealed bar's running volume and last trade time
to ``bar_today`` (release review HIGH-1). Step 3 lets a pause name one instrument (re-review
MEDIUM-1). Step 4 adds the dashboard and its widgets (M9.16, dashboards design 3.3). Step 5 lets
a run say that it raised an alert and when the owner looked at it (M3.8, gap audit GA7.6). Step 6
keeps each entry a run made, with its price and the conditions it was made under, and later its
exits (M9.20, GA7.7): nothing is backfilled, so it also notes when the file began keeping them.
Step 7 readies the day's closing record (M9.25, record.py): ``iv_daily`` may hold a figure that
could not be measured, and gains the expiries, the nearest expiry's IV, when it was measured and
why a figure is missing; ``oi_daily`` gains the time of the frame its OI came in, and an index on
its session (the day-start read, the prune and /health's facts each look a session up). Step 8
(history/schema.py) makes the tables of the days before today and of the day's option chains, and
gives an entry the index's level when it was made: empty until the feed's REST governor is on.
Step 9 (the same file) makes the tables of the 15-minute candles of earlier days, empty as well. Step 10
(the same file) lets a day of the closing record say that it was worked out from closing prices.

The steps are also what ``upgrade/migrate_sudarshan_screener.py`` applies (and reports with
``--status``) when the owner upgrades with ``upgrade/migrate_all.py``: one set of steps, two ways
to run them, and the second never runs while the service holds the file.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence

from sqlalchemy.engine import Connection, Engine

from sudarshan.alerts.market import migrations as shared

from .history import schema as past_schema

IMMEDIATE = shared.IMMEDIATE
Step = tuple[int, Callable[[Connection], None]]

#: Tables whose rows belong to the owner (every one carries ``principal``); the shared tables
#: (universes, bars, coverage, daily stores, pauses, meta, settings) belong to no one.
OWNER_TABLES = (
    "screen",
    "screen_state",
    "run",
    "run_change",
    "run_value",
    "membership",
    "alert_state",
    "outbox",
    "dashboard",
    "dashboard_widget",
    "entry",
)

V1 = (
    # ---- the owner's screens ----
    """CREATE TABLE IF NOT EXISTS screen (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        name TEXT NOT NULL,
        spec TEXT NOT NULL,
        status TEXT NOT NULL,
        status_reason TEXT,
        shared INTEGER NOT NULL DEFAULT 0,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS screen_principal ON screen (principal, status, id)",
    """CREATE UNIQUE INDEX IF NOT EXISTS screen_request
        ON screen (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS screen_state (
        screen_id INTEGER PRIMARY KEY,
        principal TEXT NOT NULL,
        last_run_key TEXT,
        last_run_at INTEGER,
        next_run_at INTEGER,
        alerts_paused INTEGER NOT NULL DEFAULT 0,
        list_id INTEGER,
        list_name TEXT,
        updated_at INTEGER NOT NULL
    )""",
    # ---- runs ----
    """CREATE TABLE IF NOT EXISTS run (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        screen_id INTEGER NOT NULL,
        screen_version INTEGER NOT NULL,
        run_key TEXT NOT NULL UNIQUE,
        session INTEGER NOT NULL,
        candle_start INTEGER NOT NULL,
        candle_end INTEGER NOT NULL,
        ran_at INTEGER NOT NULL,
        matched INTEGER NOT NULL DEFAULT 0,
        entered INTEGER NOT NULL DEFAULT 0,
        exited INTEGER NOT NULL DEFAULT 0,
        missing INTEGER NOT NULL DEFAULT 0,
        not_checked INTEGER NOT NULL DEFAULT 0,
        marks TEXT,
        status TEXT NOT NULL,
        engine_version INTEGER NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS run_screen ON run (principal, screen_id, id)",
    "CREATE INDEX IF NOT EXISTS run_session ON run (session, id)",
    """CREATE TABLE IF NOT EXISTS run_change (
        run_id INTEGER NOT NULL,
        principal TEXT NOT NULL,
        key TEXT NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL,
        change TEXT NOT NULL,
        rank INTEGER,
        PRIMARY KEY (run_id, key)
    )""",
    """CREATE TABLE IF NOT EXISTS run_value (
        run_id INTEGER NOT NULL,
        principal TEXT NOT NULL,
        key TEXT NOT NULL,
        values_json TEXT NOT NULL,
        PRIMARY KEY (run_id, key)
    )""",
    # ---- membership and the target list ----
    """CREATE TABLE IF NOT EXISTS membership (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        screen_id INTEGER NOT NULL,
        list_id INTEGER NOT NULL,
        key TEXT NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL,
        status TEXT NOT NULL,
        pinned INTEGER NOT NULL DEFAULT 0,
        added_by_screener INTEGER NOT NULL DEFAULT 1,
        in_list INTEGER NOT NULL DEFAULT 0,
        first_seen_at INTEGER NOT NULL DEFAULT 0,
        first_seen_run INTEGER NOT NULL DEFAULT 0,
        last_seen_at INTEGER NOT NULL DEFAULT 0,
        last_seen_run INTEGER NOT NULL DEFAULT 0,
        hits INTEGER NOT NULL DEFAULT 0,
        misses INTEGER NOT NULL DEFAULT 0,
        entries INTEGER NOT NULL DEFAULT 1,
        exited_at INTEGER,
        entry_price INTEGER,
        score TEXT,
        screen_version INTEGER NOT NULL DEFAULT 0,
        missing_session INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1,
        UNIQUE (screen_id, list_id, key)
    )""",
    "CREATE INDEX IF NOT EXISTS membership_list ON membership (principal, list_id, status)",
    """CREATE TABLE IF NOT EXISTS list_item (
        list_id INTEGER NOT NULL,
        key TEXT NOT NULL,
        added_by_screener INTEGER NOT NULL DEFAULT 0,
        openalgo_item_id INTEGER,
        seen_at INTEGER NOT NULL,
        PRIMARY KEY (list_id, key)
    )""",
    # ---- alerts ----
    """CREATE TABLE IF NOT EXISTS alert_state (
        principal TEXT NOT NULL,
        screen_id INTEGER NOT NULL,
        session INTEGER NOT NULL,
        key TEXT NOT NULL,
        told INTEGER NOT NULL DEFAULT 0,
        last_run INTEGER,
        PRIMARY KEY (screen_id, session, key)
    )""",
    """CREATE TABLE IF NOT EXISTS outbox (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        kind TEXT NOT NULL,
        ref TEXT NOT NULL,
        payload TEXT NOT NULL,
        status TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        next_at INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS outbox_due ON outbox (status, next_at, id)",
    "CREATE INDEX IF NOT EXISTS outbox_ref ON outbox (kind, ref)",
    # ---- shared data: universes, bars, coverage, daily stores, pauses ----
    """CREATE TABLE IF NOT EXISTS universe (
        name TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        built_at INTEGER NOT NULL,
        note TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS universe_member (
        universe TEXT NOT NULL,
        key TEXT NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL,
        segment TEXT NOT NULL,
        tick_size INTEGER,
        lot INTEGER,
        expiry INTEGER,
        strike INTEGER,
        opt_type TEXT,
        cas INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (universe, key)
    )""",
    """CREATE TABLE IF NOT EXISTS bar_today (
        key TEXT NOT NULL,
        start INTEGER NOT NULL,
        o INTEGER NOT NULL,
        h INTEGER NOT NULL,
        l INTEGER NOT NULL,
        c INTEGER NOT NULL,
        v INTEGER NOT NULL,
        oi INTEGER,
        atp INTEGER,
        src TEXT NOT NULL,
        flags INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (key, start)
    )""",
    """CREATE TABLE IF NOT EXISTS hist_coverage (
        key TEXT NOT NULL,
        tf TEXT NOT NULL,
        first_start INTEGER NOT NULL,
        last_start INTEGER NOT NULL,
        file TEXT NOT NULL,
        fetched_at INTEGER NOT NULL,
        PRIMARY KEY (key, tf)
    )""",
    """CREATE TABLE IF NOT EXISTS oi_daily (
        key TEXT NOT NULL,
        session INTEGER NOT NULL,
        oi INTEGER NOT NULL,
        close INTEGER,
        volume INTEGER,
        PRIMARY KEY (key, session)
    )""",
    """CREATE TABLE IF NOT EXISTS iv_daily (
        underlying TEXT NOT NULL,
        session INTEGER NOT NULL,
        atm_iv TEXT NOT NULL,
        straddle INTEGER,
        pcr TEXT,
        max_pain INTEGER,
        vix TEXT,
        PRIMARY KEY (underlying, session)
    )""",
    """CREATE TABLE IF NOT EXISTS pause (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session INTEGER NOT NULL,
        start INTEGER NOT NULL,
        end INTEGER,
        why TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS pause_session ON pause (session, start)",
    """CREATE TABLE IF NOT EXISTS meta (
        name TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS settings (
        principal TEXT NOT NULL,
        name TEXT NOT NULL,
        value TEXT NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (principal, name)
    )""",
)


def _v1(conn: Connection) -> None:
    for statement in V1:
        conn.exec_driver_sql(statement)


def _v2(conn: Connection) -> None:
    """A sealed bar keeps the day's running volume accounted for through it (``cum``) and the time
    of its last trade (``last_trade``, epoch ms), both lost on a restore before (release review
    HIGH-1): the first bar after a restart then carried the whole day's volume, and a pause before
    a restored bar was taken to touch every bar after it. Rows written before have neither (NULL)."""
    add_column(conn, "bar_today", "cum", "INTEGER")
    add_column(conn, "bar_today", "last_trade", "INTEGER")


def _v3(conn: Connection) -> None:
    """A pause may name one instrument (``key``): the stretch the screener did not follow a key it
    then followed again the same day (re-review MEDIUM-1), kept so a restart still marks that
    key's candles. NULL is a pause of every key, which is what every row written before is."""
    add_column(conn, "pause", "key", "TEXT")


V4 = (
    """CREATE TABLE IF NOT EXISTS dashboard (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        name TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS dashboard_name ON dashboard (principal, name)",
    # No CHECK constraints: kind, rows and sort_by are checked in code, because SQLite cannot
    # alter a CHECK in place and a later "50 rows" or a third kind would mean a table rebuild.
    """CREATE TABLE IF NOT EXISTS dashboard_widget (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        dashboard_id INTEGER NOT NULL,
        screen_id INTEGER NOT NULL,
        kind TEXT NOT NULL,
        position INTEGER NOT NULL,
        rows INTEGER NOT NULL,
        sort_by TEXT,
        value_clauses TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS dashboard_widget_one
        ON dashboard_widget (dashboard_id, screen_id, kind)""",
    "CREATE INDEX IF NOT EXISTS dashboard_widget_order ON dashboard_widget (dashboard_id, position)",
    "CREATE INDEX IF NOT EXISTS dashboard_widget_screen ON dashboard_widget (screen_id)",
)


def _v4(conn: Connection) -> None:
    """The owner's dashboard and its widgets (new tables, nothing to backfill: no row is seeded,
    the read answers a suggestion until his first change)."""
    for statement in V4:
        conn.exec_driver_sql(statement)


#: What the History tab says of a run that raised an alert (words.told_words): how the runs
#: recorded before step 5 are told apart.
ALERT_RAISED = "Alert raised"


def _v5(conn: Connection) -> None:
    """A run that raised an alert says so (``alerted``), and keeps when the owner looked at it
    (``alert_seen_at``, epoch ms; NULL is not looked at yet): the count of alerts not looked at
    on the Dashboard card, which had nothing to count from.

    The runs already recorded are filled in from what each says of itself, not from a default:
    a run whose alert line reads "Alert raised: ..." did raise one (a digest that was dropped
    had that line replaced, and is not one). Each of those is taken as looked at, at the time of
    the run: the card never counted them, and the owner's first sight of the count is not every
    alert of the last hundred days. Run again on a file that has the columns, it changes no row
    that is already marked."""
    add_column(conn, "run", "alerted", "INTEGER NOT NULL DEFAULT 0")
    add_column(conn, "run", "alert_seen_at", "INTEGER")
    found = conn.exec_driver_sql(
        "SELECT id, marks, ran_at FROM run WHERE alerted = 0 AND alert_seen_at IS NULL "
        "AND marks LIKE '%' || ? || '%'",
        (ALERT_RAISED,),
    ).fetchall()
    for run_id, marks, ran_at in found:
        try:
            line = (json.loads(marks) or {}).get("alerts")
        except (TypeError, ValueError, AttributeError):
            continue
        if isinstance(line, str) and line.startswith(ALERT_RAISED):
            conn.exec_driver_sql(
                "UPDATE run SET alerted = 1, alert_seen_at = ? WHERE id = ?", (ran_at, run_id)
            )
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS run_alert_new ON run (principal, screen_id) "
        "WHERE alerted = 1 AND alert_seen_at IS NULL"
    )


V6 = (
    # One row an entry (membership's ENTERED, never BACK, STILL or a waiting match): what the
    # run recorded, and ``exits`` (JSON, one member a horizon) once they are worked out.
    """CREATE TABLE IF NOT EXISTS entry (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        screen_id INTEGER NOT NULL,
        run_id INTEGER NOT NULL,
        session INTEGER NOT NULL,
        key TEXT NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL,
        tf TEXT NOT NULL,
        candle_start INTEGER NOT NULL,
        candle_end INTEGER NOT NULL,
        ran_at INTEGER NOT NULL,
        price INTEGER,
        rule TEXT NOT NULL,
        exits TEXT,
        measured_at INTEGER,
        UNIQUE (run_id, key)
    )""",
    "CREATE INDEX IF NOT EXISTS entry_screen ON entry (principal, screen_id, session)",
    "CREATE INDEX IF NOT EXISTS entry_open ON entry (session) WHERE measured_at IS NULL",
)
#: The ``meta`` row that says when this file began keeping entries (epoch ms): the report says
#: so, since no entry before it was kept and none is made up afterwards.
ENTRIES_SINCE = "entries_since"


def _v6(conn: Connection) -> None:
    """Each entry with its price and rule (new table, nothing backfilled: membership keeps only
    each instrument's current stay, so entries rebuilt from it would count only the survivors),
    and the moment the file began keeping them, written once and never moved by a second run."""
    for statement in V6:
        conn.exec_driver_sql(statement)
    now = int(time.time() * 1000)
    conn.exec_driver_sql(
        "INSERT OR IGNORE INTO meta (name, value, updated_at) VALUES (?, ?, ?)",
        (ENTRIES_SINCE, str(now), now),
    )


V7_IV_DAILY = """CREATE TABLE iv_daily_v7 (
        underlying TEXT NOT NULL,
        session INTEGER NOT NULL,
        atm_iv TEXT,
        straddle INTEGER,
        pcr TEXT,
        max_pain INTEGER,
        vix TEXT,
        expiry INTEGER,
        near_iv TEXT,
        near_expiry INTEGER,
        measured_at INTEGER,
        missed TEXT,
        PRIMARY KEY (underlying, session)
    )"""


def _v7(conn: Connection) -> None:
    """The day's closing record. ``iv_daily.atm_iv`` was NOT NULL, and a figure the record could
    not measure is NULL with its reason (``missed``, JSON), never a guess: SQLite cannot drop a NOT
    NULL in place, so the table is made again with every row it holds (it was written only by
    tests before this step). It gains ``expiry`` (the monthly expiry ``atm_iv`` is of),
    ``near_iv`` and ``near_expiry`` (the nearest expiry's), and ``measured_at``. ``oi_daily``
    gains ``at``, the time of the frame its OI came in, and ``oi_daily_session``, an index on its
    session: at 120 sessions of 700 keys each the record's reads scanned 84,000 rows (v0.20.0
    server review L1; folded into this step, which no release had shipped). Run again, it finds
    ``missed``, the column and the index, and changes nothing."""
    if "missed" not in columns(conn, "iv_daily"):
        conn.exec_driver_sql(V7_IV_DAILY)
        conn.exec_driver_sql(
            "INSERT INTO iv_daily_v7 (underlying, session, atm_iv, straddle, pcr, max_pain, vix) "
            "SELECT underlying, session, atm_iv, straddle, pcr, max_pain, vix FROM iv_daily"
        )
        conn.exec_driver_sql("DROP TABLE iv_daily")
        conn.exec_driver_sql("ALTER TABLE iv_daily_v7 RENAME TO iv_daily")
    add_column(conn, "oi_daily", "at", "INTEGER")
    conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS oi_daily_session ON oi_daily (session)")


STEPS: Sequence[Step] = (
    (1, _v1), (2, _v2), (3, _v3), (4, _v4), (5, _v5), (6, _v6), (7, _v7),
    (8, past_schema.step), (9, past_schema.step9), (10, past_schema.step10),
)  # fmt: skip
LATEST = STEPS[-1][0]


class SchemaTooNew(RuntimeError):
    """screener.db was migrated by a newer release; this one must not write to it."""

    WORDS = (
        "Your screens were saved by a newer SUDARSHAN release. The screener stays off until that "
        "release is installed again; nothing was changed."
    )

    def __init__(self, found: int, known: int):
        self.found, self.known = found, known
        self.cause = f"file version {found}, this release knows up to {known}"
        super().__init__(self.WORDS)


version = shared.version
columns = shared.columns
add_column = shared.add_column


def pending(engine: Engine, steps: Sequence[Step] | None = None) -> list[int]:
    """The steps that would run, without running them; SchemaTooNew for a newer file."""
    try:
        return shared.pending(engine, STEPS if steps is None else steps)
    except shared.SchemaTooNew as exc:
        raise SchemaTooNew(exc.found, exc.known) from None


def migrate(engine: Engine, steps: Sequence[Step] | None = None) -> list[int]:
    """Run every step the file lacks, each in its own IMMEDIATE transaction; the steps run."""
    try:
        return shared.migrate(engine, STEPS if steps is None else steps)
    except shared.SchemaTooNew as exc:
        raise SchemaTooNew(exc.found, exc.known) from None
