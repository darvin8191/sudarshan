"""The days an AI app names, as the services take them (M17.3): "today", "last week", "9 Nov 2026",
"2026-11-09". A day is India's. Pure: the caller gives today."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import NamedTuple

from . import fmt
from .answer import NotNow

PERIODS = ("today", "yesterday", "week", "last week", "month", "last month", "year", "all")
_NAMED = {name.lower(): number for number, name in enumerate(fmt.MONTHS, start=1)}
_ISO = re.compile(r"(\d{4})-?(\d{2})-?(\d{2})")
_WORDS = re.compile(r"(\d{1,2})\s+([a-z]{3})[a-z]*\.?,?\s*(\d{4})?")
HOW = "Give a day as 2026-11-09, 9 Nov 2026, today or yesterday."


class Span(NamedTuple):
    """First and last day, and the words for them. ``first`` is None for "since the start"."""

    first: date | None
    last: date
    words: str


def day(value: object, today: date) -> date:
    """One day out of what the AI app wrote; ``NotNow`` says how to write it."""
    text = " ".join(str(value if value is not None else "").strip().lower().split())
    if text in ("", "today"):
        return today
    if text == "yesterday":
        return today - timedelta(days=1)
    iso, said = _ISO.fullmatch(text), _WORDS.fullmatch(text)
    try:
        if iso:
            return date(int(iso[1]), int(iso[2]), int(iso[3]))
        if said and said[2] in _NAMED:
            found = date(int(said[3] or today.year), _NAMED[said[2]], int(said[1]))
            # "28 Dec" said in January is the one just gone
            return found if said[3] or found <= today else found.replace(year=found.year - 1)
    except ValueError:
        pass
    raise NotNow(HOW)


def label(first: date | None, last: date) -> str:
    """``Mon 9 Nov 2026``, ``1 to 23 Dec 2026``, ``28 Nov to 4 Dec 2026``, ``up to 23 Dec 2026``."""
    end = f"{last.day} {fmt.MONTHS[last.month - 1]} {last.year}"
    if first is None:
        return f"everything up to {end}"
    if first == last:
        return f"{fmt.WEEKDAYS[last.weekday()]} {end}"
    lead = str(first.day)
    if (first.month, first.year) != (last.month, last.year):
        lead += f" {fmt.MONTHS[first.month - 1]}"
    if first.year != last.year:
        lead += f" {first.year}"
    return f"{lead} to {end}"


def span(period: object, start: object, end: object, today: date) -> Span:
    """The days asked for: ``start`` and ``end`` when either is given, else the named period up to
    today. "year" is the financial year, from 1 April, as every report counts it."""
    if start not in (None, "") or end not in (None, ""):
        first = day(start, today) if start not in (None, "") else None
        last = day(end, today) if end not in (None, "") else today
        if first is not None and first > last:
            raise NotNow("The first day comes after the last one. Give them the other way round.")
        return Span(first, last, label(first, last))
    word = " ".join(str(period or "month").strip().lower().replace("_", " ").split())
    monday = today - timedelta(days=today.weekday())
    month = today.replace(day=1)
    before = month - timedelta(days=1)
    april = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
    spans = {
        "today": (today, today),
        "yesterday": (today - timedelta(days=1), today - timedelta(days=1)),
        "week": (monday, today), "this week": (monday, today),
        "last week": (monday - timedelta(days=7), monday - timedelta(days=1)),
        "month": (month, today), "this month": (month, today),
        "last month": (before.replace(day=1), before),
        "year": (april, today), "fy": (april, today), "this year": (april, today),
        "all": (None, today),
    }  # fmt: skip
    if word not in spans:
        raise NotNow(f"The period is one of: {', '.join(PERIODS)}; or give a start and an end day.")
    return Span(*spans[word], label(*spans[word]))
