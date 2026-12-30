"""OpenAlgo is asked to cancel an order left working, and the owner told what became of it (M5.20,
N10.4). OpenAlgo is a stand-in on this machine; what it decides is tested in sudarshan/books."""

from __future__ import annotations

import asyncio
import json
from datetime import date

import httpx
import pytest
from alerts_fakes import OPTION, ist, update
from test_alerts_leftover import ENTRY, position, stop, target

from sudarshan.alerts import leftover_cancel as ask_first
from sudarshan.alerts import loopback, messages
from sudarshan.alerts.leftover import LeftoverDesk
from sudarshan.alerts.leftover_cancel import LeftoverCanceller, outcome_lines
from sudarshan.alerts.orders import Alert
from sudarshan.alerts.resync import HeldBooks
from sudarshan.alerts.store import Store
from sudarshan.autologin.handoff import NonceBook, open_sealed
from sudarshan.vault import BOOKS_LEFTOVER_INFO, fernet_for

TODAY = date(2026, 10, 21)
NOW = ist(2026, 10, 21, 10, 2)
KEY = fernet_for("p" * 48, BOOKS_LEFTOVER_INFO)
NAME = "NIFTY 21 OCT 25900 CE"
PLAIN = (
    f"Order left working: {NAME} is closed, but your SELL stop for 65 (trigger ₹88.00) is still "
    "working. If it triggers it opens a new short position. Cancel it in Orders."
)
STOP = {"orderid": "s1", "outcome": "cancelled", "why": "", "side": "SELL", "kind": "stop",
        "quantity": 65, "filled": 0, "trigger": 88.0, "price": 87.0}  # fmt: skip
TARGET = {**STOP, "orderid": "t1", "kind": "target", "trigger": 0.0, "price": 132.0}


def answer(*rows, state="ready", closed_by="target", again=False) -> dict:
    return {"status": "success", "state": state, "again": again, "closed_by": closed_by,
            "results": list(rows)}  # fmt: skip


class OpenAlgo:
    """What the route answers, and every question it was asked, opened as the route opens it."""

    def __init__(self, *answers):
        self.answers, self.asked, self.seen = list(answers), [], NonceBook(100)
        self.hold: asyncio.Event | None = None

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == ask_first.PATH
        self.asked.append(open_sealed(KEY, request.content, op="leftover", seen=self.seen))
        if self.hold is not None:
            await self.hold.wait()
        said = self.answers.pop(0) if self.answers else answer()
        if isinstance(said, Exception):
            raise said
        return said if isinstance(said, httpx.Response) else httpx.Response(200, json=said)


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(ask_first, "SETTLE_S", 0.0)
    monkeypatch.setattr(ask_first, "AGAIN_S", 0.02)
    monkeypatch.setattr(ask_first, "CLOSE_WAIT_S", 0.05)
    monkeypatch.setattr(loopback, "refusal", lambda url, *a, **k: None)


class Told(list):
    @property
    def lines(self) -> list[str]:
        return [alert.line for alert in self]


def run(openalgo, body, setting="on", store=None):
    """Run ``body(desk, canceller, told)`` with the canceller's task running and the desk's look
    made by hand over the pair: a filled target, an older stop."""

    async def main():
        told = Told()
        async with httpx.AsyncClient(transport=httpx.MockTransport(openalgo)) as client:
            canceller = LeftoverCanceller(
                "http://127.0.0.1:5000", client, KEY, lambda: setting, told.extend, lambda: NOW
            )
            books = HeldBooks([position()], [ENTRY, stop(), target()], [], live=True)

            async def read():
                return books

            desk = LeftoverDesk(store, read, told.extend, lambda: NOW)
            desk.cancel = canceller
            task = asyncio.create_task(canceller.run())
            try:
                await body(desk, canceller, told)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        return told

    return asyncio.run(main())


