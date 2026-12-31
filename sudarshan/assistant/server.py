"""The server's health, for the assistant (M17.3, A4): the server check's last report. ("The server
watch" is what keeps the owner's stops, ``sudarshan/bracket``: no answer here calls the check so.)

``sudarshan-watch`` looks every two minutes and writes one report; this reads that file, as the
System page and Telegram's ``/server`` do, and starts nothing. A report that is missing or old is
said to be so. No address, path or process is told: only a check's name and its state, and (E96)
the day the Upstox read-only token says it ends on, which the token's check carries as a fact.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sudarshan.ops import telegram as watch
from sudarshan.ops.release import TAG
from sudarshan.ops.watch import heartbeat

from . import fmt
from .answer import NotNow, reading
from .tools import now_ms, tool

LEVELS = {
    "failing": "not working",
    "warning": "to look at",
    "unread": "could not be read just now",
    "off": "switched off",
    watch.RESTING: "not looked at while the market is closed",
    "fine": "fine",
}


#: The figure that names the Analytics Token's last day (E96).
TOKEN_UNTIL = "Upstox read-only token valid until"


def token_until(checks: list[Mapping[str, Any]]) -> str | None:
    """The day the Analytics Token says it ends on, in India (``Tue 17 Aug 2027``), from the fact
    the token's check carries; None when the report names none (the token carries no such day,
    or this report is an older release's)."""
    for check in checks:
        facts = check.get("facts")
        if check.get("name") != "analytics_token" or not isinstance(facts, Mapping):
            continue
        ends = facts.get("ends")
        # Ten digits: the seconds of every instant from 2001 to 2286, and nothing shorter.
        if isinstance(ends, str) and ends.isascii() and ends.isdecimal() and len(ends) == 10:
            return fmt.day(fmt.day_at(int(ends) * 1000))
    return None


@tool("Server: is everything running")
def server_health() -> dict[str, Any]:
    """Whether the owner's trading server is well: every server check (the services, the Upstox
    login, the price feed, the disk, the memory, the backups), what needs the owner first, and
    the day the Upstox read-only token is valid until.
    """
    now = now_ms()
    report = watch.watch_report()
    if report is None:
        raise NotNow(watch.NO_REPORT)
    at = int(float(report["at"]) * 1000)
    age_s = (now - at) / 1000
    checks = [check for check in report["checks"] if isinstance(check, Mapping)]
    order = list(LEVELS)
    known = [check for check in checks if watch.level_of(check) in LEVELS]
    known.sort(key=lambda check: order.index(watch.level_of(check)))
    levels = [watch.level_of(check) for check in known]
    counts = {level: levels.count(level) for level in LEVELS}
    release = report.get("release")
    beat = report.get("heartbeat")
    state = beat.get("state") if isinstance(beat, Mapping) else None
    needs = [c for c in known if c["level"] in ("failing", "warning")]
    return reading(
        "The server check's last look at the owner's server"
        + (", what needs the owner first." if needs else ": nothing needs the owner."),
        now_ms=at,
        figures={
            "release": release if isinstance(release, str) and TAG.fullmatch(release) else None,
            **{LEVELS[level]: fmt.quantity(n) for level, n in counts.items() if n},
            TOKEN_UNTIL: token_until(checks),
        },
        rows=[
            {
                "check": watch.CHECK_WORDS.get(str(check.get("name")), "a server check"),
                "state": LEVELS[watch.level_of(check)],
            }
            for check in known
            if check["level"] != "fine"
        ],
        hint="The System page in SUDARSHAN has each.",
        notes=[
            "The server check has not looked since then: if this stays, the check has stopped."
            if age_s > watch.STALE_S else None,
            heartbeat.WORDS[state] if state in heartbeat.WORDS and state != heartbeat.SENT else None,
            "The System page says what each needs." if needs else None,
        ],
    )  # fmt: skip
