"""An alert on a position, whole (M10.2, D9): set through the owner's desk on what OpenAlgo's books
say, judged on the feed's ticks, told on Telegram, stopped when the position is closed. The feed and
OpenAlgo are the fakes; the clock is the test's own.
"""

from __future__ import annotations

import types

import pytest
from alerts_fakes import API_KEY, OWNER, FakeOpenAlgo, book_row, ist, trade_row, wait_until
from market_fakes import FakeFeed
from test_market_desk import closed, heard, opened, refused, run
from test_market_runtime import Clock, record
from test_market_runtime import heard as goes_by

from sudarshan.alerts.market import positions
from sudarshan.alerts.market.config import MarketSettings
from sudarshan.alerts.market.desk import OwnerDesk
from sudarshan.alerts.market.held import Look
from sudarshan.alerts.market.runtime import MarketRuntime
from sudarshan.alerts.outbox import Pacer
from sudarshan.alerts.owner import Owner

KEY, SYMBOL = "NSE_FO|54321", "NIFTY29DEC2626000CE"
NAME = "NIFTY 29 DEC 26000 CE"
DRAFT = {
    "symbol": SYMBOL, "exchange": "NFO", "instrument_key": KEY, "tick_size": "0.05",
    "expiry": "2026-12-29", "kind": "position",
    "params": {"side": "profit", "amount": "5000", "product": "NRML"},
}  # fmt: skip


def row(quantity: int, pnl: float, ltp: float, bought: int, sold: int, **fields) -> dict:
    """A positions row as OpenAlgo gives Upstox's; the sandbox's has no day figures."""
    return {"symbol": SYMBOL, "exchange": "NFO", "product": "NRML", "quantity": quantity,
            "average_price": 100.0, "pnl": pnl, "ltp": ltp, "day_buy_quantity": bought,
            "day_sell_quantity": sold} | fields  # fmt: skip


def order(number: int, side: str, units: int) -> dict:
    return book_row(f"o{number}", action=side, quantity=units, product="NRML", symbol=SYMBOL,
                    timestamp="28-Dec-2026 09:20:00")  # fmt: skip


def filled(number: int, side: str, units: int) -> dict:
    return {"type": "order_update", "mode": "live", "orderid": f"o{number}", "symbol": SYMBOL,
            "exchange": "NFO", "action": side, "quantity": units, "filled_quantity": units,
            "average_price": 110.0, "product": "NRML", "order_status": "complete",
            "pricetype": "MARKET"}  # fmt: skip


def holds(notify: FakeOpenAlgo, quantity: int, pnl: float, ltp: float, *orders) -> None:
    """OpenAlgo's books: ``orders`` are (side, units), numbered from 1."""
    bought = sum(units for side, units in orders if side == "BUY")
    sold = sum(units for side, units in orders if side == "SELL")
    notify.positions = [row(quantity, pnl, ltp, bought, sold)]
    notify.orders = [order(n, *each) for n, each in enumerate(orders, 1)]
    notify.trades = [trade_row(f"o{n}", units) | {"symbol": SYMBOL, "product": "NRML",
                     "action": side} for n, (side, units) in enumerate(orders, 1)]  # fmt: skip


@pytest.fixture
def soon(monkeypatch):
    monkeypatch.setattr(positions, "SETTLE_MS", 0)
    monkeypatch.setattr(positions, "RETRY_MS", (0,))


async def on(settings, feed, clock, **env):
    office, rt, task = await opened(settings, feed, clock, **env)
    stream = types.SimpleNamespace(state="connected", on_order=None)
    rt.follow_orders(stream)
    return office, rt, task, stream


def card(state: dict) -> dict:
    return state["alerts"][0]


def test_from_the_books_to_telegram_and_its_history(alerts, quick, soon):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            office, rt, task, stream = await on(alerts(notify), feed, clock)
            made = await office.call("create", {"alert": DRAFT})
            assert made["params"] == DRAFT["params"] | {"book": "live"}
            assert made["words"]["condition"] == "Position at a profit of ₹5,000.00 or more (NRML)"
            await heard(rt, feed, KEY)
            await wait_until(lambda: rt.book.unread(rt.alert(1), rt.market) is None)
            state = await office.call("state", {})
            assert card(state)["check"] is None  # simply watching
            assert card(state)["words"]["checks_at"] == (
                "Read at 10:00: long 65, no profit or loss at ₹100.00"
            )
            await feed.tick(KEY, 176.90)  # 4,998.50
            await feed.tick(KEY, 176.95)  # 5,001.75
            await wait_until(lambda: notify.messages)
            said = (f"Alert: {NAME} position reached your profit level: a profit of ₹5,001.75, your "
                    "level is ₹5,000.00 · long 65 (NRML), last price ₹176.95 (NFO)")  # fmt: skip
            assert said in notify.messages[0]
            [event] = (await office.call("events", {}))["events"]
            assert (event["kind"], event["value"], event["level"]) == (
                "position", "₹5,001.75", "₹5,000.00")  # fmt: skip
            state = await office.call("state", {})
            assert card(state)["status_reason"] == "Fired once at 10:00 on 28 Dec"
            assert rt.positions.table == {}  # nothing is read for a stopped alert
            await closed(rt, task)

    run(scenario)


