"""The alerts' tools and the short id (M17.3; A3, AL4): "explain this alert" from the
Telegram line itself. The end-to-end case is the real runtime, desk and lane with a fake feed and
a fake /notify on 127.0.0.1; the rest answers as the desk does."""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

import pytest

from sudarshan.alerts import loopback
from sudarshan.assistant import alerts, ring, scrub, shortid
from sudarshan.assistant.answer import NotNow
from sudarshan.assistant.tests.ring_fakes import FakeRing

TODAY = date(2026, 10, 21)
AT = 1_792_557_602_000  # 21 Oct 2026, 10:10:02 IST


@pytest.fixture(autouse=True)
def _here(monkeypatch):
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(()))
    monkeypatch.setattr(alerts, "today", lambda: TODAY)
    monkeypatch.setattr(ring, "_holder", lambda service, url: loopback.holder(url))


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    """OpenAlgo's .env as the alerts service finds it, and no memory of another one."""
    path = tmp_path / "openalgo.env"
    monkeypatch.setenv("SUDARSHAN_OPENALGO_ENV_FILE", str(path))
    monkeypatch.setattr(shortid, "_looked", (float("-inf"), None, None, False))
    return path


# -- the short id ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "on"),
    [
        ("MCP_HTTP_ENABLED = 'True'\n", True),
        ("export MCP_HTTP_ENABLED=true  # the assistant\n", True),
        ("MCP_HTTP_ENABLED = 'False'\n", False),
        ("#MCP_HTTP_ENABLED = 'True'\n", False),
        ("OTHER = 'True'\n", False),
        (None, False),  # no such file
    ],
)
def test_a_line_carries_its_id_only_while_the_assistant_is_on(env_file, text, on):
    if text is not None:
        env_file.write_text(text, encoding="utf-8")
    line = "Alert: NIFTY crossed above 25,900.00: now 25,903.15 (index)"
    assert shortid.tagged(line, 482) == (f"{line} · #482" if on else line)
    assert shortid.tagged(line, -3) == line  # a line with no place in History


def test_switching_it_on_is_seen_without_a_restart_and_the_file_is_not_read_for_every_line(
    env_file, monkeypatch
):
    env_file.write_text("MCP_HTTP_ENABLED = 'False'\n", encoding="utf-8")
    clock = [100.0]
    monkeypatch.setattr(shortid.time, "monotonic", lambda: clock[0])
    assert shortid.assistant_on() is False
    env_file.write_text("MCP_HTTP_ENABLED = 'True'  \n", encoding="utf-8")
    clock[0] += shortid.LOOK_EVERY_S - 1
    assert shortid.assistant_on() is False
    clock[0] += 2
    assert shortid.assistant_on() is True
    reads = []
    monkeypatch.setattr(shortid, "_switch", lambda path: reads.append(path) or True)
    clock[0] += shortid.LOOK_EVERY_S + 1
    assert shortid.assistant_on() is True and reads == []  # unchanged: not read again


@pytest.mark.parametrize(
    ("text", "ids"),
    [
        ("Alert: SBIN crossed above ₹100.00 (NSE) · #482", [482]),
        ("#482", [482]),
        ("explain #482 and #483, then #482", [482, 483]),
        ("&#2360; a#12 /x#7 #12ab", []),
        ("", []),
    ],
)
def test_the_ids_in_what_the_owner_sent(text, ids):
    assert shortid.ids_in(text) == ids


# -- the tools, on the desk's shapes ---------------------------------------------------------------


def event(number, **over):
    return {"id": number, "alert_id": 7, "at": AT, "trade_time": AT - 1000, "symbol": "SBIN",
            "exchange": "NSE", "kind": "price", "title": "SBIN crossed above ₹100.00",
            "detail": "now ₹100.05", "note": "book half", "value": "₹100.05", "level": "₹100.00",
            "line": "Alert: SBIN crossed above ₹100.00: now ₹100.05 (NSE) · Note: book half",
            "found_later": None, "opening": False, "test": False, "deliveries": {}, **over}  # fmt: skip


def card(number=7, **over):
    return {"id": number, "symbol": "SBIN", "exchange": "NSE", "status": "active", "group_id": None,
            "status_reason": "", "note": "book half", "check": None, "fired_today": 1,
            "words": {"condition": "Crosses above ₹100.00", "meta": "Once a day", "checks_at": None},
            **over}  # fmt: skip


