"""A stop, a target or a trail of the scalping terminal that is hit in Semi-Auto (M6.9, v0.29.0:
`scalp_stops.py`).

Through the server's own watch (`services/scalping_risk_monitor_service.py`), from the tick on, in Live
over a fake Upstox account and in Analyze over the real sandbox (`approvals_world.py`). With the switch
off its close waits and the owner is told; with it on the close goes at once, and everything else is
what it is in Auto.
"""

from __future__ import annotations

import re
from pathlib import Path

import approvals_world
import httpx
import pytest
from approvals_world import CONTRACT, KEY, LOT, NAME, WORLDS, refusal
from stop_watch import KINDS, WHERE, Watch, hold_and_watch, waiting

from sudarshan.books import exit_guard, kept, order_flags, scalp_stops, surface_exits

SWITCH = order_flags.SCALP_STOP_AT_ONCE
POSITION = ("NFO", CONTRACT, "NRML")
OTHER = {"live": "analyze", "analyze": "live"}
LOST = httpx.ReadTimeout("The read operation timed out")
OFF = [None, "", "off", "yes", "1", "ON!"]


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    approvals_world.Live.forget()


@pytest.fixture(params=["live", "analyze"])
def world(monkeypatch, request):
    made = WORLDS[request.param](monkeypatch)
    monkeypatch.delenv(SWITCH, raising=False)
    yield made
    assert len(exit_guard.EXITS) == 0  # no claim is left behind, whatever became of the close
    made.rest()


@pytest.fixture
def live(monkeypatch):
    made = approvals_world.Live(monkeypatch)
    monkeypatch.setenv(SWITCH, "on")
    yield made
    assert len(exit_guard.EXITS) == 0
    made.rest()


# -- the switch is off: it waits, and the owner is told ------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_off_it_waits_the_stop_is_done_and_the_owner_is_told_at_once(world, kind):
    watch = hold_and_watch(world, "semi_auto", kind)
    watch.tick()
    assert (world.sent_now(), world.net(), watch.set()) == ([], LOT, False)
    [order] = waiting(world)
    assert (order["action"], order["quantity"]) == ("SELL", LOT)
    assert order[kept.KEY] == {"decided_in": world.pipe, "closes": True}
    _stop, what, happened = KINDS[kind]
    your = "Your" if world.pipe == "live" else "Sandbox: your"
    says = re.compile(
        rf"{your} {what} on {NAME} as NRML {happened} at 100\.00 \(\d\d:\d\d:\d\d\)\. Semi-Auto is on, "
        rf"so its close, sell {LOT}, waits for your approval in the Action Center\. Nothing has gone "
        r"out yet, and the scalping terminal no longer watches this position\. Approve it there, or "
        r"use Exit in Positions to be out now\."
    )
    [said] = watch.told
    assert says.fullmatch(said), said
    where = {"symbol": CONTRACT, "exchange": "NFO", "product": "NRML", "cleared": True}
    assert watch.events == [("scalping_sl_update", {**where, "says": said, "tone": "warning"})]


@pytest.mark.parametrize("word", OFF)
def test_off_means_off(world, word):
    if word is not None:
        world.monkeypatch.setenv(SWITCH, word)
    watch = hold_and_watch(world, "semi_auto")
    watch.tick()
    assert (world.sent_now(), world.net(), len(waiting(world))) == ([], LOT, 1)


def test_the_stage_sandbox_lets_only_the_sandbox_s_go(world):
    world.monkeypatch.setenv(SWITCH, "sandbox")
    watch = hold_and_watch(world, "semi_auto")
    watch.tick()
    if world.pipe == "live":
        assert (world.sent_now(), world.net(), len(waiting(world))) == ([], LOT, 1)
    else:
        assert (world.net(), waiting(world), watch.told) == (0, [], [])


def test_the_words_never_cost_the_close(world):
    from sudarshan.guard import gate

    def broken(_text):
        raise RuntimeError("no database")

    watch = hold_and_watch(world, "semi_auto")
    world.monkeypatch.setattr(gate, "_tell_owner", broken)
    watch.tick()
    assert (len(waiting(world)), watch.set()) == (1, False)


