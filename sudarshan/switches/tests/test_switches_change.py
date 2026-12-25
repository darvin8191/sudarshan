"""D25: one change, from the note to its answer, on a pretend server: written, restarted, checked;
put back when a service does not come up; finished after a power cut; never two at once."""

from __future__ import annotations

import fcntl
import json
import os
import pwd
import stat
import tempfile
import threading
from pathlib import Path

import pytest
from switches_server import EVENING, MARKET, PowerCut, Server

from sudarshan.ops.events import parse_line
from sudarshan.switches.root import helper

KEYS = {name: entry.key for name, entry in helper.SWITCHES.items()}


def outcome(answer: dict) -> tuple[str, str]:
    return answer["outcome"], answer["why"]


# ---- a change that works ------------------------------------------------------------------------


@pytest.mark.parametrize("switch", helper.SWITCHES)
def test_every_switch_goes_on_and_off_and_restarts_only_its_own_services(server, switch):
    entry = helper.SWITCHES[switch]
    start = "off" if switch != "portfolio" else "on"
    for to in ("on", "off") if start == "off" else ("off", "on"):
        server.log.clear()
        assert outcome(server.ask_for(switch, to, ident=("1" if to == "on" else "2") * 32)) == (
            "done",
            "",
        )
        assert server.log == list(entry.units)
        for name in entry.files:
            assert f"{entry.key}='{to}'\n" in server.text(name)
        assert server.host.current(switch) == to
    assert [event["kind"] for event in server.told()] == ["switch_done", "switch_done"]


def test_a_change_leaves_every_other_line_and_the_files_owner_and_mode(server):
    env = server.app / ".env"
    before = env.stat()
    assert outcome(server.ask_for("watchlists", "on")) == ("done", "")
    after = env.stat()
    assert env.read_text() == (
        "API_KEY_PEPPER = 'a-secret'\nSUDARSHAN_PORTFOLIO='on'\nSUDARSHAN_WATCHLISTS_V2='on'\n"
    )
    assert (after.st_uid, after.st_gid, stat.S_IMODE(after.st_mode)) == (
        before.st_uid, before.st_gid, 0o600,
    )  # fmt: skip
    assert after.st_ino != before.st_ino  # a new file renamed over it: a reader never sees half
    assert sorted(p.name for p in server.app.iterdir()) == [".env", "db"]  # nothing left beside it
    assert (server.state / "before" / "app.env").read_text().startswith("API_KEY_PEPPER")
    assert stat.S_IMODE((server.state / "before").stat().st_mode) == 0o700
    assert stat.S_IMODE((server.state / "before" / "app.env").stat().st_mode) == 0o600


@pytest.mark.parametrize(
    ("was", "becomes"), [(0o600, 0o600), (0o640, 0o640), (0o400, 0o400), (0o644, 0o640), (0o660, 0o640)]
)  # fmt: skip
def test_a_settings_file_the_owner_closed_further_stays_closed(server, was, becomes):
    path = server.etc / "alerts.env"
    path.chmod(was)
    assert outcome(server.ask_for("market_alerts", "on")) == ("done", "")
    assert stat.S_IMODE(path.stat().st_mode) == becomes
    server.broken.add("alerts")  # and when a change is put back
    assert server.ask_for("sandbox_alerts", "on", ident="cd" * 16)["outcome"] != "done"
    assert stat.S_IMODE(path.stat().st_mode) == becomes


@pytest.mark.skipif(os.geteuid() != 0, reason="needs root to give a file to another group")
def test_the_group_a_settings_file_has_is_kept(server):
    path = server.etc / "alerts.env"
    os.chown(path, 0, 12345)
    server.ask_for("market_alerts", "on")
    assert (path.stat().st_uid, path.stat().st_gid) == (0, 12345)


def test_a_settings_file_of_roots_that_is_not_there_yet_is_made(server):
    assert not (server.etc / "feed.env").exists()
    assert outcome(server.ask_for("feed_rest", "on")) == ("done", "")
    assert (server.etc / "feed.env").read_text() == "SUDARSHAN_FEED_REST='on'\n"
    assert stat.S_IMODE((server.etc / "feed.env").stat().st_mode) == 0o640


def test_the_answer_names_the_switch_and_nothing_secret_is_readable(server):
    server.ask_for("market_alerts", "on")
    assert server.answers() == [
        {"id": "ab" * 16, "switch": "market_alerts", "to": "on", "outcome": "done", "why": "",
         "asked_at": int(EVENING), "at": server.answers()[0]["at"]}
    ]  # fmt: skip
    readable = {p.name for p in server.state.iterdir()
                if p.is_file() and p.stat().st_mode & stat.S_IRGRP}  # fmt: skip
    assert readable == {"results.json", "events.jsonl", "state.json"}
    for name in readable:
        assert "a-secret" not in (server.state / name).read_text()
        assert stat.S_IMODE((server.state / name).stat().st_mode) == 0o640
    assert not (server.state / helper.CUT_OFF).exists() and not (server.state / "now.json").exists()


