"""What the owner is told of a scalping stop whose close did not go, and how often (M6.9, v0.29.0:
`stop_told.py`): once a hit and cause, and once more when it has gone out after all.

Through the server's own watch over a fake Upstox account and the real sandbox (`approvals_world.py`,
`stop_watch.py`), with a clock moved by hand; and the record itself, which takes no clock of its own.
"""

from __future__ import annotations

import re
import threading
import types
from types import SimpleNamespace

import approvals_world
import httpx
import pytest
from approvals_world import CONTRACT, LOT, NAME, WORLDS, refusal
from stop_watch import KINDS, WHERE, hold_and_watch, together, waiting

from sudarshan.books import exit_guard, order_flags, scalp_stops, stop_told, surface_exits

LOST = httpx.ReadTimeout("The read operation timed out")
NO_FUNDS = "You need to add Rs 500 to place this order"
FREEZE = 1755  # NIFTY's freeze quantity in whole lots, as `route_world` gives it
NOW = r"\(\d\d:\d\d:\d\d\)"
LEAD = rf"Your stop on {NAME} as NRML was hit at 100\.00 {NOW}"
STAYS = r"The stop stays set and tries again\."
EXIT = r"To be out now, use Exit in Positions\."
BY_HAND = re.escape(exit_guard.CLOSE_BY_HAND)
#: The sandbox's. In Live he hears of it once it has filled (`stop_done.py`): `_says`.
AFTER_ALL = rf"The close of your stop on {NAME} as NRML has gone out after all: sell {{}} {NOW}\."
GONE = rf"{NAME} is not held as NRML any more {NOW}, so your stop on it is done\. Nothing more is sent\."


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    approvals_world.Live.forget()


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """The clock of what he is told, moved by hand."""
    hands = SimpleNamespace(now=1000.0)
    hands.monotonic, hands.time = lambda: hands.now, lambda: 1_798_260_000.0 + hands.now
    monkeypatch.setattr(stop_told, "time", hands)
    return hands


@pytest.fixture(params=["live", "analyze"])
def world(monkeypatch, request):
    made = WORLDS[request.param](monkeypatch)
    monkeypatch.delenv(order_flags.SCALP_STOP_AT_ONCE, raising=False)
    yield made
    assert len(exit_guard.EXITS) == 0
    made.rest()


@pytest.fixture
def live(monkeypatch):
    made = approvals_world.Live(monkeypatch)
    monkeypatch.delenv(order_flags.SCALP_STOP_AT_ONCE, raising=False)
    yield made
    assert len(exit_guard.EXITS) == 0
    made.rest()


def _refuse(world, words: str = NO_FUNDS, times: int = 1) -> None:
    """The next ``times`` orders are refused in ``words``."""
    if world.pipe == "live":
        world.upstox.says = [refusal(words)] * times
        return
    import services.sandbox_service as sandbox

    real, left = sandbox.sandbox_place_order, [words] * times

    def place(*args, **kwargs):
        if left:
            return False, {"status": "error", "message": left.pop(), "mode": "analyze"}, 400
        return real(*args, **kwargs)

    world.monkeypatch.setattr(sandbox, "sandbox_place_order", place)


def _tries(watch, clock, times: int = 5) -> list[int]:
    """How much he has been told after each try, three seconds apart."""
    told = []
    for _each in range(times):
        watch.tick()
        told.append(len(watch.told))
        clock.now += 3.0
    return told


def _says(world, pattern: str) -> re.Pattern:
    """A sentence as he reads it of a stop in this world's mode."""
    if world.pipe == "live":
        pattern = pattern.replace("has gone out after all", "has filled after all")
    else:
        pattern = "Sandbox: " + re.sub(r"^(Your|The) ", lambda word: word[0].lower(), pattern)
    return re.compile(pattern)


def _said(watch, *patterns: str) -> None:
    """He was told exactly these, on Telegram and on the screens alike."""
    assert len(watch.told) == len(patterns), watch.told
    for told, pattern in zip(watch.told, patterns, strict=True):
        assert _says(watch.world, pattern).fullmatch(told), told
    assert [event[1]["says"] for event in watch.events] == watch.told
    assert not re.search(
        r"\bUDAPI|\borderid\b|\b[45]\d\d\b(?! )|arm(ed|ing)?\b", " ".join(watch.told)
    )


