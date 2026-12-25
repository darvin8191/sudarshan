"""D25: what the page shows is what the files say, and it answers as root would.

The page may not promise what root then refuses, nor hide what root would do, so each case here is
put to both: the page's judgement, and the helper's own answer to a note.
"""

from __future__ import annotations

import json
import os
import threading

import pytest
from switches_server import EVENING, MARKET, Server

from sudarshan.switches import ask, catalogue, state, words
from sudarshan.switches.root import helper


@pytest.fixture
def ready(server):
    server.install()
    return server


def card(server: Server, switch: str) -> dict:
    return {one["id"]: one for one in state.page(server.seen(), {})["switches"]}[switch]


# ---- the states ---------------------------------------------------------------------------------


def test_every_switch_is_shown_as_its_file_has_it(ready):
    page = state.page(ready.seen(), {})
    assert page["ready"] is True and page["market_until"] == ""
    listed = [(one["group"], one["id"]) for one in page["switches"]]
    assert listed == [(group, name) for group, names in catalogue.GROUPS.items() for name in names]
    assert sorted(name for _group, name in listed) == sorted(catalogue.SWITCHES), "each once"
    assert {one["id"] for one in page["switches"] if one["state"] == "on"} == {"portfolio"}
    for n, switch in enumerate(catalogue.SWITCHES):
        to = "off" if switch == "portfolio" else "on"
        if switch == "portfolio":
            continue
        assert ready.ask_for(switch, to, ident=f"{n:032x}")["outcome"] == "done"
        assert card(ready, switch)["state"] == to
        ready.now += 600  # twelve an hour


def test_a_card_says_what_restarts_and_whether_the_page_goes_away(ready):
    assert card(ready, "watchlists")["restarts_app"] is True
    assert "the app is away for up to a minute" in card(ready, "watchlists")["restarts"][0]
    tax = card(ready, "tax")
    assert tax["restarts_app"] is False
    assert tax["restarts"] == ["The portfolio service restarts.", "The journal restarts."]


def test_no_setting_no_place_and_no_secret_is_in_what_the_page_gets(ready):
    ready.ask_for("market_alerts", "on")
    ready.leave(ready.note("screener", "on", ident="cd" * 16))
    said = json.dumps(state.page(ready.seen(), {"SUDARSHAN_RISK_GUARD": "on"}))
    for word in ("SUDARSHAN_", ".env", "/etc", "/var", str(ready.root), "a-secret", "not-a-token",
                 "127.0.0.1", "MCP_"):  # fmt: skip
        assert word not in said, word


def test_a_file_that_cannot_be_read_is_said_and_never_waited_for(ready):
    (ready.etc / "screener.env").unlink(missing_ok=True)
    os.mkfifo(ready.etc / "screener.env")  # nobody will ever write to it
    shown = card(ready, "screener")
    assert shown["state"] is None
    assert shown["why_not"]["on"].startswith("A settings file on the server is not as this page")
    (ready.app / ".env").write_text("A='" + "x" * (helper.MAX_SETTINGS + 5) + "'\n")
    assert card(ready, "tax")["state"] is None


def test_a_service_this_release_does_not_have_is_not_shown(ready):
    (ready.app / "sudarshan/ops/systemd/sudarshan-push.service").unlink()
    assert "push" not in {one["id"] for one in state.page(ready.seen(), {})["switches"]}


# ---- the same answer as root's -------------------------------------------------------------------


def _no_token(server):
    (server.etc / "upstox_analytics_token").write_text("")


def _no_letterbox(server):
    (server.etc / "signals.env").unlink()


def _no_portfolio(server):
    env = server.app / ".env"
    env.write_text(env.read_text().replace("SUDARSHAN_PORTFOLIO='on'", "SUDARSHAN_PORTFOLIO='off'"))


def _own_line(server):
    (server.etc / "journal.env").write_text("export SUDARSHAN_JOURNAL = 'off'\n")


def _no_unit(server):
    for name in ("sudarshan-push.service", "sudarshan-screener.service"):
        (server.root / "units" / name).unlink()


def _not_started_at_boot(server):
    (server.root / "units/multi-user.target.wants/sudarshan-family.service").unlink()