def test_the_steps_are_said_while_it_runs(server):
    steps = []
    keep = server.host.keep

    def watch(name, document, mode=0o640):
        if name == "now.json":
            steps.append(document["step"])
        keep(name, document, mode)

    server.host.keep = watch
    server.ask_for("screener", "on")
    server.broken.add("alerts")
    server.ask_for("market_alerts", "on", ident="cd" * 16)
    assert steps == ["saving", "restarting", "checking",
                     "saving", "restarting", "checking", "putting_back"]  # fmt: skip


def test_the_list_the_installed_copy_knows_is_left_for_the_app(server):
    server.host.run()  # as at boot: no note
    state = json.loads((server.state / "state.json").read_text())
    assert state["switches"] == {name: ["off", "on"] for name in helper.SWITCHES}
    assert server.answers() == [] and server.log == []


def test_openalgos_own_unit_is_the_one_the_deploy_tool_restarts(server):
    asked = []
    control = server.host.control
    server.host.control = lambda *words: (
        asked.append(words) or control("restart", "openalgo.service")
        if words[0] == "restart"
        else control(*words[:-1], "openalgo.service")
    )
    (server.etc / "deploy.env").write_text("SERVICE='app-of-mine'\nREPO=x\n")
    assert outcome(server.ask_for("watchlists", "on")) == ("done", "")
    assert asked[0] == ("restart", "app-of-mine.service")


# ---- what only root may change --------------------------------------------------------------------


def _open_to_the_group(server):
    server.etc.chmod(0o770)


def _open_to_all(server):
    (server.root / "family_etc").chmod(0o757)
    server.closed_to_the_app.chmod(0o757)


def _a_link_for_the_folder(server):
    server.etc.rename(server.root / "elsewhere")
    server.etc.symlink_to(server.root / "elsewhere")


def _a_link_for_the_units_name(server):
    (server.root / "theirs").write_text("SERVICE=ssh\n")
    (server.etc / "deploy.env").unlink()
    (server.etc / "deploy.env").symlink_to(server.root / "theirs")


def _a_second_name_for_the_units_name(server):
    os.link(server.etc / "deploy.env", server.root / "theirs")


#: Each with whether the page sees it too: which unit is OpenAlgo's is for root alone to read.
UNGUARDED = {
    "the settings folder open to its group": (_open_to_the_group, True),
    "the family's open to everybody": (_open_to_all, True),
    "a link in the folder's place": (_a_link_for_the_folder, True),
    "a link that names the unit": (_a_link_for_the_units_name, False),
    "the file that names it with a second name": (_a_second_name_for_the_units_name, False),
}


@pytest.mark.parametrize("case", UNGUARDED)
def test_nothing_is_done_where_somebody_other_than_root_could_say_what(server, case):
    """The settings folder names the unit root restarts and the days it does not: it must be root's."""
    server.cut_off("market_alerts", "on", ident="ef" * 16)
    before = server.text("alerts")
    spoil, page_sees_it = UNGUARDED[case]
    spoil(server)
    for n, (switch, to) in enumerate(
        (("screener", "on"), ("watchlists", "on"), ("portfolio", "off"))
    ):
        assert outcome(server.ask_for(switch, to, ident=f"{n:032x}")) == ("refused", "folder")
        assert server.seen().guarded() is not page_sees_it
    assert server.log == [] and server.text("alerts") == before
    assert (server.state / helper.CUT_OFF).exists(), "nor is the change that was cut off finished"


@pytest.mark.skipif(os.geteuid() != 0, reason="needs root to give a folder away")
def test_a_settings_folder_that_is_not_roots_is_not_gone_by(server):
    os.chown(server.etc, 12345, -1)
    assert outcome(server.ask_for("screener", "on")) == ("refused", "folder")
    os.chown(server.etc, 0, -1)
    os.chown(server.etc / "deploy.env", 12345, -1)
    assert outcome(server.ask_for("screener", "on", ident="cd" * 16)) == ("refused", "folder")
    assert server.log == []


@pytest.mark.parametrize("name", ["nse_holidays.txt", "nse_extra_trading_days.txt"])
def test_a_day_file_that_is_a_link_is_not_read(tmp_path, name):
    """Whoever could point it elsewhere could make a trading day a holiday."""
    server = Server(tmp_path, now=MARKET)
    (server.root / "theirs").write_text("2026-12-28 # closed\n")
    (server.etc / name).symlink_to(server.root / "theirs")
    assert outcome(server.ask_for("screener", "on")) == ("refused", "file")
    assert server.log == []


# ---- put back -------------------------------------------------------------------------------------


