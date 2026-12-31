"""The charges estimate (JA6, M14.2; design 5.6 as amended by cross-design Y23).

Everything this module produces is an estimate and is shown as "est." until Upstox's own charges
report replaces it (next release).

* Brokerage is charged per executed ORDER, not per fill: an order filled in three parts pays
  one brokerage.
* STT, exchange, SEBI and stamp are charged on each order's turnover for the day (the sum of
  its fills' quantity x price), by segment, each rounded half-up to the paisa PER ORDER before
  anything is added.
* GST is 18% of the order's brokerage, exchange and SEBI charges (the already rounded figures),
  half-up.
* ``RATE_CARD`` holds dated rows: for a day, the row with the greatest ``from_day`` not after it
  applies; a fill dated before a row's first date uses the earliest row. Brokerage rows carry a
  plan column and a group: an order sent through Upstox's API (every order SUDARSHAN and OpenAlgo
  place: ``API_SURFACES``), or any other (one placed in Upstox's own app, one Upstox made from a
  GTT, one rebuilt from its trade history, one whose surface is not known yet). The owner's plan
  is Upstox Plus: ``PLUS_ORDER_PAISE`` (Rs 30) an executed order, and ``API_ORDER_PAISE`` (Rs 10)
  for one sent through the API up to ``API_RATE_LAST`` (cross-design Y23; owner decision 7,
  settled on 1 Jan 2027 on Upstox's own posts and his word). An order whose surface is not known
  takes the plan's own price, the dearer one: overstating charges never reads better than the
  truth. Each of the three figures is one setting, which the card's rows and its edition follow.
  The ``standard`` plan is kept for the case where the owner changes plan.
* BSE, currency, commodity and any segment without a row are NOT MODELLED: the estimate says so
  and charges nothing, rather than guess.
* An order shared by two trades (a reversal: SELL 130 against a long of 65 closes it and opens a
  short of 65) is priced once, whole, and each trade takes its share by quantity (``allocate``):
  the cut points are rounded, never the shares, so the trades' shares add up to the order's own
  figures to the paisa and the day's total (review M1).

* An option that is exercised (or assigned) is its own segment, ``options_exercise``: the holder
  pays STT on the settlement value at the exercise rate and the writer none. A fill is taken as
  one only when it says so itself (``exercise``); how Upstox's records mark an exercise is still
  to be seen on a real one, so no fill says so yet. **No brokerage is estimated for it** (v0.26.0
  review, rv-money 6): nobody places an order at an exercise, the plan's price is "per executed
  order", and no rule of Upstox's for an exercise or an assignment was found (looked for on
  25 Dec 2026; its charges page could not be read). The tax is the law's and is the whole
  estimate; exchange, SEBI and stamp charges on it are not modelled either. What Upstox really
  takes shows when its charges of the expiry day are read, and should be checked once against a
  contract note.

Rates were read from the Upstox charges page on 14 Nov 2026 (summarised by a fetch tool, so every
row is also marked "to verify" against the page itself). Exchange rates moved on 1 Mar 2026 and
STT on 1 Apr 2026. The card starts on 1 Apr 2024, the first day of the oldest financial year
Upstox's reports reach: F&O STT was lower until 30 Sep 2024 (to verify against a contract note of
that time; the exchange's own rates before 1 Oct 2024 are not on the card, so a fill of April to
September 2024 takes the October 2024 exchange rate).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any, NamedTuple

from sudarshan.journal.core import kinds, money
from sudarshan.journal.core.pairing import MONTHS, product_class

DEFAULT_PLAN = "plus"
GST_RATE = Fraction(18, 100)
PARTS = ("brokerage", "stt", "exchange", "sebi", "stamp", "gst")
#: What a rate row without an earlier date is dated by: 1 April 2024, the first day of the oldest
#: financial year in reach of Upstox's reports.
CARD_START = 20240401
#: The day F&O STT rose in 2024 (the rates before it are the card's first rows).
STT_2024 = 20241001
#: What one executed order costs on the owner's Upstox Plus plan, in paise, when it is not sent
#: through Upstox's API: one placed in Upstox's own app, or one Upstox makes from a GTT.
PLUS_ORDER_PAISE = 3000
#: Upstox's price for an executed order sent through its API, on the Plus and the Basic plan
#: alike, with no opt-in, and not for an order from a GTT. Its own words, on its community's
#: Developer API board, read 1 Jan 2027: the offer's post ("available on Plus and Basic plan"),
#: a staff answer there to a Plus customer (Rs 10 for the order sent by API, Rs 30 for the one
#: placed on the platform) and the post "Upstox API orders stay at Rs 10 each in 2027". Users
#: there have reported days it was not applied, so every figure stays "est." until a contract
#: note is read.
API_ORDER_PAISE = 1000
#: The last day that price is known to hold (Upstox: "till 31st March 2027"; it has moved this
#: day before, each time later). From the next day an API order takes the plan's own price until
#: this value is moved. The day the offer began is not on those pages, so the card has it from
#: its first day: an order labelled as sent through the API is one this journal saw placed, and
#: the journal is younger than the offer.
API_RATE_LAST = 20270331
#: The surfaces whose orders reach Upstox through its API: everything SUDARSHAN and OpenAlgo
#: send. Upstox's own app, an order rebuilt from its trade history and a surface not known are
#: not among them.
API_SURFACES = frozenset({"api", "app", "telegram", "flow", "strategy_module", "python"})


def _rupees(paise: int) -> str:
    whole, part = divmod(paise, 100)
    return f"Rs {whole}{f'.{part:02d}' if part else ''}"


def _day_words(day: int) -> str:
    """``20270331`` as ``31 Mar 2027``."""
    d = money.to_date(day)
    return f"{d.day} {MONTHS[d.month - 1].title()} {d.year}"


#: The card as shipped: the day its statutory rates were read, its edition (bump it with any row
#: below), and the three brokerage settings, so a change of one names a new card by itself.
CARD_VERSION = (
    f"2026-11-14.3, Plus {_rupees(PLUS_ORDER_PAISE)} an order, "
    f"{_rupees(API_ORDER_PAISE)} through Upstox's API until {_day_words(API_RATE_LAST)}"
)


def _rate(text: str) -> Fraction:
    return Fraction(Decimal(text))


class Row(NamedTuple):
    """A statutory rate: ``rate`` is a fraction of the order's turnover."""

    from_day: int
    segment: str
    side: str  # BUY, SELL or BOTH
    kind: str  # stt, exchange, sebi or stamp
    rate: Fraction


