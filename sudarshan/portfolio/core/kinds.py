"""The portfolio's contract (M7.19, M7.20): units, kinds, limits, fixed sentences and op names.

The one page every part of the portfolio reads on the server. Its twin on the phone is
frontend/src/sudarshan/portfolio/types.ts, and tests/test_portfolio_contract.py holds the two
together (every number, list, label, sentence and op below), so a change here that the phone does
not follow fails the build. The JSON shape of each op is in README.md and in types.ts.

Units, at every service boundary and in every store (cross-design X3):

    money        integer paise                           ``*_paise``
    quantity     integer qty_u = units x 10^6            ``qty_u``
    price        integer price_u = rupees x 10^4         ``price_u``
    percentage   Decimal string, in percent, 4 decimals  ``*_pct``, "8.0000" or "-2.5000"
    instant      epoch milliseconds                      ``*_at``
    day          integer YYYYMMDD in IST                 ``day``, ``trade_date``, ``lot_date``

A day is the session key of sudarshan.alerts.market.sessions (20261108) whether or not the
exchange traded that day: a dividend can be credited on a Sunday and a deposit mature on a
holiday, so a date the owner types is a day in the same unit as a session.

The value of a holding line (one account's quantity of one asset) is
``round(qty_u x price_u / 10^8)`` paise, half away from zero; the lines are rounded one by one
and then added, so every sum on a screen is a sum of figures on that screen (core/money.py).
"""

from __future__ import annotations

from typing import NamedTuple

# ---- units ---------------------------------------------------------------------------------
PAISE_PER_RUPEE = 100
QTY_SCALE = 1_000_000
PRICE_SCALE = 10_000
#: ``qty_u x price_u / VALUE_DIVISOR`` is paise: 10^6 x 10^4 / 100.
VALUE_DIVISOR = QTY_SCALE * PRICE_SCALE // PAISE_PER_RUPEE
#: Decimals of a percentage string.
PCT_DECIMALS = 4
#: At most this many units of one holding, so qty_u stays below 2^53 as a browser number.
MAX_UNITS = 1_000_000_000
MAX_QTY_U = MAX_UNITS * QTY_SCALE
#: Largest price_u (rupees 10^9 a unit) and largest sum of paise a figure may reach (rupees
#: 10^13): both below 2^53, so the browser adds them as numbers and only multiplies with BigInt.
MAX_PRICE_U = 10**13
MAX_PAISE = 10**15

# ---- limits the forms and the service share ------------------------------------------------
MAX_TABS = 50
TAB_NAME_MAX = 40
NAME_MAX = 80
NOTE_MAX = 500
TAGS_MAX = 10
TAG_MAX = 30
#: A manual value or a mutual-fund NAV older than this is marked Old (per tab, 7 to 365 days).
MANUAL_OLD_DAYS = 30
MANUAL_OLD_DAYS_MIN = 7
MANUAL_OLD_DAYS_MAX = 365
#: A NAV more than this many business days behind the last trading day is marked Old.
NAV_OLD_BUSINESS_DAYS = 3
#: XIRR is shown when the valuation day is at least this many days after the first flow.
XIRR_MIN_DAYS = 365
#: A closing record older than this many trading days is frozen (the settle leaves it alone).
FROZEN_AFTER_TRADING_DAYS = 3
PREVIEW_KEEP_HOURS = 24
JOB_KEEP_DAYS = 400
#: Page sizes a screen can rely on: entries (the default and the most), fund search results, rows
#: an import preview lists, days of the Upstox tab's history.
ACTIVITIES_PAGE = 100
ACTIVITIES_PAGE_MAX = 500
MF_SEARCH_MAX = 20
IMPORT_PREVIEW_ROWS = 500
UPSTOX_HISTORY_DAYS = 400
#: The money features (design p7): goals a member may keep; the trading days beta, correlation and
#: the risk figures rest on, and the fewest they are shown from; the calendar's reach back and on.
GOALS_MAX = 20
#: The largest target a goal may have: Rs 1,000 crore. A larger one is a slip of the finger
#: (extra zeros), and is refused at save with a sentence.
GOAL_TARGET_MAX_PAISE = 10**12
STAT_DAYS = 60
STAT_MIN_DAYS = 20
CALENDAR_PAST_DAYS = 90
CALENDAR_NEXT_DAYS = 180

