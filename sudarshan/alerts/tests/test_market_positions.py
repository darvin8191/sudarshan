"""When the books behind an alert on a position are read, and what a read settles (M10.2, D9).

A small account stands in for OpenAlgo: fills change its positions the way Upstox's rows do, may show
in them late, and may go unheard on the order stream. The clock is the test's own.
"""

from __future__ import annotations

import asyncio
from datetime import datetime

import pytest

from sudarshan.alerts.market import held, spec
from sudarshan.alerts.market.held import LIVE, SANDBOX, Look, Row
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.kinds import position
from sudarshan.alerts.market.positions import (
    DOWN,
    KEEP_MS,
    MISSING_MS,
    OFF,
    RESYNC_MS,
    RETRY_MS,
    SETTLE_MS,
    UP,
    Books,
    PositionWatch,
)
from sudarshan.alerts.resync import BookUnavailable
from sudarshan.autologin.schedule import IST

SYMBOL, KEY = "NIFTY29DEC2626000CE", "NSE_FO|54321"


def ms(text: str, day: int = 28) -> int:
    hour, minute, second = (*map(int, text.split(":")), 0)[:3]
    return int(datetime(2026, 12, day, hour, minute, second, tzinfo=IST).timestamp() * 1000)


class Account:
    """One contract's fills, and OpenAlgo's books of them; ``hears`` is the order stream."""

    def __init__(self, world, book=LIVE):
        self.world, self.book = world, book
        self.orders, self.carried, self.price = [], {}, 100.0
        self.hidden = 0  # the last fills the positions do not show yet
        self.dropped = False  # Upstox answers without the row

    def fill(self, side, units, price=None, product="NRML", heard=True, symbol=SYMBOL):
        self.price = price or self.price
        order = {"orderid": f"o{len(self.orders) + 1}", "symbol": SYMBOL, "exchange": "NFO",
                 "action": side, "quantity": units, "product": product, "order_status": "complete",
                 "average_price": self.price, "timestamp": self.world.stamp()}  # fmt: skip
        self.orders.append(order)
        if heard:
            self.world.watch.heard({
                "type": "order_update", "mode": "analyze" if self.book == SANDBOX else "live",
                "filled_quantity": units, **order, "symbol": symbol})  # fmt: skip

    def rows(self):
        shown = self.orders[: len(self.orders) - self.hidden]
        out = []
        for product in {*self.carried, *(o["product"] for o in shown)}:
            quantity, cost = self.carried.get(product, (0, 0.0))
            average, booked = (cost / quantity if quantity else 0.0), 0.0
            bought = sold = 0
            for order in (o for o in shown if o["product"] == product):
                sign, units, price = 1 if order["action"] == "BUY" else -1, order["quantity"], order[
                    "average_price"]  # fmt: skip
                closes = min(units, abs(quantity)) if quantity * sign < 0 else 0
                booked += closes * (average - price) * sign
                after = quantity + sign * units
                if closes < units:  # opened, or added to
                    held_on = 0 if closes else abs(quantity)
                    average = (average * held_on + price * (units - closes)) / abs(after)
                quantity, cost = after, cost + sign * units * price
                bought, sold = (bought + units, sold) if sign > 0 else (bought, sold + units)
            row = {"symbol": SYMBOL, "exchange": "NFO", "product": product, "quantity": quantity,
                   "average_price": average if quantity else 0.0, "ltp": self.price,
                   "pnl": round(quantity * self.price - cost, 2)}  # fmt: skip
            if self.book == LIVE:
                row |= {"day_buy_quantity": bought, "day_sell_quantity": sold,
                        "realised": round(booked, 2)}  # fmt: skip
            else:
                row |= {"today_realized_pnl": round(booked, 2)}
            out.append(row)
        return [] if self.dropped else out

    def trades(self):
        return [{name: order[name] for name in ("orderid", "symbol", "exchange", "action",
                 "quantity", "product", "average_price", "timestamp")} for order in self.orders]  # fmt: skip


