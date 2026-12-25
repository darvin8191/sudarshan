"""The sentences about a change: why it cannot be made, what came of it, and the Telegram line (D25).

Root's helper answers in short codes (``root/helper.py``); this is where each becomes a sentence that
names the cause and the next step. Pure: every input is an argument.
"""

from __future__ import annotations

from collections.abc import Sequence

from .catalogue import SERVICES, SWITCHES
from .root import helper

HAVE_IT_LOOKED_AT = "Have the server looked at."
#: The end of the usual day, for a sentence that is not given the day's own.
USUAL_CLOSE = "15:45"

OFF = helper.OFF
#: What turning one on needs first (``helper.Host.missing``), with the step that brings it.
NEEDS = {
    "token": "It needs the Upstox read-only token (Analytics Token), which is not on the server yet.",
    "letterbox": "It needs TRINETRA's letterbox first, a one-time set-up on the server (the README, "
    '"The TRINETRA view").',
    "family_set_up": "It needs the family view's one-time set-up on the server first (the README, "
    '"The family view\'s one-time set-up").',
    "portfolio": "Turn on Portfolio first: this reads your account through it.",
    helper.NO_SERVICE: "The part of SUDARSHAN that does this is not installed on this server yet. It "
    "comes with a release.",
    helper.OVERRIDE: "It is also set in the service's own settings file on the server, and that line "
    "wins over this page. Have it taken out there.",
}
NOTHING = "Nothing was changed."
#: Of the app's own: the owner has not installed root's part, its watcher does not run, or it is older
#: than this release.
NOT_READY, STOPPED, OLDER = "not_ready", "stopped", "older"
#: The hours begin half an hour before the market does (``helper.EARLY``).
OPEN = "The market is open, or opens soon"
#: Of a change that was cut off and is over.
LATE = " The server had stopped half way and has finished it now."


def title(switch: str) -> str:
    return SWITCHES[switch].title if switch in SWITCHES else "This feature"


def way(to: str) -> str:
    return "off" if to == OFF else "on"


def services(units: Sequence[str]) -> str:
    """ "the portfolio service and the journal"."""
    names = [SERVICES[unit].name for unit in units if unit in SERVICES]
    return " and ".join(names) or "a service"


def market(to: str, switch: str, until: str = USUAL_CLOSE) -> str:
    """Why it waits for the close: ``until`` is the time the market closes today."""
    if to != OFF:
        return f"{OPEN}. A feature can be turned on after {until}."
    if switch in helper.SWITCHES and "feed" in helper.SWITCHES[switch].units:
        return f"{OPEN}, and turning this off restarts the price feed. Turn it off after {until}."
    return (
        f"{OPEN}, and turning this off restarts SUDARSHAN itself: for up to a minute you could not "
        f"place or cancel an order. Turn it off after {until}."
    )


def waits(to: str, switch: str, until: str = USUAL_CLOSE) -> str:
    """The same on the feature's own card, below the page's line that the market is open."""
    if to != OFF:
        return f"It can be turned on after {until}."
    feed = switch in helper.SWITCHES and "feed" in helper.SWITCHES[switch].units
    who = SERVICES["feed" if feed else "openalgo"].name
    return f"Turning it off restarts {who}, so that waits until {until}."


def why_not(code: str, switch: str = "", to: str = "", until: str = USUAL_CLOSE) -> str:
    """Why a change was not made, or cannot be made now; the caller adds that nothing changed."""
    if code in NEEDS:
        return NEEDS[code]
    if code in (helper.MARKET, helper.MARKET_RESTART):
        return market(to, switch, until)
    return {
        NOT_READY: "This server cannot change settings from the phone yet.",
        STOPPED: "This server takes no changes from the phone now: the part of it that makes them has "
        "stopped. " + HAVE_IT_LOOKED_AT,
        helper.FOLDER: "The settings on the server could be changed by somebody else there, so "
        "nothing is changed from here. " + HAVE_IT_LOOKED_AT,
        OLDER: "The server's own part of this page does not know this feature yet. The next release "
        "brings it.",
        helper.SAME: f"{title(switch)}: already {way(to)}.",
        helper.STALE: "The server took too long to pick this up. Try again.",
        helper.REPEATED: "The server has answered this request already.",
        helper.TOO_MANY: f"Settings were changed {helper.MAX_CHANGES} times in the last hour, the "
        "most this page may do. Try again in an hour.",
        helper.BUSY: "The server is installing a release or sending the nightly backup. Try again in "
        "a few minutes.",
        helper.FILE: "A settings file on the server is not as this page expects it. "
        + HAVE_IT_LOOKED_AT,
    }.get(
        code,
        "The server could not read this request. Reload the page and try again; if it says this "
        "again, have the server looked at.",
    )