def _tones(watch) -> list[tuple[str, bool]]:
    assert all(name == "scalping_sl_update" and WHERE.items() <= more.items()
               for name, more in watch.events)  # fmt: skip
    return [(more["tone"], more["cleared"]) for _name, more in watch.events]


# -- refused -------------------------------------------------------------------------------------------------


def test_refused_he_is_told_at_once_and_once_and_again_when_it_has_gone(world, clock):
    watch = hold_and_watch(world, "auto")
    _refuse(world, times=4)
    assert _tries(watch, clock) == [1, 1, 1, 1, 2]  # four refusals, then it goes
    refused = (
        rf"{LEAD}, but its close, sell {LOT}, was refused: {NO_FUNDS}\. The position is still open\. "
        rf"{STAYS} {EXIT}"
    )
    _said(watch, refused, AFTER_ALL.format(LOT))
    assert _tones(watch) == [("error", False), ("success", True)]
    assert (world.net(), watch.set()) == (0, False)
    watch.tick()
    assert len(watch.told) == 2


def test_what_was_hit_first_is_what_he_reads(live, clock):
    """The price and the time of the hit, not those of the try that he is told at."""
    watch = hold_and_watch(live, "auto")
    live.upstox.down = {"positions"}
    first = clock.time()
    _tries(watch, clock, 3)
    watch.tick(97.0)
    assert f"was hit at 100.00 ({exit_guard.clock(first)})" in watch.told[0]


@pytest.mark.parametrize("kind", KINDS)
def test_a_target_and_a_trail_are_named_as_that(world, clock, kind):
    watch = hold_and_watch(world, "auto", kind)
    _refuse(world)
    _tries(watch, clock, 2)
    _stop, what, happened = KINDS[kind]
    refused, after_all = watch.told
    assert f"our {what} on {NAME} as NRML {happened} at 100.00" in refused
    assert f"The {what} stays set and tries again." in refused
    has = "has filled" if world.pipe == "live" else "has gone out"
    assert f"close of your {what} on {NAME} as NRML {has} after all" in after_all


def test_a_refusal_without_a_word_is_said_as_that(live, clock):
    watch = hold_and_watch(live, "auto")
    _refuse(live, "")
    watch.tick()
    assert (
        f"its close, sell {LOT}, was refused, and no reason was given. The position"
        in watch.told[0]
    )


def test_a_part_of_it_refused(live, clock):
    watch = hold_and_watch(live, "auto", held=FREEZE + LOT)
    live.upstox.says = [None, refusal(NO_FUNDS), refusal(NO_FUNDS)]
    assert _tries(watch, clock, 3) == [1, 2, 3]
    part = (
        rf"{LEAD}, but only {FREEZE} of its close, sell {FREEZE + LOT}, went out\. The rest was refused: "
        rf"{NO_FUNDS}\. What is left is still open\. {STAYS} {EXIT}"
    )
    rest = (
        rf"{LEAD}, but its close, sell {LOT}, was refused: {NO_FUNDS}\. The position is still open\. "
        rf"{STAYS} {EXIT}"
    )
    _said(watch, part, rest, AFTER_ALL.format(LOT))


def test_a_part_refused_and_one_not_answered(live, clock):
    watch = hold_and_watch(live, "auto", held=2 * FREEZE + LOT)
    live.upstox.says = [None, refusal(NO_FUNDS), LOST]
    watch.tick()
    _said(watch, (
        rf"{LEAD}, but only {FREEZE} of its close, sell {2 * FREEZE + LOT}, went out\. Part of the rest "
        rf"was refused: {NO_FUNDS}\. For part of it no answer came, and it may have gone through\. What "
        rf"is left is still open\. {STAYS} {BY_HAND}"
    ))  # fmt: skip


# -- it could not be sent for about ten seconds ------------------------------------------------------------------


def _lasts(why: str) -> str:
    return rf"{LEAD}, and its close is not done after 9 seconds{why}"


def _unread(what: str) -> str:
    return _lasts(
        rf": {what}, so how much you hold is not known\. The position may still be open\. {STAYS} "
    )


