"""Finishing the trades the fills do not finish (v0.26.0; M14.1, M14.3).

Two kinds of trade have no result from their fills alone:

* a contract held to its expiry: an expiry has no fill. The contract ends on its expiry day
  (``ended_at_expiry``) and is worth what its underlying's settlement value makes it;
* a trade whose position was opened before the journal: the price it was opened at is the owner's
  to give, once, on its sheet (``own_open_u``, ``own_open_day``).

What is missing is looked up here and the pure rule (``core/settle.py``) makes the result: gross,
the charges estimate with the exercise in it, net and hold. Until it is known the trade keeps no
figure and stays out of every count; once it is, it counts like any closed trade (``Tx._finished``
is the one condition), on the day it ended.

**Which settlement value.** The owner's own entry first; then the one the rule of that expiry day
names (the official close, or the last half hour's average). The average is an estimate and the
trade says so, except for an option that is worthless at every value that half hour had. One value
serves every trade of that underlying and day, live and sandbox.

Everything here runs inside the caller's transaction, after a replay (which writes a trade as its
fills make it) and whenever a value arrives, and gives the same answer however often it runs.
``settlement.py`` finds the values.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

from sudarshan import regimes
from sudarshan.alerts.market import sessions

from .core import charges as charges_core
from .core import pairing, settle
from .core.money import day_start_ms, to_date

#: The states of a trade this module may finish.
STATES = (pairing.EXPIRED, pairing.UNMATCHED)
OWNER, CLOSE, HALF_HOUR = "owner", settle.CLOSE, settle.HALF_HOUR
#: The feed's segment of a derivatives exchange whose hours are known here.
SEGMENT = {"NFO": "NSE_FO", "BFO": "BSE_FO"}
#: A contract of another exchange (commodity, currency) ends by its day's last session.
LATE_MIN = 23 * 60 + 55
#: Written on a trade when it has no result: every column a result fills.
NO_RESULT = {
    "gross_paise": None, "net_paise": None, "hold_s": None, "settle_u": None,
    "settle_level_u": None, "settle_source": None, "settle_estimated": False,
}  # fmt: skip


class Level(NamedTuple):
    """The settlement value a trade takes: where it came from, and whether it is an estimate."""

    level_u: int
    source: str
    estimated: bool


def stop_ms(exchange: str, symbol: str, day: int) -> int:
    """The instant a contract stopped trading on its expiry day."""
    segment = SEGMENT.get(str(exchange).upper())
    if segment is not None:
        found = sessions.expiry_close(
            segment, to_date(day), index=regimes.index_derivative(str(symbol).upper())
        )
        if found is not None:
            return found
    return day_start_ms(day) + LATE_MIN * 60_000


def ended_at_expiry(trip: Mapping[str, Any], day: int) -> dict[str, Any]:
    """The columns of a trade whose contract ended on ``day`` with units left: an open one becomes
    ``expired``; one opened before the journal stays that, and ends."""
    status = pairing.EXPIRED if trip["status"] == pairing.OPEN else trip["status"]
    return {
        "status": status,
        "expired_day": day,
        "close_day": day,
        "closed_ms": stop_ms(trip["exchange"], trip["symbol"], day),
    }


def still_held(trip: Mapping[str, Any]) -> bool:
    """Whether a trade as its fills make it still holds units: an open one, or one opened before
    the journal that they have not run off."""
    return (
        trip["status"] in (pairing.OPEN, pairing.UNMATCHED)
        and trip.get("closed_ms") is None
        and settle.left_qty(trip) > 0
    )


def level_of(rows: Mapping[str, Mapping[str, Any]], contract: settle.Contract,
             day: int) -> Level | None:  # fmt: skip
    """The settlement value of an expiry day for one contract, from the kept rows by source."""
    own = rows.get(OWNER)
    if own is not None:
        return Level(int(own["level_u"]), OWNER, False)
    basis = settle.rule_on(day).basis
    row = rows.get(basis)
    if row is None:
        return None
    estimated = basis == HALF_HOUR and not (
        row.get("low_u") is not None
        and row.get("high_u") is not None
        and settle.surely_worthless(contract, int(row["low_u"]), int(row["high_u"]))
    )
    return Level(int(row["level_u"]), basis, estimated)


def contract_of(trip: Mapping[str, Any]) -> settle.Contract | None:
    if str(trip["exchange"]).upper() in pairing.CASH_EXCHANGES:
        return None
    return settle.contract_of(trip["symbol"])


def exercise_of(trip: Mapping[str, Any]) -> dict[str, Any] | None:
    """The exercise a kept trade's result holds (``settle.exercise``), or None."""
    contract, worth, day = contract_of(trip), trip.get("settle_u"), trip.get("expired_day")
    if contract is None or worth is None or day is None:
        return None
    return settle.exercise(trip, contract, settle.left_qty(trip), int(worth), int(day))