def test_the_owners_own_fill_is_judged_though_no_trade_follows(alerts, quick, soon):
    """He adds in a quiet contract: his is the last trade, and it comes before the books show it."""

    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            office, rt, task, stream = await on(alerts(notify), feed, clock)
            loss = DRAFT | {"params": DRAFT["params"] | {"side": "loss", "amount": "2000"}}
            await office.call("create", {"alert": loss})
            await heard(rt, feed, KEY)
            await feed.tick(KEY, 100.0)
            await wait_until(lambda: rt.book.unread(rt.alert(1), rt.market) is None)
            await wait_until(lambda: rt.stats["judged"])
            holds(notify, 130, -2275, 65, ("BUY", 65), ("BUY", 65))
            stream.on_order(filled(2, "BUY", 65))
            await feed.tick(KEY, 65.0)
            await wait_until(lambda: notify.messages)
            assert notify.messages[0].splitlines()[1] == (
                "Alert: NIFTY 29 DEC 26000 CE position reached your loss level: a loss of ₹2,275.00, "
                "your level is ₹2,000.00 · long 130 (NRML), last price ₹65.00 (NFO)"
            )
            assert rt.stats["judged"] == 2 and rt.alert(1).status == "stopped"
            await closed(rt, task)

    run(scenario)


def test_a_position_closed_with_no_order_update_is_told_once(alerts, quick, soon):
    """OpenAlgo's own stream from Upstox was reconnecting: two alerts on it end in one message."""

    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            office, rt, task, stream = await on(alerts(notify), feed, clock)
            for side in ("loss", "profit"):
                params = DRAFT["params"] | {"side": side, "amount": "2000"}
                await office.call("create", {"alert": DRAFT | {"params": params}})
            await heard(rt, feed, KEY)
            await wait_until(lambda: rt.book.unread(rt.alert(2), rt.market) is None)
            holds(notify, 0, -65, 99, ("BUY", 65), ("SELL", 65))
            await goes_by(rt, feed, clock, 15, 5)
            await wait_until(lambda: rt.alert(2).status == "stopped")
            await feed.tick(KEY, 69.0)  # past the loss level, had it still been held
            await goes_by(rt, feed, clock, 60, 5)
            assert len(notify.messages) == 1
            assert notify.messages[0].count("Position closed; no order update came for it.") == 2
            assert rt.alert(1).status == "stopped" and rt.stats["fires"] == 0
            await closed(rt, task)

    run(scenario)


def test_a_close_stops_it_in_words_and_a_restart_sets_it_on_the_new_position(alerts, quick, soon):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            settings = alerts(notify)
            office, rt, task, stream = await on(settings, feed, clock)
            made = await office.call("create", {"alert": DRAFT})
            await heard(rt, feed, KEY)
            await wait_until(lambda: rt.book.unread(rt.alert(1), rt.market) is None)
            holds(notify, 0, 650, 110, ("BUY", 65), ("SELL", 65))
            clock.advance(1)
            stream.on_order(filled(2, "SELL", 65))
            await feed.tick(KEY, 500)  # far past the level: what it was set on is not held
            await wait_until(lambda: rt.alert(1).status == "stopped")
            state = await office.call("state", {})
            assert card(state)["status_reason"] == "Position closed at 10:00 on 28 Dec"
            assert notify.messages == []  # his own close: the order alerts tell it
            gone = await refused(office.call("update", {"id": 1, "version": made["version"],
                                                        "action": "restart"}))  # fmt: skip
            assert (gone.status, str(gone)) == (400, (
                f"You hold no {NAME} in NRML now. An alert on a profit or a loss is set on an open "
                "position."))  # fmt: skip
            holds(notify, -65, 650, 110, ("BUY", 65), ("SELL", 65), ("SELL", 65))
            back = await office.call("update", {"id": 1, "version": made["version"],
                                                "action": "restart"})  # fmt: skip
            assert back["status"] == "active"
            assert rt.positions.ties[1][:4] == (20261228, -65, 65, 130)
            await closed(rt, task)
            assert record(settings, "looks")[1][:4] == (20261228, -65, 65, 130)

    run(scenario)


def test_a_flip_is_told_on_telegram_since_something_is_still_held(alerts, quick, soon):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            office, rt, task, stream = await on(alerts(notify), feed, clock)
            await office.call("create", {"alert": DRAFT})
            await wait_until(lambda: rt.book.unread(rt.alert(1), rt.market) is None)
            holds(notify, -65, 650, 110, ("BUY", 65), ("SELL", 130))
            stream.on_order(filled(2, "SELL", 130))
            await wait_until(lambda: notify.messages)
            assert (f"Alert ended: {NAME}: position at a profit of ₹5,000.00 or more (NRML). Position "
                    "closed and turned at 10:00 on 28 Dec: you now hold it short 65. This alert was "
                    "for the long one. It watches nothing now; set it again if you still want it."
                    ) in notify.messages[0]  # fmt: skip
            await closed(rt, task)

    run(scenario)


