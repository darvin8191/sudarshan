"""Every test starts with Upstox's allowance unspent (``fresh_pacer.py``)."""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest

SUDARSHAN = Path(__file__).resolve().parents[1]
#: Upstox's module brought into the process itself, not named in a script for another one.
LOADS = re.compile(r"(?m)^\s*(?:from|import) broker\.upstox\.api\b")
TAKES = "from sudarshan.tests.fresh_pacer import upstox_unspent"


@pytest.mark.parametrize("turn", ["the test before", "the test after"])
def test_a_test_never_inherits_a_minute_used_up(turn):
    from broker.upstox.api import rate_limiter as pacer

    for limiter in (pacer.STANDARD_LIMITER, pacer.ORDER_LIMITER):
        assert limiter.depth() == 0, turn
        limiter._reserved.extend([time.time()] * limiter.max_per_minute)


def _loads(folder: Path) -> bool:
    """Whether the tests in ``folder``, or the code they are about, load Upstox's module: the
    server watch's tests never name it, and its sender brings it in from inside a function."""
    own = folder.glob("*.py") if folder.parent == SUDARSHAN else folder.parent.glob("**/*.py")
    return any(
        LOADS.search(path.read_text(encoding="utf-8")) for path in own if path != Path(__file__)
    )


def test_every_folder_that_loads_upstoxs_module_takes_it_in():
    folders = {folder for folder in SUDARSHAN.glob("**/tests") if _loads(folder)}
    assert {"books", "guard", "automation", "bracket"} <= {each.parent.name for each in folders}
    without = [
        str(folder.relative_to(SUDARSHAN))
        for folder in sorted(folders)
        if not (folder / "conftest.py").is_file()
        or TAKES not in (folder / "conftest.py").read_text(encoding="utf-8")
    ]
    assert without == []