def test_what_is_held_cannot_be_read(world, clock):
    """A moment of it is no news. Told once, with the way out that does not need the read."""
    watch = hold_and_watch(world, "auto")
    with world.monkeypatch.context() as patch:
        if world.pipe == "live":
            patch.setattr(world.upstox, "down", {"positions"})
        else:
            no = lambda *_args: (False, {}, 500)  # noqa: E731
            patch.setattr("services.sandbox_service.sandbox_get_positions", no)
        assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    watch.tick()
    live = world.pipe == "live"
    what = (
        r"Upstox's positions could not be read"
        if live
        else r"the sandbox's positions could not be read"
    )
    _said(watch, _unread(what) + (BY_HAND if live else EXIT), AFTER_ALL.format(LOT))
    assert _tones(watch) == [("warning", False), ("success", True)]


@pytest.mark.parametrize(
    ("book", "what"),
    [
        (surface_exits.Book(orders_read=False), "Upstox's orders could not be read"),
        (surface_exits.Book(listed=False), "Upstox's positions do not list it"),
        (surface_exits.Book(), "Upstox's positions and orders do not add up for it"),
    ],
)
def test_what_is_held_cannot_be_told(live, clock, monkeypatch, book, what):
    watch = hold_and_watch(live, "auto")
    monkeypatch.setattr(surface_exits, "upstox_book", lambda *_args: book)
    assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    _said(watch, _unread(what) + BY_HAND)


def test_read_a_moment_before_and_not_under_the_claim(live, clock, monkeypatch):
    watch = hold_and_watch(live, "auto")
    held = surface_exits.Book(held=LOT)
    monkeypatch.setattr(scalp_stops, "held_now", lambda *_args: held)
    live.upstox.down = {"orders"}
    _tries(watch, clock)
    _said(
        watch, _unread("Upstox's positions or orders could not be read, or do not add up") + BY_HAND
    )


@pytest.mark.parametrize("switch", ["on", "off"])
def test_not_logged_in(live, clock, monkeypatch, switch):
    from database import auth_db

    monkeypatch.setenv(order_flags.SCALP_STOP_AT_ONCE, switch)
    watch = hold_and_watch(live, "auto")
    monkeypatch.setattr(auth_db, "get_auth_token_broker", lambda *_args: (None, None))
    assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    why = r": the app is not logged in to Upstox\. Log in again\. The position may still be open\. "
    _said(watch, _lasts(rf"{why}{STAYS} {BY_HAND}"))


def _his_exit_is_being_placed(live, watch):
    return exit_guard.EXITS.one("live", ("NFO", CONTRACT, "NRML"))


def _an_exit_still_works(live, watch):
    live.upstox.fills = [0]
    order = live.upstox._order("SELL", LOT, CONTRACT, "D", "MARKET", 0)
    exit_guard.exit_placed("live", "NFO", CONTRACT, "NRML", (order["order_id"],))


def _its_answer_was_lost(live, watch):
    live.upstox.says, live.upstox.fills = [LOST], [0]
    live.upstox.unlisted_for = 1000


@pytest.mark.parametrize(
    ("happens", "says"),
    [
        (
            _his_exit_is_being_placed,
            rf"An exit for {NAME} is already on its way \(sent \d\d:\d\d:\d\d\)\. Check Orders, and exit it "
            r"again only if it is still open\.",
        ),
        (
            _an_exit_still_works,
            rf"The earlier exit for {NAME} \(order ending \d{{4}}, sent \d\d:\d\d:\d\d\) is still working at "
            r"Upstox, so no exit was sent\. Cancel or modify it in Orders, then exit\.",
        ),
        (
            _its_answer_was_lost,
            rf"The earlier exit for {NAME} \(sent \d\d:\d\d:\d\d\) is not confirmed: it may have gone "
            r"through, and Upstox's positions can take a minute to show it, so no exit was sent\. Check "
            r"Orders: if that exit is not there and the position is still open, close it in the Upstox app "
            r"with a market order; SUDARSHAN then sends nothing\. Do not leave a limit order waiting there: "
            r"SUDARSHAN's exit can still go, and both would fill\.",
        ),
    ],
    ids=lambda each: each.__name__.strip("_") if callable(each) else "",
)
def test_another_exit_is_in_the_way(live, clock, happens, says):
    watch = hold_and_watch(live, "auto")
    placed = happens(live, watch)
    if placed is None:
        assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    else:
        with placed as busy:
            assert not busy
            assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    _said(watch, _lasts(rf"\. {says} {STAYS}"))