# ---- the service and its bridge (cross-design X2, X9, P19) ---------------------------------
LOCAL_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = 5583
API_PREFIX = "/sudarshan/portfolio/api"
#: One sealed request. The seal is a Fernet token, which is base64, so it is a third larger than
#: the JSON inside it: a file of IMPORT_MAX_FILE_BYTES sent as text seals to 1.2 to 1.5 MiB (rows
#: plain, or every field quoted). The import route's limit stays 2 MiB, which holds it with room. The service never reads more than this off the wire.
API_MAX_BYTES = 64 * 1024
IMPORT_MAX_BYTES = 2 * 1024 * 1024
IMPORT_MAX_FILE_BYTES = 900_000
IMPORT_MAX_ROWS = 5_000
#: Requests a minute the bridge allows. The upstox ops count as reads; a dry run has its own.
LIMITS_PER_MIN = {"read": 120, "write": 60, "import": 10, "dry_run": 120}
#: Seconds the bridge waits for the service. Writes are never retried.
TIMEOUTS_S = {"read": 3, "write": 6, "import": 15, "upstox": 12}

# ---- kinds ---------------------------------------------------------------------------------
ACTIVITY_KINDS = (
    "BUY",
    "SELL",
    "DIVIDEND",
    "INTEREST",
    "FEE",
    "TRANSFER",
    "SPLIT",
    "BONUS",
    "RIGHTS",
)
ACTIVITY_KIND_LABELS = {
    "BUY": "Buy",
    "SELL": "Sell",
    "DIVIDEND": "Dividend",
    "INTEREST": "Interest",
    "FEE": "Fee",
    "TRANSFER": "Transfer",
    "SPLIT": "Split",
    "BONUS": "Bonus",
    "RIGHTS": "Rights",
}
ACTIVITY_STATUSES = ("posted", "draft")
ACTIVITY_SOURCES = ("manual", "import")

#: The parts of a charges breakdown; each is a ``<part>_paise`` key and together they add up to
#: the entry's charges.
CHARGE_PARTS = ("brokerage", "stt", "exchange", "sebi", "stamp", "gst", "dp", "other")

ASSET_KINDS = ("listed", "mf", "manual", "liability")
#: A holding row is never a liability: those are balances, kept outside every return figure.
HOLDING_KINDS = ("listed", "mf", "manual")
MCAPS = ("large", "mid", "small")

ACCOUNT_KINDS = ("demat", "bank", "mf_folio", "physical", "upstox", "other")
ACCOUNT_KIND_LABELS = {
    "demat": "Demat account",
    "bank": "Bank",
    "mf_folio": "Mutual fund folio",
    "physical": "Held physically",
    "upstox": "Upstox",
    "other": "Other",
}

TAB_KINDS = (
    "upstox",
    "stocks",
    "mf",
    "mixed",
    "gold",
    "cash",
    "real_estate",
    "esop",
    "crypto",
    "other",
)
TAB_KIND_LABELS = {
    "upstox": "Upstox",
    "stocks": "Stocks and ETFs",
    "mf": "Mutual funds",
    "mixed": "Mixed",
    "gold": "Gold and silver",
    "cash": "FD and cash",
    "real_estate": "Real estate",
    "esop": "ESOP and unlisted",
    "crypto": "Crypto",
    "other": "Other",
}
TAB_ICONS = ("briefcase", "chart", "landmark", "coins", "home", "gem", "wallet", "target")
#: Decoration only (the D tokens brand, gold, info and neutral); never the only sign of anything.
TAB_COLOURS = ("brand", "gold", "info", "neutral")

ASSET_CLASSES = (
    "equity",
    "mf_equity",
    "mf_debt",
    "mf_hybrid",
    "mf_other",
    "gold",
    "cash",
    "bonds",
    "real_estate",
    "esop",
    "crypto",
    "other",
)
ASSET_CLASS_LABELS = {
    "equity": "Equity",
    "mf_equity": "MF equity",
    "mf_debt": "MF debt",
    "mf_hybrid": "MF hybrid",
    "mf_other": "MF other",
    "gold": "Gold and silver",
    "cash": "FD and cash",
    "bonds": "Bonds",
    "real_estate": "Real estate",
    "esop": "ESOP and unlisted",
    "crypto": "Crypto",
    "other": "Other",
}

#: Where a price came from, and what it is: the last trade, the official close or a fund's NAV.
PRICE_SOURCES = ("feed", "quote", "amfi", "manual")
PRICE_BASES = ("last", "close", "nav", "manual")

IMPORT_FORMATS = ("generic", "zerodha", "trendlyne", "tradingview")
#: How a Trendlyne or TradingView file writes a day in numbers, when the owner has to say
#: (v0.26.0 review): the day first (31/12/2026) or the month first (12/31/2026).
IMPORT_DATE_ORDERS = ("dmy", "mdy")
#: How the bridge sends a file that is not text: an Excel workbook, as base64 (v0.26.0). At the
#: import limit of 900,000 bytes it seals to about 1.6 MB, under ``IMPORT_MAX_BYTES``.
IMPORT_BASE64 = "base64"
IMPORT_STATUSES = ("preview", "committed", "discarded", "undone")
#: The ``action`` column of the generic CSV. TRANSFER (between two accounts of the tab) is an
#: addition to the design's list, so that an export read back gives the same ledger (vector I7).
IMPORT_ACTIONS = (
    "BUY",
    "SELL",
    "DIVIDEND",
    "INTEREST",
    "FEE",
    "SPLIT",
    "BONUS",
    "RIGHTS",
    "TRANSFER_IN",
    "TRANSFER_OUT",
    "TRANSFER",
)
IMPORT_ROW_STATUSES = ("new", "dup", "bad")