def test_a_part_that_is_left_is_what_waits_and_what_is_said(world):
    if world.pipe != "live":
        pytest.skip("the sandbox shows a fill at once")
    watch = hold_and_watch(world, "semi_auto", held=2 * LOT)
    world.upstox.fill("SELL", LOT)  # his own order, which the positions do not show yet
    watch.tick()
    assert waiting(world)[0]["quantity"] == LOT
    assert f"its close, sell {LOT}, waits" in watch.told[0]


# -- the switch is on: it goes at once -----------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["semi_auto", "auto"])
@pytest.mark.parametrize("kind", KINDS)
def test_on_it_goes_at_once_and_nothing_waits(world, kind, mode):
    world.monkeypatch.setenv(SWITCH, "on")
    watch = hold_and_watch(world, mode, kind)
    watch.tick()
    assert world.sent_now() == [("SELL", LOT, "MARKET")]
    assert (world.net(), waiting(world), watch.set()) == (0, [], False)
    assert (watch.told, watch.events) == ([], [])
    held = {POSITION} if world.pipe == "live" else set()  # the hold every exit leaves in Live
    assert exit_guard.EXITS.placed_lately("live") == held


def test_on_a_short_is_bought_back(world):
    world.monkeypatch.setenv(SWITCH, "on")
    world.hold(-LOT)
    world.sent_now()
    world.switch(world.pipe, "semi_auto")
    Watch(world, side="SELL", initial_sl=99.0, current_sl=99.0).tick()
    assert (world.sent_now(), world.net()) == ([("BUY", LOT, "MARKET")], 0)


def test_on_one_above_the_freeze_quantity_goes_as_several(world):
    world.monkeypatch.setenv(SWITCH, "on")
    freeze = 1755  # in whole lots, as `route_world` gives it
    watch = hold_and_watch(world, "semi_auto", held=freeze + LOT)
    watch.tick()
    assert world.sent_now() == [("SELL", freeze, "MARKET"), ("SELL", LOT, "MARKET")]
    assert (world.net(), waiting(world), watch.set()) == (0, [], False)


@pytest.mark.parametrize("on", [True, False])
def test_in_auto_the_switch_changes_nothing(world, on):
    if on:
        world.monkeypatch.setenv(SWITCH, "on")
    watch = hold_and_watch(world, "auto")
    watch.tick()
    assert (world.sent_now(), world.net()) == ([("SELL", LOT, "MARKET")], 0)
    assert (waiting(world), watch.told, watch.set()) == ([], [], False)


def test_refused_the_stop_stays_and_the_next_tick_tries_again(live):
    watch = hold_and_watch(live, "semi_auto")
    live.upstox.says = [refusal()]
    watch.tick()
    assert (live.net(), watch.set(), waiting(live)) == (LOT, True, [])
    assert exit_guard.EXITS.placed_lately("live") == set()
    watch.tick()
    assert (live.net(), watch.set()) == (0, False)


def test_not_answered_no_second_order_goes_beside_it(live):
    watch = hold_and_watch(live, "semi_auto")
    live.upstox.says, live.upstox.unlisted_for = [LOST], 2  # it reached Upstox and filled
    for _each in range(2):  # and the order book does not list it yet
        watch.tick()
        assert (live.net(), watch.set()) == (0, True)
    watch.tick()  # now it does: nothing is held, so the stop is done
    assert live.sent_now() == [("SELL", LOT, "MARKET")]
    assert (watch.set(), waiting(live)) == (False, [])


def test_only_what_is_still_held_goes(live):
    watch = hold_and_watch(live, "semi_auto", held=2 * LOT)
    live.upstox.fill("SELL", LOT)  # sold in the Upstox app; the positions still say 130
    watch.tick()
    assert (live.sent_now(), live.net()) == ([("SELL", LOT, "MARKET")], 0)


def test_closed_another_way_nothing_goes(live):
    watch = hold_and_watch(live, "semi_auto")
    live.upstox.fill("SELL", LOT)
    watch.tick()
    assert (live.sent_now(), live.net(), waiting(live)) == ([], 0, [])


