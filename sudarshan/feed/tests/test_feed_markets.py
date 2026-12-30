"""MCX and currency on the price feed (M10.2): Upstox's calendar, the hours the socket is held for them,
which keys it carries then, the watchdog in the evening and the recorder. Against a fake Upstox on
127.0.0.1; the clock is the test's own. What NSE's side does with nothing of theirs claimed is held by
every other test here, unchanged."""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import time
from datetime import date

import feed_fakes as ff
import httpx
import pytest

from sudarshan.autologin.schedule import TradingCalendar
from sudarshan.feed import markets, service
from sudarshan.feed.config import Settings
from sudarshan.feed.markets import MarketDays, OtherHours, Silence, Unread
from sudarshan.feed.service import FeedService

GOLD, DOLLAR = "MCX_FO|466583", "NCD_FO|1234"
NIFTY, INFY, TCS = "NSE_INDEX|Nifty 50", "NSE_EQ|INE009A01021", "NSE_EQ|INE467B01029"
ALERTS = "sudarshan-alerts"
WED, FRI = date(2026, 12, 30), date(2026, 12, 25)  # a trading day; Christmas, MCX in the evening


def ms(y: int, mo: int, d: int, h: int, mi: int = 0) -> int:
    return int(ff.ist(y, mo, d, h, mi) * 1000)


def row(day: str, closed=(), opened=()) -> dict:
    return {
        "date": day, "description": "a holiday", "holiday_type": "TRADING_HOLIDAY",
        "closed_exchanges": list(closed),
        "open_exchanges": [{"exchange": e, "start_time": s, "end_time": t} for e, s, t in opened],
    }  # fmt: skip


HOLIDAYS = {"status": "success", "data": [
    row("2026-01-26", ["NSE", "NFO", "CDS", "MCX", "BSE", "BCD", "BFO"]),
    row("2026-11-08", [], [("NSE", ms(2026, 11, 8, 14, 5), ms(2026, 11, 8, 15, 40)),
                           ("MCX", ms(2026, 11, 8, 18), ms(2026, 11, 8, 19, 15))]),
    row("2026-12-25", ["NSE", "NFO", "CDS", "BSE", "BCD", "BFO"],
        [("MCX", ms(2026, 12, 25, 17), ms(2026, 12, 25, 23, 55))]),
    row("2026-12-31", ["NSE", "BSE"]),
]}  # fmt: skip
USUAL = {"status": "success", "data": [
    {"exchange": "NSE", "start_time": ms(2026, 12, 30, 9, 15), "end_time": ms(2026, 12, 30, 15, 30)},
    {"exchange": "MCX", "start_time": ms(2026, 12, 30, 9), "end_time": ms(2026, 12, 30, 23, 55)},
    {"exchange": "CDS", "start_time": ms(2026, 12, 30, 9), "end_time": ms(2026, 12, 30, 17)},
]}  # fmt: skip


def days_of(tmp_path, holidays: str = "2026-12-25\n") -> MarketDays:
    (tmp_path / "nse_holidays.txt").write_text(holidays)
    return MarketDays(tmp_path / markets.FILE, TradingCalendar(tmp_path / "nse_holidays.txt"))


def hhmm(span) -> str | None:
    return None if span is None else "-".join(f"{m // 60:02d}:{m % 60:02d}" for m in span)


# ---- Upstox's calendar --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("segment", "day", "hours", "why"),
    [
        ("MCX_FO", date(2026, 12, 30), "09:00-23:55", "a day the list does not name"),
        ("MCX_FO", date(2026, 7, 15), "09:00-23:30", "New York on summer time"),
        ("MCX_FO", FRI, "17:00-23:55", "NSE's holiday: the evening alone"),
        ("MCX_FO", date(2026, 1, 26), None, "a day of its own holiday"),
        ("MCX_FO", date(2026, 12, 26), None, "a Saturday"),
        ("MCX_FO", date(2026, 11, 8), "18:00-19:15", "a Sunday with a session of its own"),
        ("MCX_FO", date(2026, 12, 31), "09:00-23:55", "a holiday of others that does not name it"),
        ("NCD_FO", FRI, None, "currency closed with NSE"),
        ("BCD_FO", date(2026, 12, 30), "09:00-17:00", "currency's usual day"),
        ("NSE_FO", date(2026, 12, 30), None, "NSE's own segments are not in here"),
    ],
)
def test_a_day_on_upstoxs_calendar(tmp_path, segment, day, hours, why):
    days = days_of(tmp_path)
    days.keep(HOLIDAYS, None, WED, ff.ist(2026, 12, 30, 8, 0))
    assert hhmm(days.span(segment, day)) == hours, why
    assert days.known(day) and days.note(WED) == "Upstox's calendar, read 2026-12-30 08:00"


