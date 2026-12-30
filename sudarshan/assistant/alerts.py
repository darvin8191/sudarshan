"""The market alerts, for the assistant (M17.3; A3, AL4): what is set, what fired, and one
alert in full, so that it can be explained.

Every sentence is the alert service's own, as the Alerts page and Telegram say it. An alert that
fired is known by its short id, the number at the end of its Telegram line (``shortid.py``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from sudarshan.alerts.messages import instrument

from . import days, fmt, ring, shortid
from .answer import NotNow, reading
from .tools import now_ms, one_of, today, tool

SHOWN = 25
#: One page of the alert service's history, and how many of them one question may read.
PAGE, PAGES = 100, 5
STATUSES = {"active": "active", "paused": "paused", "stopped": "stopped", "all": None}
STATUS_WORDS = {"active": "Active", "paused": "Paused", "stopped": "Stopped"}
#: Pasted text shorter than this could be any alert's.
MIN_PASTED = 12
KEPT = "The history keeps about 100 days."
#: What a card's second line is, for the kinds where it is not the level the alert checks at: the
#: figure as the alert service last read it, with its own time.
READS = {
    "position": "its profit or loss when last read",
    "pcr": "the ratio when last read",
    "max_pain": "max pain when last read",
    "iv_rank": "its place when last read, and the IV its level stands at today",
}
#: How the two figures of a firing are named, for a kind whose second one is no level of the owner's.
FIGURES = {"max_pain": ("the strike max pain is at now", "the strike it was at before")}
#: What the figure of a kind is, so that it is explained as the alert service worked it out.
MEANS = {
    "position": "The profit or loss is the one the Positions page shows for this position's own row, "
    "with what was booked on it today. The alert ends when the position is closed.",
    "pcr": "The put-call ratio here is the open interest of the puts over that of the calls, of the 21 "
    "strikes nearest the money of the nearest expiry, not of the whole chain.",
    "max_pain": "Max pain here is the strike at which the writers of the options of the 21 strikes "
    "nearest the money of the nearest expiry would pay out least. It is told once it has stood at "
    "another strike for 3 minutes.",
    "vix_rank": "The rank is where India VIX sits between the lowest and the highest close of its last "
    "252 sessions, 0 to 100; the percentile is the share of those closes that were below it.",
    "iv_rank": "The rank is where the index's own IV (the at-the-money call's and put's, of the month-end "
    "expiry) sits between the lowest and the highest of its last 252 sessions, 0 to 100; the percentile is "
    "the share of those sessions with a lower IV. Some of those days are worked out from closing prices, "
    "not measured, and the words say how many.",
}


def _state() -> dict[str, Any]:
    state = ring.ask("alerts", "state") or {}
    if (state.get("engine") or {}).get("code") == "off":
        line = str((state.get("engine") or {}).get("line") or "").rstrip(".")
        raise NotNow(f"Market alerts are off: {line[:1].lower()}{line[1:]}.")
    return state


def _alert_row(alert: Mapping[str, Any]) -> dict[str, Any]:
    words, check = alert.get("words") or {}, alert.get("check") or {}
    status = STATUS_WORDS.get(str(alert.get("status")), None)
    reads = READS.get(str(alert.get("kind")))
    reason = alert.get("status_reason")
    return {
        "what": instrument(str(alert.get("symbol") or ""), today()),
        "exchange": alert.get("exchange"),
        "tells when": words.get("condition"),
        "its level": None if reads else words.get("checks_at"),
        **({reads: words.get("checks_at")} if reads else {}),
        "how often": words.get("meta"),
        "is": f"{status}: {reason}" if status and reason else status,
        "now": check.get("line"),
        "fired today": fmt.count(int(alert.get("fired_today") or 0), "time"),
        "his note": alert.get("note"),
    }


def _group_row(group: Mapping[str, Any], members: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    words, status = group.get("words") or {}, STATUS_WORDS.get(str(group.get("status")), None)
    reason = group.get("status_reason")
    return {
        "what": words.get("title") or group.get("name"),
        "how often": words.get("meta"),
        "follows": fmt.count(int(group.get("members") or 0), "symbol"),
        "is": f"{status}: {reason}" if status and reason else status,
        "fired today": fmt.count(sum(int(m.get("fired_today") or 0) for m in members), "time"),
        "his note": group.get("note"),
    }


@tool("Alerts: what is set")
def alert_list(status: str = "active", find: str = "") -> dict[str, Any]:
    """The market alerts the owner has set: what each one watches for, how often it may fire, how
    many times it fired today and what it is waiting for. A list alert is one line for its list.

    Args:
        status: active, paused, stopped or all.
        find: Only alerts whose name, condition or note has this word, such as NIFTY.
    """
    now, wanted = now_ms(), one_of(status, STATUSES, "The status")
    state = _state()
    alerts, groups = state.get("alerts") or [], state.get("groups") or []
    kept = [a for a in alerts if wanted is None or a.get("status") == wanted]
    lists = [g for g in groups if wanted is None or g.get("status") == wanted]
    rows = [_group_row(g, [a for a in alerts if a.get("group_id") == g.get("id")]) for g in lists]
    rows += [_alert_row(a) for a in kept if a.get("group_id") is None]
    word = str(find or "").strip().casefold()
    if word:
        rows = [r for r in rows if word in " ".join(str(v) for v in r.values()).casefold()]
    counted = {s: sum(1 for a in alerts if a.get("status") == s) for s in STATUS_WORDS}
    said = "The owner's market alerts" + (f", {status.strip().lower()}" if wanted else "")
    return reading(
        f"{said}{f' that mention {find.strip()}' if word else ''}."
        + ("" if rows else " There are none."),
        now_ms=now,
        figures={
            "are they being checked": (state.get("engine") or {}).get("line"),
            "active": fmt.quantity(counted["active"]),
            "paused": fmt.quantity(counted["paused"]) if counted["paused"] else None,
            "stopped": fmt.quantity(counted["stopped"]) if counted["stopped"] else None,
        },
        rows=rows[:SHOWN],
        total=len(rows),
        hint="Give a word to find, or open the Alerts page in SUDARSHAN.",
        notes=["alert_history has what fired."] if rows else [],
    )


def _pages(alert: int | None = None) -> Iterable[Mapping[str, Any]]:
    """What fired, newest first, a page of the history at a time and at most PAGES of them."""
    before = None
    for _ in range(PAGES):
        page = ring.ask("alerts", "events", {"before": before, "limit": PAGE, "alert": alert}) or {}
        events = page.get("events") or []
        yield from events
        if not page.get("more") or not events:
            return
        before = events[-1]["id"]


def _said(event: Mapping[str, Any]) -> str:
    title, detail = str(event.get("title") or ""), str(event.get("detail") or "")
    return f"{title}: {detail}" if title and detail else title or detail


def _event_row(event: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "alert": f"#{event.get('id')}",
        "at": fmt.when(event.get("at"), today()),
        "what happened": _said(event),
        "exchange": event.get("exchange"),
        "his note": event.get("note") if event.get("kind") != "screener" else None,
        "found late": "yes" if event.get("found_later") else None,
        "only a test": "yes" if event.get("test") else None,
    }


@tool("Alerts: what fired")
def alert_history(
    period: str = "today", start: str | None = None, end: str | None = None, find: str = ""
) -> dict[str, Any]:
    """The market alerts that fired, newest first, each with its short id for alert_get.

    Args:
        period: today, yesterday, week, last week, month, last month or all.
        start: First day, such as 2026-12-01, in place of a period.
        end: Last day, such as 2026-12-05.
        find: Only those that mention this word, such as NIFTY.
    """
    now, named = now_ms(), days.span(period, start, end, today())
    first = fmt.day_key(named.first) if named.first else 0
    last, word = fmt.day_key(named.last), str(find or "").strip().casefold()
    found, read = [], 0
    for event in _pages():
        day = fmt.day_at(event.get("at"))
        read += 1
        if day is None or day > last:
            continue
        if day < first:
            break
        if (
            not word
            or word in f"{_said(event)} {event.get('symbol')} {event.get('note')}".casefold()
        ):
            found.append(event)
    capped = read >= PAGE * PAGES
    return reading(
        f"Market alerts that fired, {named.words}"
        + (f", that mention {find.strip()}." if word else ".")
        + ("" if found else " There are none."),
        now_ms=now,
        rows=[_event_row(e) for e in found[:SHOWN]],
        total=len(found),
        at_least=capped,
        hint="Ask for a shorter period or a word to find. alert_get explains one by its number.",
        notes=[f"Only the newest {fmt.quantity(PAGE * PAGES)} alerts were looked through."
               if capped else None],
    )  # fmt: skip


# -- one alert, to explain -------------------------------------------------------------------------


def _plain(text: object) -> str:
    """Text as it can be compared: Telegram's own marks, the short id and spare spaces gone."""
    said = re.sub(r"[*_`]|·\s*#\d+", " ", str(text or ""))
    return " ".join(said.split()).casefold()