@pytest.mark.parametrize("switch", helper.SWITCHES)
def test_a_service_that_does_not_come_up_gets_its_old_setting_back(tmp_path, switch):
    server, entry = Server(tmp_path), helper.SWITCHES[switch]
    if switch == "portfolio":
        (server.app / ".env").write_text("A=1\n")
        server._start("portfolio")
    before = {name: server.host.read_file(name) for name in entry.files}
    server.broken.add(entry.units[0])
    if entry.units[0] == "portfolio" and switch != "portfolio":
        server.broken.clear()  # it is on already: only the new switch breaks it
        start = server._start
        server._start = lambda unit: (start(unit), server.up.update(
            {unit: server.up[unit] and server.env[unit].get(entry.key) != "on"}))  # fmt: skip
    if switch in ("market_alerts", "sandbox_alerts", "family", "screener", "screener_record"):
        assert server.host.current(switch) == "off"
    assert outcome(server.ask_for(switch, "on")) == ("put_back", "down")
    assert {name: server.host.read_file(name) for name in entry.files} == before
    assert server.log == [*entry.units, *entry.units]  # on the new setting, then on the old one
    assert all(server.up[unit] for unit in entry.units)
    (event,) = server.told()
    assert (event["kind"], event["switch"], event["to"], event["why"]) == (
        "switch_put_back", switch, "on", "down",
    )  # fmt: skip
    assert not (server.state / helper.CUT_OFF).exists()


def test_a_service_that_has_failed_for_good_is_not_waited_for(server):
    """A setting it cannot use ends a service with status 2, and systemd leaves it: the owner is
    without it only until the old line is back, not for the minute a slow start may take."""
    server.broken.add("screener")
    server.gives_up.add("screener")
    began = server.now
    assert outcome(server.ask_for("screener", "on")) == ("put_back", "down")
    assert server.now - began < 10
    server.gives_up.clear()
    began = server.now
    assert outcome(server.ask_for("screener", "on", ident="cd" * 16)) == ("put_back", "down")
    assert helper.UNITS["screener"].wait_s <= server.now - began < 90


def test_a_service_that_comes_up_and_does_not_take_the_setting_gets_the_old_one_back(server):
    server.deaf.add("screener")
    assert outcome(server.ask_for("screener", "on")) == ("put_back", "unsaid")
    assert server.host.current("screener") == "off"


def test_a_service_that_answers_once_and_falls_over_is_not_up(server):
    real, times = server._ask, []

    def ask(url):
        times.append(url)
        if len(times) == 2 and "SUDARSHAN_MARKET_ALERTS='on'" in server.text("alerts"):
            server.up["alerts"] = False  # it fell over after its first answer
        return real(url)

    server.host.ask = ask
    assert outcome(server.ask_for("market_alerts", "on")) == ("put_back", "down")
    assert server.host.current("market_alerts") == "off"


def test_when_the_old_setting_does_not_bring_it_back_either_that_is_said(server):
    server.at_restart = lambda unit: server.dead.add(unit)
    assert outcome(server.ask_for("market_alerts", "on")) == ("failed", "down")
    assert "SUDARSHAN_MARKET_ALERTS='off'\n" in server.text("alerts")
    assert server.told()[0]["kind"] == "switch_failed"


def test_a_file_that_cannot_be_written_puts_the_first_one_back(server, monkeypatch):
    """The family view is written in two files: the second refused, the first is as it was."""
    write, before = server.host.write_file, server.text("family")

    def refuse(name, data):
        if name == "alerts" and b"SUDARSHAN_FAMILY='on'" in data:
            raise PermissionError("read-only")
        write(name, data)

    monkeypatch.setattr(server.host, "write_file", refuse)
    assert outcome(server.ask_for("family", "on")) == ("put_back", "file")
    assert server.text("family") == before
    assert "SUDARSHAN_FAMILY" not in server.text("alerts")


def test_the_alerts_service_that_ends_with_nothing_to_do_is_no_failure(server):
    """With order alerts switched off on the server, market alerts were all it did: it ends."""
    server.ask_for("market_alerts", "on")
    server.ends.add("alerts")
    assert outcome(server.ask_for("market_alerts", "off", ident="cd" * 16)) == ("done", "")
    assert server.host.current("market_alerts") == "off"


# ---- refused --------------------------------------------------------------------------------------


def test_a_refusal_changes_nothing_restarts_nothing_and_is_answered(server):
    before = server.text("alerts")
    server.ask_for("market_alerts", "on")
    server.log.clear()
    assert outcome(server.ask_for("market_alerts", "off")) == ("refused", "repeated")  # the same id
    assert outcome(server.ask_for("market_alerts", "on", ident="cd" * 16)) == ("same", "same")
    old = {"ident": "ef" * 16, "at": server.now - 91}
    assert outcome(server.ask_for("market_alerts", "off", **old)) == ("refused", "stale")
    assert server.log == [] and server.text("alerts") != before
    assert [event["kind"] for event in server.told()] == [
        "switch_done"
    ]  # a refusal is not a change


