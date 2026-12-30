"""The family service's contract (P6 F0; M2.6, M2.7): its doors, routes, ops, shapes and codes.

The one page every part of the family view reads: the service itself (``sudarshan-family`` on
127.0.0.1:5585), OpenAlgo's owner bridge, the alerts' nudges and the phone. Its twin on the phone
is ``frontend/src/sudarshan/family/types.ts``, generated from this file by ``gentypes.py`` (run
``python -m sudarshan.family.gentypes``); a test fails when the two differ. Nothing here does I/O,
and no sentence a person reads is written here: those live in ``words.py``, by the keys in
``WORD_KEYS``.

One listener, four doors:

    viewer  /family/api/<route>   a family phone, through nginx: the session cookie on every
                                  route but the public ones, and the CSRF header (the CSRF
                                  cookie's value) on every request that is not a GET. Any answer
                                  sets the CSRF cookie when the request had none, so a page reads
                                  ``GET /me`` once before it signs in or joins.
            /family/ws            the phone's WebSocket: a GET with Upgrade, the cookie checked
                                  at the handshake; closed with 4401 when the session ends
    admin   POST /v1/admin/<op>   OpenAlgo's owner bridge: the body is one Fernet token sealed
                                  for <op> under ``sudarshan/family/admin/v1``, principal
                                  ``owner``; the op in the path must be the op in the seal
    nudge   POST /v1/nudge        the alerts: one token sealed for ``nudge`` under
                                  ``sudarshan/family/nudge/v1``, principal ``sudarshan-alerts``
    health  GET /health           counts and states only: no name, handle, endpoint or id

and one call out, the family service's only route into OpenAlgo (lane FB serves it, F7 calls it):

    POST /sudarshan/family/internal/watchlists   one token sealed for ``watchlists`` under
                          ``sudarshan/family/internal/v1``, principal ``sudarshan-family``, with
                          1 to 50 distinct ``list_ids`` and the member they are for (``member_id``,
                          ``role``), at most 4 KiB; the answer names each list OpenAlgo's own note
                          says the owner shared with that member or role, with its ``created_at``
                          (OpenAlgo reuses a deleted list's id, so a share is tied to the id and the
                          ``created_at`` together), and every other id as gone (F7, review M3)

    POST /sudarshan/family/internal/<part>       the same door, key and principal for each of
                          ``INTERNAL_PARTS``: what the owner switched on for one member
                          (``MEMBER_KINDS``). OpenAlgo answers a part only while its own note says
                          the owner switched it on for that member, at the level it says, and
                          with the fields of the part's record alone

The sealed doors and /health refuse a request that carries any header in ``FORWARDED_HEADERS`` with
404: nginx sets them, and nothing it forwards may reach those doors. OpenAlgo's internal route
refuses the same list (review L7).

Every answer is an envelope: ``{"status": "success", "data": ...}`` or ``{"status": "error",
"code": ..., "message": ..., "field": ...}`` with the message in the reader's words. Switched off,
every viewer route answers 503 ``off``, and every admin op ``{"enabled": false, "message": ...}``
(the ``Off`` record) in place of its own answer.

Units: instants are epoch milliseconds (``*_at``), a day is YYYYMMDD. Fields are written
``name:type`` or ``name?:type`` (optional), separated by commas. A type is a primitive
(``string``, ``int``, ``number``, ``bool``, or ``json`` for any JSON value), an enum or a record
of this file, with ``[]`` for a list and ``|null`` for a value that may be empty. A GET or DELETE
reads its fields from the path and query string; every other method from the JSON body. A
``<name>`` in a route is the request field of that name.

The data shapes (``Book``, ``Summary``, ``Portfolio``) carry the portfolio service's rows as
``json`` after the member's mask: the lanes that serve them (F5 to F7) narrow them here.
"""

from __future__ import annotations

from typing import NamedTuple

# ---- the service ------------------------------------------------------------------------------
SERVICE = "sudarshan-family"
#: The Unix account it runs as: not in the group ``sudarshan``, so it reads no owner secret.
ACCOUNT = "sudarshan-family"
PORT = 5585
SWITCH_ENV = "SUDARSHAN_FAMILY"
VIEWER_PREFIX = "/family/api"
WS_PATH = "/family/ws"
ADMIN_PREFIX = "/v1/admin/"
NUDGE_PATH = "/v1/nudge"
HEALTH_PATH = "/health"
#: Headers nginx sets: their presence on a sealed door or /health answers 404. L7 (feat/family-c):
#: the five OpenAlgo's internal route refuses, one list for both (the bridge reads this one).
FORWARDED_HEADERS = ("X-Forwarded-For", "X-Real-IP", "Forwarded", "X-Forwarded-Proto",
                     "X-Forwarded-Host")  # fmt: skip
