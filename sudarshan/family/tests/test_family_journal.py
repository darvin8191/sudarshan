"""M14.9, M16.14 (v0.27.0): the journal and one day's report for a member. Counts without money
unless the owner switched the money on for that member, and each hidden figure stays hidden
whichever half forgot to hide it.
"""

from __future__ import annotations

import asyncio

import pytest
from family_partskit import PartsWorld
from family_planekit import CHILD, VIEWER
from family_shapes import assert_shape, names_in
from family_testkit import close

from sudarshan.family import privacy, words
from sudarshan.family.journal import day_of, shown

DAY = 20261116


def run(coro):
    try:
        return asyncio.run(coro)
    finally:
        close(None)


def answer(asked: dict | None = None, **over) -> dict:
    """A publisher that sends everything it has, whatever the member's level: the service must
    still hold back what its own row and the member's mask say."""
    return {"state": "ok",
            "totals": {"trades": 7, "won": 4, "lost": 2, "flat": 1, "won_percent": 66.67, "best": 9},
            "money": {"net_paise": 123_456, "gross_paise": 130_000, "charges_paise": 6_544,
                      "charges_estimated": True, "charges_missing": 2, "largest_win_paise": 99_000},
            "days": [{"day": DAY, "trades": 3, "won": 2, "net_paise": 50_000, "symbols": ["X"]},
                     {"day": 20261117, "trades": 4, "won": 2, "net_paise": 73_456}], **over}  # fmt: skip


async def on(world: PartsWorld, level: str, privacy: dict | None = None):
    mid, cookie = await world.member(privacy)
    world.openalgo.parts["journal"] = answer
    made = await world.switch(mid, "journal", "trades", level)
    return mid, cookie, made


