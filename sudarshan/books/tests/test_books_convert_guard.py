"""A position being converted is held from every exit (M6.9): from before the read the conversion is
sized from until Upstox's positions show it, or a minute (sudarshan/books/exit_guard.py)."""

from __future__ import annotations

import threading

import pytest

from sudarshan.books import exit_guard
from sudarshan.books.exit_guard import CONVERSION_SHOWS_WITHIN_S, ExitsInFlight

CE = ("NFO", "NIFTY29DEC2625900CE", "MIS")
KEPT = ("NFO", "NIFTY29DEC2625900CE", "NRML")


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = 1000.0

    monkeypatch.setattr(exit_guard.time, "monotonic", lambda: Clock.now)
    return Clock


def test_no_exit_of_it_starts_while_it_is_converted_and_every_other_goes():
    exits = ExitsInFlight()
    with exits.converting("live", CE) as busy:
        assert busy is None
        with exits.one("live", CE) as said:
            assert "was being converted from MIS" in said and "no exit was sent" in said
        with exits.one("live", CE, order=True) as said:
            assert "this order was not sent" in said
        assert "converted" in exits.why_busy("live", CE)
        assert list(exits.busy("live")) == [CE]  # Exit all leaves it out, with the sentence
        for other in (KEPT, ("NFO", "NIFTY29DEC2626000CE", "MIS")):
            with exits.one("live", other) as said:
                assert said is None
        with exits.one("sandbox", CE) as said:
            assert said is None
    with exits.one("live", CE) as said:  # nothing was sent, or the positions show it
        assert said is None
    assert exits.busy("live") == {}


def test_it_waits_for_an_exit_an_exit_all_and_another_conversion():
    exits = ExitsInFlight()
    with exits.one("live", CE), exits.converting("live", CE) as busy:
        assert "is already on its way" in busy
    with exits.every("live"), exits.converting("live", CE) as busy:
        assert busy == exit_guard.EXIT_ALL_BEING_PLACED
    with exits.converting("live", CE), exits.converting("live", CE) as busy:
        assert "was being converted" in busy
    exits.placed("live", CE)  # an exit whose answer named no order, just now
    with exits.converting("live", CE) as busy:
        assert "is already on its way" in busy
    assert exits._converting == {} and exits._positions == {}


def test_one_the_positions_do_not_show_holds_exits_for_a_minute_and_no_longer(clock):
    exits = ExitsInFlight()
    with exits.converting("live", CE):
        exits.conversion_unseen("live", CE)
    clock.now += CONVERSION_SHOWS_WITHIN_S - 1
    with exits.one("live", CE) as said:
        assert "do not show it yet" in said
    with exits.converting("live", CE) as busy:
        assert "was being converted" in busy
    assert list(exits.busy("live")) == [CE]
    clock.now += 1
    with exits.one("live", CE) as said:
        assert said is None
    assert exits.busy("live") == {} and exits._converting == {}


def test_a_note_nobody_asks_about_again_goes_at_the_next_conversion(clock):
    exits = ExitsInFlight()
    for n in range(50):
        with exits.converting("live", ("NFO", f"C{n}", "MIS")) as busy:
            assert busy is None
            exits.conversion_unseen("live", ("NFO", f"C{n}", "MIS"))
    clock.now += CONVERSION_SHOWS_WITHIN_S
    with exits.converting("live", CE):
        assert list(exits._converting) == [("live", *CE)]


def test_forty_at_once_claim_one_conversion():
    exits, ready, won = ExitsInFlight(), threading.Barrier(40), []
    leave = threading.Event()

    def take():
        ready.wait()
        with exits.converting("live", CE) as busy:
            if busy is None:
                won.append(1)
                leave.wait(5)

    threads = [threading.Thread(target=take) for _ in range(40)]
    for each in threads:
        each.start()
    for each in threads[:]:
        each.join(0.05)
    leave.set()
    for each in threads:
        each.join()
    assert len(won) == 1 and exits._converting == {}


# ---- held until the books add up (v0.27.0 review 3) ------------------------------------------------


def held(exits, check, **more):
    with exits.converting("live", CE):
        exits.conversion_unseen("live", CE, check, also=KEPT, **more)


def test_a_conversion_with_a_look_holds_both_products_until_the_look_says_they_add_up(clock):
    exits, answers, asked = ExitsInFlight(), [None, False, True], []

    def check():
        asked.append(clock.now)
        return answers.pop(0)

    held(exits, check)
    clock.now += CONVERSION_SHOWS_WITHIN_S - 1
    assert "do not show it yet" in exits.why_busy("live", CE) and asked == []  # not before it
    clock.now += 1
    assert "do not show it yet" in exits.why_busy("live", KEPT)  # the books did not answer
    assert "do not show it yet" in exits.why_busy("live", CE) and len(asked) == 1  # not so soon
    clock.now += exit_guard.CONVERSION_CHECK_EVERY_S
    with exits.one("live", KEPT) as said:  # they do not add up: said so, for both products
        assert "do not add up for it yet, so no exit was sent" in said
    assert set(exits.busy("live")) == {CE, KEPT} and len(asked) == 2
    with exits.converting("live", CE) as busy:
        assert "do not add up" in busy
    clock.now += exit_guard.CONVERSION_CHECK_EVERY_S
    with exits.one("live", CE) as said:
        assert said is None
    assert exits.busy("live") == {} and exits._converting == {} and len(asked) == 3


def test_a_look_that_breaks_keeps_the_hold_and_the_next_caller_is_not_stuck(clock):
    exits = ExitsInFlight()
    held(exits, lambda: 1 / 0, wait=0.0)
    for _ in range(3):
        assert exits.why_busy("live", CE) is not None
        clock.now += exit_guard.CONVERSION_CHECK_EVERY_S
    assert not next(iter(exits._converting.values())).checking


def test_it_is_not_kept_past_the_longest_hold_and_settling_lets_both_go(clock):
    exits = ExitsInFlight()
    held(exits, lambda: False, wait=0.0, unmatched=True, looked=True)
    clock.now += exit_guard.EXIT_HOLD_KEPT_AT_MOST_S + 1
    assert exits.busy("live") == {} and exits._converting == {}
    with exits.converting("live", CE):
        exits.conversion_unseen("live", CE, lambda: False, also=KEPT)
        exits.conversion_settled("live", CE)
        assert exits.why_busy("live", KEPT) is None
    assert exits._converting == {}


def test_forty_exits_at_once_make_one_look_and_none_waits_for_it():
    """Real threads released together (gthread): the look reads Upstox, so one caller makes it,
    outside the lock; the other thirty-nine are answered from what is known, at once."""
    exits, ready, looks = ExitsInFlight(), threading.Barrier(40), []
    looking, leave, said = threading.Event(), threading.Event(), []

    def check():
        looks.append(1)
        looking.set()
        leave.wait(5)
        return True

    held(exits, check, wait=0.0)

    def ask():
        ready.wait()
        said.append(exits.why_busy("live", KEPT))

    threads = [threading.Thread(target=ask) for _ in range(40)]
    for each in threads:
        each.start()
    assert looking.wait(5)
    for each in threads:
        each.join(0.2)
    assert sum(each.is_alive() for each in threads) == 1  # only the one that looks
    assert len(said) == 39 and all(said)
    leave.set()
    for each in threads:
        each.join(5)
    assert len(looks) == 1 and said.count(None) == 1 and exits._converting == {}