COOKIE = "__Host-sudarshan_family"
CSRF_COOKIE = "__Host-sudarshan_family_csrf"
CSRF_HEADER = "X-Family-CSRF"
#: The phones a member signed in on (``lockout.py``): HttpOnly, so no page reads it, and kept
#: across a sign-out so that the member's own phone still signs in while the name is locked.
PHONE_COOKIE = "__Host-sudarshan_family_phone"
PHONE_DAYS = 90
#: The seal purposes of the two sealed doors and of the one call out (``sudarshan/vault/keys.py``
#: holds the same strings).
PURPOSES = {
    "admin": "sudarshan/family/admin/v1",
    "nudge": "sudarshan/family/nudge/v1",
    "internal": "sudarshan/family/internal/v1",
}
ADMIN_PRINCIPAL = "owner"
NUDGE_PRINCIPAL = "sudarshan-alerts"
#: The family service's one route into OpenAlgo (the shared watchlists), and who it says it is.
INTERNAL_PATH = "/sudarshan/family/internal/watchlists"
#: Its other calls into OpenAlgo, one route a part (``INTERNAL_PARTS``): the same address, key
#: and principal, so the family process gains no credential and no address with them.
INTERNAL_PREFIX = "/sudarshan/family/internal/"
INTERNAL_PRINCIPAL = SERVICE
#: The WebSocket close code of a session that ended (signed out, expired, removed).
WS_CLOSE_SIGNED_OUT = 4401

# ---- limits -----------------------------------------------------------------------------------
LIMITS = {
    "max_members": 4,
    "max_devices": 3,
    "handle_min": 3,
    "handle_max": 20,
    "password_min": 12,
    "password_max": 256,
    "display_name_max": 40,
    "device_label_max": 40,
    "invite_hours": 2,
    "session_days": 30,
    "idle_days": 14,
    "audit_page": 200,
    "admin_bytes": 64 * 1024,
    "nudge_bytes": 4 * 1024,
    "viewer_bytes": 64 * 1024,
    "internal_bytes": 4 * 1024,
    "internal_lists": 50,
    "ws_symbols": 150,
    # A member's own small list (M8.15): the most it holds, and what one search answers.
    "own_symbols": 10,
    "search_min": 2,
    "search_max": 40,
    "search_hits": 20,
    # The saved scans one member is given, and the rows of one that reach their phone.
    "member_scans": 10,
    "scan_rows": 100,
    # The goals one member is given (M7.34).
    "member_goals": 10,
}
#: Wrong sign-ins in a row on one count (``lockout.py``; review M2): the failure that first locks,
#: that lock's length, and the longest any lock lasts (each lock after it is twice the last).
LOCKOUT = {"after": 5, "first_s": 60, "max_s": 15 * 60}
#: Sign-ins one network area may fail from phones not known for the names typed, within the
#: window, before its sign-ins from such phones are refused until the window moves on.
AREA_LIMIT = {"failures": 20, "window_s": 10 * 60}

# ---- kinds ------------------------------------------------------------------------------------
ROLES = ("viewer", "child")
MEMBER_STATUSES = ("invited", "active", "suspended", "removed")
SET_STATUSES = ("active", "suspended")
LANGUAGES = ("en", "gu", "hi")  # hi: Hinglish, as TRINETRA's explanations name it
#: The four privacy categories (design 3.1; cross-design Y24), as ``privacy_fields.json`` lists them.
CATEGORIES = ("pnl", "qty", "funds", "orders")
#: What each role is shown when the owner has not chosen (true: shown).
PRIVACY_DEFAULTS = {
    "viewer": {"pnl": True, "qty": True, "funds": False, "orders": True},
    "child": {"pnl": False, "qty": False, "funds": False, "orders": False},
}
BOOK_PARTS = ("positions", "holdings", "orders", "trades", "funds")
READ_STATES = ("ok", "budget", "unreachable", "portfolio_off", "not_shared", "closed")
FEED_STATES = ("realtime", "reconnecting", "closed")
SCREENS = ("dashboard", "positions", "holdings", "orders", "trades", "watchlist", "portfolio",
           "chart", "chain", "scans", "journal", "goals")  # fmt: skip