def with_exercise(estimate: Mapping[str, Any], exercise: Mapping[str, Any] | None,
                  plan: str) -> dict[str, Any]:  # fmt: skip
    """A trade's charges estimate (``ChargeEstimate``) with its exercise added, priced as the
    one order it is."""
    out = {**estimate, "parts": dict(estimate["parts"])}
    if exercise is None or not estimate["modelled"]:
        return out
    parts, _ = charges_core.estimate_order([exercise], plan)
    for name in (*charges_core.PARTS, "total"):
        out["parts"][f"{name}_paise"] += parts[name]
    return out


def estimate_of(tx: Any, trip: Mapping[str, Any], plan: str) -> dict[str, Any] | None:
    """The charges estimate of a kept trade: its orders, each priced whole with this trade's
    share of it, and its exercise. None when a fill of it is not there."""
    from .book import charges_of, shares_of  # the replay there calls this module

    legs = tx.legs_of(int(trip["id"]))
    fills = tx.fills_by_trade(trip["mode"], [leg["trade_id"] for leg in legs])
    if not legs or any(leg["trade_id"] not in fills for leg in legs):
        return None
    order_ids = {leg["order_id"] for leg in legs}
    base = charges_of(
        [{"trade_id": leg["trade_id"], "qty": leg["leg_qty"]} for leg in legs],
        fills, tx.order_refs(trip["mode"], order_ids), trip["mode"], plan,
        shares_of(tx, trip, order_ids),
    )  # fmt: skip
    return with_exercise(base, exercise_of(trip), plan)


def finished(tx: Any, trip: Mapping[str, Any], plan: str) -> dict[str, Any]:
    """The result columns of a trade of ``STATES`` as things stand: its result, or ``NO_RESULT``
    (and the charges of its fills alone) while something is missing."""
    values = dict(NO_RESULT)
    contract, day = contract_of(trip), trip.get("expired_day")
    level = None
    if contract is not None and day is not None:
        level = level_of(
            tx.settlements_of(trip["exchange"], contract.underlying, int(day)), contract, int(day)
        )
        if level is not None:
            values.update(
                settle_u=settle.worth_u(contract, level.level_u), settle_level_u=level.level_u,
                settle_source=level.source, settle_estimated=level.estimated,
            )  # fmt: skip
    found = settle.outcome(trip, opened_u=trip.get("own_open_u"), worth=values["settle_u"])
    estimate = estimate_of(tx, {**trip, **values}, plan)
    if estimate is not None:
        values["charges_est_paise"] = int(estimate["parts"]["total_paise"])
        values["charges_modelled"] = bool(estimate["modelled"])
    if found is None or trip.get("closed_ms") is None:
        return values
    charges = trip.get("charges_actual_paise")
    if charges is None:
        charges = values.get("charges_est_paise", trip.get("charges_est_paise")) or 0
    values["gross_paise"] = found["gross_paise"]
    values["net_paise"] = found["gross_paise"] - int(charges)
    if not int(trip.get("held_qty") or 0):  # opened in sight: the hold is to the second
        values["hold_s"] = (int(trip["closed_ms"]) - int(trip["opened_ms"])) // 1000
    return values