def test_market_hours_are_roots_to_judge(tmp_path):
    server = Server(tmp_path, now=MARKET)
    assert outcome(server.ask_for("market_alerts", "on")) == ("refused", "market")
    (server.etc / "alerts.env").write_text("SUDARSHAN_MARKET_ALERTS=on\n")
    (server.etc / "feed.env").write_text("SUDARSHAN_FEED_REST=on\n")
    off = {"ident": "cd" * 16}
    assert outcome(server.ask_for("market_alerts", "off", **off)) == ("done", "")
    off = {"ident": "ef" * 16}
    assert outcome(server.ask_for("feed_rest", "off", **off)) == ("refused", "market_restart")
    assert server.log == ["alerts"]
    (server.etc / "nse_holidays.txt").write_text("2026-12-28 # closed today\n")
    assert outcome(server.ask_for("feed_rest", "off", ident="ba" * 16)) == ("done", "")


@pytest.mark.parametrize(
    ("switch", "without", "why"),
    [
        ("portfolio", "etc/upstox_analytics_token", "token"),
        ("feed_rest", "etc/upstox_analytics_token", "token"),
        ("signals", "etc/signals.env", "letterbox"),
        ("family", "family_etc/provisioned", "family_set_up"),
        ("push", "units/sudarshan-push.service", "no_service"),
        ("push", "units/multi-user.target.wants/sudarshan-push.service", "no_service"),
        ("tax", "units/sudarshan-journal.service", "no_service"),
    ],
)
def test_what_is_missing_stops_it_before_anything_is_written(server, switch, without, why):
    if switch == "portfolio":
        (server.app / ".env").write_text("A=1\n")
    (server.root / without).unlink()
    assert outcome(server.ask_for(switch, "on")) == ("refused", why)
    assert server.log == []


def test_the_journal_waits_for_the_portfolio(server):
    (server.app / ".env").write_text("SUDARSHAN_PORTFOLIO=off\n")
    assert outcome(server.ask_for("journal", "on")) == ("refused", "portfolio")
    assert outcome(server.ask_for("portfolio", "on", ident="cd" * 16)) == ("done", "")
    assert outcome(server.ask_for("journal", "on", ident="ef" * 16)) == ("done", "")


def test_a_line_in_the_services_own_file_that_would_win_is_said(server):
    (server.etc / "journal.env").write_text("SUDARSHAN_JOURNAL=off\n")
    assert outcome(server.ask_for("journal", "on")) == ("refused", "override")
    (server.etc / "journal.env").write_text("SUDARSHAN_JOURNAL_LOG_LEVEL=INFO\n")
    assert outcome(server.ask_for("journal", "on", ident="cd" * 16)) == ("done", "")


def test_a_settings_file_that_is_not_plain_is_left_alone(server):
    env = server.app / ".env"
    text = env.read_text() + "SECRET='two\nlines'\n"
    env.write_text(text)
    assert outcome(server.ask_for("watchlists", "on")) == ("refused", "file")
    elsewhere = server.root / "elsewhere"
    elsewhere.write_text("A=1\n")
    env.unlink()
    env.symlink_to(elsewhere)
    assert outcome(server.ask_for("watchlists", "on", ident="cd" * 16)) == ("refused", "file")
    assert elsewhere.read_text() == "A=1\n" and env.is_symlink() and server.log == []


def test_twelve_changes_an_hour(server):
    for turn in range(helper.MAX_CHANGES):
        to = "on" if turn % 2 == 0 else "off"
        assert outcome(server.ask_for("screener", to, ident=f"{turn:032x}")) == ("done", "")
    assert outcome(server.ask_for("screener", "on", ident="f" * 32)) == ("refused", "too_many")
    server.now += 3700
    assert outcome(server.ask_for("screener", "on", ident="e" * 32)) == ("done", "")


def test_a_note_the_page_could_not_have_written_is_told_once_in_twelve_hours(server):
    env = server.app / ".env"
    before = env.read_bytes()
    for raw in (b"rm -rf /\n", server.note("market_alerts", "on")[:-1], server.note("automation", "on"),
                server.note("market_alerts", "live")):  # fmt: skip
        server.leave(raw)
        server.host.run()
        assert server.answers()[0]["outcome"] == "refused"
        assert not (server.asks / helper.REQUEST_NAME).exists()
    assert server.log == [] and env.read_bytes() == before
    (event,) = server.told()
    assert (event["kind"], event["switch"], event["to"]) == ("switch_odd", "", "")
    server.now += 12 * 3600
    server.leave(b"\n")
    server.host.run()
    assert [event["kind"] for event in server.told()] == ["switch_odd", "switch_odd"]


# ---- what may sit where the note should be ------------------------------------------------------


@pytest.mark.parametrize("plant", ["link", "folder", "full folder", "pipe", "second name", "huge"])
def test_whatever_sits_there_is_taken_away_and_never_followed(server, plant):
    """PathExists= starts the service for as long as something is there: nothing may stay."""
    spot, secret = server.asks / helper.REQUEST_NAME, server.root / "a-note"
    secret.write_bytes(server.note("market_alerts", "on"))
    if plant == "link":
        spot.symlink_to(secret)
    elif plant == "second name":
        os.link(secret, spot)
    elif plant == "pipe":
        os.mkfifo(spot)  # a reader that waits on it would wait for ever
    elif plant == "huge":
        spot.write_bytes(b" " * 50_000_000)
    else:
        spot.mkdir()
        if plant == "full folder":
            (spot / "x").write_text("x")
    server.host.run()
    assert not os.path.lexists(spot)
    assert outcome(server.answers()[0]) == ("refused", "unreadable") and server.log == []
    assert secret.read_bytes() == server.note("market_alerts", "on")


