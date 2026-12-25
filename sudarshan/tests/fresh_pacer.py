"""Upstox's allowance as each test finds it: unspent.

OpenAlgo's pacer for Upstox (``broker/upstox/api/rate_limiter.py``) counts for the whole process,
475 reads a minute, and a release's build runs every test in one process. The simulated reads of
the tests before can use the minute up. An exit that may wait only a moment for its books (M5.13)
is then refused, rightly, in a test about something else: v0.26.0's rehearsal went red so, with one
test of 21,484. A read that may wait sleeps for its turn instead, up to a minute.

A conftest takes it in by name::

    from sudarshan.tests.fresh_pacer import upstox_unspent  # noqa: F401  (every test's own)
"""

from __future__ import annotations

import sys

import pytest

PACER = "broker.upstox.api.rate_limiter"


@pytest.fixture(autouse=True)
def upstox_unspent():
    """Nothing asked of Upstox lately. Nothing is imported for it: a pacer that no test has loaded
    has counted nothing."""
    pacer = sys.modules.get(PACER)
    if pacer is not None:
        for limiter in (pacer.ORDER_LIMITER, pacer.STANDARD_LIMITER):
            with limiter._lock:
                limiter._reserved.clear()
