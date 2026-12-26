"""Fixtures for the server watch's tests (M5.20): no network, fake keys, throw-away folders.

OpenAlgo's modules read their settings when they are imported, so the environment is set here
before any of them can be, with setdefault: the other suites' conftests set the same names, and
one pytest process must give every suite the same values. python-dotenv is disabled so an
operator's .env is never read into a test.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile

import dotenv

_TMP = tempfile.mkdtemp(prefix="sudarshan-bracket-tests-")
_TEMP_ROOT = tempfile.gettempdir()
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
os.environ.setdefault("API_KEY_PEPPER", "d" * 64)  # fake, test only
os.environ.setdefault("APP_KEY", "test-only-app-key-" + "2" * 32)
for _name in ("DATABASE_URL", "SANDBOX_DATABASE_URL", "LOGS_DATABASE_URL", "LATENCY_DATABASE_URL"):
    if not os.environ.get(_name, "").startswith(f"sqlite:///{_TEMP_ROOT}"):
        os.environ[_name] = f"sqlite:///{_TMP}/{_name.lower()}.db"
os.environ.setdefault("LOG_DIR", f"{_TMP}/log")
os.environ.setdefault("LOG_TO_FILE", "False")

dotenv.load_dotenv = lambda *args, **kwargs: False
dotenv.main.load_dotenv = dotenv.load_dotenv

import pytest  # noqa: E402

from sudarshan.tests.fresh_pacer import upstox_unspent  # noqa: E402, F401 (every test's own)


@pytest.fixture(autouse=True)
def _off_unless_a_test_says(monkeypatch):
    """The switch is absent, as it ships, and no proxy setting of this machine is read."""
    monkeypatch.delenv("SUDARSHAN_BRACKET", raising=False)
    for name in [key for key in os.environ if key.lower().endswith("_proxy")]:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _no_exit_claimed_or_placed_lately(monkeypatch):
    """Each test starts with no exit claimed, none placed lately and no sizing refusal kept; nor
    is an order an approval of a test before it sent still waited for (``compared.SENT``)."""
    from sudarshan.books import compared, exit_guard, surface_exits

    monkeypatch.setattr(exit_guard, "EXITS", exit_guard.ExitsInFlight())
    monkeypatch.setattr(surface_exits, "REFUSALS", surface_exits._Refusals())
    monkeypatch.setattr(compared, "SENT", compared._Sent())
