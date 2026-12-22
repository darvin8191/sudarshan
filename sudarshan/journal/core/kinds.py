"""The journal's contract (JF0, M14.1 and M15.10): units, kinds, op names and JSON shapes.

The one page every part of the journal reads. Its twin on the phone is
``frontend/src/sudarshan/journal/types.ts``, generated from this file by ``gentypes.py`` (run
``python -m sudarshan.journal.gentypes``); a test fails when the two differ. Nothing here does I/O.

Units, at every service boundary and in every store (cross-design X3, Y31):

    money        integer paise                          ``*_paise``
    quantity     integer units                          ``qty``
    price        integer price_u = rupees x 10^4        ``*_price_u``, ``price_u``, ``*_avg_u``
    ratio        Decimal string, fixed places           ``win_rate`` "60.00", ``beta`` "2.0000"
    instant      epoch milliseconds                     ``*_ms``
    day          integer YYYYMMDD (IST session key)     ``day``, ``open_day``, ``close_day``

Prices carry four decimals because NSE currency derivatives tick at 0.0025 rupees (Y31); every
sum of price x quantity is kept exact in 10^-4 rupee ("u") and becomes paise once, at the end,
half-up to the paisa (``core/money.py``).

Fields are written ``name:type`` or ``name?:type`` (optional), separated by commas. A type is a
primitive (``string``, ``int``, ``number``, ``bool``), an enum or a record of this file, with
``[]`` for a list and ``|null`` for a value that may be empty.
"""

from __future__ import annotations

from typing import NamedTuple

# ---- service ---------------------------------------------------------------------------------
SERVICE = "sudarshan-journal"
PORT = 5586
SWITCH_ENV = "SUDARSHAN_JOURNAL"
API_PREFIX = "/sudarshan/journal/api"
#: The seal purposes of the journal's local API (``sudarshan/vault/keys.py`` holds the keys).
PURPOSES = {
    "api": "sudarshan/journal/api/v1",
    "delivery": "sudarshan/journal/delivery/v1",
    "nudge": "sudarshan/journal/nudge/v1",
    "family": "sudarshan/journal/family/v1",
}
#: The only ops the delivery purpose opens (cross-design Y8).
DELIVERY_OPS = ("report_get", "report_file", "delivery")
#: The only op the family purpose opens (cross-design Y16): counts, never a paise field.
FAMILY_OPS = ("family_day",)
#: The only op the nudge purpose opens (cross-design Y17): "orders changed", nothing else.
NUDGE_OPS = ("nudge",)
#: Who may seal under each purpose: the seal's ``principal`` must be exactly this.
PRINCIPALS = {
    "api": "owner",
    "delivery": "sudarshan-alerts",
    "nudge": "sudarshan-alerts",
    "family": "sudarshan-family",
}
#: The largest sealed request each purpose takes (cross-design X9), checked before it is opened.
SEAL_LIMITS = {"api": 64 * 1024, "delivery": 16 * 1024, "nudge": 4 * 1024, "family": 4 * 1024}
#: A picture (M14.4) is base64 twice on its way in, in the JSON and in the seal: the one op that
#: carries one takes this much under the owner's purpose, and every other op stays at 64 KiB.
PHOTO_SEAL_BYTES = 800 * 1024
OP_SEAL_LIMITS = {"photo_add": PHOTO_SEAL_BYTES}
#: The largest answer the API gives: a report's file, base64 inside the envelope (design 7.2).
ANSWER_MAX_BYTES = 8 * 1024 * 1024
#: The largest stored file ``report_file`` answers: its base64 (4 bytes for every 3) with 64 KiB
#: left for the envelope's other fields stays within ANSWER_MAX_BYTES. A larger one is refused
#: with words saying where it is, and a records pack's own text says so (v0.16.0 review L1).
FILE_MAX_BYTES = (ANSWER_MAX_BYTES - 64 * 1024) // 4 * 3
#: What a nudge says changed (``sudarshan/alerts/nudge.py``): a CNC fill is ``holdings``.
NUDGE_KINDS = ("orders", "holdings")