#: What a Today figure can be. ``ok``: a number; ``unknown``: the previous close is not known yet;
#: ``pending``: a fund's NAV for today is not published yet; ``none``: a value kept by hand.
TODAY_STATES = ("ok", "unknown", "pending", "none")
#: What the service tells the phone to do with a holding (``unknown`` is the phone's to find).
TODAY_MODES = ("ok", "pending", "none")
FRESHNESS_STATES = ("fresh", "old")
#: The return a tab shows: XIRR; the absolute return with a date (XIRR appears after a year); or
#: nothing (no purchase or no value).
XIRR_STATES = ("shown", "later", "none")
BENCHMARKS = ("nifty50", "nifty500")
BENCHMARK_LABELS = {"nifty50": "NIFTY 50", "nifty500": "NIFTY 500"}

#: Futures and options in the owner's own tabs (M7.20, v0.26.0): the exchanges whose contracts can
#: be entered, what a contract is, and the most lots of one entry.
FO_EXCHANGES = ("NFO", "BFO")
FO_KINDS = ("FUT", "CE", "PE")
FO_LOTS_MAX = 10_000

JOB_NAMES = (
    "eod",
    "settle",
    "nav_fetch",
    "nav_settle",
    "benchmark",
    "resolve",
    "reports",
    "corporate_actions",
)
JOB_STATUSES = ("ok", "late", "failed", "skipped")

# ---- the money features of phase P7: tax, insights, goals ------------------------------------
#: What a tax input is (one op writes the seven small tables, ``kind`` checked against this list;
#: ``account_mode`` sets how an account of the owner's own counts, owner decision 9; ``equity_etf``
#: is his tag on an ETF, "Equity ETF (taxed like shares)", v0.26.0),
#: how an account counts for tax, and the schedules the tax CSV gives. The buckets, methods and
#: readings are the tax core's (sudarshan/tax: model.BUCKETS and the rule rows); a test holds the
#: two copies together once both are in the tree.
TAX_INPUT_KINDS = (
    "opening_lot",
    "fmv",
    "carry",
    "day_override",
    "trade_mark",
    "settings",
    "account_mode",
    "equity_etf",
)
TAX_MODES = ("reports", "ledger", "none")
TAX_SCHEDULES = ("capital_gains", "business", "losses", "dividends")
CARRY_BUCKETS = ("stcl", "ltcl", "business", "speculative")
TURNOVER_METHODS = ("abs_pnl", "abs_pnl_plus_sale_premium")
EXEMPT_ORDERS = ("highest_rate_first", "chronological")
LT_BOUNDARIES = ("after_anniversary", "on_anniversary")
#: Corporate actions as Upstox names them, the owner's decision on one, a dividend line's state.
CA_KINDS = ("dividend", "bonus", "split", "rights")
CA_DECISIONS = ("applied", "dismissed")
DIVIDEND_STATES = ("expected", "confirmed", "not_received")
#: The views a tab exports, and the owner's settings of the risk view.
EXPORT_VIEWS = ("holdings", "activity", "performance", "allocation", "income")
SETTING_KEYS = (
    "risk_free_bp",
    "max_holding_pct",
    "max_sector_pct",
    "monthly_expenses_paise",
    "months_target",
    # The own tabs that list the Upstox account's shares too, by id (v0.26.0 review): only
    # their shares are counted once with the account's. None until the owner names one.
    "upstox_same_tabs",
    # The own tabs whose mutual-fund units are in other folios than Upstox's, by id (D27): only
    # there is a fund held on both sides added; in every other tab it is counted once.
    "upstox_other_fund_tabs",
)
#: The phase's three switches, each off in code; a release turns one on through
#: ops/deploy/openalgo-env.conf (amendment P2). Off, every op it covers answers "not ready" and the
#: phone shows that view's stub, none of its jobs runs and nothing is read from Upstox for it.
SWITCH_NAMES = ("tax", "insights", "goals")
SWITCH_ENV = {
    "tax": "SUDARSHAN_TAX",
    "insights": "SUDARSHAN_PORTFOLIO_INSIGHTS",
    "goals": "SUDARSHAN_PORTFOLIO_GOALS",
}
SWITCHED_OPS = {
    "tax": (
        "tax_get",
        "tax_inputs",
        "tax_input_set",
        "tax_input_delete",
        "tax_csv",
        "report_csv",
        "tax_pack",
    ),
    "insights": (
        "ca_list",
        "ca_decide",
        "ca_join",
        "dividends",
        "dividend_set",
        "calendar",
        "risk",
        "settings_get",
        "settings_set",
        "ex_dates",
        "splits",  # M10.2
    ),
    "goals": ("goals_list", "goal_create", "goal_update", "export_pdf"),
}
SWITCHED_JOBS = {"insights": ("corporate_actions",)}
#: The switch an op of the phase waits for; an op not named here is on whenever the portfolio is.
SWITCH_OF = {name: switch for switch, names in SWITCHED_OPS.items() for name in names}

