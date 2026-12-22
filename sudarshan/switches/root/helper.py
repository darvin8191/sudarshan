#!/usr/bin/python3 -I
# sudarshan-switches: the settings helper (sudarshan/switches/README.md says what it may do).
"""Changes one SUDARSHAN setting for the owner's phone. The only code here that runs as root (D25).

    OpenAlgo (user sudarshan)      <app>/db/sudarshan-switches/request.json: which switch, which way
      -> sudarshan-switches.path   systemd sees the file and starts the service
      -> this program, once        judges it by its own list (SWITCHES), writes the setting's line,
                                   restarts the services the list names and waits until each answers;
                                   one that does not come up: the old line goes back
      -> /var/lib/sudarshan-switches/results.json   what came of it, for the page
         /var/lib/sudarshan-switches/events.jsonl   the same for Telegram (sudarshan-alerts sends it)

A request is a switch's name and "on" or "off". Neither ever reaches a file or a command: each is
looked up in the list here, and the setting's name, the file, the services and the health address
come from that list. No shell is started and nothing outside this server is called. The app reads
the same list for its page; the installed copy, /usr/local/sbin/sudarshan-switches, is the one
that decides. It is root's, put there once by the owner and kept at the installed release by
sudarshan-deploy. It runs on the system's own python3 with -I, so nothing in the app's folder or
its packages is ever read as code, and in the app's folder it acts as the app's account.

The parts that decide (the judge, the hours, the settings file's text) take everything as an
argument and touch nothing; ``Host`` does the reading, the writing and the asking.
"""

from __future__ import annotations

import contextlib
import fcntl
import http.client
import json
import os
import pwd
import re
import secrets
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# ---- the list ----------------------------------------------------------------------------------

OFF, ON = "off", "on"


@dataclass(frozen=True)
class Switch:
    """One feature the page may turn on and off. Every one of them ships off in the code."""

    key: str  # the setting's name
    files: tuple[str, ...]  # the settings files it is written in (FILES)
    units: tuple[
        str, ...
    ]  # the services that read it at their start, restarted in this order (UNITS)
    proof: tuple[str, str] | None = None  # a service, and the field of its /health that says it
    needs: tuple[str, ...] = ()  # what must be there before it is turned on (Host.missing)


#: Only what reads or tells. Never anything that can send, change or cancel an order, that changes a
#: guard, a key, an address or a security setting (README, "Never on the list").
SWITCHES: dict[str, Switch] = {
    "market_alerts": Switch(
        "SUDARSHAN_MARKET_ALERTS", ("alerts",), ("alerts",), ("alerts", "market_alerts")
    ),
    "screener": Switch(
        "SUDARSHAN_SCREENER", ("screener",), ("screener",), ("screener", "screener_state.enabled")
    ),
    "screener_record": Switch("SUDARSHAN_SCREENER_RECORD", ("screener",), ("screener",)),
    "sandbox_alerts": Switch("SUDARSHAN_ORDER_ALERTS_SANDBOX", ("alerts",), ("alerts",)),
    "push": Switch("SUDARSHAN_PUSH", ("push",), ("push",), ("push", "push")),
    "watchlists": Switch("SUDARSHAN_WATCHLISTS_V2", ("app",), ("openalgo",)),
    "charts_sync": Switch("SUDARSHAN_CHARTS_SYNC", ("app",), ("openalgo",)),
    "journal": Switch(
        "SUDARSHAN_JOURNAL",
        ("app",),
        ("journal",),
        ("journal", "journal_state.enabled"),
        ("portfolio",),
    ),
    "portfolio": Switch(
        "SUDARSHAN_PORTFOLIO",
        ("app",),
        ("portfolio",),
        ("portfolio", "portfolio_state.enabled"),
        ("token",),
    ),
    "tax": Switch("SUDARSHAN_TAX", ("app",), ("portfolio", "journal"), None, ("portfolio",)),
    "insights": Switch(
        "SUDARSHAN_PORTFOLIO_INSIGHTS", ("app",), ("portfolio",), None, ("portfolio",)
    ),
    "goals": Switch("SUDARSHAN_PORTFOLIO_GOALS", ("app",), ("portfolio",), None, ("portfolio",)),
    "signals": Switch(
        "SUDARSHAN_SIGNALS",
        ("app",),
        ("signals", "journal"),
        ("signals", "signals"),
        ("letterbox",),
    ),
    "family": Switch(
        "SUDARSHAN_FAMILY",
        ("family", "alerts"),
        ("family", "alerts"),
        ("family", "family_state.enabled"),
        ("family_set_up",),
    ),
    "feed_rest": Switch(
        "SUDARSHAN_FEED_REST", ("feed",), ("feed",), ("feed", "rest.enabled"), ("token",)
    ),
}


@dataclass(frozen=True)
class Unit:
    """A service the helper may restart, and how long it may take to answer again."""

    port: int
    wait_s: float = 60.0
    #: Not restarted in market hours, whichever way a switch goes: with OpenAlgo away nobody can
    #: place or cancel an order, and a restarted feed can meet Upstox's limit on connections.
    held: bool = False