async def look(desk) -> None:
    fill = update("t1", "complete", action="SELL")
    desk.note(fill, [Alert("t1", "filled", 65, "", NOW)])
    ((key, first),) = desk._due.items()
    desk._due.clear()
    await desk._look({key: first})


async def settled(canceller, tries=200) -> None:
    for _ in range(tries):
        await asyncio.sleep(0.005)
        if not canceller._waiting and not canceller.busy():
            return
    raise AssertionError("the question was not settled")


def one(openalgo, tmp_path, setting="on"):
    """One look, one question, and what the owner read."""
    store = Store(tmp_path / "alerts.db")

    async def body(desk, canceller, told):
        await look(desk)
        await settled(canceller)

    told = run(openalgo, body, setting, store)
    store.close()
    return [line for line in told.lines if not line.startswith("Position closed")]


# ---- off ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("setting", [None, "", "off", "sandbox", "yes"])
def test_off_asks_nothing_and_says_what_it_always_said(tmp_path, quick, setting):
    openalgo = OpenAlgo()
    assert one(openalgo, tmp_path, setting) == [PLAIN]
    assert openalgo.asked == []


# ---- what the owner reads -------------------------------------------------------------------------


def test_the_stop_was_cancelled(tmp_path, quick):
    openalgo = OpenAlgo(answer(STOP))
    assert one(openalgo, tmp_path) == [
        f"Target filled; your stop on {NAME} was cancelled (SELL 65, trigger ₹88.00)."
    ]
    (asked,) = openalgo.asked
    assert (asked["book"], asked["exchange"], asked["symbol"], asked["orders"]) == (
        "live", "NFO", OPTION, ["s1"],
    )  # fmt: skip


def test_refused_not_confirmed_and_filled_each_say_what_to_do():
    said = {
        outcome: outcome_lines(OPTION, "NFO", answer({**STOP, "outcome": outcome}), TODAY)
        for outcome in ("refused", "not_confirmed", "filled", "ended", "left", "asked_before")
    }
    assert said["refused"] == [
        f"Target filled, but your stop on {NAME} could not be cancelled and is still working "
        "(SELL 65, trigger ₹88.00). If it triggers it opens a new short position. Cancel it in "
        "Orders now."
    ]
    assert said["not_confirmed"] == [
        f"Target filled. The cancel of your stop on {NAME} is not confirmed (SELL 65, trigger "
        "₹88.00): it may have gone through. Check Orders, and cancel it there if it still works."
    ]
    assert said["filled"] == [
        f"Target filled, and your stop on {NAME} filled too before it could be cancelled (SELL "
        "65, trigger ₹88.00). You may now be short: check Positions, and exit it if you do not "
        "want it."
    ]
    assert said["ended"] == said["left"] == said["asked_before"] == []


def test_the_target_a_part_filled_target_and_two_orders():
    def lines(*rows, **more):
        return outcome_lines(OPTION, "NFO", answer(*rows, **more), TODAY)

    assert lines(TARGET, closed_by="stop") == [
        f"Stop filled; your target on {NAME} was cancelled (SELL 65 at ₹132.00)."
    ]
    part = {**TARGET, "quantity": 130, "filled": 65}
    assert lines(part, closed_by="stop") == [
        f"Stop filled; the rest of your target on {NAME} was cancelled (SELL 65 at ₹132.00)."
    ]
    assert lines(STOP, {**STOP, "orderid": "s2", "trigger": 85.0}) == [
        f"Target filled; 2 orders on {NAME} were cancelled: your stop (SELL 65, trigger ₹88.00); "
        "your stop (SELL 65, trigger ₹85.00)."
    ]
    assert lines(STOP, closed_by="watch")[0].startswith("The server closed it; your stop on ")
    short = {**STOP, "side": "BUY", "outcome": "refused"}
    assert "opens a new long position" in lines(short)[0]