def test_the_orders_wait_or_not_cannot_be_read(world, clock, monkeypatch):
    from database.order_mode import OrderMode
    from services import order_router_service as router

    watch = hold_and_watch(world, "auto")
    monkeypatch.setattr(router, "order_mode_for_api_key", lambda _key: OrderMode.UNKNOWN)
    assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    why = r": the app could not read whether your orders wait for your approval\. The position is still open\."
    _said(watch, _lasts(rf"{why} {STAYS} {EXIT}"))


def test_it_could_not_be_kept_for_his_approval(world, clock, monkeypatch):
    from services import order_router_service as router

    monkeypatch.setattr(router, "create_pending_order", lambda *_args: None)
    watch = hold_and_watch(world, "semi_auto")
    assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    why = r": it has to wait for your approval, and the app could not write it down\."
    _said(watch, _lasts(rf"{why} The position is still open\. {STAYS} {EXIT}"))
    assert watch.set() and waiting(world) == []


def test_upstox_takes_no_more_for_now(live, clock, monkeypatch):
    from broker.upstox.api import order_api
    from utils.broker_backpressure import BROKER_BUSY_MESSAGE, BrokerBusyError

    def busy(*_args):
        raise BrokerBusyError(BROKER_BUSY_MESSAGE)

    watch = hold_and_watch(live, "auto")
    monkeypatch.setattr(order_api, "place_order_api", busy)
    assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    why = r": Upstox takes only so many requests at a time, and its turn has not come\."
    _said(watch, _lasts(rf"{why} The position is still open\. {STAYS} {BY_HAND}"))


def test_no_api_key(world, clock, monkeypatch):
    watch = hold_and_watch(world, "auto")
    monkeypatch.setattr(watch.monitor, "_resolve_auth", lambda: None)
    assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    why = r": the app has no API key to send it with\. Make one on the API Key page\."
    _said(watch, _lasts(rf"{why} The position may still be open\. {STAYS} {EXIT}"))


def test_something_went_wrong(world, clock, monkeypatch):
    def broken(*_args):
        raise RuntimeError("no such column")

    watch = hold_and_watch(world, "auto")
    monkeypatch.setattr(scalp_stops, "close", broken)
    assert _tries(watch, clock) == [0, 0, 0, 1, 1]
    why = r": something went wrong in the app\. The position may still be open\."
    _said(watch, _lasts(rf"{why} {STAYS} {EXIT}"))


def test_one_try_that_took_that_long_by_itself(live, clock):
    """Upstox answered nothing for two minutes: he is not left for three tries more."""
    watch = hold_and_watch(live, "auto")
    live.upstox.on = {"place": [lambda: setattr(clock, "now", clock.now + 120.0)]}
    live.upstox.says = [LOST]
    watch.tick()
    says = r"This exit is not confirmed: it may have gone through\. Check Orders before sending it again\."
    _said(watch, rf"{LEAD}, and its close is not done after 2 minutes\. {says} {STAYS}")


@pytest.fixture
def out(world, clock, monkeypatch):
    """A stop whose close is out: `out.reached` it, and `out.answers` when it is let. The watch sends it
    on a worker of its own, as in the app, and `out.tick` gives a price meanwhile."""
    from services import scalping_risk_monitor_service as service

    watch = hold_and_watch(world, "auto")
    reached, answers = threading.Event(), threading.Event()

    def wait() -> None:
        reached.set()
        assert answers.wait(60)

    if world.pipe == "live":
        world.upstox.on = {"place": [wait]}
    else:
        import services.sandbox_service as sandbox

        real, waits = sandbox.sandbox_place_order, [wait]
        place = lambda *args, **kwargs: (waits and waits.pop()()) or real(*args, **kwargs)  # noqa: E731
        monkeypatch.setattr(sandbox, "sandbox_place_order", place)
    dispatch = types.MethodType(service.ScalpingRiskMonitor._dispatch_exit, watch.monitor)
    monkeypatch.setattr(watch.monitor, "_dispatch_exit", dispatch)
    monkeypatch.setattr(service, "time", clock)
    mine = set(threading.enumerate())

    def joined() -> None:
        for thread in set(threading.enumerate()) - mine:
            if thread.name == "scalping-exit-told" or answers.is_set():
                thread.join(60)
                assert not thread.is_alive()

    def tick(later: float) -> int:
        clock.now += later
        watch.tick()
        assert reached.wait(60)
        joined()
        return len(watch.told)

    yield SimpleNamespace(watch=watch, tick=tick, answers=answers, joined=joined)
    answers.set()
    joined()


