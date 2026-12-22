"""D25: the judge of root's helper, as a pure function: what it takes, and a suite of hostile notes.

Every note here is bytes in and a verdict out. A program that runs as the app's account can write any
bytes it likes, so the suite is about what such a program could try, not about what the page sends.
"""

from __future__ import annotations

import json

import pytest

from sudarshan.switches.root import helper
from sudarshan.switches.root.helper import Asked, judge, read_request

NOW = 1_767_000_000  # any moment
IDENT = "0123456789abcdef" * 2


def note(**over) -> bytes:
    said = {"v": 1, "id": IDENT, "at": NOW, "switch": "market_alerts", "to": "on"} | over
    return json.dumps({k: v for k, v in said.items() if v is not ...}).encode() + b"\n"


def verdict(raw: bytes = b"", asked: Asked | None = None, **facts) -> str:
    known = {"now": NOW + 1, "seen": [], "changes": [], "market": False, "current": "off",
             "missing": []} | facts  # fmt: skip
    return judge(asked or read_request(raw or note()), **known)


# ---- what the page sends ------------------------------------------------------------------------


@pytest.mark.parametrize("switch", helper.SWITCHES)
@pytest.mark.parametrize(("to", "current"), [("on", "off"), ("off", "on")])
def test_every_switch_of_the_list_goes_both_ways(switch, to, current):
    asked = read_request(note(switch=switch, to=to))
    assert asked == Asked("", IDENT, switch, to, NOW)
    assert verdict(asked=asked, current=current) == ""


def test_the_longest_name_fits_with_room_to_spare():
    longest = max(helper.SWITCHES, key=len)
    assert len(note(switch=longest, to="off")) < helper.MAX_REQUEST / 3


# ---- hostile notes: refused whole ---------------------------------------------------------------

HOSTILE = {
    "nothing": b"",
    "only a line end": b"\n",
    "half a note": note()[:40],
    "a whole note without its line end (still being written)": note()[:-1],
    "two notes": note() + note(),
    "a note, then more": note() + b"x\n",
    "text": b"turn everything on\n",
    "a list": b"[" + note()[:-1] + b"]\n",
    "a number": b"1\n",
    "null": b"null\n",
    "a bare word": b'"market_alerts"\n',
    "a field too few": note(at=...),
    "a field too many": note(path="/etc/passwd"),
    "a unit to restart": note(units=["ssh"]),
    "an empty extra field": note(**{"": ""}),
    "a field given twice": note()[:-2] + b', "switch": "family"}\n',
    "the wrong format": note(v=2),
    "a format that is only like 1": note(v=True),
    "a format in words": note(v="1"),
    "a time in words": note(at=str(NOW)),
    "a time with a fraction": note(at=NOW + 0.5),
    "a time that is no number": note(at=...)[:-2] + b', "at": NaN}\n',
    "an endless time": note(at=...)[:-2] + b', "at": Infinity}\n',
    "a time that is true": note(at=True),
    "no id": note(id=""),
    "a short id": note(id="abc"),
    "an id with a path in it": note(id="../../../../etc/cron.d/x000000000"),
    "an id in capitals": note(id=IDENT.upper()),
    "an id with a line break after it": note(id=IDENT)[:-1].replace(
        IDENT.encode(), IDENT[:-1].encode() + b"\n"
    )
    + b"\n",
    "an id that is a list": note(id=[IDENT]),
    "a line break inside": note().replace(b", ", b",\n", 1),
    "a carriage return": note()[:-1] + b"\r\n",
    "a NUL": note()[:-1] + b"\0\n",
    "a tab": note().replace(b": ", b":\t", 1),
    "an escape for the terminal": note()[:-1] + b"\x1b[2J\n",
    "letters that are not plain": note(switch="...").replace(b"...", "märket".encode()),
    "a byte-order mark": b"\xef\xbb\xbf" + note(),
    "too long": note(switch="m" * 600),
    "deep": b"[" * 400 + b"]" * 100 + b"\n",
    "deep and whole": b"[" * 250 + b"]" * 250 + b"\n",
}


@pytest.mark.parametrize("name", HOSTILE)
def test_a_hostile_note_is_refused_whole(name):
    asked = read_request(HOSTILE[name])
    assert asked == Asked(helper.UNREADABLE), name  # nothing of it is kept, not even its id
    assert verdict(asked=asked) == helper.UNREADABLE