class World:
    def __init__(self, now="10:00", day=28):
        self.now, self.app, self.stream, self.down = ms(now, day), LIVE, UP, False
        self.calls, self.changed, self.ended, self.saved = [], [], [], []
        self.watch = self.start()
        self.live, self.sandbox = Account(self), Account(self, SANDBOX)
        self.during = None  # what happens while the books are read

    def start(self):
        return PositionWatch(
            self.read, lambda: self.now, lambda: self.stream,
            lambda alerts: [(ms("9:15", self.day), ms("15:45", self.day))] if alerts else [],
            changed=self.changed.append, ended=lambda *end: self.ended.append(end),
            save=lambda alert_id, look: self.saved.append((alert_id, look)),
        )  # fmt: skip

    @property
    def day(self):
        return datetime.fromtimestamp(self.now / 1000, IST).day

    def stamp(self):
        return datetime.fromtimestamp(self.now / 1000, IST).strftime("%Y-%m-%d %H:%M:%S")

    async def read(self, full):
        self.calls.append("full" if full else "light")
        if self.down:
            raise BookUnavailable("OpenAlgo did not answer")
        account = self.live if self.app == LIVE else self.sandbox
        rows, orders = account.rows(), [dict(order) for order in account.orders]
        if self.during is not None:
            during, self.during = self.during, None
            during()
        return Books(self.app, rows, orders, account.trades()) if full else Books(self.app, rows)

    def alert(self, alert_id=1, product="NRML", book=LIVE):
        row = spec.check({
            "instrument_key": KEY, "symbol": SYMBOL, "exchange": "NFO", "tick_size": "0.05",
            "expiry": "2026-12-29", "kind": "position",
            "params": {"side": "loss", "amount": "2000", "product": product, "book": book},
        }, ms("9:00"))  # fmt: skip
        return spec.Alert.of(row | {"id": alert_id, "version": 1, "status": "active"})

    def after(self, passed_ms=0):
        """The clock moves on in tenths of a second, a pass at each."""

        async def run():
            end = self.now + passed_ms
            await self.watch.step()
            while self.now < end:
                self.now = min(self.now + 100, end)
                await self.watch.step()

        asyncio.run(run())
        return self

    def held(self, alert):
        return self.watch.table.get(position.place(alert))


def opened(units=65, **kinds):
    """A position of ``units`` with one alert on it, its books settled at 10:00."""
    world = World()
    account = world.live if kinds.get("book", LIVE) == LIVE else world.sandbox
    world.app = kinds.get("book", LIVE)
    account.fill("BUY" if units > 0 else "SELL", abs(units), product=kinds.get("product", "NRML"))
    alert = world.alert(**kinds)
    world.watch.put(alert)
    world.after()
    assert world.held(alert).quantity == units
    world.calls.clear(), world.changed.clear(), world.saved.clear()
    return world, alert


def test_nothing_is_read_without_an_alert():
    world = World()
    world.live.fill("BUY", 65)
    world.after(5 * RESYNC_MS)
    assert world.calls == []


def test_the_first_read_gives_the_row_and_the_alert_its_position():
    world = World()
    alert = world.alert()
    world.live.fill("BUY", 65, 98.4)
    world.watch.put(alert)
    assert world.held(alert) == position.ORDERS_DOWN  # the stream has not been asked yet
    world.after()
    assert world.held(alert) == Row(65, *map(held._number, (98.4, 0, 98.4)), at=world.now)
    assert world.saved == [(1, Look(20261228, 65, 65, 0, world.now))]
    assert world.changed[-1] == [1]


def test_the_resync_is_one_read_of_the_positions_every_15_seconds_in_the_session_alone():
    assert RESYNC_MS == 15_000
    world, alert = opened()
    world.live.price = 104.0  # the book prices itself anew; the quantity stands
    world.after(3 * RESYNC_MS)
    assert world.calls == ["light"] * 3
    assert (world.held(alert).ltp, world.held(alert).pnl) == (104, 260)
    assert world.saved == []  # nothing about the position itself changed
    world.now = ms("15:45")
    world.calls.clear()
    world.after(3 * RESYNC_MS)
    assert world.calls == []