def test_a_close_that_is_not_answered_is_told_while_it_is_out(out, world):
    assert [out.tick(later) for later in (0, 3, 5, 1, 3, 60)] == [0, 0, 0, 1, 1, 1]
    who = "Upstox" if world.pipe == "live" else "the sandbox"
    by_hand = BY_HAND.removeprefix(re.escape("If you want out now, "))
    then = by_hand if world.pipe == "live" else r"exit it in Positions\."
    said = (
        rf"{LEAD}, and {who} has not answered its close for 9 seconds: it may have gone through\. Check "
        rf"Orders: if it is not there and the position is still open, {then}"
    )
    out.answers.set()
    out.joined()
    assert (world.net(), out.watch.set()) == (0, False)
    _said(out.watch, said, AFTER_ALL.format(LOT))


def test_what_was_not_told_while_it_was_out_is_not_told_after(out, world):
    assert [out.tick(later) for later in (0, 8)] == [0, 0]
    out.answers.set()
    out.joined()
    assert (world.net(), out.watch.set(), out.watch.told) == (0, False, [])


def test_a_try_that_has_just_begun_is_waited_for_however_long_the_hit_lasts(out, world):
    """The hit is a minute old, this try is not."""
    state = dict(out.watch.monitor._states[out.watch.key])
    before = stop_told.Hit(state, "sl", 100.0, lambda: True)
    before.answered((False, {"message": NO_FUNDS}, 400), "SELL", LOT)
    assert [out.tick(later) for later in (60, 8, 1)] == [1, 1, 2]


def test_he_removes_the_stop_while_its_close_is_out(out, world):
    out.tick(0)
    out.watch.remove()
    assert out.tick(9) == 0


def test_each_cause_is_told_once_while_the_hit_lasts(live, clock):
    watch = hold_and_watch(live, "auto")
    for _round in range(2):
        _refuse(live)
        watch.tick()
        live.upstox.down = {"positions"}
        clock.now += 9.0
        watch.tick()
        live.upstox.down = set()
        clock.now += 3.0
    assert [each.split(", ")[1][:14] for each in watch.told] == ["but its close", "and its close "]


# -- how it ends ------------------------------------------------------------------------------------------------


def test_he_exits_by_hand_after_he_was_told(world, clock):
    watch = hold_and_watch(world, "auto")
    _refuse(world)
    watch.tick()
    world.sent_now()
    world.closed_by_hand("SELL", LOT)
    _tries(watch, clock, 2)
    assert (world.sent_now(), world.net(), watch.set()) == ([], 0, False)
    assert len(watch.told) == 2
    assert _says(world, GONE).fullmatch(watch.told[1]), watch.told
    assert _tones(watch)[1] == ("info", True)


def test_he_exits_as_the_close_is_sized_after_he_was_told(live, clock):
    """The book read under the claim says it, the one before it did not yet."""
    watch = hold_and_watch(live, "auto")
    _refuse(live)
    watch.tick()
    live.upstox.on = {"orders": [None, lambda: live.upstox.fill("SELL", LOT)]}
    watch.tick()
    assert (live.net(), watch.set(), len(watch.told)) == (0, False, 2)
    assert re.fullmatch(GONE, watch.told[1])


