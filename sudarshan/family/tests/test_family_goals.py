"""M7.34 and M13.7 (v0.27.0): the goals the owner shares and TRINETRA's reading of the market. Off
until switched on for the member; the amounts only at the level that says so and never while their
P&L is hidden, whichever half forgot; no reason, score or level of TRINETRA's ever.
"""

from __future__ import annotations

import asyncio

import pytest
from family_partskit import PartsWorld
from family_planekit import CHILD, VIEWER
from family_shapes import assert_shape, names_in
from family_testkit import close

from sudarshan.family import contract, words
from sudarshan.family.goals import goal_of
from sudarshan.signals import contract as signals


def run(coro):
    try:
        return asyncio.run(coro)
    finally:
        close(None)


def goal(ident: int, **over) -> dict:
    """A goal as a publisher that held nothing back would send it."""
    return {"id": ident, "name": f"Goal {ident}", "name_alt": "ઘર", "target_day": 20301231,
            "months_left": 48, "percent": 42.1, "on_track": False, "value_paise": 1_234_567,
            "target_paise": 2_933_333, "monthly_paise": 35_000, "problem": False, "partial": False,
            "tab_ids": [4, 5], "rate_bp": 1_050, **over}  # fmt: skip


def send(world: PartsWorld, *goals: dict, state: str = "ok") -> None:
    world.openalgo.parts["goals"] = lambda asked: {"state": state, "goals": list(goals)}


AMOUNTS = ("value_paise", "target_paise", "monthly_paise")


