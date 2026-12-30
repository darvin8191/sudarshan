"""The table of cases (README.md), one test or more a row, on the real engine and the real store.

``bracket_world.Books`` stands in for OpenAlgo; the clock is the test's. The sender's own cases
(what Upstox's books say, one order between surfaces) are in ``test_bracket_sender.py``.
"""

from __future__ import annotations

import asyncio
import threading

import pytest

from sudarshan.bracket import contract as c
from sudarshan.bracket import engine as engine_module
from sudarshan.bracket.engine import Refused
from sudarshan.bracket.store import StoreError, WatchStore
from sudarshan.bracket.tests.bracket_world import CE, KEY, TRAIL, Books, World, at, session


@pytest.fixture
def world(tmp_path):
    made: list[World] = []

    def make(*args, **kwargs) -> World:
        made.append(World(tmp_path, *args, **kwargs))
        return made[-1]

    yield make
    for each in made:
        each.close()


def run(coro):
    return asyncio.run(coro)


# ---- setting it ----------------------------------------------------------------------------------
def test_s2_a_live_position_is_refused_at_the_sandbox_stage(world):
    async def case():
        w = world(stage="sandbox")
        with pytest.raises(Refused) as refused:
            await w.watch(stop=88)
        assert "Analyze mode" in refused.value.message
        assert w.engine.state()["watches"] == []
        sandbox = Books(book=c.SANDBOX)
        w.books = w.engine.gateway = sandbox
        assert (await w.watch(stop=88))["book"] == "sandbox"

    run(case())


@pytest.mark.parametrize(
    ("held", "asked", "field"),
    [
        (65, {"stop": 110}, "stop"),  # at the price: it would sell at once
        (65, {"stop": 120}, "stop"),
        (65, {"target": 105}, "target"),
        (-65, {"stop": 100}, "stop"),  # a short's stop stands above the price
        (-65, {"target": 115}, "target"),
        (65, {}, "stop"),
    ],
)
def test_s3_a_level_on_the_wrong_side_is_refused_and_nothing_is_saved(world, held, asked, field):
    async def case():
        w = world(Books(held))
        with pytest.raises(Refused) as refused:
            await w.watch(**asked)
        assert refused.value.field == field and refused.value.message.endswith(".")
        assert await w.store.call(w.store.load, 0) == []

    run(case())


@pytest.mark.parametrize("held", [0, None])
def test_s4_nothing_held_is_refused(world, held):
    async def case():
        w = world()
        facts = {**w.books.facts(), "held": held}
        with pytest.raises(Refused) as refused:
            await w.engine.set(facts, {"stop": 88})
        assert "no open position" in refused.value.message

    run(case())


def test_s6_a_contract_that_stopped_or_has_no_hours_is_refused(world):
    async def case():
        w = world()
        facts = w.books.facts()
        for hours in (session(last=True, stopped=True), None):
            with pytest.raises(Refused):
                await w.engine.set({**facts, "session": hours}, {"stop": 88})
        assert w.engine.state()["watches"] == []

    run(case())


def test_s7_one_record_a_position_and_no_change_on_an_old_copy(world):
    async def case():
        w = world()
        first = await w.watch(stop=88)
        with pytest.raises(Refused) as again:
            await w.engine.set(w.books.facts(), {"stop": 90})
        assert again.value.code == "conflict"
        facts = w.books.facts()
        now = await w.engine.change(first["id"], first["version"], facts, {"stop": 92})
        assert (now["stop"], now["version"]) == (92.0, first["version"] + 1)
        with pytest.raises(Refused) as old:
            await w.engine.change(first["id"], first["version"], facts, {"stop": 80})
        assert old.value.code == "conflict" and w.one["stop"] == 92.0

    run(case())


def test_s7_two_requests_at_once_leave_one_record(world):
    async def case():
        w = world()
        facts = w.books.facts()
        got = await asyncio.gather(
            w.engine.set(facts, {"stop": 88}), w.engine.set(facts, {"stop": 90}),
            return_exceptions=True,
        )  # fmt: skip
        assert sum(isinstance(each, Refused) for each in got) == 1
        assert len(await w.store.call(w.store.load, 0)) == 1

    run(case())


def test_s8_no_more_positions_than_the_feed_allows(world, monkeypatch):
    monkeypatch.setattr(c, "MAX_OPEN", 2)

    async def case():
        w = world()
        for strike in (25800, 25850):
            w.books.symbol = f"NIFTY29DEC26{strike}CE"
            await w.watch(stop=88)
        w.books.symbol = CE
        with pytest.raises(Refused) as full:
            await w.watch(stop=88)
        assert "most it can" in full.value.message

    run(case())


# ---- the position changes ------------------------------------------------------------------------
def test_p1_a_part_filled_entry_is_covered_as_it_fills(world):
    async def case():
        w = world(Books(held=65))
        await w.watch(stop=88)
        w.books.held = 130  # the rest of the entry filled
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(1.5)
        assert w.one["quantity"] == 130
        await w.tick(87.9)
        assert [e["quantity"] for e in w.books.exits] == [130]

    run(case())


def test_p2_more_bought_keeps_the_levels_and_covers_all(world):
    async def case():
        w = world()
        await w.watch(stop=88, target=160, trail=TRAIL)
        w.books.held, w.books.average = 130, 105.0
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(1.5)
        one = w.one
        assert (one["quantity"], one["stop"], one["target"]) == (130, 88.0, 160.0)
        assert (one["average"], one["average_now"]) == (110.0, 105.0)
        assert "covers 130" in one["happened"][-1]["text"]
        await w.tick(129.9)  # the trail still starts 20 above the average it was set with
        assert w.one["trailing"] is False
        await w.tick(130.0)
        assert w.one["trailing"] is True and w.one["stop_now"] == 120.0

    run(case())


