"""The owner's push tests: nothing here may reach another machine, whatever a test forgets."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

# The library's own receiver (RFC 8291's phone side), written apart from the code under test.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

os.environ.setdefault("LOG_DIR", str(Path(tempfile.gettempdir()) / "sudarshan-push-tests-log"))
os.environ.setdefault("LOG_TO_FILE", "False")


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    """This session's proxy forwards anywhere: no client made in a test may find it."""
    for name in [name for name in os.environ if name.lower().endswith("_proxy")]:
        monkeypatch.delenv(name, raising=False)