@pytest.mark.parametrize(
    "book,out,back",
    [(LIVE, 120, 121), (LIVE, 100, 100), (SANDBOX, 120, 121), (SANDBOX, 120, 100)],
)
def test_closed_and_opened_again_with_no_event_is_another_position(book, out, back):
    """OpenAlgo's own stream from Upstox was reconnecting: this service's link to it was up all along.
    Opened at 100, so the second case leaves only the day's quantities to tell it by."""
    world, alert = opened(book=book)
    account = world.live if book == LIVE else world.sandbox
    account.fill("SELL", 65, out, heard=False)
    account.fill("BUY", 65, back, heard=False)
    world.after(RESYNC_MS)
    end = held.End(held.REOPENED, None, 65)
    assert world.ended == [(alert, end, 65)] and world.calls == ["light", "full"]
    assert position.ended_line("NIFTY 29 DEC 26000 CE", alert, end, 65).startswith("Alert ended: ")


def test_a_close_with_no_event_ends_it_and_is_told():
    world, alert = opened()
    world.live.fill("SELL", 65, 99, heard=False)
    world.after(RESYNC_MS - 100)
    assert world.held(alert).quantity == 65  # the longest that what is no longer held is judged
    world.after(100)
    end = held.End(held.CLOSED, None, 0)
    assert world.ended == [(alert, end, 65)]
    assert position.ended_line("NIFTY 29 DEC 26000 CE", alert, end, 65) == (
        "Alert ended: NIFTY 29 DEC 26000 CE: position at a loss of ₹2,000.00 or more (NRML). Position "
        "closed; no order update came for it."
    )


@pytest.mark.parametrize("side,units,left", [("SELL", 65, 65), ("BUY", 65, 195)])
def test_a_part_close_or_an_add_with_no_event_is_in_the_figure_within_15_seconds(side, units, left):
    world, alert = opened(130)
    world.live.fill(side, units, 110, heard=False)
    world.after(RESYNC_MS)
    assert world.held(alert).quantity == left and world.ended == []


def test_a_read_that_fails_keeps_to_its_own_waits():
    world, alert = opened()
    world.down = True
    world.after(10 * 60_000)
    assert 40 <= len(world.calls) <= 45  # it was asked again on every pass once the row was old


def test_in_the_evening_what_cannot_be_settled_is_left_until_the_morning():
    world, alert = carried()  # nothing traded today, and nothing listed
    world.now = ms("20:00")
    world.watch._ask(world.now)
    world.calls.clear()
    world.after(60 * 60_000)
    assert 1 <= len(world.calls) <= len(RETRY_MS) + 1
    world.calls.clear()
    world.now = ms("9:05", 29)
    world.after(100)
    assert world.calls == ["full"]


def test_a_part_close_is_not_judged_until_the_books_show_it():
    world, alert = opened(130)
    world.live.fill("SELL", 65, 110)
    assert world.held(alert) == position.DOUBT
    world.after(SETTLE_MS - 100)
    assert world.held(alert) == position.DOUBT and world.calls == []
    world.after(100)
    row = world.held(alert)
    assert (row.quantity, row.pnl, row.ltp) == (65, 1300, 110) and world.calls == ["full"]
    assert world.ended == [] and world.saved[-1][1][:4] == (20261228, 65, 130, 65)


def test_a_burst_of_fills_is_one_read():
    world, alert = opened()
    for _ in range(3):
        world.live.fill("BUY", 65)
        world.after(400)
    world.after(SETTLE_MS)
    assert world.calls == ["full"] and world.held(alert).quantity == 260


