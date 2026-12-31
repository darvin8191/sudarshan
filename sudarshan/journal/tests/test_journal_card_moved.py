"""A charges card that moves for days the journal already holds (E95, schema step 13).

A trade keeps the estimate it was written with, and its sheet works the parts out afresh from the
card as it stands. When the card changes for past days (an order sent through Upstox's API takes
Upstox's own price for one, on the Plus plan too), the two would disagree. Step 13 leaves every
instrument that has a trade to be paired again once, which prices each trade on the card as it
is: as the journal starts, and at the day's next job if that could not be done. Through the
journal's rig; every value is synthetic and every figure is worked by hand."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from typing import Any

import pytest
import sqlalchemy as sa
from test_journal_capture import DAY, OPT, STOCK, Rig, ist_ms, scenario
from test_journal_capture import files as files  # noqa: F401  (a fixture)
from test_journal_capture import rig as rig  # noqa: F401  (a fixture)
from test_journal_jobs import live_rows, record
from test_journal_reports import call

from sudarshan.journal import book, migrations, nudge, store
from sudarshan.journal.store import JournalStore, Scope, Tx

OWNER = Scope.owner()
#: P1's trip (65 bought at 100.00, sold at 112.50), both orders sent through Upstox's API: Rs 10
#: an order (vector C1), and what the release before priced it at, Rs 30 an order (vector C1b).
GROSS, ON_THE_CARD, BEFORE = 81_250, 4_059, 8_779
#: The rig's sandbox trip: 10 shares for delivery, bought at 250.35 and sold at 251.00.
#: Bought: 1,000 + STT 250 + exchange 8 + SEBI 0 + stamp 38 + GST (1,000 + 8) x 18% = 181: 1,477.
#: Sold:   1,000 + STT 251 + exchange 8 + SEBI 0 + stamp 0 + GST 181: 1,440.
#: At Rs 30 an order each is 2,000 and its GST 360 dearer.
SANDBOX_GROSS, SANDBOX_ON_THE_CARD = 650, 1_477 + 1_440
SANDBOX_BEFORE = SANDBOX_ON_THE_CARD + 2 * 2_360


def kept(rig: Rig) -> JournalStore:
    """The rig's journal, which every test here has open."""
    found = rig.svc.store
    assert found is not None
    return found


def trips(rig: Rig, mode: str = "live") -> list[dict[str, Any]]:
    return kept(rig).read(OWNER, lambda tx: tx.rows("round_trip", order="opened_ms,id", mode=mode))


def due(rig: Rig, mode: str) -> dict[tuple[str, str, str], int]:
    return kept(rig).read(OWNER, lambda tx: tx.replays_due(mode))


def as_the_release_before_left_it(rig: Rig, mode: str, estimate: int) -> None:
    """Each closed trade of ``mode`` with the estimate and the net the older card gave it."""

    def write(tx: Tx) -> None:
        tx.conn.execute(
            sa.text(
                "UPDATE round_trip SET charges_est_paise = :est, net_paise = gross_paise - :est "
                "WHERE mode = :mode AND status = 'closed'"
            ),
            {"est": estimate, "mode": mode},
        )

    kept(rig).write(OWNER, write)


def test_a_trade_written_on_the_old_card_is_priced_again_once_after_the_upgrade(rig: Rig) -> None:
    record(rig, live_rows()[:2])
    (trip,) = trips(rig)
    assert (trip["gross_paise"], trip["charges_est_paise"]) == (GROSS, ON_THE_CARD)
    call(rig, "trip_update", id=trip["id"], version=1, notes="Held to the target.")
    as_the_release_before_left_it(rig, "live", BEFORE)
    sheet = call(rig, "trip_get", id=trip["id"])
    # What step 13 is for: the sheet's parts are on the card of today, the kept total is not.
    assert sheet["charges"]["parts"]["total_paise"] == ON_THE_CARD
    assert (sheet["charges_est_paise"], sheet["net_paise"]) == (BEFORE, GROSS - BEFORE)

    kept(rig).write(OWNER, lambda tx: migrations._v13(tx.conn))
    key = (OPT["exchange"], OPT["symbol"], trip["product_class"])
    assert due(rig, "live") == {key: trip["opened_ms"]}
    assert due(rig, "sandbox") == {}

    rig.now = ist_ms(DAY, "15:45:00")
    assert scenario(rig, lambda: book.replay_due(rig.svc, rig.now)) == 1
    (after,) = trips(rig)
    assert after["id"] == trip["id"]  # the same trade, not a new one
    assert (after["charges_est_paise"], after["net_paise"]) == (ON_THE_CARD, GROSS - ON_THE_CARD)
    sheet = call(rig, "trip_get", id=trip["id"])
    assert sheet["charges"]["parts"]["total_paise"] == sheet["charges_est_paise"] == ON_THE_CARD
    assert sheet["note"]["notes"] == "Held to the target."  # the owner's own words stay
    assert due(rig, "live") == {}
    assert scenario(rig, lambda: book.replay_due(rig.svc, rig.now)) == 0  # once