@pytest.fixture
def desk(monkeypatch):
    fake = FakeRing()
    fake.point(monkeypatch, "alerts")
    fake.answers["alerts", "state"] = {
        "enabled": True, "engine": {"code": "ok", "line": "Watching · Real-time"},
        "alerts": [
            card(), card(8, symbol="NIFTY", exchange="NSE_INDEX", status="paused", fired_today=0),
            card(9, group_id=3, fired_today=2), card(10, group_id=3, fired_today=1),
        ],
        "groups": [{"id": 3, "name": "Swing", "status": "active", "members": 2, "note": "",
                    "words": {"title": "Swing list · Up 2% on the day", "meta": "Once a day"}}],
    }  # fmt: skip
    history = [event(n, at=AT + n * 60_000) for n in range(480, 485)]

    def events(args):
        rows = sorted((e for e in history if args.get("alert") in (None, e["alert_id"])
                       and (args.get("before") is None or e["id"] < args["before"])),
                      key=lambda e: -e["id"])  # fmt: skip
        limit = args.get("limit", 50)
        return {"events": rows[:limit], "more": len(rows) > limit}

    fake.answers["alerts", "events"] = events
    fake.history = history
    yield fake
    fake.close()


def said(tool, **args):
    return json.loads(tool(**args))


def test_what_is_set_with_a_list_alert_as_one_line(desk):
    got = said(alerts.alert_list)
    assert got["figures"] == {"are they being checked": "Watching · Real-time", "active": "3",
                              "paused": "1"}  # fmt: skip
    group, one = got["rows"]
    assert group == {"what": "Swing list · Up 2% on the day", "how often": "Once a day",
                     "follows": "2 symbols", "is": "Active", "fired today": "3 times"}  # fmt: skip
    assert one["what"] == "SBIN" and one["tells when"] == "Crosses above ₹100.00"
    assert one["fired today"] == "1 time" and one["his note"] == "book half"
    assert [r["what"] for r in said(alerts.alert_list, status="all", find="nifty")["rows"]] == [
        "NIFTY"
    ]
    assert said(alerts.alert_list, find="gold")["about"].endswith("There are none.")


def test_what_fired_newest_first_with_its_short_id(desk):
    got = said(alerts.alert_history)
    assert got["about"] == "Market alerts that fired, Wed 21 Oct 2026."
    assert [r["alert"] for r in got["rows"]] == ["#484", "#483", "#482", "#481", "#480"]
    assert got["rows"][0]["what happened"] == "SBIN crossed above ₹100.00: now ₹100.05"
    assert said(alerts.alert_history, period="yesterday")["rows"] == []
    assert said(alerts.alert_history, find="gold")["rows"] == []


@pytest.mark.parametrize(
    "asked",
    ["#482", "482", " #482 ", "why this? Alert: SBIN crossed above ₹100.00: now ₹100.05 · #482"],
)
def test_one_alert_by_its_number(desk, asked):
    got = said(alerts.alert_get, alert=asked)
    assert got["about"] == (
        "Alert #482, as SUDARSHAN sent it. Below: when the same alert fired before."
    )
    figures = got["figures"]
    assert figures["what happened"] == "SBIN crossed above ₹100.00: now ₹100.05"
    assert figures["the level it was set at"] == "₹100.00"
    assert figures["it is set to tell when"] == "Crosses above ₹100.00"
    assert figures["the alert is"] == "Active" and figures["his note"] == "book half"
    assert figures["at"].endswith(" IST")
    assert [r["alert"] for r in got["rows"]] == ["#481", "#480"]
    assert "get_quote" in got["notes"][-1] and "symbol SBIN, exchange NSE" in got["notes"][-1]


def test_one_alert_by_its_line_pasted_from_telegram(desk):
    desk.history[2] |= {"title": "SBIN crossed below ₹98.00", "detail": "now ₹97.95",
                        "line": "Alert: SBIN crossed below ₹98.00: now ₹97.95 (NSE)"}  # fmt: skip
    message = "सुदर्शन / SUDARSHAN\nAlert: SBIN crossed below ₹98.00: now ₹97.95 (NSE)\n10:12:02 IST"
    assert said(alerts.alert_get, alert=message)["about"].startswith("Alert #482")
    # the words of a digest, without "Alert:"
    words = "SBIN  crossed below ₹98.00: now ₹97.95 (NSE)"
    assert said(alerts.alert_get, alert=words)["about"].startswith("Alert #482")


