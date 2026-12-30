"""portfolio.db's schema in numbered steps, run by the portfolio service itself at start (M7.19).

The same shape as market.db's (sudarshan/alerts/market/migrations.py): each step is idempotent
(CREATE ... IF NOT EXISTS; a column is added only when PRAGMA table_info lacks it) and runs in one
transaction with ``PRAGMA user_version = N``, so a step that fails leaves the file as it was. The
store's engine emits its own BEGIN (store.engine); a step's transaction begins IMMEDIATE, taking
the write lock before it reads user_version, so two openers of a new file queue: the second waits
for the first to commit, then finds the step done.

A file whose user_version is newer than this code (a release rolled back after a newer one had
migrated it) is refused with a sentence for the owner, and only the portfolio stays off: an older
release must not write to a schema it does not know.

A step is frozen once released: its SQL never changes, and a later change is a new step.

First-start seeds (``seed``): member "Me", the Upstox account and the Upstox tab, each made only
when nothing of its kind is there, so a row the owner has renamed or kept is never touched and a
row he has deleted is never made again while others remain.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from sqlalchemy.engine import Connection, Engine

#: An execution option the store's engine reads in its "begin" listener: this transaction
#: writes, so it begins IMMEDIATE and holds the write lock from its first read.
IMMEDIATE = "sudarshan_immediate"

#: Every owner-data table carries ``principal`` ("owner" in this release), ``created_at`` and
#: ``updated_at`` (epoch ms). Market data (``benchmark_close``, ``mf_scheme``) and the job log
#: belong to no one. ``request_id`` makes a retried create return the row already made.
V1 = (
    """CREATE TABLE IF NOT EXISTS member (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        name TEXT NOT NULL,
        relation TEXT,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS member_principal ON member (principal, id)",
    """CREATE UNIQUE INDEX IF NOT EXISTS member_request
        ON member (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS account (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        member_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        kind TEXT NOT NULL,
        broker TEXT,
        note TEXT,
        system INTEGER NOT NULL DEFAULT 0,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS account_principal ON account (principal, member_id)",
    """CREATE UNIQUE INDEX IF NOT EXISTS account_request
        ON account (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS tab (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        name TEXT NOT NULL,
        name_alt TEXT,
        kind TEXT NOT NULL,
        icon TEXT NOT NULL,
        colour TEXT NOT NULL,
        position INTEGER NOT NULL DEFAULT 0,
        pinned INTEGER NOT NULL DEFAULT 0,
        archived INTEGER NOT NULL DEFAULT 0,
        system INTEGER NOT NULL DEFAULT 0,
        manual_old_days INTEGER NOT NULL DEFAULT 30,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS tab_order ON tab (principal, archived, position)",
    """CREATE UNIQUE INDEX IF NOT EXISTS tab_request
        ON tab (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS tab_layout (
        tab_id INTEGER PRIMARY KEY,
        principal TEXT NOT NULL,
        spec TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE TABLE IF NOT EXISTS saved_view (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        tab_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        spec TEXT NOT NULL,
        is_default INTEGER NOT NULL DEFAULT 0,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS saved_view_tab ON saved_view (principal, tab_id)",
    """CREATE TABLE IF NOT EXISTS asset (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        kind TEXT NOT NULL,
        name TEXT NOT NULL,
        exchange TEXT,
        symbol TEXT,
        isin TEXT,
        instrument_key TEXT,
        tick_size_u INTEGER,
        amfi_code TEXT,
        unit_label TEXT,
        asset_class TEXT NOT NULL,
        sector TEXT,
        mcap TEXT,
        tags TEXT NOT NULL DEFAULT '[]',
        resolved_at INTEGER,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS asset_principal ON asset (principal, kind)",
    """CREATE UNIQUE INDEX IF NOT EXISTS asset_isin
        ON asset (principal, isin) WHERE isin IS NOT NULL""",
    """CREATE UNIQUE INDEX IF NOT EXISTS asset_amfi
        ON asset (principal, amfi_code) WHERE amfi_code IS NOT NULL""",
    """CREATE UNIQUE INDEX IF NOT EXISTS asset_request
        ON asset (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS asset_alias (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        asset_id INTEGER NOT NULL,
        kind TEXT NOT NULL,
        value TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS asset_alias_value ON asset_alias (principal, kind, value)",
    "CREATE INDEX IF NOT EXISTS asset_alias_asset ON asset_alias (asset_id)",
    """CREATE TABLE IF NOT EXISTS activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        tab_id INTEGER NOT NULL,
        seq INTEGER NOT NULL,
        kind TEXT NOT NULL,
        trade_date INTEGER NOT NULL,
        account_id INTEGER,
        to_account_id INTEGER,
        asset_id INTEGER,
        qty_u INTEGER,
        price_u INTEGER,
        amount_paise INTEGER,
        charges_paise INTEGER NOT NULL DEFAULT 0,
        charges_detail TEXT,
        tds_paise INTEGER NOT NULL DEFAULT 0,
        value_paise INTEGER,
        ratio_num INTEGER,
        ratio_den INTEGER,
        lot_date INTEGER,
        status TEXT NOT NULL DEFAULT 'posted',
        note TEXT,
        source TEXT NOT NULL DEFAULT 'manual',
        batch_id INTEGER,
        import_key TEXT,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS activity_order ON activity (principal, tab_id, trade_date, seq)",
    "CREATE INDEX IF NOT EXISTS activity_asset ON activity (principal, asset_id)",
    """CREATE UNIQUE INDEX IF NOT EXISTS activity_import
        ON activity (tab_id, import_key) WHERE import_key IS NOT NULL""",
    """CREATE UNIQUE INDEX IF NOT EXISTS activity_request
        ON activity (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS price_point (
        asset_id INTEGER NOT NULL,
        day INTEGER NOT NULL,
        principal TEXT NOT NULL,
        price_u INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (asset_id, day)
    )""",
    """CREATE TABLE IF NOT EXISTS price_eod (
        asset_id INTEGER NOT NULL,
        day INTEGER NOT NULL,
        principal TEXT NOT NULL,
        price_u INTEGER NOT NULL,
        prev_close_u INTEGER,
        basis TEXT NOT NULL,
        source TEXT NOT NULL,
        late INTEGER NOT NULL DEFAULT 0,
        at INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (asset_id, day)
    )""",
    """CREATE TABLE IF NOT EXISTS upstox_eod (
        day INTEGER NOT NULL,
        principal TEXT NOT NULL,
        read_at INTEGER NOT NULL,
        holdings_value_paise INTEGER,
        holdings_cost_paise INTEGER,
        positions_pnl_paise INTEGER,
        funds TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (principal, day)
    )""",
    """CREATE TABLE IF NOT EXISTS upstox_eod_holding (
        day INTEGER NOT NULL,
        instrument_key TEXT NOT NULL,
        principal TEXT NOT NULL,
        asset_id INTEGER,
        qty INTEGER NOT NULL,
        t1_qty INTEGER NOT NULL DEFAULT 0,
        avg_price_u INTEGER,
        price_u INTEGER,
        basis TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (principal, day, instrument_key)
    )""",
    """CREATE TABLE IF NOT EXISTS import_batch (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        tab_id INTEGER NOT NULL,
        format TEXT NOT NULL,
        rows_total INTEGER NOT NULL DEFAULT 0,
        rows_new INTEGER NOT NULL DEFAULT 0,
        rows_dup INTEGER NOT NULL DEFAULT 0,
        rows_bad INTEGER NOT NULL DEFAULT 0,
        preview TEXT,
        status TEXT NOT NULL,
        tab_version INTEGER,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS import_batch_tab ON import_batch (principal, tab_id)",
    """CREATE TABLE IF NOT EXISTS benchmark_close (
        index_key TEXT NOT NULL,
        day INTEGER NOT NULL,
        close_u INTEGER NOT NULL,
        source TEXT NOT NULL,
        PRIMARY KEY (index_key, day)
    )""",
    """CREATE TABLE IF NOT EXISTS mf_scheme (
        amfi_code TEXT PRIMARY KEY,
        isin_growth TEXT,
        isin_reinvest TEXT,
        name TEXT NOT NULL,
        category TEXT,
        amc TEXT,
        nav_u INTEGER,
        nav_date INTEGER,
        prev_nav_u INTEGER,
        prev_nav_date INTEGER,
        fetched_at INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS job_run (
        name TEXT NOT NULL,
        day INTEGER NOT NULL,
        status TEXT NOT NULL,
        detail TEXT,
        at INTEGER NOT NULL,
        PRIMARY KEY (name, day)
    )""",
)

#: The tables that belong to no one: market data, the job log and the corporate actions Upstox
#: lists (public facts, step 5). Every other table has ``principal`` (a structural test holds the
#: schema to it).
SHARED_TABLES = ("benchmark_close", "mf_scheme", "job_run", "ca_event", "ca_read")


def _v1(conn: Connection) -> None:
    for sql in V1:
        conn.exec_driver_sql(sql)


#: V2 (M7.19, after v0.5.0): a loan or liability belongs to one tab, so that tab shows net worth
#: (design 4.2 and 4.5). Additive: a link table; a liability made before this step has no row
#: here and is linked the first time its balance is set from a tab.
V2 = (
    """CREATE TABLE IF NOT EXISTS tab_liability (
        tab_id INTEGER NOT NULL,
        asset_id INTEGER NOT NULL,
        principal TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (tab_id, asset_id)
    )""",
    "CREATE INDEX IF NOT EXISTS tab_liability_asset ON tab_liability (principal, asset_id)",
)


def _v2(conn: Connection) -> None:
    for sql in V2:
        conn.exec_driver_sql(sql)


#: V3 (M7.6, M7.7): Upstox's trade history and trade-wise P&L reports, kept per financial year
#: and segment as the service last read them (integer paise inside the JSON payload), so a past
#: year is read once and the current one at most once a night. Additive.
V3 = (
    """CREATE TABLE IF NOT EXISTS report_cache (
        principal TEXT NOT NULL,
        kind TEXT NOT NULL,
        fy INTEGER NOT NULL,
        segment TEXT NOT NULL,
        state TEXT NOT NULL,
        read_at INTEGER,
        note TEXT,
        payload TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (principal, kind, fy, segment)
    )""",
)


def _v3(conn: Connection) -> None:
    for sql in V3:
        conn.exec_driver_sql(sql)


#: V4 (M7.37, cross-design Y6, Y28): what the owner shares with a family member, and what each member
#: may see. ``tab_share`` is one row per tab and viewer (a member id, or ``role:<role>``) with a
#: level (``view`` shows what the member's privacy allows, ``restricted`` shows no figures) and an
#: optional expiry. ``member_privacy`` holds the four categories as shown (1) or hidden (0), beside
#: the member's role; the family purpose applies it as a floor the caller can only add to. Additive:
#: two new tables, no existing row touched, so a populated file loses and changes nothing.
V4 = (
    """CREATE TABLE IF NOT EXISTS tab_share (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        tab_id INTEGER NOT NULL,
        viewer TEXT NOT NULL,
        level TEXT NOT NULL CHECK (level IN ('view', 'restricted')),
        expires_at INTEGER,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS tab_share_one
        ON tab_share (principal, tab_id, viewer)""",
    "CREATE INDEX IF NOT EXISTS tab_share_viewer ON tab_share (principal, viewer)",
    """CREATE TABLE IF NOT EXISTS member_privacy (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        member TEXT NOT NULL,
        role TEXT,
        show_pnl INTEGER NOT NULL DEFAULT 0,
        show_qty INTEGER NOT NULL DEFAULT 0,
        show_funds INTEGER NOT NULL DEFAULT 0,
        show_orders INTEGER NOT NULL DEFAULT 0,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS member_privacy_one
        ON member_privacy (principal, member)""",
)


def _v4(conn: Connection) -> None:
    for sql in V4:
        conn.exec_driver_sql(sql)


#: V5 (phase P7, design p7 7.1): one step for the whole phase. The owner's settings (the risk
#: view's and each taxpayer's readings of the open tax rules); the tax inputs he types (purchases
#: from before Upstox's records, 31 Jan 2018 prices, losses brought forward, days traded as
#: delivery, buyback tenders); Upstox's corporate actions (public facts, so no principal) with his
#: decision on each; the dividends expected from them; his goals; and how each account counts for
#: tax. Additive: new tables and one new column, ``account.tax_mode``, filled when the column is
#: made from each row's own kind (the Upstox account counts by its reports, every other account by
#: its ledger) and only where it is empty. A re-run finds the column there and touches no row, so
#: a mode the owner chose, or an account made since, is never overwritten.
V5 = (
    """CREATE TABLE IF NOT EXISTS owner_setting (
        principal TEXT NOT NULL,
        name TEXT NOT NULL,
        value TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY (principal, name)
    )""",
    """CREATE TABLE IF NOT EXISTS tax_opening_lot (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        member_id INTEGER NOT NULL,
        account_id INTEGER NOT NULL,
        isin TEXT NOT NULL,
        acquired_day INTEGER NOT NULL,
        qty_u INTEGER NOT NULL,
        cost_paise INTEGER NOT NULL,
        source TEXT NOT NULL CHECK (source IN ('owner', 'upstox_pair')),
        note TEXT,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE INDEX IF NOT EXISTS tax_opening_lot_member
        ON tax_opening_lot (principal, member_id, isin)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS tax_opening_lot_request
        ON tax_opening_lot (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS tax_fmv (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        isin TEXT NOT NULL,
        fmv_u INTEGER NOT NULL,
        source TEXT NOT NULL CHECK (source IN ('owner', 'file')),
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS tax_fmv_one ON tax_fmv (principal, isin)",
    """CREATE UNIQUE INDEX IF NOT EXISTS tax_fmv_request
        ON tax_fmv (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS tax_carry (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        member_id INTEGER NOT NULL,
        loss_fy INTEGER NOT NULL,
        bucket TEXT NOT NULL CHECK (bucket IN ('stcl', 'ltcl', 'business', 'speculative')),
        paise INTEGER NOT NULL,
        source TEXT NOT NULL CHECK (source IN ('owner', 'computed')),
        note TEXT,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS tax_carry_one
        ON tax_carry (principal, member_id, loss_fy, bucket, source)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS tax_carry_request
        ON tax_carry (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS tax_day_override (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        member_id INTEGER NOT NULL,
        account_id INTEGER NOT NULL,
        isin TEXT NOT NULL,
        day INTEGER NOT NULL,
        treat TEXT NOT NULL CHECK (treat IN ('delivery')),
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS tax_day_override_one
        ON tax_day_override (principal, member_id, account_id, isin, day)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS tax_day_override_request
        ON tax_day_override (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS tax_trade_mark (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        member_id INTEGER NOT NULL,
        account_id INTEGER NOT NULL,
        isin TEXT NOT NULL,
        day INTEGER NOT NULL,
        qty_u INTEGER NOT NULL,
        price_u INTEGER NOT NULL,
        mark TEXT NOT NULL CHECK (mark IN ('buyback')),
        trade_id TEXT,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE INDEX IF NOT EXISTS tax_trade_mark_member
        ON tax_trade_mark (principal, member_id, isin, day)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS tax_trade_mark_request
        ON tax_trade_mark (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS ca_event (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        isin TEXT NOT NULL,
        kind TEXT NOT NULL,
        ex_day INTEGER NOT NULL,
        amount_u INTEGER,
        ratio_num INTEGER,
        ratio_den INTEGER,
        details TEXT,
        raw_hash TEXT NOT NULL,
        read_at INTEGER NOT NULL,
        gone_at INTEGER
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS ca_event_hash ON ca_event (raw_hash)",
    "CREATE INDEX IF NOT EXISTS ca_event_isin ON ca_event (isin, ex_day)",
    "CREATE INDEX IF NOT EXISTS ca_event_day ON ca_event (ex_day)",
    """CREATE TABLE IF NOT EXISTS ca_read (
        isin TEXT PRIMARY KEY,
        read_at INTEGER,
        state TEXT NOT NULL,
        note TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS ca_decision (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        event_id INTEGER NOT NULL,
        scope TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('applied', 'dismissed')),
        ratio_num INTEGER,
        ratio_den INTEGER,
        activity_id INTEGER,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS ca_decision_one ON ca_decision (principal, event_id, scope)",
    """CREATE UNIQUE INDEX IF NOT EXISTS ca_decision_request
        ON ca_decision (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS dividend_line (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        member_id INTEGER NOT NULL,
        account_id INTEGER NOT NULL,
        isin TEXT NOT NULL,
        event_id INTEGER,
        activity_id INTEGER,
        fy INTEGER NOT NULL,
        ex_day INTEGER NOT NULL,
        qty_u INTEGER NOT NULL,
        expected_paise INTEGER NOT NULL,
        state TEXT NOT NULL DEFAULT 'expected'
            CHECK (state IN ('expected', 'confirmed', 'not_received')),
        credited_paise INTEGER,
        tds_paise INTEGER,
        credited_day INTEGER,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS dividend_line_one
        ON dividend_line (principal, account_id, event_id) WHERE event_id IS NOT NULL""",
    "CREATE INDEX IF NOT EXISTS dividend_line_year ON dividend_line (principal, member_id, fy)",
    """CREATE UNIQUE INDEX IF NOT EXISTS dividend_line_request
        ON dividend_line (principal, request_id) WHERE request_id IS NOT NULL""",
    """CREATE TABLE IF NOT EXISTS goal (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        member_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        name_alt TEXT,
        target_paise INTEGER NOT NULL,
        target_day INTEGER NOT NULL,
        rate_bp INTEGER NOT NULL,
        tab_ids TEXT NOT NULL DEFAULT '[]',
        fixed_paise INTEGER,
        archived INTEGER NOT NULL DEFAULT 0,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS goal_principal ON goal (principal, archived, id)",
    """CREATE UNIQUE INDEX IF NOT EXISTS goal_request
        ON goal (principal, request_id) WHERE request_id IS NOT NULL""",
)
#: How an account counts for tax, and where an empty mode comes from: the row's own kind.
TAX_MODE_DDL = "TEXT CHECK (tax_mode IN ('reports', 'ledger', 'none'))"
TAX_MODE_BACKFILL = (
    "UPDATE account SET tax_mode = CASE WHEN kind = 'upstox' THEN 'reports' ELSE 'ledger' END "
    "WHERE tax_mode IS NULL"
)


def _v5(conn: Connection) -> None:
    for sql in V5:
        conn.exec_driver_sql(sql)
    if add_column(conn, "account", "tax_mode", TAX_MODE_DDL):
        conn.exec_driver_sql(TAX_MODE_BACKFILL)


def tax_mode_of(account: Mapping[str, Any]) -> str:
    """How an account counts for tax: its own mode, else the one its kind gives (the Upstox
    account by its reports, every other by its ledger), the rule the step-5 fill wrote. An account
    made after step 5 has no mode until the owner picks one, and counts the same way."""
    return account.get("tax_mode") or ("reports" if account.get("kind") == "upstox" else "ledger")


#: V6 (v0.26.0, M7.27): the ETFs the owner tagged "Equity ETF (taxed like shares)", one row per
#: ISIN (``etfs.py``). Additive: one new table, no row of any other touched. Without a row in it
#: every ETF is as it was: listed in the tax paper with its value and in no figure.
V6 = (
    """CREATE TABLE IF NOT EXISTS tax_etf (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        isin TEXT NOT NULL,
        treat TEXT NOT NULL CHECK (treat IN ('equity_etf')),
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS tax_etf_one ON tax_etf (principal, isin)",
    """CREATE UNIQUE INDEX IF NOT EXISTS tax_etf_request
        ON tax_etf (principal, request_id) WHERE request_id IS NOT NULL""",
)


def _v6(conn: Connection) -> None:
    for sql in V6:
        conn.exec_driver_sql(sql)


#: V7 (v0.26.0, M7.20): futures and options in the owner's own tabs (``fo.py``). A contract once,
#: with the settlement he confirms after its expiry, and each purchase or sale of it. Additive: two
#: new tables, no row of any other touched. They are apart from ``activity`` because a tab's
#: ledger holds what is owned: it never goes short, and nothing of F&O may reach its figures.
V7 = (
    """CREATE TABLE IF NOT EXISTS fo_contract (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        exchange TEXT NOT NULL CHECK (exchange IN ('NFO', 'BFO')),
        underlying TEXT NOT NULL,
        expiry INTEGER NOT NULL,
        strike_u INTEGER NOT NULL DEFAULT 0,
        option_type TEXT NOT NULL CHECK (option_type IN ('FUT', 'CE', 'PE')),
        symbol TEXT NOT NULL,
        instrument_key TEXT,
        lot_size INTEGER NOT NULL,
        close_price_u INTEGER,
        close_day INTEGER,
        close_at INTEGER,
        settle_price_u INTEGER,
        settled_at INTEGER,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS fo_contract_one
        ON fo_contract (principal, exchange, symbol)""",
    """CREATE TABLE IF NOT EXISTS fo_entry (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        tab_id INTEGER NOT NULL,
        contract_id INTEGER NOT NULL,
        account_id INTEGER NOT NULL,
        side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
        trade_date INTEGER NOT NULL,
        lots INTEGER NOT NULL,
        qty_u INTEGER NOT NULL,
        price_u INTEGER NOT NULL,
        amount_paise INTEGER NOT NULL,
        charges_paise INTEGER NOT NULL DEFAULT 0,
        note TEXT,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS fo_entry_tab ON fo_entry (principal, tab_id, trade_date, id)",
    """CREATE UNIQUE INDEX IF NOT EXISTS fo_entry_request
        ON fo_entry (principal, request_id) WHERE request_id IS NOT NULL""",
)


def _v7(conn: Connection) -> None:
    for sql in V7:
        conn.exec_driver_sql(sql)


#: V8 (v0.26.0, M7.36): what the owner said of a share whose ISIN changed in a split
#: (``joins.py``): the same share, so that its purchases at Upstox under the old ISIN count for the
#: new one, or not. ``event_id`` is the split that explains it, ``aliased`` whether his answer put
#: the old ISIN on the asset (taken off again with it). Additive: one new table.
V8 = (
    """CREATE TABLE IF NOT EXISTS isin_join (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        principal TEXT NOT NULL,
        old_isin TEXT NOT NULL,
        new_isin TEXT NOT NULL,
        event_id INTEGER NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('joined', 'left')),
        aliased INTEGER NOT NULL DEFAULT 0,
        request_id TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS isin_join_one ON isin_join (principal, old_isin)",
    """CREATE UNIQUE INDEX IF NOT EXISTS isin_join_request
        ON isin_join (principal, request_id) WHERE request_id IS NOT NULL""",
)


def _v8(conn: Connection) -> None:
    for sql in V8:
        conn.exec_driver_sql(sql)


def _v9(conn: Connection) -> None:
    """V9 (v0.31.0, D27): the mutual funds held at Upstox in each closing record, as JSON (their
    ISIN, name, units, buying price, NAV and its day; never a folio). Empty text is a day on which
    they were not read, ``[]`` one on which none were held. Additive: one new column."""
    add_column(conn, "upstox_eod", "mutual_funds", "TEXT")


Step = tuple[int, Callable[[Connection], None]]
STEPS: tuple[Step, ...] = (
    (1, _v1),
    (2, _v2),
    (3, _v3),
    (4, _v4),
    (5, _v5),
    (6, _v6),
    (7, _v7),
    (8, _v8),
    (9, _v9),
)
LATEST = STEPS[-1][0]


class SchemaTooNew(RuntimeError):
    """portfolio.db was migrated by a newer release; this one must not write to it.

    ``str()`` is the sentence for the owner (kinds.WORDS["store_newer"]); the versions are for
    the journal and ``--status``.
    """

    WORDS = (
        "Your portfolio data was written by a newer release. Install that release again; "
        "nothing was changed."
    )

    def __init__(self, found: int, known: int):
        self.found, self.known = found, known
        self.cause = f"file version {found}, this release knows up to {known}"
        super().__init__(self.WORDS)


def version(conn: Connection) -> int:
    return int(conn.exec_driver_sql("PRAGMA user_version").scalar() or 0)


def columns(conn: Connection, table: str) -> set[str]:
    return {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}


def add_column(conn: Connection, table: str, column: str, ddl: str) -> bool:
    """``ALTER TABLE table ADD COLUMN column ddl`` unless the column is there; True if added."""
    if column in columns(conn, table):
        return False
    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    return True


def pending(engine: Engine, steps: Sequence[Step] | None = None) -> list[int]:
    """The steps that would run, without running them; SchemaTooNew for a newer file."""
    steps = STEPS if steps is None else steps
    with engine.connect() as conn:
        found = version(conn)
    known = steps[-1][0]
    if found > known:
        raise SchemaTooNew(found, known)
    return [number for number, _ in steps if number > found]


def migrate(engine: Engine, steps: Sequence[Step] | None = None) -> list[int]:
    """Run every step the file lacks, each in its own IMMEDIATE transaction; the steps run."""
    steps = STEPS if steps is None else steps
    done = []
    writer = engine.execution_options(**{IMMEDIATE: True})
    for number in pending(engine, steps):
        step = dict(steps)[number]
        with writer.begin() as conn:
            if version(conn) >= number:  # another opener got here first
                continue
            step(conn)
            conn.exec_driver_sql(f"PRAGMA user_version = {int(number)}")
        done.append(number)
    return done


# ---- first-start seeds ---------------------------------------------------------------------
ME = "Me"
UPSTOX_NAME = "Upstox"


def seed(conn: Connection, principal: str, now: int) -> list[str]:
    """Make the rows a new portfolio starts with; only what is missing, in one transaction.

    Member "Me" when the principal has no member at all; the Upstox account when no account is
    the system one (it belongs to the first member); the Upstox tab, first, when no tab is the
    system one. Returns what it made. Call inside an IMMEDIATE transaction.
    """
    made = []
    member = conn.exec_driver_sql(
        "SELECT id FROM member WHERE principal = ? ORDER BY id LIMIT 1", (principal,)
    ).scalar()
    if member is None:
        member = conn.exec_driver_sql(
            "INSERT INTO member (principal, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (principal, ME, now, now),
        ).lastrowid
        made.append("member")
    if not conn.exec_driver_sql(
        "SELECT 1 FROM account WHERE principal = ? AND system = 1", (principal,)
    ).first():
        conn.exec_driver_sql(
            "INSERT INTO account (principal, member_id, name, kind, broker, system, created_at, "
            "updated_at) VALUES (?, ?, ?, 'upstox', ?, 1, ?, ?)",
            (principal, member, UPSTOX_NAME, UPSTOX_NAME, now, now),
        )
        made.append("account")
    if not conn.exec_driver_sql(
        "SELECT 1 FROM tab WHERE principal = ? AND system = 1", (principal,)
    ).first():
        conn.exec_driver_sql(
            "INSERT INTO tab (principal, name, kind, icon, colour, position, pinned, system, "
            "created_at, updated_at) VALUES (?, ?, 'upstox', 'landmark', 'brand', 0, 1, 1, ?, ?)",
            (principal, UPSTOX_NAME, now, now),
        )
        made.append("tab")
    return made
