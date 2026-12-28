"""The Market today bridge (D24): who may read, what is due, one read for every device, and every
state with its words. A fake HTTP client stands in for Upstox and fails the test when it is called
where it must not be. The app is a minimal one with the real blueprint, the limiter and OpenAlgo's
user table (the owner check reads it). Every key and token is synthetic.
"""

from __future__ import annotations

import logging
import threading
from datetime import date

import httpx
import pytest
import upstox_answers as up
from flask import Flask

import blueprints.sudarshan_market as bridge
from database import user_db
from limiter import limiter
from sudarshan.market import client, days, flows, index_shares, words
from sudarshan.tests.session_clock import login_stamp
from utils.thread_safe_cache import LockedTTLCache

FLOWS, INDEX = "/sudarshan/market/api/flows", "/sudarshan/market/api/index"
OWNER, VIEWER = "owner", "family-viewer"
PASSWORD = "Fake-Pass-123!"  # pragma: allowlist secret
TOKEN, TOKEN_2 = "tok-" + "A1b2" * 8, "tok-" + "Z9y8" * 8  # synthetic, test only
#: Christmas Day is a holiday; the Saturday and Sunday are a weekend.
SHUT = {date(2026, 12, 25), date(2026, 12, 26), date(2026, 12, 27)}
EVENING = up.at("2026-12-22", "18:00")


class Reply:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body


def back_from(answer: dict, newest: str, monthly: bool) -> dict:
    """The part of an answer that Upstox sends for a ``from``: that day (or its month) and what
    came before it, the newest 30 sessions or 12 months. Records of another shape stay as given."""
    end = 7 if monthly else 10

    def part(records):
        if not all("time_stamp" in record for record in records):
            return records
        days = {up.day_of(r): r for r in records if up.day_of(r)[:end] <= newest[:end]}
        return [days[day] for day in sorted(days, reverse=True)][: 12 if monthly else 30]

    return {**answer, "data": {kind: part(rows) for kind, rows in answer["data"].items()}}


class FakeUpstox:
    """Answers by path and interval, back from the day it is asked for as Upstox does; a call with
    no answer waiting is one the test fails on."""

    def __init__(self):
        self.calls, self.answers, self.violations, self.hold = [], {}, [], None
        #: The other way it could answer for a day it has nothing of yet: with nothing at all, and
        #: for a read of which no kind has a day, with this in its place.
        self.nothing_before_its_time = False
        self.all_empty = None
        self.fail_day = None

    def give(self, who, answer, monthly=False):
        self.answers[(who, "1M" if monthly else "1D")] = answer

    def get(self, url, **kw):
        who, params = url.rsplit("/", 1)[1], kw["params"]
        self.calls.append((who, params, kw))
        if self.hold:
            self.hold.wait(5)
        answer = self.answers.get((who, params["interval"]))
        if answer is None:
            self.violations.append(url)
            raise AssertionError("Upstox was called where it must not be")
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, Reply):
            return answer
        if params["from"] == self.fail_day:
            return Reply(500, {"status": "error"})
        part = back_from(answer, params["from"], params["interval"] == "1M")
        asked = params["data_type"].split(",")
        part["data"] = {kind: rows for kind, rows in part["data"].items() if kind in asked}
        if self.nothing_before_its_time:
            end = 7 if params["interval"] == "1M" else 10
            for kind, rows in part["data"].items():
                if not rows or up.day_of(rows[0])[:end] != params["from"][:end]:
                    part["data"][kind] = []
            if self.all_empty is not None and not any(part["data"].values()):
                return self.all_empty
        return Reply(200, part)

    def asked(self):
        return [(who, params["interval"]) for who, params, _ in self.calls]


def make_app(rate_limits=False) -> Flask:
    app = Flask("sudarshan-market-bridge-tests")
    app.secret_key = "test-only-secret-key-" + "3" * 32  # pragma: allowlist secret
    app.config.update(TESTING=True, RATELIMIT_ENABLED=rate_limits)
    limiter.init_app(app)
    if rate_limits:
        limiter.reset()
    app.register_blueprint(bridge.sudarshan_market_bp)

    @app.teardown_appcontext
    def remove_sessions(exception=None):
        user_db.db_session.remove()

    return app