def test_p3_part_sold_by_hand_leaves_the_rest_covered(world):
    async def case():
        w = world(Books(held=130))
        await w.watch(stop=88)
        w.books.held = 65
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(1.5)
        assert w.one["quantity"] == 65 and w.told == []
        await w.tick(88.0)
        assert [e["quantity"] for e in w.books.exits] == [65]

    run(case())


def test_p4_a_position_closed_elsewhere_ends_the_watch_and_sends_nothing(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.held = 0
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(2)
        assert w.engine.state()["watches"], "one read that shows nothing held is not believed yet"
        await w.pass_time(6)
        assert w.engine.state()["watches"] == [] and w.ended["ended"]["code"] == c.CLOSED
        await w.tick(50.0)
        assert w.books.exits == [] and len(w.told) == 1
        assert "closed elsewhere" in w.told[0]

    run(case())


def test_p4_a_book_that_came_back_empty_once_does_not_end_the_watch(world):
    async def case():
        w = world(Books(product="NRML"))
        await w.watch(stop=88)
        w.books.held = 0
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(2)
        w.books.held = 65  # the next read shows it again
        await w.pass_time(8)
        assert w.one["state"] == c.WATCHING and w.told == []
        await w.tick(88.0)
        assert len(w.books.exits) == 1

    run(case())


def test_p4_an_exit_that_finds_nothing_held_ends_the_watch_after_a_second_look(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.held = 0
        w.books.outcomes = [{"outcome": c.FLAT, "held": 0}]
        await w.tick(87.0)  # the price came before the order event
        assert w.engine.state()["watches"]
        await w.pass_time(7)
        assert w.ended["ended"]["code"] == c.CLOSED and len(w.books.exits) == 1

    run(case())


def test_p5_a_reversed_position_ends_the_watch(world):
    async def case():
        w = world()
        await w.watch(stop=88, target=130)
        w.books.held = -65
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(1.5)
        assert w.ended["ended"]["code"] == c.REVERSED and "short 65" in w.told[0]
        await w.tick(200.0)
        assert w.books.exits == []

    run(case())


def test_p5_a_reversal_the_exit_finds_first_sends_nothing_and_ends_it(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.REVERSED, "held": -65}]
        await w.tick(87.0)
        assert w.ended["ended"]["code"] == c.REVERSED and len(w.told) == 1

    run(case())


def test_p6_a_converted_position_ends_the_watch_and_names_the_product(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.held, w.books.elsewhere = 0, {"NRML": 65}
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(1.5)
        assert w.ended["ended"]["code"] == c.ELSEWHERE and "NRML" in w.told[0]

    run(case())


# ---- a level is reached --------------------------------------------------------------------------
@pytest.mark.parametrize(("held", "price"), [(65, 88.0), (-65, 132.0)])
def test_l1_the_stop_sends_one_exit_and_says_so(world, held, price):
    async def case():
        w = world(Books(held))
        await w.watch(stop=price)
        await w.tick(price + (0.05 if held > 0 else -0.05))
        assert w.books.exits == []
        await w.tick(price)
        await w.tick(price)
        assert w.books.exits == [
            {"leg": "stop", "level": price, "price": price, "quantity": 65, "book": c.LIVE,
             "side": c.LONG if held > 0 else c.SHORT}
        ]  # fmt: skip
        assert len(w.told) == 1 and "stop reached" in w.told[0]
        assert ("sell 65" if held > 0 else "buy 65") in w.told[0]
        await w.pass_time(2)
        assert w.ended["ended"]["code"] == c.DONE and "closed the position" in w.told[1]

    run(case())


def test_l2_the_target_sends_one_exit(world):
    async def case():
        w = world()
        await w.watch(stop=88, target=132)
        await w.tick(131.95)
        await w.tick(132.0)
        assert [e["leg"] for e in w.books.exits] == ["target"]
        await w.pass_time(2)
        assert w.ended["ended"]["code"] == c.DONE and "target reached" in w.told[0]

    run(case())


def test_l4_a_gap_past_the_stop_exits_at_the_first_price_and_says_so(world):
    async def case():
        w = world(Books(product="NRML"))
        await w.watch(stop=88)
        await w.tick(70.0)
        assert w.books.exits[0]["price"] == 70.0
        assert "already jumped past it" in w.told[0]

    run(case())


def test_l5_an_exit_already_working_is_not_doubled(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.BUSY, "message": "An exit is on its way."}]
        w.books.busy = "An exit is on its way."
        await w.tick(87.0)
        assert w.one["state"] == c.WATCHING and w.told == []
        await w.tick(86.0)
        assert len(w.books.exits) == 1, "not asked again while the other exit is out"
        w.books.held = 0
        await w.pass_time(8)
        assert w.ended["ended"]["code"] == c.CLOSED

    run(case())


def test_l5_a_level_another_exit_holds_back_for_long_is_told(world):
    """An ordinary exit ends in seconds and its own screen tells it. One that nobody can confirm
    holds the position for minutes: the owner's stop is reached and nothing of the server's went."""

    async def case():
        w = world()
        await w.watch(stop=88)
        busy = {"outcome": c.BUSY, "message": "An exit is on its way."}
        w.books.outcomes, w.books.busy = [dict(busy) for _ in range(90)], "An exit is on its way."
        await w.tick(87.0)
        await w.pass_time(25)
        assert w.told == []
        await w.pass_time(10)
        assert len(w.told) == 1 and "stop reached, an earlier exit comes first" in w.told[0]
        assert "sends none beside it" in w.told[0] and "Check Orders" in w.told[0]
        await w.pass_time(120)
        assert 2 <= len(w.told) <= 4, "again while it lasts, each minute at most"
        await w.tick(95.0)
        await w.tick(87.0)
        told = len(w.told)
        await w.pass_time(20)
        assert len(w.told) == told, "a new touch waits as the first did"
        w.books.outcomes, w.books.busy = [], None
        await w.pass_time(6)
        assert w.books.held == 0 and "Exit sent" in w.told[told]

    run(case())


def test_l7_the_owners_own_order_is_the_exit_and_he_is_told_once(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        own = {"outcome": c.OWN_ORDER, "message": "Your SELL stop for 65 is working."}
        w.books.outcomes = [dict(own) for _ in range(40)]
        await w.tick(87.0)
        await w.pass_time(60)
        assert len(w.told) == 1 and "your own order closes this one" in w.told[0]
        assert w.one["state"] == c.WATCHING
        w.books.outcomes = []  # cancelled by the owner: the server closes the position
        await w.pass_time(6)
        assert w.books.held == 0

    run(case())


def test_l8_a_refusal_lets_the_claim_go_and_tries_again_slower_each_time(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        no = {"outcome": c.REFUSED, "message": "UDAPI100: You need to add funds"}
        w.books.outcomes = [dict(no) for _ in range(6)]
        await w.tick(87.0)
        assert w.one["state"] == c.WATCHING and w.one["exit"] is None
        assert "add funds" in w.told[0] and "UDAPI" not in w.told[0]
        assert "market order" in w.told[0]
        await w.pass_time(4)
        assert len(w.books.exits) == 1
        await w.pass_time(1.5)
        assert len(w.books.exits) == 2, "after 5 seconds, although no new price came"
        await w.pass_time(9)
        assert len(w.books.exits) == 2
        await w.pass_time(2)
        assert len(w.books.exits) == 3
        assert len(w.told) == 1, "told once, then by the ladder"
        await w.pass_time(200)
        assert w.books.held == 0 and any("Exit sent" in each for each in w.told)

    run(case())


def test_l6_the_message_of_an_exit_says_to_cancel_the_own_order_left_behind(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 65,
                             "resting": "Your SELL stop for 65 is still working."}]  # fmt: skip
        await w.tick(87.0)
        assert "Your SELL stop for 65 is still working. Cancel it once" in w.told[0]
        assert "could open a new position" in w.told[0]

    run(case())


def test_l6_a_refusal_beside_an_own_resting_order_says_to_cancel_that_one(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.REFUSED, "message": "UDAPI100: Insufficient funds",
                             "resting": "Your SELL stop for 65 is still working."}]  # fmt: skip
        await w.tick(87.0)
        for said in (w.told[0], w.one["note"]):
            assert "Insufficient funds. Your SELL stop for 65 is still working." in said
            assert "cancel it in Orders" in said and "UDAPI" not in said

    run(case())


def test_p2_more_bought_in_the_moment_before_the_exit_is_closed_too_and_said_right(world):
    """The books held 130 when the exit for 65 went: the other lot goes as the next part, and
    nobody is told that an exit ended without a fill."""

    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 65, "held": 130}]
        await w.tick(87.0)
        w.books.held = 65  # the first part filled; the lot bought a moment ago is left
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(3)
        assert [each["quantity"] for each in w.books.exits] == [65, 65] and w.books.held == 0
        assert not any("NOT sent" in each for each in w.told), w.told

    run(case())


