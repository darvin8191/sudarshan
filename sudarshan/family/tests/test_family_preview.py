"""D33 (v0.28.0): the owner looks at what one member sees (``preview.py``). It is what that member's
own phone is answered, screen by screen, and it is a look and nothing else: each way it could be
more than that is held here by a test that fails when its guard is taken out (the README's list).
"""

from __future__ import annotations

import asyncio
import json

import pytest
from family_net import ask, sealed
from family_partskit import PartsWorld, next_of, until
from family_planekit import CHILD, VIEWER, holding, list_row, ok, position
from family_shapes import assert_shape
from family_testkit import close

from sudarshan.family import contract, preview, words
from sudarshan.family.listener import Response
from sudarshan.family.partread import READS_A_MINUTE

AT = 1_763_265_600_000
FUNDS = {**VIEWER, "funds": True}
#: every look with the path the member's own phone asks for it, and what it carries
LOOKS = {
    "me": ("/me", {}), "market": ("/market", {}), "summary": ("/summary", {}),
    "book": ("/books/positions", {"part": "positions"}), "portfolio": ("/portfolio", {}),
    "portfolio_tab": ("/portfolio/tabs/4", {"id": 4}), "watchlists": ("/watchlists", {}),
    "watchlist": ("/watchlists/7", {"id": 7}), "own_list": ("/own_list", {}),
    "chart": ("/chart?symbol=SYNTH1&exchange=NSE&span=day",
              {"symbol": "SYNTH1", "exchange": "NSE", "span": "day"}),
    "scans": ("/scans", {}), "scan": ("/scans/7", {"id": 7}),
    "journal": ("/journal?period=week", {"period": "week"}), "goals": ("/goals", {}),
    "regime": ("/regime", {}), "household": ("/household", {}),
}  # fmt: skip
MORE_BOOKS = [("book", f"/books/{part}", {"part": part}) for part in contract.BOOK_PARTS[1:]]


def run(coro):
    try:
        return asyncio.run(coro)
    finally:
        close(None)


def portfolio_of(world: PartsWorld):
    """The portfolio's answers, each carrying whose it is, so that a mix-up is a difference (a
    share's own name is the market's, and the same for every member)."""

    def answer(op: str, member_id: int, args: dict):
        mine = f"OF-{member_id}"
        rows = {
            "positions": [{**position(1), "whose": mine}],
            "holdings": [{**holding(1), "whose": mine}],
            "orders": [{"order_id": "1", "symbol": mine}],
            "trades": [{"trade_id": "1", "symbol": mine}],
            "funds": {"available_paise": 5_000 * member_id, "groups": []},
        }
        if op == "upstox_book":
            view = {"state": "ok", "read_at": world.clock(), "note": None}
            return ok({part: {**view, "data": rows[part]} for part in args["parts"]})
        tab = {"tab_id": 4, "name": mine, "kind": "upstox", "level": "view", "expires_at": None}
        if op == "shares_for_viewer":
            return ok({"tabs": [tab], "hides": [], "member": str(member_id)})
        worth = {"totals": {"value_paise": 7_000 * member_id, "overall_gain_paise": 5}}
        if op == "summary":
            return ok({"entries": [{"tab": {"id": 4, "name": mine}, "live": worth}]})
        assert (op, args["id"]) == ("tab_get", 4)
        return ok({"tab": {"id": 4, "name": mine}, "live": worth, "rows": []})

    return answer