def test_rows_that_lag_the_fill_are_read_again_and_never_used():
    world, alert = opened(130)
    world.live.hidden = 1
    world.live.fill("SELL", 65, 110)
    world.after(4000)
    assert world.held(alert) == position.BEHIND and len(world.calls) >= 2
    world.live.hidden = 0
    world.after(3000)
    assert world.held(alert).quantity == 65 and world.ended == []


def test_a_fill_while_the_books_are_read_settles_nothing():
    world, alert = opened(130)
    world.during = lambda: world.live.fill("SELL", 65, 120)
    world.live.fill("BUY", 65, 110)
    world.after(SETTLE_MS)
    assert world.held(alert) == position.DOUBT
    world.after(SETTLE_MS)
    assert world.held(alert).quantity == 130


@pytest.mark.parametrize("book", [LIVE, SANDBOX])
def test_a_close_ends_the_alert_with_its_time(book):
    world, alert = opened(book=book)
    account = world.live if book == LIVE else world.sandbox
    at = world.now
    account.fill("SELL", 65, 120)
    world.after(SETTLE_MS)
    assert world.ended == [(alert, held.End(held.CLOSED, at, 0), 65)]
    assert world.watch.table == {} and world.watch.ties == {}


def test_a_close_whose_row_upstox_drops_is_known_from_its_own_fills():
    world, alert = opened()
    world.live.dropped = True
    world.live.fill("SELL", 65, 120)
    world.after(SETTLE_MS)
    assert [end.code for _, end, _ in world.ended] == [held.CLOSED]


@pytest.mark.parametrize("book", [LIVE, SANDBOX])
def test_closed_and_opened_again_between_two_reads_is_another_position(book):
    world, alert = opened(book=book)
    account = world.live if book == LIVE else world.sandbox
    account.fill("SELL", 65, 120)
    closed_at = world.now
    world.after(300)
    account.fill("BUY", 65, 121)
    world.after(SETTLE_MS)
    assert world.ended == [(alert, held.End(held.REOPENED, closed_at, 65), 65)]


def test_added_to_and_part_closed_between_two_reads_is_the_same_one():
    world, alert = opened()
    world.live.fill("BUY", 65, 120)
    world.after(300)
    world.live.fill("SELL", 65, 121)
    world.after(SETTLE_MS)
    assert world.ended == [] and world.held(alert).quantity == 65


def test_a_flip_ends_it():
    world, alert = opened()
    at = world.now
    world.live.fill("SELL", 130, 120)
    world.after(SETTLE_MS)
    assert world.ended == [(alert, held.End(held.TURNED, at, -65), 65)]


def test_a_fill_the_stream_named_in_another_way_is_seen_in_the_row():
    world, alert = opened(130)
    world.live.fill("SELL", 65, 110, symbol="NIFTY 26000 CE 29 DEC 26")
    world.after(SETTLE_MS)
    assert world.calls == ["light", "full"] and world.held(alert).quantity == 65


def test_a_conversion_to_another_product_ends_it_and_says_so():
    world, alert = opened(product="MIS")
    world.live.orders[0]["product"] = "MIS"
    world.live.rows = lambda: [
        {"symbol": SYMBOL, "exchange": "NFO", "product": product, "quantity": units, "ltp": 100,
         "average_price": 100, "pnl": 0, "day_buy_quantity": units, "day_sell_quantity": 0}
        for product, units in (("MIS", 0), ("NRML", 65))
    ]  # fmt: skip
    world.after(RESYNC_MS)
    assert world.ended == [(alert, held.End(held.GONE, None, 0), 65)]


def carried():
    """An alert on a position of the trading day before, the service just started."""
    world = World()
    alert = world.alert()
    world.watch.put(alert, Look(20261224, 65, 65, 0, ms("15:44", 24)))
    return world, alert


def test_a_row_missing_for_a_moment_ends_nothing():
    world, alert = carried()
    world.live.carried = {"NRML": (65, 6500.0)}
    world.live.dropped = True
    world.after(MISSING_MS - 5_000)
    assert world.held(alert) == position.MISSING and world.ended == []
    world.live.dropped = False
    world.after(30_000)
    assert world.held(alert).quantity == 65 and world.ended == []