def test_l8_a_refused_exit_is_not_tried_while_the_price_is_back(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.REFUSED, "message": "no"}]
        await w.tick(87.0)
        await w.tick(95.0)
        await w.pass_time(120)
        assert len(w.books.exits) == 1
        await w.tick(88.0)
        assert len(w.books.exits) == 2

    run(case())


def test_l9_an_exit_without_an_answer_is_told_while_it_is_waited_for(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.exit_gate = asyncio.Event()
        await w.tick(87.0)
        await w.pass_time(10)
        assert w.told == []
        await w.pass_time(30)
        assert len(w.told) == 1 and "no answer to the exit yet" in w.told[0]
        assert "both could fill" in w.told[0] and w.one["state"] == c.EXITING
        w.books.exit_gate.set()
        await w.settle()
        assert len(w.books.exits) == 1 and "Exit sent" in w.told[1]

    run(case())


def test_l9_an_unconfirmed_exit_keeps_the_claim_until_the_books_settle_it(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.UNCONFIRMED}]
        w.books.busy = "not confirmed"  # OpenAlgo holds the position for it
        await w.tick(87.0)
        for price in (86.0, 80.0, 75.0):
            await w.tick(price)
            await w.pass_time(20)
        assert len(w.books.exits) == 1 and w.one["status"]["code"] == "unconfirmed"
        assert "NOT confirmed" in w.told[0] and "Check Orders now" in w.told[0]
        w.books.held, w.books.busy = 0, None  # it had gone
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(2)
        assert w.ended["ended"]["code"] == c.DONE and len(w.books.exits) == 1

    run(case())


def test_l9_an_unconfirmed_exit_that_never_went_is_let_go_by_the_books(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.UNCONFIRMED}]
        w.books.busy = "not confirmed"
        await w.tick(87.0)
        await w.pass_time(30)
        w.books.busy = None  # the hold ended and no order is there: nothing had gone
        await w.pass_time(70)
        assert len(w.books.exits) >= 2 and w.books.held == 0

    run(case())