def sign_in(web, username=OWNER, broker="upstox"):
    with web.session_transaction() as session:
        session.update(user=username, logged_in=True, broker=broker, login_time=login_stamp())
    return web


@pytest.fixture(scope="module")
def users():
    user_db.Base.metadata.create_all(user_db.engine)
    user_db.User.query.delete()
    user_db.db_session.commit()
    user_db.add_user(OWNER, "owner@example.invalid", PASSWORD, is_admin=True)
    user_db.add_user(VIEWER, "viewer@example.invalid", PASSWORD, is_admin=False)
    user_db.db_session.remove()


@pytest.fixture
def world(monkeypatch, users):
    """The evening of 22 Dec 2026, signed in, with both sides' days and months at Upstox."""
    import broker.upstox.api.rate_limiter as plugin_limiter
    import utils.session as user_session

    fake = FakeUpstox()
    fake.give("fii", up.fii_days())
    fake.give("dii", up.dii_days())
    fake.give("fii", up.months(300_000.0, 310_000.0, "2026-10", "2026-11", "2026-12"), monthly=True)
    fake.give("dii", up.months(3.2e12, 2.9e12, "2026-10", "2026-11", "2026-12"), monthly=True)
    state = {"now": EVENING, "clock": 1_000.0, "token": TOKEN}

    def end_of(day):  # the cash session's end: 15:30, none on a weekend or Christmas
        return None if day in SHUT or day.weekday() >= 5 else up.at(day.isoformat(), "15:30")

    due_day = days.due_day
    monkeypatch.setattr(user_session, "sign_in_revoked", lambda: False)
    monkeypatch.setattr(client, "get_httpx_client", lambda: fake)
    monkeypatch.setattr(plugin_limiter, "apply_rate_limit", lambda category: None)
    monkeypatch.setattr(flows, "owner_token", lambda user: state["token"])
    monkeypatch.setattr(flows, "now_ms", lambda: state["now"])
    monkeypatch.setattr(flows, "monotonic", lambda: state["clock"])
    monkeypatch.setattr(flows.days, "due_day", lambda now: due_day(now, end_of))
    monkeypatch.setattr(flows, "_held", LockedTTLCache(32, 1e9))
    monkeypatch.setattr(flows, "_asked", LockedTTLCache(64, 1e9))
    monkeypatch.setattr(flows, "_unread", LockedTTLCache(32, 1e9))
    monkeypatch.setattr(flows, "_shapes_logged", set())
    web = sign_in(make_app().test_client())

    def read(part="cash"):
        answer = web.get(f"{FLOWS}?part={part}")
        assert answer.status_code == 200 and answer.headers["Cache-Control"] == "no-store"
        return answer.get_json()["data"]

    def move_to(day, clock):  # another evening: more than any wait between two reads has passed
        state.update(now=up.at(day, clock), clock=state["clock"] + 86_400)

    yield type(
        "World", (), {"fake": fake, "state": state, "web": web, "read": staticmethod(read),
                      "move_to": staticmethod(move_to)},
    )  # fmt: skip
    assert fake.violations == [], "Upstox was called where it must not be"


# ------------------------------------------------------------------------------- who may read


@pytest.mark.parametrize("path", [f"{FLOWS}?part=cash", f"{INDEX}?name=NIFTY"])
def test_only_the_owner_reads_and_a_refusal_asks_upstox_nothing(world, path):
    nobody = make_app().test_client()
    viewer = sign_in(make_app().test_client(), username=VIEWER)
    for web, status, said in ((nobody, 401, words.SESSION), (viewer, 403, words.OWNER_ONLY)):
        answer = web.get(path)
        assert answer.status_code == status
        assert answer.get_json() == {"status": "error", "message": said}
    assert world.fake.calls == []


def test_nothing_is_written_and_a_wrong_name_is_refused(world):
    assert world.web.post(f"{FLOWS}?part=cash").status_code == 405
    for path in (FLOWS, f"{FLOWS}?part=all", INDEX, f"{INDEX}?name=NIFTY500"):
        assert world.web.get(path).get_json() == {"status": "error", "message": words.PICK_AGAIN}


