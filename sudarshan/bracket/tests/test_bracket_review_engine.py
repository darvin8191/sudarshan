"""The review of 25 Dec on the engine: each test fails on the code it reviewed (README.md's rows
W1, W9, P7, L12, L15, L16, R11, S10). The real engine and store; ``bracket_world`` is OpenAlgo."""

from __future__ import annotations

import asyncio

import pytest

from sudarshan.bracket import contract as c
from sudarshan.bracket.engine import Refused
from sudarshan.bracket.store import StoreError
from sudarshan.bracket.tests.bracket_world import KEY, TRAIL, World


@pytest.fixture
def world(tmp_path):
    made: list[World] = []

    def make(*args, **kwargs) -> World:
        made.append(World(tmp_path, *args, **kwargs))
        return made[-1]

    yield make
    for each in made:
        each.close()


run = asyncio.run


# ---- a price from before a feed outage -----------------------------------------------------------
def test_w1_a_price_from_before_an_outage_never_sells_on_levels_changed_during_it(world):
    """The last price before the outage was 100. Ten minutes later the option is at 130 and the
    stop is moved to 120, checked against the books' 130. The feed comes back and no trade has
    come yet: 100 is under the new stop, and it is not a price of now."""

    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        w.feed_live = False
        await w.pass_time(600)
        w.books.price = 130.0
        one = w.one
        await w.engine.change(one["id"], one["version"], w.books.facts(), {"stop": 120})
        w.feed_live = True
        await w.pass_time(5)
        assert w.books.exits == []
        status = w.one["status"]
        # Not watching, and why: Upstox shows another price than the feed's old one (W9).
        assert status["code"] == "no_price" and not status["ok"]
        assert "Last price ₹100.00" in status["text"]
        # The feed says the price that stands once more (its snapshot): the same trade is no news.
        await w.tick(100.0, at_ms=w.one["last_price_ms"])
        await w.pass_time(1)
        assert w.books.exits == []
        await w.tick(125.0)  # the first trade after it: above the stop
        assert w.books.exits == [] and w.one["status"]["code"] == "watching"
        await w.tick(119.0)
        assert [each["level"] for each in w.books.exits] == [120.0]

    run(case())


def test_w1_a_change_checked_on_the_books_price_sets_the_feeds_old_one_aside(world):
    """No outage is seen: the contract's hours were not confirmed yet, so the change was checked
    against the books' price. The feed's last one is not judged against the new stop."""

    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        w.books.readable = False
        w.engine.open[next(iter(w.engine.open))].compared = None  # as after a start: not read yet
        assert w.one["status"]["code"] == "checking"
        w.books.price = 130.0
        one = w.one
        await w.engine.change(one["id"], one["version"], w.books.facts(), {"stop": 120})
        w.books.readable = True
        await w.pass_time(10)
        assert w.books.exits == [] and w.one["status"]["code"] == "next_price"
        await w.tick(119.0)
        assert len(w.books.exits) == 1

    run(case())


