"""M11.12 (v0.27.0): the read-only option chain of the indices the owner shares. One switch an
index; the contracts from OpenAlgo's part, the figures from the price feed alone; only the strikes
near the index are followed, with their open interest, inside the family's share of the feed.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from family_partskit import PartsWorld, next_of, until
from family_planekit import MONDAY, frame, ist
from family_shapes import assert_shape, names_in
from family_testkit import close

from sudarshan.family import chain, words
from sudarshan.family.chain import STRIKES, contracts_of, nearest
from sudarshan.family.symbol_map import INDEX_KEYS

NIFTY_KEY = INDEX_KEYS[0]
NEAR, NEXT = "2026-11-17", "2026-11-24"
STEP = 50


def run(coro):
    try:
        return asyncio.run(coro)
    finally:
        close(None)


def leg(strike: int, side: str, expiry: str = NEAR) -> dict:
    day = f"{expiry[8:]}NOV26"
    return {
        "symbol": f"NIFTY{day}{strike}{side}",
        "instrument_key": f"NSE_FO|{strike}{side}{expiry[8:]}",
    }


def listing(asked: dict | None = None, **over) -> dict:
    """The part's answer: 41 strikes from 23,000, and more fields than the phone may read."""
    expiry = (asked or {}).get("expiry") or NEAR
    known = expiry in (NEAR, NEXT)
    strikes = [{"strike": float(s), "call": leg(s, "CE", expiry), "put": leg(s, "PE", expiry)}
               for s in range(23_000, 25_001, STEP)] if known else []  # fmt: skip
    return {"loaded": True, "exchange": "NFO", "lot_size": 65,
            "spot": {"symbol": "NIFTY", "exchange": "NSE_INDEX", "instrument_key": NIFTY_KEY,
                     "name": "NIFTY 50", "tick_size": 0.05, "lot_size": 1},
            "expiries": [{"date": NEAR, "stops_at": 1, "mine": 7}, {"date": NEXT, "stops_at": 2}],
            "expiry": expiry if known else None, "strikes": strikes, **over}  # fmt: skip


async def on(world: PartsWorld, index: str = "NIFTY"):
    mid, cookie = await world.member()
    world.openalgo.parts["chain"] = listing
    await world.switch(mid, "chain", index)
    return mid, cookie


async def spot_at(world: PartsWorld, price: float) -> None:
    world.feed.snapshots[NIFTY_KEY] = frame(price, 24_000.0)