def test_a_note_that_cannot_be_taken_ends_the_run_quietly(server, monkeypatch, capsys):
    """The app can close its own folder to itself: root says so in one line and goes on."""
    server.leave(server.note("market_alerts", "on"))

    def closed(*args):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(helper.os, "rename", closed)
    assert server.host.run() is True
    assert (
        capsys.readouterr().out == "switches: the request could not be taken: Permission denied\n"
    )
    assert server.answers() == [] and server.log == []
    assert json.loads((server.state / "state.json").read_text())["at"] == int(server.now)


def test_a_note_taken_back_by_the_app_is_nothing_at_all(server):
    server.host.run()
    assert server.answers() == [] and server.told() == []


def test_a_note_left_half_taken_by_a_killed_run_is_cleared(server):
    (server.asks / ".taken-0123").write_bytes(server.note("market_alerts", "on"))
    server.host.run()
    assert list(server.asks.iterdir()) == [] and server.answers() == [] and server.log == []


# ---- one at a time ---------------------------------------------------------------------------------


def test_two_runs_at_once_make_one_change(server):
    """systemd starts one at a time; a second one started by hand finds the lock held."""
    inside, go = threading.Event(), threading.Event()

    def pause(unit):
        inside.set()
        assert go.wait(20)

    server.at_restart = pause
    server.leave(server.note("market_alerts", "on"))
    first = threading.Thread(target=server.host.run)
    first.start()
    assert inside.wait(20)
    server.leave(server.note("market_alerts", "off", ident="cd" * 16))  # while the first is at work
    server.host.run()  # the second run: it leaves at once
    assert server.log == ["alerts"] and (server.asks / helper.REQUEST_NAME).exists()
    server.at_restart = lambda unit: None
    go.set()
    first.join(20)
    server.host.run()  # systemd starts it again, because the second note is still there
    assert [(a["to"], a["outcome"]) for a in server.answers()] == [("off", "done"), ("on", "done")]
    assert server.host.current("market_alerts") == "off"


def test_an_install_or_the_backups_upload_is_never_interrupted(server):
    for kind in (fcntl.LOCK_EX, fcntl.LOCK_SH):  # the deploy tool holds it alone, the backup shared
        with server.lock.open() as held:
            fcntl.flock(held, kind)
            answer = server.ask_for("market_alerts", "on", ident=f"{kind:032x}")
        assert outcome(answer) == ("refused", "busy")
    assert server.log == []
    server.lock.unlink()  # a server without the deploy tool has nothing to wait for
    assert outcome(server.ask_for("market_alerts", "on")) == ("done", "")


def test_the_deploy_tool_is_kept_out_while_a_change_runs(server):
    held = []

    def look(unit):
        with server.lock.open() as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held.append(False)
            except OSError:
                held.append(True)

    server.at_restart = look
    server.ask_for("market_alerts", "on")
    assert held == [True]


# ---- cut off half way ------------------------------------------------------------------------------


@pytest.mark.parametrize("comes_up", [True, False])
@pytest.mark.parametrize("after_restart", [False, True])
def test_a_change_a_power_cut_stopped_is_finished_at_the_next_boot(server, after_restart, comes_up):
    before = server.text("alerts")
    server.cut_off("market_alerts", "on", after_restart=after_restart)
    assert (server.state / helper.CUT_OFF).exists() and "'on'" in server.text("alerts")
    assert stat.S_IMODE((server.state / helper.CUT_OFF).stat().st_mode) == 0o600
    if not comes_up:
        server.broken.add("alerts")
    server.boot()
    server.host.run()
    if comes_up:
        assert outcome(server.answers()[0]) == ("done", "cut_off") and server.log == []
        assert server.host.current("market_alerts") == "on"
    else:
        assert outcome(server.answers()[0]) == ("put_back", "cut_off")
        assert server.text("alerts") == before
    assert server.told()[-1]["why"] == "cut_off"
    assert not (server.state / helper.CUT_OFF).exists() and not (server.state / "now.json").exists()


@pytest.mark.parametrize("after_restart", [False, True])
@pytest.mark.parametrize("switch", helper.SWITCHES)
def test_a_change_that_was_killed_is_finished_five_seconds_later(server, switch, after_restart):
    """The server runs on: a service that had not been restarted yet still has the old setting, and
    most of them have no word for it. "Now on" is said only once each has started on it."""
    entry = helper.SWITCHES[switch]
    to = "off" if switch == "portfolio" else "on"
    server.cut_off(switch, to, after_restart=after_restart)
    server.host.run()
    assert outcome(server.answers()[0]) == ("done", "cut_off")
    assert server.log == ([] if after_restart else list(entry.units))
    for unit in entry.units:
        assert server.env[unit].get(entry.key) == to, unit
    assert [event["kind"] for event in server.told()] == ["switch_done"]


