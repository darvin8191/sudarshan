"""The health document of sudarshan-alerts, served as GET /health on 127.0.0.1:5582 (M18.1, M6.8).

    curl -s 127.0.0.1:5582/health | python3 -m json.tool

What a person at a terminal, or a later check, wants first: which release is installed (``release``,
read from the deploy tool's record; ``version`` is this service's own code and is not the release),
whether the service is up and what it is doing, whether the owner's key was found, and what has gone
to Telegram. Nothing secret is on it: no key, no user name, no message text.

The market alerts' local API (market/api.py) is the one listener on 5582: its /health returns this
document with the market fields added (``market_alerts``, ``market_state``, ``alerts_active``,
``instruments``). The names here are fixed; the market fields must not reuse them.

``report_desk`` (M15.7) is the report desk's own block (``ReportDesk.health``): on or off and why,
the reports waiting and when the last one went to Telegram. Without a desk it says why there is
none (order alerts switched off, ``SUDARSHAN_JOURNAL=off`` in alerts.env, no key to seal with), or
``starting`` before the service has built it. The journal reads it for the Reports page.

``signals_desk`` (M13.10) is the signals desk's counts (``SignalsDesk.health``): items waiting,
taken, known before, sent, dropped, skipped, stale and unsure; null before the desk is built or
while order alerts are off. Counts only: nothing TRINETRA wrote.

``telegram_positions`` (N17.1) is the Position lane's counts beside the order lane's ``telegram``:
the messages and lines saying what fills left of their positions that went, the lines dropped (not
sent within a minute, or past the lane's cap) and failed, and the lines waiting now; null before
the lane is built or while order alerts are off.

``leftover_desk`` (M5.20) is the leftover desk's counts (``LeftoverDesk.health``): looks made after
fills, notices told, looks where what is held could not be worked out, looks where the books could
not be read, instruments waiting for a look, Position lines said (``held``), and whether those lines
are off for the rest of the day (``lines_off_today``: more than 2,000 orders filled today, N17.1);
null before the desk is built. Counts only.

``phone`` (M10.6, D13) is the outbox's channel "On this phone" (``phone.PhoneOutlet.health``): on,
switched off on the server, not answering, or nothing sent yet; the messages waiting, offered,
dropped and the posts that failed. Counts only.

``night_hours`` (M10.9, M20.4) says the owner's night hours in words, from alerts.env: "Night hours
22:30 to 07:00: TRINETRA's messages that can wait are sent at 07:00.", that there are none, or why
a value set for them was not used.
"""

from __future__ import annotations

from sudarshan.ops.release import installed_release

from . import __version__
from .reports_desk import OFF, STARTING
from .signals_desk import night_words


def health_document(service) -> dict:
    """The health document: plain facts from memory and one small file, nothing secret.

    Safe to call from anywhere in the service's process (the page below, the market alerts' API):
    synchronous, it changes nothing, and its only I/O is reading the deploy tool's record of the
    installed release. The values are copies, so a caller may add to or change the result. The
    names are fixed; a caller adding its own fields must not reuse them (the market alerts name
    theirs ``market_state`` and so on).
    """
    outbox = service.outbox
    return {
        "service": "sudarshan-alerts",
        "release": installed_release(service.settings.deployed_tag_file),
        "version": __version__,
        "state": service.state,
        "detail": service._detail,
        "window": service._window_text(),
        "owner_ready": service.owner is not None,
        "owner_problem": service._owner_problem,
        "stats": dict(service.stats),
        "telegram": dict(outbox.stats) if outbox is not None else None,
        "telegram_positions": position_lane_block(service),
        "report_desk": report_desk_block(service),
        "signals_desk": signals_desk_block(service),
        "leftover_desk": leftover_desk_block(service),
        "phone": phone_block(service),
        "night_hours": night_words(
            service.settings.night_hours, service.settings.night_hours_problem
        ),
    }


def report_desk_block(service) -> dict:
    """The report desk's block: its own when it runs, else why there is none (a copy)."""
    desk = getattr(service, "reports", None)
    if desk is not None:
        return desk.health()
    why = getattr(service, "reports_off", None)
    return {
        "state": OFF if why else STARTING,
        "on": False,
        "reason": why,
        "waiting": None,
        "last_delivery_ms": None,
    }


def signals_desk_block(service) -> dict | None:
    """The signals desk's counts (M13.10), or None before it is built or with order alerts off."""
    desk = getattr(service, "signals", None)
    return desk.health() if desk is not None else None


def position_lane_block(service) -> dict | None:
    """The Position lane's counts (N17.1), or None before it is built or with order alerts off."""
    lane = getattr(service, "positions", None)
    return lane.health() if lane is not None else None


def phone_block(service) -> dict | None:
    """The channel "On this phone" (D13), or None when it could not be sealed."""
    phone = getattr(service, "phone", None)
    return phone.health() if phone is not None else None


def leftover_desk_block(service) -> dict | None:
    """The leftover desk's counts (M5.20), or None before it is built or with order alerts off."""
    desk = getattr(service, "leftovers", None)
    return desk.health() if desk is not None else None