#: What the owner can switch on for one member beyond the books, each off until he does: kind ->
#: (the refs it takes, the levels it takes). One share row a switch, for that member alone: never
#: a role's and never every member's (``switches.py``).
MEMBER_KINDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "own_list": (("own",), ("view",)),
    "chart": (("prices",), ("view",)),
    # one switch an index: only the chains of the indices the owner shares are ever answered
    "chain": (("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX"), ("view",)),
    # one switch a saved scan of the owner's: its ref is the scan's id (``ID_KINDS``)
    "scan": ((), ("view",)),
    # restricted: how many trades, won and lost; view: with the money too
    "journal": (("trades",), ("restricted", "view")),
    # one switch a goal of the owner's; restricted: how far it is and its date; view: its amounts
    "goal": ((), ("restricted", "view")),
    # one line of what TRINETRA reads in the market, while its view is on (M13.7)
    "regime": (("market",), ("view",)),
    # the household's net worth at the last full close: one figure, never its parts (M7.41)
    "household": (("total",), ("view",)),
}
#: The kinds whose refs are the ids of something the owner keeps (digits, as OpenAlgo writes them),
#: not a fixed list.
ID_KINDS = frozenset({"scan", "goal"})
#: Whether the service behind a part answered: it is on, switched off on the server, or it gave no
#: answer just now. The phone says each in words; none of them is an error of the member's.
RING_STATES = ("ok", "off", "down")
JOURNAL_PERIODS = ("today", "week", "month", "fy")
#: What the journal's switch gives a member: nothing, the counts, or the counts and the money.
JOURNAL_SHOWN = ("none", "counts", "money")
#: TRINETRA's reading as its own service words it (``sudarshan/signals/contract.py``; a test holds
#: the three lists to its): which way it leans, how whole its data was, and how old it is.
REGIME_BIASES = ("bull", "bear", "neutral")
REGIME_QUALITIES = ("ok", "degraded", "no_data")
REGIME_FRESH = ("fresh", "stale", "stopped", "never")
#: The words a reading's short label may be made of (``partmask.label``): a label with any other
#: word, a number or a name in it is not passed on. Small letters; the owner adds to it here.
REGIME_LABEL_WORDS = frozenset(
    "a accumulation and bear bearish bias bound breakdown breakout bull bullish buying choppy "
    "compression consolidation correction dii distribution down downtrend downward expansion "
    "fading fii flat high in lean leaning likely low market mild mixed momentum neutral no of off "
    "on range ranging recovery reversal risk selling sideways squeeze strong the to trend "
    "trending unclear up uptrend upward volatile volatility weak with".split()
)
CHAIN_INDICES = MEMBER_KINDS["chain"][0]
#: What a leg's change in open interest is counted from (M11.12): yesterday's close, or the first
#: open interest this service saw today while no history says it.
CHAIN_BASES = ("close", "seen")
#: Why a chain has no strikes yet, for the phone to say in words.
CHAIN_NOTES = ("not_loaded", "none_listed", "no_spot")
#: The chart (M4.17): a day of one-minute candles, or six months of daily ones; where they came
#: from (Upstox's history, or this service's own ticks since it began following the price); and
#: why there is no history, for the phone to say in words.
CHART_SPANS = ("day", "months")
CHART_SOURCES = ("history", "here", "none")
CHART_NOTES = ("history_off", "history_down")
SHARE_KINDS = ("watchlist", "book", *MEMBER_KINDS)
SHARE_LEVELS = ("view", "restricted")
CHANNELS = ("push", "telegram")
NUDGE_KINDS = ("orders", "holdings")
AUTHS = ("public", "session")
#: F8 (feat/family-t2): the family bot as the owner's page reads it (the admin ``state``).
BOT_STATES = ("polling", "token_missing", "token_refused")
WS_ACTIONS = ("authenticate", "subscribe", "unsubscribe", "screen")
WS_TYPES = ("auth", "market_data", "feed_state", "subscribe", "book", "error")
AUDIT_KINDS = (
    "login_ok",
    "login_failed",
    "lockout",
    "logout",
    "logout_all",
    "session_revoked",
    "session_expired",
    "invite_created",
    "invite_opened",
    "invite_used",
    "invite_revoked",
    "member_created",
    "member_updated",
    "member_suspended",
    "member_resumed",
    "member_removed",
    "privacy_changed",
    "signin_reset",
    "signin_unlocked",
    "share_set",
    "share_removed",
    "device_renamed",
    "password_changed",
    "totp_reset",
    "push_subscribed",
    "push_removed",
    "telegram_linked",
    "telegram_unlinked",
    "bot_command",
    "view",
    "digest_sent",
    "check_failed",
    "notice_dropped",  # F10 (feat/family-t2): a message dropped (quiet hours outlasted it, say)
    "previewed",  # v0.28.0 (D33): the owner looked at what a member sees; one line a viewing
)

# ---- errors -----------------------------------------------------------------------------------
#: Every error code with its HTTP status. ``invalid`` and ``code_mismatch`` carry ``field``. The
#: last two are the owner bridge's own: the service did not answer or its seal could not be made
#: (``unavailable``), and a write sent with no answer, which may have happened (``not_confirmed``).
ERROR_STATUS = {
    "invalid": 400,
    "code_mismatch": 400,
    "signin_failed": 401,
    "signed_out": 401,
    "csrf": 403,
    "forbidden": 403,
    "not_shared": 403,
    "not_found": 404,
    "conflict": 409,
    "invite_gone": 410,
    "too_large": 413,
    "limit": 422,
    "locked": 429,
    "failed": 500,
    "not_ready": 501,
    "off": 503,
    "store_newer": 503,
    "busy": 503,
    "unavailable": 503,
    "not_confirmed": 504,
}
ERROR_CODES = tuple(ERROR_STATUS)
#: The sentences ``words.py`` holds, by key (each error code's own, and the rest a person reads).
WORD_KEYS = (
    *ERROR_CODES,
    "expired",
    "removed",
    "suspended",
    "handle_rule",
    "handle_taken",
    "password_rule",
    "password_current",
    "name_rule",
    "label_rule",
    "member_limit",
    "member_gone",
    "already_joined",
    "privacy_rule",
    "ws_signed_out",
    "password_changed",
    "signed_out_everywhere",
    "store_failed",
    "viewer_unavailable",
    "push_failing",  # F10 (feat/family-t2): a phone's device line after three failures in a row
    "book_share",  # v0.12.0 review H1: why a share of a part of the books is refused
    "not_signed_in",  # v0.24.0 switch-on rehearsal F1: a phone that sent no sign-in at all
    "one_member",  # v0.27.0: a member's switch is one member's, never a role's or everyone's
    "own_full",
    "own_unknown",
    "search_short",
    "search_down",
    "search_busy",
    "own_busy",
    "own_down",
    "part_busy",
    "chart_busy",
    "chart_down",
    "chain_down",
    "chain_expiry",
    "scan_full",
    "scans_down",
    "journal_down",
    "goal_full",
    "goals_down",
    "regime_down",
    "household_down",
    "preview_only",  # v0.28.0 (D33): the owner's look at what a member sees changes nothing
    "preview_suspended",
)

