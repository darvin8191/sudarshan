"""What was seen while a timing test's loop stood still (M9.20, for ``test_screener_forward_report``).

v0.25.0's release build failed on one stall of 156 ms and a later build logged one of 100 ms, and
neither said where the time went. ``Evidence`` watches one measured window and keeps, for its
longest stand-still:

* the feed's longest write: how long it waited for the store thread, how long it ran there, and
  what the store thread did meanwhile;
* the process's CPU time, and each thread's by name: its time on a CPU, its time ready for one
  without getting it, and how often it was taken off one (involuntary switches);
* the whole box: steal (the host ran another machine on this CPU) and disk wait, in the kernel's
  steps of 10 ms.

How to read it. A long wait beside a long read is the op's own. A long run with little CPU on the
store thread is the disk, or the interpreter's lock held by the thread that has the CPU: a name
that is not the screener's is another test's leftover. Much time ready without a CPU, or steal, is
the machine. The counters are Linux's (``/proc``); elsewhere the line has none.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

import pytest

from sudarshan.screener.store import ScreenerStore

#: A stand-still shorter than this is not worth a second reading of the counters (seconds).
WORTH_S = 0.03
#: One tick of ``/proc/stat`` in ms.
TICK_MS = 1000 / os.sysconf("SC_CLK_TCK")
MOST_THREADS = 8


class Spent(NamedTuple):
    """A thread's time on a CPU and ready without one (ms), and how often it was taken off one."""

    cpu: float
    ready: float
    forced: int


class Counters(NamedTuple):
    at: float
    cpu: float  # the process's, threads that have ended included (ms)
    threads: dict[int, Spent]
    steal: float
    disk: float


def _text(path: str) -> str:
    with open(path) as fh:
        return fh.read()


def counters(proc: str = "/proc") -> Counters:
    """The kernel's counters now (0.4 ms for 20 threads). A thread that ends while it is read is
    left out, and so is whatever this kernel does not keep."""
    threads: dict[int, Spent] = {}
    try:
        tids = os.listdir(f"{proc}/self/task")
    except OSError:
        tids = []
    for tid in tids:
        try:
            cpu, ready, _slices = _text(f"{proc}/self/task/{tid}/schedstat").split()
            forced = _text(f"{proc}/self/task/{tid}/status").rsplit("nonvoluntary_ctxt_switches:")
            threads[int(tid)] = Spent(int(cpu) / 1e6, int(ready) / 1e6, int(forced[1]))
        except (OSError, ValueError, IndexError):
            continue
    steal = disk = 0.0
    try:
        box = _text(f"{proc}/stat").split("\n", 1)[0].split()  # cpu user nice system idle iowait
        disk, steal = int(box[5]) * TICK_MS, int(box[8]) * TICK_MS  # irq softirq steal
    except (OSError, ValueError, IndexError):
        pass
    return Counters(time.perf_counter(), time.process_time() * 1000, threads, steal, disk)


def _name(fn: Any) -> str:
    return getattr(getattr(fn, "func", fn), "__name__", "?")


class Evidence:
    """What one window saw. ``mark`` before each of the feed's writes, ``wrote`` after it, and
    ``stood`` whenever the loop is found to have stood still."""

    def __init__(self) -> None:
        #: The store thread's work, oldest first: read or write, its function, from, to.
        self.work: list[tuple[str, Any, float, float]] = []
        self.write: tuple[Any, float, float] | None = None
        self.before = counters()
        self.longest, self.span = 0.0, (self.before, self.before)
        self.names: dict[int, str] = {}

    @contextmanager
    def watching(self) -> Iterator[None]:
        """Note each read and write the store thread does while the block runs."""

        def noted(kind: str, real: Callable) -> Callable:
            def run(store, who, fn):
                began = time.perf_counter()
                try:
                    return real(store, who, fn)
                finally:
                    self.work.append((kind, fn, began, time.perf_counter()))

            return run

        with pytest.MonkeyPatch.context() as patch:
            for kind in ("read", "write"):
                real = getattr(ScreenerStore, f"_{kind}_here")
                patch.setattr(ScreenerStore, f"_{kind}_here", noted(kind, real))
            yield

    def clear(self) -> None:
        """Forget what came before the window."""
        self.work.clear()
        self.write, self.longest = None, 0.0
        self.before = counters()

    def mark(self) -> None:
        self.before = counters()

    def wrote(self, fn: Any, asked: float, answered: float) -> None:
        if self.write is None or answered - asked > self.write[2] - self.write[1]:
            self.write = (fn, asked, answered)

    def stood(self, gap: float) -> None:
        if gap >= WORTH_S and gap > self.longest:
            self.longest, self.span = gap, (self.before, counters())
            self.names = {t.native_id: t.name for t in threading.enumerate() if t.native_id}

    def facts(self) -> dict[str, Any]:
        """The evidence in numbers (ms): the write's ``queued``, ``ran`` and ``meanwhile``, and for
        the longest stand-still ``span``, ``cpu``, ``threads``, ``steal`` and ``disk``."""
        out: dict[str, Any] = {}
        fn, asked, _answered = self.write or (None, 0.0, 0.0)
        ran = [(b, e) for _kind, f, b, e in self.work if f is fn]
        if ran:
            began, ended = ran[-1]
            out["queued"], out["ran"] = (began - asked) * 1000, (ended - began) * 1000
            out["meanwhile"] = [
                (f"{kind} {_name(f)}", (min(e, began) - max(b, asked)) * 1000)
                for kind, f, b, e in self.work
                if e > asked and b < began
            ]
        if self.longest:
            before, after = self.span
            out["span"], out["cpu"] = (after.at - before.at) * 1000, after.cpu - before.cpu
            out["steal"], out["disk"] = after.steal - before.steal, after.disk - before.disk
            out["threads"] = []
            for tid, now in after.threads.items():
                then = before.threads.get(tid, Spent(0.0, 0.0, 0))
                spent = Spent(now.cpu - then.cpu, now.ready - then.ready, now.forced - then.forced)
                out["threads"].append((self.names.get(tid, f"thread {tid}"), spent))
            out["threads"].sort(key=lambda one: -(one[1].cpu + one[1].ready))
        return out

    def line(self) -> str:
        """The facts in one line, for a warning or a failure."""
        found, said = self.facts(), []
        if "queued" in found:
            beside = ", ".join(f"{what} {ms:.0f} ms" for what, ms in found["meanwhile"])
            said.append(
                f"the longest write waited {found['queued']:.0f} ms for the store thread"
                f"{f' (it did {beside})' if beside else ''} and ran {found['ran']:.0f} ms"
            )
        if "span" in found:
            each = ", ".join(
                f"{name} {spent.cpu:.0f}/{spent.ready:.0f}/{spent.forced}"
                for name, spent in found["threads"][:MOST_THREADS]
                if spent.cpu >= 1 or spent.ready >= 1 or spent.forced
            )
            said.append(
                f"in the {found['span']:.0f} ms up to its end the process had {found['cpu']:.0f} "
                f"ms of CPU; each thread's ms on a CPU/ms ready without one/times taken off one: "
                f"{each or 'none'}"
            )
            said.append(
                f"the box: steal {found['steal']:.0f} ms, disk wait {found['disk']:.0f} ms on "
                f"{os.cpu_count()} CPUs, load {os.getloadavg()[0]:.1f}"
            )
        return "; ".join(said) or f"the loop never stood still {WORTH_S * 1000:.0f} ms"