#: ``sudarshan-<name>.service``; ``openalgo`` is OpenAlgo's own unit (``Host.unit_name``).
UNITS = {
    "openalgo": Unit(5000, 180.0, held=True),
    "feed": Unit(5580, held=True),
    "alerts": Unit(5582),
    "portfolio": Unit(5583),
    "screener": Unit(5584),
    "family": Unit(5585),
    "journal": Unit(5586),
    "signals": Unit(5588),
    "push": Unit(5589),
}

#: The settings files: ``app`` is OpenAlgo's own .env, the others are root's, readable by one group.
FILES = ("app", "alerts", "screener", "feed", "push", "family")

# ---- the judge ---------------------------------------------------------------------------------

FORMAT = 1
MAX_REQUEST = 512  # bytes; the page's own are under 160
FRESH_S = 90  # a request is good for this long
CLOCK_SLACK_S = 5
HOUR_S = 3600
MAX_CHANGES = 12  # changes in an hour
FIELDS = frozenset({"v", "id", "at", "switch", "to"})
_IDENT = re.compile(r"[0-9a-f]{32}")

#: Why nothing was done. The sentences are the app's (sudarshan/switches/words.py).
STALE, REPEATED, TOO_MANY = "stale", "repeated", "too_many"
SAME, MARKET, MARKET_RESTART = "same", "market", "market_restart"
#: What the page never writes: a note that is not whole and plain, or names what is not on the list.
UNREADABLE, UNKNOWN = "unreadable", "unknown"
ODD = frozenset({UNREADABLE, UNKNOWN})
NO_SERVICE, OVERRIDE, FILE, BUSY = "no_service", "override", "file", "busy"


@dataclass(frozen=True)
class Asked:
    """What a request says. ``why`` is empty when it can be read, else why it cannot be used."""

    why: str = ""
    ident: str = ""
    switch: str = ""
    to: str = ""
    at: int = 0