@pytest.mark.parametrize("why", sorted(ask_first.WHY))
def test_an_order_left_says_the_desks_line_and_why(tmp_path, quick, why):
    openalgo = OpenAlgo(answer({**STOP, "outcome": "left", "why": why}))
    assert one(openalgo, tmp_path) == [f"{PLAIN} Not cancelled for you: {ask_first.WHY[why]}."]


def test_every_reason_the_rule_gives_has_words():
    from sudarshan.books import leftover_cancel, leftover_rule

    reasons = {
        leftover_rule.LATER, leftover_rule.EARLIER, leftover_rule.CHANGED, leftover_rule.MORE,
        leftover_rule.OTHER_PRODUCT, leftover_rule.NOT_HIS, leftover_rule.NOT_KNOWN,
        leftover_rule.LINKED, leftover_rule.MOVING, leftover_rule.BY_HAND,
        leftover_rule.CLOSED_BY_OTHER, leftover_rule.CLOSED_BY_UNKNOWN, leftover_rule.STALE,
        leftover_rule.DELIVERY, leftover_cancel.ASKED_BEFORE,
    }  # fmt: skip
    assert reasons == set(ask_first.WHY)
    states = {leftover_cancel.OFF, leftover_cancel.OTHER_MODE, leftover_rule.READY,
              leftover_rule.NOT_A_PAIR, leftover_rule.HELD}  # fmt: skip
    assert not states & set(ask_first.WHY_NOT_ASKED)
    assert set(ask_first.WHY_NOT_ASKED) == {
        leftover_rule.UNCHECKED, leftover_cancel.BUSY, leftover_cancel.SEMI_AUTO,
        leftover_cancel.NO_LOGIN, leftover_cancel.MODE_UNREAD,
    }  # fmt: skip


def test_no_word_a_trader_never_reads():
    every = " ".join([*ask_first.WHY.values(), *ask_first.WHY_NOT_ASKED.values(),
                      *ask_first.CLOSED_BY.values()]).lower()  # fmt: skip
    for word in ("paper", "virtual", "armed", "arming", "http", "error code", "null"):
        assert word not in every


# ---- no answer, no question ------------------------------------------------------------------------


@pytest.mark.parametrize("said", [httpx.ReadTimeout("slow"), httpx.Response(500, json={}),
                                  httpx.Response(200, text="<html>")])  # fmt: skip
def test_no_answer_is_said_as_one_that_may_have_gone(tmp_path, quick, said):
    assert one(OpenAlgo(said), tmp_path) == [
        f"{PLAIN} SUDARSHAN asked for the cancel and got no answer, so it may already be "
        "cancelled: check Orders."
    ]


@pytest.mark.parametrize("said", [httpx.ConnectError("down"), httpx.Response(403, json={}),
                                  httpx.Response(429, json={}), answer(state="off"),
                                  answer(state="other_mode"), answer(state="not_a_pair")])  # fmt: skip
def test_a_question_nobody_judged_is_the_desks_line_alone(tmp_path, quick, said):
    assert one(OpenAlgo(said), tmp_path) == [PLAIN]


def test_nothing_is_sent_to_a_port_another_user_holds(tmp_path, quick, monkeypatch):
    monkeypatch.setattr(loopback, "refusal", lambda url, *a, **k: "another user's program")
    openalgo = OpenAlgo(answer(STOP))
    assert one(openalgo, tmp_path) == [PLAIN]
    assert openalgo.asked == []


def test_books_not_judged_are_asked_about_once_more_then_told(tmp_path, quick):
    unread = answer(state="unchecked", again=True)
    openalgo = OpenAlgo(unread, answer(STOP))
    assert one(openalgo, tmp_path)[0].startswith("Target filled; your stop")
    assert len(openalgo.asked) == 2
    openalgo = OpenAlgo(unread, unread, answer(STOP))
    (tmp_path / "b").mkdir()
    assert one(openalgo, tmp_path / "b") == [
        f"{PLAIN} Not cancelled for you: Upstox's books could not be read in time."
    ]
    assert len(openalgo.asked) == 2


