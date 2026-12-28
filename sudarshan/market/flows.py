"""FII and DII figures for the phone (D24, M3.12): sign-in, what is due, one flight, the states.

Three parts, each asked for by itself so the first does not wait for the others: ``cash`` (each
day's bought and sold, for the last sessions and the month so far), ``fo`` (FII's open contracts in
futures and options at each day's end) and ``months`` (the cash months before this one). Behind
them are four reads of Upstox (``READS``): FII's days, which hold cash and futures and options
together, DII's days, and the months of each.

A session's figures are taken as they come out, so an answer is kept by its own day and Upstox is
asked again only when a newer session's figures are due (``days.due_day``) and not held. That read
brings the days before it once more, so a figure Upstox corrects later is right from the next day.
A record of a day that is not due yet (a first figure, listed before 18:00 of its own day) is not
taken as that day's: it is asked for again once it is due.

* everything due is held: served with no call, also while today's Upstox login is missing;
* a read that brought nothing newer, or was refused, is not made again at once (``AGAIN_S``), so
  two phones or a page opened over and over cost one read;
* otherwise one flight per read for every device, one read after the other, none ever retried. A
  refused login or a request to wait ends them; one that failed does not stop the next. A figure
  that came without a single day while none is held (after a restart, on an evening whose figures
  are not out; a question Upstox refuses counts so) is asked for once more from the session before,
  so the last ones show.

What is held is answered in every state with the day each figure is of, beside the sentence that
says why no newer one came. ``state``: ``ok``, ``signin`` (today's Upstox login is needed), ``wait``
(Upstox asked us to slow down) or ``unavailable`` (no usable answer; also where a kind's records
came in a shape this version cannot read, said and logged for that kind alone). ``awaited`` names the session
(or the month) whose figures are due and have not come. The figures are the market's, the same for everybody, so
what is held is not tied to a sign-in; a refusal is (by a digest of the token, never the token).
Kept in memory only: after a restart they are read again. No thread, timer or retry loop.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from typing import Any, NamedTuple

from sudarshan.market import client, days, mapping, words
from sudarshan.options.snapshot import BROKER, digest, owner_token
from utils import real_threading
from utils.keyed_locks import KeyedLocks
from utils.logging import get_logger
from utils.thread_safe_cache import LockedTTLCache

logger = get_logger(__name__)

#: Longer than any closure of the market: a figure held on Thursday serves on Monday.
KEPT_S = 7 * 86_400
#: How long after a read that brought nothing newer the next one may go, by how the read ended.
AGAIN_S = {"ok": 900, "token": 60, "wait": 60, "failed": 30, "unread": 900}
#: Sessions the page lists. An answer holds 30, so the whole month so far is always in it too.
SESSIONS = 10


class Read(NamedTuple):
    """One request: whose figures, of what, by day or by month."""

    who: str
    kinds: tuple[str, ...]
    monthly: bool = False


READS = {
    "fii": Read("fii", (mapping.CASH, *mapping.FO_KINDS)),
    "dii": Read("dii", (mapping.CASH,)),
    "fii_months": Read("fii", (mapping.CASH,), True),
    "dii_months": Read("dii", (mapping.CASH,), True),
}
#: What each part of the page is made of: (read, kind).
PARTS: dict[str, tuple[tuple[str, str], ...]] = {
    "cash": (("fii", mapping.CASH), ("dii", mapping.CASH)),
    "fo": tuple(("fii", kind) for kind in mapping.FO_KINDS),
    "months": (("fii_months", mapping.CASH), ("dii_months", mapping.CASH)),
}

#: What is held: ``(read, kind)`` to ``{day or month: figures}``.
_held = LockedTTLCache(maxsize=32, ttl=KEPT_S)
#: Whether the last read of ``(read, kind)`` brought records this version cannot read.
_unread = LockedTTLCache(maxsize=32, ttl=KEPT_S)
#: When and how a read last ended for this sign-in, while it must not be made again.
_asked = LockedTTLCache(maxsize=64, ttl=max(AGAIN_S.values()))
_flight = KeyedLocks(name="market-flows")
_shape_lock = real_threading.Lock()
_shapes_logged: set[str] = set()
SHAPES_KEPT = 16


def now_ms() -> int:
    return int(time.time() * 1000)


def monotonic() -> float:
    return time.monotonic()


def _log_unread(name: str, kind: str, answer: Any) -> None:
    """Log, once for each shape, records Upstox sent that this version cannot read: their key names
    only, never a value."""
    text = f"{name}, {kind}: {mapping.shape_of(answer, kind)}"
    with _shape_lock:  # a set's bookkeeping only
        first = text not in _shapes_logged and len(_shapes_logged) < SHAPES_KEPT
        if first:
            _shapes_logged.add(text)
    if first:
        logger.warning("Market: Upstox's answer could not be read (%s)", text)


def _rows(name: str, kind: str) -> dict[str, Any]:
    return _held.get((name, kind)) or {}


def _due_key(name: str, due: date) -> str:
    """The day, or for the monthly reads the month, that must be held for nothing to be asked."""
    return days.month_before(days.month_of(due)) if READS[name].monthly else due.isoformat()


def _lacks(name: str, kind: str, due: date) -> bool:
    """Whether what is due is not held (never so for a time before the API's first day)."""
    key = _due_key(name, due)
    if key < mapping.FIRST_DAY.isoformat()[: len(key)]:
        return False
    return max(_rows(name, kind), default="") < key


def _missing(part: str, due: date) -> list[str]:
    """The reads of a part that lack what is due, in the part's order."""
    return list(dict.fromkeys(name for name, kind in PARTS[part] if _lacks(name, kind, due)))


def _newest(name: str, due: date) -> date:
    """The newest day asked for: the due session, or for the months the last day of the month that
    ended last. Upstox answers back from it, 30 sessions or 12 months."""
    return due.replace(day=1) - timedelta(days=1) if READS[name].monthly else due


def _before(name: str, newest: date) -> date | None:
    """The session (for the months, the last day of the month) before one that was asked for."""
    if READS[name].monthly:
        return _newest(name, newest)
    midnight = datetime(newest.year, newest.month, newest.day, tzinfo=days.IST)
    return days.due_day(int(midnight.timestamp()) * 1000)


def _read(name: str, token: str, due: date) -> str:
    """Make one read and hold what came; once more, from the session before, for a kind that has
    nothing at all. How it ended: a key of ``AGAIN_S``."""
    newest = _newest(name, due)
    ended, nothing = _ask(name, token, due, READS[name].kinds, newest)
    if nothing and (before := _before(name, newest)) is not None:
        ended, _ = _ask(name, token, due, nothing, before)
    return ended


def _ask(
    name: str, token: str, due: date, kinds: tuple[str, ...], newest: date
) -> tuple[str, tuple[str, ...]]:
    """One request, back from ``newest``, and what it brought held. How it ended, and the kinds
    that came without a day while none is held."""
    read = READS[name]
    out = client.fetch(token, read.who, mapping.params(kinds, read.monthly, newest))
    if out.kind == "refused":
        return "failed", tuple(kind for kind in kinds if not _rows(name, kind))
    if out.kind != "ok":
        return out.kind, ()
    found = mapping.rows(out.answer, kinds, read.monthly)
    # The running month is added up from its days, never from a part of it.
    until = _due_key(name, due)
    for kind, rows in found.items():
        _unread[(name, kind)] = rows is None
        if rows is None:
            _log_unread(name, kind, out.answer)
        elif rows := {key: row for key, row in rows.items() if key <= until}:
            _held[(name, kind)] = rows
    if any(rows is None for rows in found.values()):  # another shape: asking again changes nothing
        return ("unread" if all(rows is None for rows in found.values()) else "ok"), ()
    return "ok", tuple(kind for kind, rows in found.items() if not (rows or _rows(name, kind)))


def _refresh(part: str, user: str, broker: str | None, due: date) -> str:
    """Bring a part up to the due session if it may be asked for now. How that stands."""
    if not _missing(part, due):
        return "ok"
    token = owner_token(user)
    if not token:
        return "token"
    if (broker or "").strip().lower() != BROKER:
        return "broker"
    ended = "ok"
    for name in _missing(part, due):
        key = (name, digest(token))
        with _flight.hold(name):  # the callers that waited find what the first one read
            if name not in _missing(part, due):
                continue
            last = _asked.get(key)
            if last is not None and monotonic() - last[0] < AGAIN_S[last[1]]:
                how = last[1]
            else:
                how = _read(name, token, due)
                _asked[key] = (monotonic(), how)
        ended = how if how != "ok" else ended
        if how in ("token", "wait"):
            break
    return ended if _missing(part, due) else "ok"  # what a read of another part lacked is not ours


def _net(row: mapping.Cash | None) -> float | None:
    return None if row is None else round(row.bought - row.sold, 2)


def _cash_figure(rows: dict[str, mapping.Cash]) -> dict | None:
    day = max(rows, default=None)
    if day is None:
        return None
    row = rows[day]
    return {"day": day, "bought": row.bought, "sold": row.sold, "net": _net(row)}


def _month_so_far(fii: dict, dii: dict) -> dict:
    """The newest day's month, added up from its days; each side says how many it holds."""
    month = max({*fii, *dii})[:7]
    out: dict[str, Any] = {"month": month}
    for name, rows in (("fii", fii), ("dii", dii)):
        nets = [row.bought - row.sold for day, row in rows.items() if day[:7] == month]
        out[name] = round(sum(nets), 2) if nets else None
        out[f"{name}_sessions"] = len(nets)
    return out


def _cash() -> dict | None:
    fii, dii = (_rows(*series) for series in PARTS["cash"])
    if not fii and not dii:
        return None
    listed = sorted({*fii, *dii}, reverse=True)[:SESSIONS]
    return {
        "fii": _cash_figure(fii),
        "dii": _cash_figure(dii),
        "days": [{"day": d, "fii": _net(fii.get(d)), "dii": _net(dii.get(d))} for d in listed],
        "month": _month_so_far(fii, dii),
    }


def _months() -> list[dict] | None:
    fii, dii = (_rows(*series) for series in PARTS["months"])
    listed = sorted({*fii, *dii}, reverse=True)
    return [{"month": m, "fii": _net(fii.get(m)), "dii": _net(dii.get(m))} for m in listed] or None


def _fo() -> list[dict] | None:
    out = []
    for name, kind in PARTS["fo"]:
        rows = _rows(name, kind)
        listed = sorted(rows, reverse=True)
        if listed:
            before = listed[1] if len(listed) > 1 else None
            out.append({
                "kind": kind,
                "day": listed[0],
                "now": mapping.sides(rows[listed[0]]),
                "before": {"day": before, "sides": mapping.sides(rows[before])} if before else None,
            })  # fmt: skip
    return out or None


_BODY = {"cash": _cash, "fo": _fo, "months": _months}


def _awaited(part: str, due: date) -> str | None:
    """The due session (or for the months, the month that ended) when the part lacks it. A kind of
    contract that never came is not on the page, so nothing is awaited for it."""
    for name, kind in PARTS[part]:
        if _lacks(name, kind, due) and (part != "fo" or _rows(name, kind)):
            return _due_key(name, due)
    return None


def answer(part: str, user: str, broker: str | None) -> dict:
    """``{"state", "words", "awaited", "figures"}`` of one part for the owner's sign-in."""
    due = days.due_day(now_ms())
    ended = _refresh(part, user, broker, due) if due is not None else "ok"
    state, said = words.STATES[ended]
    figures = _BODY[part]()
    if state == "ok" and any(_unread.get(series) for series in PARTS[part]):
        state, said = words.STATES["unread"]
    elif (
        state == "ok" and figures is None
    ):  # Upstox named no day at all, or the calendar is not read
        state, said = "unavailable", words.NOTHING
    elif said == words.FAILED and figures is not None:
        said = words.FAILED_NEWER
    awaited = _awaited(part, due) if due is not None else None
    return {"state": state, "words": said, "awaited": awaited, "figures": figures}