def test_w1_a_trade_that_came_while_the_feed_was_lost_is_judged_when_it_is_back(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        w.feed_live = False
        await w.pass_time(30)
        await w.tick(80.0)
        assert w.books.exits == []
        w.feed_live = True
        await w.pass_time(1)
        assert len(w.books.exits) == 1

    run(case())


# ---- one contract silent while the feed is connected ----------------------------------------------
def test_w9_a_contract_the_feed_stopped_sending_is_said_not_to_be_watched(world):
    """The feed is connected and other contracts trade; this one's last price is an hour old and
    Upstox shows another. The sheet said "The server is watching." all that time."""

    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        assert "Last price ₹100.00 at 10:00" in w.one["status"]["text"]
        w.engine.keys_changed.clear()
        looks = len(w.books.looks)
        w.books.price = 96.0  # at Upstox it has traded since
        await w.pass_time(210)
        status = w.one["status"]
        assert status["code"] == "no_price" and not status["ok"]
        assert "is not sending this contract" in status["text"] and "stop order" in status["do"]
        assert w.engine.keys_changed.is_set(), "the claim is put again"
        assert len(w.books.looks) == looks + 1, "Upstox is asked once, not on every beat"
        assert any("NOT watching" in each for each in w.told)
        await w.tick(95.0)  # it is sent again
        assert w.one["status"]["code"] == "watching"

    run(case())


def test_w9_a_contract_that_did_not_trade_is_still_watched_and_asked_about_rarely(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        looks = len(w.books.looks)
        w.books.price = 100.0  # Upstox shows the same last price: it did not trade
        await w.pass_time(3600)
        assert w.one["status"]["code"] == "watching" and w.told == []
        assert 10 <= len(w.books.looks) - looks <= 12, "every five minutes, no more"

    run(case())


def test_w9_a_contract_that_trades_is_never_asked_about(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        looks = len(w.books.looks)
        for _ in range(30):
            await w.tick(100.0 + _ * 0.05)
            await w.pass_time(60)
        assert len(w.books.looks) == looks

    run(case())


# ---- a re-entry ------------------------------------------------------------------------------------
def test_p7_what_is_bought_after_the_exit_closed_the_position_is_not_sold(world):
    """The stop's exit filled whole; before the books were read the owner bought again, and the
    price is still under the old stop."""

    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [
            {"outcome": c.SENT, "quantity": 65, "held": 65, "order_ids": ["261027000001"]}
        ]
        await w.tick(87.0)
        assert len(w.books.exits) == 1
        w.books.held, w.books.exit_filled = 65, 65  # closed by that order, and bought again
        await w.pass_time(3)
        await w.tick(86.0)
        await w.pass_time(3)
        assert len(w.books.exits) == 1
        assert w.engine.state()["watches"] == []
        assert w.ended["ended"]["code"] == c.DONE and "bought after" in w.ended["ended"]["text"]
        assert "bought after it: the server is not watching them" in w.told[-1]

    run(case())


def test_p7_the_orders_of_an_exit_are_kept_across_a_restart_and_asked_about(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [
            {"outcome": c.SENT, "quantity": 65, "held": 65, "order_ids": ["261027000001"]}
        ]
        w.books.busy = "an exit is working"
        await w.tick(87.0)
        await w.restart()
        claim = next(iter(w.engine.open.values())).record.claim
        assert claim.orders == ["261027000001"]

    run(case())


def test_l10_an_exit_whose_orders_filled_a_part_leaves_the_rest_watched(world):
    """More was bought while the exit worked: by what is held it looks as if nothing was closed.
    The exit's own orders say 30 were."""

    async def case():
        w = world()
        await w.watch(stop=88)
        w.books.outcomes = [
            {"outcome": c.SENT, "quantity": 65, "held": 65, "order_ids": ["261027000001"]}
        ]
        await w.tick(87.0)
        w.books.held, w.books.exit_filled = 65, 30  # 30 sold by it, 30 bought by hand meanwhile
        await w.tick(100.0)
        await w.pass_time(3)
        assert any("exit filled in part" in each for each in w.told)
        assert w.one["state"] == c.WATCHING

    run(case())


# ---- the trail on the disk -------------------------------------------------------------------------
def test_l12_a_trails_new_stop_is_on_the_disk_before_a_crash_a_moment_later(world):
    async def case():
        w = world()
        await w.watch(stop=88, trail=TRAIL)
        await w.pass_time(2)
        await w.tick(140.0)
        moved = w.one["stop_now"]
        assert moved == 130.0
        await w.restart()  # no beat between the tick and the crash
        assert w.one["stop_now"] == moved and w.one["trailing"]

    run(case())


# ---- the owner's own order beside the exit ---------------------------------------------------------
def test_l15_an_own_order_cancelled_for_the_exit_is_told_in_its_own_message(world):
    async def case():
        w = world()
        await w.watch(target=132)
        gone = "Your SELL stop for 65 (trigger ₹88.00)"
        w.books.outcomes = [{"outcome": c.SENT, "quantity": 65, "held": 65, "cancelled": gone}]
        w.books.busy = "an exit is working"
        await w.tick(133.0)
        assert f"{gone} was cancelled first. The server's exit went after it" in w.told[0]
        assert "Exit sent" in w.told[1]

    run(case())


def test_l15_an_own_order_cancelled_for_an_exit_that_did_not_go_is_said_plainly(world):
    async def case():
        w = world()
        await w.watch(target=132)
        gone = "Your SELL stop for 65 (trigger ₹88.00)"
        w.books.outcomes = [{"outcome": c.REFUSED, "message": "No.", "cancelled": gone}]
        await w.tick(133.0)
        assert "The server's exit did NOT go" in w.told[0]
        assert "no order of yours protecting it now" in w.told[0]
        assert "exit NOT sent" in w.told[1]

    run(case())


def test_l16_an_own_order_that_still_rests_is_said_at_once_and_tried_again(world):
    async def case():
        w = world()
        await w.watch(target=132)
        rests = "Your SELL stop for 65 (trigger ₹88.00)"
        w.books.outcomes = [{"outcome": c.OWN_RESTS, "message": rests, "held": 65}] * 2
        await w.tick(133.0)
        assert len(w.books.exits) == 1 and w.one["state"] == c.WATCHING
        assert len(w.told) == 1 and "exit NOT sent" in w.told[0]
        for part in (rests, "could not be cancelled and still rests", "Cancel that order in Orders",
                     "the server tries again by itself"):  # fmt: skip
            assert part in w.told[0] and part in w.one["note"]
        await w.pass_time(6)
        assert len(w.books.exits) == 2 and len(w.told) == 1
        await w.pass_time(11)  # the order is gone now: the exit goes
        assert len(w.books.exits) == 3 and w.books.held == 0

    run(case())


# ---- removing --------------------------------------------------------------------------------------
def test_r11_a_removal_that_could_not_be_written_is_refused_and_it_stays_watched(world):
    """The disk was full for a moment. The owner was told "removed"; after a restart the file
    brought the watch back and it sold."""

    async def case():
        w = world()
        await w.watch(stop=88)
        await w.tick(100.0)
        real = w.store.save

        def full(record):
            raise StoreError("The server could not record it. Try again.", "no space left")

        w.store.save = full
        one = w.one
        with pytest.raises(Refused) as refused:
            await w.engine.remove(one["id"], one["version"])
        assert refused.value.code == "unavailable" and "could not record" in refused.value.message
        still = w.one
        assert still["state"] == c.WATCHING and still["version"] == one["version"]
        assert w.engine.state()["ended"] == [] and w.engine.keys() == {KEY}
        await w.tick(87.0)  # what he was told is what is so: it is watched, and it sells
        assert len(w.books.exits) == 1
        w.store.save = real

    run(case())


def test_r11_a_removal_that_was_written_does_not_come_back(world):
    async def case():
        w = world()
        await w.watch(stop=88)
        one = w.one
        shown = await w.engine.remove(one["id"], one["version"])
        assert shown["state"] == c.ENDED
        await w.restart()
        await w.tick(87.0)
        await w.pass_time(2)
        assert w.engine.state()["watches"] == [] and w.books.exits == []

    run(case())


# ---- a change for another position -----------------------------------------------------------------
@pytest.mark.parametrize("wrong", [{"symbol": "NIFTY29DEC2626000PE"}, {"product": "NRML"},
                                   {"book": c.SANDBOX}, {"exchange": "BFO"}])  # fmt: skip
def test_s10_a_change_read_from_another_positions_books_is_refused(world, wrong):
    async def case():
        w = world()
        await w.watch(stop=88)
        one = w.one
        facts = {**w.books.facts(), **wrong, "price": 500.0, "average": 500.0}
        with pytest.raises(Refused) as refused:
            await w.engine.change(one["id"], one["version"], facts, {"stop": 400})
        assert refused.value.code == "conflict"
        assert w.one["stop"] == 88.0 and w.one["version"] == one["version"]

    run(case())