def test_the_hours_read_for_the_day_itself_come_first(tmp_path):
    days = days_of(tmp_path)
    short = {"status": "success", "data": [
        {"exchange": "MCX", "start_time": ms(2026, 12, 30, 9), "end_time": ms(2026, 12, 30, 17)}]}  # fmt: skip
    days.keep(HOLIDAYS, short, WED, ff.ist(2026, 12, 30, 8, 0))
    assert hhmm(days.span("MCX_FO", WED)) == "09:00-17:00"
    # one the answer does not name is not taken for closed: an alert there would go deaf
    assert hhmm(days.span("NCD_FO", WED)) == "09:00-17:00"
    assert hhmm(days.span("MCX_FO", date(2026, 12, 29))) == "09:00-23:55"  # that day alone


def test_without_the_list_nses_trading_days_stand_in_and_it_says_so(tmp_path):
    days = days_of(tmp_path)
    assert hhmm(days.span("MCX_FO", WED)) == "09:00-23:55"
    assert days.span("MCX_FO", FRI) is None  # NSE's holiday: the evening is not known of
    assert "could not be read yet" in days.note(WED) and "NSE's trading days" in days.note(WED)
    days.keep(HOLIDAYS, None, WED, ff.ist(2026, 12, 30, 8, 0))
    assert not days.known(date(2027, 1, 26))  # next year's list has not come
    assert hhmm(days.span("MCX_FO", date(2027, 1, 1))) == "09:00-23:55"


def test_a_new_years_list_keeps_the_old_years_days_and_the_alerts_read_the_same_file(tmp_path):
    days, theirs = days_of(tmp_path), days_of(tmp_path)
    days.keep(HOLIDAYS, USUAL, WED, ff.ist(2026, 12, 30, 8, 0))
    assert hhmm(theirs.span("MCX_FO", FRI)) == "17:00-23:55"
    newer = {"status": "success", "data": [
        row("2027-01-01", [], [("MCX", ms(2027, 1, 1, 9), ms(2027, 1, 1, 17))]),
        row("2027-01-26", ["NSE", "MCX"])]}  # fmt: skip
    days.keep(newer, None, date(2027, 1, 1), ff.ist(2027, 1, 1, 8, 0))
    for each in (days, theirs):
        assert hhmm(each.span("MCX_FO", FRI)) == "17:00-23:55"  # last week, last year's list
        assert hhmm(each.span("MCX_FO", date(2027, 1, 1))) == "09:00-17:00"  # the morning alone
        assert each.span("MCX_FO", date(2027, 1, 26)) is None


@pytest.mark.parametrize(
    "answer", [None, {}, {"data": {}}, {"data": []}, {"data": [{"date": "x"}]}]
)
def test_an_answer_that_cannot_be_used_changes_nothing(tmp_path, answer):
    days = days_of(tmp_path)
    days.keep(HOLIDAYS, USUAL, WED, ff.ist(2026, 12, 30, 8, 0))
    with pytest.raises(Unread):
        days.keep(answer, None, WED, ff.ist(2026, 12, 30, 9, 0))
    assert hhmm(days.span("MCX_FO", FRI)) == "17:00-23:55"