def _files_disagree(server):
    (server.root / "family_etc" / "family.env").write_text("SUDARSHAN_FAMILY='on'\n")
    (server.etc / "alerts.env").write_text("SUDARSHAN_FAMILY='off'\nSUDARSHAN_MARKET_ALERTS=yes\n")


def _broken_file(server):
    (server.etc / "alerts.env").write_text("SUDARSHAN_MARKET_ALERTS='on\nand on'\n")


CASES = {
    "as installed": lambda server: None,
    "no token": _no_token,
    "no letterbox": _no_letterbox,
    "the portfolio off": _no_portfolio,
    "a line of the service's own": _own_line,
    "a service missing": _no_unit,
    "a service not started at boot": _not_started_at_boot,
    "a file that is not one": _broken_file,
}


@pytest.mark.parametrize("when", [EVENING, MARKET], ids=["evening", "market"])
@pytest.mark.parametrize("case", CASES)
def test_the_page_and_root_answer_alike(tmp_path, case, when):
    server = Server(tmp_path, now=when)
    server.install()
    CASES[case](server)
    tried = 0
    for switch in helper.SWITCHES:
        for to in (helper.ON, helper.OFF):
            code, sentence = state.why_not(server.seen(), switch, to)
            assert bool(code) == bool(sentence)
            found = server.ask_for(switch, to, ident=f"{tried:032x}")
            assert (found["why"] if found["outcome"] != "done" else "") == code, (switch, to)
            tried += 1
            server.now += 400  # twelve an hour, and still the same part of the day
    assert tried == 2 * len(helper.SWITCHES)


def test_two_files_that_disagree_offer_both_ways(ready):
    """Only root sees the family view's own file, so the page goes by the other one."""
    _files_disagree(ready)
    assert card(ready, "family")["state"] == "off"
    assert card(ready, "market_alerts")["state"] == "on"
    assert ready.ask_for("family", "off")["outcome"] == "done", "root puts the two right"


# ---- what is not there yet -------------------------------------------------------------------------


def test_a_server_without_roots_part_says_so_and_shows_the_states(server):
    server.release()
    page = state.page(server.seen(), {})
    assert page["ready"] is False and len(page["switches"]) == len(catalogue.SWITCHES)
    server.host.run()  # it ran once, and is not started with the server
    assert state.page(server.seen(), {})["ready"] is False


def test_an_installed_copy_of_an_older_release_does_not_know_a_new_switch(ready):
    known = json.loads((ready.state / "state.json").read_text())
    del known["switches"]["screener_record"]
    (ready.state / "state.json").write_text(json.dumps(known))
    assert state.why_not(ready.seen(), "screener_record", "on")[0] == words.OLDER
    assert "next release" in card(ready, "screener_record")["why_not"]["on"]
    assert card(ready, "screener")["why_not"]["on"] == ""


@pytest.mark.parametrize(
    "text", ["", "[]", "{}", '{"switches": []}', '{"switches": {}}', "{" * 5000, '"on"', "\0"]
)
def test_a_damaged_record_of_roots_is_none_at_all(ready, text):
    for name in ("state.json", "now.json", "results.json"):
        (ready.state / name).write_text(text)
    page = state.page(ready.seen(), {})
    assert (page["ready"], page["change"], page["last"]) == (False, None, [])


def test_the_family_set_up_is_known_by_its_account(ready):
    seen = ready.seen()
    assert seen.has("family_set_up") is True
    seen.family_account = "nobody-of-that-name"
    assert seen.has("family_set_up") is False
    assert "one-time set-up" in state.why_not(seen, "family", "on")[1]


# ---- market hours ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hours", "minutes", "until"),
    [(-11, -1, ""), (-11, 0, "15:45"), (-4, -16, "15:45"), (-4, -15, ""), (0, 0, "")],
)
def test_the_page_says_when_the_market_closes(ready, hours, minutes, until):
    ready.now = EVENING + hours * 3600 + minutes * 60  # EVENING is 20:00
    assert state.page(ready.seen(), {})["market_until"] == until


def test_a_card_says_in_market_hours_what_waits_and_why(ready):
    for switch in ("watchlists", "feed_rest", "screener"):
        assert ready.ask_for(switch, "on", ident=switch.encode().hex()[:16].ljust(32, "0"))
    ready.now = MARKET
    assert card(ready, "watchlists")["why_not"]["off"] == (
        "Turning it off restarts SUDARSHAN itself, so that waits until 15:45."
    )
    assert card(ready, "feed_rest")["why_not"]["off"] == (
        "Turning it off restarts the price feed, so that waits until 15:45."
    )
    assert card(ready, "screener")["why_not"]["off"] == "", "what misbehaves can be turned off"