def test_a_change_that_is_killed_again_and_again_is_given_up_and_told(server):
    """systemd starts the program again after each kill: no service may be restarted without end."""
    server.cut_off("screener", "on")
    server.at_restart = lambda unit: (_ for _ in ()).throw(PowerCut())
    starts = 0
    while (server.state / helper.CUT_OFF).exists():
        starts += 1
        try:
            server.host.run()
        except PowerCut:
            assert starts <= helper.MAX_TRIES
    assert starts == helper.MAX_TRIES + 1 and len(server.log) == helper.MAX_TRIES
    assert outcome(server.answers()[0]) == ("failed", "cut_off")
    assert [event["kind"] for event in server.told()] == ["switch_failed"]


def test_a_try_that_cannot_be_counted_is_not_made(server, monkeypatch):
    """A full disk: nothing is restarted, and the next start tries again."""
    server.cut_off("screener", "on")
    keep = server.host.keep

    def full(name, *rest):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(server.host, "keep", full)
    for _ in range(5):
        with pytest.raises(OSError):
            server.host.run()
    assert server.log == []
    monkeypatch.setattr(server.host, "keep", keep)
    server.host.run()
    assert outcome(server.answers()[0]) == ("done", "cut_off")


# ---- cut off, and the market is open -----------------------------------------------------------------

HELD = [name for name, entry in helper.SWITCHES.items()
        if any(helper.UNITS[unit].held for unit in entry.units)]  # fmt: skip
#: The next trading day, 10:30: the review's own case.
MONDAY_1030 = MARKET + 24 * 3600 - 1800


def test_the_switches_that_wait_are_openalgos_and_the_feeds():
    assert set(HELD) == {"watchlists", "charts_sync", "feed_rest"}


@pytest.mark.parametrize("switch", HELD)
def test_what_trading_needs_is_not_restarted_to_finish_a_change(server, switch):
    """Any later start finishes what was cut off, whatever it was started for."""
    entry = helper.SWITCHES[switch]
    (server.etc / "alerts.env").write_text("SUDARSHAN_MARKET_ALERTS='on'\n")
    server._start("alerts")
    server.cut_off(switch, "on")
    written = {name: server.text(name) for name in entry.files}
    server.now = MONDAY_1030
    off = {"ident": "ef" * 16}
    assert outcome(server.ask_for("market_alerts", "off", **off)) == ("done", ""), (
        "that may be done"
    )
    assert server.log == ["alerts"]
    (done, waits) = server.answers()
    assert (waits["id"], waits["switch"], *outcome(waits)) == (
        "ab" * 16,
        switch,
        "waits",
        "cut_off",
    )
    assert {name: server.text(name) for name in entry.files} == written
    for turn in range(3):  # and it is told once, however often the program starts
        server.ask_for("market_alerts", "off", ident=f"{turn:032x}")
    assert server.log == ["alerts"]
    assert [event["kind"] for event in server.told()] == ["switch_waits", "switch_done"]
    server.now = MONDAY_1030 + 5 * 3600 + 16 * 60  # 15:46: the timer
    server.host.run()
    assert server.log == ["alerts", *entry.units]
    assert outcome(server.answers()[0]) == ("done", "cut_off")
    assert [one["outcome"] for one in server.answers() if one["switch"] == switch] == ["done"]
    assert [event["kind"] for event in server.told()][-1] == "switch_done"
    assert not list(server.state.glob("*ing.json")) and not (server.state / helper.CUT_OFF).exists()


def test_a_feed_that_did_not_take_the_setting_gets_the_old_one_back_after_the_close(server):
    server.deaf.add("feed")
    server.cut_off("feed_rest", "on", after_restart=True)
    server.now = MONDAY_1030
    server.host.run()
    assert server.log == [] and outcome(server.answers()[0]) == ("waits", "cut_off")
    assert "SUDARSHAN_FEED_REST='on'" in server.text("feed")
    server.now = MONDAY_1030 + 6 * 3600
    server.host.run()
    assert server.log == ["feed"] and outcome(server.answers()[0]) == ("put_back", "cut_off")
    assert server.host.current("feed_rest") == "off"


@pytest.mark.parametrize("switch", HELD)
def test_one_that_stands_is_said_to_at_once_in_market_hours_too(server, switch):
    """The server was off for a moment and started again: every service is on the new setting."""
    server.cut_off(switch, "on")
    server.now = MONDAY_1030
    server.boot()
    server.host.run()
    assert outcome(server.answers()[0]) == ("done", "cut_off") and server.log == []


def test_a_change_of_another_service_is_finished_in_market_hours(server):
    """An alerts service that was left half way is not left so until the close."""
    server.cut_off("market_alerts", "on")
    server.now = MONDAY_1030
    server.host.run()
    assert outcome(server.answers()[0]) == ("done", "cut_off") and server.log == ["alerts"]