def test_a_flood_of_reads_is_told_to_wait_in_words(world):
    web = sign_in(make_app(rate_limits=True).test_client())
    answers = [web.get(f"{INDEX}?name=NIFTY").status_code for _ in range(61)]
    assert answers.count(429) == 1 and answers[-1] == 429
    assert web.get(f"{INDEX}?name=NIFTY").get_json()["message"] == words.BUSY
    limiter.reset()


# ----------------------------------------------------------------------------- what is answered


def test_the_cash_part_the_last_day_the_sessions_and_the_month_so_far(world):
    data = world.read()
    assert (data["state"], data["words"], data["awaited"]) == ("ok", None, None)
    figures = data["figures"]
    assert figures["fii"] == {"day": "2026-12-22", "bought": 11542.58, "sold": 14076.89,
                              "net": -2534.31}  # fmt: skip
    assert figures["dii"] == {"day": "2026-12-22", "bought": 15436.64, "sold": 12105.20,
                              "net": 3331.44}  # fmt: skip
    assert [row["day"] for row in figures["days"]] == [row[0] for row in up.PUBLISHED]
    assert figures["days"][1] == {"day": "2026-12-21", "fii": -9429.67, "dii": 7654.64}
    assert figures["month"] == {"month": "2026-12", "fii": -1570.55, "dii": 10095.80,
                                "fii_sessions": 7, "dii_sessions": 7}  # fmt: skip


def test_futures_and_options_come_with_the_same_read_and_the_day_before(world):
    world.read("cash")
    data = world.read("fo")
    assert world.fake.asked() == [("fii", "1D"), ("dii", "1D")]
    first, options, _, stock_options = data["figures"]
    assert first == {
        "kind": "index_futures", "day": "2026-12-22",
        "now": [{"name": "all", "long": 30000, "short": 170000, "share": 15.0}],
        "before": {"day": "2026-12-21",
                   "sides": [{"name": "all", "long": 25000, "short": 175000, "share": 12.5}]},
    }  # fmt: skip
    assert [(s["name"], s["share"]) for s in options["now"]] == [("calls", 62.5), ("puts", 40.0)]
    assert stock_options["before"] is None  # one day came: nothing is made up for the day before


def test_the_months_before_this_one_and_never_a_part_of_this_one(world):
    data = world.read("months")
    assert data["figures"] == [
        {"month": "2026-11", "fii": -10000.0, "dii": 30000.0},
        {"month": "2026-10", "fii": -10000.0, "dii": 30000.0},
    ]


def test_what_upstox_is_asked(world):
    for part in flows.PARTS:
        world.read(part)
    assert world.fake.asked() == [("fii", "1D"), ("dii", "1D"), ("fii", "1M"), ("dii", "1M")]
    who, params, kw = world.fake.calls[0]
    assert params == {
        "data_type": "NSE_EQ|CASH,NSE_FO|INDEX_FUTURES,NSE_FO|INDEX_OPTIONS,"
                     "NSE_FO|STOCK_FUTURES,NSE_FO|STOCK_OPTIONS",
        "interval": "1D", "from": "2026-12-22",
    }  # fmt: skip
    assert kw["headers"]["Authorization"] == f"Bearer {TOKEN}" and kw["timeout"].connect == 1.0
    assert kw["extensions"] == {client.NO_READ_RETRY: True} and kw["follow_redirects"] is False
    assert world.fake.calls[1][1]["data_type"] == "NSE_EQ|CASH"
    assert world.fake.calls[2][1] == {"data_type": "NSE_EQ|CASH", "interval": "1M",
                                      "from": "2026-11-30"}  # fmt: skip


@pytest.mark.parametrize(
    "due, months",
    [("2026-12-31", "2026-11-30"), ("2026-12-01", "2026-11-30"), ("2027-01-04", "2026-12-31"),
     ("2027-03-01", "2027-02-28")],
)  # fmt: skip
def test_the_day_asked_for_is_the_newest_one_wanted(due, months):
    assert flows._newest("fii", date.fromisoformat(due)).isoformat() == due
    assert flows._newest("dii_months", date.fromisoformat(due)).isoformat() == months