def test_a_special_session_has_its_own_end(ready):
    (ready.etc / "nse_extra_trading_days.txt").write_text("2026-12-28 19:30-21:15  # one evening\n")
    assert ready.seen().until == "21:15"
    assert card(ready, "screener")["why_not"]["on"] == "It can be turned on after 21:15."
    assert "after 21:15" in state.why_not(ready.seen(), "screener", "on")[1]
    (ready.etc / "nse_extra_trading_days.txt").write_text("2026-12-28 15:30-17:00\n")
    ready.now = MARKET
    assert ready.seen().until == "17:00", "one window that runs into the other"


# ---- the settings that stay on the server ---------------------------------------------------------

VALUES = (None, "", "off", "sandbox", "on", " ON ", "'on'", "true", "True", "1", "yes", "nonsense")


def _readers():
    from sudarshan.automation import flag as automation
    from sudarshan.books import cancel_all_flag, lag_flag, protect_flag
    from sudarshan.guard import flag as guard

    named = {"off": catalogue.OFF, "sandbox": catalogue.SANDBOX, "on": catalogue.ON}
    yes = {True: catalogue.ON, False: catalogue.OFF}
    return {
        "risk_guard": lambda: named[guard.stage()],
        "automation": lambda: named[automation.stage()],
        "protect": lambda: named[protect_flag.stage()],
        "cancel_all": lambda: yes[cancel_all_flag.every_open()],
        "reversal": lambda: yes[lag_flag.sends()],
        # app.py starts the remote MCP by this very test
        "assistant": lambda: yes[os.getenv("MCP_HTTP_ENABLED", "False").lower() == "true"],
    }


@pytest.mark.parametrize("value", VALUES)
@pytest.mark.parametrize("name", sorted(_readers()))
def test_a_stage_is_said_as_its_own_code_reads_it(monkeypatch, name, value):
    """Never "On" for a guard whose code reads the value as off."""
    entry = catalogue.FIXED[name]
    monkeypatch.delenv(entry.key, raising=False)
    if value is not None:
        monkeypatch.setenv(entry.key, value)
    assert state.stage(os.environ, entry) == _readers()[name]()


def test_the_rest_is_shown_when_its_release_has_it(ready):
    shown = {one["id"] for one in state.page(ready.seen(), {})["fixed"]}
    assert shown == {name for name, entry in catalogue.FIXED.items() if not entry.part}
    for part in {entry.part for entry in catalogue.FIXED.values() if entry.part}:
        (ready.app / part).parent.mkdir(parents=True, exist_ok=True)
        (ready.app / part).write_text("")
    page = state.page(ready.seen(), {"SUDARSHAN_BRACKET": "sandbox"})
    assert [one["id"] for one in page["fixed"]] == list(catalogue.FIXED)
    assert {one["id"]: one["state"] for one in page["fixed"]}["bracket"] == "Sandbox only"


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("", "On"), ("SUDARSHAN_ORDER_ALERTS='off'\n", "Off"), ("SUDARSHAN_ORDER_ALERTS=\n", "On"),
        ("# SUDARSHAN_ORDER_ALERTS=off\n", "On"), ("SUDARSHAN_ORDER_ALERTS=on\n", "On"),
        ("SUDARSHAN_ORDER_ALERTS=No\n", "Off"),
    ],
)  # fmt: skip
def test_order_alerts_are_on_unless_their_file_says_off(ready, text, says):
    (ready.etc / "alerts.env").write_text(text)
    page = state.page(ready.seen(), {})
    assert {one["id"]: one["state"] for one in page["fixed"]}["order_alerts"] == says


# ---- a change, seen from the page -------------------------------------------------------------------