PRIMITIVES = ("string", "int", "number", "bool", "json")
ENUMS = {
    "Role": ROLES,
    "MemberStatus": MEMBER_STATUSES,
    "SetStatus": SET_STATUSES,
    "Language": LANGUAGES,
    "Category": CATEGORIES,
    "BookPart": BOOK_PARTS,
    "ReadState": READ_STATES,
    "FeedState": FEED_STATES,
    "Screen": SCREENS,
    "ChartSpan": CHART_SPANS,
    "ChartSource": CHART_SOURCES,
    "ChartNote": CHART_NOTES,
    "ChainIndex": CHAIN_INDICES,
    "ChainBase": CHAIN_BASES,
    "ChainNote": CHAIN_NOTES,
    "RingState": RING_STATES,
    "JournalPeriod": JOURNAL_PERIODS,
    "JournalShown": JOURNAL_SHOWN,
    "RegimeBias": REGIME_BIASES,
    "RegimeQuality": REGIME_QUALITIES,
    "RegimeFresh": REGIME_FRESH,
    "ShareKind": SHARE_KINDS,
    "ShareLevel": SHARE_LEVELS,
    "Channel": CHANNELS,
    "NudgeKind": NUDGE_KINDS,
    "Auth": AUTHS,
    "WsAction": WS_ACTIONS,
    "WsType": WS_TYPES,
    "AuditKind": AUDIT_KINDS,
    "BotState": BOT_STATES,  # F8 (feat/family-t2)
}