def test_off_until_switched_on_and_then_counts_without_money(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["journal"] = answer
            status, said = await world.get("/journal", cookie)
            assert (status, said["code"]) == (403, "not_shared")
            assert world.openalgo.part_calls == []
            await world.switch(mid, "journal", "trades", "restricted")
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["journal"] == "counts"
            view = (await world.get("/journal?period=week", cookie))[1]["data"]
            assert_shape(view, "JournalView")
            assert view["totals"] == {"trades": 7, "won": 4, "lost": 2, "flat": 1,
                                      "won_percent": 66.67}  # fmt: skip
            # the publisher sent money by mistake: it stops here
            assert view["money"] is None and {d["net_paise"] for d in view["days"]} == {None}
            assert "123456" not in str(view) and "50000" not in str(view)
            assert not names_in(view) & {"best", "largest_win_paise", "symbols"}

    run(go())


def test_the_money_is_a_second_switch_and_goes_again_at_once(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie, made = await on(world, "view")
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["journal"] == "money"
            view = (await world.get("/journal", cookie))[1]["data"]
            assert view["money"] == {"net_paise": 123_456, "gross_paise": 130_000,
                                     "charges_paise": 6_544, "charges_estimated": True,
                                     "charges_missing": 2}  # fmt: skip
            assert view["days"][0] == {"day": DAY, "trades": 3, "won": 2, "net_paise": 50_000}
            status, changed = await world.admin(
                "share_set", kind="journal", ref="trades", level="restricted",
                member_id=made["member_id"], version=made["version"])  # fmt: skip
            assert status == 200 and changed["data"]["level"] == "restricted"
            view = (await world.get("/journal", cookie))[1]["data"]  # inside the 20 seconds kept
            assert view["money"] is None and view["days"][0]["net_paise"] is None

    run(go())


@pytest.mark.parametrize(
    ("mask", "trades", "won", "hidden"),
    [
        (VIEWER, 7, 4, []),
        ({**VIEWER, "pnl": False}, 7, None, ["pnl"]),
        ({**VIEWER, "qty": False}, 7, None, ["pnl"]),  # hiding quantities hides P&L (Y24)
        # Orders hidden: won, lost and even add up to the number of trades, so they go too
        ({**VIEWER, "orders": False}, None, None, ["orders"]),
        (CHILD, None, None, ["pnl", "orders"]),
        ({"funds": True}, None, None, ["pnl", "orders"]),  # a choice never made hides
    ],
    ids=["all shown", "P&L hidden", "quantities hidden", "orders hidden", "a child", "no choices"],
)
def test_the_members_own_mask_comes_on_top_even_of_the_money_switch(
    trades, won, mask, hidden, tmp_path
):
    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie, _ = await on(world, "view", mask)
            view = (await world.get("/journal", cookie))[1]["data"]
            assert_shape(view, "JournalView")
            assert (view["totals"]["trades"], view["totals"]["won"]) == (trades, won)
            assert view["hidden"] == hidden
            if "pnl" in hidden:
                assert view["money"] is None and view["totals"]["won_percent"] is None
                assert all(d["net_paise"] is None and d["won"] is None for d in view["days"])
            if hidden == ["pnl", "orders"]:
                assert view["days"] == []  # not even which days were traded
            if hidden == ["orders"]:
                totals, money = view["totals"], view["money"]
                assert {totals[n] for n in ("trades", "won", "lost", "flat")} == {None}
                assert totals["won_percent"] == 67.0  # a whole percent: 66.67 narrows the count
                assert money["net_paise"] == 123_456 and money["charges_missing"] is None
                assert all(d["trades"] is None and d["won"] is None for d in view["days"])
                assert all(d["net_paise"] is not None for d in view["days"])

    run(go())


def test_a_day_is_asked_for_by_its_date_and_a_period_by_its_name(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie, _ = await on(world, "restricted")
            view = (await world.get(f"/journal?day={DAY}", cookie))[1]["data"]
            assert (view["day"], view["period"]) == (DAY, None)
            assert (await world.get("/journal", cookie))[1]["data"]["period"] == "month"
            asked = [{k: v for k, v in a.items() if k not in ("member_id", "role")}
                     for _, a in world.openalgo.part_calls]  # fmt: skip
            assert asked == [{"day": DAY}, {"period": "month"}]
            for bad in (
                "period=all",
                "day=20261340",
                "day=today",
                f"day={DAY}&period=week",
                "day=1",
            ):
                assert (await world.get(f"/journal?{bad}", cookie))[0] == 400, bad

    run(go())


@pytest.mark.parametrize("state", ["off", "down"])
def test_the_journal_off_or_silent_is_a_state(tmp_path, state):
    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie, _ = await on(world, "view")
            world.openalgo.parts["journal"] = lambda asked: {"state": state, "totals": None,
                                                             "money": None, "days": []}  # fmt: skip
            view = (await world.get("/journal", cookie))[1]["data"]
            assert_shape(view, "JournalView")
            assert (view["state"], view["totals"], view["days"]) == (state, None, [])
            world.openalgo.down = True
            world.clock.at += 20_000
            status, said = await world.get("/journal", cookie)
            assert (status, said["message"]) == (503, words.WORDS["journal_down"])

    run(go())


def test_no_figure_of_it_is_written_to_the_store(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            _, cookie, _ = await on(world, "view")
            assert (await world.get("/journal", cookie))[1]["data"]["money"] is not None
            await world.get(f"/journal?day={DAY}", cookie)
        for path in tmp_path.rglob("family.db*"):
            raw = path.read_bytes()
            assert b"123456" not in raw and b"net_paise" not in raw, path.name

    run(go())


def test_money_that_is_not_whole_is_no_money_and_a_figure_is_never_a_guess():
    for cash in (None, {}, {"net_paise": 1.5, "gross_paise": 1, "charges_paise": 1},
                 {"net_paise": None, "gross_paise": 1, "charges_paise": 1}):  # fmt: skip
        assert shown(answer(money=cash), money=True, hidden=())["money"] is None
    odd = shown(
        answer(totals={"trades": -1, "won": True, "won_percent": 140}), money=True, hidden=()
    )
    assert set(odd["totals"].values()) == {None}
    assert shown({}, money=True, hidden=()) == {"totals": None, "money": None, "days": []}
    assert day_of("20261116") == day_of(DAY) == DAY
    assert [day_of(x) for x in ("2026111", "20260230", None, 1.0, "2026-11-16")] == [None] * 5


def test_with_orders_hidden_nothing_gives_the_number_of_trades_away():
    """Family review of v0.27.0, finding 4: won + lost + even were sent with the number of trades
    hidden, and they are that number. Fails on the old code: 21 + 14 + 2."""
    data = {"state": "ok",
            "totals": {"trades": 37, "won": 21, "lost": 14, "flat": 2, "won_percent": 60.0},
            "money": None,
            "days": [{"day": DAY, "trades": 5, "won": 3, "net_paise": None}]}  # fmt: skip
    hidden = privacy.hidden_categories({**VIEWER, "orders": False})
    out = shown(data, money=False, hidden=hidden)
    assert out["totals"] == {"trades": None, "won": None, "lost": None, "flat": None,
                             "won_percent": 60.0}  # fmt: skip
    assert out["days"] == []  # a day with no money shown has nothing left to say
    figures = [v for v in out["totals"].values() if type(v) is int]
    assert figures == [] and "37" not in str(out) and "21" not in str(out)
