"""M9.20: ``loop_evidence``, what the loop-lag test leaves with a window over its limit.

Each case makes one kind of stall on purpose and reads the line back: the write's own run with its
thread asleep, a read that held the store thread, a thread of another test that had the CPU. None
of them judges a wall clock from above, so a busy machine cannot fail them.
"""

from __future__ import annotations

import threading
import time

import loop_evidence
import pytest
from loop_evidence import Evidence, counters

from sudarshan.screener import store as store_module
from sudarshan.screener.store import OWNER, ScreenerStore

#: ``counters`` leaves out what a kernel does not keep, and GitHub's x86 machines keep no time for
#: each thread (``schedstat``). The machines that run CI and the release build do.
each_thread = pytest.mark.skipif(not counters().threads, reason="this kernel times no thread")


@pytest.fixture
def store(tmp_path):
    made = ScreenerStore(tmp_path / "screener.db")
    try:
        yield made
    finally:
        made.close()
        store_module.stop()


def written(seen: Evidence, store, fn) -> dict:
    """One write as the feed's job makes it, and what was seen beside it."""
    seen.mark()
    asked = time.perf_counter()
    store.write(OWNER, fn)
    answered = time.perf_counter()
    seen.wrote(fn, asked, answered)
    seen.stood(answered - asked)
    return seen.facts()


@each_thread
def test_a_write_that_sleeps_shows_a_long_run_and_a_thread_without_work(store):
    """A stall inside the write (a slow disk) is in its run, and the store thread had no CPU."""
    seen = Evidence()

    def slow(tx):
        time.sleep(0.15)

    with seen.watching():
        found = written(seen, store, slow)
    assert found["ran"] >= 150 and found["span"] >= found["queued"] + found["ran"], seen.line()
    (spent,) = [v for name, v in found["threads"] if name.startswith(store_module.THREAD_PREFIX)]
    assert spent.cpu < found["ran"] / 2, seen.line()
    assert "write slow" not in seen.line(), seen.line()  # its own run is not what it waited for
    assert f"and ran {found['ran']:.0f} ms" in seen.line(), seen.line()


def test_a_read_that_held_the_store_thread_is_named(store):
    """The op's own hold is in the write's wait, with the read that held the thread and its ms."""
    seen, begun = Evidence(), threading.Event()

    def held(tx):
        begun.set()
        while store_module._executor()._work_queue.empty():  # until the write stands behind it
            time.sleep(0.001)
        time.sleep(0.08)

    with seen.watching():
        reader = threading.Thread(target=store.read, args=(OWNER, held))
        reader.start()
        assert begun.wait(30)
        found = written(seen, store, lambda tx: None)
        reader.join()
    ((what, ms),) = found["meanwhile"]
    assert what == "read held" and ms >= 80 and found["queued"] >= 80, seen.line()
    assert "for the store thread (it did read held " in seen.line(), seen.line()


@each_thread
def test_the_thread_that_had_the_cpu_is_named():
    """A thread of another test that works while the loop stands still is named with its CPU time,
    and the process's own total is beside it."""
    worked, leave = threading.Event(), threading.Event()

    def neighbour():
        while time.thread_time() < 0.06:  # this thread's own, however busy the machine is
            sum(range(1000))
        worked.set()
        leave.wait(30)

    seen = Evidence()
    thread = threading.Thread(target=neighbour, name="left-by-another-test", daemon=True)
    thread.start()
    try:
        assert worked.wait(30)
        seen.stood(0.06)
    finally:
        leave.set()
        thread.join()
    found = seen.facts()
    name, spent = max(found["threads"], key=lambda one: one[1].cpu)
    assert name == "left-by-another-test" and spent.cpu >= 50 and found["cpu"] >= 50, seen.line()
    assert f"left-by-another-test {spent.cpu:.0f}/" in seen.line(), seen.line()


def test_only_the_longest_stand_still_is_kept_and_a_short_one_says_nothing(store):
    seen = Evidence()
    seen.stood(loop_evidence.WORTH_S / 2)
    assert seen.facts() == {} and seen.line() == "the loop never stood still 30 ms"
    seen.stood(0.2)
    first = seen.span
    seen.stood(0.1)
    assert seen.span is first and seen.longest == 0.2
    seen.clear()
    assert seen.facts() == {}


def test_the_kernels_counters_are_read_as_they_are_written(tmp_path):
    """The two a test cannot bring about, a thread taken off its CPU and the host's steal, are read
    from files in the kernel's own form. A thread that has gone, or a kernel that keeps none of
    it, is left out."""
    task = tmp_path / "self" / "task"
    for tid, forced in (("11", 7), ("12", 0)):
        (task / tid).mkdir(parents=True)
        (task / tid / "schedstat").write_text("98000000 41000000 23\n")
        (task / tid / "status").write_text(
            f"Name:\tpython\nvoluntary_ctxt_switches:\t150\nnonvoluntary_ctxt_switches:\t{forced}\n"
        )
    (task / "13").mkdir()  # ended between the listing and the reading
    (tmp_path / "stat").write_text("cpu  100 0 50 900 12 0 3 9 0 0\ncpu0 1 2 3 4 5 6 7 8 0 0\n")
    read = loop_evidence.counters(str(tmp_path))
    assert read.threads == {11: (98.0, 41.0, 7), 12: (98.0, 41.0, 0)}
    assert (read.steal, read.disk) == (9 * loop_evidence.TICK_MS, 12 * loop_evidence.TICK_MS)
    none = loop_evidence.counters(str(tmp_path / "no-such-box"))
    assert (none.threads, none.steal, none.disk) == ({}, 0.0, 0.0)