def _by_id(event_id: int) -> Mapping[str, Any]:
    page = ring.ask("alerts", "events", {"before": event_id + 1, "limit": 1}) or {}
    found = (page.get("events") or [None])[0]
    if found is None or found.get("id") != event_id:
        raise NotNow(f"There is no alert #{event_id} in the history. {KEPT}")
    return found


def _by_words(text: str) -> Mapping[str, Any]:
    """The newest alert whose line is in what the owner pasted, or that has the words he gave."""
    pasted = _plain(text)
    if len(pasted) < MIN_PASTED:
        raise NotNow(
            "Give the short number at the end of the alert's line, such as #482, or paste the "
            "whole line. alert_history lists the numbers."
        )
    for event in _pages():
        line = _plain(event.get("line"))
        said = _plain(_said(event))
        if line and (line in pasted or pasted in line) or said and said in pasted:
            return event
    raise NotNow(
        "No alert in the history has those words. Paste the alert's line as Telegram shows it, or "
        f"ask alert_history for the day. {KEPT}"
    )


@tool("Alerts: explain one alert")
def alert_get(alert: str) -> dict[str, Any]:
    """One alert that fired, in full, so that it can be explained: what the owner asked to be told,
    what happened, at what price and when, his own note, and when the same alert fired before.
    Use it for "explain this alert" with a line or a number from Telegram.

    Args:
        alert: The short number at the end of the Telegram line, such as #482, or the line itself.
    """
    now = now_ms()
    text = str(alert or "").strip()
    ids = [int(text)] if text.isdecimal() and len(text) < 10 else shortid.ids_in(text)
    if len(ids) > 1:
        raise NotNow(
            f"That message holds {len(ids)} alerts: {', '.join(f'#{i}' for i in ids[:15])}. Ask "
            "for one of them."
        )
    event = _by_id(ids[0]) if ids else _by_words(text)
    if event.get("kind") == "screener":
        return _from_screener(event, now)
    stands, was_set = FIGURES.get(str(event.get("kind")),
                                  ("what it stands at", "the level it was set at"))  # fmt: skip
    figures = {
        "what happened": _said(event),
        "at": fmt.stamp(event.get("at")),
        "trade time": fmt.when(event.get("trade_time"), today())
        if event.get("trade_time") else None,
        stands: event.get("value"),
        was_set: event.get("level"),
        "his note": event.get("note"),
    }  # fmt: skip
    notes = [
        "This was a test the owner sent himself: nothing moved." if event.get("test") else None,
        "It was found after a pause in the checking, so it happened earlier than this time."
        if event.get("found_later") else None,
        "It fired at the open: the price opened past the level." if event.get("opening") else None,
        MEANS.get(str(event.get("kind"))),
    ]  # fmt: skip
    before: list[Mapping[str, Any]] = []
    if event.get("alert_id"):
        figures |= _setting(int(event["alert_id"]))
        page = ring.ask("alerts", "events", {"alert": event["alert_id"], "before": event["id"],
                                             "limit": 11}) or {}  # fmt: skip
        before = page.get("events") or []
        exact = f"symbol {event.get('symbol')}, exchange {event.get('exchange')}"
        notes.append(f"get_quote has the price now, get_historical_data the move ({exact}).")
    return reading(
        f"Alert #{event['id']}, as SUDARSHAN sent it."
        + (" Below: when the same alert fired before." if before else ""),
        now_ms=now,
        figures=figures,
        rows=[{k: v for k, v in _event_row(e).items() if k != "exchange"} for e in before[:10]]
        if before else None,
        total=len(before),
        at_least=len(before) > 10,
        hint="alert_history has them all.",
        notes=notes,
    )  # fmt: skip


def _setting(alert_id: int) -> dict[str, Any]:
    """What the owner asked for, while the alert is still there."""
    for one in _state().get("alerts") or []:
        if one.get("id") == alert_id:
            row = _alert_row(one)
            now = {name: row[name] for name in ("its level", *READS.values()) if name in row}
            asked = {"it is set to tell when": row["tells when"], **now,
                     "how often": row["how often"], "the alert is": row["is"]}  # fmt: skip
            return asked | {"set by": "a list alert" if one.get("group_id") is not None else None}
    return {"the alert is": "deleted since"}


def _from_screener(event: Mapping[str, Any], now: int) -> dict[str, Any]:
    return reading(
        f"Alert #{event['id']}, from a check of the owner's screener.",
        now_ms=now,
        figures={
            "screen": event.get("title"),
            "what happened": event.get("detail"),
            "at": fmt.stamp(event.get("at")),
            "more": event.get("note"),
        },
        notes=["screener_results has what the screen matches now and why."],
    )