def test_an_evening_whose_figures_are_not_out_shows_the_last_ones_after_a_restart(world):
    """How Upstox answers for a day it has nothing of yet is not known. Were it with nothing, the
    session before is asked for, once, and only while the server holds none (a restart)."""
    world.fake.nothing_before_its_time = True
    world.move_to("2026-12-23", "18:05")
    data = world.read("cash")
    assert (data["state"], data["awaited"]) == ("ok", "2026-12-23")
    assert data["figures"]["fii"]["day"] == data["figures"]["dii"]["day"] == "2026-12-22"
    asked = lambda: [params["from"] for _, params, _ in world.fake.calls]  # noqa: E731
    assert asked() == ["2026-12-23", "2026-12-22"] * 2
    assert [each["day"] for each in world.read("fo")["figures"]] == ["2026-12-22"] * 4
    world.move_to("2026-12-23", "18:30")  # held now: one question each, from the day that is due
    assert world.read("cash")["figures"]["fii"]["day"] == "2026-12-22"
    assert asked()[4:] == ["2026-12-23"] * 2

    # Futures and options can come later in the evening than the cash figures of the same read.
    world.fake.calls.clear()
    flows._held.clear()
    first = up.fii_days()
    first["data"][up.CASH].insert(0, up.cash("2026-12-23", 9_000.0, 8_000.0))
    world.fake.give("fii", first)
    world.move_to("2026-12-23", "18:45")
    assert world.read("cash")["figures"]["fii"]["day"] == "2026-12-23"
    assert [each["day"] for each in world.read("fo")["figures"]] == ["2026-12-22"] * 4
    again = world.fake.calls[1][1]
    assert again["from"] == "2026-12-22" and up.CASH not in again["data_type"]


@pytest.mark.parametrize("nothing", [
    Reply(200, {"status": "success", "data": {}}), Reply(200, {"status": "success", "data": None}),
    Reply(200, {"status": "success", "data": []}), Reply(404, {"status": "error"}),
    Reply(400, {"status": "error", "errors": [{"errorCode": "UDAPI100011"}]}),
])  # fmt: skip
def test_however_a_day_without_figures_is_answered_the_last_ones_show(world, nothing):
    world.fake.nothing_before_its_time, world.fake.all_empty = True, nothing
    world.move_to("2026-12-23", "18:05")
    for part in ("cash", "fo"):
        data = world.read(part)
        assert (data["state"], data["words"], data["awaited"]) == ("ok", None, "2026-12-23")
    assert world.read("cash")["figures"]["dii"]["day"] == "2026-12-22"
    assert [each["day"] for each in world.read("fo")["figures"]] == ["2026-12-22"] * 4
    assert len(world.fake.calls) == 4


def test_a_read_that_broke_is_not_asked_again_at_once_and_a_refused_day_only_once(world):
    world.fake.give("fii", Reply(500, {}))
    world.fake.give("dii", Reply(404, {}))
    assert world.read("cash")["words"] == words.FAILED
    assert [params["from"] for _, params, _ in world.fake.calls] == [
        "2026-12-22", "2026-12-22", "2026-12-21"]  # fmt: skip


def test_a_second_question_that_fails_is_said_only_where_figures_are_missing(world):
    world.fake.nothing_before_its_time = True
    first = up.fii_days()
    first["data"][up.CASH].insert(0, up.cash("2026-12-23", 9_000.0, 8_000.0))
    world.fake.give("fii", first)
    world.fake.give("dii", up.body(cash=[up.cash("2026-12-23", 9.0, 8.0)]))
    world.fake.fail_day = "2026-12-22"
    world.move_to("2026-12-23", "18:45")
    cash, contracts = world.read("cash"), world.read("fo")
    assert (cash["state"], cash["words"], cash["awaited"]) == ("ok", None, None)
    assert (contracts["state"], contracts["words"]) == ("unavailable", words.FAILED)
    assert contracts["figures"] is None and len(world.fake.calls) == 3
    world.fake.fail_day = None
    world.state["clock"] += flows.AGAIN_S["failed"] + 1
    assert [each["day"] for each in world.read("fo")["figures"]] == ["2026-12-22"] * 4


def test_the_first_evening_of_a_month_shows_the_months_before_it(world):
    world.fake.nothing_before_its_time = True
    world.move_to("2027-01-01", "18:05")  # December has ended, and its record is not there yet
    for who in ("fii", "dii"):
        world.fake.give(who, up.months(3e5, 2e5, "2026-10", "2026-11"), monthly=True)
    data = world.read("months")
    assert data["awaited"] == "2026-12"
    assert [row["month"] for row in data["figures"]] == ["2026-11", "2026-10"]