def parts_of(world: PartsWorld) -> None:
    """OpenAlgo's parts, each carrying whose it is too."""
    doors = world.openalgo.parts
    run_ = {"at": AT, "candle": "10:15 to 10:30", "matches": 1, "entered": 0, "exited": 0,
            "not_checked": 0}  # fmt: skip
    doors["scans"] = lambda m: {"state": "ok", "scans": [
        {"id": 7, "name": f"OF-{m['member_id']}", "where": "F&O", "active": True, "run": run_}]}  # fmt: skip
    doors["scan"] = lambda m: {
        "state": "ok", "rows": [], "not_checked": {"count": 0, "groups": []},
        "scan": {"id": m["id"], "name": f"OF-{m['member_id']}", "where": "F&O", "active": True,
                 "run": run_}}  # fmt: skip
    doors["journal"] = lambda m: {
        "state": "ok", "days": [], "totals": {"trades": m["member_id"], "won": 1, "lost": 0,
                                              "flat": 0, "won_percent": 50.0},
        "money": None}  # fmt: skip

    def goals(m: dict) -> dict:  # cut by OpenAlgo's own note of the level, as the real one does
        full = world.openalgo.switched[(m["member_id"], "goal", "3")] == "view"
        worth = {"percent": 42.2, "value_paise": 100, "target_paise": 200, "monthly_paise": 5}
        return {"state": "ok", "goals": [
            {"id": 3, "name": f"OF-{m['member_id']}", "name_alt": None, "target_day": 20301231,
             "months_left": 48, "on_track": True, "problem": False, "partial": False,
             **(worth if full else dict.fromkeys(worth))}]}  # fmt: skip

    doors["goals"] = goals
    doors["regime"] = lambda m: {"state": "ok", "fresh": "fresh", "read_at": AT, "rows": [
        {"instrument": "NIFTY", "label": "Trending up", "bias": "bull", "quality": "ok",
         "since": AT, "as_of": AT}]}  # fmt: skip
    doors["household"] = lambda m: {"state": "ok", "day": 20261224, "with_cash": False,
                                    "total_paise": 9_000 * m["member_id"]}  # fmt: skip


SWITCHES = (("own_list", "own", "view"), ("chart", "prices", "view"), ("scan", "7", "view"),
            ("journal", "trades", "view"), ("goal", "3", "view"), ("regime", "market", "view"),
            ("household", "total", "view"), ("chain", "NIFTY", "view"))  # fmt: skip


async def seat(world: PartsWorld, privacy: dict, *, switched: bool = True, lists: bool = True,
               **more) -> tuple[int, str]:  # fmt: skip
    """A member on a phone with their own shares: everything on, or nothing."""
    mid, cookie = await world.member(privacy, **more)
    await world.service.store.write(
        lambda tx: tx.update("member", {"id": mid}, {"handle": f"member_{mid}"})
    )
    world.portfolio.answer = portfolio_of(world)
    parts_of(world)
    world.openalgo.add(7, "Banks", [list_row(1), list_row(2)])
    if lists:
        world.openalgo.shared.add(("member", mid, 7))
        status, answer = await world.admin("share_set", kind="watchlist", ref="7", level="view",
                                           member_id=mid)  # fmt: skip
        assert status == 200, answer
    for kind, ref, level in SWITCHES if switched else ():
        await world.switch(mid, kind, ref, level)
    return mid, cookie


async def look(world: PartsWorld, member_id: int, op: str, given: dict | None = None):
    more = {"args": json.dumps(given)} if given else {}
    return await world.admin("preview", member_id=member_id, look=op, **more)


async def same(world: PartsWorld, mid: int, cookie: str, op: str, path: str, given: dict) -> None:
    status, seen = await look(world, mid, op, given)
    own_status, own = await world.get(path, cookie)
    assert (status, op) == (own_status, op), (seen, own)
    if status != 200:
        assert (seen["code"], seen["message"]) == (own["code"], own["message"]), op
        return
    assert seen["data"]["member_id"] == mid
    assert_shape(seen["data"], "Preview")
    mine, theirs = own["data"], seen["data"]["data"]
    if op == "me":  # everything but the phone it is on
        assert {k: v for k, v in mine.items() if k not in ("device", "expires_at")} == {
            k: v for k, v in theirs.items() if k not in ("device", "expires_at")}  # fmt: skip
        assert_shape(theirs, "Me")
        return
    assert theirs == mine, op


# ---- it is what the member's own phone is answered ---------------------------------------------------
@pytest.mark.parametrize(
    ("privacy", "more"),
    [(VIEWER, {}), (FUNDS, {}), (CHILD, {"role": "child"}), (VIEWER, {"switched": False}),
     (VIEWER, {"lists": False})],
    ids=["a viewer", "with funds", "a child", "nothing switched on", "no list"],
)  # fmt: skip
def test_every_look_is_what_the_members_own_phone_is_answered(tmp_path, privacy, more):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await seat(world, privacy, **more)
            for op, (path, given) in LOOKS.items():
                await same(world, mid, cookie, op, path, given)
            for op, path, given in MORE_BOOKS:
                await same(world, mid, cookie, op, path, given)
            # and a refusal is said as it is to them, in their own language
            await world.service.store.write(
                lambda tx: tx.update("member", {"id": mid}, {"language": "gu"})
            )
            for op, path, given in (("scan", "/scans/9", {"id": 9}), ("book", "/books/x", {"part": "x"}),
                                    ("watchlist", "/watchlists/99", {"id": 99})):  # fmt: skip
                await same(world, mid, cookie, op, path, given)

    run(go())