def test_a_sandbox_trade_is_priced_again_too(rig: Rig) -> None:
    """Every Analyze-mode order is one SUDARSHAN sent, so each practice trade was Rs 20 and its
    GST too dear an order on the Plus plan."""
    scenario(rig, rig.capture.read_sandbox)
    (trip,) = trips(rig, "sandbox")
    assert (trip["gross_paise"], trip["charges_est_paise"]) == (SANDBOX_GROSS, SANDBOX_ON_THE_CARD)
    as_the_release_before_left_it(rig, "sandbox", SANDBOX_BEFORE)

    kept(rig).write(OWNER, lambda tx: migrations._v13(tx.conn))
    key = (STOCK["exchange"], STOCK["symbol"], trip["product_class"])
    assert (due(rig, "sandbox"), due(rig, "live")) == ({key: trip["opened_ms"]}, {})

    assert scenario(rig, lambda: book.replay_due(rig.svc, rig.now)) == 1
    (after,) = trips(rig, "sandbox")
    assert after["id"] == trip["id"]
    assert (after["charges_est_paise"], after["net_paise"]) == (
        SANDBOX_ON_THE_CARD, SANDBOX_GROSS - SANDBOX_ON_THE_CARD,
    )  # fmt: skip
    assert due(rig, "sandbox") == {}


def test_a_journal_the_release_before_wrote_takes_the_step_as_it_opens(rig: Rig) -> None:
    """journal.db forced back to step 12 with a live and a sandbox trade in it. Opening it runs
    step 13 alone and leaves the live trade's instrument to be paired again; an orphan (a trade
    the pairing no longer makes, kept for the owner's notes) leaves nothing by itself."""
    record(rig, live_rows()[:2])
    scenario(rig, rig.capture.read_sandbox)
    (trip,) = trips(rig)
    path = rig.svc.settings.state_dir / store.DB_FILENAME
    kept(rig).close()
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE round_trip SET status = 'orphan' WHERE mode = 'sandbox'")
        conn.execute("PRAGMA user_version = 12")
    rig.svc.store = JournalStore(path)
    assert kept(rig).applied == [13] == [migrations.LATEST]
    key = (OPT["exchange"], OPT["symbol"], trip["product_class"])
    assert due(rig, "live") == {key: trip["opened_ms"]}
    assert due(rig, "sandbox") == {}


# ---- as the journal starts -------------------------------------------------------------------
def test_the_trades_are_priced_again_as_the_journal_starts(rig: Rig) -> None:
    """The job that labels waiting orders does it before its first look, so the kept total and
    the sheet's parts agree from the first minute after the install."""
    record(rig, live_rows()[:2])
    as_the_release_before_left_it(rig, "live", BEFORE)
    kept(rig).write(OWNER, lambda tx: migrations._v13(tx.conn))
    rig.now = ist_ms(DAY, "07:25:00")

    assert scenario(rig, lambda: nudge.pair_after_upgrade(rig.svc)) == 1
    (after,) = trips(rig)
    assert (after["charges_est_paise"], after["net_paise"]) == (ON_THE_CARD, GROSS - ON_THE_CARD)
    assert due(rig, "live") == {}


def test_the_labels_job_pairs_first_and_then_loops(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    order: list[str] = []

    async def paired(service: Any) -> int:
        order.append("paired")
        return 0

    async def looped(service: Any) -> None:
        order.append("looped")

    monkeypatch.setattr(nudge, "pair_after_upgrade", paired)
    monkeypatch.setattr(nudge, "relabel_forever", looped)
    scenario(rig, lambda: nudge.label_job(rig.svc))
    assert order == ["paired", "looped"]

    registry: dict[str, Any] = {}
    from sudarshan.journal import service as service_module

    real = service_module.job
    monkeypatch.setattr(service_module, "job", lambda name, _=None: real(name, registry))
    nudge.register_jobs()
    assert registry["labels"] is nudge.label_job


def test_a_fault_at_start_is_logged_and_left_to_the_days_next_job(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    record(rig, live_rows()[:2])
    as_the_release_before_left_it(rig, "live", BEFORE)
    kept(rig).write(OWNER, lambda tx: migrations._v13(tx.conn))
    real = book.replay_tx

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("the store was busy")

    monkeypatch.setattr(book, "replay_tx", broken)
    with caplog.at_level(logging.ERROR, logger="sudarshan.journal.nudge"):
        assert scenario(rig, lambda: nudge.pair_after_upgrade(rig.svc)) == 0
    assert "the day's next job does it" in caplog.text
    (still,) = trips(rig)
    assert still["charges_est_paise"] == BEFORE and len(due(rig, "live")) == 1  # still left

    monkeypatch.setattr(book, "replay_tx", real)
    rig.now = ist_ms(DAY, "15:50:00")
    from sudarshan.journal.settlement import end_and_settle

    scenario(rig, lambda: end_and_settle(rig.svc, rig.now))
    (after,) = trips(rig)
    assert after["charges_est_paise"] == ON_THE_CARD and due(rig, "live") == {}


def test_a_stop_while_it_pairs_is_not_swallowed(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    async def stopped(service: Any, now: int) -> int:
        raise asyncio.CancelledError

    monkeypatch.setattr(book, "replay_due", stopped)
    with pytest.raises(asyncio.CancelledError):
        scenario(rig, lambda: nudge.pair_after_upgrade(rig.svc))
