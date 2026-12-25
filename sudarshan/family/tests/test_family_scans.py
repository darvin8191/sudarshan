"""M9.27 (v0.27.0): the saved scans the owner shares with a member. One switch a scan; its name,
where it looks, what it found and when, and what could not be checked; never a condition.
"""

from __future__ import annotations

import asyncio

import pytest
from family_partskit import PartsWorld, next_of, until
from family_shapes import assert_shape, names_in
from family_testkit import close

from sudarshan.family import words
from sudarshan.family.contract import LIMITS

AT = 1_763_265_600_000


def run(coro):
    try:
        return asyncio.run(coro)
    finally:
        close(None)


def scan(ident: int, **over) -> dict:
    return {"id": ident, "name": f"Scan {ident}", "where": "F&O stocks · 15-min", "active": True,
            "spec": {"where": "secret"}, "alerts": "on",
            "run": {"at": AT, "candle": "10:15 to 10:30", "matches": 2, "entered": 1, "exited": 0,
                    "not_checked": 3, "marks": ["would have raised an alert"]}, **over}  # fmt: skip


def result(n: int, **over) -> dict:
    return {"rank": n, "symbol": f"HIT{n}", "exchange": "NSE", "instrument_key": f"NSE_EQ|HIT{n:07d}",
            "ltp": 100.0 + n, "change_percent": 1.25, "values": "RSI 71.2", **over}  # fmt: skip


def answers(world: PartsWorld, rows: int = 2, state: str = "ok") -> None:
    world.openalgo.parts["scans"] = lambda asked: {"state": state, "scans": [scan(7), scan(8)]}
    world.openalgo.parts["scan"] = lambda asked: {
        "state": state, "scan": scan(asked["id"]), "rows": [result(n) for n in range(1, rows + 1)],
        "not_checked": {"count": 3, "groups": [
            {"reason": "Not checked: warming up", "count": 3, "symbols": ["ACC", "BEL"], "x": 1}]}}  # fmt: skip


def test_a_scan_is_a_switch_of_its_own_and_only_shared_ones_are_listed(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            answers(world)
            for path in ("/scans", "/scans/7"):
                status, answer = await world.get(path, cookie)
                assert (status, answer["code"]) == (403, "not_shared")
            assert world.openalgo.part_calls == []
            await world.switch(mid, "scan", "7")
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["scans"] is True
            status, answer = await world.get("/scans", cookie)
            assert status == 200
            assert_shape(answer["data"], "ScanList")
            # the publisher named two: only the one this service has on is shown
            assert [s["name"] for s in answer["data"]["scans"]] == ["Scan 7"]
            assert (await world.get("/scans/8", cookie))[0] == 403
            assert (await world.get("/scans/x", cookie))[0] == 400

    run(go())


def test_a_scan_says_what_it_found_when_and_what_it_could_not_check(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            answers(world)
            await world.switch(mid, "scan", "7")
            view = (await world.get("/scans/7", cookie))[1]["data"]
            assert_shape(view, "ScanView")
            assert view["scan"]["run"] == {"at": AT, "candle": "10:15 to 10:30", "matches": 2,
                                           "entered": 1, "exited": 0, "not_checked": 3}  # fmt: skip
            assert view["rows"][0] == {"rank": 1, "symbol": "HIT1", "exchange": "NSE", "ltp": 101.0,
                                       "change_percent": 1.25}  # fmt: skip
            assert view["not_checked"] == {"count": 3, "groups": [
                {"reason": "Not checked: warming up", "count": 3, "symbols": ["ACC", "BEL"]}]}  # fmt: skip
            hidden = {"spec", "alerts", "marks", "values", "instrument_key", "x"}
            assert not names_in(view) & hidden

    run(go())


@pytest.mark.parametrize("state", ["off", "down", "something else"])
def test_the_screener_off_or_silent_is_a_state_not_an_error(tmp_path, state):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            await world.switch(mid, "scan", "7")
            world.openalgo.parts["scans"] = lambda asked: {"state": state, "scans": []}
            world.openalgo.parts["scan"] = lambda asked: {"state": state, "scan": None, "rows": [],
                                                          "not_checked": None}  # fmt: skip
            said = state if state in ("off", "down") else "down"
            assert (await world.get("/scans", cookie))[1]["data"] == {"state": said, "scans": []}
            view = (await world.get("/scans/7", cookie))[1]["data"]
            assert_shape(view, "ScanView")
            assert (view["state"], view["scan"], view["rows"]) == (said, None, [])

    run(go())


def test_openalgo_not_answering_is_said_and_one_read_serves_20_seconds(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            answers(world)
            await world.switch(mid, "scan", "7")
            world.openalgo.down = True
            status, answer = await world.get("/scans/7", cookie)
            assert (status, answer["message"]) == (503, words.WORDS["scans_down"])
            world.openalgo.down = False
            for _ in range(3):
                assert (await world.get("/scans/7", cookie))[0] == 200
            assert len(world.openalgo.part_calls) == 2
            world.clock.at += 20_000
            await world.get("/scans/7", cookie)
            assert len(world.openalgo.part_calls) == 3

    run(go())


def test_its_symbols_can_be_followed_while_it_is_shared(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await world.member()
            _, other = await world.member()
            answers(world)
            made = await world.switch(mid, "scan", "7")
            await world.get("/scans/7", cookie)
            sock, second = await world.phone(cookie), await world.phone(other)
            await world.follow(sock, ("HIT1", "NSE"), ("HIT2", "NSE"))
            taken = await next_of(sock, "subscribe", where=lambda m: m["status"] == "success")
            assert len(taken["symbols"]) == 2
            await until(lambda: "NSE_EQ|HIT0000001" in world.plane.feed.claimed)
            await world.follow(second, ("HIT1", "NSE"))
            assert (await next_of(second, "subscribe"))["status"] == "error"
            await world.switch_off(made)
            told = await next_of(sock, "subscribe", where=lambda m: m["status"] == "error")
            assert len(told["symbols"]) == 2 and world.plane.scans.keys(mid) == set()
            await sock.close()
            await second.close()

    run(go())


def test_a_long_list_is_cut_and_a_member_is_given_ten_scans_at_most(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            answers(world, rows=LIMITS["scan_rows"] + 20)
            await world.switch(mid, "scan", "7")
            view = (await world.get("/scans/7", cookie))[1]["data"]
            assert len(view["rows"]) == LIMITS["scan_rows"]
            for n in range(LIMITS["member_scans"] - 1):
                await world.switch(mid, "scan", str(100 + n))
            status, answer = await world.admin("share_set", kind="scan", ref="999", level="view",
                                               member_id=mid)  # fmt: skip
            assert (status, answer["message"]) == (422, words.WORDS["scan_full"])

    run(go())


@pytest.mark.parametrize("ref", ["0", "07", "-1", "7.0", "", "seven", "12345678901", None])
def test_a_scans_ref_is_an_id_as_openalgo_writes_one(tmp_path, ref):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _ = await world.member()
            status, answer = await world.admin("share_set", kind="scan", ref=ref, level="view",
                                               member_id=mid)  # fmt: skip
            assert (status, answer["field"]) == (400, "ref")

    run(go())