# ---- units -----------------------------------------------------------------------------------
PAISE_PER_RUPEE = 100
PRICE_SCALE = 10_000
#: ``qty x price_u / VALUE_DIVISOR`` is paise.
VALUE_DIVISOR = PRICE_SCALE // PAISE_PER_RUPEE
#: Decimals of each ratio string.
RATIO_PLACES = {"pct": 2, "win_rate": 2, "profit_factor": 2, "payoff": 2, "r": 4, "beta": 4}
#: IST is UTC+05:30 all year.
IST_OFFSET_S = 19_800

# ---- limits ----------------------------------------------------------------------------------
LIMITS = {
    "strategy_name": 40,
    "tag_name": 40,
    "playbook_name": 40,
    "playbook_rules": 12,
    "notes": 4_000,
    "report_text": 3_500,
    "claims": 50,
    "beta_days": 60,
    "beta_min_days": 20,
    # M14.4: pictures on a trade. The phone makes each one smaller before it is sent; the total is
    # small because every nightly archive holds journal.db, pictures and all (50 archives of 100 MB
    # are half of the backups' 10 GB).
    "photos_per_trade": 4,
    "photo_side": 2_048,
    "photo_bytes": 400 * 1024,
    "photos_total_mb": 100,
    # J2: a group of results with fewer trades than this is marked as too few to go by.
    "few_trades": 20,
}
#: A fill with no placement row after this long came from outside OpenAlgo (design 3.3).
OUTSIDE_ORDER_WAIT_S = 60

# ---- kinds -----------------------------------------------------------------------------------
MODES = ("live", "sandbox")
ACTIONS = ("BUY", "SELL")
SIDES = ("long", "short")
#: ``unmatched``: a position the journal did not see opened (held before its first fill of the
#: instrument), so its entry and its result are not known here until the owner types what it was
#: opened at; ``expired``: an open contract whose own expiry day has passed with no closing fill
#: (an expiry has none), its result known once its settlement value is. Neither is shown as a
#: position, priced live or claimed at the feed, and each is counted in a figure only once it
#: has a result (review B1, v0.26.0).
TRIP_STATUSES = ("open", "closed", "orphan", "unmatched", "expired")
LEG_ROLES = ("entry", "exit")
#: MIS and I are intraday; NRML, CNC and D are one carry class (Upstox maps D to CNC).
PRODUCT_CLASSES = ("intraday", "carry")
INTRADAY_PRODUCTS = ("MIS", "I")
CARRY_PRODUCTS = ("NRML", "CNC", "D")
FILL_SOURCES = ("stream_read", "close_reconcile", "history", "sandbox_book", "withdrawn")
SURFACES = (
    "api",
    "app",
    "telegram",
    "flow",
    "strategy_module",
    "python",
    "upstox_app",
    # An order rebuilt from Upstox's trade history (the 22:00 catch-up of a day no check marked):
    # where it was placed is not known, and it is never asked about again.
    "history",
    "unknown",
)
EXCURSION_SOURCES = ("recording", "candles", "none")
#: Where an expiry's settlement value came from: the owner typed it, the official close, or the
#: last half hour's average of what the server recorded (``core/settle.py``).
SETTLE_SOURCES = ("owner", "close", "half_hour")
#: Which value an expiry day's contracts settle on, by the rule of that day.
SETTLE_BASES = ("close", "half_hour")
MOODS = ("planned", "calm", "rushed", "fomo", "revenge", "tired")
#: A picture on a trade: one from the owner's phone, or SUDARSHAN's own chart as he saw it.
PHOTO_KINDS = ("photo", "chart")
TAG_KINDS = ("mistake", "label")
TAG_COLOURS = ("brand", "gold", "info", "neutral", "loss")
REPORT_KINDS = ("brief", "eod", "weekly", "monthly", "fy", "records")
REPORT_STATUSES = ("ready", "sent", "text_only", "not_sent")
#: Kept in the report archive and sent by the report desk, but a message, not a report: never
#: listed on the Reports page and never built on request (N12.3: a day's P&L level reached;
#: v0.25.0: the reports a stop left claimed but never sent, told once).
NOTICE_KINDS = ("day_level", "unsent")
#: The day's P&L levels (N12.3): each speaks once a day.
LEVEL_NAMES = ("loss", "profit", "giveback")
#: ``options_exercise``: an option exercised or assigned (its own STT rate; last, so the first
#: four stay the traded segments every statutory row covers).
CHARGE_SEGMENTS = (
    "options",
    "futures",
    "equity_delivery",
    "equity_intraday",
    "not_modelled",
    "options_exercise",
)
CHARGE_PLANS = ("plus", "standard")
#: Which of Upstox's rows a trade's actual charges came from: the day's own, or the month's
#: (for a day Upstox never answered by itself).
CHARGE_BASES = ("day", "month")
#: The alerts' report desk as the settings answer names it (``settings_ops.desk_state``): the
#: state its block on the alerts' /health says, or ``unknown`` when the alerts service does not
#: answer as itself, has no such block, or names a state this release does not know (review M5).
DESK_STATES = ("on", "starting", "journal_off", "journal_down", "off", "unknown")
#: What the owner's reports are called on a screen (design 6.4).
REPORT_TITLES = {
    "brief": "Morning brief",
    "eod": "Day report",
    "weekly": "Week in review",
    "monthly": "Monthly statement",
    "fy": "Tax pack",
    "records": "Records pack",
}
HOLD_BUCKETS = ("under_5m", "5_30m", "30m_2h", "over_2h", "1_5d", "over_5d")
HOLD_BUCKET_LABELS = {
    "under_5m": "Under 5 min",
    "5_30m": "5-30 min",
    "30m_2h": "30 min-2 h",
    "over_2h": "Over 2 h",
    "1_5d": "1-5 days",
    "over_5d": "Over 5 days",
}
#: Why a ratio has no number: shown as words, never as infinity or zero.
RATIO_STATES = ("ok", "no_trades", "no_losing_trades", "no_variation", "short", "no_capital")
DURATION_STATES = ("none", "recovered", "still_in_drawdown")

