"""M7.41 (v0.28.0): the household's net worth one member is given. Off until switched on; one
figure at a close and never its parts; nothing of it can give away what their privacy hides."""

from __future__ import annotations

import asyncio
import random

import pytest
from family_partskit import PartsWorld
from family_planekit import CHILD, VIEWER
from family_shapes import assert_shape, names_in
from family_testkit import close

from sudarshan.family import partmask, words
from sudarshan.family.publish import Grant, NotShared, household, ring

DAY = 20261224


def run(coro):
    try:
        return asyncio.run(coro)
    finally:
        close(None)


def part(key: str, paise: int, name: str = "a tab") -> dict:
    return {"key": key, "tab_id": None if key != "tab" else 4, "name": name, "net_paise": paise}


def closing(*parts: dict, day: int | None = DAY) -> dict:
    return {"day": day, "net_paise": sum(p["net_paise"] for p in parts), "parts": list(parts)}


def grant(*hidden: str, on: bool = True) -> Grant:
    return Grant(7, "viewer", {"household": {"total": "view"}} if on else {}, frozenset(hidden))


@pytest.fixture
def portfolio(monkeypatch):
    kept = {"answer": closing(part("shares", 30_000), part("cash", 5_000), part("tab", 65_000))}

    def ask(name, op, args=None):
        assert (name, op) == ("portfolio", "networth_close")
        if isinstance(kept["answer"], Exception):
            raise kept["answer"]
        return kept["answer"]

    monkeypatch.setattr(household.ring, "ask", ask)
    return kept


# ---- OpenAlgo's half -------------------------------------------------------------------------------
def test_the_publisher_answers_one_figure_and_only_on_the_note(portfolio):
    assert household.answer({}, grant()) == {
        "state": "ok", "day": DAY, "total_paise": 100_000, "with_cash": True}  # fmt: skip
    with pytest.raises(NotShared):
        household.answer({}, grant(on=False))


def test_the_cash_comes_out_while_the_funds_are_hidden(portfolio):
    assert household.answer({}, grant("funds")) == {
        "state": "ok", "day": DAY, "total_paise": 95_000, "with_cash": False}  # fmt: skip
    # no part named cash, or two of them: it cannot be taken out, so there is no figure
    for parts in ([part("shares", 1)], [part("cash", 1), part("cash", 2)]):
        portfolio["answer"] = closing(*parts)
        found = household.answer({}, grant("funds"))
        assert (found["day"], found["total_paise"]) == (None, None)


def test_what_is_hidden_does_not_change_the_answer_whatever_it_is_worth(portfolio):
    """Non-interference: a member cannot tell two households apart by a figure hidden from them."""
    draw = random.Random(41)
    for _ in range(200):
        tab, shares = draw.randint(-(10**9), 10**9), draw.randint(0, 10**9)
        answers = {"funds": set(), "pnl": set()}
        for _ in range(3):
            cash = part("cash", draw.randint(-(10**8), 10**9))
            portfolio["answer"] = closing(part("shares", shares), cash, part("tab", tab))
            answers["funds"].add(str(household.answer({}, grant("funds"))))
            portfolio["answer"] = closing(part("shares", draw.randint(0, 10**9)), cash)
            answers["pnl"].add(str(household.answer({}, grant("pnl"))))
        assert len(answers["funds"]) == 1 and len(answers["pnl"]) == 1


def test_no_name_no_part_and_no_earlier_day_leaves_with_it(portfolio):
    portfolio["answer"]["earlier"] = [[20261223, 1]]
    found = household.answer({}, grant())
    assert set(found) == {"state", "day", "total_paise", "with_cash"}
    assert "a tab" not in str(found) and "65000" not in str(found)


def test_an_answer_that_is_not_one_is_no_figure(portfolio):
    for bad in ({}, {"day": DAY, "net_paise": 1.5, "parts": []}, closing(day=None),
                {"day": 20261399, "net_paise": 5, "parts": [part("cash", 0)]}):  # fmt: skip
        portfolio["answer"] = bad
        found = household.answer({}, grant())
        assert (found["day"], found["total_paise"]) == (None, None), bad
    for error, state in ((ring.Off(), "off"), (ring.Down(), "down")):
        portfolio["answer"] = error
        assert household.answer({}, grant())["state"] == state


# ---- the family service's half -----------------------------------------------------------------------
def send(world: PartsWorld, **over) -> None:
    said = {"state": "ok", "day": DAY, "total_paise": 9_500_000, "with_cash": False, **over}
    world.openalgo.parts["household"] = lambda asked: said


def test_it_is_off_until_its_switch_and_goes_again_at_once(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            send(world, parts=[{"name": "a tab", "net_paise": 1}])
            assert (await world.get("/household", cookie))[1]["code"] == "not_shared"
            assert world.openalgo.part_calls == []
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["household"] is False
            made = await world.switch(mid, "household", "total")
            view = (await world.get("/household", cookie))[1]["data"]
            assert_shape(view, "Household")
            assert (view["total_paise"], view["day"], view["with_cash"]) == (9_500_000, DAY, False)
            assert view["hidden"] == ["funds"] and not names_in(view) & {"parts", "net_paise"}
            await world.switch_off(made)
            assert (await world.get("/household", cookie))[1]["code"] == "not_shared"

    run(go())


@pytest.mark.parametrize("mask", [CHILD, {**VIEWER, "pnl": False}, {**VIEWER, "qty": False}])
def test_hidden_pnl_hides_the_total_whichever_half_forgot(tmp_path, mask):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member(mask)
            send(world)
            await world.switch(mid, "household", "total")
            view = (await world.get("/household", cookie))[1]["data"]
            assert_shape(view, "Household")
            assert (view["total_paise"], view["day"]) == (None, None) and "pnl" in view["hidden"]
            assert "9500000" not in str(view)

    run(go())


def test_a_total_with_the_cash_in_it_is_dropped_while_the_funds_are_hidden(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()  # shown P&L, quantities and orders; not the funds
            await world.switch(mid, "household", "total")
            for said in ({"with_cash": True}, {"with_cash": None}, {"with_cash": 0}):
                send(world, **said)
                view = (await world.get("/household", cookie))[1]["data"]
                assert view["total_paise"] is None, said
                world.clock.at += 20_000
            rich, theirs = await world.member({**VIEWER, "funds": True})
            await world.switch(rich, "household", "total")
            send(world, with_cash=True)
            view = (await world.get("/household", theirs))[1]["data"]
            assert (view["total_paise"], view["with_cash"], view["hidden"]) == (9_500_000, True, [])

    run(go())


def test_down_is_said_in_words_and_off_has_no_figure(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            await world.switch(mid, "household", "total")
            send(world, state="off", day=None, total_paise=None)
            view = (await world.get("/household", cookie))[1]["data"]
            assert (view["state"], view["total_paise"]) == ("off", None)
            world.openalgo.down = True
            world.clock.at += 20_000
            status, said = await world.get("/household", cookie)
            assert (status, said["message"]) == (503, words.WORDS["household_down"])

    run(go())


def test_the_one_rule():
    assert partmask.household(DAY, 10, 4, pnl=True, funds=False)["total_paise"] == 6
    assert partmask.household(DAY, 10, None, pnl=True, funds=False)["total_paise"] is None
    assert partmask.household(DAY, 10, None, pnl=True, funds=True)["total_paise"] == 10
    assert partmask.household(DAY, 10, 4, pnl=False, funds=True)["day"] is None