def test_an_unreadable_setting_is_off(tmp_path, quick):
    store = Store(tmp_path / "alerts.db")
    openalgo = OpenAlgo(answer(STOP))

    async def body(desk, canceller, told):
        def broken():
            raise OSError("no .env")

        canceller.setting = broken
        await look(desk)

    assert PLAIN in run(openalgo, body, store=store).lines
    assert openalgo.asked == []


# ---- once ------------------------------------------------------------------------------------------


def test_the_notice_is_told_once_and_never_spent_on_a_position_held_again(tmp_path, quick):
    """Held again by the time OpenAlgo read the books: nothing is said, nothing is recorded, and
    the same order left behind later is still told. Then once only."""
    store = Store(tmp_path / "alerts.db")
    left = {**STOP, "outcome": "left", "why": "by_hand"}
    openalgo = OpenAlgo(answer(state="held"), answer(left), answer(left))

    async def body(desk, canceller, told):
        await look(desk)
        await settled(canceller)
        assert [line for line in told.lines if "left working" in line] == []
        for _ in range(2):
            await look(desk)
            await settled(canceller)

    told = run(openalgo, body, store=store)
    assert len([line for line in told.lines if "left working" in line]) == 1
    assert len(openalgo.asked) == 3


def test_the_same_notice_is_not_asked_about_twice_at_once(tmp_path, quick):
    store = Store(tmp_path / "alerts.db")
    openalgo = OpenAlgo(answer(STOP))

    async def body(desk, canceller, told):
        openalgo.hold = asyncio.Event()
        await look(desk)
        await asyncio.sleep(0.02)
        assert canceller.busy()
        await look(desk)  # a newer fill's look while the first question is out
        openalgo.hold.set()
        await settled(canceller)

    told = run(openalgo, body, store=store)
    assert len(openalgo.asked) == 1
    assert len([line for line in told.lines if line.startswith("Target filled")]) == 1


def test_a_reversal_is_never_asked_about(tmp_path, quick):
    """Flipped, not flat: the desk's words are about the short now held, and nothing is asked."""
    store = Store(tmp_path / "alerts.db")
    openalgo = OpenAlgo(answer(STOP))

    async def body(desk, canceller, told):
        rows = [position(quantity=-65, day_buy=65, day_sell=130)]
        through = target("t1", quantity=130)

        async def read():
            return HeldBooks(rows, [ENTRY, stop(), through], [], live=True)

        desk.read = read
        await look(desk)

    told = run(openalgo, body, store=store)
    assert openalgo.asked == []
    assert any("would add to the short you now hold" in line for line in told.lines)


# ---- a stop of the service ---------------------------------------------------------------------------


def test_what_waits_at_a_stop_is_told_and_what_is_out_gets_a_moment(tmp_path, quick):
    store = Store(tmp_path / "alerts.db")
    openalgo = OpenAlgo(answer(STOP))

    async def body(desk, canceller, told):
        openalgo.hold = asyncio.Event()  # OpenAlgo does not answer in time
        await look(desk)
        await asyncio.sleep(0.02)
        canceller.take("NFO", "NIFTY21OCT2626000CE", ("s9",), "leftover:other", "The other line.",
                       lambda some: "The other line.", lambda: True)  # fmt: skip
        canceller.close()
        assert told.lines[-1] == "The other line."
        assert not canceller.take("NFO", OPTION, ("s3",), "n", "l", lambda s: "l", lambda: True)
        await settled(canceller)

    told = run(openalgo, body, store=store)
    assert told.lines[-1].startswith(PLAIN) and "may already be cancelled" in told.lines[-1]


# ---- the sandbox --------------------------------------------------------------------------------------


def sandbox(openalgo, *messages_, setting="sandbox"):
    async def body(desk, canceller, told):
        for message in messages_:
            canceller.sandbox_fill(message)
        await settled(canceller)

    return run(openalgo, body, setting)