#: The owner's op names (design 7.2). Service-only ops are listed after the bridge's.
OP_NAMES = (
    "state",
    "trips",
    "trip_get",
    "trip_update",
    "photo_add",
    "photo_get",
    "photo_remove",
    "tags_list",
    "tag_create",
    "tag_update",
    "playbooks_list",
    "playbook_create",
    "playbook_update",
    "analytics",
    "reports_list",
    "report_get",
    "report_file",
    "report_build",
    "settings_get",
    "settings_set",
    "reconcile_now",
    "charges_reconcile",
    "charges_estimate",
    "day_curve",
    "day_levels_get",
    "day_levels_set",
    "delivery",
    "family_day",
    "nudge",
)
#: Classes of op and what the bridge lets through a minute (design 7.3).
LIMITS_PER_MIN = {
    "read": 120, "write": 60, "download": 20, "reconcile": 2, "upload": 20, "picture": 120,
}  # fmt: skip

PRIMITIVES = ("string", "int", "number", "bool")
ENUMS = {
    "Mode": MODES,
    "Action": ACTIONS,
    "Side": SIDES,
    "TripStatus": TRIP_STATUSES,
    "LegRole": LEG_ROLES,
    "ProductClass": PRODUCT_CLASSES,
    "FillSource": FILL_SOURCES,
    "Surface": SURFACES,
    "ExcursionSource": EXCURSION_SOURCES,
    "SettleSource": SETTLE_SOURCES,
    "SettleBasis": SETTLE_BASES,
    "Mood": MOODS,
    "PhotoKind": PHOTO_KINDS,
    "TagKind": TAG_KINDS,
    "TagColour": TAG_COLOURS,
    "ReportKind": REPORT_KINDS,
    "ReportStatus": REPORT_STATUSES,
    "ChargeSegment": CHARGE_SEGMENTS,
    "ChargePlan": CHARGE_PLANS,
    "ChargeBasis": CHARGE_BASES,
    "DeskState": DESK_STATES,
    "HoldBucket": HOLD_BUCKETS,
    "RatioState": RATIO_STATES,
    "DurationState": DURATION_STATES,
    "Cls": tuple(LIMITS_PER_MIN),
    "NudgeKind": NUDGE_KINDS,
    "LevelName": LEVEL_NAMES,
}