# ---- layout (M7.25) ------------------------------------------------------------------------
WIDGETS = (
    "summary",
    "today",
    "holdings",
    "movers",
    "allocation",
    "history",
    "performance",
    "income",
    "notes",
)
HOLDING_COLUMNS = ("name", "quantity", "avg_cost", "price", "today", "value", "gain", "weight")
SORTS = ("value", "today_pct", "gain_pct", "weight", "name")
GROUPS = ("none", "account", "class", "sector", "tag")
ALLOCATION_BY = ("class", "sector", "mcap", "account", "member", "tag")
HELD_FILTERS = ("over", "under")
LAYOUT_VERSION = 1

# ---- the Upstox tab ------------------------------------------------------------------------
#: The parts of the Upstox reader. The first five are the Upstox tab's (``funds`` is the money of
#: the trading account, ``mutual_funds`` the fund units held there, D27); ``orders`` and
#: ``trades`` (P3, cross-design Y5) are read for the family and the journal and are not shown on
#: the portfolio page, so the owner's ``upstox_book`` asks for ``UPSTOX_PAGE_PARTS`` only.
UPSTOX_PARTS = ("holdings", "positions", "mtf", "funds", "mutual_funds", "orders", "trades")
UPSTOX_PAGE_PARTS = ("holdings", "positions", "mtf", "funds", "mutual_funds")
#: The segments Upstox's trade history and trade-wise P&L reports are kept by (M7.6, M7.7); the
#: P&L report has no MF.
REPORT_SEGMENTS = ("EQ", "FO", "COM", "CD", "MF")
#: The two reports kept per financial year and segment.
REPORT_KINDS = ("trades", "pnl")
#: Upstox gives the reports for the last three financial years only.
REPORT_YEARS = 3
#: A report's state in the cache: ``ok`` (complete), ``partial`` (more pages to read),
#: ``reading`` (a read is on its way), ``unavailable`` (nothing read yet and the last try failed).
REPORT_STATES = ("ok", "partial", "reading", "unavailable")
#: ``ok`` a read that succeeded; ``stale`` the last figures kept, the note says why; ``unavailable``
#: nothing read yet, the note says why.
PART_STATES = ("ok", "stale", "unavailable")

# ---- answers -------------------------------------------------------------------------------
#: A switched-off portfolio is not an error: every op answers ``enabled: false`` (WORDS["off"]).
#: ``not_ready`` the op is not built yet; ``bad_request`` the arguments are wrong; ``not_found``
#: the thing is gone; ``version_conflict`` it changed on another screen; ``refused`` the ledger or
#: a rule says no (the message says why, ``entry_id`` names the entry in the way); ``unavailable``
#: the record or Upstox could not be used just now. The bridge adds ``not_confirmed`` (a write
#: was sent and no answer came back), ``unauthorized``, ``forbidden`` and ``rate_limited``.
ERROR_CODES = (
    "not_ready",
    "bad_request",
    "not_found",
    "version_conflict",
    "refused",
    "unavailable",
    "not_confirmed",
    "unauthorized",
    "forbidden",
    "rate_limited",
)
#: The HTTP status the bridge gives each code. The phone reads the code, never the status.
ERROR_STATUS = {
    "not_ready": 501,
    "bad_request": 400,
    "not_found": 404,
    "version_conflict": 409,
    "refused": 422,
    "unavailable": 503,
    "not_confirmed": 504,
    "unauthorized": 401,
    "forbidden": 403,
    "rate_limited": 429,
}

#: The sentences the bridge, the service and the phone say word for word. Anything that depends
#: on a number or a name is built where the number is known; these do not.
WORDS = {
    "off": "The portfolio is switched off on the server.",
    "not_ready": "This part of the portfolio is not ready yet.",
    "not_answering": (
        "The portfolio service is not answering. Your entries are safe; try again in a minute."
    ),
    "not_confirmed": "Not confirmed: open the tab to see whether it was saved.",
    "version_conflict": (
        "This tab was changed on another screen. Nothing was saved; open it again and repeat "
        "the change."
    ),
    "version_conflict_item": (
        "This item was changed on another screen. Nothing was saved; open it again and repeat "
        "the change."
    ),
    "store_failed": (
        "Your portfolio data could not be opened. Nothing was changed; check the service on "
        "the server."
    ),
    "store_newer": (
        "Your portfolio data was written by a newer release. Install that release again; "
        "nothing was changed."
    ),
    "future_date": "A date after today can be saved as a draft only.",
    "tab_limit": "A portfolio can have up to 50 tabs. Archive one you no longer use.",
    "import_too_big": (
        "This file is larger than 900 KB. Download it in shorter date ranges and import each part."
    ),
    "whole_shares": "Shares are whole numbers.",
    "forbidden": "Only the account owner can use the portfolio.",
    "unauthorized": "Your session has ended. Log in again.",
    "rate_limited": "Too many requests. Wait a minute, then try again.",
    "tax_reading": (
        "The tax working paper needs Upstox's trade history for this year. It is being read; "
        "this takes a moment."
    ),
    "tax_years": "Upstox keeps the last three financial years only.",
}

