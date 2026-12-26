"""M8.15 (v0.27.0): a member's own small list, and the switches every later part rests on.

What each half refuses alone is the point of most of these: the service's own row and OpenAlgo's
note must both give a part to the member, a row written with only one of them shows nothing, and a
part is off until the owner switches it on. Every server binds an ephemeral port on 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from family_partskit import PartsWorld, next_of, until
from family_planekit import CHILD, VIEWER, frame, list_row
from family_shapes import assert_shape, names_in
from family_testkit import close

from sudarshan.family import contract, ownlist, privacy, switches, words
from sudarshan.family.contract import LIMITS
from sudarshan.family.viewer_ws import NOT_AVAILABLE


def run(coro):
    try:
        return asyncio.run(coro)
    finally:
        close(None)


def share(n: int, exchange: str = "NSE") -> dict:
    """A share as OpenAlgo's part answers it, with more than the phone may read."""
    return {**list_row(n, exchange), "symbol": f"OWN{n}", "name": f"Own Stock {n}",
            "instrument_key": f"NSE_EQ|OWN{n:07d}"}  # fmt: skip


def book_of(*rows: dict):
    """The part ``symbols`` over ``rows``: a search matches the symbol, a pair names it."""

    def answer(asked: dict) -> dict:
        if asked.get("pairs"):
            wanted = {(p["symbol"], p["exchange"]) for p in asked["pairs"]}
            hits = [r for r in rows if (r["symbol"], r["exchange"]) in wanted]
        else:
            hits = [r for r in rows if asked["q"].upper() in r["symbol"]]
        return {"loaded": True, "hits": hits}

    return answer


async def on(world: PartsWorld, *rows: dict, privacy: dict | None = None):
    """A member whose own list is switched on, over a contract list of ``rows``."""
    mid, cookie = await world.member(privacy)
    world.openalgo.parts["symbols"] = book_of(*rows)
    made = await world.switch(mid, "own_list", "own")
    return mid, cookie, made