def test_the_steps_of_a_change(ready):
    assert state.change_now(ready.seen()) is None
    ident = ask.leave(ready.seen(), "tax", "on")
    now = state.page(ready.seen(), {})["change"]
    assert (now["id"], now["switch"], now["to"], now["step"]) == (ident, "tax", "on", "waiting")
    steps = []
    ready.at_restart = lambda unit: steps.append(state.page(ready.seen(), {})["change"])
    ready.host.run()
    assert [(one["id"], one["step"], one["text"]) for one in steps] == [
        (ident, "restarting", "Restarting the portfolio service and the journal.")
    ] * 2
    page = state.page(ready.seen(), {})
    assert page["change"] is None
    assert page["last"][0] == {
        "id": ident, "switch": "tax", "to": "on", "ok": True,
        "text": "Tax view and actual charges: now on.", "at": int(ready.now),
    }  # fmt: skip


def test_a_note_nobody_took_is_said_and_the_next_one_replaces_it(ready):
    first = ask.leave(ready.seen(), "tax", "on")
    ready.now += state.NOT_TAKEN_S + 1
    now = state.page(ready.seen(), {})["change"]
    assert (now["id"], now["step"]) == (first, "not_taken")
    assert now["text"].startswith("The server did not pick this up. Nothing was changed.")
    second = ask.leave(ready.seen(), "goals", "on")
    ready.host.run()
    assert [one["id"] for one in ready.answers()] == [second]


def test_a_change_that_was_cut_off_does_not_hold_the_page_for_ever(ready):
    (ready.state / "now.json").write_text(
        json.dumps({"id": "ab" * 16, "switch": "tax", "to": "on", "step": "checking",
                    "at": ready.now})
    )  # fmt: skip
    assert ask.leave(ready.seen(), "goals", "on") is None
    ready.now += state.LONGEST_S + 1
    assert state.change_now(ready.seen()) is None
    assert ask.leave(ready.seen(), "goals", "on")


def test_the_page_lists_the_last_answers_it_has_words_for(ready):
    said = {"id": "a", "switch": "tax", "to": "on", "outcome": "done", "why": "", "at": 1}
    odd = [{**said, "switch": "<b>"}, {**said, "to": "rm"}, {**said, "at": "x"}, 7, None,
           {**said, "id": 3}]  # fmt: skip
    many = [{**said, "id": f"n{n}"} for n in range(30)]
    (ready.state / "results.json").write_text(json.dumps({"results": [*odd, *many]}))
    last = state.page(ready.seen(), {})["last"]
    assert [one["id"] for one in last] == [f"n{n}" for n in range(state.SHOWN)]


# ---- the note ----------------------------------------------------------------------------------------


def test_the_note_is_what_root_reads_and_nobody_else_can(ready):
    import shutil

    shutil.rmtree(ready.asks)
    ident = ask.leave(ready.seen(), "journal", "off")
    path = ready.asks / helper.REQUEST_NAME
    assert helper.read_request(path.read_bytes()) == helper.Asked(
        "", ident, "journal", "off", int(ready.now)
    )
    assert (path.stat().st_mode & 0o777, path.stat().st_nlink) == (0o600, 1)
    assert ready.asks.stat().st_mode & 0o777 == 0o700
    assert [one.name for one in ready.asks.iterdir()] == [helper.REQUEST_NAME]


def test_only_a_switch_of_the_list_can_be_asked_for(ready):
    for switch, to in (("risk_guard", "on"), ("tax", "sandbox"), ("../x", "on"), ("tax", "")):
        with pytest.raises(ValueError):
            ask.leave(ready.seen(), switch, to)
    assert list(ready.asks.iterdir()) == []


def test_two_at_once_leave_one_note(ready):
    start, got = threading.Barrier(8), []

    def one():
        start.wait()
        got.append(ask.leave(ready.seen(), "tax", "on"))

    threads = [threading.Thread(target=one) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    (ident,) = [one for one in got if one]
    assert helper.read_request((ready.asks / helper.REQUEST_NAME).read_bytes()).ident == ident


def test_a_link_where_the_folder_should_be_is_not_written_through(ready):
    elsewhere = ready.root / "elsewhere"
    elsewhere.mkdir()
    ready.asks.rmdir()
    ready.asks.symlink_to(elsewhere)
    with pytest.raises(OSError):
        ask.leave(ready.seen(), "tax", "on")
    assert list(elsewhere.iterdir()) == []


def test_a_note_that_cannot_be_written_leaves_nothing(ready, monkeypatch):
    def full(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(ask.os, "replace", full)
    with pytest.raises(OSError):
        ask.leave(ready.seen(), "tax", "on")
    assert list(ready.asks.iterdir()) == []