#: How an op's query string is read: a whole number, a day (YYYYMMDD), text, a comma-separated
#: list of whole numbers, a comma-separated list of text.
QUERY_TYPES = ("int", "day", "str", "ints", "strs", "bool")


class OpSpec(NamedTuple):
    """One op of the sealed local API and the bridge route that carries it.

    ``cls`` picks the bridge's limiter and timeout: read, write, import or upstox. ``query`` names
    the query-string arguments of a GET and how each is read; every other argument comes from the
    JSON body, and the ``<id>`` in the route is the argument ``id``. ``upload``: the bridge takes
    a multipart file and passes its text on. ``download``: the answer is a file.
    """

    name: str
    method: str
    route: str
    cls: str
    query: tuple[tuple[str, str], ...] = ()
    upload: bool = False
    download: bool = False


OPS = (
    OpSpec("state", "GET", "/state", "read"),
    OpSpec("summary", "GET", "/summary", "read"),
    OpSpec("tab_create", "POST", "/tabs", "write"),
    OpSpec(
        "tab_get",
        "GET",
        "/tabs/<id>",
        "read",
        query=(
            ("as_of", "day"),
            ("view", "int"),
            ("accounts", "ints"),
            ("classes", "strs"),
            ("tags", "strs"),
            ("held", "str"),
        ),
    ),
    OpSpec("tab_update", "PATCH", "/tabs/<id>", "write"),
    OpSpec("tab_delete", "DELETE", "/tabs/<id>", "write"),
    OpSpec(
        "activities_list",
        "GET",
        "/tabs/<id>/activities",
        "read",
        query=(("before", "str"), ("limit", "int"), ("asset", "int")),
    ),
    OpSpec("activity_create", "POST", "/tabs/<id>/activities", "write"),
    OpSpec("activity_update", "PATCH", "/activities/<id>", "write"),
    OpSpec("activity_delete", "DELETE", "/activities/<id>", "write"),
    OpSpec("asset_create", "POST", "/assets", "write"),
    OpSpec("asset_update", "PATCH", "/assets/<id>", "write"),
    OpSpec("price_point_set", "POST", "/assets/<id>/prices", "write"),
    OpSpec("loan_move", "POST", "/assets/<id>/tab", "write"),
    OpSpec("mf_search", "GET", "/mf/search", "read", query=(("q", "str"), ("limit", "int"))),
    OpSpec("account_create", "POST", "/accounts", "write"),
    OpSpec("account_update", "PATCH", "/accounts/<id>", "write"),
    OpSpec("member_create", "POST", "/members", "write"),
    OpSpec("member_update", "PATCH", "/members/<id>", "write"),
    OpSpec("import_preview", "POST", "/tabs/<id>/imports", "import", upload=True),
    OpSpec("import_commit", "POST", "/imports/<id>/commit", "write"),
    OpSpec("import_discard", "DELETE", "/imports/<id>", "write"),
    OpSpec(
        "export_csv",
        "GET",
        "/tabs/<id>/export.csv",
        "read",
        query=(("view", "str"),),
        download=True,
    ),
    OpSpec("performance", "GET", "/tabs/<id>/performance", "read"),
    OpSpec("layout_get", "GET", "/tabs/<id>/layout", "read"),
    OpSpec("layout_set", "PUT", "/tabs/<id>/layout", "write"),
    OpSpec("view_list", "GET", "/tabs/<id>/views", "read"),
    OpSpec("view_create", "POST", "/tabs/<id>/views", "write"),
    OpSpec("view_update", "PATCH", "/views/<id>", "write"),
    OpSpec("view_delete", "DELETE", "/views/<id>", "write"),
    OpSpec(
        "upstox_book",
        "GET",
        "/upstox",
        "upstox",
        query=(("parts", "strs"), ("max_age", "int")),
    ),
    OpSpec("upstox_history", "GET", "/upstox/history", "upstox", query=(("limit", "int"),)),
    # M7.15, the Upstox-app parity views: the owner's own, never a family op.
    OpSpec("upstox_allocation", "GET", "/upstox/allocation", "upstox", query=(("max_age", "int"),)),
    OpSpec("upstox_performance", "GET", "/upstox/performance", "upstox"),
    # M7.15 N8.1: the class and sector of one holding, the owner's own data; never a family op.
    OpSpec("upstox_classify", "PUT", "/upstox/classes", "write"),
    # M7.41: the household's net worth now, and at the newest full close; never a family op.
    OpSpec("networth", "GET", "/networth", "upstox", query=(("max_age", "int"),)),
    OpSpec("networth_close", "GET", "/networth/close", "read", query=(("member", "str"),)),
    OpSpec("report_years", "GET", "/reports/years", "upstox"),
    OpSpec(
        "report_trades",
        "GET",
        "/reports/trades",
        "upstox",
        query=(("fy", "int"), ("segment", "str"), ("force", "bool")),
    ),
    OpSpec(
        "report_pnl",
        "GET",
        "/reports/pnl",
        "upstox",
        query=(("fy", "int"), ("segment", "str"), ("force", "bool")),
    ),
    # What the owner shares with each family member and the member's privacy floor (M7.37,
    # cross-design Y6): the owner's Family page sends these, never the family process.
    OpSpec(
        "shares_list",
        "GET",
        "/family/shares",
        "read",
        query=(("tab_id", "int"), ("viewer", "str")),
    ),
    OpSpec("share_set", "PUT", "/family/shares", "write"),
    OpSpec("share_remove", "DELETE", "/family/shares", "write"),
    OpSpec("member_privacy_set", "PUT", "/family/privacy", "write"),
    # Phase P7 (registered by its contract, P0): each answers "not ready" until its lane lands and
    # while its switch is off (SWITCHED_OPS). ``member`` is the taxpayer; none is the owner.
    OpSpec("tax_get", "GET", "/tax", "read", query=(("fy", "int"), ("member", "int"))),
    OpSpec("tax_inputs", "GET", "/tax/inputs", "read", query=(("member", "int"),)),
    OpSpec("tax_input_set", "POST", "/tax/inputs", "write"),
    OpSpec("tax_input_delete", "DELETE", "/tax/inputs/<id>", "write"),
    OpSpec(
        "tax_csv",
        "GET",
        "/tax/export.csv",
        "read",
        query=(("fy", "int"), ("member", "int"), ("schedule", "str")),
        download=True,
    ),
    OpSpec(
        "report_csv",
        "GET",
        "/reports/export.csv",
        "read",
        query=(("kind", "str"), ("fy", "int"), ("segment", "str")),
        download=True,
    ),
    OpSpec(
        "ca_list",
        "GET",
        "/corporate-actions",
        "read",
        query=(("scope", "str"), ("from", "day"), ("to", "day"), ("isin", "str")),
    ),
    OpSpec("ca_decide", "POST", "/corporate-actions/<id>", "write"),
    OpSpec("ca_join", "POST", "/corporate-actions/<id>/join", "write"),
    OpSpec("dividends", "GET", "/dividends", "read", query=(("fy", "int"), ("member", "int"))),
    OpSpec("dividend_set", "POST", "/dividends/<id>", "write"),
    OpSpec("calendar", "GET", "/calendar", "read", query=(("from", "day"), ("to", "day"))),
    OpSpec("risk", "GET", "/risk", "read", query=(("tab", "int"),)),
    OpSpec("settings_get", "GET", "/settings", "read"),
    OpSpec("settings_set", "PUT", "/settings", "write"),
    OpSpec("goals_list", "GET", "/goals", "read"),
    OpSpec("goal_create", "POST", "/goals", "write"),
    OpSpec("goal_update", "PATCH", "/goals/<id>", "write"),
    OpSpec(
        "export_pdf",
        "GET",
        "/tabs/<id>/export.pdf",
        "read",
        query=(("view", "str"),),
        download=True,
    ),
    OpSpec("fo_get", "GET", "/tabs/<id>/fo", "read"),
    OpSpec("fo_add", "POST", "/tabs/<id>/fo", "write"),
    OpSpec("fo_change", "PATCH", "/fo/<id>", "write"),
    OpSpec("fo_delete", "DELETE", "/fo/<id>", "write"),
    OpSpec("fo_settle", "PUT", "/fo/contracts/<id>/settlement", "write"),
)
OP_NAMES = tuple(op.name for op in OPS)
#: A write op whose body may carry ``dry_run``: the bridge counts those against the dry-run
#: limiter instead of the write limiter, and the service changes nothing. A tax input's dry run
#: answers what the change would do to the working paper, before it is saved.
DRY_RUN_OPS = ("activity_create", "activity_update", "tax_input_set")