def test_a_torn_file_keeps_what_was_read_and_one_not_there_is_no_error(tmp_path, caplog):
    days = days_of(tmp_path)
    days.keep(HOLIDAYS, USUAL, WED, ff.ist(2026, 12, 30, 8, 0))
    assert hhmm(days.span("MCX_FO", FRI)) == "17:00-23:55"
    (tmp_path / markets.FILE).write_text('{"version": 1, "da')
    assert hhmm(days.span("MCX_FO", FRI)) == "17:00-23:55" and "could not be read" in caplog.text
    (tmp_path / markets.FILE).unlink()
    assert hhmm(days.span("MCX_FO", FRI)) == "17:00-23:55"


# ---- the feed's hours for them --------------------------------------------------------------------


def hours_of(tmp_path) -> OtherHours:
    days = days_of(tmp_path)
    days.keep(HOLIDAYS, None, WED, ff.ist(2026, 12, 30, 8, 0))
    return OtherHours(days, (538, 950))  # the feed's usual window: 2 minutes before, 10 after


def test_the_socket_is_held_around_their_session_with_the_feeds_margins(tmp_path):
    hours = hours_of(tmp_path)
    assert [hhmm(s) for s in hours.spans({"MCX_FO"}, WED)] == ["08:58-24:00"]  # never past midnight
    assert [hhmm(s) for s in hours.spans({"NCD_FO"}, WED)] == ["08:58-19:40"]  # cross pairs too
    assert [hhmm(s) for s in hours.spans({"MCX_FO"}, FRI)] == ["16:58-24:00"]
    assert hours.spans({"NCD_FO"}, FRI) == () == hours.spans((), WED)
    for (h, m), held in {(16, 57): False, (16, 58): True, (23, 59): True}.items():
        assert hours.open({"MCX_FO"}, ff.ist(2026, 12, 25, h, m)) is held
        assert not hours.open((), ff.ist(2026, 12, 25, h, m))  # nobody follows one
    assert hours.next_open({"MCX_FO"}, ff.ist(2026, 12, 25, 10)) == ff.ist(2026, 12, 25, 16, 58)
    assert hours.next_open({"NCD_FO"}, ff.ist(2026, 12, 25, 10)) == ff.ist(2026, 12, 28, 8, 58)
    assert hours.next_open((), ff.ist(2026, 12, 25, 10)) is None


def test_how_long_a_market_followed_has_traded(tmp_path):
    hours = hours_of(tmp_path)
    assert hours.core_age({"MCX_FO"}, ff.ist(2026, 12, 30, 9, 1)) == 60
    assert hours.core_age({"MCX_FO"}, ff.ist(2026, 12, 30, 8, 59)) is None
    assert hours.core_age({"MCX_FO", "NCD_FO"}, ff.ist(2026, 12, 30, 23, 54)) == 53640
    assert hours.core_age({"NCD_FO"}, ff.ist(2026, 12, 30, 19, 30)) is None
    assert hours.core_age({"MCX_FO"}, ff.ist(2026, 12, 25, 17, 2)) == 120  # its evening's own start


def test_the_usual_silence_is_the_longest_of_the_last_ten_minutes_and_more():
    usual = Silence()
    at = 1000.0
    for gap in (1, 40, 2):
        at += gap
        usual.note(at, gap)
    assert usual.longest is None  # not seen for long enough
    usual.note(1601.5, 3)
    assert usual.longest == 40
    usual.note(2300.0, 5)  # the 40 is older than twenty minutes by now
    assert usual.longest == 5


# ---- the service ------------------------------------------------------------------------------------


class Clock:
    def __init__(self, at: float):
        self.at = at

    def __call__(self) -> float:
        return self.at


def answers(holidays=HOLIDAYS, timings=USUAL):
    async def answer(path: str):
        body = holidays if path.startswith(markets.HOLIDAYS_PATH) else timings
        if body is None:
            return 500, b'{"status":"error"}', {}
        return 200, json.dumps(body).encode(), {}

    return answer