# ---- who may open one ------------------------------------------------------------------------------
def test_each_index_is_a_switch_of_its_own(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["chain"] = listing
            status, answer = await world.get("/chain?index=NIFTY", cookie)
            assert (status, answer["code"]) == (403, "not_shared")
            assert world.openalgo.part_calls == []
            await world.switch(mid, "chain", "NIFTY")
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["chain"] == ["NIFTY"]
            assert (await world.get("/chain?index=NIFTY", cookie))[0] == 200
            status, answer = await world.get("/chain?index=BANKNIFTY", cookie)
            assert (status, answer["code"]) == (403, "not_shared")
            for index in ("", "RELIANCE", "nifty"):
                assert (await world.get(f"/chain?index={index}", cookie))[0] == 400
            status, answer = await world.admin("share_set", kind="chain", ref="RELIANCE",
                                               level="view", member_id=mid)  # fmt: skip
            assert (status, answer["field"]) == (400, "ref")

    run(go())


def test_the_services_own_row_alone_shows_nothing(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["chain"] = listing
            await world.admin("share_set", kind="chain", ref="NIFTY", level="view", member_id=mid)
            status, answer = await world.get("/chain?index=NIFTY", cookie)
            assert (status, answer["code"]) == (403, "not_shared")
            assert world.plane.chains.keys(mid) == set()

    run(go())


# ---- what it holds ------------------------------------------------------------------------------------
def test_the_strikes_nearest_the_index_with_names_and_no_key(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await on(world)
            await spot_at(world, 24_020.0)
            world.feed.snapshots["NSE_FO|24000CE17"] = {**frame(120.5, 100.0), "oi": 325_000}
            status, answer = await world.get("/chain?index=NIFTY", cookie)
            view = answer["data"]
            assert status == 200
            assert_shape(view, "ChainView")
            strikes = [row["strike"] for row in view["rows"]]
            assert len(strikes) == STRIKES and strikes[STRIKES // 2] == 24_000.0
            assert strikes == [24_000.0 + STEP * n for n in range(-7, 8)]
            assert (view["spot_price"], view["listed"], view["lot_size"]) == (24_020.0, 41, 65)
            assert [e["date"] for e in view["expiries"]] == [NEAR, NEXT]
            middle = view["rows"][STRIKES // 2]
            assert middle["call"] == {"symbol": "NIFTY17NOV2624000CE", "ltp": 120.5, "close": 100.0,
                                      "oi": 325_000, "before": 325_000}  # fmt: skip
            assert middle["put"]["ltp"] is None and middle["put"]["oi"] is None
            assert not names_in(view) & {"instrument_key", "mine", "tick_size"}
            keys = world.plane.chains.keys(mid)
            assert len(keys) == 2 * STRIKES + 1 and NIFTY_KEY in keys

    run(go())


def test_another_expiry_is_asked_for_by_name_and_one_that_is_over_is_refused(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            await spot_at(world, 24_020.0)
            view = (await world.get(f"/chain?index=NIFTY&expiry={NEXT}", cookie))[1]["data"]
            assert view["expiry"] == NEXT and view["rows"][0]["call"]["symbol"].startswith(
                "NIFTY24NOV"
            )
            for expiry in ("2026-11-10", "tomorrow", "2026-11-1700"):
                status, answer = await world.get(f"/chain?index=NIFTY&expiry={expiry}", cookie)
                assert (status, answer["message"]) == (400, words.WORDS["chain_expiry"]), expiry

    run(go())


@pytest.mark.parametrize(
    ("answered", "note"),
    [
        ({"loaded": False}, "not_loaded"),
        ({"loaded": True, "exchange": None, "spot": None, "strikes": []}, "none_listed"),
        ({**listing(), "strikes": [{"strike": 24_000.0, "call": {"symbol": "X"}, "put": None}]},
         "none_listed"),
    ],
    ids=["no contract list", "nothing trading", "no usable leg"],
)  # fmt: skip
def test_no_strikes_says_why(tmp_path, answered, note):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            world.openalgo.parts["chain"] = lambda asked: answered
            view = (await world.get("/chain?index=NIFTY", cookie))[1]["data"]
            assert_shape(view, "ChainView")
            assert (view["note"], view["rows"]) == (note, [])

    run(go())


def test_until_the_index_has_a_price_there_is_no_middle_to_draw(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await on(world)
            view = (await world.get("/chain?index=NIFTY", cookie))[1]["data"]
            assert (view["note"], view["rows"], view["spot_price"]) == ("no_spot", [], None)
            assert world.plane.chains.keys(mid) == {NIFTY_KEY}  # its price can be followed

    run(go())


def test_openalgo_not_answering_is_said_and_the_lists_are_kept_between_opens(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            await spot_at(world, 24_020.0)
            world.openalgo.down = True
            status, answer = await world.get("/chain?index=NIFTY", cookie)
            assert (status, answer["message"]) == (503, words.WORDS["chain_down"])
            world.openalgo.down = False
            for _ in range(3):
                assert (await world.get("/chain?index=NIFTY", cookie))[0] == 200
            assert len(world.openalgo.part_calls) == 2
            _, other = await on(world)  # another member: OpenAlgo's note is asked for them too
            await world.get("/chain?index=NIFTY", other)
            assert len(world.openalgo.part_calls) == 3

    run(go())


# ---- the socket ------------------------------------------------------------------------------------------
def test_its_legs_are_followed_with_their_open_interest_and_nothing_else_is(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            _, other = await world.member()
            await spot_at(world, 24_020.0)
            view = (await world.get("/chain?index=NIFTY", cookie))[1]["data"]
            legs = [
                (row[side]["symbol"], "NFO") for row in view["rows"] for side in ("call", "put")
            ]
            sock, second = await world.phone(cookie), await world.phone(other)
            await world.follow(sock, *legs, ("NIFTY", "NSE_INDEX"))
            taken = await next_of(sock, "subscribe", where=lambda m: m["status"] == "success")
            assert len(taken["symbols"]) == len(legs) + 1
            await world.follow(second, legs[0])  # another member's chain is not theirs
            refused = await next_of(second, "subscribe")
            assert refused["status"] == "error"

            key = "NSE_FO|24000CE17"
            await until(lambda: any(body["keys"].get(key) == "option_greeks"
                                    for body, _ in world.feed.claims() if body))  # fmt: skip
            modes = world.feed.claims()[-1][0]["keys"]
            assert modes[NIFTY_KEY] == "ltpc"
            assert sum(mode == "option_greeks" for mode in modes.values()) == len(legs)

            sent = {**frame(121.0, 100.0), "oi": 330_000.0, "iv": 0.12, "greeks": {"delta": 0.5}}
            async with asyncio.timeout(5):
                while not world.plane.feed.ticks.get(key):  # the SUB may still be joining
                    world.feed.publish(key, {**sent, "oi": 330_000})
                    await asyncio.sleep(0.05)
            tick = await next_of(sock, "market_data", where=lambda m: m["symbol"] == legs[14][0])
            assert tick["data"]["oi"] == 330_000
            assert not names_in(tick) & {"iv", "greeks", "delta"}
            await sock.close()
            await second.close()

    run(go())


def test_a_symbol_outside_a_chain_never_carries_open_interest(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            sock = await world.phone(cookie)
            await world.follow(sock, ("NIFTY", "NSE_INDEX"))
            await until(lambda: NIFTY_KEY in world.plane.feed.claimed)
            async with asyncio.timeout(5):
                while not world.plane.feed.ticks.get(NIFTY_KEY):
                    world.feed.publish(NIFTY_KEY, {**frame(24_000.0), "oi": 5})
                    await asyncio.sleep(0.05)
            assert "oi" not in (await next_of(sock, "market_data"))["data"]
            await sock.close()

    run(go())


def test_only_the_last_two_chains_opened_are_followed_and_a_switch_off_lets_go(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await on(world)
            made = (await world.admin("share_list"))[1]["data"][0]
            await spot_at(world, 24_020.0)
            chains = world.plane.chains
            await world.get("/chain?index=NIFTY", cookie)
            await world.get(f"/chain?index=NIFTY&expiry={NEXT}", cookie)
            assert len(chains.keys(mid)) == 4 * STRIKES + 1
            sock = await world.phone(cookie)
            await world.follow(sock, ("NIFTY17NOV2624000CE", "NFO"))
            await next_of(sock, "subscribe", where=lambda m: m["status"] == "success")
            await world.switch_off(made)
            told = await next_of(sock, "subscribe", where=lambda m: m["status"] == "error")
            assert told["symbols"] == [{"symbol": "NIFTY17NOV2624000CE", "exchange": "NFO"}]
            assert chains.keys(mid) == set() and chains.legs == frozenset()
            assert (await world.get("/chain?index=NIFTY", cookie))[0] == 403
            await sock.close()

    run(go())


# ---- the change in open interest ---------------------------------------------------------------------------
def test_with_the_governor_off_the_change_counts_from_the_first_seen_today(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            await spot_at(world, 24_020.0)
            key = "NSE_FO|24000CE17"
            world.feed.snapshots[key] = {**frame(120.0), "oi": 300_000}
            first = (await world.get("/chain?index=NIFTY", cookie))[1]["data"]
            started = world.clock()
            assert (first["base"], first["since"]) == ("seen", started)
            world.clock.at += 60 * 60_000
            world.feed.snapshots[key] = {**frame(130.0), "oi": 340_000}
            view = (await world.get("/chain?index=NIFTY", cookie))[1]["data"]
            call = view["rows"][STRIKES // 2]["call"]
            assert (call["oi"], call["before"], view["since"]) == (340_000, 300_000, started)
            # a new day counts from its own first
            world.clock.at = ist(MONDAY, 10) + 86_400_000
            view = (await world.get("/chain?index=NIFTY", cookie))[1]["data"]
            assert view["rows"][STRIKES // 2]["call"]["before"] == 340_000

    run(go())


def test_with_the_governor_on_it_counts_from_yesterdays_close_read_once(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie = await on(world)
            await spot_at(world, 24_020.0)
            world.feed.snapshots["NSE_FO|24000CE17"] = {**frame(120.0), "oi": 340_000}

            def sent(strike: int, side: str, before) -> dict:
                return {"instrument_key": f"NSE_FO|{strike}{side}17",
                        "market_data": {"ltp": 1.0, "oi": 9, "prev_oi": before}}  # fmt: skip

            world.feed.upstox = lambda path: (200, {"status": "success", "data": [
                {"strike_price": 24_000, "call_options": sent(24_000, "CE", 250_000.0),
                 "put_options": sent(24_000, "PE", None)}, "row", {"call_options": 7}]}, None)  # fmt: skip
            for _ in range(3):
                view = (await world.get("/chain?index=NIFTY", cookie))[1]["data"]
            assert (view["base"], view["since"]) == ("close", None)
            middle = view["rows"][STRIKES // 2]
            assert middle["call"]["before"] == 250_000 and middle["put"]["before"] is None
            assert [path for path, _ in world.feed.asked] == [
                f"/upstox/v2/option/chain?instrument_key=NSE_INDEX%7CNifty%2050&expiry_date={NEAR}"]  # fmt: skip
            assert "9" not in json.dumps(middle["call"]["before"])

    run(go())


# ---- the pure parts --------------------------------------------------------------------------------------------
def test_the_window_stays_whole_at_the_ends_of_the_ladder():
    ladder = tuple((float(s), None, None) for s in range(100, 160))
    assert [s[0] for s in nearest(ladder, 130.2, 5)] == [128, 129, 130, 131, 132]
    assert [s[0] for s in nearest(ladder, 1.0, 5)] == [100, 101, 102, 103, 104]
    assert [s[0] for s in nearest(ladder, 9_999.0, 5)] == [155, 156, 157, 158, 159]
    assert nearest(ladder[:3], 101.0, 5) == ladder[:3] and nearest((), 1.0) == ()


def test_the_parts_answer_is_read_by_name_and_odd_rows_are_left_out():
    made = contracts_of(listing(), 5)
    assert (made.exchange, made.expiry, len(made.strikes), made.lot_size) == ("NFO", NEAR, 41, 65)
    assert made.expiries[0] == {"date": NEAR, "stops_at": 1}
    odd = contracts_of(listing(strikes=[
        None, {"strike": "24000", "call": leg(24_000, "CE")}, {"strike": 24_000.0},
        {"strike": 24_050.0, "call": {"symbol": "A", "instrument_key": "no key"}, "put": None},
        {"strike": float("nan"), "call": leg(1, "CE")},
        {"strike": 24_100.0, "call": None, "put": leg(24_100, "PE")}]), 5)  # fmt: skip
    assert [s[0] for s in odd.strikes] == [24_100.0] and odd.strikes[0][1] is None
    assert contracts_of(listing(exchange="NSE"), 5).strikes == ()
    assert contracts_of({}, 5).loaded is False


def test_the_strikes_followed_fit_the_familys_share_of_the_feed():
    """Two phones on two chains and the three indices stay inside the family's 100 symbols."""
    assert 2 * (2 * chain.STRIKES + 1) + len(INDEX_KEYS) <= 100