# ---- the other purposes of the sealed API (cross-design Y4, Y6; P1, P2, PJ) -----------------------
#: The owner's sharing ops (M7.37; cross-design Y6): which tabs each family member is given and the
#: member's privacy floor. Routes of the owner's bridge like every op above: the owner's Family
#: page sends them from his own browser, in the same action as the family service's own record, and
#: the family purpose never opens them.
SHARING_OPS = ("shares_list", "share_set", "share_remove", "member_privacy_set")
#: The only ops under the family purpose (principal ``viewer:<member id>``): reads. Anything else
#: under it answers 403 and is logged.
FAMILY_OPS = (
    "state",
    "summary",
    "tab_get",
    "performance",
    "upstox_book",
    "upstox_history",
    "shares_for_viewer",
)
#: The only ops under the journal purpose (principal ``sudarshan-journal``): account reads, and
#: the tax working paper the journal's FY pack prints (``tax_pack``, the owner's own pack).
JOURNAL_OPS = (
    "trades_day",
    "order_history",
    "historical_trades",
    "pnl_report",
    "positions",
    "holdings",
    "funds",
    "benchmark_closes",
    "tax_pack",
)
#: The only op under the screener purpose (principal ``sudarshan-screener``; M9.13, GA8.3): the
#: ex-dates of the shares whose corporate actions the nightly read covers, for the screener's
#: "days to ex-date" line. Public facts (``ca_event``) and no account figure; it waits for the
#: insights switch, as the read that fills it does.
SCREENER_OPS = ("ex_dates",)
#: The only op under the market alerts' purpose (principal ``sudarshan-alerts``; M10.2): the splits
#: and bonuses the same nightly read keeps, public facts as well (``ops/split_ops.py``).
ALERTS_OPS = ("splits",)
FAMILY_PRINCIPAL_PREFIX = "viewer:"
JOURNAL_PRINCIPAL = "sudarshan-journal"
SCREENER_PRINCIPAL = "sudarshan-screener"
ALERTS_PRINCIPAL = "sudarshan-alerts"  # M10.2
#: A tab share's level: ``view`` shows what the member's privacy allows; ``restricted`` shows no
#: figures at all (symbols, names and directions only).
SHARE_LEVELS = ("view", "restricted")
#: The four categories of a member's privacy (family design 3.1; Y24).
PRIVACY_CATEGORIES = ("pnl", "qty", "funds", "orders")
SERVICE_OP_NAMES = tuple(
    dict.fromkeys((*OP_NAMES, *FAMILY_OPS, *JOURNAL_OPS, *SCREENER_OPS, *ALERTS_OPS))
)

