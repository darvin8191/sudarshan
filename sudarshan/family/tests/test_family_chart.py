"""M4.17 (v0.27.0): the view-only chart. Off until the owner switches it on for the member, only
for a symbol the member already sees, prices and nothing else; its history through the price
feed's request governor, and the service's own candles from its ticks while that is off.
"""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta

import pytest
from family_partskit import PartsWorld, next_of, until
from family_planekit import CHILD, MONDAY, frame, ist, list_row
from family_shapes import assert_shape, names_in
from family_testkit import close

from sudarshan.family import chart, words
from sudarshan.family.chart import MINUTE_MS, Bars, candles_of

#: The family's own token for the price feed, as the deploy writes one (synthetic).
TOKEN = "F" * 43
NIFTY = "/chart?symbol=NIFTY&exchange=NSE_INDEX"
KEY = "NSE_INDEX|Nifty 50"
DAY = f"{NIFTY}&span=day"
MONTHS = f"{NIFTY}&span=months"


def run(coro):
    try:
        return asyncio.run(coro)
    finally:
        close(None)


def stamp(ms: int) -> str:
    from datetime import UTC, datetime

    from sudarshan.autologin.schedule import IST

    return datetime.fromtimestamp(ms / 1000, UTC).astimezone(IST).isoformat()


def upstox(*rows: tuple[int, float, float, float, float]) -> dict:
    """Upstox's own answer: newest first, with the volume and open interest it always sends."""
    return {"status": "success", "data": {"candles": [
        [stamp(at), o, h, low, c, 123_456, 789] for at, o, h, low, c in reversed(rows)]}}  # fmt: skip


def minutes(first: int, count: int, price: float = 24_000.0) -> list[tuple]:
    return [(first + n * MINUTE_MS, price + n, price + n + 5, price + n - 5, price + n + 1)
            for n in range(count)]  # fmt: skip


async def on(world: PartsWorld, privacy: dict | None = None):
    mid, cookie = await world.member(privacy)
    await world.switch(mid, "chart", "prices")
    return mid, cookie