class BrokerageRow(NamedTuple):
    """A flat brokerage per executed order, in paise, for a plan and a surface group."""

    from_day: int
    plan: str
    group: str  # api (sent through Upstox's API: ``API_SURFACES``) or app (any other order)
    paise: int


_SEGMENTS_FO = ("options", "futures")
_SEGMENTS_EQ = ("equity_delivery", "equity_intraday")
# to verify: every row below against https://upstox.com/brokerage-charges/ (read 14 Nov 2026).
RATE_CARD: tuple[Row, ...] = (
    # STT on the sell side of F&O: raised on 1 Apr 2026. To verify.
    # Until 30 Sep 2024 it was 0.0625% on options and 0.0125% on futures. To verify.
    Row(CARD_START, "options", "SELL", "stt", _rate("0.000625")),
    Row(STT_2024, "options", "SELL", "stt", _rate("0.001")),
    Row(20260401, "options", "SELL", "stt", _rate("0.0015")),
    Row(CARD_START, "futures", "SELL", "stt", _rate("0.000125")),
    Row(STT_2024, "futures", "SELL", "stt", _rate("0.0002")),
    Row(20260401, "futures", "SELL", "stt", _rate("0.0005")),
    # An exercised option: the holder's STT on the settlement value. To verify.
    Row(CARD_START, "options_exercise", "SELL", "stt", _rate("0.00125")),
    Row(20260401, "options_exercise", "SELL", "stt", _rate("0.0015")),
    Row(CARD_START, "equity_delivery", "BOTH", "stt", _rate("0.001")),
    Row(CARD_START, "equity_intraday", "SELL", "stt", _rate("0.00025")),
    # NSE transaction charges, both sides: raised on 1 Mar 2026. To verify.
    Row(CARD_START, "options", "BOTH", "exchange", _rate("0.000350300")),
    Row(20260301, "options", "BOTH", "exchange", _rate("0.000355300")),
    Row(CARD_START, "futures", "BOTH", "exchange", _rate("0.0000173")),
    Row(20260301, "futures", "BOTH", "exchange", _rate("0.0000183")),
    Row(CARD_START, "equity_delivery", "BOTH", "exchange", _rate("0.0000297")),
    Row(20260301, "equity_delivery", "BOTH", "exchange", _rate("0.0000307")),
    Row(CARD_START, "equity_intraday", "BOTH", "exchange", _rate("0.0000297")),
    Row(20260301, "equity_intraday", "BOTH", "exchange", _rate("0.0000307")),
    # SEBI turnover fee, Rs 10 a crore, every segment, both sides. To verify.
    *(Row(CARD_START, seg, "BOTH", "sebi", _rate("0.000001")) for seg in kinds.CHARGE_SEGMENTS[:4]),
    # Stamp duty, buy side only. To verify.
    Row(CARD_START, "options", "BUY", "stamp", _rate("0.00003")),
    Row(CARD_START, "futures", "BUY", "stamp", _rate("0.00002")),
    Row(CARD_START, "equity_delivery", "BUY", "stamp", _rate("0.00015")),
    Row(CARD_START, "equity_intraday", "BUY", "stamp", _rate("0.00003")),
)
#: The first day an API order is priced at the plan's own figure again.
_API_RATE_OVER = money.to_day(money.to_date(API_RATE_LAST) + timedelta(days=1))
# to verify against a contract note: Plus is listed by Upstox as "up to Rs 30 per order" and the
# standard plan at Rs 20; the API price is not on its charges page as it stands today (that page
# still says "valid till 31 Dec 2025").
BROKERAGE_CARD: tuple[BrokerageRow, ...] = (
    BrokerageRow(CARD_START, "plus", "app", PLUS_ORDER_PAISE),
    BrokerageRow(CARD_START, "plus", "api", API_ORDER_PAISE),
    BrokerageRow(_API_RATE_OVER, "plus", "api", PLUS_ORDER_PAISE),
    BrokerageRow(CARD_START, "standard", "app", 2000),
    BrokerageRow(CARD_START, "standard", "api", API_ORDER_PAISE),
    BrokerageRow(_API_RATE_OVER, "standard", "api", 2000),
)