# ---- the goals ----------------------------------------------------------------------------------------
def test_a_goal_is_off_until_its_own_switch_and_says_how_far_without_an_amount(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            send(world, goal(7), goal(8))
            status, said = await world.get("/goals", cookie)
            assert (status, said["code"]) == (403, "not_shared")
            assert world.openalgo.part_calls == []
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["goals"] is False
            await world.switch(mid, "goal", "7", "restricted")
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["goals"] is True
            view = (await world.get("/goals", cookie))[1]["data"]
            assert_shape(view, "GoalList")
            # the publisher sent a goal that is not theirs and the amounts of the one that is
            assert [g["id"] for g in view["goals"]] == [7]
            shown = view["goals"][0]
            # without the amounts, how far it is goes too: beside the portfolio's value the
            # share reached would give the target away (family review of v0.27.0, finding 8)
            assert (shown["percent"], shown["months_left"], shown["on_track"]) == (None, 48, False)
            assert [shown[name] for name in AMOUNTS] == [None] * 3
            await world.switch(mid, "goal", "8", "view")
            _, second = (await world.get("/goals", cookie))[1]["data"]["goals"]
            assert second["percent"] == 42.1 and second["value_paise"] == 1_234_567
            assert "1234567" not in str(view) and not names_in(view) & {"tab_ids", "rate_bp"}

    run(go())


def test_the_amounts_are_a_level_of_the_goals_own_switch_and_go_again_at_once(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            send(world, goal(7), goal(8))
            made = await world.switch(mid, "goal", "7", "view")
            await world.switch(mid, "goal", "8", "restricted")
            first, second = (await world.get("/goals", cookie))[1]["data"]["goals"]
            assert [first[name] for name in AMOUNTS] == [1_234_567, 2_933_333, 35_000]
            assert [second[name] for name in AMOUNTS] == [None] * 3
            _, changed = await world.admin("share_set", kind="goal", ref="7", level="restricted",
                                           member_id=mid, version=made["version"])  # fmt: skip
            first = (await world.get("/goals", cookie))[1]["data"]["goals"][0]
            assert [first[name] for name in AMOUNTS] == [None] * 3
            await world.switch_off(changed["data"])
            assert [g["id"] for g in (await world.get("/goals", cookie))[1]["data"]["goals"]] == [8]

    run(go())


@pytest.mark.parametrize("mask", [CHILD, {**VIEWER, "pnl": False}, {**VIEWER, "qty": False},
                                  {"funds": True}])  # fmt: skip
def test_hidden_pnl_hides_everything_that_moves_with_the_portfolio(tmp_path, mask):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member(mask)
            send(world, goal(7))
            await world.switch(mid, "goal", "7", "view")
            view = (await world.get("/goals", cookie))[1]["data"]
            assert_shape(view, "GoalList")
            shown = view["goals"][0]
            assert view["hidden"] == ["pnl"]
            assert (shown["name"], shown["target_day"], shown["months_left"]) == (
                "Goal 7", 20301231, 48)  # fmt: skip
            assert [shown[name] for name in ("percent", "on_track", *AMOUNTS)] == [None] * 5

    run(go())


def test_a_goal_not_worked_out_has_no_figure_and_the_list_says_off_or_down(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            await world.switch(mid, "goal", "7", "view")
            send(world, goal(7, problem=True, percent=0.0, value_paise=0))
            shown = (await world.get("/goals", cookie))[1]["data"]["goals"][0]
            assert shown["problem"] is True and shown["percent"] is None
            assert shown["value_paise"] is None  # a 0 would be read as an amount
            for state in ("off", "down"):
                world.clock.at += 20_000
                send(world, state=state)
                view = (await world.get("/goals", cookie))[1]["data"]
                assert (view["state"], view["goals"]) == (state, [])
            world.openalgo.down = True
            world.clock.at += 20_000
            status, said = await world.get("/goals", cookie)
            assert (status, said["message"]) == (503, words.WORDS["goals_down"])

    run(go())


def test_ten_goals_are_the_most_for_one_member(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, _ = await world.member()
            for n in range(1, contract.LIMITS["member_goals"] + 1):
                await world.switch(mid, "goal", str(n), "restricted")
            status, said = await world.admin("share_set", kind="goal", ref="99", level="view",
                                             member_id=mid)  # fmt: skip
            assert status == 422 and said["message"] == words.WORDS["goal_full"]
            other, _ = await world.member()
            await world.switch(other, "goal", "99", "view")  # each member's own count

    run(go())


def test_a_goal_that_is_not_one_is_left_out():
    levels = {"7": "view"}
    for bad in (
        {},
        {"id": "7", "name": "x"},
        {"id": True, "name": "x"},
        goal(7, name=" "),
        goal(9),
    ):
        assert goal_of(bad, levels, True) is None
    odd = goal_of(goal(7, percent=float("nan"), target_day=20301399, value_paise=1.5), levels, True)
    assert (odd["percent"], odd["target_day"], odd["value_paise"]) == (None, None, None)


# ---- the market's reading ------------------------------------------------------------------------------
def reading(**over) -> dict:
    return {"instrument": "NIFTY", "label": "Trending up", "bias": "bull", "quality": "ok",
            "since": 1_700_000_000_000, "as_of": 1_700_000_300_000, "score": 71, "confidence": 0.8,
            "levels": {"target": 26_000}, "why": {"en": "the reason"}, **over}  # fmt: skip


def test_the_market_reading_is_one_line_and_never_its_reasons(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member(CHILD)  # it holds nothing of the account's
            sent = [reading(), reading(instrument="BANKNIFTY", bias="sideways"), reading(label="")]
            world.openalgo.parts["regime"] = lambda asked: {
                "state": "ok", "fresh": "fresh", "read_at": 1_700_000_360_000, "rows": sent}  # fmt: skip
            assert (await world.get("/regime", cookie))[1]["code"] == "not_shared"
            await world.switch(mid, "regime", "market")
            assert (await world.get("/me", cookie))[1]["data"]["shows"]["regime"] is True
            view = (await world.get("/regime", cookie))[1]["data"]
            assert_shape(view, "Regime")
            assert [r["instrument"] for r in view["rows"]] == ["NIFTY"]
            assert not names_in(view) & {"score", "confidence", "levels", "why"}
            assert "reason" not in str(view) and "26000" not in str(view)

    run(go())


def test_the_reading_says_when_it_is_old_or_not_there(tmp_path):
    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            await world.switch(mid, "regime", "market")
            for state, fresh, rows in (("ok", "stale", [reading()]), ("off", "never", []),
                                       ("odd", "odd", [])):  # fmt: skip
                world.openalgo.parts["regime"] = lambda asked, s=state, f=fresh, r=rows: {
                    "state": s, "fresh": f, "read_at": 1_700_000_360_000, "rows": r}  # fmt: skip
                view = (await world.get("/regime", cookie))[1]["data"]
                assert_shape(view, "Regime")
                assert view["state"] == (state if state != "odd" else "down")
                assert view["fresh"] == (fresh if fresh != "odd" else "never")
                world.clock.at += 20_000

    run(go())


def test_the_readings_words_are_trinetras_own_lists():
    assert set(contract.REGIME_BIASES) == set(signals.BIASES)
    assert set(contract.REGIME_QUALITIES) == set(signals.QUALITIES)
    assert set(contract.REGIME_FRESH) == set(signals.FRESH_STATUSES)