def _once(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a field is given twice")
    return found


def read_request(raw: bytes) -> Asked:
    """The request in ``raw``: one JSON object on one line, exactly the five fields, plain ASCII, a
    name and a value of the list. Anything else is refused whole; nothing of it is repaired."""
    if not raw or len(raw) > MAX_REQUEST or raw[-1:] != b"\n":
        return Asked(UNREADABLE)  # nothing, too much, or cut off half way
    if any(byte < 0x20 or byte > 0x7E for byte in raw[:-1]):
        return Asked(UNREADABLE)  # a line break, a NUL or anything that is not plain text
    try:
        said = json.loads(raw, object_pairs_hook=_once)
    except (ValueError, RecursionError):
        return Asked(UNREADABLE)
    if not isinstance(said, dict) or said.keys() != FIELDS:
        return Asked(UNREADABLE)
    ident, at, switch, to = said["id"], said["at"], said["switch"], said["to"]
    if type(said["v"]) is not int or said["v"] != FORMAT or type(at) is not int:
        return Asked(UNREADABLE)
    if not (isinstance(ident, str) and _IDENT.fullmatch(ident)):
        return Asked(UNREADABLE)
    if not isinstance(switch, str) or switch not in SWITCHES or to not in (OFF, ON):
        return Asked(UNKNOWN, ident)
    return Asked("", ident, switch, to, at)


def judge(
    asked: Asked,
    *,
    now: float,
    seen: Collection[str],
    changes: Collection[float],
    market: bool,
    current: str | None,
    missing: Sequence[str],
) -> str:
    """Whether a readable request may be done now: "" when it may, else why not. ``current`` is
    the setting as the files have it (None: they do not agree), ``missing`` what turning it on
    still needs, ``changes`` when settings were changed before, ``seen`` the ids already handled."""
    if asked.why:
        return asked.why
    if not now - FRESH_S <= asked.at <= now + CLOCK_SLACK_S:
        return STALE
    if asked.ident in seen:
        return REPEATED
    if current == asked.to:
        return SAME
    if sum(1 for at in changes if now - HOUR_S < at <= now) >= MAX_CHANGES:
        return TOO_MANY
    if market:
        if asked.to == ON:
            return MARKET
        if any(UNITS[unit].held for unit in SWITCHES[asked.switch].units):
            return MARKET_RESTART
    if missing and (asked.to == ON or missing[0] in (NO_SERVICE, OVERRIDE)):
        return missing[0]
    return ""


# ---- market hours --------------------------------------------------------------------------------

IST = timezone(timedelta(hours=5, minutes=30), "IST")  # India keeps no daylight saving
SESSION = (9 * 60, 15 * 60 + 45)  # the 09:00 pre-open to the 15:45 F&O close
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_WINDOW = re.compile(r"(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})", re.ASCII)


def day_file(text: str) -> dict[date, tuple[int, int] | None]:
    """The days of one of the exchange's day files, each with its own window when it gives one:
    ``2026-11-08 14:05-15:40  # Muhurat``. Read as ``sudarshan/autologin/schedule.py`` reads them."""
    days: dict[date, tuple[int, int] | None] = {}
    for line in text.split("\n"):
        words = re.findall(r"[^ \t\v\f\r]+", line.removeprefix("\ufeff").split("#", 1)[0])
        if not words or not _DATE.fullmatch(words[0]):
            continue
        try:
            day = date.fromisoformat(words[0])
        except ValueError:
            continue
        found = _WINDOW.fullmatch(words[1]) if len(words) > 1 else None
        window = None
        if found:
            h1, m1, h2, m2 = (int(part) for part in found.groups())
            start, end = h1 * 60 + m1, h2 * 60 + m2
            if m1 < 60 and m2 < 60 and start < end <= 24 * 60:
                window = (start, end)
        days[day] = window or days.get(day)
    return days


def in_market_hours(now: float, holidays: str, extra: str) -> bool:
    """Whether the market is open at ``now``: 09:00 to 15:45 on a trading day. A day listed in the
    extra-days file trades in its own window; on a weekday that trades anyway, in that as well."""
    at = datetime.fromtimestamp(now, IST)
    day, minute = at.date(), at.hour * 60 + at.minute
    listed = day_file(extra)
    usual = day.weekday() < 5 and day not in day_file(holidays)
    own = listed.get(day)
    spans = [SESSION] if usual or (day in listed and own is None) else []
    if own is not None:
        spans.append(own)
    return any(start <= minute < end for start, end in spans)


# ---- the text of a settings file ------------------------------------------------------------------

MAX_SETTINGS = 256 * 1024
_TRUE, _FALSE = {"1", "on", "true", "yes"}, {"0", "off", "false", "no"}
_BIND = re.compile(rb"^[ \t]*(?:export[ \t]+)?(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[ \t]*=[ \t]*(.*)$")


class Unusable(ValueError):
    """A settings file this program does not change: it is not what a settings file looks like."""


def _lines(data: bytes) -> list[bytes]:
    """The file's lines with their ends. Raises ``Unusable`` for one that cannot be changed a line
    at a time: a quote left open, or a line carried on by a backslash, takes the next line in."""
    if len(data) > MAX_SETTINGS or b"\0" in data:
        raise Unusable("not a settings file")
    lines = data.split(b"\n")
    ended = [line + b"\n" for line in lines[:-1]] + ([lines[-1]] if lines[-1] else [])
    for line in ended:
        found = _BIND.match(line.rstrip(b"\r\n"))
        value = found[3] if found else b""
        quote = value[:1]
        if quote in (b"'", b'"') and value.count(quote) < 2:
            raise Unusable("a value runs over several lines")
        if found and value.endswith(b"\\"):
            raise Unusable("a value runs over several lines")
    return ended


def _key(line: bytes) -> str:
    found = _BIND.match(line.rstrip(b"\r\n"))
    return found[2].decode("ascii") if found else ""


def read_setting(data: bytes, key: str) -> str | None:
    """``key`` as a reader of the file takes it: "on", "off", or None for anything else it says.
    A missing or empty setting is "off", which is what every switch of the list is in the code."""
    raw = b""
    for line in _lines(data):
        if _key(line) == key:
            raw = _BIND.match(line.rstrip(b"\r\n"))[3]  # the last one counts
    quote = raw[:1]
    if quote in (b"'", b'"'):
        raw = raw[1 : raw.index(quote, 1)]
    else:
        raw = re.split(rb"[ \t]#", raw, maxsplit=1)[0]
    said = raw.decode("latin-1").strip().lower()
    return ON if said in _TRUE else OFF if said in _FALSE or not said else None


def put_lines(data: bytes, key: str, new: Sequence[bytes]) -> tuple[bytes, list[bytes]]:
    """The file with ``new`` where ``key`` was set (at the end when it was not), and the lines taken
    out. Given back those lines, it puts the setting as it was. Every other byte stays."""
    lines = _lines(data)
    taken = [line if line.endswith(b"\n") else line + b"\n" for line in lines if _key(line) == key]
    out: list[bytes] = []
    placed = False
    for line in lines:
        if _key(line) != key:
            out.append(line)
        elif not placed:
            out.extend(new)
            placed = True
    if not placed and new:
        if out and not out[-1].endswith(b"\n"):
            out[-1] += b"\r\n" if out[0].endswith(b"\r\n") else b"\n"
        out.extend(new)
    return b"".join(out), taken


def setting_line(data: bytes, key: str, to: str) -> bytes:
    """The one form a setting is written in, with the file's own line ends."""
    if to not in (OFF, ON):
        raise ValueError("a switch is on or off")
    end = b"\r\n" if data.split(b"\n", 1)[0].endswith(b"\r") else b"\n"
    return f"{key}='{to}'".encode("ascii") + end