def test_the_looks_are_a_closed_list_of_reads_and_what_is_left_out_is_named(tmp_path):
    """A new viewer read is a decision: it is in ``PREVIEW_OPS`` or in this list."""
    ops = {op.name: op for op in contract.VIEWER_OPS}
    for name in contract.PREVIEW_OPS:
        assert (ops[name].method, ops[name].auth) == ("GET", "session"), name
    left = {op.name for op in contract.VIEWER_OPS if op.method == "GET" and op.auth == "session"}
    assert left - set(contract.PREVIEW_OPS) == {
        "devices",
        "settings",
        "push_key",
        "symbols",
        "chain",
    }
    assert set(LOOKS) == set(contract.PREVIEW_OPS)

    async def go():
        async with PartsWorld(tmp_path) as world:
            viewing = preview.Viewing(world.plane, world.service, 1)
            assert set(viewing.screens) == set(contract.PREVIEW_OPS)  # no handler it cannot ask
            await viewing.close()

    run(go())


# ---- guard 1: a viewer reaching it ------------------------------------------------------------------
def test_nothing_a_family_phone_carries_reaches_it(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await seat(world, VIEWER)
            assert (await world.get("/preview", cookie))[0] == 404  # it is no viewer route
            door, admin = f"{contract.ADMIN_PREFIX}preview", world.service.keys.admin
            seal = {"member_id": mid, "look": "me"}
            for body, headers in (
                (b"{}", {"Cookie": cookie}),  # the member's session, no seal
                (sealed(world.service.keys.nudge, "preview", **seal), {}),  # another door's key
                (sealed(admin, "preview", principal=f"viewer:{mid}", **seal), {}),
                (sealed(admin, "member_list", **seal), {}),  # another op's seal
            ):
                status, _, answer = await ask(world.port, "POST", door, body=body, headers=headers)
                assert (status, answer["code"]) == (403, "forbidden")
            status, _, _ = await ask(world.port, "POST", door, body=sealed(admin, "preview", **seal),
                                     headers={"X-Forwarded-For": "203.0.113.9"})  # fmt: skip
            assert status == 404  # nothing that came through nginx
            assert world.portfolio.calls == []

    run(go())


# ---- guards 2 and 4: a session made, a visit counted, the member's phone moved ----------------------
async def tables(world: PartsWorld) -> dict:
    def read(tx):
        names = [r[0] for r in tx.conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]  # fmt: skip
        return {n: [tuple(r) for r in tx.conn.exec_driver_sql(f'SELECT * FROM "{n}"')]  # noqa: S608
                for n in names}  # fmt: skip

    return await world.service.store.read(read)


def live_of(world: PartsWorld) -> str:
    """Everything the service holds for the member's own phone, as text."""
    plane = world.plane
    return repr((plane.books.memory, plane.books.shared, plane.lists.seen, plane.scans._open,
                 plane.own.rows, plane.chains.keys(1), plane.dialect.by_key, plane.switches._rows,
                 plane.scans.reader._kept, plane.scans.reader.pace._asked, plane.charts._asked,
                 sorted(world.service.registry.sessions())))  # fmt: skip


def test_a_look_leaves_one_line_of_the_audit_and_nothing_else(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await seat(world, FUNDS)
            await world.get("/me", cookie)
            world.clock.at += 5 * 60_000  # a session looked at now would be touched
            before, live = await tables(world), live_of(world)
            for op, (_, given) in LOOKS.items():
                status, answer = await look(world, mid, op, given)
                assert status == 200, (op, answer)
                assert "Set-Cookie" not in str(answer) and contract.COOKIE not in str(answer)
            after = await tables(world)
            assert live_of(world) == live
            lines = after.pop("audit")
            assert len(lines) == len(before.pop("audit")) + 1
            for each in (before, after):  # the market's names for its symbols, nobody's own
                each.pop("symbol_map")
            assert after == before and len(before["viewer_session"]) == 1
            (line,) = (await world.admin("audit_list", kind="previewed"))[1]["data"]["lines"]
            assert (line["actor"], line["member_id"], line["device"]) == ("owner", mid, None)

    run(go())


def test_one_line_a_viewing_and_a_new_one_after_ten_minutes_without_a_look(tmp_path):
    async def lines(world):
        return len((await world.admin("audit_list", kind="previewed"))[1]["data"]["lines"])

    async def go():
        async with PartsWorld(tmp_path) as world:
            first, _ = await seat(world, VIEWER)
            second, _ = await seat(world, VIEWER)
            await asyncio.gather(*(look(world, first, op) for op in ("me", "goals", "scans")))
            assert await lines(world) == 1
            for _ in range(3):  # it stays one while it is looked at
                world.clock.at += preview.VIEWING_MS - 1
                await look(world, first, "me")
            assert await lines(world) == 1
            await look(world, second, "me")
            assert await lines(world) == 2
            world.clock.at += preview.VIEWING_MS
            await look(world, first, "me")
            assert await lines(world) == 3

    run(go())


def test_what_a_viewing_read_is_forgotten_with_it_though_nobody_looks_again(tmp_path, monkeypatch):
    monkeypatch.setattr(preview, "SWEEP_S", 0.01)

    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _ = await seat(world, VIEWER)
            await look(world, mid, "book", {"part": "positions"})
            kept = world.service.doors.ops["preview"].__self__._open
            await asyncio.sleep(0.1)
            assert set(kept) == {mid}  # it is still looked at
            world.clock.at += preview.VIEWING_MS
            await until(lambda: not kept)

    run(go())


def test_without_its_line_there_is_no_answer_and_nothing_is_asked(tmp_path, monkeypatch):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _ = await seat(world, VIEWER)

            def full(*args, **kwargs):
                raise preview.FamilyError("failed")

            monkeypatch.setattr(preview.audit, "record", full)
            status, answer = await look(world, mid, "book", {"part": "positions"})
            assert (status, answer["code"]) == (500, "failed") and "data" not in answer
            assert world.portfolio.calls == []

    run(go())


def test_looking_takes_nothing_from_the_members_own_pace_and_tells_their_phone_nothing(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await seat(world, VIEWER)
            sock = await world.phone(cookie)
            try:
                await next_of(sock, "feed_state")
                refused = 0
                for _ in range(preview.LOOKS_A_MINUTE + 5):  # past its own pace it is told to wait
                    world.clock.at += 21_000  # past what a part is kept, so each look is a read
                    status, answer = await look(world, mid, "goals")
                    refused += status == 503 and answer["message"] == words.say("part_busy")
                assert refused >= 5
                for part in ("positions", "holdings", "funds"):
                    await look(world, mid, "book", {"part": part})
                for _ in range(READS_A_MINUTE):
                    world.clock.at += 21_000
                    assert (await world.get("/goals", cookie))[0] == 200
                await sock.send(json.dumps({"action": "authenticate"}))
                heard = []
                while "auth" not in heard:  # everything it was sent since the first look
                    heard.append(json.loads(await asyncio.wait_for(sock.recv(), 5))["type"])
                assert set(heard) <= {"auth", "feed_state"}, heard  # no book, no price
            finally:
                await sock.close()

    run(go())


# ---- guard 3: a write passed on ---------------------------------------------------------------------
@pytest.mark.parametrize(
    "op", [op.name for op in contract.VIEWER_OPS if op.name not in contract.PREVIEW_OPS]
)
def test_every_other_op_is_refused_in_words_and_reaches_nothing(tmp_path, op):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _ = await seat(world, VIEWER)
            before = await tables(world)
            given = {"symbol": "HIT1", "exchange": "NSE", "id": "x", "version": 1, "index": "NIFTY"}
            status, answer = await look(world, mid, op, given)
            assert (status, answer["code"]) == (403, "forbidden")
            assert answer["message"] == words.say("preview_only")
            assert await tables(world) == before  # not even a line: nothing was looked at
            assert world.portfolio.calls == [] and world.openalgo.part_calls == []

    run(go())


# ---- guard 5: one member's data shown as another's --------------------------------------------------
def test_two_members_looked_at_side_by_side_are_each_their_own(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            seated = [await seat(world, FUNDS), await seat(world, CHILD, role="child"),
                      await seat(world, VIEWER, switched=False)]  # fmt: skip
            asked = [(mid, cookie, op) for op in LOOKS for mid, cookie in seated]
            answers = await asyncio.gather(*(look(world, mid, op, LOOKS[op][1])
                                             for mid, _, op in asked))  # fmt: skip
            for (mid, cookie, op), (status, seen) in zip(asked, answers, strict=True):
                own_status, own = await world.get(LOOKS[op][0], cookie)
                assert status == own_status, (op, seen, own)
                if status != 200:
                    assert seen["code"] == own["code"]
                    continue
                assert seen["data"]["member_id"] == mid
                others = [f"OF-{m}" for m, _ in seated if m != mid]
                assert not [o for o in others if o in json.dumps(seen["data"]["data"])], op
                if op != "me":
                    assert seen["data"]["data"] == own["data"], op

    run(go())


# ---- as the member stands now -----------------------------------------------------------------------
def test_what_the_owner_changes_is_so_in_the_next_look(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _ = await seat(world, VIEWER, switched=False)

            async def worth():
                (goal,) = (await look(world, mid, "goals"))[1]["data"]["data"]["goals"]
                return goal["value_paise"]

            goal = await world.switch(mid, "goal", "3", "restricted")
            assert await worth() is None
            goal = await world.switch(mid, "goal", "3", "view", version=goal["version"])
            assert await worth() == 100  # not what was read at the level before
            await world.switch(mid, "goal", "3", "restricted", version=goal["version"])
            assert await worth() is None
            assert [x["id"] for x in (await look(world, mid, "watchlists"))[1]["data"]["data"]] == [
                7
            ]
            (share,) = [s for s in (await world.admin("share_list"))[1]["data"]
                        if s["kind"] == "watchlist"]  # fmt: skip
            await world.admin("share_remove", id=share["id"], version=share["version"])
            world.openalgo.shared.clear()
            assert (await look(world, mid, "watchlists"))[1]["data"]["data"] == []
            await world.service.store.write(
                lambda tx: tx.update("member", {"id": mid}, {"privacy": CHILD})
            )
            book = (await look(world, mid, "book", {"part": "positions"}))[1]["data"]["data"]
            assert "pnl_paise" not in str(book) and "pnl" in book["hidden"]

    run(go())


@pytest.mark.parametrize(
    "payload", [{"status": "success"}, {"status": "success", "data": None}, []]
)
def test_an_answer_without_data_is_said_in_words_and_never_raised(tmp_path, payload):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _ = await seat(world, VIEWER)
            await look(world, mid, "me")

            async def empty(*args):
                return Response(200, payload)

            viewing = world.service.doors.ops["preview"].__self__._open[mid]
            viewing.screens["goals"] = empty
            status, answer = await look(world, mid, "goals")
            assert (status, answer["code"]) == (500, "failed")
            assert answer["message"] == words.say("failed")

    run(go())


def test_a_member_who_has_not_joined_can_be_looked_at_and_one_who_sees_nothing_can_not(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _ = await seat(world, VIEWER)

            async def as_(status: str):
                await world.service.store.write(
                    lambda tx: tx.update("member", {"id": mid}, {"status": status})
                )
                return await look(world, mid, "me")

            assert (await as_("invited"))[0] == 200
            status, answer = await as_("suspended")
            assert (status, answer["message"]) == (403, words.say("preview_suspended"))
            for status, answer in (await as_("removed"), await look(world, 99, "me")):
                assert (status, answer["message"]) == (404, words.say("member_gone"))
            for wrong in ({"member_id": 0, "look": "me"}, {"member_id": True, "look": "me"},
                          {"member_id": mid, "look": "me", "args": "[1]"},
                          {"member_id": mid, "look": "scan", "args": '{"id": {"a": 1}}'},
                          {"member_id": mid, "look": "scan", "args": "{" * 1_001}):  # fmt: skip
                assert (await world.admin("preview", **wrong))[0] == 400, wrong

    run(go())
