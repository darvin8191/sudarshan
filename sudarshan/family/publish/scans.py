"""The saved scans the owner shares with a member, and what each found (M9.27): the publisher's side.

Read from the screener as the owner's own page reads it (``ring.py``). A scan reaches the family by
its name, where it looks, and what its last check found, with the time of that check: the symbols
in their order, the price and the day's change they had then. Never its conditions, the figures a
condition worked out, its target list, its alerts or its settings: those are the owner's method.

What a check could not judge is passed on as the owner sees it, counted and with the reason ("Not
checked: warming up"), so that a short list is never taken for a full answer.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..contract import LIMITS
from . import Grant, ring

KIND = "scan"
GROUPS, NAMES = 8, 5
TEXT = 160


def _text(value: Any, most: int = TEXT) -> str:
    return value.strip()[:most] if isinstance(value, str) else ""


def _count(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


def _run(raw: Any) -> dict[str, Any] | None:
    """A finished check: when it looked, and its counts."""
    if not isinstance(raw, dict) or type(raw.get("at")) is not int or raw.get("status") != "done":
        return None
    return {"at": raw["at"], "candle": _text(raw.get("candle"), 40),
            **{name: _count(raw.get(name)) for name in ("matches", "entered", "exited", "not_checked")}}  # fmt: skip


def _scan(raw: Mapping[str, Any], run: Any) -> dict[str, Any]:
    return {"id": raw["id"], "name": _text(raw.get("name"), 100), "where": _text(raw.get("where")),
            "active": raw.get("status") == "active", "run": _run(run)}  # fmt: skip


def _screens(ids: set[int]) -> list[dict[str, Any]]:
    """The owner's saved scans among ``ids``, in his own order."""
    found = ring.ask("screener", "state").get("screens")
    return [s for s in found if isinstance(s, dict) and s.get("id") in ids] \
        if isinstance(found, list) else []  # fmt: skip


def listed(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    """Every scan switched on for the member, each with its last finished check."""
    grant.need(KIND)
    try:
        scans = []
        for raw in _screens({int(ref) for ref in grant.refs(KIND)})[: LIMITS["member_scans"]]:
            runs = ring.ask("screener", "runs", {"id": raw["id"], "limit": 5}).get("runs")
            done = (r for r in runs if _run(r)) if isinstance(runs, list) else iter(())
            scans.append(_scan(raw, next(done, None)))
        return {"state": "ok", "scans": scans}
    except ring.Off:
        return {"state": "off", "scans": []}
    except ring.Down:
        return {"state": "down", "scans": []}


def _row(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not _text(raw.get("symbol")) or not _text(raw.get("exchange")):
        return None
    paise, change = raw.get("ltp"), raw.get("change_pct")
    number = isinstance(change, int | float) and not isinstance(change, bool)
    return {"rank": _count(raw.get("rank")), "symbol": raw["symbol"], "exchange": raw["exchange"],
            "instrument_key": raw["key"] if isinstance(raw.get("key"), str) else None,
            "ltp": paise / 100 if type(paise) is int and paise > 0 else None,
            "change_percent": float(change) if number else None}  # fmt: skip


def _not_checked(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    groups = raw.get("groups") if isinstance(raw.get("groups"), list) else []
    return {"count": _count(raw.get("count")), "groups": [
        {"reason": _text(g.get("reason")), "count": _count(g.get("count")),
         "symbols": [_text(s, 40) for s in (g.get("symbols") or ())[:NAMES] if _text(s)]}
        for g in groups[:GROUPS] if isinstance(g, dict) and _text(g.get("reason"))]}  # fmt: skip


def one(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    """What one scan found at its last check. A scan the owner has deleted since is gone: no
    scan, and nothing of it."""
    ident = fields["id"]
    grant.need(KIND, str(ident))
    nothing = {"scan": None, "rows": [], "not_checked": None}
    try:
        raw = next(iter(_screens({ident})), None)
        if raw is None:
            return {"state": "ok", **nothing}
        found = ring.ask("screener", "results", {"id": ident})
    except ring.Off:
        return {"state": "off", **nothing}
    except ring.Down:
        return {"state": "down", **nothing}
    rows = found.get("rows") if isinstance(found.get("rows"), list) else []
    return {"state": "ok", "scan": _scan(raw, found.get("run")),
            "rows": [r for r in map(_row, rows) if r is not None][: LIMITS["scan_rows"]],
            "not_checked": _not_checked(found.get("not_checked"))}  # fmt: skip
