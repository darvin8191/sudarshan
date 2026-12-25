"""M0.1 (v0.28.0): the journal, the screener and the portfolio close their store before they let go
of it at a stop, as the TRINETRA view's service does (its own test: test_signals_notices.py).

Closing waits for the work on the store's thread, and that work can still ask the service for its
store. Each test holds that thread in a write as the stop comes and goes on only once the stop is
closing the store: the service must still have it, so the rest of the write is kept. The stores are
the real ones, in a temporary folder; no network.
"""

from __future__ import annotations

import asyncio
import dataclasses
import socket
import threading

import pytest
from cryptography.fernet import Fernet

from sudarshan.journal import service as journal
from sudarshan.journal.config import Settings as JournalSettings
from sudarshan.portfolio import service as portfolio
from sudarshan.portfolio.config import Settings as PortfolioSettings
from sudarshan.screener import service as screener
from sudarshan.screener.config import Settings as ScreenerSettings

SERVICES = [
    pytest.param(journal, JournalSettings, {}, id="journal"),
    pytest.param(screener, ScreenerSettings, Fernet(Fernet.generate_key()), id="screener"),
    pytest.param(portfolio, PortfolioSettings, Fernet(Fernet.generate_key()), id="portfolio"),
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def settings_for(kind, folder):
    """The service's own defaults, switched on, with its files in a temporary folder."""
    base = kind.from_env({"SUDARSHAN_OPENALGO_DIR": str(folder)})
    return dataclasses.replace(base, enabled=True, http_port=free_port(), state_dir=folder / "state",
                               feed_url="http://127.0.0.1:9")  # fmt: skip


@pytest.mark.parametrize(("module", "kind", "keys"), SERVICES)
@pytest.mark.parametrize("fails", [False, True], ids=["closes", "does not close cleanly"])
def test_the_store_is_closed_before_it_is_let_go(tmp_path, module, kind, keys, fails):
    writing, closing = threading.Event(), threading.Event()
    seen: list[object] = []

    def close(store):
        closing.set()
        module.close_store(store)
        if fails:
            raise RuntimeError("as a disk that is full would")

    def work(service):
        """What a job hands the store's thread; the stop has come by the time it goes on."""
        writing.set()
        assert closing.wait(10)
        seen.append(service.store)

    async def job(service):
        executor = __import__(f"{module.__package__}.store", fromlist=["_executor"])._executor()
        await asyncio.wrap_future(executor.submit(work, service))

    async def scenario():
        service = module.Service(
            settings_for(kind, tmp_path), keys, jobs={"work": job}, closer=close
        )
        task = asyncio.create_task(service.run())
        for _ in range(500):
            if writing.is_set():
                break
            await asyncio.sleep(0.02)
        assert writing.is_set(), service.off_reason
        held = service.store
        service.stop()
        await asyncio.wait_for(task, 20)
        assert held is not None and seen == [held]
        assert service.store is None

    asyncio.run(scenario())