class Live:
    """A feed run against a fake Upstox at a moment of the test's choosing."""

    def __init__(self, feed_env, fake, at: float, **env):
        self.cfg = Settings.from_env(feed_env(fake, SUDARSHAN_FEED_ALWAYS_ON="0", **env))
        self.cfg.holidays_file.write_text("2026-12-25\n")
        self.clock = Clock(at)
        self.svc = FeedService(self.cfg, self.clock)

    async def __aenter__(self) -> Live:
        self.task = asyncio.create_task(self.svc.run())
        await ff.wait_until(lambda: self.svc.http is not None and self.svc._state != "starting")
        return self

    async def __aexit__(self, *exc) -> None:
        self.svc.stop("test")
        await asyncio.wait_for(self.task, 10)

    async def claim(self, **keys) -> dict:
        body = {k.replace("__", "|"): m for k, m in keys.items()}
        return await self.svc.put_claims(ALERTS, body)

    async def connected(self) -> None:
        await ff.wait_until(lambda: self.svc.health()["subscriptions_live"])


def sent(requests: list[dict]) -> list[tuple]:
    return [(r["method"], tuple(r["data"]["instrumentKeys"])) for r in requests]


def test_with_nothing_of_theirs_claimed_the_evening_is_as_it_was(feed_env, fast, monkeypatch):
    """No socket after NSE's window, no question to Upstox, and no word of them in /health."""
    monkeypatch.setattr(service, "CLOSED_POLL_S", 0.05)
    monkeypatch.setattr(service, "DAYS_CHECK_S", 0.05)

    async def scenario():
        async with ff.FakeUpstox() as fake:
            async with Live(feed_env, fake, ff.ist(2026, 12, 30, 19)) as live:
                assert (await live.svc.put_claims(ALERTS, {INFY: "full"}))["applied_live"] is False
                await asyncio.sleep(0.4)
                health = live.svc.health()
                assert (health["state"], health["detail"]) == ("closed", "after the market window")
                assert "other_markets" not in health and live.svc._phase is None
            assert fake.authorize_calls == 0 and fake.rest_calls == [] and fake.sockets == []
            assert not (live.cfg.state_dir / markets.FILE).exists()

    asyncio.run(scenario())


def test_a_claim_in_the_evening_opens_the_socket_at_once_with_their_keys_alone(feed_env, fast):
    async def scenario():
        async with ff.FakeUpstox() as fake:
            fake.rest_answer = answers()
            async with Live(feed_env, fake, ff.ist(2026, 12, 30, 19)) as live:
                assert live.svc._state == "closed"
                started = time.monotonic()
                await live.svc.put_claims(ALERTS, {GOLD: "ltpc", INFY: "full"})
                await live.connected()
                assert (
                    time.monotonic() - started < service.CLOSED_POLL_S / 2
                )  # not at the next poll
                await ff.wait_until(lambda: fake.requests and fake.requests[0])
                assert sent(fake.requests[0]) == [("sub", (GOLD,))]  # NSE's wait for NSE's window
                await fake.sockets[0].send(ff.response({GOLD: ff.ltpc(131_250.0)}))
                await ff.wait_until(
                    lambda: live.svc.store.ticks.get(GOLD, {}).get("ltp") == 131_250
                )

                late = await live.svc.put_claims(ALERTS, {GOLD: "full", INFY: "full", TCS: "full"})
                assert late["applied_live"] is False  # TCS is told at NSE's next window, as before
                await ff.wait_until(lambda: len(fake.requests[0]) == 2)
                assert sent(fake.requests[0])[1] == ("change_mode", (GOLD,))

                await ff.wait_until(lambda: live.svc.days.read_at is not None)
                block = live.svc.health()["other_markets"]
                assert block["segments"] == {
                    "MCX_FO": {"keys": 1, "hours": "09:00-23:55", "trading": True}}  # fmt: skip
                assert block["alone"] is True and block["recorded"] is False
                assert block["calendar"] == "Upstox's calendar, read 2026-12-30 19:00"
                assert live.svc.health()["keys_without_data"] == {"count": 0}
                window = live.svc.health()["market_window"]  # still NSE's own word
                assert (window["open"], window["reason"]) == (False, "after the market window")

                await live.svc.drop_claims(ALERTS)  # nobody follows them any more
                await ff.wait_until(lambda: live.svc._state == "closed")
                assert fake.close_codes == [1000] and len(fake.sockets) == 1

    asyncio.run(scenario())


