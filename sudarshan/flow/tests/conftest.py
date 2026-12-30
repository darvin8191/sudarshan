"""Fixtures for order flow's tests (D17): no network, fake keys, throw-away folders.

OpenAlgo's modules read their settings when they are imported, so the environment is set here
before any of them can be, with setdefault: the other suites' conftests set the same names, and
one pytest process must give every suite the same values. python-dotenv is disabled so an
operator's .env is never read into a test. Every price, volume and name below is invented.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile

import dotenv

_TMP = tempfile.mkdtemp(prefix="sudarshan-flow-tests-")
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
os.environ.setdefault("API_KEY_PEPPER", "e" * 64)  # fake, test only
os.environ.setdefault("APP_KEY", "test-only-app-key-" + "4" * 32)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP}/openalgo-unused.db")
os.environ.setdefault("LOG_DIR", f"{_TMP}/log")
os.environ.setdefault("LOG_TO_FILE", "False")

dotenv.load_dotenv = lambda *args, **kwargs: False
dotenv.main.load_dotenv = dotenv.load_dotenv

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _off_and_no_proxy(monkeypatch):
    """The switch is absent, as it ships, and no proxy setting of this machine is read: every fake
    the service talks to lives on 127.0.0.1."""
    monkeypatch.delenv("SUDARSHAN_ORDER_FLOW", raising=False)
    for name in [key for key in os.environ if key.lower().endswith("_proxy")]:
        monkeypatch.delenv(name, raising=False)