RECORDS = {
    "Fill": "trade_id:string, order_id:string, mode:Mode, day:int, exchange:string, symbol:string, "
    "instrument_key:string, product:string, action:Action, qty:int, price_u:int, "
    "exch_ts_ms:int, order_ts_ms:int|null, source:FillSource, surface:Surface|null",
    "Leg": "trade_id:string, role:LegRole, qty:int, price_u:int, exch_ts_ms:int, day:int",
    "Trip": "id:int, mode:Mode, exchange:string, symbol:string, instrument_key:string, "
    "product:string, product_class:ProductClass, side:Side, qty_max:int, entry_qty:int, "
    "exit_qty:int, entry_avg_u:int, exit_avg_u:int|null, opened_ms:int, closed_ms:int|null, "
    "open_day:int, close_day:int|null, status:TripStatus, gross_paise:int|null, "
    "charges_est_paise:int|null, charges_actual_paise:int|null, net_paise:int|null, "
    "hold_s:int|null, strategy:string, strategy_override:string|null, setup_id:int|null, "
    "own_expiry_day:bool, index_expiry_day:bool, risk_paise:int|null, mae_paise:int|null, "
    "mfe_paise:int|null, mae_ms:int|null, mfe_ms:int|null, excursion_source:ExcursionSource, "
    "excursion_note:string|null, version:int, charges_modelled:bool, "
    "charges_actual_basis:ChargeBasis|null, "
    # Units held before the journal's first fill of it, and the owner's own entry for them.
    "held_qty:int, own_open_u:int|null, own_open_day:int|null, "
    # The day its contract ended at expiry with units left, what a unit was worth then (from the
    # underlying's settlement value), where that value came from and whether it is an estimate.
    "expired_day:int|null, settle_u:int|null, settle_level_u:int|null, "
    "settle_source:SettleSource|null, settle_estimated:bool",
    "TripNote": "round_trip_id:int, notes:string, mistakes:int[], checklist:string, "
    "mood:Mood|null, version:int",
    "Tag": "id:int, kind:TagKind, name:string, colour:TagColour, archived:bool, version:int",
    "Playbook": "id:int, name:string, name_alt:string|null, description:string, rules:string[], "
    "default_risk_paise:int|null, archived:bool, version:int",
    "DayClose": "day:int, mode:Mode, realised_paise:int, unrealised_paise:int, "
    "charges_est_paise:int, trades_closed:int, wins:int, losses:int, flats:int, "
    "kill_switch:string|null, daily_lock:string|null, read_at:int, reconciled_at:int|null, "
    "reconcile_note:string|null",
    "Metrics": "trips:int, wins:int, losses:int, flats:int, net_paise:int, gross_paise:int, "
    "charges_paise:int, win_rate:string|null, win_rate_state:RatioState, "
    "profit_factor:string|null, profit_factor_state:RatioState, expectancy_paise:int|null, "
    "avg_win_paise:int|null, avg_loss_paise:int|null, largest_win_paise:int|null, "
    "largest_loss_paise:int|null, payoff:string|null, payoff_state:RatioState, "
    "r_known:int, r_total:string|null, r_avg:string|null, charges_impact_pct:string|null, "
    "charges_estimated:bool, charges_not_estimated:int",
    # ``charges_estimated``: some trade's charges in the block are the journal's estimate (no
    # actual figure yet), so the charges and the net say "est."; ``charges_not_estimated``: how
    # many trades are in a segment the estimate does not cover (no charges counted for them).
    "HoldBucketRow": "bucket:HoldBucket, trips:int, wins:int, net_paise:int",
    "PeriodRow": "key:string, trips:int, wins:int, net_paise:int",
    "Calendar": "days:PeriodRow[], weeks:PeriodRow[], months:PeriodRow[]",
    "BlockRow": "name:string, metrics:Metrics",
    "EquityPoint": "day:int, net_paise:int, equity_paise:int, peak_paise:int, drawdown_paise:int",
    "Drawdown": "max_drawdown_paise:int, max_drawdown_pct:string|null, peak_day:int|null, "
    "trough_day:int|null, recovered_day:int|null, duration_days:int|null, "
    "duration_state:DurationState",
    "Equity": "points:EquityPoint[], drawdown:Drawdown",
    "HeatCell": "weekday:int, hour:int, trips:int, net_paise:int",
    "ExpirySplit": "index_expiry:Metrics, not_index_expiry:Metrics, own_expiry:Metrics, "
    "not_own_expiry:Metrics",
    "Excursion": "source:ExcursionSource, mae_paise:int|null, mfe_paise:int|null, "
    "mae_ms:int|null, mfe_ms:int|null, capture_pct:string|null, note:string|null",
    "WeekVsIndex": "account_pct:string|null, account_state:RatioState, index_pct:string|null",
    "Beta": "beta:string|null, correlation:string|null, state:RatioState, "
    "correlation_state:RatioState, days:int, need:int, note:string|null",
    "ChargeParts": "brokerage_paise:int, stt_paise:int, exchange_paise:int, sebi_paise:int, "
    "stamp_paise:int, gst_paise:int, total_paise:int",
    "ChargeEstimate": "parts:ChargeParts, modelled:bool, plan:ChargePlan, orders:int",
    # Upstox's own charges as this trade carries them (M14.2): each part Upstox names, in its
    # order, the trade's share of it; ``partial`` when Upstox left one of the usual parts empty
    # (``missing`` names them, as labels); ``basis``: from the day's own figures or the month's.
    "ChargeActualPart": "part:string, label:string, paise:int",
    "ChargeActual": "parts:ChargeActualPart[], total_paise:int, basis:ChargeBasis, "
    "partial:bool, missing:string[]",
    # Estimate against actual (M7.42). A difference is the actual less the estimate: above zero,
    # Upstox charged more than the journal estimated; ``diff_pct`` is that as a percentage of
    # the actual; ``flagged`` above 5%, with ``words`` naming the part that is off most.
    # ``unestimated_paise``: what Upstox charged in parts the estimate has no figure for.
    "ReconcilePart": "part:string, label:string, estimate_paise:int, actual_paise:int, "
    "diff_paise:int",
    "ReconcileSegment": "segment:string, label:string, orders:int, estimate_paise:int, "
    "modelled:bool, actual_paise:int|null, diff_paise:int|null, diff_pct:string|null, "
    "flagged:bool, unestimated_paise:int, parts:ReconcilePart[], words:string|null, "
    "read_at:int|null",
    # ``month``: 202610; a month has an actual only when each of its segments with orders has.
    "ReconcileMonth": "month:int, label:string, orders:int, estimate_paise:int, "
    "actual_paise:int|null, diff_paise:int|null, diff_pct:string|null, flagged:bool, "
    "words:string|null, segments:ReconcileSegment[]",
    "ReconcileYear": "months:int, estimate_paise:int, actual_paise:int|null, "
    "diff_paise:int|null, diff_pct:string|null, flagged:bool",
    # ``running``: the year is not over, so the later months are not there yet; ``note``: what
    # the owner should know of the whole answer (the journal's first fill, nothing traded).
    "ChargesReconcile": "fy:int, fy_label:string, running:bool, months:ReconcileMonth[], "
    "year:ReconcileYear, note:string|null, rate_card:RateCard",
    # The estimate of one order as the ticket holds it (B6, M5.10): priced on the card of
    # ``day`` as one executed order on the owner's plan; ``modelled`` false (and every part 0)
    # for a segment the card does not cover, which the ticket says in words, never as 0.00;
    # ``left_out``: the labels of what Upstox may charge on it that the card has no row for.
    "OrderCharges": "segment:ChargeSegment, modelled:bool, plan:ChargePlan, parts:ChargeParts, "
    "turnover_paise:int, day:int, rate_card:RateCard, left_out:string[]",
    "Analytics": "metrics:Metrics, hold:HoldBucketRow[], calendar:Calendar, equity:Equity, "
    "heat:HeatCell[], by_strategy:BlockRow[], by_tag:BlockRow[], by_playbook:BlockRow[], "
    "expiry:ExpirySplit, beta:Beta|null, by_regime:RegimeSplit|null",
    # ``period_key``: 20261109 for a day, 2026W45 a week, 202610 a month, FY2627 a year;
    # ``reason``: why the last delivery did not send it whole, in the owner's words.
    "Report": "id:int, kind:ReportKind, period_key:string, built_ms:int, status:ReportStatus, "
    "text:string, file_name:string|null, file_mime:string|null, file_sha256:string|null, "
    "reconciled_at:int|null, version:int, reason:string|null",
    # The stored file of a report, base64 in the envelope; all four file fields are null until
    # the renderer has made one (the bridge then says the report has no file to download).
    "ReportFile": "file_name:string|null, file_mime:string|null, file_sha256:string|null, "
    "file_b64:string|null",
    "ReportEvent": "id:string, src:string, kind:string, report:int, report_kind:ReportKind, "
    "sha256:string|null",
    # ``alerts_on``: false while nothing delivers reports (the alerts service, or its report
    # desk, switched off: cross-design Y38), derived from ``desk_state``, the desk's own state
    # for the page to word; ``times``: when each report is built, as the page prints them (the
    # day ones for today, or the next trading day).
    "Settings": "capital_base_paise:int|null, eod_on:bool, brief_on:bool, weekly_on:bool, "
    "monthly_on:bool, fy_on:bool, report_language:string, charges_plan:ChargePlan, version:int, "
    "alerts_on:bool, desk_state:DeskState, rate_card:RateCard, times:ReportTimes",
    "RateCard": "version:string, from_day:int",
    "ReportTimes": "brief:string|null, eod:string|null, check:string|null, weekly:string, "
    "monthly:string, fy:string",
    # The family service's per-member line (``core/words.family_day``), which it builds itself
    # from the counts below and the member's own privacy categories (cross-design Y16).
    "FamilyDay": "day:int, line:string|null",
    # The answer of ``family_day``: counts only, no paise field (Y16). Trades are the live trips
    # closed on that day; won and lost are those whose net (after est. charges) is above or
    # below zero, so a flat trade is in ``trades`` and in neither of the other two.
    "FamilyCounts": "day:int, trades:int, won:int, lost:int",
    # The day's P&L as the journal recorded it (N12): from the owner's fills, before charges,
    # Live only. ``points`` are the kept minutes (``minute`` after IST midnight); a minute with
    # no row carries the one before it, and one that is not ``complete`` had a price older than
    # 60 s (drawn as a gap, never a zero). ``now`` is the figure of this instant, or null when
    # today has none; ``waiting`` how many open trades have no price young enough.
    "DayPoint": "minute:int, pnl_paise:int, complete:bool",
    "DayMark": "pnl_paise:int, at_ms:int",
    "DayNow": "pnl_paise:int, open_trades:int, closed_trades:int, fresh:bool, waiting:int, "
    "approximate:bool, at_ms:int",
    "DayCurve": "day:int, points:DayPoint[], best:DayMark|null, worst:DayMark|null, "
    "now:DayNow|null",
    # The levels the owner typed (null: not set), and which of them have spoken today.
    "DayLevels": "loss_paise:int|null, profit_paise:int|null, giveback_pct:int|null, "
    "giveback_floor_paise:int|null, version:int, spoken:LevelName[]",
    # What a trade held to expiry settles on, for its sheet: ``left_qty`` the units that ended
    # there, ``server_u`` the value the server has (an estimate when ``server_estimated``),
    # ``owner_u`` the owner's own, ``others`` how many other trades the value serves,
    # ``exercise_paise`` the estimate of what the exercise is charged, ``delivery`` whether the
    # contract is a stock's, which settles by delivery of the shares.
    "Settlement": "underlying:string, day:int, basis:SettleBasis, left_qty:int, "
    "server_u:int|null, server_estimated:bool, owner_u:int|null, others:int, "
    "exercise_paise:int|null, delivery:bool",
    "State": "enabled:bool, fills_today:int, open_trips:int, last_reconcile_ms:int|null, "
    "limits:Limits",
    "Limits": ", ".join(f"{k}:int" for k in LIMITS),
    "Done": "id:int|null, version:int|null, words:string|null",
    "Version": "version:int",
    # One leg of a trip on the trade sheet: its fill's time, side, price, source and order.
    "TripLeg": "trade_id:string, order_id:string, role:LegRole, action:Action, qty:int, "
    "price_u:int, exch_ts_ms:int, day:int, source:FillSource",
    # What OpenAlgo's records say about one order of a trip (M12.12: latency in ms, no broker's).
    "OrderRef": "order_id:string, strategy:string|null, surface:Surface, pricetype:string|null, "
    "placed_ms:int|null, rtt_ms:int|null, total_latency_ms:int|null",
}
# TRINETRA's regime at a trade's entry (J1): the index it was read for, and, when a fresh reading
# stood then (``known``), its label in TRINETRA's own words, its bias (bull, bear or neutral) and
# its confidence as "0.71". Null in ``TripDetail`` while the TRINETRA view is switched off.
RECORDS["TripContext"] = (
    "instrument:string, known:bool, label:string|null, bias:string|null, confidence:string|null"
)
# The results by that regime (J2): the largest group first, the trades with no reading counted
# apart, and the count under which a group says little. Null while the view is switched off.
RECORDS["RegimeSplit"] = "rows:BlockRow[], without:int, few:int"
# A picture on a trade (M14.4), without its bytes: the page shows it from the bridge's own address.
RECORDS["Photo"] = "id:int, kind:PhotoKind, width:int, height:int, bytes:int, created_ms:int"
# The picture itself, checked against its digest by the bridge before a byte is sent on.
RECORDS["PhotoFile"] = "id:int, file_mime:string, file_sha256:string, file_b64:string"
#: ``trip_get``'s answer: the trip, its legs, the owner's note and its orders' references.
# A row of the trades list: the trip and its mistake tags (the ids of its note's ``mistakes``).
RECORDS["TripRow"] = RECORDS["Trip"] + ", mistakes:int[]"
# A fill on the trade sheet: as executed (``qty`` is the whole fill), and ``trip_qty``, how much of
# it is this trip's (a reversal's fill closes one trip and opens the next: the rest is the other's).
RECORDS["TripFill"] = RECORDS["Fill"] + ", trip_qty:int"
# The trade sheet: the trip, its fills (each as executed, with this trip's part of it), the owner's
# note (its ``checklist`` is JSON text, ``[{"rule": ..., "yes": ...}]``, or empty), the excursion,
# the charges estimate of its orders (each order priced whole, this trip's share by quantity),
# Upstox's actual charges once every order of it has them (``charges_actual``), why it still
# carries the estimate where the owner could not tell (``charges_note``), the
# first entry order's round trip as OpenAlgo's latency record has it (``latency_ms``), and each
# order's label.
RECORDS["TripDetail"] = RECORDS["Trip"] + (
    ", legs:TripLeg[], fills:TripFill[], note:TripNote|null, excursion:Excursion|null, "
    "charges:ChargeEstimate|null, latency_ms:int|null, orders:OrderRef[], "
    "charges_actual:ChargeActual|null, charges_note?:string|null, settlement:Settlement|null, "
    "photos:Photo[], context:TripContext|null"
)