def test_beside_an_exit_being_placed_it_waits_for_its_turn(live):
    watch = hold_and_watch(live, "semi_auto")
    with exit_guard.EXITS.one("live", POSITION) as busy:
        assert not busy
        watch.tick()
        assert (live.sent_now(), watch.set()) == ([], True)
    watch.tick()
    assert (live.sent_now(), watch.set()) == ([("SELL", LOT, "MARKET")], False)


def test_beside_an_approved_limit_close_upstox_does_not_list_yet_it_sends_nothing(live):
    """The limit close filled as it was placed and left no hold; the positions still show the lot.
    The stop is hit in that moment (v0.29.0 review, 3): it sold the lot a second time."""
    live.monkeypatch.setenv(SWITCH, "on")
    live.hold(LOT)
    watch = Watch(live)
    target = live.leave("app", kind="LIMIT", price=95)
    live.upstox.unlisted_for = 2  # for the watch's look, and for the close's own
    assert live.approve(target)["code"] == 200
    live.sent_now()
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == ([], 0, True)
    for order in live.upstox.orders:
        order["hidden"] = 0
    watch.tick()  # listed, with its fill: nothing is held, and the stop is done
    assert (live.sent_now(), live.net(), watch.set()) == ([], 0, False)


def test_a_close_that_waited_before_it_finds_nothing_left(world):
    """A Close pressed in Semi-Auto still waits when the stop is hit and goes: approved, it opens nothing."""
    world.monkeypatch.setenv(SWITCH, "on")
    world.hold(LOT)
    number = world.leave("close")
    world.sent_now()
    watch = Watch(world)
    watch.tick()
    assert world.net() == 0
    world.sent_now()
    assert world.approve(number)["code"] == 424
    assert (world.sent_now(), world.net()) == ([], 0)


def test_without_a_login_nothing_is_sent_and_nothing_waits(world):
    from database import auth_db

    world.monkeypatch.setenv(SWITCH, "on")
    watch = hold_and_watch(world, "semi_auto")
    held = surface_exits.Book(held=LOT)
    world.monkeypatch.setattr(scalp_stops, "held_now", lambda *_args: held)
    world.monkeypatch.setattr(auth_db, "get_auth_token_broker", lambda *_args: (None, None))
    watch.tick()
    assert (world.sent_now(), waiting(world), watch.set()) == ([], [], True)


# -- the mode, switched in the middle ----------------------------------------------------------------------------


def _as_the_positions_are_read(world, watch):
    real = scalp_stops.held_now
    return scalp_stops, "held_now", lambda *args: world.switch(OTHER[world.pipe]) or real(*args)


def _once_they_are_read(world, watch):
    real = scalp_stops.held_now

    def read(*args):
        book = real(*args)
        world.switch(OTHER[world.pipe])
        return book

    return scalp_stops, "held_now", read


def _as_the_close_is_made(world, watch):
    from blueprints import scalping

    real = scalping._current_mode
    return scalping, "_current_mode", lambda: world.switch(OTHER[world.pipe]) or real()


def _as_the_order_picks_its_pipe(world, watch):
    import services.place_order_service as service

    real = service.get_analyze_mode
    return service, "get_analyze_mode", lambda: world.switch(OTHER[world.pipe]) or real()


@pytest.mark.parametrize("order_mode", ["semi_auto", "auto"])
@pytest.mark.parametrize("switch", ["on", "off"])
@pytest.mark.parametrize(
    "at",
    [_as_the_positions_are_read, _once_they_are_read, _as_the_close_is_made,
     _as_the_order_picks_its_pipe],
    ids=lambda at: at.__name__.strip("_"),
)  # fmt: skip
def test_switched_in_the_middle_it_goes_in_neither_mode_and_stays_set(
    world, at, switch, order_mode
):
    """What was read of the position is one mode's book, and the stop was set in that mode."""
    if at is _as_the_order_picks_its_pipe and (switch, order_mode) == ("off", "semi_auto"):
        pytest.skip("a close that waits picks no pipe")
    world.monkeypatch.setenv(SWITCH, switch)
    watch = hold_and_watch(world, order_mode)
    with world.monkeypatch.context() as meanwhile:
        meanwhile.setattr(*at(world, watch))
        watch.tick()
    assert (waiting(world), watch.told, watch.events) == ([], [], [])
    assert (world.sent_now(), world.net(), watch.set()) == ([], LOT, True)
    world.switch(world.pipe)  # back again: the stop does what it was set for
    watch.tick()
    waits = (switch, order_mode) == ("off", "semi_auto")
    assert (world.net(), len(waiting(world))) == ((LOT, 1) if waits else (0, 0))