def test_every_day_that_is_due_comes_and_the_whole_month_so_far_with_it(world):
    """28 Dec 2026: the first day of the month was asked for, and Upstox answers back from the day
    it is asked for, so the page stood on 30 November all month and named one month, April."""
    weekdays = [d for n in range(70) if (d := date.fromordinal(date(2026, 12, 31).toordinal() - n))
                not in SHUT and d.weekday() < 5]  # fmt: skip
    whole = up.body(cash=[up.cash(d.isoformat(), 5_000.0, 4_000.0) for d in weekdays])
    for who in ("fii", "dii"):
        world.fake.give(who, whole)
        world.fake.give(who, up.months(3e5, 2e5, *(f"2026-{m:02}" for m in range(4, 13))), True)
    for day, sessions in (("2026-12-24", 18), ("2026-12-31", 22)):
        world.move_to(day, "18:30")
        data = world.read("cash")
        assert data["awaited"] is None and data["figures"]["fii"]["day"] == day
        assert len(data["figures"]["days"]) == 10
        month = data["figures"]["month"]
        assert (month["month"], month["fii"]) == ("2026-12", sessions * 1_000.0)
        assert month["dii_sessions"] == sessions
    data = world.read("months")
    assert [row["month"] for row in data["figures"]] == [f"2026-{m:02}" for m in range(11, 3, -1)]


# ------------------------------------------------------------------- when Upstox is asked again


def test_a_day_that_is_held_is_never_asked_for_again(world):
    world.read()
    for now in ("2026-12-22 23:59", "2026-12-23 09:20", "2026-12-23 17:59"):
        world.move_to(*now.split())
        assert world.read()["awaited"] is None
    assert len(world.fake.calls) == 2


def test_from_18_00_the_new_day_is_asked_for_at_most_once_in_15_minutes(world):
    world.read()
    world.move_to("2026-12-23", "18:00")
    data = world.read()  # nothing newer yet: the day before stays, and the page says what is due
    assert data["awaited"] == "2026-12-23" and data["figures"]["fii"]["day"] == "2026-12-22"
    assert data["state"] == "ok" and data["words"] is None
    assert len(world.fake.calls) == 4
    world.state["clock"] += 899
    world.read()
    assert len(world.fake.calls) == 4
    world.state["clock"] += 1
    world.fake.give("fii", up.body(cash=[up.cash("2026-12-23", 100.0, 50.0)]))
    data = world.read()
    assert len(world.fake.calls) == 6
    # FII's has come and DII's has not: each keeps its own day, and the session is still awaited
    assert data["figures"]["fii"]["day"] == "2026-12-23" and data["awaited"] == "2026-12-23"
    assert data["figures"]["dii"]["day"] == "2026-12-22"
    assert data["figures"]["days"][0] == {"day": "2026-12-23", "fii": 50.0, "dii": None}


def test_a_holiday_and_a_weekend_wait_for_nothing(world):
    world.move_to("2026-12-24", "20:00")
    world.fake.give("fii", up.body(cash=[up.cash("2026-12-24", 9.0, 8.0)]))
    world.fake.give("dii", up.body(cash=[up.cash("2026-12-24", 9.0, 8.0)]))
    world.read()
    assert world.fake.asked() == [("fii", "1D"), ("fii", "1D"), ("dii", "1D")]
    assert up.CASH not in world.fake.calls[1][1]["data_type"]  # once more for what had no day
    for day in ("2026-12-25", "2026-12-26", "2026-12-27"):
        world.move_to(day, "20:00")
        data = world.read()
        assert data["awaited"] is None and data["figures"]["fii"]["day"] == "2026-12-24"
    assert len(world.fake.calls) == 3


def test_a_new_month_reads_the_month_that_ended(world):
    world.read("months")
    world.move_to("2026-12-31", "20:00")
    assert [m["month"] for m in world.read("months")["figures"]] == ["2026-11", "2026-10"]
    assert len(world.fake.calls) == 2
    world.move_to("2027-01-01", "20:00")
    data = world.read("months")
    assert data["figures"][0]["month"] == "2026-12" and data["awaited"] is None
    assert len(world.fake.calls) == 4
    world.move_to("2027-02-01", "20:00")  # January's record is not there yet: said, not skipped
    data = world.read("months")
    assert data["awaited"] == "2027-01" and data["figures"][0]["month"] == "2026-12"