def test_the_socket_carries_on_after_nses_window_and_lets_go_of_nses_keys(feed_env, fast):
    async def scenario():
        async with ff.FakeUpstox() as fake:
            fake.rest_answer = answers()
            async with Live(feed_env, fake, ff.ist(2026, 12, 30, 15, 54)) as live:
                await live.connected()
                await live.svc.put_claims(ALERTS, {GOLD: "ltpc"})
                await ff.wait_until(lambda: ("sub", (GOLD,)) in sent(fake.requests[0]))
                before = len(fake.requests[0])
                live.clock.at = ff.ist(2026, 12, 30, 15, 55)  # NSE's window ends
                await ff.wait_until(lambda: live.svc._phase == service.OTHERS)
                await ff.wait_until(lambda: len(fake.requests[0]) == before + 2)  # SUB_BATCH is 2
                gone = sent(fake.requests[0])[before:]
                assert {method for method, _ in gone} == {"unsub"}
                assert {key for _, keys in gone for key in keys} == set(live.svc.subs.base)
                let_go = next(iter(live.svc.subs.base))  # a frame of it was on its way
                both = {GOLD: ff.ltpc(131_300.0), let_go: ff.ltpc(2_500.0)}
                await fake.sockets[0].send(ff.response(both))
                await ff.wait_until(
                    lambda: live.svc.store.ticks.get(GOLD, {}).get("ltp") == 131_300
                )
                stand = live.svc.snapshot([GOLD, let_go])  # E71: only MCX's is a price of now
                assert stand[let_go]["ltp"] == 2_500 and stand[let_go]["current"] is False
                assert stand[GOLD]["current"] is True
                assert len(fake.sockets) == 1 and live.svc._stats["connects"] == 1  # no gap
                live.clock.at = ff.ist(2026, 12, 31, 0, 0)  # MCX's evening is over
                await ff.wait_until(lambda: live.svc._state == "closed")
                assert fake.close_codes == [1000]
                live.clock.at = ff.ist(2026, 12, 31, 8, 58)
                live.svc._idle.set()  # not to wait out the poll
                await ff.wait_until(lambda: len(fake.sockets) == 2)
                await live.connected()
                keys = {key for _, held in sent(fake.requests[1]) for key in held}
                assert keys == {GOLD, *live.svc.subs.base}  # every key in NSE's window

    asyncio.run(scenario())


def test_their_calendar_is_asked_once_and_opens_an_nse_holidays_evening(
    feed_env, fast, monkeypatch
):
    monkeypatch.setattr(service, "DAYS_CHECK_S", 0.05)

    async def scenario():
        async with ff.FakeUpstox() as fake:
            fake.rest_answer = answers()
            async with Live(feed_env, fake, ff.ist(2026, 12, 25, 17, 30)) as live:
                assert live.svc.health()["detail"] == "NSE holiday"
                await live.svc.put_claims(ALERTS, {GOLD: "ltpc"})  # NSE's days say closed
                await live.connected()  # the calendar says the evening trades: no poll waited for
                await asyncio.sleep(0.3)
                paths = [path for path, _ in fake.rest_calls]
                assert paths == [markets.HOLIDAYS_PATH, "/v2/market/timings/2026-12-25"]
                live.clock.at = ff.ist(2026, 12, 26, 7, 59)
                await asyncio.sleep(0.2)
                assert len(fake.rest_calls) == 2
                live.clock.at = ff.ist(2026, 12, 26, 8, 0)  # each morning, before NSE's window
                await ff.wait_until(lambda: len(fake.rest_calls) == 4)

    asyncio.run(scenario())


