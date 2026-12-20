"""A fault in the alerts' own code is logged as the platform logs a failure (v0.24.0 review L4).

The data path catches what goes wrong in the extras beside an order alert (the leftover desk's
note and its learning of the book, the family's nudge, the stop-trigger check, the desk's look)
so that a bug costs one of them and never the alert. It logged a throttled ERROR line with no
traceback and put the traceback at debug, which the service never logs: the line said something
failed and nothing could say where. Each is now logged with its traceback at ERROR, as
``logger.exception`` logs a failure, and still throttled: one line per kind in the window, the
next one saying how many were suppressed.
"""

from __future__ import annotations

import asyncio
import logging

import pytest
from alerts_fakes import API_KEY, OWNER, RunningClock, ist, update, wait_until

from sudarshan.alerts import service as service_module
from sudarshan.alerts.leftover import LeftoverDesk
from sudarshan.alerts.orders import Alert
from sudarshan.alerts.outbox import Throttle
from sudarshan.alerts.owner import Owner
from sudarshan.alerts.service import AlertService
from sudarshan.alerts.store import Store


class Broken:
    """Every method raises, with a word the traceback must carry."""

    def __getattr__(self, name):
        def fail(*_args, **_kwargs):
            raise RuntimeError(f"broken-{name}")

        return fail


FILLED = [Alert("o1", "filled", 65, "Filled: ...", ist(2026, 10, 21, 10, 40))]


def _faults(caplog) -> list[logging.LogRecord]:
    return [
        r for r in caplog.records if r.name == "sudarshan.alerts" and r.levelno >= logging.ERROR
    ]


def _service(settings_for) -> AlertService:
    svc = AlertService(settings_for(), owner_reader=lambda: Owner(OWNER, API_KEY))
    svc.leftovers, svc.nudges = Broken(), Broken()
    svc.positions = svc.outbox = None
    return svc


@pytest.mark.parametrize(
    ("step", "words", "where"),
    [
        (lambda svc: svc._learn(update("o1")), "the order book's fills could not be noted",
         "broken-learn"),
        (lambda svc: svc._note_fill(update("o1"), FILLED), "a fill could not be noted for a check",
         "broken-note"),
        (lambda svc: svc._nudge(update("o1")), "an order update could not be passed on",
         "broken-note"),
    ],
    ids=["learn", "leftover-note", "nudge"],
)  # fmt: skip
def test_a_fault_beside_an_alert_is_logged_with_its_traceback_once_a_window(
    settings_for, caplog, step, words, where
):
    """Fails on the old code: the ERROR line had no traceback (``exc_info`` None) and the
    traceback went to a debug line."""
    svc = _service(settings_for)
    with caplog.at_level(logging.DEBUG, logger="sudarshan.alerts"):
        step(svc)
        step(svc)  # inside the window: counted, not logged again
    faults = _faults(caplog)
    assert [r.getMessage() for r in faults] == [words]
    (fault,) = faults
    assert fault.exc_info is not None and where in str(fault.exc_info[1])
    assert not [r for r in caplog.records if r.levelno < logging.ERROR and r.exc_info]


def test_an_update_that_cannot_be_handled_is_logged_with_its_traceback(settings_for, caplog):
    svc = _service(settings_for)
    svc.tracker = Broken()
    owner = Owner(OWNER, API_KEY)
    raw = '{"type": "order_update", "orderid": "o1", "order_status": "complete"}'
    with caplog.at_level(logging.DEBUG, logger="sudarshan.alerts"):
        svc._on_message(raw, owner)
        svc._on_message(raw, owner)
    faults = [r for r in _faults(caplog) if "order update could not be handled" in r.getMessage()]
    assert len(faults) == 1 and "broken-on_update" in str(faults[0].exc_info[1])


def test_the_trigger_check_logs_its_fault_with_its_traceback(settings_for, caplog, monkeypatch):
    monkeypatch.setattr(service_module, "TICK_S", 0.01)
    svc = _service(settings_for)
    svc.tracker = Broken()

    async def scenario():
        task = asyncio.create_task(svc._tick())
        try:
            await wait_until(lambda: _faults(caplog), 3.0)
            await asyncio.sleep(0.1)  # many more ticks fail inside the window
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    with caplog.at_level(logging.DEBUG, logger="sudarshan.alerts"):
        asyncio.run(scenario())
    (fault,) = _faults(caplog)
    assert fault.getMessage() == "checking stop-order triggers failed"
    assert "broken-due" in str(fault.exc_info[1])


def test_a_look_that_breaks_is_logged_with_its_traceback(tmp_path, caplog, monkeypatch):
    from sudarshan.alerts import leftover

    monkeypatch.setattr(leftover, "SETTLE_S", 0.01)

    async def read():
        raise KeyError("broken-look")  # not BookUnavailable: a fault of the desk's own code

    async def scenario():
        desk = LeftoverDesk(Store(tmp_path / "alerts.db"), read, lambda _alerts: None,
                            RunningClock(ist(2026, 10, 21, 10, 40)))  # fmt: skip
        desk.note(update("o1"), FILLED)
        task = asyncio.create_task(desk.run())
        try:
            await wait_until(lambda: _faults(caplog), 3.0)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            desk.store.close()

    with caplog.at_level(logging.DEBUG, logger="sudarshan.alerts"):
        asyncio.run(scenario())
    (fault,) = _faults(caplog)
    assert fault.getMessage() == "checking for orders left working failed"
    assert "broken-look" in str(fault.exc_info[1])


def test_the_throttle_still_says_how_many_it_kept_quiet(caplog, monkeypatch):
    throttle = Throttle(every=60.0)
    clock = iter([100.0, 110.0, 120.0, 200.0])
    monkeypatch.setattr("sudarshan.alerts.outbox.time.monotonic", lambda: next(clock))
    with caplog.at_level(logging.DEBUG, logger="sudarshan.alerts"):
        for _ in range(4):
            try:
                raise ValueError("again")
            except ValueError:
                throttle.exception("same", "it failed")
    said = [r.getMessage() for r in caplog.records]
    assert said == ["it failed", "it failed (2 similar suppressed)"]
    assert all(r.exc_info is not None for r in caplog.records)