def test_two_phones_at_once_cost_one_read(world):
    world.fake.hold = threading.Event()
    got = []
    phones = [
        threading.Thread(target=lambda: got.append(flows.answer("cash", OWNER, "upstox")))
        for _ in range(4)
    ]
    for phone in phones:
        phone.start()
    world.fake.hold.set()
    for phone in phones:
        phone.join(10)
    assert world.fake.asked() == [("fii", "1D"), ("dii", "1D")]
    assert len(got) == 4 and all(each == got[0] and each["state"] == "ok" for each in got)


# ---------------------------------------------------------------- when Upstox gives nothing new

LIMITED = {"status": "error", "errors": [{"errorCode": "UDAPI10005"}]}


@pytest.mark.parametrize(
    "reply, state, said, calls",
    [
        (Reply(401), "signin", words.SIGNIN_TODAY, 1),
        (Reply(403, {}), "signin", words.SIGNIN_TODAY, 1),
        (Reply(429), "wait", words.WAIT, 1),
        (Reply(400, LIMITED), "wait", words.WAIT, 1),
        (Reply(500, {}), "unavailable", words.FAILED_NEWER, 2),
        (Reply(400, {"status": "error", "errors": [{"errorCode": "UDAPI1198"}]}), "unavailable",
         words.FAILED_NEWER, 2),
        (Reply(200, None), "unavailable", words.FAILED_NEWER, 2),
        (httpx.ReadTimeout("slow"), "unavailable", words.FAILED_NEWER, 2),
    ],
)  # fmt: skip
def test_a_refusal_keeps_what_is_held_and_is_not_asked_again_at_once(
    world, reply, state, said, calls
):
    world.read()
    world.move_to("2026-12-23", "19:00")
    world.fake.give("fii", reply)
    world.fake.give("dii", reply)
    before = len(world.fake.calls)
    for _ in range(3):
        data = world.read()
        assert (data["state"], data["words"], data["awaited"]) == (state, said, "2026-12-23")
        assert data["figures"]["fii"]["day"] == "2026-12-22"
        assert "UDAPI" not in str(data) and TOKEN not in str(data)
    assert len(world.fake.calls) - before == calls


def test_one_side_failing_does_not_take_the_other_with_it(world):
    world.fake.give("fii", Reply(500, {}))
    data = world.read()
    assert (data["state"], data["words"]) == ("unavailable", words.FAILED_NEWER)
    assert data["figures"]["fii"] is None
    assert data["figures"]["dii"]["day"] == "2026-12-22"
    assert data["figures"]["days"][0]["fii"] is None
    assert data["figures"]["month"]["fii"] is None  # not known, never 0


def test_without_a_login_the_held_day_serves_and_a_newer_one_asks_for_the_login(world):
    world.read()
    world.state["token"] = None
    assert world.read()["state"] == "ok"  # nothing newer is due: no login is needed
    world.move_to("2026-12-23", "19:00")
    data = world.read()
    assert (data["state"], data["words"]) == ("signin", words.SIGNIN_TODAY)
    assert data["figures"]["fii"]["day"] == "2026-12-22"
    assert len(world.fake.calls) == 2


def test_a_new_login_is_asked_at_once_after_the_old_one_was_refused(world):
    world.fake.give("fii", Reply(401))
    assert world.read()["state"] == "signin" and world.read()["figures"] is None
    assert len(world.fake.calls) == 1
    world.state["token"] = TOKEN_2
    world.fake.give("fii", up.fii_days())
    assert world.read()["state"] == "ok"


def test_another_broker_is_told_where_the_figures_come_from(world):
    web = sign_in(make_app().test_client(), broker="zerodha")
    data = web.get(f"{FLOWS}?part=cash").get_json()["data"]
    assert data == {"state": "signin", "words": words.OTHER_BROKER, "awaited": "2026-12-22",
                    "figures": None}  # fmt: skip
    assert world.fake.calls == []


