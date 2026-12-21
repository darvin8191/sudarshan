"""TEMPORARY probe, on a probe branch only, never merged: where does the returns op's loop gap
come from on the build's runner? It repeats the loop test's measurement and fails on purpose
with what it saw, so the numbers reach the build log."""

from __future__ import annotations

import asyncio
import gc
import os
import threading
import time

import pytest
from sqlalchemy import delete
from test_screener_forward_report import DAY, busy, ms, service  # noqa: F401

from sudarshan.screener import forward, forward_job
from sudarshan.screener.ops import REGISTRY, ApiError
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.tasks import cancel_and_wait

RUNS = int(os.environ.get("PROBE_RUNS", "10"))


def _fsync_ms(folder) -> list[float]:
    path = folder / "fsync-probe.bin"
    out = []
    with open(path, "wb") as fh:
        for _ in range(40):
            fh.write(os.urandom(4096))
            fh.flush()
            began = time.perf_counter()
            os.fsync(fh.fileno())
            out.append((time.perf_counter() - began) * 1000)
    path.unlink()
    return out


def _one(service) -> dict:  # noqa: F811
    with pytest.MonkeyPatch.context() as monkeypatch:
        return _measure(service, monkeypatch)


def _measure(service, monkeypatch) -> dict:  # noqa: F811
    screen = busy(service, 2000, 320)
    events: list[tuple] = []
    read_here, write_here = ScreenerStore._read_here, ScreenerStore._write_here

    def timed(kind, real):
        def wrapper(self, who, fn):
            began = time.perf_counter()
            try:
                return real(self, who, fn)
            finally:
                name = getattr(fn, "__name__", None) or getattr(
                    getattr(fn, "func", None), "__name__", "?"
                )
                events.append((kind, began, time.perf_counter(), name))

        return wrapper

    monkeypatch.setattr(ScreenerStore, "_read_here", timed("read", read_here))
    monkeypatch.setattr(ScreenerStore, "_write_here", timed("write", write_here))
    exits, report = forward_job.exits_from, forward.report

    def exits_timed(entries, *a, **k):
        began = time.perf_counter()
        try:
            return exits(entries, *a, **k)
        finally:
            events.append(("exits", began, time.perf_counter(), ""))

    def report_timed(*a, **k):
        began = time.perf_counter()
        try:
            return report(*a, **k)
        finally:
            events.append(("report", began, time.perf_counter(), ""))

    monkeypatch.setattr(forward_job, "exits_from", exits_timed)
    monkeypatch.setattr(forward, "report", report_timed)
    gaps: list[tuple[float, float]] = []
    waits: list[tuple[float, float]] = []
    last = [time.perf_counter()]

    async def ticker():
        while True:
            await asyncio.sleep(0.005)
            now = time.perf_counter()
            gaps.append((now, now - last[0] - 0.005))
            last[0] = now

    async def feed():
        for n in range(1, 1_000_000):
            await asyncio.sleep(0.02)
            row = {"key": "NSE_EQ|INE999999999", "start": ms(DAY, "14:59"), "o": n, "h": n,
                   "l": n, "c": n, "v": 1, "oi": None, "atp": None, "src": "ticks", "flags": 0,
                   "cum": None, "last_trade": None}  # fmt: skip
            began = time.perf_counter()
            service.store.write(OWNER, lambda tx, row=row: tx.bars_put([row]))
            waits.append((began, time.perf_counter() - began))

    t0 = [0.0]

    async def main():
        tasks = [asyncio.create_task(ticker()), asyncio.create_task(feed())]
        try:
            await asyncio.sleep(0.05)
            gaps.clear()
            waits.clear()
            events.clear()
            t0[0] = time.perf_counter()
            try:
                got = await REGISTRY["returns"](service, {"id": screen["id"]})
            except ApiError as exc:
                got = exc
            now = time.perf_counter()
            gaps.append((now, now - last[0]))
            return got
        finally:
            await cancel_and_wait(*tasks)

    gc.disable()
    try:
        got = asyncio.run(main())
    finally:
        gc.enable()
    base = t0[0]
    worst_t, worst = max(gaps, key=lambda g: g[1])
    writes = [(b, e) for kind, b, e, _ in events if kind == "write"]
    dur = {}
    for kind, b, e, name in events:
        dur.setdefault(f"{kind}:{name}", []).append((e - b) * 1000)
    start = worst_t - worst - 0.005
    near = [
        f"{kind}:{name}@{(b - base) * 1000:.0f}+{(e - b) * 1000:.0f}"
        for kind, b, e, name in events
        if e >= start - 0.002 and b <= worst_t + 0.002
    ]
    return {
        "result": "err" if isinstance(got, ApiError) else got["entries"],
        "gap": round(worst * 1000, 1),
        "gap_at": round((worst_t - base) * 1000),
        "wait": round(max((w for _, w in waits), default=0) * 1000, 1),
        "write_exec_max": round(max(((e - b) * 1000 for b, e in writes), default=0), 1),
        "per_kind_max": {k: round(max(v), 1) for k, v in dur.items()},
        "near": near[:8],
    }


def test_probe(service, tmp_path):  # noqa: F811
    lines = []
    before = _fsync_ms(tmp_path)
    for run in range(RUNS):
        got = _one(service)
        lines.append(f"run {run}: {got}")
        service.store.write(
            OWNER,
            lambda tx: (
                tx.conn.execute(delete(tx._t("bar_today"))),
                tx.conn.execute(delete(tx._t("entry"))),
            ),
        )
    after = _fsync_ms(tmp_path)
    threads = sorted(f"{t.name}{'(d)' if t.daemon else ''}" for t in threading.enumerate())
    children = []
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            try:
                with open(f"/proc/{pid}/stat") as fh:
                    fields = fh.read().split()
                if fields[3] == str(os.getpid()):
                    children.append(f"{pid}:{fields[1]}:{fields[2]}")
            except OSError:
                pass
    summary = [
        f"fsync ms before: max {max(before):.1f} p50 {sorted(before)[20]:.1f}; "
        f"after: max {max(after):.1f} p50 {sorted(after)[20]:.1f}",
        f"loadavg {os.getloadavg()} cpus {os.cpu_count()}",
        f"threads ({len(threads)}): {threads}",
        f"children: {children}",
        *lines,
    ]
    raise AssertionError("PROBE REPORT\n" + "\n".join(summary))
