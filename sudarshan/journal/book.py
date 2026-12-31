"""The journal's writes: the day replay, and the owner's own fields (JB4, M14.1, M14.4, M14.5).

**The replay** (design 5.1, as the coordinator's JB4 reads it). After a read wrote or corrected
fills, every instrument and product class those fills touch is paired again with
``core/pairing.py``, from the start of the earliest trip still reaching that moment (a carried
trip begins days before), so a late fill with an earlier exchange time lands where it belongs
(P8). The new trips are matched to the stored ones by their identity, the instant they opened and
their side:

* a stored trip that is made again keeps its id, its version and everything the owner wrote on
  it, and takes the new figures (more legs, its close, a corrected average);
* a stored trip that is not made again has changed: with nothing of the owner's on it, it goes
  (with its legs and price path); with a note, a strategy of the owner's, a playbook or a planned
  risk, it is kept as ``orphan`` with its figures as they were and no legs, so the owner never
  loses what he wrote. If the same trip is made again later (a withdrawn fill comes back), the
  orphan is matched and comes back to life;
* a new trip takes its strategy from the label of its first entry's order.

**What the journal did not see** (review B1). A carry key's first fill is the journal's first
sight of it: the account's overnight positions (a derivative) or holdings (a share) are read once
then, through the portfolio, and what was held is kept in ``key_opening``. The pairing starts from
it (``pairing.held_before``), so the trip that runs off a position held before the journal is
``unmatched``, never an open trade on the other side; a share's sale past what the journal saw
bought is unmatched even with nothing read. A read that does not happen is tried again at the
next replay of the key. An open trip whose contract's own expiry day has passed is ``expired``
(the close check marks the day's own at 16:05, ``expire_open``); the replay keeps a trip the check
marked so, unless a later fill closes it.

**A share trade whose sale was not seen** (verification N2). The opening is read once, and
the catch-up reaches back 3 trading days, so after the journal was off for longer an open share
trade whose sale it missed would stay an open LONG for ever. The 22:00 catch-up therefore counts
again (``recount_shares``): each open delivery trade of a share not traded that day is held
against Upstox's holdings, and where the account holds fewer shares than the trade, what it
holds is kept as of that day (``key_recount``). The pairing ends the trade there as ``unmatched``
(its closing was not seen, ``pairing.unclosed``) and goes on from the quantity counted. A count
is read again each night until the share's next fill, so a read that was wrong is put right and
the trade comes back. More shares than the trade change nothing. Derivatives are not counted
again: a contract left open ends at its expiry.

Charges are estimated per trip from its orders (``core/charges.py``: brokerage per order, the
rest on each order's turnover), so net = gross - est. charges once it closes. An order shared by
two trips (a reversal) is priced once, whole, and each trip takes its share by quantity, in the
pairing's order, so the day's trips add up to the day's estimate (review M1); whether the trip's
segment is estimated at all is kept beside it (``charges_modelled``). Whether the trip opened
on its own expiry and on an index expiry comes from the master contract, read before the
transaction; a fact that could not be read keeps what the trip had.

**The owner's fields** (trip_update, tags, playbooks): each change names the version it was
decided on and moves it by one; a stale one writes nothing (mutation target 24). The replay never
moves a version.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sudarshan.portfolio.core.kinds import QTY_SCALE

from . import actual, finish
from .core import charges as charges_core
from .core import kinds, pairing
from .core.money import day_start_ms as money_day_start
from .core.money import ist_day, to_date
from .openalgo_ro import MANUAL, RecordsUnavailable, records_for
from .portfolio import PortfolioUnavailable, link_for
from .store import Invalid, NotFound, Refused, Scope, Tx

log = logging.getLogger("sudarshan.journal.book")

OWNER = Scope.owner()
#: What a trip carries from the pairing, written again at every replay.
PAIRED = (
    "exchange", "symbol", "product", "product_class", "side", "qty_max", "held_qty", "entry_qty",
    "exit_qty", "entry_value_u", "exit_value_u", "entry_avg_u", "exit_avg_u", "opened_ms", "closed_ms",
    "open_day", "close_day", "status", "gross_paise", "hold_s",
)  # fmt: skip
#: What the owner writes on a trip; any of it set keeps the trip as an orphan instead of losing it.
OWNERS_FIELDS = ("strategy_override", "setup_id", "risk_paise", "own_open_u")


@dataclass
class Facts:
    """What the master contract says, read before the transaction: each instrument key's own
    expiry, and which of ``checked_days`` an index option expires on. ``plan`` is the charges
    estimate's plan from the settings. ``openings`` are what was held of each carry key read at
    its first sight, ``(exchange, symbol, product class) -> (qty, source)``, as of the start of
    ``opening_day`` (the read's IST day, at ``opening_ms``); the transaction keeps them."""

    expiries: dict[str, int | None] = field(default_factory=dict)
    index_days: set[int] = field(default_factory=set)
    checked_days: set[int] = field(default_factory=set)
    plan: str = charges_core.DEFAULT_PLAN
    openings: dict[tuple[str, str, str], tuple[int, str]] = field(default_factory=dict)
    opening_day: int | None = None
    opening_ms: int | None = None


def _pclass(product: str) -> str | None:
    try:
        return pairing.product_class(product)
    except ValueError:
        return None


def keys_touched(tx: Tx, mode: str, days: Iterable[int]) -> dict[tuple[str, str, str], int]:
    """Each (exchange, symbol, product class) with a fill on ``days``, and its earliest fill."""
    found: dict[tuple[str, str, str], int] = {}
    for day in sorted(set(days)):
        for fill in tx.fills_of(mode, day=day):
            pclass = _pclass(fill["product"])
            if pclass is None:
                continue
            key = (fill["exchange"], fill["symbol"], pclass)
            found[key] = min(found.get(key, fill["exch_ts_ms"]), fill["exch_ts_ms"])
    return found


def expiry_of(exchange: str, symbol: str, instrument_key: str | None,
              expiries: Mapping[str, int | None]) -> int | None:  # fmt: skip
    """A contract's own expiry day: the master's, else the one its symbol carries (the master
    drops a contract once it has expired). A share has none."""
    if str(exchange).upper() in pairing.CASH_EXCHANGES:
        return None
    return expiries.get(instrument_key or "") or pairing.symbol_expiry(symbol)


def owned(tx: Tx, trip: Mapping[str, Any]) -> bool:
    """Whether the owner put anything on a trip: a note, a strategy, a playbook, a risk, a
    picture."""
    if any(trip.get(name) is not None for name in OWNERS_FIELDS):
        return True
    trip_id = int(trip["id"])
    return tx.note_of(trip_id) is not None or bool(tx.photos_of(trip_id))


OrderKey = tuple[str, int]
#: An order a trip holds part of: the order's every fill of the day, the units of it before the
#: trip's share, and the order's quantity (review M1).
OrderShare = tuple[list[Mapping[str, Any]], int, int]


def _row(fill: Mapping[str, Any], qty: int, refs: Mapping[str, Mapping[str, Any]],
         mode: str) -> dict[str, Any]:  # fmt: skip
    ref = refs.get(fill["order_id"]) or {}
    return {
        "mode": mode, "order_id": fill["order_id"], "day": fill["day"], "action": fill["action"],
        "qty": qty, "price_u": fill["price_u"], "exchange": fill["exchange"],
        "symbol": fill["symbol"], "product": fill["product"], "surface": ref.get("surface"),
    }  # fmt: skip


def portions(legs: Iterable[Mapping[str, Any]],
             by_trade: Mapping[str, Mapping[str, Any]]) -> dict[OrderKey, int]:  # fmt: skip
    """A trip's units of each of its orders, by (order id, day)."""
    out: dict[OrderKey, int] = {}
    for leg in legs:
        fill = by_trade[leg["trade_id"]]
        key = (str(fill["order_id"]), int(fill["day"]))
        out[key] = out.get(key, 0) + int(leg["qty"])
    return out


def charges_of(legs: Iterable[Mapping[str, Any]], by_trade: Mapping[str, Mapping[str, Any]],
               refs: Mapping[str, Mapping[str, Any]], mode: str, plan: str,
               orders: Mapping[OrderKey, OrderShare] | None = None) -> dict[str, Any]:  # fmt: skip
    """The charges estimate of a trip's orders (``ChargeEstimate``). ``legs`` carry ``trade_id``
    and ``qty``. With ``orders`` (each order of the trip: its every fill, the units of it before
    this trip's, its quantity) each order is priced whole and the trip takes its share by
    quantity, so a reversal's order pays one brokerage between its two trips (review M1); without
    them, each leg's part of its fill is priced as an order of its own."""
    legs = list(legs)
    if orders is None:
        rows = [_row(by_trade[leg["trade_id"]], int(leg["qty"]), refs, mode) for leg in legs]
        return charges_core.estimate(rows, plan)
    shared = {}
    for key, take in portions(legs, by_trade).items():
        fills, before, whole = orders[key]
        rows = [_row(f, int(f["qty"]), refs, mode) for f in fills]
        shared[key] = (rows, before, take, whole)
    return charges_core.estimate_shared(shared, plan)


def order_context(tx: Tx, mode: str, order_ids: Iterable[str]) -> dict[OrderKey, list]:
    """Every fill of each order, by (order id, day)."""
    out: dict[OrderKey, list] = {}
    for fill in tx.fills_of_orders(mode, order_ids):
        out.setdefault((str(fill["order_id"]), int(fill["day"])), []).append(fill)
    return out


def shares_of(tx: Tx, row: Mapping[str, Any],
              order_ids: Iterable[str]) -> dict[OrderKey, OrderShare]:  # fmt: skip
    """Each order of a stored trip with its every fill, the units of it the trips opened before
    this one hold, and its quantity: the trip's share of the order's charges (review M1), for
    the trade sheet and the tax pack, as the replay gave it."""
    whole = order_context(tx, row["mode"], order_ids)
    me = (int(row["opened_ms"]), int(row["id"]))
    before: dict[OrderKey, int] = {}
    for leg in tx.order_legs(row["mode"], order_ids):
        if (int(leg["opened_ms"]), int(leg["trip_id"])) < me:
            key = (str(leg["order_id"]), int(leg["day"]))
            before[key] = before.get(key, 0) + int(leg["qty"])
    return {
        key: (fills, before.get(key, 0), sum(int(f["qty"]) for f in fills))
        for key, fills in whole.items()
    }


def trip_values(trip: Mapping[str, Any], by_trade: Mapping[str, Mapping[str, Any]],
                refs: Mapping[str, Mapping[str, Any]], mode: str, facts: Facts,
                orders: Mapping[OrderKey, OrderShare] | None = None) -> dict[str, Any]:  # fmt: skip
    """The columns of a stored trip from a paired one (the owner's fields excepted)."""
    values = {name: trip[name] for name in PAIRED}
    # An unmatched trip may hold no entry the journal saw: its first leg names it then.
    first = next((leg for leg in trip["legs"] if leg["role"] == "entry"), trip["legs"][0])
    fill = by_trade[first["trade_id"]]
    ref = refs.get(fill["order_id"]) or {}
    values["mode"] = mode
    values["instrument_key"] = fill.get("instrument_key") or ""
    values["strategy"] = ref.get("strategy") or MANUAL
    estimate = charges_of(trip["legs"], by_trade, refs, mode, facts.plan, orders)
    est = int(estimate["parts"]["total_paise"])
    values["charges_est_paise"] = est
    values["charges_modelled"] = bool(estimate["modelled"])
    values["net_paise"] = trip["gross_paise"] - est if trip["status"] == "closed" else None
    key = values["instrument_key"]
    if key and key in facts.expiries:
        values["own_expiry_day"] = facts.expiries[key] == trip["open_day"]
    if trip["open_day"] in facts.checked_days:
        values["index_expiry_day"] = trip["open_day"] in facts.index_days
    return values


def window(tx: Tx, mode: str, key: tuple[str, str, str],
           from_ms: int) -> tuple[list[dict[str, Any]], int]:  # fmt: skip
    """The stored trips a replay from ``from_ms`` reaches, and the instant its pairing starts:
    the opening of the earliest trip still reaching it. A trip that ended at that instant shares
    its last fill with the one that opened there (a reversal: SELL 130 closing a long of 65 and
    opening a short of 65), so the window goes back to its opening too, and so on; otherwise a
    replay of a later day paired the reversal's whole fill as an entry (SELL 130 short). An
    orphan never pulls the window back (it may be months old); one inside it can still be
    matched and come back."""
    exchange, symbol, pclass = key
    anchor = from_ms
    while True:
        reaching = tx.trips_of_key(mode, exchange, symbol, pclass, anchor)
        earliest = min([anchor, *(t["opened_ms"] for t in reaching if t["status"] != "orphan")])
        if earliest == anchor:
            return reaching, anchor
        anchor = earliest


def _start(tx: Tx, mode: str, key: tuple[str, str, str], anchor: int,
           fills: list[dict[str, Any]], opening: Mapping[str, Any] | None,
           facts: Facts) -> int:  # fmt: skip
    """What was held of a key before the first of ``fills``: from its kept opening, only when
    the window begins at the key's first fill the journal holds (after that every earlier trip
    ended at 0); else 0."""
    exchange, symbol, pclass = key
    if opening is None or tx.fill_before(mode, exchange, symbol, pclass, anchor):
        return 0
    first = next((f for f in fills if f["source"] != "withdrawn"), None)
    expiry = expiry_of(exchange, symbol, (first or {}).get("instrument_key"), facts.expiries)
    return pairing.held_before(
        opening, fills, cash=pairing.cash_carry(exchange, pclass), expiry_day=expiry
    )


def _ended_day(hit: Mapping[str, Any] | None, exchange: str, values: Mapping[str, Any],
               facts: Facts, today: int) -> int | None:  # fmt: skip
    """The day a trade that still holds units ended at its contract's expiry: the day a job of
    that day marked it already, else its expiry day once that has passed; None while it trades."""
    if hit is not None and (hit.get("expired_day") or hit["status"] == pairing.EXPIRED):
        return int(hit.get("expired_day") or hit["close_day"])
    expiry = expiry_of(exchange, values["symbol"], values["instrument_key"], facts.expiries)
    return expiry if pairing.past_expiry(exchange, expiry, today, after_close=False) else None


def replay_tx(tx: Tx, mode: str, days: Iterable[int], now: int, facts: Facts,
              keys: Mapping[tuple[str, str, str], int] | None = None) -> dict[str, int]:  # fmt: skip
    """Pair again every instrument the fills of ``days`` touch, and each of ``keys`` (a key and
    the instant to pair it from), and bring the stored trips to what the pairing makes now (see
    the module's words). Returns counts."""
    counts = {"keys": 0, "new": 0, "kept": 0, "orphaned": 0, "forgotten": 0, "unmatched": 0,
              "expired": 0}  # fmt: skip
    today = ist_day(now)
    days = list(days)
    written: set[int] = set()
    for key, (qty, source) in facts.openings.items():
        if facts.opening_day is not None and facts.opening_ms is not None:
            tx.opening_put(mode, key, qty, facts.opening_day, source, facts.opening_ms, now)
    openings = tx.openings_of(mode)
    recounts = tx.recounts_of(mode)
    touched = keys_touched(tx, mode, days)
    for key, from_ms in (keys or {}).items():
        touched[key] = min(touched.get(key, from_ms), from_ms)
    for (exchange, symbol, pclass), from_ms in touched.items():
        counts["keys"] += 1
        reaching, anchor = window(tx, mode, (exchange, symbol, pclass), from_ms)
        stored = [t for t in reaching if t["opened_ms"] >= anchor]
        fills = [
            f
            for f in tx.fills_of(mode, since_ms=anchor, key=(exchange, symbol))
            if _pclass(f["product"]) == pclass
        ]
        held = _start(tx, mode, (exchange, symbol, pclass), anchor, fills,
                      openings.get((exchange, symbol, pclass)), facts)  # fmt: skip
        # A recount speaks for the start of its day: one a fill before the window already
        # reaches (that day or later) was applied to the trips before the window.
        counted = recounts.get((exchange, symbol, pclass)) or []
        if counted:
            last = tx.last_fill_day(mode, exchange, symbol, pclass, anchor)
            counted = [c for c in counted if last is None or c[0] > last]
        pair_key = (mode, exchange, symbol, pclass)
        made = pairing.pair_fills(fills, {pair_key: held}, {pair_key: counted})
        by_trade = {f["trade_id"]: f for f in fills}
        refs = tx.order_refs(mode, {f["order_id"] for f in fills})
        # Each order priced whole: the units of it before the window belong to earlier trips,
        # then each trip of the window takes the next of them, in the pairing's order.
        whole = order_context(tx, mode, {f["order_id"] for f in fills})
        given = {k: sum(int(f["qty"]) for f in v if int(f["exch_ts_ms"]) < anchor)
                 for k, v in whole.items()}  # fmt: skip
        # Trips that open at one instant on one side (fills in the same millisecond) are
        # matched in the order they were made, so a replay never swaps their ids.
        known: dict[tuple[int, str], list[dict[str, Any]]] = {}
        for t in sorted(stored, key=lambda t: int(t["id"])):
            known.setdefault((t["opened_ms"], t["side"]), []).append(t)
        matched: set[int] = set()
        for trip in made:
            shares: dict[OrderKey, OrderShare] = {}
            for key, take in portions(trip["legs"], by_trade).items():
                fills_of_order = whole.get(key) or [
                    by_trade[leg["trade_id"]] for leg in trip["legs"]
                    if (str(by_trade[leg["trade_id"]]["order_id"]),
                        int(by_trade[leg["trade_id"]]["day"])) == key
                ]  # fmt: skip
                total = sum(int(f["qty"]) for f in fills_of_order)
                shares[key] = (fills_of_order, given.get(key, 0), total)
                given[key] = given.get(key, 0) + take
            values = trip_values(trip, by_trade, refs, mode, facts, shares)
            hits = [t for t in known.get((trip["opened_ms"], trip["side"]), [])
                    if t["id"] not in matched]  # fmt: skip
            hit = hits[0] if hits else None
            values.update(finish.NO_RESULT, gross_paise=values["gross_paise"],
                          net_paise=values["net_paise"], hold_s=values["hold_s"],
                          expired_day=None)  # fmt: skip
            if finish.still_held(values):
                ended = _ended_day(hit, exchange, values, facts, today)
                if ended is not None:
                    values.update(finish.ended_at_expiry(values, ended))
            counts["unmatched"] += values["status"] == pairing.UNMATCHED
            counts["expired"] += values["status"] == pairing.EXPIRED
            if hit is not None:
                trip_id = int(hit["id"])
                tx.touch("round_trip", trip_id, values, now)
                matched.add(trip_id)
                counts["kept"] += 1
            else:
                trip_id = tx.trip_insert(values, now)
                counts["new"] += 1
            written.add(trip_id)
            legs = [(int(by_trade[leg["trade_id"]]["id"]), leg["role"], leg["qty"])
                    for leg in trip["legs"]]  # fmt: skip
            tx.legs_replace(trip_id, legs, now)
        for trip in stored:
            if trip["id"] in matched or trip["status"] == "orphan":
                continue
            if owned(tx, trip):
                tx.touch("round_trip", int(trip["id"]), {"status": "orphan"}, now)
                tx.legs_replace(int(trip["id"]), [], now)
                counts["orphaned"] += 1
            else:
                tx.trip_forget(int(trip["id"]))
                counts["forgotten"] += 1
    # A trade its fills do not finish takes its result from what else is known, then Upstox's
    # actual charges, where the orders have them, go back over the estimate.
    finish.apply(tx, written, facts.plan, now)
    actual.after_replay(tx, mode, days, written, facts.plan, now)
    return counts


async def _thread(fn):
    return await asyncio.get_running_loop().run_in_executor(None, fn)


def _whole(qty_u: Any) -> int:
    """A quantity in ``qty_u`` (x 10^6) as whole units, toward zero; 0 for anything else."""
    if not isinstance(qty_u, int) or isinstance(qty_u, bool):
        return 0
    return qty_u // QTY_SCALE if qty_u >= 0 else -((-qty_u) // QTY_SCALE)


async def _rows(read) -> list[Mapping[str, Any]] | None:
    """The rows of one portfolio read, or None when it did not happen (asked again later)."""
    try:
        answer = await read()
    except PortfolioUnavailable:
        return None
    if answer.get("state") != "ok" or not isinstance(answer.get("data"), list):
        return None
    return [r for r in answer["data"] if isinstance(r, Mapping)]


#: After a read of what was held that did not happen, the next is not asked for this long, so a
#: portfolio that is down is not asked at every replay.
OPENINGS_RETRY_MS = 60_000


async def read_openings(service: Any, need: Mapping[tuple[str, str, str], str]) -> Facts:
    """What was held of each carry key at first sight (``need``: key -> instrument key), as of
    the start of today: a derivative from Upstox's overnight quantity in a carry product, a share
    from its holdings (settled and yesterday's). Each read is one call for every key; a key whose
    read did not happen is left out, so a later replay asks again (not within
    OPENINGS_RETRY_MS of a read that did not happen)."""
    now = service.clock()
    facts = Facts(opening_day=ist_day(now), opening_ms=now)
    failed = service.parts.get("openings_failed_ms")
    if isinstance(failed, int) and now - failed < OPENINGS_RETRY_MS:
        return facts
    link = link_for(service)
    shares = {k: ik for k, ik in need.items() if pairing.cash_carry(k[0], k[2])}
    others = {k: ik for k, ik in need.items() if k not in shares}
    if others and (rows := await _rows(link.positions)) is not None:
        held: dict[str, int] = {}
        for row in rows:
            if str(row.get("product") or "").upper() in ("I", "CO", "MIS"):
                continue
            ik = str(row.get("instrument_key") or "")
            held[ik] = held.get(ik, 0) + _whole(row.get("overnight_qty_u"))
        for key, ik in others.items():
            facts.openings[key] = (held.get(ik, 0), "positions")
    if shares and (rows := await _rows(link.holdings)) is not None:
        held = _held_shares(rows)
        for key, ik in shares.items():
            facts.openings[key] = (held.get(ik, 0), "holdings")
    if len(facts.openings) < len(need):
        service.parts["openings_failed_ms"] = now
    return facts


def _held_shares(rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Upstox's holdings by instrument key: settled and yesterday's (T1) shares."""
    held: dict[str, int] = {}
    for row in rows:
        ik = str(row.get("instrument_key") or "")
        held[ik] = held.get(ik, 0) + _whole(row.get("qty_u")) + _whole(row.get("t1_qty_u"))
    return held


def _to_recount(tx: Tx, today: int) -> dict[tuple[str, str, str], dict[str, Any]]:
    """The share keys to hold against Upstox's holdings tonight (see ``recount_shares``): each
    with its instrument key, the day its count speaks for, the instant to pair it again from,
    and ``open_qty``, the open trade's quantity (None for a count read again)."""
    found: dict[tuple[str, str, str], dict[str, Any]] = {}
    for trip in tx.rows("round_trip", mode="live", status=pairing.OPEN):
        key = (trip["exchange"], trip["symbol"], trip["product_class"])
        if not pairing.cash_carry(key[0], key[2]) or not trip["instrument_key"]:
            continue
        # A share traded today is left for another night: what its holdings say on the day of
        # a trade is not known (verification N4).
        if tx.last_fill_day("live", *key) == today:
            continue
        found[key] = {"ik": trip["instrument_key"], "day": today,
                      "from_ms": int(trip["opened_ms"]),
                      "open_qty": int(trip["entry_qty"]) - int(trip["exit_qty"])}  # fmt: skip
    for key, counted in tx.recounts_of("live").items():
        day = counted[-1][0]
        last = tx.last_fill_day("live", *key)
        if key in found or not pairing.cash_carry(key[0], key[2]) or (last or 0) >= day:
            continue
        # Counted, and no fill of the share since: read again, so a wrong read is put right.
        trips = [t for t in tx.rows("round_trip", mode="live", exchange=key[0], symbol=key[1])
                 if t["product_class"] == key[2] and t["instrument_key"]]  # fmt: skip
        if trips:
            found[key] = {"ik": trips[-1]["instrument_key"], "day": day,
                          "from_ms": money_day_start(day), "open_qty": None}  # fmt: skip
    return found


async def recount_shares(service: Any, today: int, now: int) -> str:
    """Hold the open delivery trades of shares against Upstox's holdings (verification N2; the
    module's words). Called by the 22:00 catch-up once today's trades are read, under the live
    capture's lock (it pairs again). Returns the job log's line; raises PortfolioUnavailable when
    the holdings could not be read, so the catch-up asks again."""
    store = service.store
    wanted = await _thread(lambda: store.read(OWNER, lambda tx: _to_recount(tx, today)))
    if not wanted:
        return "holdings: no open share trade to check"
    rows = await _rows(link_for(service).holdings)
    if rows is None:
        raise PortfolioUnavailable("failed", "the holdings could not be read")
    held = _held_shares(rows)
    facts = await gather_facts(service, "live", [])

    def write(tx):
        again: dict[tuple[str, str, str], int] = {}
        for key, want in _to_recount(tx, today).items():  # as the journal stands now
            have = held.get(want["ik"], 0)
            if want["open_qty"] is not None and have >= want["open_qty"]:
                continue
            if tx.recount_put("live", key, want["day"], have, "holdings", now, now):
                again[key] = want["from_ms"]
        if again:
            replay_tx(tx, "live", [], now, facts, keys=again)
        return len(again)

    changed = await _thread(lambda: store.write(OWNER, write))
    if changed:
        log.warning("%d open share trades are not in Upstox's holdings as the journal has them; "
                    "counted again from the holdings", changed)  # fmt: skip
    return (f"holdings: {len(wanted)} share {'trade' if len(wanted) == 1 else 'trades'} checked, "
            f"{changed} counted again")  # fmt: skip


async def gather_facts(service: Any, mode: str, days: Iterable[int]) -> Facts:
    """The master's facts for the fills of ``days``, the settings' plan, and what was held of
    each live carry key seen for the first time, read off the loop."""
    store, wanted = service.store, sorted(set(days))

    def read(tx):
        fills = [f for d in wanted for f in tx.fills_of(mode, day=d)]
        need: dict[tuple[str, str, str], str] = {}
        if mode == "live":
            kept = tx.openings_of(mode)
            for f in fills:
                key = (f["exchange"], f["symbol"], _pclass(f["product"]))
                if key[2] == "carry" and key not in kept and f["source"] != "withdrawn":
                    need.setdefault(key, f.get("instrument_key") or "")
        keys = {f["instrument_key"] for f in fills} - {""}
        return keys, tx.settings().get("charges_plan") or charges_core.DEFAULT_PLAN, need

    keys, plan, need = await _thread(lambda: store.read(OWNER, read))
    facts = await read_openings(service, need) if need else Facts()
    facts.plan = plan if plan in kinds.CHARGE_PLANS else charges_core.DEFAULT_PLAN
    records = records_for(service)
    try:
        listings = await _thread(lambda: records.instruments(keys))
        facts.expiries = {k: listings[k].expiry_day for k in keys if k in listings}
    except RecordsUnavailable:
        pass
    try:
        facts.index_days = await _thread(lambda: records.index_expiry_days(wanted))
        facts.checked_days = set(wanted)
    except RecordsUnavailable:
        pass
    return facts


async def replay(service: Any, mode: str, days: Iterable[int]) -> dict[str, int]:
    """The replay of ``days`` for ``mode``, in one store transaction; counts logged."""
    wanted = sorted(set(days))
    if not wanted or service.store is None:
        return {}
    facts = await gather_facts(service, mode, wanted)
    now, store = service.clock(), service.store
    counts = await _thread(
        lambda: store.write(OWNER, lambda tx: replay_tx(tx, mode, wanted, now, facts))
    )
    log.info(
        "%s trips paired again over %d days: %d instruments, %d new, %d kept, %d orphaned, "
        "%d gone, %d not seen opened, %d ended at expiry", mode, len(wanted), counts["keys"],
        counts["new"], counts["kept"], counts["orphaned"], counts["forgotten"],
        counts["unmatched"], counts["expired"],
    )  # fmt: skip
    return counts


async def replay_due(service: Any, now: int) -> int:
    """Pair again, once, the instruments an upgrade left for it (migrations step 12): a trade
    opened before the journal then holds exactly what its fills say (part sold and bought back,
    step 9 knew only the least it held), and a trade an older release marked expired has the
    instant its contract stopped trading. Step 13 leaves every instrument that has a trade, so
    each trade is priced on the charges card as it stands (the card moved for days already
    held). Under each mode's capture lock, as every pairing is. Returns how many instruments; a
    key stays due until its replay is written."""
    from .capture import capture_for

    store, done = service.store, 0
    for mode in kinds.MODES:
        if not await _thread(lambda mode=mode: store.read(OWNER, lambda tx: tx.replays_due(mode))):
            continue
        facts = await gather_facts(service, mode, [])

        def write(tx, mode=mode, facts=facts):
            keys = tx.replays_due(mode)
            replay_tx(tx, mode, [], now, facts, keys=keys)
            tx.replays_done(mode, keys)
            return len(keys)

        async with capture_for(service).locks[mode]:
            done += await _thread(lambda write=write: store.write(OWNER, write))
    if done:
        log.info("%d instruments paired again after the upgrade", done)
    return done


async def expire_open(service: Any, now: int) -> int:
    """The day's jobs' part (review B1): every trade still holding a contract that can no longer
    trade (its own expiry day has passed, or it is today and its derivatives closed at 15:30)
    ended on its expiry day. An open one becomes ``expired``; one opened before the journal stays
    that, and ends. Each takes its result when what it needs is known already
    (``finish.apply``; ``settlement.py`` finds the rest). Returns how many."""
    store, today = service.store, ist_day(now)

    def held(row: Mapping[str, Any]) -> bool:
        cash = str(row["exchange"]).upper() in pairing.CASH_EXCHANGES
        return not cash and finish.still_held(row)

    def read(tx):
        rows = [*tx.rows("round_trip", status=pairing.OPEN),
                *tx.rows("round_trip", status=pairing.UNMATCHED)]  # fmt: skip
        return [t for t in rows if held(t)]

    trips = await _thread(lambda: store.read(OWNER, read))
    if not trips:
        return 0
    keys = {t["instrument_key"] for t in trips} - {""}
    try:
        listings = await _thread(lambda: records_for(service).instruments(keys))
        expiries = {k: listings[k].expiry_day for k in keys if k in listings}
    except RecordsUnavailable:
        expiries = {}
    due = {}
    for trip in trips:
        expiry = expiry_of(trip["exchange"], trip["symbol"], trip["instrument_key"], expiries)
        if pairing.past_expiry(trip["exchange"], expiry, today, after_close=True):
            due[int(trip["id"])] = expiry
    if not due:
        return 0

    def write(tx):
        done = []
        for trip_id, expiry in due.items():
            row = tx.get("round_trip", trip_id)
            if row is not None and held(row):
                tx.touch("round_trip", trip_id, finish.ended_at_expiry(row, expiry), now)
                done.append(trip_id)
        finish.apply(tx, done, plan_of(tx), now)
        return len(done)

    done = await _thread(lambda: store.write(OWNER, write))
    log.info("%d trades ended at their contract's expiry", done)
    return done


def plan_of(tx: Tx) -> str:
    """The charges estimate's plan from the settings."""
    plan = tx.settings().get("charges_plan")
    return plan if plan in kinds.CHARGE_PLANS else charges_core.DEFAULT_PLAN


# ---- the owner's fields ------------------------------------------------------------------------
WORDS = {
    "trip_gone": "This trade is not in the journal any more. Open the list again.",
    "strategy": "A strategy name may be at most 40 characters.",
    "setup": "That playbook is not in the journal. Pick another one.",
    "risk": "The planned risk must be a whole rupee amount above zero, or left empty.",
    "own_open": "Type both what a unit was opened at, above zero, and the day it was opened, or "
    "clear both.",
    "own_open_day": "The day it was opened must be a real date, on or before the journal's first "
    "fill of this trade.",
    "own_open_seen": "The journal saw this trade open, so its opening price comes from its fills.",
    "settle_level": "Type the settlement value of the index or share itself, above zero, such as "
    "25,873.40, or clear the box.",
    "settle_far": "That is far from this contract's own price level. Type the value of the index "
    "or share the contract is on, not what the contract was worth.",
    "settle_not_ended": "This trade did not end at its contract's expiry, so it needs no "
    "settlement value.",
    "notes": "Notes may be at most 4,000 characters.",
    "mistakes": "Pick mistakes from the list; one of them is not in the journal.",
    "checklist": "The checklist could not be read. Open the trade again and tick it once more.",
    "mood": "Pick one of the six moods, or none.",
    "tag_name": "A tag needs a name of at most 40 characters.",
    "tag_taken": "A tag with that name is already there.",
    "tag_gone": "This tag is no longer there; it may have been deleted on another screen.",
    "playbook_name": "A playbook needs a name of at most 40 characters.",
    "playbook_taken": "A playbook with that name is already there.",
    "playbook_gone": "This playbook is no longer there; it may have been deleted on another screen.",
    "rules": "A playbook has at most 12 checklist items, each at most 120 characters.",
    "description": "A description may be at most 1,000 characters.",
}
MAX_RISK_PAISE = 10**12
MAX_PRICE_U = 10**12
FIRST_OPEN_DAY = 19_900_101
#: A typed settlement value more than this many times off the contract's own level is a slip of
#: the finger (a digit short, the option's price in place of the index's), never a market.
SETTLE_FAR = 3
MAX_MISTAKES = 20
CHECKLIST_ITEMS = 40
CHECKLIST_TEXT = 4_000
RULE_TEXT = 120
DESCRIPTION_TEXT = 1_000


def checklist_text(value: str) -> str:
    """The checklist as the trade sheet writes it and as it is kept: JSON text of the rules and
    their answers, ``[{"rule": "Stop placed", "yes": true}, ...]``, at most 40 of them; empty
    text clears it."""
    if not isinstance(value, str) or len(value) > CHECKLIST_TEXT:
        raise Invalid(WORDS["checklist"], "checklist")
    if not value.strip():
        return ""
    try:
        found = json.loads(value)
    except ValueError:
        raise Invalid(WORDS["checklist"], "checklist") from None
    if not isinstance(found, list) or len(found) > CHECKLIST_ITEMS:
        raise Invalid(WORDS["checklist"], "checklist")
    items = []
    for item in found:
        rule = item.get("rule") if isinstance(item, dict) else None
        yes = item.get("yes") if isinstance(item, dict) else None
        if not isinstance(rule, str) or not rule.strip() or len(rule) > RULE_TEXT:
            raise Invalid(WORDS["checklist"], "checklist")
        if not isinstance(yes, bool):
            raise Invalid(WORDS["checklist"], "checklist")
        items.append({"rule": " ".join(rule.split()), "yes": yes})
    return json.dumps(items, ensure_ascii=False, separators=(",", ":")) if items else ""


def _own_opening(trip: Mapping[str, Any], changes: Mapping[str, Any]) -> dict[str, Any]:
    """The owner's opening price and day for the units held before the journal, checked: both or
    neither, and only on a trade that has such units."""
    price, day = (changes.get(name, trip.get(name)) for name in ("own_open_u", "own_open_day"))
    if price is None and day is None:
        return {"own_open_u": None, "own_open_day": None}
    if not int(trip.get("held_qty") or 0):
        raise Invalid(WORDS["own_open_seen"], "own_open_u")
    if price.__class__ is not int or not 0 < price <= MAX_PRICE_U:
        raise Invalid(WORDS["own_open"], "own_open_u")
    if day is None:
        raise Invalid(WORDS["own_open"], "own_open_day")
    if day.__class__ is not int or not FIRST_OPEN_DAY <= day <= int(trip["open_day"]):
        raise Invalid(WORDS["own_open_day"], "own_open_day")
    try:
        to_date(day)
    except ValueError:
        raise Invalid(WORDS["own_open_day"], "own_open_day") from None
    return {"own_open_u": price, "own_open_day": day}


def _own_level(trip: Mapping[str, Any], level: Any) -> int | None:
    """The owner's settlement value, checked against the contract it is for."""
    contract = finish.contract_of(trip)
    if level is None:
        return None
    if contract is None or trip.get("expired_day") is None:
        raise Invalid(WORDS["settle_not_ended"], "settle_level_u")
    if level.__class__ is not int or not 0 < level <= MAX_PRICE_U:
        raise Invalid(WORDS["settle_level"], "settle_level_u")
    near = contract.strike_u or int(trip.get("entry_avg_u") or 0)
    if near and not near <= level * SETTLE_FAR <= near * SETTLE_FAR * SETTLE_FAR:
        raise Invalid(WORDS["settle_far"], "settle_level_u")
    return level


def update_trip(tx: Tx, trip_id: int, version: int, changes: Mapping[str, Any], now: int) -> int:
    """The owner's change of a trip and its note, from ``version``; returns the new version.
    Every field is checked first, so a refusal writes nothing."""
    trip = tx.get("round_trip", trip_id)
    if trip is None:
        raise NotFound(WORDS["trip_gone"])
    own: dict[str, Any] = {}
    note: dict[str, Any] = {}
    if "strategy_override" in changes:
        value = changes["strategy_override"]
        if value is not None and (not isinstance(value, str) or len(value.strip()) > 40):
            raise Invalid(WORDS["strategy"], "strategy_override")
        own["strategy_override"] = (" ".join(value.split()) or None) if value else None
    if "setup_id" in changes:
        value = changes["setup_id"]
        if value is not None and (value.__class__ is not int or tx.get("playbook", value) is None):
            raise Invalid(WORDS["setup"], "setup_id")
        own["setup_id"] = value
    if "risk_paise" in changes:
        value = changes["risk_paise"]
        if value is not None and (value.__class__ is not int or not 0 < value <= MAX_RISK_PAISE):
            raise Invalid(WORDS["risk"], "risk_paise")
        own["risk_paise"] = value
    if "own_open_u" in changes or "own_open_day" in changes:
        own.update(_own_opening(trip, changes))
    level = _own_level(trip, changes["settle_level_u"]) if "settle_level_u" in changes else None
    if "notes" in changes:
        value = changes["notes"]
        if not isinstance(value, str) or len(value) > kinds.LIMITS["notes"]:
            raise Invalid(WORDS["notes"], "notes")
        note["notes"] = value
    if "mistakes" in changes:
        value = changes["mistakes"]
        if (
            not isinstance(value, list)
            or len(value) > MAX_MISTAKES
            or not all(v.__class__ is int for v in value)
        ):
            raise Invalid(WORDS["mistakes"], "mistakes")
        ids = list(dict.fromkeys(value))
        for tag_id in ids:
            tag = tx.get("tag", tag_id)
            if tag is None or tag["kind"] != "mistake":
                raise Invalid(WORDS["mistakes"], "mistakes")
        note["mistakes"] = ids
    if "checklist" in changes:
        note["checklist"] = checklist_text(changes["checklist"])
    if "mood" in changes:
        value = changes["mood"]
        if value is not None and value not in kinds.MOODS:
            raise Invalid(WORDS["mood"], "mood")
        note["mood"] = value
    done = tx.change("round_trip", trip_id, version, own, now, "version_conflict_trip")
    if note:
        tx.note_put(trip_id, note, now)
    if "settle_level_u" in changes:
        from .settlement import owner_value  # it finishes trades through this module

        owner_value(tx, done, level, now)
    if "own_open_u" in own:
        from .reports import refigure_day

        finish.apply(tx, [trip_id], plan_of(tx), now)
        actual.after_replay(tx, done["mode"], [], [trip_id], plan_of(tx), now)
        if done["mode"] == "live" and done.get("close_day") is not None:
            refigure_day(tx, int(done["close_day"]), now)
    return int(done["version"])


def _name(value: Any, word: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 40:
        raise Invalid(WORDS[word], "name")
    return " ".join(value.split())


def _taken(tx: Tx, table: str, name: str, keep_id: int | None = None, **equal: Any) -> bool:
    for row in tx.rows(table, **equal):
        if row["name"].casefold() == name.casefold() and row["id"] != keep_id:
            return True
    return False


def create_tag(tx: Tx, kind: str, name: str, colour: str, request_id: str | None,
               now: int) -> dict[str, Any]:  # fmt: skip
    if request_id is not None:
        made = tx.by_request("tag", request_id)
        if made is not None:
            return made
    clean = _name(name, "tag_name")
    if _taken(tx, "tag", clean, kind=kind):
        raise Refused(WORDS["tag_taken"], "name")
    return tx.insert("tag", {"kind": kind, "name": clean, "colour": colour}, now, request_id)


def update_tag(tx: Tx, tag_id: int, version: int, changes: Mapping[str, Any],
               now: int) -> dict[str, Any]:  # fmt: skip
    tag = tx.get("tag", tag_id)
    if tag is None:
        raise NotFound(WORDS["tag_gone"])
    values: dict[str, Any] = {}
    if "name" in changes:
        values["name"] = _name(changes["name"], "tag_name")
        if _taken(tx, "tag", values["name"], tag_id, kind=tag["kind"]):
            raise Refused(WORDS["tag_taken"], "name")
    for key in ("colour", "archived"):
        if key in changes:
            values[key] = changes[key]
    return tx.change("tag", tag_id, version, values, now)


def _rules(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > kinds.LIMITS["playbook_rules"]:
        raise Invalid(WORDS["rules"], "rules")
    out = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item.strip()) > RULE_TEXT:
            raise Invalid(WORDS["rules"], "rules")
        out.append(" ".join(item.split()))
    return out


def _playbook_values(changes: Mapping[str, Any]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    if "name" in changes:
        values["name"] = _name(changes["name"], "playbook_name")
    if "name_alt" in changes:
        alt = changes["name_alt"]
        if alt is not None and (not isinstance(alt, str) or len(alt.strip()) > 40):
            raise Invalid(WORDS["playbook_name"], "name_alt")
        values["name_alt"] = (alt.strip() or None) if alt else None
    if "description" in changes:
        text = changes["description"]
        if not isinstance(text, str) or len(text) > DESCRIPTION_TEXT:
            raise Invalid(WORDS["description"], "description")
        values["description"] = text.strip()
    if "rules" in changes:
        values["rules"] = _rules(changes["rules"])
    if "default_risk_paise" in changes:
        risk = changes["default_risk_paise"]
        if risk is not None and (risk.__class__ is not int or not 0 < risk <= MAX_RISK_PAISE):
            raise Invalid(WORDS["risk"], "default_risk_paise")
        values["default_risk_paise"] = risk
    if "archived" in changes:
        values["archived"] = changes["archived"]
    return values


def create_playbook(tx: Tx, changes: Mapping[str, Any], request_id: str | None,
                    now: int) -> dict[str, Any]:  # fmt: skip
    if request_id is not None:
        made = tx.by_request("playbook", request_id)
        if made is not None:
            return made
    values = _playbook_values({"description": "", "rules": [], **changes})
    if "name" not in values:
        raise Invalid(WORDS["playbook_name"], "name")
    if _taken(tx, "playbook", values["name"]):
        raise Refused(WORDS["playbook_taken"], "name")
    return tx.insert("playbook", values, now, request_id)


def update_playbook(tx: Tx, playbook_id: int, version: int, changes: Mapping[str, Any],
                    now: int) -> dict[str, Any]:  # fmt: skip
    if tx.get("playbook", playbook_id) is None:
        raise NotFound(WORDS["playbook_gone"])
    values = _playbook_values(changes)
    if "name" in values and _taken(tx, "playbook", values["name"], playbook_id):
        raise Refused(WORDS["playbook_taken"], "name")
    return tx.change("playbook", playbook_id, version, values, now)