def test_with_day_files_that_cannot_be_read_it_waits(server):
    server.cut_off("feed_rest", "on")
    (server.etc / "nse_holidays.txt").symlink_to(server.root / "nowhere")
    server.host.run()
    assert server.log == [] and outcome(server.answers()[0]) == ("waits", "cut_off")


def test_a_second_change_cut_off_while_one_waits_is_finished_and_the_first_still_waits(server):
    server.cut_off("feed_rest", "on")
    server.now = MONDAY_1030
    server.host.run()
    (server.etc / "alerts.env").write_text("SUDARSHAN_MARKET_ALERTS='on'\n")
    server.cut_off("market_alerts", "off", ident="cd" * 16)
    server.host.run()
    assert [(a["switch"], a["outcome"]) for a in server.answers()] == [
        ("market_alerts", "done"), ("feed_rest", "waits"),
    ]  # fmt: skip
    server.now += 6 * 3600
    server.host.run()
    assert [(a["switch"], a["outcome"]) for a in server.answers()] == [
        ("feed_rest", "done"), ("market_alerts", "done"),
    ]  # fmt: skip


def test_a_line_openalgo_saves_while_a_change_runs_is_not_lost(server, monkeypatch):
    """OpenAlgo writes its own .env too (a broker's key, a salt), under a lock of its own process
    that root cannot take: the change is made in the file as it is at that moment."""
    keep, env = server.host.keep, server.app / ".env"

    def meanwhile(name, *rest):
        keep(name, *rest)
        if name == helper.CUT_OFF and "BROKER_API_KEY" not in env.read_text():
            env.write_text(env.read_text() + "BROKER_API_KEY = 'a-new-one'\n")

    monkeypatch.setattr(server.host, "keep", meanwhile)
    assert outcome(server.ask_for("tax", "on")) == ("done", "")
    text = server.text("app")
    assert "BROKER_API_KEY = 'a-new-one'\n" in text and "SUDARSHAN_TAX='on'\n" in text


def test_a_copy_of_a_settings_file_a_killed_run_left_is_taken_away(server):
    """It is a whole copy of the file, OpenAlgo's with its secrets."""
    family = server.root / "family_etc"
    left = [server.app / ".env..env.0123.switches", server.app / "..env.0123.switches",
            server.etc / ".alerts.env.0123.switches", family / ".family.env.0123.switches"]  # fmt: skip
    others = [server.app / ".env.backup", server.etc / "alerts.env.0123.switches"]
    for path in [*left, *others]:
        path.write_text("A='b'\n")
    server.host.run()  # with no note at all: at every boot
    assert [path.name for path in left if path.exists()] == [".env..env.0123.switches"]
    assert all(path.exists() for path in others)


def test_a_change_cut_off_before_its_first_write_ends_as_it_was(server, monkeypatch):
    def cut(name, data):
        raise PowerCut

    with monkeypatch.context() as patch:
        patch.setattr(server.host, "write_file", cut)
        with pytest.raises(PowerCut):
            server.ask_for("screener", "on")
    server.host.run()
    assert outcome(server.answers()[0]) == ("put_back", "cut_off")
    assert server.host.current("screener") == "off"


def test_while_an_install_runs_a_cut_off_change_waits_and_nothing_new_starts(server):
    server.cut_off("market_alerts", "on")
    with server.lock.open() as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert outcome(server.ask_for("screener", "on", ident="cd" * 16)) == ("refused", "busy")
        assert server.host.run() is False, "systemd starts it again in a moment, not tomorrow"
    assert (server.state / helper.CUT_OFF).exists() and server.log == []
    assert server.host.run() is True
    assert outcome(server.ask_for("screener", "on", ident="ef" * 16)) == ("done", "")
    assert [a["why"] for a in server.answers()] == ["", "cut_off", "busy"]


@pytest.mark.parametrize("junk", ["{", "[]", '{"id": "x"}', '{"switch": "automation", "to": "on"}'])
def test_a_record_of_a_cut_off_change_that_cannot_be_read_never_stops_the_next(server, junk):
    (server.state / helper.CUT_OFF).write_text(junk)
    assert outcome(server.ask_for("market_alerts", "on")) == ("done", "")


# ---- what is kept -----------------------------------------------------------------------------------


def test_what_is_kept_stays_small(server):
    for turn in range(40):
        server.ask_for("screener", "off", ident=f"{turn:032x}")
    assert len(server.answers()) == helper.KEEP_RESULTS
    ids, _changes = server.host.ledger()
    assert len(ids) == 40 and helper.KEEP_SEEN == 200
    server.host.keep(
        "ledger.json", {"seen": [f"{n:032x}" for n in range(500)], "changes": []}, 0o600
    )
    server.ask_for("screener", "off", ident="f" * 32)
    assert len(server.host.ledger()[0]) == helper.KEEP_SEEN