_READ = "read_at:int|null, state:ReadState, words:string|null, hidden:Category[]"
RECORDS = {
    "Limits": ", ".join(f"{k}:int" for k in LIMITS),
    "Privacy": ", ".join(f"{c}:bool" for c in CATEGORIES),
    "Rules": "handle_min:int, handle_max:int, password_min:int",
    "Done": "ok:bool, words:string|null",
    "Off": "enabled:bool, message:string",
    # ---- the member's own account (viewer) ----
    "JoinInfo": "display_name:string, otpauth_uri:string, totp_key:string, expires_at:int, "
    "rules:Rules",
    "Member": "id:int, handle:string, display_name:string, role:Role, language:Language",
    "Device": "id:string, label:string, created_at:int, last_seen_at:int, place:string|null, "
    "current:bool, notifications:string|null",
    # What the owner switched on for this member (``MEMBER_KINDS``): a page the phone's menu
    # leaves out while it is off.
    "Shows": "own_list:bool, chart:bool, chain:ChainIndex[], scans:bool, journal:JournalShown, "
    "goals:bool, regime:bool, household:bool",
    "Me": "member:Member, privacy:Privacy, hidden:Category[], limited:bool, device:Device, "
    "expires_at:int, shows:Shows",
    # ---- the books and what is shared (viewer; F5 to F7) ----
    "Quote": "symbol:string, exchange:string, name:string, ltp:number|null, change:number|null, "
    "change_percent:number|null, close:number|null, at:int|null",
    "Market": "feed:FeedState, since:int|null, indices:Quote[]",
    "PositionCount": "open:int, long:int, short:int",
    "Summary": f"{_READ}, positions:PositionCount|null, pnl:json|null, funds:json|null",
    "Book": f"part:BookPart, {_READ}, rows:json[]",
    "SharedTab": "id:int, name:string, kind:string, level:ShareLevel, expires_at:int|null",
    "Portfolio": f"{_READ}, tabs:SharedTab[], summary:json|null",
    "PortfolioTab": f"tab:SharedTab, {_READ}, view:json|null",
    "SharedList": "id:int, name:string, count:int",
    "ListRow": "symbol:string, exchange:string, name:string",
    "SharedListView": "id:int, name:string, rows:ListRow[], refreshed_at:int|null",
    # The member's own list (M8.15): names here, prices over the socket; ``most`` it may hold.
    "OwnList": "rows:ListRow[], most:int",
    "SymbolHits": "hits:ListRow[]",
    # The chart of one symbol the member already sees (M4.17): the candles as columns, oldest
    # first; ``t`` is each candle's start in epoch seconds. ``since``: from when this service
    # built them itself (``source`` here).
    "ChartCandles": "t:int[], o:number[], h:number[], l:number[], c:number[]",
    "ChartView": "symbol:string, exchange:string, name:string, span:ChartSpan, minutes:int, "
    "candles:ChartCandles, source:ChartSource, since:int|null, note:ChartNote|null, at:int",
    # The read-only option chain of an index the owner shares (M11.12): the strikes nearest the
    # index, each with its call and its put. A leg is followed on the socket like any symbol; its
    # tick then carries ``oi``. ``before``: what its change in open interest is counted from
    # (``base``, and ``since`` when for "seen"); null until the first one is seen.
    "ChainExpiry": "date:string, stops_at:int",
    "ChainLeg": "symbol:string, ltp:number|null, close:number|null, oi:int|null, before:int|null",
    "ChainRow": "strike:number, call:ChainLeg|null, put:ChainLeg|null",
    "ChainView": "index:ChainIndex, name:string, exchange:string|null, spot:ListRow|null, "
    "spot_price:number|null, lot_size:int|null, expiries:ChainExpiry[], expiry:string|null, "
    "rows:ChainRow[], listed:int, base:ChainBase, since:int|null, note:ChainNote|null, at:int",
    # The saved scans the owner shares (M9.27): what each found at its last check, and when that
    # was. Never its conditions. What a check could not judge is kept as the owner sees it, "Not
    # checked" with the reason: it is not a miss.
    "ScanRun": "at:int, candle:string, matches:int, entered:int, exited:int, not_checked:int",
    "Scan": "id:int, name:string, where:string, active:bool, run:ScanRun|null",
    "ScanList": "state:RingState, scans:Scan[]",
    "ScanRow": "rank:int, symbol:string, exchange:string, ltp:number|null, "
    "change_percent:number|null",
    "NotCheckedGroup": "reason:string, count:int, symbols:string[]",
    "NotChecked": "count:int, groups:NotCheckedGroup[]",
    "ScanView": "state:RingState, scan:Scan|null, rows:ScanRow[], not_checked:NotChecked|null",
    # The journal (M14.9) and one day's report (M16.14): the trades closed in a period or on a
    # day, counted. ``money`` and a day's ``net_paise`` are null unless the owner switched the
    # money on for this member and their P&L is shown; won and lost are null while their P&L is
    # hidden, the number of trades while their orders are (``hidden`` says which).
    "JournalTotals": "trades:int|null, won:int|null, lost:int|null, flat:int|null, "
    "won_percent:number|null",
    # ``charges_missing``: the trades no charges are counted for (an exchange the estimate lacks)
    # (null: some, and how many is hidden with the member's orders)
    "JournalMoney": "net_paise:int, gross_paise:int, charges_paise:int, charges_estimated:bool, "
    "charges_missing:int|null",
    "JournalDay": "day:int, trades:int|null, won:int|null, net_paise:int|null",
    "JournalView": "state:RingState, period:JournalPeriod|null, day:int|null, "
    "totals:JournalTotals|null, money:JournalMoney|null, days:JournalDay[], hidden:Category[], "
    "at:int",
    # The goals the owner shares, one switch each (M7.34). The amounts are null unless he switched
    # them on for this member; everything that moves with the portfolio (``percent``, ``on_track``,
    # the amounts) is null while their P&L is hidden. ``problem``: the portfolio could not work the
    # goal out; ``partial``: something it counted is no longer there, so it may read low.
    "Goal": "id:int, name:string, name_alt:string|null, target_day:int|null, months_left:int|null, "
    "percent:number|null, on_track:bool|null, value_paise:int|null, target_paise:int|null, "
    "monthly_paise:int|null, problem:bool, partial:bool",
    "GoalList": "state:RingState, goals:Goal[], hidden:Category[], at:int",
    # What TRINETRA reads in the market now (M13.7), one row an index: its own short words and which
    # way it leans. ``since``: from when it reads so; ``read_at``: when it last published.
    # ``label``: TRINETRA's own short words, or null when they are not the known words alone
    "RegimeRow": "instrument:string, label:string|null, bias:RegimeBias, quality:RegimeQuality, "
    "since:int|null, as_of:int|null",
    "Regime": "state:RingState, fresh:RegimeFresh, read_at:int|null, rows:RegimeRow[]",
    # The household's net worth at the last close that had every part of it (M7.41): the one figure
    # and its day, null while the member's P&L is hidden. ``with_cash`` false: the cash in the
    # trading account is left out of it, because the member's funds are hidden.
    "Household": "state:RingState, day:int|null, total_paise:int|null, with_cash:bool, "
    "hidden:Category[], at:int",
    # ---- notifications, Telegram and settings (viewer; F8, F10) ----
    "Quiet": "from:string, to:string, digest:bool, alerts:bool",
    "Notify": "digest_push:bool, digest_telegram:bool",
    "Settings": "language:Language, quiet:Quiet, notify:Notify, telegram_linked:bool, "
    "telegram_ready:bool, version:int",
    "PushKey": "key:string",
    "PushKeys": "p256dh:string, auth:string",
    "TestResult": "channel:Channel, sent:bool, at:int|null, words:string",
    "TelegramLink": "url:string, expires_at:int",
    # ---- the WebSocket's messages (F6): what the phone sends, and what the service sends ----
    "WsSymbol": "symbol:string, exchange:string",
    "WsClient": "action:WsAction, family?:bool, symbols?:WsSymbol[], mode?:int, name?:Screen",
    # ``oi``: only on a leg of an option chain (M11.12), which is followed with it.
    "Tick": "ltp:number, change:number|null, change_percent:number|null, close:number|null, "
    "ltt:int|null, timestamp:int|null, oi?:int",
    "WsMarketData": "type:WsType, symbol:string, exchange:string, mode:int, data:Tick",
    "WsFeedState": "type:WsType, state:FeedState, since:int",
    "WsBook": "type:WsType, part:BookPart, read_at:int",
    "WsStatus": "type:WsType, status:string, message?:string",
    # ---- the one call out: OpenAlgo's internal watchlist route (F7 calls it, lane FB serves it) ----
    "InternalRow": "symbol:string, exchange:string, instrument_key:string|null, "
    "name:string|null, tick_size:number|null, lot_size:int|null",
    "InternalList": "id:int, name:string, created_at:string|null, rows:InternalRow[]",
    "InternalWatchlists": "lists:InternalList[], gone:int[]",
    # ---- its other calls into OpenAlgo (``INTERNAL_PARTS``) ----
    # ``loaded``: today's contract list is there; without it nothing can be found, which is not
    # the same as nothing found.
    "InternalSymbols": "loaded:bool, hits:InternalRow[]",
    # The contracts of one expiry of an index (M11.12), from today's contract list: names and
    # keys, no figure at all. ``loaded`` as above.
    "InternalLeg": "symbol:string, instrument_key:string",
    "InternalStrike": "strike:number, call:InternalLeg|null, put:InternalLeg|null",
    "InternalChain": "loaded:bool, exchange:string|null, spot:InternalRow|null, "
    "lot_size:int|null, expiries:ChainExpiry[], expiry:string|null, strikes:InternalStrike[]",
    # What a saved scan found (M9.27), asked of the screener as the owner's page asks.
    "InternalScans": "state:RingState, scans:Scan[]",
    "InternalScanRow": "rank:int, symbol:string, exchange:string, instrument_key:string|null, "
    "ltp:number|null, change_percent:number|null",
    "InternalScan": "state:RingState, scan:Scan|null, rows:InternalScanRow[], "
    "not_checked:NotChecked|null",
    # The closed trades of a period or a day, counted (M14.9): the money only at the level view.
    "InternalJournal": "state:RingState, totals:JournalTotals|null, money:JournalMoney|null, "
    "days:JournalDay[]",
    # The goals switched on for the member (M7.34), the amounts only of those at the level view.
    "InternalGoals": "state:RingState, goals:Goal[]",
    "InternalRegime": "state:RingState, fresh:RegimeFresh, read_at:int|null, rows:RegimeRow[]",
    "InternalHousehold": "state:RingState, day:int|null, total_paise:int|null, with_cash:bool",
    "InternalNoted": "level:ShareLevel",
    # ---- the owner's admin ops (sealed) ----
    "MemberCard": "id:int, handle:string|null, display_name:string, role:Role, "
    "status:MemberStatus, privacy:Privacy, language:Language, devices:int, "
    "last_seen_at:int|null, invite_expires_at:int|null, invite_opened_at:int|null, "
    "locked_until:int|null, telegram_linked:bool, created_at:int, version:int, "
    # added by OpenAlgo's owner bridge: false when its note of the member's privacy is not what
    # the card says, so the journal and the goals show them no figure until it is saved again
    "privacy_noted?:bool",
    "Invite": "member_id:int, code:string, path:string, expires_at:int",
    "AuditLine": "id:int, at:int, actor:string, member_id:int|null, kind:AuditKind, "
    "device:string|null, place:string|null, detail:json",
    "AuditPage": "lines:AuditLine[], older:int|null",
    # D33: the member it is of, and that viewer op's own answer
    "Preview": "member_id:int, data:json",
    # ``noted``: added by OpenAlgo's owner bridge, never by this service: false when OpenAlgo's
    # own note does not hold the share as it is here, so the family is not given it (or less).
    "Share": "id:int, kind:ShareKind, ref:string, member_id:int|null, role:Role|null, "
    "level:ShareLevel, expires_at:int|null, created_at:int, version:int, noted?:bool",
    # F8 (feat/family-t2): ``bot`` and ``check``, sent while the view is on (the owner's page reads
    # them as optional): the family bot's state, and whether the install check passed and when.
    "AdminState": "enabled:bool, message:string|null, store_version:int|null, members:int, "
    "sessions:int, sockets:int, bot?:BotReport|null, check?:InstallCheck|null",
    "BotReport": "state:BotState, last_message_at:int|null",
    "InstallCheck": "ok:bool, at:int|null",
    "NudgeTaken": "taken:bool",
}