def test_l10_a_part_filled_exit_is_never_doubled_and_the_rest_is_watched(world):
    async def case():
        w = world(Books(held=130))
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 130}]
        await w.tick(87.0)
        w.books.held, w.books.busy = 65, "a market order works"
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.tick(86.0)
        await w.pass_time(20)
        assert len(w.books.exits) == 1 and w.one["exit"] is not None
        w.books.busy = None  # the exchange cancelled the rest
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(4)
        assert [e["quantity"] for e in w.books.exits] == [130, 65]
        assert any("filled in part" in each for each in w.told)
        await w.pass_time(3)
        assert w.ended["ended"]["code"] == c.DONE

    run(case())


def test_l11_an_exit_that_rests_is_told_after_half_a_minute_and_not_doubled(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 65}]
        w.books.busy = "a market order works"
        await w.tick(87.0)
        await w.pass_time(70)
        still = [each for each in w.told if "still working" in each]
        assert len(still) == 1 and "Orders" in still[0]
        await w.pass_time(900)
        still = [each for each in w.told if "still working" in each]
        assert 6 <= len(still) <= 9 and "min now" in still[-1], (
            "again while it lasts, not each look"
        )
        assert len(w.books.exits) == 1, "and never a second order"

    run(case())


def test_l9_an_unconfirmed_exit_that_turns_out_closed_does_not_claim_whose_order_did_it(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.UNCONFIRMED}]
        await w.tick(87.0)
        w.books.held = 0  # by that exit, or by the owner's own hand meanwhile
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(3)
        assert w.ended["ended"]["code"] == c.DONE
        assert "check Orders to see which order closed it" in w.told[1]
        assert "closed the position" not in w.told[1]

    run(case())


def test_l12_the_trail_tightens_only_and_survives_a_restart(world):
    async def case():
        w = world()
        await w.watch(stop=88, trail=TRAIL)
        for price, stop in ((120.0, 88.0), (131.0, 121.0), (126.0, 121.0), (140.35, 130.35)):
            await w.tick(price)
            assert w.one["stop_now"] == stop, price
        await w.pass_time(2)
        await w.restart()
        await w.pass_time(1)
        assert (w.one["stop_now"], w.one["best"], w.one["trailing"]) == (130.35, 140.35, True)
        await w.tick(130.4)
        assert w.books.exits == []
        await w.tick(130.35)
        assert w.books.exits[0]["leg"] == "trail"
        assert "trailing stop reached" in w.told[0]

    run(case())


def test_l14_a_large_position_goes_one_order_at_a_time_until_it_is_gone(world):
    async def case():
        books = Books(held=65 * 60)
        books.most = 65 * 27
        w = world(books)
        await w.watch(stop=88)
        await w.tick(87.0)
        assert w.one["exit"]["quantity"] == 65 * 27
        assert "The other 2,145 go when it fills" in w.told[0]
        await w.tick(95.0)  # the price came back: the exit is one decision and goes on
        await w.pass_time(8)
        assert [e["quantity"] for e in books.exits] == [3900, 2145, 390]
        assert books.held == 0 and w.ended["ended"]["code"] == c.DONE
        assert not any("in part" in each for each in w.told)

    run(case())


def test_l14_after_a_restart_between_two_parts_the_next_goes_before_any_price_comes(world):
    """A large exit is one decision. An option that rarely trades can send no price for minutes
    after a start, and the rest of a stop that was reached does not wait for one."""

    async def case():
        w = world(Books(held=65 * 40))
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 65 * 27}]
        await w.tick(87.0)
        assert w.one["exit"]["quantity"] == 65 * 27
        await w.restart()
        w.books.held = 65 * 13  # the first part filled while the server was down
        await w.pass_time(5)
        assert [(e["quantity"], e["price"]) for e in w.books.exits] == [
            (65 * 40, 87.0),
            (65 * 13, 87.0),
        ]
        assert w.books.held == 0 and w.ended["ended"]["code"] == c.DONE

    run(case())


def test_l14_the_next_part_is_not_sent_once_the_market_has_closed(world):
    async def case():
        w = world(Books(held=65 * 40), now="15:44:50")
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 65 * 27}]
        w.books.busy = "a market order works"
        await w.tick(87.0)
        await w.pass_time(12)  # 15:45:02
        w.books.held, w.books.busy = 65 * 13, None
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(4)
        assert len(w.books.exits) == 1, "Upstox takes no order now"
        said = next(each for each in w.told if "filled in part" in each)
        assert "845 are still open" in said and "The market is closed now" in said
        assert w.one["state"] == c.WATCHING and w.one["status"]["code"] == "closed"

    run(case())


def test_l8_an_order_upstox_takes_and_then_ends_is_said_as_that_and_tried_again(world):
    """The common refusal: Upstox answers with an order, and its risk check rejects it a second
    later. "Exit sent" was told; "NOT sent" after it would be untrue."""

    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 65} for _ in range(20)]
        await w.tick(87.0)
        await w.pass_time(60)
        assert 3 <= len(w.books.exits) <= 5, "the ladder, not one a second"
        assert len([each for each in w.told if "Exit sent" in each]) <= 3
        ended = [each for each in w.told if "ended with 65 still open" in each]
        assert ended and "exit did not close it" in ended[0] and "Orders shows why" in ended[0]
        assert not any("NOT sent" in each or "refused" in each for each in w.told), w.told
        assert "ended with 65 still open" in w.one["note"]

    run(case())