def exercise_charges(tx: Any, day: int, plan: str) -> int:
    """The charges estimate of the live options exercised at ``day``'s expiry, in paise: a part
    of that day's charges no fill of it carries."""
    total = 0
    for trip in tx.trips_expired(day=day):
        exercise = exercise_of(trip) if trip["mode"] == "live" else None
        if exercise is not None:
            parts, _ = charges_core.estimate_order([exercise], plan)
            total += parts["total"]
    return total


def apply(tx: Any, trip_ids: Iterable[int], plan: str, now: int) -> int:
    """Bring each trade of ``STATES`` among ``trip_ids`` to its result as things stand now;
    returns how many have one. Any other trade is left alone."""
    count = 0
    for trip_id in sorted(set(trip_ids)):
        trip = tx.get("round_trip", trip_id)
        if trip is None or trip["status"] not in STATES:
            continue
        if trip.get("expired_day") is not None and trip.get("closed_ms") is None:
            # Ended at expiry by a release that wrote no closing instant (before v0.26.0): it
            # ended when its contract stopped trading, like any other.
            ended = ended_at_expiry(trip, int(trip["expired_day"]))
            tx.touch("round_trip", trip_id, ended, now)
            trip = {**trip, **ended}
        values = finished(tx, trip, plan)
        count += values["net_paise"] is not None
        changed = {k: v for k, v in values.items() if trip.get(k) != v}
        if changed:
            tx.touch("round_trip", trip_id, changed, now)
    return count


def shown(trip: Mapping[str, Any]) -> dict[str, Any]:
    """What a finished trade of ``STATES`` reads as in a figure or a list beside closed ones: the
    averages over all that opened and ended it, and, for one opened before the journal, the day
    the owner typed, at an hour nobody knows. Empty for any other trade."""
    if trip.get("status") not in STATES or trip.get("net_paise") is None:
        return {}
    found = settle.outcome(trip, opened_u=trip.get("own_open_u"), worth=trip.get("settle_u"))
    if found is None:
        return {}
    out: dict[str, Any] = {k: found[k] for k in ("entry_avg_u", "exit_avg_u")}
    if trip.get("own_open_day") is not None:
        out.update(open_day=trip["own_open_day"], opened_ms=None, hold_s=None)
    return out


def settlement_out(tx: Any, trip: Mapping[str, Any], plan: str) -> dict[str, Any] | None:
    """What a trade held to its expiry settles on, for its sheet (``Settlement``); None for a
    trade that did not end there."""
    contract, day = contract_of(trip), trip.get("expired_day")
    if contract is None or day is None:
        return None
    rows = tx.settlements_of(trip["exchange"], contract.underlying, int(day))
    own = rows.get(OWNER)
    server = level_of({k: v for k, v in rows.items() if k != OWNER}, contract, int(day))
    exercise = exercise_of(trip)
    charged = None
    if exercise is not None:
        # The holder's tax; None for the writer, whose assignment has no charge known here.
        charged = charges_core.estimate_order([exercise], plan)[0]["total"] or None
    return {
        "underlying": contract.underlying,
        "day": int(day),
        "basis": settle.rule_on(int(day)).basis,
        "left_qty": settle.left_qty(trip),
        "server_u": None if server is None else server.level_u,
        "server_estimated": server is not None and server.estimated,
        "owner_u": None if own is None else int(own["level_u"]),
        "others": len(sharing(tx, trip)) - 1,
        "exercise_paise": charged,
        "delivery": SEGMENT.get(str(trip["exchange"]).upper()) is not None
        and not regimes.index_derivative(str(trip["symbol"]).upper()),
    }


def sharing(tx: Any, trip: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every trade the settlement value of this one serves, itself included: the same
    underlying, exchange and expiry day, live and sandbox."""
    contract, day = contract_of(trip), trip.get("expired_day")
    if contract is None or day is None:
        return []
    return [
        other
        for other in tx.trips_expired(day=int(day), exchange=trip["exchange"])
        if (found := contract_of(other)) is not None and found.underlying == contract.underlying
    ]