class Field(NamedTuple):
    """One field of a request or a record."""

    name: str
    type: str
    optional: bool = False


class OpSpec(NamedTuple):
    """One op: the route, its class, its request and its answer."""

    name: str
    method: str
    route: str
    cls: str
    req: str
    res: str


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


def base_type(typ: str) -> str:
    """The type without ``|null`` and ``[]``."""
    t = typ.strip()
    if t.endswith("|null"):
        t = t[:-5]
    if t.endswith("[]"):
        t = t[:-2]
    return t


def known_type(typ: str) -> bool:
    """True when a type is a primitive, an enum or a record of this file."""
    t = base_type(typ)
    return t in PRIMITIVES or t in ENUMS or t in RECORDS


def record(name: str) -> tuple[Field, ...]:
    """The fields of a record."""
    return parse_fields(RECORDS[name])


# The analytics filter: ``period`` today, week, month (when nothing is sent), fy or all, or the
# days ``from`` and ``to`` in its place; ``expiry`` expiry (opened on an index expiry day or the
# instrument's own) or non_expiry. Calendar keys are 20261109, 2026W45 and 202611; the heat
# map's weekday 0 is Monday.
_FILTER = (
    "mode?:Mode, strategy?:string, tag?:int, playbook?:int, from?:int, to?:int, "
    "expiry?:string, period?:string"
)
OPS = (
    OpSpec("state", "GET", "/state", "read", "", "State"),
    OpSpec(
        "trips",
        "GET",
        "/trips",
        "read",
        "mode?:Mode, status?:TripStatus, before?:int, limit?:int, strategy?:string, "
        "tag?:int, playbook?:int, from?:int, to?:int",
        "TripRow[]",
    ),
    OpSpec("trip_get", "GET", "/trips/<id>", "read", "id:int", "TripDetail"),
    OpSpec(
        "trip_update",
        "PATCH",
        "/trips/<id>",
        "write",
        "id:int, version:int, strategy_override?:string|null, setup_id?:int|null, "
        "risk_paise?:int|null, notes?:string, mistakes?:int[], checklist?:string, "
        "mood?:Mood|null, own_open_u?:int|null, own_open_day?:int|null, settle_level_u?:int|null",
        "Done",
    ),
    # M14.4: pictures on a trade. ``photo_add``'s id is the trade's; the other two take the
    # picture's own. The bridge answers ``photo_get`` with the picture itself.
    OpSpec("photo_add", "POST", "/trips/<id>/photos", "upload",
           "id:int, kind:PhotoKind, image_b64:string, request_id?:string", "Photo"),
    OpSpec("photo_get", "GET", "/photos/<id>", "picture", "id:int", "PhotoFile"),
    OpSpec("photo_remove", "DELETE", "/photos/<id>", "write", "id:int", "Done"),
    OpSpec("tags_list", "GET", "/tags", "read", "", "Tag[]"),
    OpSpec("tag_create", "POST", "/tags", "write", "kind:TagKind, name:string, "
           "colour?:TagColour, request_id?:string", "Done"),
    OpSpec("tag_update", "PATCH", "/tags/<id>", "write",
           "id:int, version:int, name?:string, colour?:TagColour, archived?:bool", "Done"),
    OpSpec("playbooks_list", "GET", "/playbooks", "read", "", "Playbook[]"),
    OpSpec("playbook_create", "POST", "/playbooks", "write",
           "name:string, name_alt?:string|null, description?:string, rules?:string[], "
           "default_risk_paise?:int|null, request_id?:string", "Done"),
    OpSpec("playbook_update", "PATCH", "/playbooks/<id>", "write",
           "id:int, version:int, name?:string, name_alt?:string|null, description?:string, "
           "rules?:string[], default_risk_paise?:int|null, archived?:bool", "Done"),
    OpSpec("analytics", "GET", "/analytics", "read", _FILTER, "Analytics"),
    OpSpec("reports_list", "GET", "/reports", "read", "kind?:ReportKind, limit?:int", "Report[]"),
    OpSpec("report_get", "GET", "/reports/<id>", "read", "id:int", "Report"),
    OpSpec("report_file", "GET", "/reports/<id>/file", "download", "id:int, format?:string",
           "ReportFile"),
    OpSpec("report_build", "POST", "/reports/build", "write",
           "kind:ReportKind, period?:string", "Done"),
    OpSpec("settings_get", "GET", "/settings", "read", "", "Settings"),
    OpSpec("settings_set", "PUT", "/settings", "write",
           "version:int, capital_base_paise?:int|null, eod_on?:bool, brief_on?:bool, "
           "weekly_on?:bool, monthly_on?:bool, fy_on?:bool, charges_plan?:ChargePlan, "
           "report_language?:string", "Done"),
    OpSpec("reconcile_now", "POST", "/reconcile", "reconcile", "", "Done"),
    # ``fy``: the year the financial year starts in (2026 for FY 2026-27); this year when absent.
    OpSpec("charges_reconcile", "GET", "/charges/reconcile", "read", "fy?:int",
           "ChargesReconcile"),
    # The order ticket's line (B6): read only, the order as the ticket holds it.
    OpSpec("charges_estimate", "GET", "/charges/estimate", "read",
           "exchange:string, symbol:string, action:Action, quantity:int, price_u:int, "
           "product:string", "OrderCharges"),
    # N12: the day's recorded P&L, and the levels it is told at (owner only, as every route).
    OpSpec("day_curve", "GET", "/day", "read", "", "DayCurve"),
    OpSpec("day_levels_get", "GET", "/day/levels", "read", "", "DayLevels"),
    OpSpec("day_levels_set", "PUT", "/day/levels", "write",
           "version:int, loss_paise?:int|null, profit_paise?:int|null, "
           "giveback_pct?:int|null, giveback_floor_paise?:int|null", "Done"),
)  # fmt: skip
#: Ops that no route of the bridge carries: the alerts desk, the family service and the alerts'
#: nudge call them. A nudge's three fields sit in the seal itself, beside ``op`` (alerts/nudge.py).
SERVICE_OPS = (
    OpSpec("delivery", "POST", "", "write",
           "report_id:int, channel:string, status:ReportStatus, reason?:string|null", "Done"),
    OpSpec("family_day", "GET", "", "read", "day:int", "FamilyCounts"),
    OpSpec("nudge", "POST", "", "write", "kind:NudgeKind, sandbox:bool, at:int", "Done"),
)  # fmt: skip