def _who(switch: str) -> str:
    return services(helper.SWITCHES[switch].units if switch in helper.SWITCHES else ())


def step(name: str, switch: str) -> str:
    """What the server does now, while a change runs."""
    return {
        "waiting": "The server is about to start.",
        "saving": "Saving the setting.",
        "restarting": f"Restarting {_who(switch)}.",
        "checking": f"Waiting until {_who(switch)} answers.",
        "putting_back": "It did not work. Putting the old setting back.",
        "not_taken": f"The server did not pick this up. {NOTHING} Try again; if it says this again, "
        "have the server looked at.",
    }.get(name, "The server is working on it.")


def _trouble(code: str, switch: str, to: str) -> str:
    """What went wrong with a change that was put back."""
    who = _who(switch)
    return {
        "down": f"With it {way(to)}, {who} did not come up.",
        "unsaid": f"{who[0].upper()}{who[1:]} came up and did not turn it {way(to)}.",
        helper.FILE: "A settings file on the server could not be written.",
        "cut_off": "The server stopped half way through the change.",
    }.get(code, "The change did not work.")


def result(answer: dict, until: str = USUAL_CLOSE) -> tuple[bool, str]:
    """An answer of root's as the page shows it: whether it is as asked, and the sentence."""
    outcome, why = str(answer.get("outcome")), str(answer.get("why") or "")
    switch, to = str(answer.get("switch") or ""), str(answer.get("to") or "")
    if outcome == "done":
        return True, f"{title(switch)}: now {way(to)}.{LATE if why == 'cut_off' else ''}"
    if outcome == "waits":
        return False, (
            f"{title(switch)}: the server stopped half way through turning this {way(to)}. Nothing "
            f"that trading needs is restarted before the market closes, so it finishes this by "
            f"itself after {until}."
        )
    if outcome == "same":
        return True, f"{why_not(helper.SAME, switch, to)} {NOTHING}"
    was = "on" if to == OFF else "off"
    if outcome == "put_back":
        return False, (
            f"{title(switch)} could not be turned {way(to)}: still {was}, as before. "
            f"{_trouble(why, switch, to)} {HAVE_IT_LOOKED_AT}"
        )
    if outcome == "failed":
        return False, (
            f"{title(switch)} could not be turned {way(to)}. {_trouble(why, switch, to)} It has not "
            "come up on the old setting either. Open the System page and have the server looked at "
            "now."
        )
    return False, f"{why_not(why, switch, to, until)} {NOTHING}"


#: Said with every change that is told: the one thing to do when somebody else made it.
NOT_YOU = "Not you? Change your password (Profile, Account): that signs out every device."


def notice(kind: str, switch: str, to: str, why: str, when: str) -> list[str]:
    """The lines of one Telegram notice (``sudarshan/alerts/notices.py``); ``when`` is its time."""
    if kind == "switch_odd":
        return [
            f"Something on the server asked at {when} for a setting the Features page cannot change. "
            "Nothing was changed. If this message comes again, have the server looked at."
        ]
    if switch not in SWITCHES or to not in (helper.OFF, helper.ON):
        return []
    if kind == "switch_done":
        return [
            f"{title(switch)}: turned {way(to)} from the Features page at {when}."
            f"{LATE if why == 'cut_off' else ''} {NOT_YOU}"
        ]
    if kind == "switch_waits":
        return [
            f"{title(switch)}: the server stopped half way through turning this {way(to)}. Nothing "
            "that trading needs is restarted before the market closes, so it finishes this by itself "
            "after the close and tells you then."
        ]
    if kind in ("switch_put_back", "switch_failed"):
        _, said = result(
            {"outcome": kind.removeprefix("switch_"), "switch": switch, "to": to, "why": why}
        )
        return [f"From the Features page at {when}: {said} {NOT_YOU}"]
    return []