@pytest.mark.parametrize("junk", ["", "{", "[1]", '{"seen": 5, "changes": "x"}', '{"results": 3}'])
def test_its_own_files_may_be_damaged_and_it_still_works(server, junk):
    for name in ("ledger.json", "results.json", "events.jsonl"):
        (server.state / name).write_text(junk)
    assert outcome(server.ask_for("market_alerts", "on")) == ("done", "")
    assert server.told()[-1]["kind"] == "switch_done"


def test_the_notices_are_lines_the_notice_desk_reads(server):
    server.ask_for("market_alerts", "on")
    server.broken.add("screener")
    server.ask_for("screener", "on", ident="cd" * 16)
    lines = (server.state / "events.jsonl").read_text().splitlines()
    events = [parse_line(line) for line in lines]
    assert [(e.kind, e.src, e.fact("switch"), e.fact("to"), e.fact("why")) for e in events] == [
        ("switch_done", "switches", "market_alerts", "on", ""),
        ("switch_put_back", "switches", "screener", "on", "down"),
    ]
    assert events[0].id == f"switch-{'ab' * 16}" and events[0].at >= EVENING


# ---- the app's account in the app's folder ---------------------------------------------------------


@pytest.fixture
def open_folder():
    """A folder another account can walk into (pytest's own are closed to everybody else)."""
    with tempfile.TemporaryDirectory(prefix="switches-") as name:
        os.chmod(name, 0o755)
        yield Path(name)


@pytest.mark.skipif(os.geteuid() != 0, reason="needs root to act as another account")
def test_root_touches_the_apps_folder_only_as_the_apps_account(open_folder):
    """Root asked to follow the app's own links writes nowhere the app could not write itself."""
    server, nobody = Server(open_folder), pwd.getpwnam("nobody")
    server.host.account = "nobody"
    for path in (server.app, server.app / ".env", server.app / "db", server.asks):
        os.chown(path, nobody.pw_uid, nobody.pw_gid)
    server.leave(server.note("watchlists", "on"))
    os.chown(server.asks / helper.REQUEST_NAME, nobody.pw_uid, nobody.pw_gid)
    seen = []
    rename, replace = os.rename, os.replace

    def spy(real):
        def call(source, target, **kw):
            seen.append((str(source), os.geteuid()))
            return real(source, target, **kw)

        return call

    os.rename, os.replace = spy(rename), spy(replace)
    try:
        server.host.run()
    finally:
        os.rename, os.replace = rename, replace
    assert outcome(server.answers()[0]) == ("done", "")
    inside = {uid for source, uid in seen if source.startswith(str(server.app))}
    outside = {uid for source, uid in seen if not source.startswith(str(server.app))}
    assert inside == {nobody.pw_uid} and outside == {0}
    assert (server.app / ".env").stat().st_uid == nobody.pw_uid
    assert os.geteuid() == 0 and os.getegid() == 0
    # The app's folder swapped for a link into root's: the account's own rights apply, not root's.
    (server.root / "app2").mkdir()
    os.rename(server.app, server.root / "was")
    (server.root / "app2" / ".env").write_text("A=1\n")
    os.symlink(server.root / "app2", server.app)
    (server.root / "app2" / "db" / "sudarshan-switches").mkdir(parents=True)
    os.chown(server.root / "app2" / "db" / "sudarshan-switches", nobody.pw_uid, nobody.pw_gid)
    server.leave(server.note("watchlists", "on", ident="cd" * 16))
    os.chown(server.asks / helper.REQUEST_NAME, nobody.pw_uid, nobody.pw_gid)
    server.host.run()
    assert outcome(server.answers()[0]) == ("refused", "file")  # root's own .env is not the app's
    assert (server.root / "app2" / ".env").read_text() == "A=1\n"


@pytest.mark.skipif(os.geteuid() != 0, reason="needs root to give a file to another account")
def test_a_note_another_account_wrote_is_refused(server):
    server.leave(server.note("market_alerts", "on"))
    os.chown(server.asks / helper.REQUEST_NAME, 12345, 12345)
    server.host.run()
    assert outcome(server.answers()[0]) == ("refused", "unreadable") and server.log == []


@pytest.mark.parametrize(
    ("ends", "status", "says"),
    [(True, 0, ""), (False, 1, ""), (OSError(28, "No space left on device"), 1,
     "switches: ended early: No space left on device\n")],
)  # fmt: skip
def test_what_is_left_to_finish_has_systemd_start_it_again(monkeypatch, capsys, ends, status, says):
    def run(self):
        if isinstance(ends, OSError):
            raise ends
        return ends

    monkeypatch.setattr(helper.sys, "argv", ["sudarshan-switches"])
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    monkeypatch.setattr(helper.Host, "run", run)
    assert (helper.main(), capsys.readouterr().out) == (status, says)


def test_the_program_takes_no_words(monkeypatch, capsys):
    monkeypatch.setattr(helper.sys, "argv", ["sudarshan-switches", "market_alerts", "on"])
    assert helper.main() == 2
    assert "takes no words" in capsys.readouterr().err