class Field(NamedTuple):
    """One field of a request or a record."""

    name: str
    type: str
    optional: bool = False


class ViewerOp(NamedTuple):
    """One route of the viewer API: under ``VIEWER_PREFIX``; ``public`` needs no session."""

    name: str
    method: str
    route: str
    auth: str
    req: str
    res: str


class SealedOp(NamedTuple):
    """One op of a sealed door: the fields the seal carries besides op, nonce and principal."""

    name: str
    req: str
    res: str


VIEWER_OPS = (
    # sign-in and the member's own account (F4)
    ViewerOp("join_info", "GET", "/join/<code>", "public", "code:string", "JoinInfo"),
    ViewerOp("join", "POST", "/join", "public",
             "code:string, handle:string, password:string, totp:string", "Me"),
    ViewerOp("login", "POST", "/login", "public",
             "handle:string, password:string, totp:string", "Me"),
    ViewerOp("me", "GET", "/me", "session", "", "Me"),
    ViewerOp("logout", "POST", "/logout", "session", "", "Done"),
    ViewerOp("logout_all", "POST", "/logout_all", "session", "", "Done"),
    ViewerOp("password", "POST", "/password", "session",
             "current:string, password:string, totp:string", "Done"),
    ViewerOp("devices", "GET", "/devices", "session", "", "Device[]"),
    ViewerOp("device_rename", "PATCH", "/devices/<id>", "session", "id:string, label:string",
             "Done"),
    ViewerOp("device_signout", "DELETE", "/devices/<id>", "session", "id:string", "Done"),
    # the market, the books and what is shared (F5, F6, F7)
    ViewerOp("market", "GET", "/market", "session", "", "Market"),
    ViewerOp("summary", "GET", "/summary", "session", "", "Summary"),
    ViewerOp("book", "GET", "/books/<part>", "session", "part:BookPart", "Book"),
    ViewerOp("portfolio", "GET", "/portfolio", "session", "", "Portfolio"),
    ViewerOp("portfolio_tab", "GET", "/portfolio/tabs/<id>", "session", "id:int",
             "PortfolioTab"),
    ViewerOp("watchlists", "GET", "/watchlists", "session", "", "SharedList[]"),
    ViewerOp("watchlist", "GET", "/watchlists/<id>", "session", "id:int", "SharedListView"),
    # the member's own small list, where the owner switched it on (M8.15)
    ViewerOp("own_list", "GET", "/own_list", "session", "", "OwnList"),
    ViewerOp("own_add", "POST", "/own_list", "session", "symbol:string, exchange:string",
             "OwnList"),
    ViewerOp("own_remove", "POST", "/own_list/remove", "session",
             "symbol:string, exchange:string", "OwnList"),
    ViewerOp("symbols", "GET", "/symbols", "session", "q:string", "SymbolHits"),
    # the view-only chart of a symbol the member sees (M4.17)
    ViewerOp("chart", "GET", "/chart", "session",
             "symbol:string, exchange:string, span:ChartSpan", "ChartView"),
    # the read-only option chain of an index the owner shares (M11.12)
    ViewerOp("chain", "GET", "/chain", "session", "index:ChainIndex, expiry?:string", "ChainView"),
    # the saved scans the owner shares, and what one found (M9.27)
    ViewerOp("scans", "GET", "/scans", "session", "", "ScanList"),
    ViewerOp("scan", "GET", "/scans/<id>", "session", "id:int", "ScanView"),
    # the journal of a period, or one day's report (M14.9, M16.14)
    ViewerOp("journal", "GET", "/journal", "session", "period?:JournalPeriod, day?:int",
             "JournalView"),
    # the goals the owner shares, and TRINETRA's reading of the market (M7.34, M13.7)
    ViewerOp("goals", "GET", "/goals", "session", "", "GoalList"),
    ViewerOp("regime", "GET", "/regime", "session", "", "Regime"),
    # the household's net worth at the last full close (M7.41)
    ViewerOp("household", "GET", "/household", "session", "", "Household"),
    # settings, notifications and Telegram (F8, F10)
    ViewerOp("settings", "GET", "/settings", "session", "", "Settings"),
    ViewerOp("settings_set", "PUT", "/settings", "session",
             "version:int, language?:Language, quiet?:Quiet, notify?:Notify", "Done"),
    ViewerOp("push_key", "GET", "/push/key", "session", "", "PushKey"),
    ViewerOp("push_subscribe", "POST", "/push/subscriptions", "session",
             "endpoint:string, keys:PushKeys, replaces?:string|null, request_id?:string", "Done"),
    ViewerOp("push_unsubscribe", "POST", "/push/subscriptions/remove", "session",
             "endpoint:string", "Done"),
    ViewerOp("test_send", "POST", "/notify/test", "session", "", "TestResult[]"),
    ViewerOp("telegram_link", "POST", "/telegram/link", "session", "", "TelegramLink"),
    ViewerOp("telegram_unlink", "POST", "/telegram/unlink", "session", "", "Done"),
)  # fmt: skip