def segment_of(exchange: str, symbol: str, product: str) -> str:
    """The charges segment of a fill, or ``not_modelled``."""
    ex, sym = str(exchange).upper(), str(symbol).upper()
    if ex == "NFO":
        if sym.endswith(("CE", "PE")):
            return "options"
        if sym.endswith("FUT"):
            return "futures"
        return "not_modelled"
    if ex == "NSE":
        return "equity_intraday" if product_class(product) == "intraday" else "equity_delivery"
    return "not_modelled"


def _statutory(segment: str, side: str, kind: str, day: int) -> Fraction:
    rows = [
        r for r in RATE_CARD if r.segment == segment and r.kind == kind and r.side in (side, "BOTH")
    ]
    if not rows:
        return Fraction(0)
    rows.sort(key=lambda r: r.from_day)
    chosen = rows[0]
    for r in rows:
        if r.from_day <= day:
            chosen = r
    return chosen.rate


def brokerage_paise(plan: str, surface: str | None, day: int) -> int:
    """Brokerage of one executed order, in paise, for a plan on a day. An order is priced as one
    sent through Upstox's API only when its surface says so; any other, one with no surface yet
    included, takes the plan's own price."""
    if plan not in kinds.CHARGE_PLANS:
        raise ValueError(f"unknown plan: {plan!r}")
    group = "api" if surface in API_SURFACES else "app"
    rows = [r for r in BROKERAGE_CARD if r.plan == plan and r.group == group]
    rows.sort(key=lambda r: r.from_day)
    chosen = rows[0]
    for r in rows:
        if r.from_day <= day:
            chosen = r
    return chosen.paise


def _round(turnover_u: int, rate: Fraction) -> int:
    value = Fraction(turnover_u, money.U_PER_PAISE) * rate
    return money.div_half_up(value.numerator, value.denominator)