def test_a_calendar_that_cannot_be_read_is_said_and_not_asked_on_a_timer(
    feed_env, fast, monkeypatch, caplog
):
    monkeypatch.setattr(service, "DAYS_CHECK_S", 0.05)
    monkeypatch.setattr(service, "DAYS_RETRY_S", 0.0)

    async def scenario():
        async with ff.FakeUpstox() as fake:
            fake.rest_answer = answers(holidays=None)
            async with Live(feed_env, fake, ff.ist(2026, 12, 30, 11)) as live:  # NSE trades
                await live.svc.put_claims(ALERTS, {GOLD: "ltpc"})
                await ff.wait_until(lambda: "could not be read from Upstox" in caplog.text)
                await asyncio.sleep(0.3)
                assert len(fake.rest_calls) == 1  # once for the claim, never on a timer now
                block = live.svc.health()["other_markets"]
                assert "NSE's trading days" in block["calendar"]
                assert block["segments"]["MCX_FO"]["hours"] == "09:00-23:55"
                fake.rest_answer = answers()
                live.clock.at = ff.ist(2026, 12, 30, 16)  # NSE has closed: asked again
                await ff.wait_until(lambda: live.svc.days.read_at is not None)

    asyncio.run(scenario())


def test_their_ticks_are_not_recorded_unless_few_keys_are_allowed(feed_env, fast):
    async def scenario(allowed: str) -> list[str]:
        async with ff.FakeUpstox() as fake:
            fake.rest_answer = answers()
            env = {"SUDARSHAN_FEED_RECORD_OTHERS": allowed}
            async with Live(feed_env, fake, ff.ist(2026, 12, 30, 11), **env) as live:
                await live.connected()
                await live.svc.put_claims(ALERTS, {GOLD: "ltpc"})
                feeds = {GOLD: ff.ltpc(131_250.0), NIFTY: ff.ltpc(26_000.0)}
                await fake.sockets[0].send(ff.response(feeds))
                await ff.wait_until(lambda: len(live.svc.store.ticks) == 2)
                assert live.svc.health()["other_markets"]["recorded"] is (allowed == "1")
        path = live.cfg.state_dir / "ticks" / "2026-12-30.jsonl.gz"
        with gzip.open(path, "rt") as lines:
            return sorted(json.loads(line)["key"] for line in lines)

    assert asyncio.run(scenario("0")) == [NIFTY]


def test_a_few_of_their_keys_can_be_recorded(feed_env, fast, tmp_path):
    svc_env = feed_env(None, SUDARSHAN_FEED_RECORD_OTHERS="1")

    async def scenario():
        svc = FeedService(Settings.from_env(svc_env), Clock(ff.ist(2026, 12, 30, 11)))
        svc.subs.put_claims(ALERTS, {GOLD: "ltpc"}, svc.clock())
        assert svc._records(GOLD) and svc._records(NIFTY)
        svc.subs.put_claims(ALERTS, {GOLD: "ltpc", DOLLAR: "ltpc"}, svc.clock())
        assert not svc._records(GOLD) and svc._records(NIFTY)  # more than allowed: none of them

    asyncio.run(scenario())


# ---- the watchdog in the evening ---------------------------------------------------------------------


def watching(feed_env, at: float, keys: dict, *, quiet: float, frame: float, longest=None):
    """A service whose socket carries ``keys``' segments, last heard ``quiet`` s ago (a price) and
    ``frame`` s ago (anything); ``longest``: the longest silence it has seen."""
    svc = FeedService(Settings.from_env(feed_env(None, SUDARSHAN_FEED_ALWAYS_ON="0")), Clock(at))
    svc.subs.put_claims(ALERTS, keys, at)
    svc._live, svc._phase = True, svc._held_for(at)[0]
    svc._last_msg, svc._last_heard = time.monotonic() - quiet, time.monotonic() - frame
    if longest is not None:
        svc._silence.note(0.0, longest)
        svc._silence.note(700.0, 1.0)
    return svc


EVENING = ff.ist(2026, 12, 30, 20)