ADMIN_OPS = (
    SealedOp("state", "", "AdminState"),
    SealedOp("member_list", "", "MemberCard[]"),
    SealedOp("member_create", "display_name:string, role:Role, privacy?:Privacy, "
             "language?:Language, request_id?:string", "MemberCard"),
    SealedOp("member_update", "id:int, version:int, display_name?:string, role?:Role, "
             "privacy?:Privacy, language?:Language", "MemberCard"),
    SealedOp("member_status", "id:int, version:int, status:SetStatus", "MemberCard"),
    SealedOp("member_remove", "id:int, version:int", "Done"),
    SealedOp("invite_create", "member_id:int, request_id?:string", "Invite"),
    SealedOp("invite_revoke", "member_id:int", "Done"),
    SealedOp("signin_reset", "member_id:int, version:int, request_id?:string", "Invite"),
    # Review L1: the counts of wrong sign-ins cleared, the password and code app kept.
    SealedOp("signin_unlock", "member_id:int", "MemberCard"),
    SealedOp("device_list", "member_id:int", "Device[]"),
    SealedOp("device_revoke", "member_id:int, id:string", "Done"),
    SealedOp("audit_list", "member_id?:int|null, kind?:AuditKind|null, before?:int|null, "
             "limit?:int", "AuditPage"),
    SealedOp("share_list", "", "Share[]"),
    SealedOp("share_set", "kind:ShareKind, ref:string, member_id?:int|null, role?:Role|null, "
             "level:ShareLevel, expires_at?:int|null, version?:int|null", "Share"),
    SealedOp("share_remove", "id:int, version:int", "Done"),
    # D33: what one member's phone would be answered, for the owner's eyes: ``look`` is one of
    # ``PREVIEW_OPS`` and ``args`` its fields as JSON text (``preview.py``).
    SealedOp("preview", "member_id:int, look:string, args?:string", "Preview"),
)  # fmt: skip
#: The viewer reads the owner may look at as a member has them (``preview.py``), named one by one: a
#: new one is a decision. Never a write, nor what is the member's own account (devices, settings,
#: notifications), nor the option chain, whose prices come only while a phone has it open.
PREVIEW_OPS = (
    "me", "market", "summary", "book", "portfolio", "portfolio_tab", "watchlists", "watchlist",
    "own_list", "chart", "scans", "scan", "journal", "goals", "regime", "household",
)  # fmt: skip
NUDGE_OPS = (SealedOp("nudge", "kind:NudgeKind, sandbox:bool, at:int", "NudgeTaken"),)
#: The one call out: ``list_ids`` are 1 to ``LIMITS["internal_lists"]`` distinct positive ids, for
#: one member (F7, review M3: OpenAlgo answers only what its own note shares with them).
INTERNAL_OPS = (
    SealedOp("watchlists", "list_ids:int[], member_id:int, role:Role", "InternalWatchlists"),
)
#: The parts, one route each under ``INTERNAL_PREFIX``. Every one names the member it is for.
INTERNAL_PARTS = (
    SealedOp("symbols", "member_id:int, role:Role, q?:string, pairs?:WsSymbol[]",
             "InternalSymbols"),
    SealedOp("chain", "member_id:int, role:Role, index:ChainIndex, expiry?:string",
             "InternalChain"),
    SealedOp("scans", "member_id:int, role:Role", "InternalScans"),
    SealedOp("scan", "member_id:int, role:Role, id:int", "InternalScan"),
    SealedOp("journal", "member_id:int, role:Role, period?:JournalPeriod, day?:int",
             "InternalJournal"),
    SealedOp("goals", "member_id:int, role:Role", "InternalGoals"),
    SealedOp("regime", "member_id:int, role:Role", "InternalRegime"),
    SealedOp("household", "member_id:int, role:Role", "InternalHousehold"),
    # Whether OpenAlgo's own note holds one switch for the member: the half a part asks that
    # reads nothing else of OpenAlgo's (the chart, a member's own list).
    SealedOp("noted", "member_id:int, role:Role, kind:ShareKind, ref:string", "InternalNoted"),
)  # fmt: skip