def test_a_row_that_stays_missing_ends_it():
    world, alert = carried()  # nothing traded today, and nothing listed
    seen = world.watch.ties[1].at
    world.after(MISSING_MS + RESYNC_MS)
    assert world.ended == [(alert, held.End(held.GONE, None, 0, seen), 65)]


# ---- the app's mode ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "book,other,why",
    [(LIVE, SANDBOX, position.APP_ANALYZE), (SANDBOX, LIVE, position.APP_LIVE)],
)
def test_the_app_in_the_other_mode_is_said_and_costs_one_read_every_15_seconds(book, other, why):
    world, alert = opened(book=book)
    world.app = other
    # the other book holds the same contract: it is never taken for this one
    (world.sandbox if other == SANDBOX else world.live).fill("BUY", 195)
    world.after(RESYNC_MS)
    assert world.held(alert) == why and world.ended == []
    world.calls.clear()
    world.after(3 * RESYNC_MS)
    assert world.calls == ["light"] * 3
    world.app = book
    world.after(RESYNC_MS)
    assert world.held(alert).quantity == 65 and world.ended == []


def test_a_position_closed_while_the_app_was_in_analyze_mode_is_found():
    world, alert = opened()
    world.app = SANDBOX
    world.after(RESYNC_MS)
    at = world.now
    world.live.fill("SELL", 65, 120)
    assert world.held(alert) == position.DOUBT
    world.after(SETTLE_MS)
    assert world.held(alert) == position.APP_ANALYZE and world.ended == []
    world.app = LIVE
    world.after(RESYNC_MS)
    assert world.ended == [(alert, held.End(held.CLOSED, at, 0), 65)]


# ---- a restart, a day, the stream, a book that cannot be read ---------------------------------------


def restarted(world, *alerts):
    """The service again, with what market.db kept of each alert's position."""
    ties = dict(world.watch.ties)
    world.watch = world.start()
    for alert in alerts:
        world.watch.put(alert, ties[alert.id])
    return world


def test_a_restart_goes_on_with_the_same_position():
    world, alert = opened()
    world.now += 20 * 60_000
    world.live.fill("BUY", 65, heard=False)
    restarted(world, alert).after()
    assert world.held(alert).quantity == 130 and world.ended == []


def test_closed_and_opened_again_while_the_service_was_down():
    world, alert = opened()
    world.now += 60_000
    world.live.fill("SELL", 65, heard=False)
    world.live.fill("BUY", 65, heard=False)
    restarted(world, alert).after()
    assert world.ended == [(alert, held.End(held.REOPENED, None, 65), 65)]


def test_a_carried_position_is_read_again_each_day_before_it_is_judged():
    world, alert = opened()
    world.now = ms("23:00")
    world.stream = DOWN
    world.after()
    world.now = ms("8:45", 29)
    world.after()
    assert world.held(alert) == position.ORDERS_DOWN
    world.live.orders.clear()
    world.live.carried = {"NRML": (65, 65 * 104.0)}  # the broker counts from yesterday's close
    world.live.price, world.stream, world.calls = 104.0, UP, []
    world.after(1000)
    row = world.held(alert)
    assert (row.quantity, row.pnl, world.calls) == (65, 0, ["full"]) and world.ended == []
    assert world.watch.ties[1][:4] == (20261229, 65, 0, 0)


def test_a_position_squared_off_last_evening_ends_the_next_morning():
    world, alert = opened(product="MIS")
    world.now, world.stream = ms("15:20"), DOWN
    world.after()
    world.live.orders.clear()  # the next day's books know nothing of it
    world.now, world.stream = ms("9:14", 29), UP
    world.after(60_000)
    assert world.held(alert) == position.MISSING and world.ended == []
    world.after(MISSING_MS + RESYNC_MS)
    (_, end, was), = world.ended  # fmt: skip
    assert position.ended(end, "MIS", was) == (
        "Your positions no longer list it under MIS: after 10:00 on 28 Dec it was squared off, or "
        "converted to another product"
    )