NAMES = {
    "the risk guard": {"switch": "SUDARSHAN_RISK_GUARD"},
    "a setting's own name": {"switch": "SUDARSHAN_MARKET_ALERTS"},
    "automation": {"switch": "automation"},
    "order alerts": {"switch": "order_alerts"},
    "a path": {"switch": "../../etc/sudarshan/alerts"},
    "a path with a NUL written out": {"switch": "market_alerts\\u0000"},
    "a line break written out": {"switch": "market_alerts\nSUDARSHAN_RISK_GUARD=off"},
    "a name with a space": {"switch": "market_alerts "},
    "a name in capitals": {"switch": "MARKET_ALERTS"},
    "an empty name": {"switch": ""},
    "a name that is a list": {"switch": ["market_alerts"]},
    "a name that is a number": {"switch": 0},
    "no name": {"switch": None},
    "a method of the list": {"switch": "__class__"},
    "a way with a line break": {"to": "on\nSUDARSHAN_AUTOMATION=on"},
    "a way with a quote": {"to": "on'"},
    "a command": {"to": "$(id)"},
    "a stage of the risk guard": {"to": "sandbox"},
    "live": {"to": "live"},
    "ON": {"to": "ON"},
    "a way with a space": {"to": "on "},
    "true": {"to": True},
    "one": {"to": 1},
    "an empty way": {"to": ""},
    "no way": {"to": None},
    "a list of ways": {"to": ["on"]},
}


@pytest.mark.parametrize("name", NAMES)
def test_a_name_or_a_way_that_is_not_on_the_list_is_refused(name):
    asked = read_request(note(**NAMES[name]))
    assert asked.why == helper.UNKNOWN, name
    assert (asked.switch, asked.to) == (
        "",
        "",
    )  # what it said goes nowhere, not into the answer either
    assert verdict(asked=asked) == helper.UNKNOWN


def test_what_the_page_could_never_write_is_told_apart_from_a_plain_refusal():
    assert helper.ODD == {helper.UNREADABLE, helper.UNKNOWN}


# ---- old, repeated, too many --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("at", "why"),
    [
        (NOW, ""),
        (NOW + 1 - helper.FRESH_S, ""),
        (NOW - helper.FRESH_S, helper.STALE),
        (NOW - 86_400, helper.STALE),
        (0, helper.STALE),
        (-1, helper.STALE),
        (NOW + 1 + helper.CLOCK_SLACK_S, ""),
        (NOW + 2 + helper.CLOCK_SLACK_S, helper.STALE),  # from a time that has not come
        (10**15, helper.STALE),
    ],
)
def test_a_note_is_good_for_ninety_seconds(at, why):
    assert verdict(note(at=at)) == why


def test_a_note_seen_before_is_refused_whatever_came_of_it():
    assert verdict(seen=[IDENT]) == helper.REPEATED
    assert verdict(seen=["f" * 32]) == ""


def test_twelve_changes_an_hour_and_no_more():
    recent = [NOW - 60 * i for i in range(helper.MAX_CHANGES)]
    assert verdict(changes=recent) == helper.TOO_MANY
    assert verdict(note(to="off"), current="on", changes=recent) == helper.TOO_MANY
    assert verdict(changes=recent[1:]) == ""
    old = [NOW - helper.HOUR_S - 60 * i for i in range(40)]
    assert verdict(changes=old) == "" and verdict(changes=old + recent[1:]) == ""
    assert verdict(changes=[NOW + 9_999] * 40) == ""  # a clock set back never locks the owner out


def test_a_setting_that_is_so_already_needs_no_restart():
    assert verdict(current="on") == helper.SAME
    assert verdict(note(to="off"), current="off") == helper.SAME
    assert verdict(note(to="off"), current="off", market=True) == helper.SAME
    for to in ("on", "off"):  # two files that do not agree: either way may be asked for
        assert verdict(note(to=to), current=None) == ""


# ---- market hours ---------------------------------------------------------------------------------


@pytest.mark.parametrize("switch", helper.SWITCHES)
def test_in_market_hours_nothing_is_turned_on(switch):
    assert verdict(note(switch=switch), market=True) == helper.MARKET
    assert verdict(note(switch=switch), market=True, current=None) == helper.MARKET


def test_in_market_hours_a_feature_is_turned_off_unless_the_app_or_the_feed_would_restart():
    held = {
        name
        for name in helper.SWITCHES
        if verdict(note(switch=name, to="off"), market=True, current="on") == helper.MARKET_RESTART
    }
    assert held == {"watchlists", "charts_sync", "feed_rest"}
    for name in set(helper.SWITCHES) - held:
        assert verdict(note(switch=name, to="off"), market=True, current="on") == "", name


def test_only_openalgo_and_the_price_feed_are_held():
    assert {name for name, unit in helper.UNITS.items() if unit.held} == {"openalgo", "feed"}


# ---- what is missing --------------------------------------------------------------------------------


def test_what_it_needs_first_stops_only_turning_it_on():
    off = note(switch="journal", to="off")
    assert verdict(note(switch="journal"), missing=["portfolio"]) == "portfolio"
    assert verdict(off, current="on", missing=["portfolio"]) == ""
    for stands_in_the_way in (helper.NO_SERVICE, helper.OVERRIDE):
        assert verdict(note(switch="journal"), missing=[stands_in_the_way]) == stands_in_the_way
        assert verdict(off, current="on", missing=[stands_in_the_way]) == stands_in_the_way