VIEWER_OP_NAMES = tuple(op.name for op in VIEWER_OPS)
ADMIN_OP_NAMES = tuple(op.name for op in ADMIN_OPS)
#: Every viewer route that changes something: a viewer session may use these only with the CSRF
#: header, and the G5 suite holds each one's method to that.
VIEWER_WRITES = tuple(
    (op.method, VIEWER_PREFIX + op.route) for op in VIEWER_OPS if op.method != "GET"
)


def switch_ref_ok(kind: str, ref: object) -> bool:
    """Whether ``ref`` is one a switch of ``kind`` takes: from its list, or an id as OpenAlgo
    writes one (digits, no sign, no leading zero). Both halves ask this one rule."""
    if kind in ID_KINDS:
        return isinstance(ref, str) and ref.isascii() and ref.isdigit() and len(ref) <= 10 \
            and ref[0] != "0"  # fmt: skip
    return ref in MEMBER_KINDS.get(kind, ((), ()))[0]


def parse_fields(spec: str) -> tuple[Field, ...]:
    """``"a:int, b?:string[]"`` to fields; a malformed field raises ``ValueError``."""
    out = []
    for part in (p.strip() for p in spec.split(",")):
        if not part:
            continue
        name, sep, typ = part.partition(":")
        if not sep or not typ.strip():
            raise ValueError(f"field without a type: {part!r}")
        optional = name.endswith("?")
        out.append(Field(name.rstrip("?").strip(), typ.strip(), optional))
    return tuple(out)


def record(name: str) -> tuple[Field, ...]:
    """The fields of the record ``name``."""
    return parse_fields(RECORDS[name])


def base_type(typ: str) -> str:
    """``int[]|null`` to ``int``: the name a type is built from."""
    t = typ.strip()
    if t.endswith("|null"):
        t = t[:-5]
    if t.endswith("[]"):
        t = t[:-2]
    return t


def known_type(typ: str) -> bool:
    """True when a type's base is a primitive, an enum or a record of this file."""
    b = base_type(typ)
    return b in PRIMITIVES or b in ENUMS or b in RECORDS


def viewer_op(method: str, path: str) -> tuple[ViewerOp, dict[str, str]] | None:
    """The viewer op a request names, with the values of its route's ``<name>`` parts; ``path``
    is below ``VIEWER_PREFIX``. None when no route matches."""
    parts = [p for p in path.split("/") if p]
    for op in VIEWER_OPS:
        if op.method != method:
            continue
        pattern = [p for p in op.route.split("/") if p]
        if len(pattern) != len(parts):
            continue
        values: dict[str, str] = {}
        for want, have in zip(pattern, parts, strict=True):
            if want.startswith("<") and want.endswith(">"):
                values[want[1:-1]] = have
            elif want != have:
                break
        else:
            return op, values
    return None