@pytest.mark.parametrize(
    ("asked", "words"),
    [
        ("#999", "There is no alert #999 in the history. The history keeps about 100 days."),
        ("#481 and #482", "That message holds 2 alerts: #481, #482. Ask for one of them."),
        ("SBIN", "Give the short number at the end of the alert's line, such as #482, or paste "
         "the whole line. alert_history lists the numbers."),
    ],
)  # fmt: skip
def test_an_alert_it_cannot_find_says_what_to_send(desk, asked, words):
    assert said(alerts.alert_get, alert=asked)["words"] == words


def test_marks_that_change_how_an_alert_is_read(desk):
    desk.history[2] |= {"found_later": [1, 2], "opening": True}
    notes = said(alerts.alert_get, alert="#482")["notes"]
    assert any("after a pause in the checking" in note for note in notes)
    assert any("fired at the open" in note for note in notes)
    desk.history[2] |= {"alert_id": 0, "test": True, "found_later": None, "opening": False}
    got = said(alerts.alert_get, alert="#482")
    assert got["notes"] == ["This was a test the owner sent himself: nothing moved."]
    assert "rows" not in got


def test_an_alert_deleted_since_and_one_from_the_screener(desk):
    desk.history[2]["alert_id"] = 55
    assert said(alerts.alert_get, alert="#482")["figures"]["the alert is"] == "deleted since"
    desk.history[2] |= {"alert_id": 0, "kind": "screener", "title": "Screener: Breakouts",
                        "detail": "2 came in: ACME, BETA", "note": "3 match now"}  # fmt: skip
    got = said(alerts.alert_get, alert="#482")
    assert got["figures"]["what happened"] == "2 came in: ACME, BETA"
    assert got["notes"] == ["screener_results has what the screen matches now and why."]


def test_max_pain_is_explained_in_its_own_words(desk):
    """The second figure of its firing is the strike it moved from, no level of the owner's, and its
    card's line is what the service last read, with its time."""
    now = "Max pain 26,100 at 10:42, strikes 25,500 to 26,500, expiry 29 Dec"
    desk.answers["alerts", "state"]["alerts"] += [
        card(12, symbol="NIFTY", exchange="NSE_INDEX", kind="max_pain", note="", words={
            "condition": "Max pain of the 21 strikes nearest the money moves to another strike and "
            "stays there for 3 minutes", "meta": "Every time", "checks_at": now})]  # fmt: skip
    desk.history[2] |= {"alert_id": 12, "symbol": "NIFTY", "exchange": "NSE_INDEX",
                        "kind": "max_pain", "title": "NIFTY max pain moved from 26,000 to 26,100",
                        "value": "26,100", "level": "26,000"}  # fmt: skip
    got = said(alerts.alert_get, alert="#482")
    figures = got["figures"]
    assert figures["the strike max pain is at now"] == "26,100"
    assert figures["the strike it was at before"] == "26,000"
    assert figures["max pain when last read"] == now
    assert not {"what it stands at", "the level it was set at", "its level"} & figures.keys()
    assert any("21 strikes nearest the money" in note for note in got["notes"])
    [row] = said(alerts.alert_list, find="max pain")["rows"]
    assert row["max pain when last read"] == now and "its level" not in row


@pytest.mark.parametrize("kind", ["position", "pcr", "vix_rank"])
def test_the_other_new_kinds_say_what_their_figure_is(desk, kind):
    desk.history[2] |= {"kind": kind, "value": "1.21", "level": "1.20"}
    got = said(alerts.alert_get, alert="#482")
    assert alerts.MEANS[kind] in got["notes"]
    assert got["figures"]["the level it was set at"] == "1.20"


def test_alerts_switched_off_say_so(desk):
    desk.answers["alerts", "state"] = {"enabled": True, "engine": {
        "code": "off", "line": "Stopped unexpectedly. The service starts them again."}}  # fmt: skip
    assert said(alerts.alert_list)["words"] == (
        "Market alerts are off: stopped unexpectedly. The service starts them again."
    )