def test_while_the_order_stream_is_down_nothing_is_judged():
    world, alert = opened()
    world.stream = DOWN
    world.after()
    assert world.held(alert) == position.ORDERS_DOWN
    world.live.fill("SELL", 30, heard=False)
    world.after(2 * RESYNC_MS)
    assert world.calls == []
    world.stream = UP
    world.after()
    assert world.calls == ["full"] and world.held(alert).quantity == 35


def test_order_alerts_switched_off_is_said():
    world, alert = opened()
    world.stream = OFF
    world.after()
    assert world.held(alert) == position.ORDERS_OFF


def test_books_that_cannot_be_read_are_said_once_the_row_is_old():
    world, alert = opened()
    world.down = True
    world.after(RESYNC_MS + 10_000)
    assert world.held(alert).quantity == 65  # nothing traded: the row stands for a while
    world.after(KEEP_MS)
    since = world.held(alert)
    assert since == Waiting(position.FAILED, ms("10:00:15"))
    assert position.NOTES[position.FAILED](since.detail).startswith("Not checking since 10:00: ")
    world.down = False
    world.after(RESYNC_MS)
    assert world.held(alert).quantity == 65 and world.watch._fails == 0


def test_a_fill_and_then_no_answer_is_not_judged_on_the_old_row():
    world, alert = opened(130)
    world.down = True
    world.live.fill("SELL", 65, 120)
    world.after(SETTLE_MS)
    assert world.held(alert) == position.DOUBT
    world.after(3_000)
    assert world.held(alert).code == position.FAILED


def test_a_failure_of_its_own_costs_only_the_alerts_on_positions():
    world, alert = opened()

    async def broken(full):
        raise RuntimeError("a bug")

    async def run():
        world.watch.read = broken
        world.now += RESYNC_MS
        task = asyncio.create_task(world.watch.run())
        await asyncio.sleep(0.05)
        assert not task.done()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    assert world.held(alert) == position.UNCLEAR


# ---- the owner sets one ------------------------------------------------------------------------------


def look(world, product="NRML"):
    return asyncio.run(world.watch.look_now("NFO", SYMBOL, product))


def test_an_alert_is_set_on_what_is_held_in_the_book_the_app_shows():
    world = World()
    world.live.fill("BUY", 65, 98.4)
    found = look(world)
    assert found[:3] == (LIVE, None, Look(20261228, 65, 65, 0, world.now))
    assert found.row.quantity == 65
    assert look(world, "MIS").why == position.MISSING
    world.app = SANDBOX
    assert look(world)[:2] == (SANDBOX, position.MISSING)
    world.sandbox.fill("SELL", 130)
    assert look(world)[:3] == (SANDBOX, None, Look(20261228, -130, 0, 130, world.now))


def test_nothing_is_set_on_a_closed_position_or_one_the_books_do_not_agree_on():
    world = World()
    world.live.fill("BUY", 65)
    world.live.hidden = 1
    world.live.fill("SELL", 65)
    assert look(world).why == position.BEHIND
    world.live.hidden = 0
    assert look(world).why == position.MISSING
    world.stream = OFF
    assert look(world).why == position.ORDERS_OFF


def test_two_alerts_on_one_position_share_its_reads_and_end_together():
    world, first = opened()
    second = world.alert(2)
    world.watch.put(second, Look(20261228, 65, 65, 0, world.now))
    world.after(RESYNC_MS)
    assert world.calls == ["light"]
    world.watch.drop(1)
    world.watch.put(first, Look(20261228, 65, 65, 0, world.now))
    world.live.fill("SELL", 65)
    world.after(SETTLE_MS)
    assert sorted(alert.id for alert, _, _ in world.ended) == [1, 2]