def estimate_order(
    fills: Iterable[Mapping[str, Any]], plan: str = DEFAULT_PLAN
) -> tuple[dict[str, int], bool]:
    """The estimate of one order's fills (one order, one day): ``(parts, modelled)``.

    Every part is in paise, rounded half-up for this order; ``total`` is their sum.
    """
    rows = list(fills)
    first = rows[0]
    segment = segment_of(first["exchange"], first["symbol"], first["product"])
    if segment == "options" and first.get("exercise") is True:
        segment = "options_exercise"
    parts = dict.fromkeys(PARTS, 0)
    if segment == "not_modelled":
        parts["total"] = 0
        return parts, False
    day = int(first["day"])
    side = str(first["action"]).upper()
    turnover = sum(money.value_u(int(f["qty"]), int(f["price_u"])) for f in rows)
    if segment != "options_exercise":  # no order was placed: see the module's words
        parts["brokerage"] = brokerage_paise(plan, first.get("surface"), day)
    for kind in ("stt", "exchange", "sebi", "stamp"):
        parts[kind] = _round(turnover, _statutory(segment, side, kind, day))
    taxable = parts["brokerage"] + parts["exchange"] + parts["sebi"]
    parts["gst"] = money.div_half_up(taxable * GST_RATE.numerator, GST_RATE.denominator)
    parts["total"] = sum(parts[k] for k in PARTS)
    return parts, True


def allocate(parts: Mapping[str, int], before: int, take: int, whole: int) -> dict[str, int]:
    """The share of one order's charges (``parts`` as ``estimate_order`` gives them) that its
    units ``before`` to ``before + take`` carry, of its ``whole`` quantity: each part split by
    quantity at cut points rounded half-up, so the shares of all its holders add up exactly."""
    whole = max(int(whole), before + take, 1)
    out = {
        k: money.div_half_up(int(parts[k]) * (before + take), whole)
        - money.div_half_up(int(parts[k]) * before, whole)
        for k in PARTS
    }
    out["total"] = sum(out[k] for k in PARTS)
    return out


def _answer(total: Mapping[str, int], modelled: bool, plan: str, orders: int) -> dict[str, Any]:
    return {
        "parts": {
            "brokerage_paise": total["brokerage"],
            "stt_paise": total["stt"],
            "exchange_paise": total["exchange"],
            "sebi_paise": total["sebi"],
            "stamp_paise": total["stamp"],
            "gst_paise": total["gst"],
            "total_paise": total["total"],
        },
        "modelled": modelled,
        "plan": plan,
        "orders": orders,
    }


def estimate_shared(
    orders: Mapping[Any, tuple[list[Mapping[str, Any]], int, int, int]], plan: str = DEFAULT_PLAN
) -> dict[str, Any]:
    """The estimate of one trade's part of its orders: each value is (the order's every fill of
    the day, the units of it before this trade's, this trade's units, the order's quantity). The
    order is priced whole and this trade takes its share (``allocate``)."""
    total = dict.fromkeys((*PARTS, "total"), 0)
    modelled = True
    for rows, before, take, whole in orders.values():
        parts, ok = estimate_order(rows, plan)
        modelled = modelled and ok
        share = allocate(parts, before, take, whole)
        for k in total:
            total[k] += share[k]
    return _answer(total, modelled, plan, len(orders))


def estimate(fills: Iterable[Mapping[str, Any]], plan: str = DEFAULT_PLAN) -> dict[str, Any]:
    """The estimate of a set of fills (a trip's, a day's): orders found by ``order_id`` and day.

    Fills carry ``order_id``, ``day``, ``action``, ``qty``, ``price_u``, ``exchange``,
    ``symbol``, ``product`` and ``surface``. Returns ``{"parts", "modelled", "plan", "orders"}``;
    ``modelled`` is False when any order is in a segment this card does not cover (its charges
    are then left out, not guessed).
    """
    orders: dict[tuple[str, str, int], list[Mapping[str, Any]]] = {}
    for f in fills:
        key = (str(f.get("mode") or "live"), str(f["order_id"]), int(f["day"]))
        orders.setdefault(key, []).append(f)
    total = dict.fromkeys((*PARTS, "total"), 0)
    modelled = True
    for rows in orders.values():
        parts, ok = estimate_order(rows, plan)
        modelled = modelled and ok
        for k in total:
            total[k] += parts[k]
    return _answer(total, modelled, plan, len(orders))


def estimate_gap(estimate_paise: int, actual_paise: int) -> dict[str, Any]:
    """Estimate against Upstox's actual for a month: flagged when it is off by more than 5%."""
    diff = estimate_paise - actual_paise
    pct = money.ratio_str(diff * 100, actual_paise, 2) if actual_paise else None
    return {
        "diff_paise": diff,
        "diff_pct": pct,
        "flagged": bool(actual_paise) and abs(diff) * 100 > 5 * actual_paise,
    }