def test_with_more_filled_meanwhile_he_reads_that_it_has_gone_when_all_of_it_has(live, clock):
    watch = hold_and_watch(live, "auto")
    _refuse(live)
    watch.tick()
    live.upstox.on = {"orders": [None, lambda: live.upstox.fill("BUY", LOT)]}
    watch.tick()
    assert (live.net(), len(watch.told)) == (LOT, 1)
    watch.tick()
    assert (live.net(), len(watch.told)) == (0, 2)
    assert _says(live, AFTER_ALL.format(LOT)).fullmatch(watch.told[1])


def test_a_close_whose_answer_was_lost_and_that_went(live, clock):
    watch = hold_and_watch(live, "auto")
    live.upstox.says, live.upstox.unlisted_for = [LOST], 6
    assert _tries(watch, clock) == [0, 0, 0, 1, 2]
    assert re.fullmatch(GONE, watch.told[1]) and not watch.set()


def test_in_semi_auto_switched_on_meanwhile_he_reads_that_it_waits(world, clock):
    watch = hold_and_watch(world, "auto")
    _refuse(world)
    watch.tick()
    world.switch(world.pipe, "semi_auto")
    watch.tick()
    assert (len(waiting(world)), watch.set(), len(watch.told)) == (1, False, 2)
    assert "waits for your approval in the Action Center" in watch.told[1]
    assert len(stop_told.HITS) == 0


def test_held_in_another_product_now_the_stop_ends_and_he_is_told(live, clock):
    """He converted it, in the Upstox app or here: its stop looked after nothing, without a word."""
    watch = hold_and_watch(live, "auto")
    live.upstox.rows, live.upstox.orders = [], []
    live.upstox.hold(LOT, product="MIS")
    assert _tries(watch, clock, 2) == [1, 1]
    assert (live.sent_now(), live.net(), watch.set()) == ([], LOT, False)
    _said(watch, (
        rf"{LEAD}, but nothing is held as NRML any more: you hold {LOT} as MIS\. Nothing was sent, and this "
        r"stop is done: it does not look after what you hold as MIS\. Set one there if it has none, or use "
        r"Exit in Positions to be out\."
    ))  # fmt: skip
    assert _tones(watch) == [("error", True)]


def test_held_the_other_way_in_another_product_is_not_that_position(live, clock):
    watch = hold_and_watch(live, "auto")
    live.upstox.rows, live.upstox.orders = [], []
    live.upstox.hold(-LOT, product="MIS")
    watch.tick()
    assert (watch.told, watch.set()) == ([], False)


# -- when he is not told --------------------------------------------------------------------------------------------


def test_as_it_should_be_nothing_is_said(world, clock):
    watch = hold_and_watch(world, "auto")
    watch.tick()
    assert (world.net(), watch.set(), watch.told, watch.events) == (0, False, [], [])


@pytest.mark.parametrize("does", ["remove", "set_another"])
def test_of_a_stop_he_removed_or_changed_nothing_is_said(live, clock, does):
    watch = hold_and_watch(live, "auto")
    live.upstox.on = {"place": [getattr(watch, does)]}
    _refuse(live)
    watch.tick()
    assert (live.net(), watch.told, len(stop_told.HITS)) == (LOT, [], 0)


def test_switched_to_the_other_mode_meanwhile_nothing_is_said(world, clock):
    from blueprints import scalping

    watch = hold_and_watch(world, "auto")
    other = "analyze" if world.pipe == "live" else "live"
    real = scalping._current_mode
    with world.monkeypatch.context() as patch:
        patch.setattr(scalping, "_current_mode", lambda: world.switch(other) or real())
        for _each in range(5):
            world.switch(world.pipe)
            watch.tick()
            clock.now += 3.0
    assert (world.net(), watch.told, len(stop_told.HITS)) == (LOT, [], 0)


@pytest.mark.parametrize(
    "where", ["sudarshan.guard.gate._tell_owner", "extensions.emit_from_any_thread"]
)
def test_words_that_cannot_be_said_cost_no_close(world, clock, monkeypatch, where):
    def broken(*_args):
        raise RuntimeError("no network")

    watch = hold_and_watch(world, "auto")
    monkeypatch.setattr(where, broken)
    _refuse(world)
    watch.tick()
    assert (world.net(), watch.set()) == (LOT, True)
    watch.tick()
    assert (world.net(), watch.set()) == (0, False)