def test_a_sandbox_cancel_is_told_as_the_sandboxs():
    fill = update("SB1", "complete", mode="analyze", action="SELL")
    openalgo = OpenAlgo(answer(STOP))
    import unittest.mock as mock

    with (
        mock.patch.object(ask_first, "SETTLE_S", 0.0),
        mock.patch.object(loopback, "refusal", lambda url, *a, **k: None),
    ):
        told = sandbox(openalgo, fill, fill)  # the same update twice asks once
    assert told.lines == [
        f"Sandbox: target filled; your stop on {NAME} was cancelled (SELL 65, trigger ₹88.00)."
    ]
    (asked,) = openalgo.asked
    assert (asked["book"], asked["orders"]) == ("sandbox", None)


def test_a_sandbox_order_left_is_not_told_and_other_news_asks_nothing(quick):
    left = {**STOP, "outcome": "left", "why": "more"}
    openalgo = OpenAlgo(answer(left), answer())
    told = sandbox(
        openalgo,
        update("SB1", "complete", mode="analyze", action="SELL"),
        update("SB2", "cancelled", mode="analyze"),
        update("SB3", "trigger pending", mode="analyze"),
        update("L1", "complete", mode="live"),
    )
    assert told.lines == []
    assert len(openalgo.asked) == 1


def test_a_sandbox_fill_asks_nothing_while_the_setting_is_off(quick):
    openalgo = OpenAlgo()
    fill = update("SB1", "complete", mode="analyze", action="SELL")
    assert sandbox(openalgo, fill, setting="off").lines == []
    assert openalgo.asked == []


# ---- the service's own ---------------------------------------------------------------------------------


def test_the_service_reads_the_setting_from_openalgos_env_each_time(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("APP_KEY = 'x'\n")
    monkeypatch.setenv("API_KEY_PEPPER", "p" * 48)

    class Settings:
        openalgo_url, env_file = "http://127.0.0.1:5000", env

    canceller = ask_first.canceller_for(Settings, None, lambda alerts: None, lambda: NOW)
    assert not canceller.covers("live") and not canceller.covers("sandbox")
    env.write_text("SUDARSHAN_LEFTOVER_CANCEL='sandbox'\n")
    assert canceller.covers("sandbox") and not canceller.covers("live")
    env.write_text("SUDARSHAN_LEFTOVER_CANCEL='on'\n")
    assert canceller.covers("sandbox") and canceller.covers("live")
    env.unlink()
    assert not canceller.covers("live")
    monkeypatch.delenv("API_KEY_PEPPER")
    env.write_text("SUDARSHAN_LEFTOVER_CANCEL='on'\n")
    canceller = ask_first.canceller_for(Settings, None, lambda alerts: None, lambda: NOW)
    assert not canceller.covers("live")  # no key to seal with: told only


def test_the_two_sides_read_the_setting_alike(monkeypatch):
    from sudarshan.books import order_flags

    assert ask_first.ENV == order_flags.LEFTOVER_CANCEL
    for value in ("on", " ON ", "'on'", "sandbox", '"Sandbox"', "off", "", "yes", "1", "true"):
        monkeypatch.setenv(order_flags.LEFTOVER_CANCEL, value)
        assert ask_first.stage(value) == order_flags.stage(order_flags.LEFTOVER_CANCEL), value


def test_the_question_fits_the_routes_size_limit():
    from sudarshan.autologin.handoff import MAX_SEALED_BYTES, seal

    blob = seal(KEY, "leftover", book="live", exchange="NFO", symbol="N" * 64,
                orders=["2" * 20] * 50)  # fmt: skip
    assert len(blob) < MAX_SEALED_BYTES
    assert json.dumps({"kind": ask_first.KIND}) and ask_first.KIND in messages.AFTER_ORDER_ALERTS