def test_what_cannot_be_told_is_refused_and_nothing_is_saved(alerts, quick, soon):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task, stream = await on(alerts(notify), feed, clock)

            async def why(**fields):
                exc = await refused(office.call("create", {"alert": DRAFT | fields}))
                assert (await office.call("state", {}))["alerts"] == []
                return exc.status, exc.field, str(exc)

            assert (await why())[:2] == (400, "product")
            notify.positions_status = 500
            assert await why() == (503, None, "Your positions could not be read just now, so this "
                                   "was not saved. Try again in a minute.")  # fmt: skip
            notify.positions_status = 200
            holds(notify, 65, 0, 100, ("BUY", 65), ("SELL", 65))
            notify.positions[0]["day_sell_quantity"] = 0  # the row lags its last fill
            assert (await why())[2].startswith("Your positions do not show your last order yet")
            holds(notify, 65, 0, 100, ("BUY", 65))
            notify.positions[0]["average_price"] = 0
            assert (await why())[2].startswith("No average price came with this position")
            stream.state = "off"
            assert (await why())[2].startswith("Order alerts are switched off on the server")
            await closed(rt, task)

    run(scenario)


def test_an_edit_keeps_the_position_and_the_app_in_analyze_mode_is_said(alerts, quick, soon):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            office, rt, task, stream = await on(alerts(notify), feed, clock)
            made = await office.call("create", {"alert": DRAFT})
            await wait_until(lambda: rt.book.unread(rt.alert(1), rt.market) is None)
            tie = rt.positions.ties[1]
            notify.analyze = True
            reads = len(notify.paths)
            other = DRAFT | {"params": DRAFT["params"] | {"side": "loss", "amount": "2000"}}
            edited = await office.call("update", {"id": 1, "version": made["version"],
                                                  "action": "edit", "alert": other})  # fmt: skip
            assert edited["params"] == other["params"] | {"book": "live"}
            assert rt.positions.ties[1] == tie and len(notify.paths) == reads  # nothing asked
            clock.advance(60)
            await wait_until(lambda: rt.book.unread(rt.alert(1), rt.market) is not None)
            assert office.check(rt.alert(1), rt.now_ms()) == {
                "code": "waiting", "real_time": True,
                "line": "Not checking: the app is in Analyze mode, so your Live positions cannot be "
                "read"}  # fmt: skip
            paused = await office.call("update", {"id": 1, "version": edited["version"],
                                                  "action": "pause"})  # fmt: skip
            assert rt.positions.table == {} and paused["status"] == "paused"
            no = await refused(office.call("update", {"id": 1, "version": paused["version"],
                                                      "action": "resume"}))  # fmt: skip
            assert str(no) == ("This alert is on a Live position. Switch the app to Live mode, "
                               "then try again.")  # fmt: skip
            await closed(rt, task)

    run(scenario)


def test_a_restarted_service_goes_on_with_the_saved_position(alerts, quick, soon):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            settings = alerts(notify)
            office, rt, task, _ = await on(settings, feed, clock)
            await office.call("create", {"alert": DRAFT})
            await wait_until(lambda: rt.book.unread(rt.alert(1), rt.market) is None)
            await closed(rt, task)
            # closed and opened again while the service was down
            holds(notify, 65, 650, 110, ("BUY", 65), ("SELL", 65), ("BUY", 65))
            clock.advance(120)
            market = MarketSettings.from_env({
                "SUDARSHAN_MARKET_ALERTS": "on", "SUDARSHAN_ALERTS_FEED_URL": feed.url,
                "SUDARSHAN_ALERTS_FEED_ZMQ": feed.endpoint})  # fmt: skip
            again = MarketRuntime(settings, market, owner_reader=lambda: Owner(OWNER, API_KEY),
                                  pacer=Pacer(), clock=clock)  # fmt: skip
            again.follow_orders(types.SimpleNamespace(state="connected", on_order=None))
            import asyncio

            task = asyncio.create_task(again.run())
            await wait_until(lambda: 1 in again._alerts and again.alert(1).status == "stopped")
            reason = card(await OwnerDesk(again).call("state", {}))["status_reason"]
            assert reason.startswith("This position may have been closed and opened again")
            await closed(again, task)

    run(scenario)


def test_the_saved_position_goes_with_its_alert(alerts, quick, soon):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            settings = alerts(notify)
            office, rt, task, _ = await on(settings, feed, clock)
            await office.call("create", {"alert": DRAFT})
            assert record(settings, "looks")[1][:4] == Look(20261228, 65, 65, 0, 0)[:4]
            await office.call("delete", {"id": 1})
            assert record(settings, "looks") == {} and rt.positions.table == {}
            await closed(rt, task)

    run(scenario)