def test_an_answer_of_another_shape_is_said_and_logged_once_without_a_value(world, caplog):
    odd = {"status": "success", "data": {up.CASH: [{"date": "2026-12-22", "net": 4321.5}]}}
    world.fake.give("fii", odd)
    world.fake.give("dii", odd)
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            assert (world.read()["state"], world.read()["words"]) == ("unavailable", words.UNREAD)
            world.state["clock"] += 901
    said = [r.getMessage() for r in caplog.records if "could not be read" in r.getMessage()]
    assert len(said) == 2 and all("net" in line and "4321" not in line for line in said)
    assert TOKEN not in caplog.text


def test_a_kind_of_contract_in_another_shape_is_said_and_logged_for_itself(world, caplog):
    answer = up.fii_days()
    for name in (up.INDEX_FUT, up.INDEX_OPT, up.STOCK_FUT, up.STOCK_OPT):
        answer["data"][name] = [
            {"time_stamp": row["time_stamp"], "longContracts": 77} for row in answer["data"][name]
        ]
    world.fake.give("fii", answer)
    with caplog.at_level(logging.WARNING):
        contracts, cash = world.read("fo"), world.read("cash")
    assert (contracts["state"], contracts["words"]) == ("unavailable", words.UNREAD)
    assert contracts["figures"] is None
    assert cash["state"] == "ok" and cash["figures"]["fii"]["day"] == "2026-12-22"
    said = [r.getMessage() for r in caplog.records if "could not be read" in r.getMessage()]
    assert len(said) == 4 and all("longContracts" in line and "77" not in line for line in said)
    world.move_to("2026-12-23", "19:00")  # a later answer in the known shape ends it
    world.fake.give("fii", up.fii_days())
    assert world.read("fo")["words"] is None


def test_a_first_figure_listed_before_18_00_is_not_the_days_and_is_asked_for_again(world):
    early = up.fii_days()
    early["data"][up.CASH].insert(0, up.cash("2026-12-23", 1200.0, 900.0))
    world.fake.give("fii", early)
    world.move_to("2026-12-23", "16:20")
    figures = world.read()["figures"]
    assert figures["fii"]["day"] == "2026-12-22" and figures["days"][0]["day"] == "2026-12-22"
    final = up.fii_days()
    final["data"][up.CASH].insert(0, up.cash("2026-12-23", 12000.0, 13100.0))
    world.fake.give("fii", final)
    world.state.update(now=up.at("2026-12-23", "18:00"), clock=world.state["clock"] + 900)
    assert world.read()["figures"]["fii"] == {
        "day": "2026-12-23", "bought": 12000.0, "sold": 13100.0, "net": -1100.0,
    }  # fmt: skip


def test_upstox_has_no_figures_at_all_yet(world):
    for who in ("fii", "dii"):
        world.fake.give(who, {"status": "success", "data": {}})
    data = world.read()
    assert (data["state"], data["words"], data["figures"]) == ("unavailable", words.NOTHING, None)


def test_a_fault_of_ours_is_an_answer_in_words(world, monkeypatch):
    monkeypatch.setattr(flows, "answer", lambda *a: 1 / 0)
    assert world.read()["words"] == words.FAILED
    monkeypatch.setattr(index_shares, "of", lambda name: 1 / 0)
    answer = world.web.get(f"{INDEX}?name=NIFTY")
    assert (answer.status_code, answer.get_json()["message"]) == (503, words.LIST_FAILED)


# ------------------------------------------------------------------------- the due session


def test_a_session_is_due_from_18_00_or_its_own_end():
    def end_of(day):
        ends = {date(2026, 12, 22): "15:30", date(2026, 12, 23): "19:15"}
        return up.at(day.isoformat(), ends[day]) if day in ends else None

    def due(day, clock):
        return days.due_day(up.at(day, clock), end_of)

    assert due("2026-12-22", "17:59") is None  # and no earlier session in the calendar
    assert due("2026-12-22", "18:00") == date(2026, 12, 22)
    assert due("2026-12-23", "19:14") == date(2026, 12, 22)
    assert due("2026-12-23", "19:15") == date(2026, 12, 23)
    assert due("2027-01-06", "20:00") == date(2026, 12, 23)
    assert days.month_before("2027-01") == "2026-12"