# -- what the terminal is told beside its stops -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("order_mode", "stage", "says"),
    [
        ("semi_auto", None, "semi_auto"),
        ("semi_auto", "off", "semi_auto"),
        ("semi_auto", "sandbox", {"live": "semi_auto", "analyze": None}),
        ("semi_auto", "on", None),
        ("auto", None, None),
        ("auto", "on", None),
    ],
)
def test_the_terminal_is_told_beside_its_stops_whether_a_close_would_wait(
    world, order_mode, stage, says
):
    from blueprints import scalping

    world.monkeypatch.setattr(scalping, "_notify_risk_monitor", lambda: None)  # its thread and feed
    if stage:
        world.monkeypatch.setenv(SWITCH, stage)
    world.switch(world.pipe, order_mode)
    want = says[world.pipe] if isinstance(says, dict) else says
    asked = {"symbol": CONTRACT, "exchange": "NFO", "product": "NRML", "current_sl": 90}
    for answer in (
        world.client.get("/scalping/api/sl").get_json(),
        world.post("/scalping/api/sl", **asked).get_json(),
    ):
        assert answer["status"] == "success"
        assert answer.get("closes_wait") == want


def test_an_order_mode_that_cannot_be_read_is_said_as_that(world):
    from database.order_mode import OrderMode
    from services import order_router_service as router

    world.switch(world.pipe, "auto")
    world.monkeypatch.setattr(router, "order_mode_for_api_key", lambda _key: OrderMode.UNKNOWN)
    assert scalp_stops.closes_wait(KEY, world.pipe) == {"closes_wait": "mode_unread"}
    watch = hold_and_watch(world, "auto")
    watch.tick()  # and nothing goes until it can be read: the stop stays
    assert (world.sent_now(), world.net(), watch.set(), watch.told) == ([], LOT, True, [])


# -- a close that could not be kept for approval ------------------------------------------------------------------


@pytest.fixture
def unwritable(monkeypatch):
    """The Action Center's table takes nothing."""
    from services import order_router_service as router

    monkeypatch.setattr(router, "create_pending_order", lambda *_args: None)


def test_a_close_that_could_not_be_kept_holds_nothing_back(live, unwritable):
    """Answered 500, it was held as one that may have gone: his Exit was refused for minutes."""
    live.hold(LOT)
    live.sent_now()
    live.switch("live", "semi_auto")
    asked = {**WHERE, "action": "SELL", "quantity": LOT, "expected_mode": "live", "may_wait": True}
    reply = live.post("/scalping/api/close_leg", **asked)
    assert (reply.status_code, reply.get_json()["message"]) == (424, kept.NOT_KEPT)
    assert exit_guard.EXITS.placed_lately("live") == set()
    assert (live.sent_now(), live.net()) == ([], LOT)


@pytest.mark.parametrize("named", [True, False], ids=["the app's own", "an outside platform's"])
def test_any_other_order_that_could_not_be_kept_is_answered_as_it_was(world, unwritable, named):
    world.switch(world.pipe, "semi_auto")
    body = {
        **WHERE,
        "action": "BUY",
        "quantity": LOT,
        "pricetype": "MARKET",
        "strategy": "TradingView",
    }
    more = {"expected_mode": world.pipe} if named else {}
    reply = world.post("/api/v1/placeorder", **body, **more)
    assert (reply.status_code, reply.get_json()) == (
        500,
        {"status": "error", "message": "Failed to queue order"},
    )


def test_a_release_ships_it_off():
    conf = Path(__file__).resolve().parents[2] / "ops" / "deploy" / "openalgo-env.conf"
    assert re.findall(rf"(?m)^{SWITCH}\s+(.+)$", conf.read_text("utf-8")) == ["off"]