# ---- who may open one, and of what -----------------------------------------------------------------
def test_off_until_switched_on_and_then_only_what_the_member_sees(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await world.member()
            status, answer = await world.get(DAY, cookie)
            assert (status, answer["code"]) == (403, "not_shared")
            assert world.feed.asked == []
            await world.switch(mid, "chart", "prices")
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["chart"] is True
            assert (await world.get(DAY, cookie))[0] == 200

            other, _ = await world.member()  # a list shared with somebody else only
            world.openalgo.add(7, "Swing", [list_row(1)])
            for who in (other,):
                world.openalgo.shared.add(("member", who, 7))
                await world.admin("share_set", kind="watchlist", ref="7", level="view",
                                  member_id=who)  # fmt: skip
            said = [await world.get(f"/chart?symbol={s}&exchange=NSE&span=day", cookie)
                    for s in ("LIST1", "NOSUCH", "..")]  # fmt: skip
            assert {(status, answer["code"], answer["message"]) for status, answer in said} == {
                (403, "not_shared", words.WORDS["not_shared"])}  # fmt: skip
            world.openalgo.shared.add(("member", mid, 7))
            await world.admin("share_set", kind="watchlist", ref="7", level="view", member_id=mid)
            await world.get("/watchlists", cookie)
            status, seen = await world.get("/chart?symbol=LIST1&exchange=NSE&span=day", cookie)
            assert status == 200 and seen["data"]["name"] == "List Stock 1"

    run(go())


@pytest.mark.parametrize("span", ["", "&span=year", "&span=day%20"])
def test_the_span_is_one_of_two(tmp_path, span):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            status, answer = await world.get(f"{NIFTY}{span}", cookie)
            assert (status, answer["field"]) == (400, "span") and world.feed.asked == []

    run(go())


# ---- the history ----------------------------------------------------------------------------------
def test_a_day_of_history_comes_through_the_governor_with_the_familys_own_token(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            world.service.settings.etc_dir.mkdir(parents=True, exist_ok=True)
            (world.service.settings.etc_dir / "feed-token").write_text(TOKEN + "\n")
            _, cookie = await on(world)
            rows = minutes(ist(MONDAY, 9, 15), 40)
            world.feed.upstox = lambda path: (200, upstox(*rows), None)
            status, answer = await world.get(DAY, cookie)
            assert status == 200
            view = answer["data"]
            assert_shape(view, "ChartView")
            assert view["source"] == "history" and view["note"] is None and view["since"] is None
            assert view["candles"]["t"] == [at // 1000 for at, *_ in rows]  # oldest first
            assert view["candles"]["c"][0] == 24_001.0 and view["minutes"] == 1
            assert not names_in(view) & {"instrument_key", "volume", "oi"}
            assert "123456" not in json.dumps(view) and "789" not in json.dumps(view)
            (path, headers), = world.feed.asked  # fmt: skip
            assert path == (
                "/upstox/v3/historical-candle/intraday/NSE_INDEX%7CNifty%2050/minutes/1")  # fmt: skip
            assert headers["x-sudarshan-client"] == "sudarshan-family"
            assert headers["x-sudarshan-priority"] == "interactive"
            assert headers["authorization"] == f"Bearer {TOKEN}"

    run(go())


def test_six_months_are_daily_candles_read_once_an_hour(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            rows = minutes(ist(MONDAY - timedelta(days=30), 0), 3)
            world.feed.upstox = lambda path: (200, upstox(*rows), None)
            view = (await world.get(MONTHS, cookie))[1]["data"]
            assert view["minutes"] == 1440 and len(view["candles"]["t"]) == 3
            world.clock.at += 50 * 60_000
            await world.get(MONTHS, cookie)
            assert len(world.feed.asked) == 1
            path = world.feed.asked[0][0]
            first = MONDAY - timedelta(days=chart.MONTHS_DAYS)
            assert path.endswith(f"/days/1/{MONDAY}/{first}")
            world.clock.at += 11 * 60_000
            await world.get(MONTHS, cookie)
            assert len(world.feed.asked) == 2

    run(go())


def test_before_the_day_begins_it_is_the_last_sessions_chart(tmp_path):
    async def go():
        friday = MONDAY - timedelta(days=3)
        async with PartsWorld(tmp_path, feed=True, at=ist(MONDAY, 7)) as world:
            _, cookie = await on(world)
            rows = minutes(ist(friday, 9, 15), 5)
            world.feed.upstox = lambda path: (200, upstox(*rows), None)
            view = (await world.get(DAY, cookie))[1]["data"]
            assert world.feed.asked[0][0].endswith(f"/minutes/1/{friday}/{friday}")
            assert len(view["candles"]["t"]) == 5
            # in the pre-open today has no candle yet: still the last session's, never an empty one
            world.clock.at = ist(MONDAY, 9, 5)
            world.feed.upstox = lambda path: (
                200,
                upstox(*([] if "intraday" in path else rows)),
                None,
            )
            view = (await world.get(DAY, cookie))[1]["data"]
            assert view["candles"]["t"][0] == rows[0][0] // 1000 and len(view["candles"]["t"]) == 5

    run(go())


@pytest.mark.parametrize(
    ("answer", "note"),
    [
        ((503, {"error": "off"}, "off"), "history_off"),
        ((503, {"error": "busy"}, "busy"), "history_down"),
        ((503, {"error": "token"}, "token"), "history_down"),
        ((403, {"error": "client"}, "client"), "history_down"),
        ((429, {"errors": []}, None), "history_down"),
        ((200, b"<html>", None), "history_down"),
        ((200, b"x" * (chart.MAX_BODY + 1), None), "history_down"),
    ],
    ids=["off", "busy", "token", "not known yet", "slow down", "not json", "too large"],
)
def test_without_history_the_answer_says_why_and_is_no_error(tmp_path, answer, note):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            world.feed.upstox = lambda path: answer
            status, body = await world.get(DAY, cookie)
            assert status == 200, body
            assert_shape(body["data"], "ChartView")
            assert (body["data"]["note"], body["data"]["source"]) == (note, "none")
            await world.get(DAY, cookie)
            assert len(world.feed.asked) == 1  # not asked again at once
            world.clock.at += chart.RETRY_MS
            await world.get(DAY, cookie)
            assert len(world.feed.asked) == 2

    run(go())


def test_the_feed_being_down_is_no_error_either(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:  # nothing listens at the feed's address
            _, cookie = await on(world)
            view = (await world.get(DAY, cookie))[1]["data"]
            assert (view["note"], view["source"]) == ("history_down", "none")

    run(go())


# ---- the service's own candles -----------------------------------------------------------------------
def test_with_the_governor_off_the_chart_is_what_the_service_saw_since_it_followed(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            sock = await world.phone(cookie)
            await world.follow(sock, ("NIFTY", "NSE_INDEX"))
            await until(lambda: KEY in world.plane.feed.claimed)
            start = ist(MONDAY, 10)
            heard = lambda: world.plane.feed.counts["ticks"]  # noqa: E731
            async with asyncio.timeout(5):  # the SUB may still be joining
                while not heard():
                    world.feed.publish(KEY, frame(24_000.0, ltt=start))
                    await asyncio.sleep(0.05)
            for n, price in enumerate((24_010.0, 23_990.0, 24_005.0, 24_020.0)):
                before = heard()
                world.feed.publish(KEY, frame(price, ltt=start + n * 25_000))
                await until(lambda seen=before: heard() > seen)
            view = (await world.get(DAY, cookie))[1]["data"]
            assert (view["source"], view["note"]) == ("here", "history_off")
            assert view["since"] == start
            assert view["candles"] == {
                "t": [start // 1000, start // 1000 + 60], "o": [24_000.0, 24_020.0],
                "h": [24_010.0, 24_020.0], "l": [23_990.0, 24_020.0], "c": [24_005.0, 24_020.0]}  # fmt: skip
            tick = await next_of(sock, "market_data")
            assert tick["symbol"] == "NIFTY"  # the socket still gets every tick
            await sock.close()

    run(go())


def test_ticks_carry_a_history_on_so_a_second_phone_costs_no_request(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            _, second = await on(world)
            rows = minutes(ist(MONDAY, 9, 15), 45)  # to 09:59
            world.feed.upstox = lambda path: (200, upstox(*rows), None)
            charts, last = world.plane.charts, rows[-1][0]
            await world.get(DAY, cookie)
            for n in range(1, 4):
                charts.bars.tick(KEY, 24_100.0 + n, last + n * MINUTE_MS)
            world.clock.at += 5 * 60_000
            view = (await world.get(DAY, second))[1]["data"]
            assert len(world.feed.asked) == 1
            assert len(view["candles"]["t"]) == 48 and view["source"] == "history"
            assert view["candles"]["c"][-1] == 24_103.0
            charts.bars.broken()  # the feed reconnected: a candle may be missing
            charts.bars.tick(KEY, 24_110.0, last + 9 * MINUTE_MS)
            await world.get(DAY, cookie)
            assert len(world.feed.asked) == 2

    run(go())


def test_phones_that_open_it_together_make_one_request(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            cookies = [(await on(world))[1] for _ in range(3)]
            world.feed.delay = 0.1
            world.feed.upstox = lambda path: (200, upstox(*minutes(ist(MONDAY, 9, 15), 3)), None)
            views = await asyncio.gather(*(world.get(DAY, cookie) for cookie in cookies))
            assert {status for status, _ in views} == {200} and len(world.feed.asked) == 1

    run(go())


def test_a_member_opens_so_many_charts_a_minute(tmp_path, monkeypatch):
    monkeypatch.setattr(chart, "CHARTS_A_MINUTE", 3)

    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            _, other = await on(world, CHILD)
            for _ in range(3):
                assert (await world.get(DAY, cookie))[0] == 200
            status, answer = await world.get(DAY, cookie)
            assert (status, answer["message"]) == (503, words.WORDS["chart_busy"])
            assert (await world.get(DAY, other))[0] == 200  # the limit is each member's own

    run(go())


# ---- the pure parts -----------------------------------------------------------------------------------
def test_upstoxs_candles_are_read_oldest_first_and_only_as_prices():
    at = ist(MONDAY, 9, 15)
    body = upstox((at, 1, 2, 0.5, 1.5), (at + MINUTE_MS, 1.5, 3, 1, 2))
    body["data"]["candles"] += [
        ["not a time", 1, 1, 1, 1, 0, 0], [stamp(at + 2 * MINUTE_MS), 1, None, 1, 1, 0, 0],
        [stamp(at + 3 * MINUTE_MS), 1, float("nan"), 1, 1, 0, 0], ["2026-11-16T09:20:00", 1, 1, 1, 1],
        [stamp(at + 4 * MINUTE_MS), 0, 1, 1, 1, 0, 0], "row", [stamp(at), 9, 9, 9, 9, 0, 0]]  # fmt: skip
    assert candles_of(body) == [(at, 9.0, 9.0, 9.0, 9.0), (at + MINUTE_MS, 1.5, 3.0, 1.0, 2.0)]
    for odd in (None, [], {}, {"data": None}, {"data": {"candles": {}}}):
        assert candles_of(odd) == []


def test_the_candles_made_here_are_todays_only_and_never_grow_past_a_day(monkeypatch):
    monkeypatch.setattr(chart, "KEEP_MINUTES", 3)
    bars, start = Bars(), ist(MONDAY, 10)
    for n in range(5):
        bars.tick("K", 100.0 + n, start + n * MINUTE_MS)
    rows = bars.rows("K", MONDAY)
    assert [r[0] for r in rows] == [start + n * MINUTE_MS for n in (2, 3, 4)]
    bars.tick("K", 1.0, start)  # late: its minute has gone by
    assert bars.rows("K", MONDAY) == rows
    assert bars.rows("K", MONDAY, after=rows[1][0]) == rows[2:]
    tomorrow = MONDAY + timedelta(days=1)
    bars.tick("K", 200.0, ist(tomorrow, 9, 15))
    assert bars.rows("K", MONDAY) == [] and len(bars.rows("K", tomorrow)) == 1
    bars.tick("K", 1.0, start)  # yesterday's, later still
    assert len(bars.rows("K", tomorrow)) == 1
    bars.followed(frozenset())
    assert bars.since("K") is None and len(bars.rows("K", tomorrow)) == 1
    bars.drop_before(tomorrow + timedelta(days=1))
    assert len(bars) == 0