# ---- the server cannot watch ---------------------------------------------------------------------
def test_w1_a_feed_that_is_down_is_said_at_once_and_told_after_a_while(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        assert w.one["status"]["code"] == "watching" and w.one["status"]["ok"]
        w.feed_live = False
        await w.pass_time(1)
        status = w.one["status"]
        assert status["code"] == "feed_down" and "stop order at Upstox" in status["do"]
        assert w.told == []
        await w.tick(80.0)  # not judged: nobody can say how old it is
        assert w.books.exits == []
        await w.pass_time(25)
        assert len(w.told) == 1 and "NOT watching" in w.told[0]
        await w.pass_time(400)
        assert len(w.told) == 1
        w.feed_live = True
        await w.pass_time(1)
        assert len(w.books.exits) == 1, "the price that stands when it is back is judged"
        assert any("watching again" in each for each in w.told) or w.books.exits

    run(case())


def test_w1_a_feed_service_that_went_quiet_is_down(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        w.feed_live = None  # no health frame at all
        await w.pass_time(16)
        assert w.one["status"]["code"] == "feed_down"

    run(case())


def test_w1_one_message_names_every_position_and_the_end_is_told(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.symbol = "NIFTY29DEC2625900PE"
        await w.watch(stop=88)
        await w.tick(100.0)
        w.feed_live = False
        await w.pass_time(30)
        assert len(w.told) == 1
        assert "25900 CE" in w.told[0] and "25900 PE" in w.told[0]
        w.feed_live = True
        await w.pass_time(90)
        assert len(w.told) == 2 and "watching again" in w.told[1] and "25900 PE" in w.told[1]

    run(case())


def test_w2_a_connected_feed_that_sends_nothing_is_not_a_quiet_market(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        w.prices_age = 25.0
        await w.pass_time(1)
        assert w.one["status"]["code"] == "feed_silent"
        await w.tick(80.0)
        assert w.books.exits == []

    run(case())


def test_w3_waiting_for_a_first_price_is_said_and_is_not_a_fault(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.price = 80.0  # yesterday's last price, and the feed sends that one too
        await w.tick(80.0, at_ms=w.now_ms - 24 * 3_600_000)
        await w.pass_time(300)
        assert w.one["status"]["code"] == "first_price" and w.told == [] and w.books.exits == []

    run(case())


def test_w9_a_contract_the_feed_never_sends_is_said_and_told_and_is_watched_when_it_comes(world):
    """Nothing the feed kept from before stands in for it (E71)."""

    async def case():
        w = world()
        await w.watch(stop=88)
        await w.pass_time(55)
        assert w.one["status"]["code"] == "first_price" and w.told == []
        await w.pass_time(30)
        assert w.one["status"]["code"] == "no_price"
        assert ["is not sending this contract's prices" in each for each in w.told] == [True]
        await w.tick(100.0)
        await w.pass_time(1)
        assert w.one["status"]["code"] == "watching"
        assert "watching again" in w.told[-1] and w.books.exits == []

    run(case())


def test_w9_the_minute_is_counted_only_while_the_feed_is_well(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        await w.pass_time(50)
        w.feed_live = False
        await w.pass_time(5)
        w.feed_live = True
        await w.pass_time(50)
        assert w.one["status"]["code"] == "first_price"

    run(case())


def test_w4_openalgo_not_answering_is_said_and_the_exit_goes_when_it_is_back(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        w.books.up = False
        await w.pass_time(65)
        assert w.one["status"]["code"] == "openalgo"
        await w.tick(87.0)
        assert any("not answering" in each for each in w.told)
        w.books.up = True
        await w.pass_time(90)
        assert w.books.held == 0

    run(case())


def test_w5_a_lapsed_login_is_said_and_an_exit_goes_after_the_login(world):
    async def case():
        w = world(Books(product="NRML"))
        await w.watch(stop=88)
        await w.tick(100.0)
        w.books.logged_in = False
        await w.pass_time(35)
        assert w.one["status"]["code"] == "login" and "Log in" in w.one["status"]["do"]
        w.books.outcomes = [{"outcome": c.LOGIN, "logged_in": False}] * 3
        await w.tick(87.0)
        assert "NOT sent" in w.told[-1] and "not logged in" in w.told[-1]
        w.books.logged_in, w.books.outcomes = True, []
        await w.pass_time(70)
        assert w.books.held == 0

    run(case())


def test_w5_a_lapsed_login_before_the_open_is_told_before_the_open(world):
    async def case():
        books = Books(product="NRML")
        w = world(books, now="15:40:00")
        await w.watch(stop=88)
        w.now_ms, w.mono_s = at("09:04:00", "2026-12-24"), w.mono_s + 60_000
        books.logged_in = False
        await w.pass_time(120)
        assert w.told and "not logged in" in w.told[0]

    run(case())


def test_w6_the_books_are_read_once_when_the_order_stream_is_back(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        looked = len(w.books.looks)
        w.books.held = 130
        w.engine.on_orders_back()
        await w.pass_time(30)
        assert len(w.books.looks) == looked + 1 and w.one["quantity"] == 130

    run(case())


def test_w7_a_claim_the_feed_refuses_is_said(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        assert w.engine.keys() == {KEY}
        w.engine.on_claims((), refused=True)
        await w.pass_time(25)
        assert w.one["status"]["code"] == "claim" and len(w.told) == 1
        w.engine.on_claims({KEY})
        await w.pass_time(1)
        # What was heard before the feed dropped the contract is not judged: the next trade is.
        assert w.one["status"]["code"] == "next_price" and not w.one["status"]["ok"]
        await w.tick(101.0)
        assert w.one["status"]["code"] == "watching"

    run(case())


# ---- the clock -----------------------------------------------------------------------------------
def test_t1_nothing_is_judged_before_the_open_or_on_yesterdays_price(world):
    async def case():
        books = Books(product="NRML")
        books.session = session()
        w = world(books, now="09:05:00")
        await w.watch(stop=88)
        await w.tick(80.0)  # the pre-open's
        assert books.exits == [] and w.one["status"]["code"] == "closed"
        assert "09:15" in w.one["status"]["text"]
        w.now_ms = at("09:15:01")
        await w.pass_time(2)
        await w.tick(80.0, at_ms=at("15:44:00", "2026-12-22"))  # yesterday's last trade
        assert books.exits == []
        await w.tick(80.0)
        assert len(books.exits) == 1

    run(case())


def test_t1_the_books_are_read_at_the_open_before_the_first_price_is_judged(world):
    async def case():
        books = Books(product="NRML")
        w = world(books, now="09:10:00")
        await w.watch(stop=88)
        books.look_gate = asyncio.Event()
        w.now_ms = at("09:15:00")
        await w.pass_time(1)
        await w.tick(80.0)
        assert books.exits == [], "the books have not answered yet"
        books.look_gate.set()
        await w.settle()
        assert len(books.exits) == 1

    run(case())


def test_t2_nothing_is_judged_after_the_close_and_a_carried_position_goes_on_next_day(world):
    async def case():
        books = Books(product="NRML")
        w = world(books, now="15:44:58")
        await w.watch(stop=88)
        await w.pass_time(3)
        await w.tick(70.0)
        assert books.exits == [] and w.one["status"]["code"] == "closed"
        assert "09:15 on Thu 24 Dec" in w.one["status"]["text"]
        await w.pass_time(30)
        assert w.told == []
        books.session = session("2026-12-24", following="2026-12-28")
        w.now_ms, w.mono_s = at("09:15:00", "2026-12-24"), w.mono_s + 60_000
        await w.pass_time(1)
        await w.tick(87.0)
        assert len(books.exits) == 1

    run(case())


def test_t3_the_square_off_of_intraday_positions_is_a_position_closed_elsewhere(world):
    async def case():
        books = Books(book=c.SANDBOX)
        w = world(books, now="15:14:58")
        await w.watch(stop=88)
        books.held = 0
        w.engine.on_order(c.SANDBOX, "NFO", CE)
        await w.pass_time(10)
        assert w.ended["ended"]["code"] == c.CLOSED and w.told[0].startswith("Sandbox:")

    run(case())


def test_t4_a_contract_that_stops_trading_ends_the_watch(world):
    async def case():
        books = Books(product="NRML")
        books.session = session(end="15:30", following=None, last=True)
        w = world(books, now="15:29:58")
        await w.watch(stop=88)
        await w.pass_time(4)
        assert w.ended["ended"]["code"] == c.EXPIRED and "settled by the exchange" in w.told[0]

    run(case())


def test_t5_shares_for_delivery_are_let_go_at_the_close_and_protect_is_named(world):
    async def case():
        books = Books(product="CNC")
        books.symbol, books.exchange, books.key = "SBIN", "NSE", "NSE_EQ|INE062A01020"
        books.lot, books.session = 1, session(end="15:30")
        w = world(books, now="15:29:58")
        await w.watch(stop=88)
        await w.pass_time(4)
        assert w.ended["ended"]["code"] == c.DELIVERED and "Protect" in w.told[0]

    run(case())


def test_t6_a_special_session_has_its_own_hours(world):
    async def case():
        books = Books(product="NRML")
        books.session = session(start="18:00", end="19:00")
        w = world(books, now="18:30:00")
        await w.watch(stop=88)
        await w.tick(87.0)
        assert len(books.exits) == 1

    run(case())


# ---- the setting and the modes -------------------------------------------------------------------
def test_m4_a_setting_lowered_while_running_stops_the_server_acting(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        w.books.stage = "sandbox"
        await w.pass_time(31)
        assert w.one["status"]["code"] == "off" and w.engine.keys() == frozenset()
        await w.tick(80.0)
        assert w.books.exits == []
        await w.pass_time(25)
        assert len(w.told) == 1 and "switched off" in w.told[0]

    run(case())


def test_m4_positions_the_setting_no_longer_covers_are_let_go_at_the_next_start(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.symbol = "NIFTY29DEC2625900PE"
        await w.watch(stop=88)
        await w.restart(stage="sandbox")
        await w.settle()
        assert w.engine.state()["watches"] == [] and len(w.told) == 1
        assert "25900 CE" in w.told[0] and "25900 PE" in w.told[0]
        await w.restart(stage="on")  # the old levels do not come back with the setting
        assert w.engine.state()["watches"] == []

    run(case())


def test_m5_a_sandbox_position_is_judged_and_closed_the_same_way(world):
    async def case():
        w = world(Books(book=c.SANDBOX), stage="sandbox")
        await w.watch(stop=88, target=130)
        await w.tick(130.0)
        await w.pass_time(2)
        assert w.books.exits[0]["book"] == c.SANDBOX
        assert all(each.startswith("Sandbox:") for each in w.told) and len(w.told) == 2

    run(case())


# ---- races and restarts --------------------------------------------------------------------------
def test_r1_a_burst_of_prices_a_change_and_a_removal_make_one_request(world):
    async def case():
        w = world()
        shown = await w.watch(stop=88, target=130)
        w.books.exit_gate = asyncio.Event()
        for price in (87.0, 86.0, 131.0, 85.0):
            w.engine.on_price(KEY, price, w.now_ms)  # no turn of the loop between them
        with pytest.raises(Refused) as changing:
            await w.engine.change(shown["id"], shown["version"], w.books.facts(), {"stop": 50})
        assert "on its way" in changing.value.message
        for version in (shown["version"], w.one["version"]):
            with pytest.raises(Refused):
                await w.engine.remove(shown["id"], version)
        w.books.exit_gate.set()
        await w.settle()
        assert len(w.books.exits) == 1 and w.books.exits[0]["leg"] == "stop"

    run(case())


def test_r1_a_removal_is_taken_once_the_request_is_answered(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 65}]
        w.books.busy = "a market order works"
        await w.tick(87.0)
        one = w.one
        await w.engine.remove(one["id"], one["version"])
        await w.pass_time(30)
        assert w.ended["ended"]["code"] == c.REMOVED and len(w.books.exits) == 1

    run(case())


def test_r1_the_claim_is_in_the_file_before_openalgo_is_asked(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        seen = {}
        ask = w.books.exit

        async def exit(record, claim):
            seen["file"] = (await w.store.call(w.store.load, 0))[0]
            return await ask(record, claim)

        w.books.exit = exit
        await w.tick(87.0)
        await w.settle()
        assert seen["file"].state == c.EXITING and seen["file"].claim.leg == "stop"

    run(case())


def test_r4_a_restart_reads_the_books_before_it_judges(world):
    async def case():
        w = world()
        await w.watch(stop=88, target=160)
        await w.restart()
        w.books.look_gate = asyncio.Event()
        await w.pass_time(1)
        await w.tick(80.0)
        assert w.books.exits == [] and w.one["status"]["code"] == "checking"
        assert (w.one["stop"], w.one["target"], w.one["quantity"]) == (88.0, 160.0, 65)
        w.books.look_gate.set()
        await w.settle()
        assert len(w.books.exits) == 1

    run(case())


def test_r4_a_position_closed_while_the_server_was_down_sends_nothing(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.held = 0
        await w.restart()
        await w.pass_time(1)
        await w.tick(80.0)
        await w.pass_time(8)
        assert w.ended["ended"]["code"] == c.CLOSED
        assert len(w.books.exits) <= 1 and w.books.held == 0

    run(case())


@pytest.mark.parametrize("went", [True, False])
def test_r5_a_restart_between_the_claim_and_its_answer_never_repeats_blindly(world, went):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.exit_gate = asyncio.Event()
        await w.tick(87.0)
        assert len(w.books.exits) == 1
        await w.restart()  # the answer never came
        w.books.exit_gate = None
        w.books.busy = "not confirmed" if went else None
        await w.pass_time(1)
        await w.tick(85.0)
        assert len(w.books.exits) == 1 and w.one["status"]["code"] == "unconfirmed"
        if went:
            w.books.held, w.books.busy = 0, None
            await w.pass_time(70)
            assert w.ended["ended"]["code"] == c.DONE and len(w.books.exits) == 1
        else:
            await w.pass_time(70)  # the books show it never went: the stop is still due
            assert len(w.books.exits) == 2 and w.books.held == 0

    run(case())


def test_r6_a_restart_after_a_refusal_watches_again(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.REFUSED, "message": "no"}]
        await w.tick(87.0)
        await w.restart()
        assert w.one["state"] == c.WATCHING and w.one["exit"] is None
        await w.pass_time(1)
        await w.tick(87.0)
        assert len(w.books.exits) == 2 and w.books.held == 0

    run(case())


def test_r7_a_file_that_cannot_be_written_does_not_hold_the_exit_back(world):
    async def case():
        w = world()
        await w.watch(stop=88)

        def broken(*_args):
            raise StoreError("no", "disk full")

        w.store.save = broken
        await w.tick(87.0)
        await w.tick(86.0)
        assert len(w.books.exits) == 1, "sent once, held by the claim in memory"
        assert any("could not write" in each for each in w.told)

    run(case())


@pytest.mark.parametrize("what", ["the record", "the message"])
def test_r9_nothing_that_breaks_before_the_request_holds_the_exit_back(world, what):
    async def case():
        w = world()
        await w.watch(stop=88)
        planned, tell = what == "the message", w.engine.tell

        def broken(*_args):
            raise StoreError("no", "disk full") if planned else RuntimeError("nobody planned this")

        def mute(_text):
            w.engine.tell = tell  # the first message breaks, whatever it says
            raise RuntimeError("nobody planned this")

        w.store.save = broken
        if planned:
            w.engine.tell = mute
        await w.tick(87.0)
        assert len(w.books.exits) == 1 and w.books.held == 0, "a stop not sent is the worse harm"
        await w.pass_time(4)
        assert w.ended["ended"]["code"] == c.DONE

    run(case())


def test_r7_a_slow_disk_holds_the_exit_back_for_a_moment_only(world, monkeypatch):
    monkeypatch.setattr(engine_module, "CLAIM_WRITE_S", 0.05)

    async def case():
        w = world()
        await w.watch(stop=88)
        stuck, save = threading.Event(), w.store.save

        def slow(record):
            stuck.wait(10)
            save(record)

        w.store.save = slow
        w.engine.on_price(KEY, 87.0, w.now_ms)
        for _ in range(200):
            await asyncio.sleep(0.01)
            if w.books.exits:
                break
        assert len(w.books.exits) == 1 and not stuck.is_set(), "the write is still waiting"
        stuck.set()
        await w.settle()
        assert any("could not write" in each for each in w.told)
        assert (await w.store.call(w.store.load, 0))[0].claim is not None, "written after all"

    run(case())


def test_r8_a_file_a_newer_release_wrote_is_refused_in_words(tmp_path):
    from sudarshan.bracket.migrations import SchemaTooNew

    path = tmp_path / "bracket.db"
    first = WatchStore(path)
    with first.engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA user_version = 99")
    first.close()
    with pytest.raises(SchemaTooNew) as refused:
        WatchStore(path)
    said = str(refused.value)
    assert "newer release" in said and "use Stop on the position" in said


def test_p4_one_flat_read_then_books_that_cannot_be_read_does_not_stop_the_watching(world):
    """A single read that shows nothing held may be a book that did not answer whole. While the
    next ones fail the prices are judged all the same, and the sheet never says "watching" for a
    position whose prices are not."""

    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.held = 0
        w.engine.on_order(c.LIVE, "NFO", CE)
        await w.pass_time(2)
        assert w.one["status"]["code"] == "checking"
        await w.tick(87.0)
        assert w.books.exits == [], "seconds away from being settled"
        w.books.readable = False
        await w.pass_time(6)
        await w.tick(87.0)
        assert len(w.books.exits) == 1, "judged again: the exit reads the books itself"

    run(case())


@pytest.mark.parametrize("filled", [True, False])
def test_r9_an_exit_request_that_breaks_leaves_no_claim_behind(world, filled):
    async def case():
        w = world()
        await w.watch(stop=88)

        async def breaks(record, claim):
            w.books.held = 0 if filled else 65
            raise RuntimeError("nobody planned for this")

        real, w.books.exit = w.books.exit, breaks
        await w.tick(87.0)
        assert w.one["status"]["code"] == "unconfirmed" and "NOT confirmed" in w.told[0]
        w.books.exit = real
        await w.pass_time(20)
        if filled:
            assert w.ended["ended"]["code"] == c.DONE and w.books.exits == []
        else:
            assert len(w.books.exits) == 1 and w.books.held == 0, "tried again once settled"

    run(case())


def test_r9_a_read_of_the_books_that_breaks_is_tried_again(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 65}]
        await w.tick(87.0)
        real, broke = w.books.look, []

        async def breaks(book, records):
            broke.append(1)
            raise RuntimeError("nobody planned for this")

        w.books.look = breaks
        await w.pass_time(5)
        assert broke, "it was read"
        w.books.look, w.books.held = real, 0
        await w.pass_time(30)
        assert w.ended["ended"]["code"] == c.DONE

    run(case())


def test_r9_trouble_with_one_position_leaves_the_others_watched_and_is_said(world, monkeypatch):
    async def case():
        w = world()
        await w.watch(stop=88)
        first = next(iter(w.engine.open.values()))
        w.books.product = "NRML"
        await w.watch(stop=88)
        real = engine_module.rules.judge

        def judge(levels, price):
            if levels.stop_now == 77.7:
                raise RuntimeError("nobody planned for this")
            return real(levels, price)

        monkeypatch.setattr(engine_module.rules, "judge", judge)
        first.record.stop_now = 77.7
        await w.tick(95.0)
        codes = {each["product"]: each["status"]["code"] for each in w.engine.state()["watches"]}
        assert codes == {"MIS": "fault", "NRML": "watching"}
        for _ in range(50):
            await w.pass_time(0.5)
            await w.tick(95.0)
        assert len(w.told) == 1 and "went wrong with it" in w.told[0]
        await w.tick(87.0)
        assert [each["leg"] for each in w.books.exits] == ["stop"], "the other one is closed"
        first.record.stop_now = 88
        await w.pass_time(70)
        assert w.one["status"]["code"] != "fault", "over, once it stopped happening"

    run(case())


# ---- beside the table ----------------------------------------------------------------------------
def test_a_change_counts_a_percent_from_the_average_as_it_is_now(world):
    async def case():
        w = world()
        await w.watch(trail={"gap_value": 10, "gap_unit": "percent"})
        assert w.one["trail"]["gap"] == 11.0
        w.books.average = 100.0
        one = w.one
        trail = {"gap_value": 10, "gap_unit": "percent"}
        await w.engine.change(one["id"], one["version"], w.books.facts(), {"trail": trail})
        assert w.one["trail"]["gap"] == 10.0 and w.one["average"] == 100.0

    run(case())


def test_a_change_the_file_does_not_take_leaves_the_old_levels(world):
    async def case():
        w = world()
        one = await w.watch(stop=88)

        def broken(*_args):
            raise StoreError("The server watch could not do that just now.", "disk full")

        w.store.save = broken
        with pytest.raises(Refused):
            await w.engine.change(one["id"], one["version"], w.books.facts(), {"stop": 95})
        assert w.one["stop"] == 88.0

    run(case())


def test_quiet_days_cost_no_read_of_the_books(world):
    async def case():
        w = world(Books(product="NRML"))
        await w.watch(stop=88)
        await w.tick(100.0)
        looked = len(w.books.looks)
        for _ in range(60):
            await w.tick(101.0)
            await w.pass_time(10)
        assert len(w.books.looks) == looked, "no read of the books on a timer"

    run(case())


def test_reminders_come_slower_the_longer_an_exit_is_refused():
    assert [engine_module.remind_after(s) for s in (0, 299, 300, 1799, 1800)] == [
        60.0, 60.0, 300.0, 300.0, 900.0,
    ]  # fmt: skip
