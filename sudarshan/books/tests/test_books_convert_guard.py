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