# ---- off until the owner switches it on ----------------------------------------------------------
def test_a_member_has_no_list_of_their_own_until_the_owner_switches_it_on(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie = await world.member()
            world.openalgo.parts["symbols"] = book_of(share(1))
            shows = (await world.get("/me", cookie))[1]["data"]["shows"]
            assert_shape(shows, "Shows")
            assert shows.pop("journal") == "none"
            assert not any(shows.values())  # nothing is switched on by itself, now or later
            for path in ("/own_list", "/symbols?q=OWN"):
                status, answer = await world.get(path, cookie)
                assert (status, answer["code"]) == (403, "not_shared"), path
            for path in ("/own_list", "/own_list/remove"):
                status, answer = await world.post(path, cookie, symbol="OWN1", exchange="NSE")
                assert (status, answer["code"]) == (403, "not_shared"), path
            assert world.openalgo.part_calls == []  # nothing was even asked for them
            store = world.service.store
            assert await store.read(lambda tx: tx.count("own_symbol")) == 0

    run(go())


def test_switched_on_it_holds_names_and_the_phone_never_reads_a_key(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie, _ = await on(world, share(1), share(2))
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["own_list"] is True
            status, found = await world.get("/symbols?q=own", cookie)
            assert status == 200 and len(found["data"]["hits"]) == 2
            assert_shape(found["data"], "SymbolHits")
            status, made = await world.post("/own_list", cookie, symbol="own1", exchange="nse")
            assert status == 200, made
            assert_shape(made["data"], "OwnList")
            assert made["data"]["rows"] == [
                {"symbol": "OWN1", "exchange": "NSE", "name": "Own Stock 1"}]  # fmt: skip
            again = await world.post("/own_list", cookie, symbol="OWN1", exchange="NSE")
            assert again[1]["data"] == made["data"]  # a second tap changes nothing
            listed = await world.get("/own_list", cookie)
            assert listed[1]["data"] == made["data"]
            for answer in (found, made, listed[1]):
                assert not names_in(answer) & {"instrument_key", "tick_size", "lot_size"}
            gone = await world.post("/own_list/remove", cookie, symbol="OWN1", exchange="NSE")
            assert gone[1]["data"]["rows"] == []
            assert all(asked["member_id"] == mid for _, asked in world.openalgo.part_calls)

    run(go())


# ---- both halves must agree ------------------------------------------------------------------------
def test_each_half_alone_shows_nothing(tmp_path):
    """The publisher answering a member the service has no switch for, and the service holding a
    switch OpenAlgo's note does not: neither reaches the phone."""

    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie = await world.member()
            world.openalgo.parts["symbols"] = book_of(share(1))
            world.openalgo.trusting = True  # a publisher that forgot to look at its note
            status, answer = await world.get("/symbols?q=OWN", cookie)
            assert (status, answer["code"]) == (403, "not_shared")
            assert world.openalgo.part_calls == []

            other, cookie_b = await world.member()
            world.openalgo.trusting = False
            status, answer = await world.admin("share_set", kind="own_list", ref="own",
                                               level="view", member_id=other)  # fmt: skip
            assert status == 200  # the service's own row, without OpenAlgo's note
            status, answer = await world.get("/symbols?q=OWN", cookie_b)
            assert (status, answer["code"]) == (403, "not_shared")
            status, answer = await world.post("/own_list", cookie_b, symbol="OWN1", exchange="NSE")
            assert (status, answer["code"]) == (403, "not_shared")

    run(go())


def test_one_members_list_is_never_anothers(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            a, cookie_a, _ = await on(world, share(1), share(2))
            b, cookie_b = await world.member()
            await world.switch(b, "own_list", "own")
            await world.post("/own_list", cookie_a, symbol="OWN1", exchange="NSE")
            await world.post("/own_list", cookie_b, symbol="OWN2", exchange="NSE")
            rows = lambda answer: [r["symbol"] for r in answer[1]["data"]["rows"]]  # noqa: E731
            assert rows(await world.get("/own_list", cookie_a)) == ["OWN1"]
            assert rows(await world.get("/own_list", cookie_b)) == ["OWN2"]
            await world.post("/own_list/remove", cookie_b, symbol="OWN1", exchange="NSE")
            assert rows(await world.get("/own_list", cookie_a)) == ["OWN1"]
            own = world.plane.own
            assert own.keys(a) == {"NSE_EQ|OWN0000001"} and own.keys(b) == {"NSE_EQ|OWN0000002"}

    run(go())


# ---- what may be added --------------------------------------------------------------------------
def test_only_a_share_or_an_index_the_contract_list_names_is_added(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            option = {**share(9), "symbol": "NIFTY29DEC2624000CE", "exchange": "NFO"}
            keyless = {**share(8), "instrument_key": None}
            forged = {**share(7), "instrument_key": "not a key"}
            _, cookie, _ = await on(world, share(1), option, keyless, forged)
            hits = (await world.get("/symbols?q=O", cookie))[0]
            assert hits == 400  # one letter is no search
            found = (await world.get("/symbols?q=OWN", cookie))[1]["data"]["hits"]
            assert [h["symbol"] for h in found] == ["OWN1"]  # nothing the feed could not follow
            for symbol, exchange in (("NIFTY29DEC2624000CE", "NFO"), ("NOSUCH", "NSE"),
                                     ("OWN8", "NSE"), ("OWN7", "NSE"), ("", "NSE"), (7, "NSE"),
                                     ("OWN1", "GLOBAL_INDEX")):  # fmt: skip
                status, answer = await world.post("/own_list", cookie, symbol=symbol,
                                                  exchange=exchange)  # fmt: skip
                assert (status, answer["message"]) == (400, words.WORDS["own_unknown"]), symbol

    run(go())


def test_the_list_is_small_and_the_write_itself_holds_the_limit(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            most = LIMITS["own_symbols"]
            _, cookie, _ = await on(world, *[share(n) for n in range(most + 3)])
            for n in range(most - 1):
                assert (await world.post("/own_list", cookie, symbol=f"OWN{n}",
                                         exchange="NSE"))[0] == 200  # fmt: skip
            both = await asyncio.gather(*(  # two phones of one member, at the same moment
                world.post("/own_list", cookie, symbol=f"OWN{n}", exchange="NSE")
                for n in (most, most + 1)))  # fmt: skip
            assert sorted(status for status, _ in both) == [200, 422]
            refused = next(answer for status, answer in both if status == 422)
            assert refused["message"] == words.WORDS["own_full"]
            assert str(most) in words.WORDS["own_full"]
            assert len((await world.get("/own_list", cookie))[1]["data"]["rows"]) == most

    run(go())


def test_a_write_needs_the_csrf_header_as_every_write_does(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie, _ = await on(world, share(1))
            for path in ("/own_list", "/own_list/remove"):
                status, answer = await world.post(path, cookie, csrf=False, symbol="OWN1",
                                                  exchange="NSE")  # fmt: skip
                assert (status, answer["code"]) == (403, "csrf")
            assert (await world.get("/own_list", cookie))[1]["data"]["rows"] == []

    run(go())


def test_searches_are_paced_and_the_same_words_are_asked_once(tmp_path, monkeypatch):
    monkeypatch.setattr(ownlist, "SEARCHES_A_MINUTE", 3)

    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie, _ = await on(world, share(1))
            for _ in range(5):
                assert (await world.get("/symbols?q=OWN", cookie))[0] == 200
            assert [op for op, _ in world.openalgo.part_calls].count("symbols") == 1
            for text in ("AA", "BB"):
                assert (await world.get(f"/symbols?q={text}", cookie))[0] == 200
            status, answer = await world.get("/symbols?q=CC", cookie)
            assert (status, answer["message"]) == (503, words.WORDS["search_busy"])
            world.openalgo.down = True
            world.plane.own._searched._asked.clear()
            status, answer = await world.get("/symbols?q=DD", cookie)
            assert (status, answer["message"]) == (503, words.WORDS["search_down"])
            world.openalgo.down = False
            world.openalgo.parts["symbols"] = lambda asked: {"loaded": False, "hits": []}
            status, answer = await world.get("/symbols?q=EE", cookie)
            assert (status, answer["message"]) == (503, words.WORDS["search_down"])

    run(go())


# ---- the socket ------------------------------------------------------------------------------------
def test_its_prices_come_over_the_socket_and_stop_when_it_is_switched_off(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            _, cookie, made = await on(world, share(1))
            await world.post("/own_list", cookie, symbol="OWN1", exchange="NSE")
            sock = await world.phone(cookie)
            await world.follow(sock, ("OWN1", "NSE"))
            taken = await next_of(sock, "subscribe", where=lambda m: m["status"] == "success")
            assert taken["symbols"] == [{"symbol": "OWN1", "exchange": "NSE"}]
            key = "NSE_EQ|OWN0000001"
            await until(lambda: any(key in (body or {}).get("keys", {})
                                    for body, _ in world.feed.claims()))  # fmt: skip
            async with asyncio.timeout(5):
                while True:  # the SUB may still be joining
                    world.feed.publish(key, frame(101.5))
                    await asyncio.sleep(0.05)
                    if world.plane.feed.ticks.get(key):
                        break
            tick = await next_of(sock, "market_data")
            assert (tick["symbol"], tick["data"]["ltp"]) == ("OWN1", 101.5)
            await world.switch_off(made)
            told = await next_of(sock, "subscribe", where=lambda m: m["status"] == "error")
            assert told["message"] == NOT_AVAILABLE and told["symbols"][0]["symbol"] == "OWN1"
            assert (await world.get("/own_list", cookie))[0] == 403
            await sock.close()

    run(go())


def test_a_switch_that_ends_by_the_clock_lets_the_symbols_go(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["symbols"] = book_of(share(1))
            await world.switch(mid, "own_list", "own", expires_at=world.clock() + 60_000)
            await world.post("/own_list", cookie, symbol="OWN1", exchange="NSE")
            own = world.plane.own
            assert own.keys(mid) == {"NSE_EQ|OWN0000001"}
            world.clock.at += 60_001
            assert own.keys(mid) == set() and own.known(mid)
            assert (await world.get("/own_list", cookie))[0] == 403
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["own_list"] is False
            # kept for later: nothing the member typed is lost with the switch
            count = await world.service.store.read(lambda tx: tx.count("own_symbol"))
            assert count == 1

    run(go())


def test_an_open_screen_lets_them_go_at_the_end_though_nobody_asks(tmp_path, monkeypatch):
    monkeypatch.setattr(switches, "LOOK_S", 0.02)

    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["symbols"] = book_of(share(1))
            await world.switch(mid, "own_list", "own", expires_at=world.clock() + 60_000)
            await world.post("/own_list", cookie, symbol="OWN1", exchange="NSE")
            sock = await world.phone(cookie)
            await world.follow(sock, ("OWN1", "NSE"))
            await next_of(sock, "subscribe", where=lambda m: m["status"] == "success")
            world.clock.at += 60_001
            told = await next_of(sock, "subscribe", where=lambda m: m["status"] == "error")
            assert told["symbols"] == [{"symbol": "OWN1", "exchange": "NSE"}]
            assert "NSE_EQ|OWN0000001" not in world.plane.dialect.by_key
            await sock.close()

    run(go())


def test_an_own_list_never_takes_a_place_from_what_the_owner_shares(tmp_path):
    """The feed's quota here holds the three indices and one symbol more. The own list's symbol
    was followed first; the shared list's gets the place, and the phone is told which row is not
    real-time."""

    async def go():
        async with PartsWorld(tmp_path, feed=True, max_claims=4) as world:
            mid, cookie, _ = await on(world, share(1))
            await world.post("/own_list", cookie, symbol="OWN1", exchange="NSE")
            world.openalgo.add(7, "Swing", [list_row(1)])
            world.openalgo.shared.add(("member", mid, 7))
            assert (await world.admin("share_set", kind="watchlist", ref="7", level="view",
                                      member_id=mid))[0] == 200  # fmt: skip
            await world.get("/watchlists", cookie)
            sock = await world.phone(cookie)
            await world.follow(sock, ("OWN1", "NSE"))
            await next_of(sock, "subscribe", where=lambda m: m["status"] == "success")
            await world.follow(sock, ("LIST1", "NSE"))
            told = await next_of(sock, "quotes", where=lambda m: m["capped"])
            assert told["capped"] == [{"symbol": "OWN1", "exchange": "NSE"}]
            await until(lambda: any("NSE_EQ|LIST0000001" in (body or {}).get("keys", {})
                                    for body, _ in world.feed.claims()))  # fmt: skip
            assert "NSE_EQ|OWN0000001" not in world.plane.feed.allocated
            await sock.close()

    run(go())


def test_a_change_of_a_switch_never_reads_the_books_without_the_members_mask(tmp_path):
    """The socket settles after a switch changes, which may read a member's books: always as the
    member is, never as a bare id whose privacy is not known (its answer would be kept)."""

    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie, made = await on(world, share(1), privacy=VIEWER)
            sock = await world.phone(cookie)
            await world.follow(sock, ("OWN1", "NSE"))
            await until(lambda: any(op == "upstox_book" for op, _, _ in world.portfolio.calls))
            await world.switch_off(made)
            await asyncio.sleep(0.05)
            mask = privacy.wire(privacy.mask_for({"privacy": VIEWER}))
            seen = [args.get("mask") for op, _, args in world.portfolio.calls if "book" in op]
            assert seen and all(got == mask for got in seen)
            await sock.close()

    run(go())


# ---- the switches ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("fields", "field"),
    [
        ({"ref": "other"}, "ref"),
        ({"ref": "7"}, "ref"),
        ({"level": "restricted"}, "level"),  # an own list has no figure to hold back
        ({"member_id": None}, "member_id"),  # every member
        ({"member_id": None, "role": "viewer"}, "member_id"),
    ],
)
def test_a_switch_is_one_members_with_a_ref_and_a_level_the_contract_names(tmp_path, fields, field):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _ = await world.member()
            args = {"kind": "own_list", "ref": "own", "level": "view", "member_id": mid, **fields}
            status, answer = await world.admin("share_set", **args)
            assert (status, answer["code"], answer["field"]) == (400, "invalid", field)
            assert (await world.admin("share_list"))[1]["data"] == []

    run(go())


def test_a_switch_is_listed_audited_and_changed_by_version(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _, made = await on(world, share(1))
            assert_shape(made, "Share")
            listed = (await world.admin("share_list"))[1]["data"]
            assert listed == [made]  # OpenAlgo's note forgets what this list does not name
            assert (await world.admin("share_remove", id=made["id"], version=9))[0] == 409
            await world.switch_off(made)
            kinds = await world.service.store.read(
                lambda tx: [(r["kind"], r["member_id"], r["detail"]["kind"])
                            for r in tx.rows("audit", "id") if "share" in r["kind"]])  # fmt: skip
            assert kinds == [("share_set", mid, "own_list"), ("share_removed", mid, "own_list")]

    run(go())


def test_a_removed_members_own_list_goes_with_them(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie, _ = await on(world, share(1))
            other, cookie_b = await world.member()
            await world.switch(other, "own_list", "own")
            for each in (cookie, cookie_b):
                await world.post("/own_list", each, symbol="OWN1", exchange="NSE")
            card = next(m for m in (await world.admin("member_list"))[1]["data"] if m["id"] == mid)
            status, _ = await world.admin("member_remove", id=mid, version=card["version"])
            assert status == 200
            left = await world.service.store.read(
                lambda tx: [r["member_id"] for r in tx.rows("own_symbol")])  # fmt: skip
            assert left == [other]

    run(go())


def test_the_switches_read_less_when_the_store_cannot_be_read(tmp_path):
    from sudarshan.family.errors import StoreError

    class Broken:
        def __init__(self):
            self.rows, self.fail = {"own_list": {"own": ("view", None)}}, False

        async def read(self, fn):
            if self.fail:
                raise StoreError("disk")
            return self.rows

    async def go():
        store, told = Broken(), []
        made = switches.Switches(store, clock=lambda: 1_000)
        made.on_change.append(told.append)
        assert not made.known(1) and made.kept(1) == {}
        assert await made.read(1) == {"own_list": {"own": "view"}}
        assert made.on(1, "own_list") and told == []  # the first read is no change
        store.fail = True
        await made.changed()
        assert not made.on(1, "own_list") and told == [1]

    asyncio.run(go())


def test_the_childs_switch_is_as_the_owner_set_it(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie, _ = await on(world, share(1), privacy=CHILD)
            status, made = await world.post("/own_list", cookie, symbol="OWN1", exchange="NSE")
            assert status == 200 and names_in(made["data"]) == {"rows", "most", "symbol",
                                                               "exchange", "name"}  # fmt: skip

    run(go())


@pytest.mark.parametrize("language", sorted(words.IN_LANGUAGE))
def test_a_member_is_refused_in_their_own_language(tmp_path, language):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie, _ = await on(world, share(1))
            card = next(m for m in (await world.admin("member_list"))[1]["data"] if m["id"] == mid)
            status, _ = await world.admin("member_update", id=mid, version=card["version"],
                                          language=language)  # fmt: skip
            assert status == 200
            _, answer = await world.get("/symbols?q=O", cookie)
            assert answer["message"] == words.IN_LANGUAGE[language]["search_short"]
            _, answer = await world.post("/own_list", cookie, symbol="NOSUCH", exchange="NSE")
            assert answer["message"] == words.IN_LANGUAGE[language]["own_unknown"]

    run(go())


def test_the_sentences_name_the_next_step():
    for key in ("own_full", "own_unknown", "search_short", "search_down", "search_busy"):
        text = contract.WORD_KEYS and words.WORDS[key]
        assert text.endswith(".") and text.count(".") <= 2 and json.dumps(text)