# -- the real alert service, from the tick to the answer ----------------------------------------------


def test_from_a_tick_to_telegram_to_an_answer(tmp_path, env_file, monkeypatch):
    """The real runtime decides, records and sends; the line in Telegram ends with the number, and
    that number, asked of the real desk over its sealed door, gives the alert back."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "alerts" / "tests"))
    from alerts_fakes import FakeOpenAlgo, ist, wait_until
    from market_fakes import FakeFeed
    from test_market_desk import closed, opened
    from test_market_runtime import Clock, create, trade

    from sudarshan.alerts.config import Settings
    from sudarshan.alerts.market import api
    from sudarshan.vault import ALERTS_API_INFO, fernet_for

    env_file.write_text("MCP_HTTP_ENABLED = 'True'\n", encoding="utf-8")
    monkeypatch.setattr(alerts, "now_ms", lambda: AT)

    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = Settings.from_env({
                "SUDARSHAN_ALERTS_STATE_DIR": str(tmp_path / "state"),
                "SUDARSHAN_NSE_HOLIDAYS_FILE": str(tmp_path / "none.txt"),
                "SUDARSHAN_NSE_EXTRA_DAYS_FILE": str(tmp_path / "none2.txt"),
                "SUDARSHAN_OPENALGO_URL": notify.url, "SUDARSHAN_ORDER_ALERTS": "off"})  # fmt: skip
            create(settings, clock(), note="book half")
            office, rt, task = await opened(settings, feed, clock)
            server = api.MarketApi(office, fernet_for(scrub.os.environ["API_KEY_PEPPER"],
                                                      ALERTS_API_INFO))  # fmt: skip
            await server.start(0)
            port = server.server.sockets[0].getsockname()[1]
            monkeypatch.setenv("SUDARSHAN_ALERTS_API_URL", f"http://127.0.0.1:{port}")
            try:
                await trade(feed, clock, 99.95)
                await wait_until(lambda: rt.stats["judged"] == 1)
                await trade(feed, clock, 100.05, ltq=2)
                await wait_until(lambda: len(notify.bodies) == 1)
                message = notify.bodies[0]["message"]
                number = re.search(r"· (#\d+)$", message.splitlines()[1])[1]
                by_id = await asyncio.to_thread(said, alerts.alert_get, alert=number)
                pasted = await asyncio.to_thread(said, alerts.alert_get, alert=message)
                listed = await asyncio.to_thread(said, alerts.alert_list, status="all")
            finally:
                await server.close()
                await closed(rt, task)
            return by_id, pasted, listed

    by_id, pasted, listed = asyncio.run(scenario())
    assert by_id == pasted
    assert by_id["figures"]["what happened"] == "SBIN crossed above ₹100.00: now ₹100.05"
    assert by_id["figures"]["it is set to tell when"] == "Crosses above ₹100.00"
    assert by_id["figures"]["his note"] == "book half"
    assert listed["rows"][0]["what"] == "SBIN"


def test_with_the_assistant_off_a_message_is_as_it_always_was(env_file):
    from datetime import UTC, datetime

    from sudarshan.alerts.market import lane, words

    at = datetime.fromtimestamp(AT / 1000, UTC)
    line = lane.Line(482, "Alert: SBIN crossed above ₹100.00: now ₹100.05 (NSE)", at)
    assert lane._compose([line], 0) == words.message([line.text], at, at, 0)


def test_the_short_id_needs_nothing_of_the_web_app():
    """The alerts service imports it: no Flask, no database, and a read of the switch is quick."""
    source = Path(shortid.__file__).read_text(encoding="utf-8")
    assert "import flask" not in source and "from utils" not in source
    started = time.perf_counter()
    for _ in range(1_000):
        shortid.assistant_on()
    assert time.perf_counter() - started < 1.0


def test_a_question_the_history_cannot_answer_ends(desk):
    """Pasted words that are nobody's: the search stops after its pages."""
    many = [event(n) for n in range(2_000, 0, -1)]
    desk.answers["alerts", "events"] = lambda args: {
        "events": [e for e in many if args.get("before") is None or e["id"] < args["before"]][:100],
        "more": True,
    }
    with pytest.raises(NotNow):
        alerts._by_words("Alert: nothing of the sort ever fired here")
    assert len(desk.asked("alerts")) == alerts.PAGES