def test_what_went_wrong_after_the_close_is_not_said_of_the_close(world, clock):
    """It went out; the stop could not be taken out of its table for a while."""
    from database import scalping_db

    class Locked:
        def query(self, *_what):
            raise RuntimeError("database is locked")

        def rollback(self) -> None: ...
        def remove(self) -> None: ...

    watch, real = hold_and_watch(world, "auto"), scalp_stops.close

    def slow(*args):  # so that what went wrong after it would be told at once
        answer = real(*args)
        clock.now += 12.0
        return answer

    with world.monkeypatch.context() as patch:
        patch.setattr(scalping_db, "db_session", Locked())
        patch.setattr(scalp_stops, "close", slow)
        _tries(watch, clock)
    assert (world.net(), watch.told) == (0, [])


# -- two at once, and a restart -------------------------------------------------------------------------------------


@pytest.mark.parametrize("round_", range(3))
def test_two_workers_refused_at_the_same_moment_tell_him_once(live, clock, round_):
    watch = hold_and_watch(live, "auto")
    _refuse(live, times=2)
    live.fresh()
    state = dict(watch.monitor._states[watch.key])
    work = lambda: watch.monitor._exit_and_after(watch.key, dict(state), "sl", 100.0)  # noqa: E731
    assert together(work, work) == []
    assert len(watch.told) == 1


def test_after_a_restart_he_is_told_once_more_at_most(live, clock, monkeypatch):
    watch = hold_and_watch(live, "auto")
    _refuse(live, times=4)
    _tries(watch, clock, 2)
    monkeypatch.setattr(stop_told, "HITS", stop_told.Hits())
    assert _tries(watch, clock, 3) == [2, 2, 3]
    assert _says(live, AFTER_ALL.format(LOT)).fullmatch(watch.told[2])


# -- the record ---------------------------------------------------------------------------------------------------------


def _hits(*tries: tuple[float, str], stop: tuple = ("a",)) -> list[bool]:
    hits = stop_told.Hits()
    return [_failed(hits, at, cause, stop) for at, cause in tries]


def _failed(hits, at: float, cause: str, stop: tuple = ("a",)) -> bool:
    return hits.failed(stop, cause, stop_told._Kept(at, at, 100.0, at), at) is not None


def test_the_record_tells_a_refusal_at_once_and_the_rest_after_about_ten_seconds():
    refused, unread = stop_told.REFUSED, stop_told.NOT_KNOWN
    assert _hits((0, refused), (3, refused), (290, refused)) == [True, False, False]
    assert _hits((0, unread), (3, unread), (8.9, unread), (9, unread), (12, unread)) == [
        False, False, False, True, False,
    ]  # fmt: skip
    assert _hits((0, unread), (3, refused), (9, unread), (12, unread)) == [False, True, True, False]


def test_a_hit_is_over_when_no_try_fails_for_five_minutes():
    refused = stop_told.REFUSED
    assert _hits((0, refused), (300, refused), (600.1, refused)) == [True, False, True]
    hits = stop_told.Hits()
    _failed(hits, 0, refused)
    _failed(hits, 1000, stop_told.NOT_KNOWN)  # another hit, of which he was told nothing yet
    assert hits.ended(("a",)) is True  # but he never read how the first one ended
    assert hits.ended(("a",)) is False


def test_nothing_is_owed_of_what_he_was_not_told():
    hits = stop_told.Hits()
    _failed(hits, 0, stop_told.HELD)
    assert hits.ended(("a",)) is False
    _failed(hits, 0, stop_told.MOVED)  # that one said that the stop is done
    assert hits.ended(("a",)) is False


def test_the_record_stays_small():
    hits = stop_told.Hits()
    for number in range(500):
        _failed(hits, float(number), stop_told.REFUSED, (number,))
    assert len(hits) <= stop_told.KEPT_AT_MOST + 1
    _failed(hits, 499 + stop_told.OWED_FOR_S + 1, stop_told.HELD, ("new",))
    assert len(hits) == 1


def test_a_stop_moved_to_another_price_is_another_stop(live, clock):
    watch = hold_and_watch(live, "auto")
    _refuse(live, times=2)
    watch.tick()
    watch.set_another(initial_sl=100.5, current_sl=100.5)
    watch.tick()
    assert len(watch.told) == 2