# ---- what types.ts repeats -----------------------------------------------------------------
#: The numbers, lists, labels, strings and sentences the phone's types.ts carries a copy of, by
#: their name there (the test compares each one).
SHARED_NUMBERS = {
    "PAISE_PER_RUPEE": PAISE_PER_RUPEE,
    "QTY_SCALE": QTY_SCALE,
    "PRICE_SCALE": PRICE_SCALE,
    "VALUE_DIVISOR": VALUE_DIVISOR,
    "PCT_DECIMALS": PCT_DECIMALS,
    "MAX_UNITS": MAX_UNITS,
    "MAX_QTY_U": MAX_QTY_U,
    "MAX_PRICE_U": MAX_PRICE_U,
    "MAX_PAISE": MAX_PAISE,
    "MAX_TABS": MAX_TABS,
    "TAB_NAME_MAX": TAB_NAME_MAX,
    "NAME_MAX": NAME_MAX,
    "NOTE_MAX": NOTE_MAX,
    "TAGS_MAX": TAGS_MAX,
    "TAG_MAX": TAG_MAX,
    "MANUAL_OLD_DAYS": MANUAL_OLD_DAYS,
    "MANUAL_OLD_DAYS_MIN": MANUAL_OLD_DAYS_MIN,
    "MANUAL_OLD_DAYS_MAX": MANUAL_OLD_DAYS_MAX,
    "ACTIVITIES_PAGE": ACTIVITIES_PAGE,
    "ACTIVITIES_PAGE_MAX": ACTIVITIES_PAGE_MAX,
    "MF_SEARCH_MAX": MF_SEARCH_MAX,
    "IMPORT_PREVIEW_ROWS": IMPORT_PREVIEW_ROWS,
    "UPSTOX_HISTORY_DAYS": UPSTOX_HISTORY_DAYS,
    "REPORT_YEARS": REPORT_YEARS,
    "NAV_OLD_BUSINESS_DAYS": NAV_OLD_BUSINESS_DAYS,
    "XIRR_MIN_DAYS": XIRR_MIN_DAYS,
    "IMPORT_MAX_FILE_BYTES": IMPORT_MAX_FILE_BYTES,
    "IMPORT_MAX_ROWS": IMPORT_MAX_ROWS,
    "LAYOUT_VERSION": LAYOUT_VERSION,
    "GOALS_MAX": GOALS_MAX,
    "GOAL_TARGET_MAX_PAISE": GOAL_TARGET_MAX_PAISE,
    "STAT_DAYS": STAT_DAYS,
    "STAT_MIN_DAYS": STAT_MIN_DAYS,
    "CALENDAR_PAST_DAYS": CALENDAR_PAST_DAYS,
    "CALENDAR_NEXT_DAYS": CALENDAR_NEXT_DAYS,
    "FO_LOTS_MAX": FO_LOTS_MAX,
}
SHARED_LISTS = {
    "ACTIVITY_KINDS": ACTIVITY_KINDS,
    "ACTIVITY_STATUSES": ACTIVITY_STATUSES,
    "ACTIVITY_SOURCES": ACTIVITY_SOURCES,
    "CHARGE_PARTS": CHARGE_PARTS,
    "ASSET_KINDS": ASSET_KINDS,
    "HOLDING_KINDS": HOLDING_KINDS,
    "MCAPS": MCAPS,
    "ACCOUNT_KINDS": ACCOUNT_KINDS,
    "TAB_KINDS": TAB_KINDS,
    "TAB_ICONS": TAB_ICONS,
    "TAB_COLOURS": TAB_COLOURS,
    "ASSET_CLASSES": ASSET_CLASSES,
    "PRICE_SOURCES": PRICE_SOURCES,
    "PRICE_BASES": PRICE_BASES,
    "IMPORT_FORMATS": IMPORT_FORMATS,
    "IMPORT_DATE_ORDERS": IMPORT_DATE_ORDERS,
    "IMPORT_STATUSES": IMPORT_STATUSES,
    "IMPORT_ACTIONS": IMPORT_ACTIONS,
    "IMPORT_ROW_STATUSES": IMPORT_ROW_STATUSES,
    "TODAY_STATES": TODAY_STATES,
    "TODAY_MODES": TODAY_MODES,
    "FRESHNESS_STATES": FRESHNESS_STATES,
    "XIRR_STATES": XIRR_STATES,
    "BENCHMARKS": BENCHMARKS,
    "JOB_NAMES": JOB_NAMES,
    "JOB_STATUSES": JOB_STATUSES,
    "WIDGETS": WIDGETS,
    "HOLDING_COLUMNS": HOLDING_COLUMNS,
    "SORTS": SORTS,
    "GROUPS": GROUPS,
    "ALLOCATION_BY": ALLOCATION_BY,
    "HELD_FILTERS": HELD_FILTERS,
    "UPSTOX_PARTS": UPSTOX_PARTS,
    "REPORT_SEGMENTS": REPORT_SEGMENTS,
    "REPORT_KINDS": REPORT_KINDS,
    "REPORT_STATES": REPORT_STATES,
    "PART_STATES": PART_STATES,
    "ERROR_CODES": ERROR_CODES,
    "QUERY_TYPES": QUERY_TYPES,
    "SHARE_LEVELS": SHARE_LEVELS,
    "PRIVACY_CATEGORIES": PRIVACY_CATEGORIES,
    "TAX_INPUT_KINDS": TAX_INPUT_KINDS,
    "TAX_MODES": TAX_MODES,
    "TAX_SCHEDULES": TAX_SCHEDULES,
    "CARRY_BUCKETS": CARRY_BUCKETS,
    "TURNOVER_METHODS": TURNOVER_METHODS,
    "EXEMPT_ORDERS": EXEMPT_ORDERS,
    "LT_BOUNDARIES": LT_BOUNDARIES,
    "CA_KINDS": CA_KINDS,
    "CA_DECISIONS": CA_DECISIONS,
    "DIVIDEND_STATES": DIVIDEND_STATES,
    "EXPORT_VIEWS": EXPORT_VIEWS,
    "SETTING_KEYS": SETTING_KEYS,
    "SWITCH_NAMES": SWITCH_NAMES,
    "FO_EXCHANGES": FO_EXCHANGES,
    "FO_KINDS": FO_KINDS,
}
#: The owner's choice on an ETF, word for word wherever it is offered (v0.26.0; the tax core's
#: ``words.EQUITY_ETF``, and a test holds the two together).
EQUITY_ETF_LABEL = "Equity ETF (taxed like shares)"
SHARED_STRINGS = {"API_PREFIX": API_PREFIX, "EQUITY_ETF_LABEL": EQUITY_ETF_LABEL}
SHARED_LABELS = {
    "ACTIVITY_KIND_LABELS": ACTIVITY_KIND_LABELS,
    "ACCOUNT_KIND_LABELS": ACCOUNT_KIND_LABELS,
    "TAB_KIND_LABELS": TAB_KIND_LABELS,
    "ASSET_CLASS_LABELS": ASSET_CLASS_LABELS,
    "BENCHMARK_LABELS": BENCHMARK_LABELS,
    "WORDS": WORDS,
}