@pytest.mark.parametrize(
    ("case", "stalled"),
    [
        ({"quiet": 600, "frame": 10}, False),  # a thin contract: Upstox's pings still come
        ({"quiet": 130, "frame": 130}, True),  # nothing of any kind: the socket is dead
        ({"quiet": 130, "frame": 10, "longest": 3}, True),  # it answers, but a busy market is mute
        ({"quiet": 110, "frame": 10, "longest": 3}, False),
        ({"quiet": 700, "frame": 10, "longest": 200}, False),  # 200 s is usual here
        (
            {"quiet": 905, "frame": 10, "longest": 300},
            True,
        ),  # a new socket every 15 minutes at most
        ({"quiet": 905, "frame": 10}, True),
    ],
    ids=["thin", "dead", "deaf", "not yet", "usual", "fifteen minutes", "never judged"],
)
def test_a_silence_in_the_evening(feed_env, case, stalled):
    async def scenario():
        svc = watching(feed_env, EVENING, {GOLD: "ltpc"}, **case)
        assert svc._phase == service.OTHERS
        assert svc._stalled(EVENING) is stalled

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("at", "keys", "why"),
    [
        (EVENING, {DOLLAR: "ltpc"}, "currency has closed"),
        (EVENING, {INFY: "ltpc"}, "NSE has closed and nothing of theirs is claimed"),
        (ff.ist(2026, 12, 30, 9, 1), {GOLD: "ltpc"}, "MCX opened a minute ago"),
        (ff.ist(2026, 12, 30, 8, 59), {GOLD: "ltpc"}, "MCX has not opened"),
    ],
)
def test_no_stall_where_no_market_of_a_claimed_key_trades(feed_env, at, keys, why):
    async def scenario():
        svc = watching(feed_env, at, keys, quiet=5000, frame=5000)
        svc._live = True
        assert not svc._stalled(at), why

    asyncio.run(scenario())


def test_in_nses_hours_nses_own_rule_stands_whatever_is_claimed(feed_env):
    async def scenario():
        at = ff.ist(2026, 12, 30, 11)
        svc = watching(feed_env, at, {GOLD: "ltpc"}, quiet=130, frame=5)
        assert svc._phase == service.NSE and svc._stalled(at)  # a ping is no price there

    asyncio.run(scenario())


def test_a_ping_of_upstoxs_is_noted_as_life(feed_env, fast):
    async def scenario():
        async with ff.FakeUpstox() as fake:
            fake.rest_answer = answers()
            async with Live(feed_env, fake, ff.ist(2026, 12, 30, 19)) as live:
                await live.svc.put_claims(ALERTS, {GOLD: "ltpc"})
                await live.connected()
                live.svc._last_msg = time.monotonic() - 500
                live.svc._ws.heard = time.monotonic() - 500
                assert live.svc._stalled(live.clock.at)
                await (await fake.sockets[0].ping())  # answered: so it was read
                assert live.svc.health()["other_markets"]["last_frame_age_s"] < 5
                assert not live.svc._stalled(live.clock.at)

    asyncio.run(scenario())


def test_a_reopened_nse_day_waits_for_nses_first_trade_not_mcxs(feed_env):
    """MCX trades on days and at hours NSE does not: its trade says nothing about NSE's session."""

    async def scenario():
        svc = FeedService(Settings.from_env(feed_env(None)), Clock(ff.ist(2026, 12, 30, 9, 5)))
        ltt = ms(2026, 12, 30, 9, 4)
        svc._note_trade({GOLD: {"ltt": ltt}}, ltt)
        assert svc._traded_on is None
        svc._note_trade({GOLD: {"ltt": ltt}, NIFTY: {"ltt": ltt}}, ltt)
        assert svc._traded_on == WED

    asyncio.run(scenario())


def test_the_local_api_shows_the_block(feed_env, fast, caplog):
    caplog.set_level(logging.INFO, logger="sudarshan.feed")

    async def scenario():
        async with ff.FakeUpstox() as fake:
            fake.rest_answer = answers()
            async with Live(feed_env, fake, ff.ist(2026, 12, 30, 19)) as live:
                base = f"http://127.0.0.1:{live.svc.http_port}"
                async with httpx.AsyncClient(base_url=base) as http:
                    assert "other_markets" not in (await http.get("/health")).json()
                    body = {"keys": {GOLD: "ltpc"}}
                    assert (await http.put(f"/claims/{ALERTS}", json=body)).status_code == 200
                    await live.connected()
                    assert (await http.get("/health")).json()["other_markets"]["alone"] is True
        assert ff.TOKEN not in caplog.text

    asyncio.run(scenario())
