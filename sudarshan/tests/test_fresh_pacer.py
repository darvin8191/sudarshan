"""Every test starts with Upstox's allowance unspent (``fresh_pacer.py``)."""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest

SUDARSHAN = Path(__file__).resolve().parents[1]
#: Upstox's module brought into the test process itself, not named in a script for another one.
LOADS = re.compile(r"(?m)^\s*(?:from|import) broker\.upstox\.api\b")
TAKES = "from sudarshan.tests.fresh_pacer import upstox_unspent"


@pytest.mark.parametrize("turn", ["the test before", "the test after"])
def test_a_test_never_inherits_a_minute_used_up(turn):
    from broker.upstox.api import rate_limiter as pacer

    for limiter in (pacer.STANDARD_LIMITER, pacer.ORDER_LIMITER):
        assert limiter.depth() == 0, turn
        limiter._reserved.extend([time.time()] * limiter.max_per_minute)


def test_every_folder_that_loads_upstoxs_module_takes_it_in():
    folders = {
        path.parent
        for path in SUDARSHAN.glob("**/tests/*.py")
        if path != Path(__file__) and LOADS.search(path.read_text(encoding="utf-8"))
    }
    assert {"books", "guard", "automation"} <= {folder.parent.name for folder in folders}
    without = [
        str(folder.relative_to(SUDARSHAN))
        for folder in sorted(folders)
        if not (folder / "conftest.py").is_file()
        or TAKES not in (folder / "conftest.py").read_text(encoding="utf-8")
    ]
    assert without == []
