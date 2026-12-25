"""D25: every sentence about a switch, on the page and on Telegram.

Root's helper answers in short codes. Each has a sentence with the cause and the next step, a code
from another release falls back to a plain one, and nothing a stranger could put into the answers'
file is ever repeated.
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from switches_server import EVENING, MARKET

from sudarshan.alerts import notices
from sudarshan.alerts.outbox import SENT
from sudarshan.alerts.store import Store
from sudarshan.autologin.schedule import IST
from sudarshan.ops import events
from sudarshan.switches import catalogue, words
from sudarshan.switches.root import helper

REFUSALS = {
    code: value
    for code, value in vars(helper).items()
    if code in ("STALE", "REPEATED", "TOO_MANY", "SAME", "MARKET", "MARKET_RESTART", "UNREADABLE",
                "UNKNOWN", "NO_SERVICE", "OVERRIDE", "FILE", "BUSY", "FOLDER")
}  # fmt: skip
NEEDS = sorted({need for entry in helper.SWITCHES.values() for need in entry.needs})
OURS = (words.NOT_READY, words.STOPPED, words.OLDER)
TROUBLES = ("down", "unsaid", helper.FILE, "cut_off")
STEPS = ("waiting", "saving", "restarting", "checking", "putting_back", "not_taken")
OTHER = words.why_not("a code of another release")


def every_sentence() -> list[str]:
    said = [text for entry in catalogue.SWITCHES.values() for text in (entry.what, entry.note, entry.off)]  # fmt: skip
    said += [service.restarts for service in catalogue.SERVICES.values()]
    said += [fixed.why for fixed in catalogue.FIXED.values()]
    said += [words.step(name, switch) for switch in helper.SWITCHES for name in (*STEPS, "new")]
    for switch in helper.SWITCHES:
        for to in (helper.OFF, helper.ON):
            said += [words.why_not(code, switch, to)
                     for code in [*REFUSALS.values(), *NEEDS, *OURS]]  # fmt: skip
            said.append(words.waits(to, switch))
            for why in TROUBLES:
                for outcome in ("done", "same", "refused", "waits", "put_back", "failed"):
                    answer = {"outcome": outcome, "why": why, "switch": switch, "to": to}
                    said.append(words.result(answer)[1])
                for kind in notices.SWITCH_KINDS:
                    said += words.notice(kind, switch, to, why, "18:42 IST")
    return [text for text in dict.fromkeys(said) if text]


def test_the_page_and_roots_list_name_the_same_switches_and_services():
    assert set(catalogue.SWITCHES) == set(helper.SWITCHES)
    assert set(catalogue.SERVICES) == set(helper.UNITS)


def test_every_code_root_can_answer_has_a_sentence_of_its_own():
    assert len(REFUSALS) == 13
    for code in [*REFUSALS.values(), *NEEDS, *OURS]:
        said = words.why_not(code, "screener", helper.ON)
        assert (said == OTHER) == (code in helper.ODD), code
    general = words._trouble("a code of another release", "screener", helper.ON)
    assert len({words._trouble(why, "screener", helper.ON) for why in TROUBLES} | {general}) == 5


FORBIDDEN = re.compile(
    r"SUDARSHAN_|\.env|systemd|\broot\b|HTTP|\bhealth\b|None|\bcodes?\b|\bid\b|\barm(ed|ing)?\b|paper trad"
    r"|virtual|\bunit\b|[0-9a-f]{12}|_|  "
)


def test_a_trader_can_read_every_sentence():
    """A whole sentence in plain words: no code, no inner name, no id, no icon."""
    said = every_sentence()
    assert len(said) > 300
    bad = [
        text
        for text in said
        if FORBIDDEN.search(text)
        or not text.isascii()
        or not text[0].isupper()
        or text[-1] != "."
        or "trinetra" in text
    ]
    assert bad == []


def test_every_step_root_writes_has_its_own_sentence():
    written = set(
        re.findall(r'self\.stage\(asked, "([a-z_]+)"\)', Path(helper.__file__).read_text())
    )
    assert written == set(STEPS) - {"waiting", "not_taken"}
    assert len({words.step(name, "tax") for name in (*STEPS, "new")}) == len(STEPS) + 1


def test_what_came_of_a_change():
    def said(outcome, why="", switch="screener", to="on"):
        return words.result({"outcome": outcome, "why": why, "switch": switch, "to": to})

    assert said("done") == (True, "Screener: now on.")
    assert said("done", to="off") == (True, "Screener: now off.")
    assert said("done", "cut_off") == (
        True,
        "Screener: now on. The server had stopped half way and has finished it now.",
    )
    assert said("waits", "cut_off", "watchlists") == (
        False,
        "Watchlist sections and lists that follow: the server stopped half way through turning this "
        "on. Nothing that trading needs is restarted before the market closes, so it finishes this "
        "by itself after 15:45.",
    )
    assert said("same", "same") == (True, "Screener: already on. Nothing was changed.")
    assert said("refused", "portfolio", "tax") == (
        False,
        "Turn on Portfolio first: this reads your account through it. Nothing was changed.",
    )
    assert said("put_back", "down") == (
        False,
        "Screener could not be turned on: still off, as before. With it on, the screener did not "
        "come up. Have the server looked at.",
    )
    assert said("put_back", "down", "tax", "off") == (
        False,
        "Tax view and actual charges could not be turned off: still on, as before. With it off, "
        "the portfolio service and the journal did not come up. Have the server looked at.",
    )
    assert said("failed", "down")[1].endswith(
        "It has not come up on the old setting either. Open the System page and have the server "
        "looked at now."
    )


def test_the_market_sentence_says_when():
    assert words.why_not("market", "screener", "on", "19:15") == (
        "The market is open, or opens soon. A feature can be turned on after 19:15."
    )
    assert "restarts the price feed" in words.why_not("market_restart", "feed_rest", "off")
    assert "you could not place or cancel an order" in words.why_not(
        "market_restart", "watchlists", "off"
    )


@pytest.mark.parametrize(
    "answer",
    [
        {},
        {"outcome": "done", "switch": "<b>x</b>", "to": "rm -rf", "why": "x"},
        {"outcome": 7, "switch": None, "to": ["on"], "why": {"a": 1}},
        {"outcome": "put_back", "switch": "pay.example.in", "to": "/start", "why": "visit me"},
        {"outcome": "failed", "switch": "screener", "to": "on", "why": "send money to me"},
    ],
)
def test_nothing_in_the_answers_file_is_repeated(answer):
    text = words.result(answer)[1]
    for value in ("<b>", "rm -rf", "pay.example", "/start", "visit me", "send money"):
        assert value not in text


# ---- on Telegram ------------------------------------------------------------------------------------


def event(kind: str, at: float = EVENING, ident: str = "", **facts) -> events.Event:
    ident = ident or f"switch-{kind}"
    return events.Event(ident, kind, at, ident, "switches", facts)


def told(*found: events.Event, at: float = EVENING) -> list[str]:
    return notices.compose(list(found), datetime.fromtimestamp(at, IST)).split("\n")[1:]


def test_the_words_of_each_notice():
    facts = {"switch": "market_alerts", "to": "on"}
    assert told(event("switch_done", **facts)) == [
        "Market alerts: turned on from the Features page at 20:00 IST. Not you? Change your password "
        "(Profile, Account): that signs out every device."
    ]
    assert told(event("switch_put_back", why="down", **facts)) == [
        "From the Features page at 20:00 IST: Market alerts could not be turned on: still off, as "
        "before. With it on, the alerts service did not come up. Have the server looked at. Not you? "
        "Change your password (Profile, Account): that signs out every device."
    ]
    assert "looked at now." in told(event("switch_failed", why="down", **facts))[0]
    assert told(event("switch_waits", why="cut_off", switch="charts_sync", to="on")) == [
        "Charts on every device: the server stopped half way through turning this on. Nothing that "
        "trading needs is restarted before the market closes, so it finishes this by itself after "
        "the close and tells you then."
    ]
    assert told(event("switch_odd", why="unknown")) == [
        "Something on the server asked at 20:00 IST for a setting the Features page cannot change. "
        "Nothing was changed. If this message comes again, have the server looked at."
    ]


def test_a_notice_of_a_switch_this_release_does_not_know_is_not_sent_as_an_empty_message():
    assert words.notice("switch_done", "a_new_one", "on", "", "18:42 IST") == []
    assert words.notice("switch_done", "screener", "sideways", "", "18:42 IST") == []
    assert words.notice("report", "screener", "on", "", "18:42 IST") == []


def test_what_the_helper_records_is_what_the_desk_reads(server):
    """The helper writes its lines itself and imports nothing of the app's, so the two formats are
    held together here."""
    server.ask_for("market_alerts", "on")
    server.leave(b"rm -rf /\n")
    server.host.run()
    found = events.read_events(server.state / "events.jsonl")
    assert [one.kind for one in found] == ["switch_done", "switch_odd"]
    assert all(one.src == "switches" for one in found)
    assert len(told(*found)) == 2


@pytest.mark.parametrize("kind", notices.SWITCH_KINDS)
def test_a_change_is_told_at_once_in_market_hours_too(tmp_path, kind):
    """It may not have been the owner who made it."""
    spool, texts = tmp_path / "events.jsonl", []
    assert events.record(spool, kind=kind, event_id="switch-1", at=MARKET, run="switch-1",
                         src="switches", switch="screener", to="off", why="")  # fmt: skip
    clock = [datetime.fromtimestamp(MARKET, IST)]

    async def send(text: str) -> str:
        texts.append(text)
        return SENT

    desk = notices.NoticeDesk([spool], Store(tmp_path / "alerts.db"), send, lambda: True,
                              lambda: clock[0], market_open=lambda now: True)  # fmt: skip

    async def twice() -> None:
        for _ in range(3):
            await desk.sweep()
            clock[0] += timedelta(seconds=notices.SETTLE_S + 1)

    asyncio.run(twice())
    assert len(texts) == 1


def test_the_desk_reads_roots_file_by_default():
    from sudarshan.alerts.config import Settings

    assert events.SWITCHES_SPOOL == helper.Host().state / "events.jsonl"
    assert events.SWITCHES_SPOOL in Settings.from_env({}).notice_spools
