"""Fixtures for the watchlists tests: fake keys and throw-away databases for the bridge's app.

OpenAlgo's database modules read their settings when they are imported, so the environment is set
here before any of them can be, with setdefault (the other suites' conftests set the same names).
python-dotenv is disabled so an operator's .env is never read into a test. Every value is a fake.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile

import dotenv
import pytest

from sudarshan.tests.fresh_pacer import upstox_unspent  # noqa: F401 (every test's own)

_TMP = tempfile.mkdtemp(prefix="sudarshan-watchlists-tests-")
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
os.environ.setdefault("API_KEY_PEPPER", "f" * 64)  # fake, test only
os.environ.setdefault("APP_KEY", "test-only-app-key-" + "0" * 32)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP}/openalgo-unused.db")
os.environ.setdefault("SUDARSHAN_UNIVERSES_DIR", f"{_TMP}/no-universes")  # no server folder
os.environ.setdefault("LOG_DIR", f"{_TMP}/log")

dotenv.load_dotenv = lambda *args, **kwargs: False
dotenv.main.load_dotenv = dotenv.load_dotenv


@pytest.fixture(autouse=True)
def known_index_underlyings(monkeypatch):
    """Which underlyings are an index's is the master contract's answer (``index_contracts``,
    review M1), read from OpenAlgo's symbol table and kept ten minutes for the whole process. Each
    test starts from the names every reader knows, whatever another suite left in that table or in
    that cache; a test that needs the master to name more sets it itself."""
    from sudarshan import index_contracts

    monkeypatch.setattr(index_contracts, "underlyings", lambda: index_contracts.KNOWN)
