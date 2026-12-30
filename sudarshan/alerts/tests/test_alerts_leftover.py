"""A closing order left working after its position is gone is told once, after the fill (M5.20)."""

from __future__ import annotations

import asyncio
import time
from datetime import date

import pytest
from alerts_fakes import (
    API_KEY,
    OPTION,
    OWNER,
    FakeOpenAlgo,
    FakeProxy,
    RunningClock,
    book_row,
    ist,
    trade_row,
    update,
    wait_until,
)

from sudarshan.alerts import leftover, messages, outbox
from sudarshan.alerts.leftover import LeftoverDesk, held_tail, judge, lines, moment
from sudarshan.alerts.orders import Alert
from sudarshan.alerts.owner import Owner
from sudarshan.alerts.resync import BookUnavailable, HeldBooks
from sudarshan.alerts.service import AlertService
from sudarshan.alerts.store import Store

TODAY = date(2026, 10, 21)
KEY = f"NFO:{OPTION}"
NAME = "NIFTY 21 OCT 25900 CE"
STOP_LEFT = (
    f"Order left working: {NAME} is closed, but your SELL stop for 65 (trigger ₹88.00) is still "
    "working. If it triggers it opens a new short position. Cancel it in Orders."
)


def position(quantity=0, day_buy=65, day_sell=65, **fields) -> dict:
    row = {
        "symbol": OPTION, "exchange": "NFO", "product": "MIS", "quantity": quantity,
        "average_price": 100.0, "day_buy_quantity": day_buy, "day_sell_quantity": day_sell,
    }  # fmt: skip
    return row | fields


def order(order_id, status, action, at, **fields) -> dict:
    return book_row(order_id, status, action=action, timestamp=f"21-Oct-2026 {at}", **fields)


def stop(order_id="s1", at="10:01:00", quantity=65, **fields) -> dict:
    kind = {"pricetype": "SL", "trigger_price": 88.0, "price": 87.0, "quantity": quantity}
    return order(order_id, "open", "SELL", at, **(kind | fields))


def target(order_id="t1", status="complete", at="10:01:30", **fields) -> dict:
    return order(order_id, status, "SELL", at, **({"pricetype": "LIMIT", "price": 132.0} | fields))


ENTRY = order("e1", "complete", "BUY", "10:00:00")


def books(positions, orders, trades=()) -> HeldBooks:
    return HeldBooks(list(positions), list(orders), list(trades), live=True)


def told(positions, orders, trades=(), heard=None) -> list[str]:
    judged = judge(KEY, books(positions, orders, trades), heard or {}, TODAY)
    return [text for _said, _ids, text in lines(judged, TODAY)]


# ---- the rule against OpenAlgo's rows -------------------------------------------------------


def test_the_target_fills_and_the_older_stop_is_named():
    assert told([position()], [ENTRY, stop(), target()]) == [STOP_LEFT]


def test_an_order_placed_after_the_last_fill_is_never_named():
    """Would fail if every working order on a flat instrument were named: a fresh entry stop
    placed after the exit is a new idea. The same order placed before the fill is named."""
    fresh = stop("s2", at="10:05:00")
    assert told([position()], [ENTRY, target(at="10:02:00"), fresh]) == []
    older = stop("s2", at="10:01:59")
    assert len(told([position()], [ENTRY, target(at="10:02:00"), older])) == 1


def test_a_fill_heard_on_the_stream_dates_a_target_that_rested():
    """The book's time for the target is when it was placed (before the stop); the moment the
    service heard it fill is what makes the stop the older order."""
    rested = target(at="10:00:30")
    assert told([position()], [ENTRY, stop(), rested]) == []
    heard = {"t1": ist(2026, 10, 21, 10, 40).timestamp()}
    assert told([position()], [ENTRY, stop(), rested], heard=heard) == [STOP_LEFT]


def test_a_positions_row_one_fill_late_is_corrected_by_the_fills():
    late = position(quantity=65, day_buy=65, day_sell=0)  # the target's fill is not in the row
    judged = judge(KEY, books([late], [ENTRY, stop(), target()]), {}, TODAY)
    assert judged.lagging and judged.answer["held"] == 0
    assert [text for *_x, text in lines(judged, TODAY)] == [STOP_LEFT]


def test_a_missing_positions_row_is_never_read_as_flat():
    """v0.27.0 review 1: 65 carried, 65 bought and sold today, and Upstox's positions answer
    without the row. The fills alone net to nothing; 65 are still held, so no stop is called
    left and no "Position closed" is said, a moment after the fills (when the shared rule,
    ``fills.row_overdue``, still sizes a contract from them) as much as an hour later or with no
    clock. A new position not listed yet is still read, for as long as that rule allows."""
    day = [ENTRY, stop(), target()]
    moment_after, hour_after = (
        ist(2026, 10, 21, 10, 1, 40).timestamp(),
        ist(2026, 10, 21, 11, 1, 40).timestamp(),
    )
    for rows in ([], [position(product="NRML", quantity=0, day_buy=0, day_sell=0)]):
        for now in (moment_after, hour_after, None):
            judged = judge(KEY, books(rows, day), {}, TODAY, now)
            assert not judged.answer["checked"] and lines(judged, TODAY) == []
            assert held_tail(judged, {"e1": 65, "t1": 65}, {"MIS": -65}, TODAY)[0] is None
    fresh = judge(KEY, books([], [ENTRY, stop()]), {}, TODAY, moment_after)
    assert fresh.answer["checked"] and fresh.answer["held"] == 65
    for now in (hour_after, None):
        assert not judge(KEY, books([], [ENTRY, stop()]), {}, TODAY, now).answer["checked"]


def test_closing_orders_for_more_than_is_held():
    rows = [position(quantity=65, day_buy=130, day_sell=65)]
    entry = order("e1", "complete", "BUY", "10:00:00", quantity=130)
    part_exit = order("x1", "complete", "SELL", "10:03:00")
    assert told(rows, [entry, stop(quantity=130), part_exit]) == [
        f"More than you hold: {NAME}: you hold 65, but SELL stops for 130 are working. The extra "
        "65 would open a short position. Cancel or reduce one in Orders."
    ]


def test_shares_held_for_delivery_are_never_sold_short():
    """E61: a delivery stop for more than is held said that the extra would open a short position."""
    shares = {"symbol": "GOLDBEES", "exchange": "NSE", "product": "CNC"}
    bought = order("e1", "complete", "BUY", "10:00:00", quantity=100, **shares)
    left = stop(quantity=100, **shares)

    def said(sold: int) -> list[str]:
        rows = [position(quantity=100 - sold, day_buy=100, day_sell=sold, **shares)]
        sale = target(quantity=sold, **shares)
        judged = judge("NSE:GOLDBEES", books(rows, [bought, left, sale]), {}, TODAY)
        return [text for _said, _ids, text in lines(judged, TODAY)]

    assert said(50) == [
        "More than you hold: GOLDBEES: you hold 50, but SELL stops for 100 are working. The extra "
        "50 can only come from your holdings. Cancel or reduce one in Orders."
    ]
    # With none of today's left it sells from the holdings, which are not read here: no words.
    assert said(100) == []


def test_a_fill_through_zero_says_the_older_stop_adds_to_the_short():
    rows = [position(quantity=-65, day_buy=65, day_sell=130)]
    through = order("x1", "complete", "SELL", "10:03:00", quantity=130)
    assert told(rows, [ENTRY, stop(), through]) == [
        f"Order left working: you are now short 65 {NAME}, and your older SELL stop for 65 "
        "(trigger ₹88.00) is still working. If it triggers it would add to the short you now "
        "hold. Cancel it in Orders."
    ]


def test_two_orders_left_are_one_line():
    limit = target("t2", "open", at="10:01:10", price=140.0)
    exit_ = order("x1", "complete", "SELL", "10:03:00")
    assert told([position()], [ENTRY, stop(), limit, exit_]) == [
        f"Orders left working: {NAME} is closed, but 2 of your orders are still working: SELL "
        "stop for 65 (trigger ₹88.00); SELL limit order for 65 (at ₹140.00). If one fills it "
        "opens a new short position. Cancel them in Orders."
    ]


def test_what_cannot_be_worked_out_says_nothing():
    no_day_figures = {k: v for k, v in position().items() if not k.startswith("day_")}
    judged = judge(KEY, books([no_day_figures], [ENTRY, stop(), target()]), {}, TODAY)
    assert judged.answer["checked"] is False and lines(judged, TODAY) == []
    # The trade book unread: a working order's fill cannot be told.
    unread = HeldBooks([position()], [ENTRY, stop(), target(), target("t9", "open")], None, True)
    assert judge(KEY, unread, {}, TODAY).answer["checked"] is False


def test_a_part_fill_counts_what_the_trade_book_says():
    rows = [position(quantity=40, day_buy=65, day_sell=25)]
    part = target("t1", "cancelled")
    judged = judge(KEY, books(rows, [ENTRY, stop(), part], [trade_row("t1", 25, 132.0)]), {}, TODAY)
    assert judged.answer["held"] == 40 and judged.answer["excess_stop"] == 25


def test_a_delivery_sale_from_holdings_is_left_out():
    cash = {"symbol": "INFY", "exchange": "NSE", "product": "CNC"}
    bought = order(
        "b1", "complete", "BUY", "10:00:00", product="MIS", symbol="INFY", exchange="NSE"
    )
    sold = order("b2", "complete", "SELL", "10:02:00", product="MIS", symbol="INFY", exchange="NSE")
    sale = stop("h1", at="09:30:00", pricetype="LIMIT", price=1500.0, **cash)
    row = position(symbol="INFY", exchange="NSE")
    judged = judge("NSE:INFY", books([row], [bought, sold, sale]), {}, TODAY)
    assert judged.answer["checked"] and lines(judged, TODAY) == []
    intraday = {**sale, "product": "MIS"}  # the same order as an intraday one is a leftover
    judged = judge("NSE:INFY", books([row], [bought, sold, intraday]), {}, TODAY)
    assert len(lines(judged, TODAY)) == 1


def test_a_sale_from_holdings_is_not_a_short_a_resting_buy_limit_is_not_more_than_is_held():
    """v0.23.0 server review M2: INFY, a CNC row of -10 (sold from holdings today) and a BUY
    limit for 50 resting since before. It was told as "you hold 10, but BUY limit orders for 50
    are working"."""
    cash = {"symbol": "INFY", "exchange": "NSE", "product": "CNC"}
    row = position(quantity=-10, day_buy=0, day_sell=10, **cash)
    sale = order("x1", "complete", "SELL", "10:02:00", quantity=10, **cash)
    resting = order("b1", "open", "BUY", "09:20:00", pricetype="LIMIT", price=1500.0,
                    quantity=50, **cash)  # fmt: skip
    judged = judge("NSE:INFY", books([row], [sale, resting]), {}, TODAY)
    assert judged.answer["checked"] and judged.answer["held"] == 0
    assert judged.answer["targets"] == [] and lines(judged, TODAY) == []
    # The same as an intraday short is a position: the BUY limit closes it, 40 too many.
    mis = {"product": "MIS"}
    judged = judge("NSE:INFY", books([row | mis], [sale | mis, resting | mis]), {}, TODAY)
    assert [text for *_x, text in lines(judged, TODAY)] == [
        "More than you are short: INFY: you are short 10, but BUY limit orders for 50 are "
        "working. The extra 40 would open a long position. Cancel or reduce one in Orders."
    ]


def test_a_short_with_too_many_buy_stops_is_said_as_short_never_you_hold():
    """v0.23.0 server review L5."""
    rows = [position(quantity=-65, day_buy=0, day_sell=65)]
    sold = order("e1", "complete", "SELL", "10:00:00")
    cover_stop = order("s1", "open", "BUY", "10:01:00", pricetype="SL", trigger_price=132.0,
                       price=133.0, quantity=130)  # fmt: skip
    assert told(rows, [sold, cover_stop]) == [
        f"More than you are short: {NAME}: you are short 65, but BUY stops for 130 are working. "
        "The extra 65 would open a long position. Cancel or reduce one in Orders."
    ]


def test_a_quantity_that_is_not_a_finite_number_is_not_checked():
    """v0.23.0 server review L2: ``int(float("inf"))`` raised, and the look was lost."""
    for bad in ("inf", "-Infinity", float("inf")):
        odd = judge(KEY, books([position(quantity=bad)], [ENTRY, stop(), target()]), {}, TODAY)
        assert odd.answer["checked"] is False and lines(odd, TODAY) == []
        odd = judge(KEY, books([position()], [ENTRY, stop(quantity=bad), target()]), {}, TODAY)
        assert odd.answer["checked"] is False and lines(odd, TODAY) == []


# ---- what the fills left (N17.1): only from the books, and only when they bear it out --------
CLOSED = f"Position closed: {NAME}."


def tail(positions, orders, known, moved, trades=()):
    """``moved`` a number is that many units moved in MIS, the product of these rows."""
    moved = {"MIS": moved} if isinstance(moved, int) else moved
    return held_tail(judge(KEY, books(positions, orders, trades), {}, TODAY), known, moved, TODAY)


def test_the_target_fills_and_the_line_says_the_position_is_closed():
    """Fails on the old code: there was no held_tail, and a fill never said what it left."""
    told = {"e1": 65, "t1": 65}
    assert tail([position()], [ENTRY, stop(), target()], told, -65) == (CLOSED, False)


def test_a_sell_larger_than_the_long_says_it_turned_short():
    rows = [position(quantity=-65, day_buy=65, day_sell=130)]
    through = order("x1", "complete", "SELL", "10:03:00", quantity=130)
    turned = f"Position turned short: {NAME}, you are now short 65."
    assert tail(rows, [ENTRY, stop(), through], {"e1": 65, "x1": 130}, -130) == (turned, False)


def test_a_fill_the_stream_has_not_told_says_nothing():
    """The books show the entry filled, which this desk was never told nor learned: what was held
    before the target cannot be read off them, so nothing is guessed."""
    assert tail([position()], [ENTRY, stop(), target()], {"t1": 65}, -65) == (None, False)


def test_a_fill_the_books_have_not_taken_waits_for_the_further_look():
    rows = [position(quantity=65, day_buy=65, day_sell=0)]
    working = [ENTRY, stop(), target(status="open")]
    assert tail(rows, working, {"e1": 65, "t1": 65}, -65) == (None, True)


def test_nothing_moved_or_nothing_worked_out_says_nothing():
    told = {"e1": 65, "t1": 65}
    assert tail([position()], [ENTRY, stop(), target()], told, 0) == (None, False)
    assert tail([position()], [ENTRY, stop(), target()], told, None) == (None, False)
    no_day = {k: v for k, v in position().items() if not k.startswith("day_")}
    assert tail([no_day], [ENTRY, stop(), target()], told, -65) == (None, False)


def test_a_delivery_holding_or_a_long_and_a_short_in_two_products_say_nothing():
    """Holdings are not read, so "you now hold 10" of a delivery buy would be a guess; long in MIS
    and short in NRML of one contract is not one position."""
    cash = {"symbol": "INFY", "exchange": "NSE", "product": "CNC"}
    row = position(quantity=10, day_buy=10, day_sell=0, **cash)
    bought = order("b1", "complete", "BUY", "10:00:00", quantity=10, **cash)
    judged = judge("NSE:INFY", books([row], [bought]), {}, TODAY)
    assert held_tail(judged, {"b1": 10}, {"CNC": 10}, TODAY) == (None, False)
    mis = {"product": "MIS"}  # the same as an intraday buy is a position, and said
    judged = judge("NSE:INFY", books([row | mis], [bought | mis]), {}, TODAY)
    said = "New position: INFY, you now hold 10."
    assert held_tail(judged, {"b1": 10}, {"MIS": 10}, TODAY) == (said, False)
    rows = [position(quantity=65, day_buy=65, day_sell=0),
            position(quantity=-65, day_buy=0, day_sell=65, product="NRML")]  # fmt: skip
    sold = order("x1", "complete", "SELL", "10:03:00", product="NRML")
    assert tail(rows, [ENTRY, sold], {"e1": 65, "x1": 65}, -65) == (None, False)


def test_a_long_and_a_short_in_two_products_before_the_fill_say_nothing():
    """v0.24.0 review L3: long 65 MIS and short 65 NRML of one contract, then the MIS long is
    sold. Only the NRML short is left, so the check made after the fill passed, and the line
    said "New position: ..., you are now short 65" of a short held all along. Fails on the old
    code (which also took ``moved`` as one number). The other way round too: the NRML short
    covered, "New position: ..., you now hold 65" of a long held all along."""
    mis_closed = [position(quantity=0, day_buy=65, day_sell=65),
                  position(quantity=-65, day_buy=0, day_sell=65, product="NRML")]  # fmt: skip
    entries = [ENTRY, order("n1", "complete", "SELL", "10:01:00", product="NRML")]
    sold = order("x1", "complete", "SELL", "10:03:00")
    known = {"e1": 65, "n1": 65, "x1": 65}
    assert tail(mis_closed, [*entries, sold], known, {"MIS": -65}) == (None, False)
    nrml_covered = [position(quantity=65, day_buy=65, day_sell=0),
                    position(quantity=0, day_buy=65, day_sell=65, product="NRML")]  # fmt: skip
    covered = order("x2", "complete", "BUY", "10:03:00", product="NRML")
    known = {"e1": 65, "n1": 65, "x2": 65}
    assert tail(nrml_covered, [*entries, covered], known, {"NRML": 65}) == (None, False)


def test_one_product_before_and_after_still_says_what_is_true():
    """The before check reads per product: a long carried in NRML added to in MIS is one long,
    and said; a fill whose product could not be read says nothing."""
    rows = [position(quantity=65, day_buy=65, day_sell=0),
            position(quantity=65, day_buy=0, day_sell=0, product="NRML")]  # fmt: skip
    added = order("a1", "complete", "BUY", "10:03:00")
    larger = f"Position larger: {NAME}, you now hold 130."
    assert tail(rows, [added], {"a1": 65}, {"MIS": 65}) == (larger, False)
    assert tail(rows, [added], {"a1": 65}, None) == (None, False)


def test_the_desk_reads_each_fills_product_from_the_stream(tmp_path):
    """The desk keeps what the fills moved by product, as the stream names it (a derivative's
    carry product reads CNC on Upstox's stream and is NRML), and a fill with no product moves
    what cannot be said."""

    async def scenario():
        desk, _queued = _desk(tmp_path, Reads(FLAT))
        at = FILL[0].at
        desk.note(update("b1", product="CNC"), [Alert("b1", "filled", 65, "Filled: ...", at)])
        desk.note(update("s1", action="SELL"), [Alert("s1", "filled", 65, "Filled: ...", at)])
        assert desk._moved == {KEY: {"NRML": 65, "MIS": -65}}
        desk.note(update("u1", product=""), [Alert("u1", "filled", 65, "Filled: ...", at)])
        assert desk._moved == {KEY: None}
        desk.store.close()

    asyncio.run(scenario())


def test_a_books_time_is_read_as_ist_or_not_at_all():
    at = ist(2026, 10, 21, 10, 42, 5).timestamp()
    for text in ("21-Oct-2026 10:42:05", "2026-10-21 10:42:05", "10:42:05", "10:42:05 21-10-2026"):
        assert moment(text, TODAY) == at
    assert moment("soon", TODAY) is None and moment("", TODAY) is None


# ---- the desk: once, after the fill, never in the data path ---------------------------------


@pytest.fixture
def quick_looks(monkeypatch):
    monkeypatch.setattr(leftover, "SETTLE_S", 0.05)
    monkeypatch.setattr(leftover, "AGAIN_S", 0.15)


class Reads:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    async def __call__(self):
        self.calls += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _desk(tmp_path, read):
    queued: list[Alert] = []
    clock = RunningClock(ist(2026, 10, 21, 10, 40))
    desk = LeftoverDesk(Store(tmp_path / "alerts.db"), read, queued.extend, clock)
    return desk, queued


FILL = [Alert("t1", "filled", 65, "Filled: ...", ist(2026, 10, 21, 10, 40))]
FLAT = books([position()], [ENTRY, stop(), target()])


async def _run(desk, until, timeout=3.0):
    task = asyncio.create_task(desk.run())
    try:
        await wait_until(until, timeout)
        await asyncio.sleep(0.3)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def test_the_desk_tells_once_and_note_reads_nothing(tmp_path, quick_looks):
    async def scenario():
        read = Reads(FLAT)
        desk, queued = _desk(tmp_path, read)
        desk.note(update("t1", action="SELL"), FILL)
        assert read.calls == 0 and queued == []  # the data path only made a note
        await _run(desk, lambda: queued)
        desk.note(update("t1", action="SELL"), FILL)  # the stream replays the fill
        await _run(desk, lambda: read.calls == 2)
        assert [a.line for a in queued] == [STOP_LEFT] and queued[0].kind == "leftover"
        desk.store.close()
        # A restart: another desk on the same file finds the claim.
        again, queued_again = _desk(tmp_path, Reads(FLAT))
        again.note(update("t1", action="SELL"), FILL)
        await _run(again, lambda: again.stats["looks"] == 1)
        assert queued_again == [] and again.stats["told"] == 0
        again.store.close()

    asyncio.run(scenario())


def test_sandbox_fills_and_other_news_start_no_look(tmp_path, quick_looks):
    async def scenario():
        read = Reads(FLAT)
        desk, queued = _desk(tmp_path, read)
        desk.note(update("t1", mode="analyze"), FILL)
        desk.note(update("t1"), [Alert("t1", "rejected", 0, "Rejected: ...", FILL[0].at)])
        desk.note(update("t1"), [Alert("t1", "part", 10, "Part filled: ...", FILL[0].at)])
        assert desk.health()["waiting"] == 0
        desk.note(update("t1"), FILL)  # live, but OpenAlgo answers from the sandbox meanwhile
        desk.read = Reads(HeldBooks([], [], None, live=False))
        await _run(desk, lambda: desk.stats["looks"] == 1)
        assert queued == [] and read.calls == 0
        desk.store.close()

    asyncio.run(scenario())


def test_books_that_cannot_be_read_send_nothing_and_are_counted(tmp_path, quick_looks, caplog):
    async def scenario():
        read = Reads(BookUnavailable("OpenAlgo did not answer"))
        desk, queued = _desk(tmp_path, read)
        desk.note(update("t1"), FILL)
        await _run(desk, lambda: read.calls == 2)  # the look, and the one further look
        assert queued == [] and desk.stats["unread"] == 2 and desk.health()["waiting"] == 0
        desk.store.close()

    with caplog.at_level("INFO", logger="sudarshan.alerts"):
        asyncio.run(scenario())
    # review L6: the count is since the service started, and says so
    assert "Orders left working were not checked (1 times since this service started)" in caplog.text
    assert "times today" not in caplog.text


def test_a_fill_whose_instrument_the_books_do_not_name_is_not_checked(tmp_path, quick_looks, caplog):
    """v0.23.0 server review L7: the stream's symbol fell back to the broker's own, so no book
    row matched; the look answered "checked, nothing" and nothing counted on /health."""

    async def scenario():
        read = Reads(FLAT)
        desk, queued = _desk(tmp_path, read)
        desk.note(update("t1", symbol="NIFTY 25900 CE 21 OCT 26"), FILL)
        await _run(desk, lambda: read.calls == 2)  # the look, and the one further look
        assert queued == [] and desk.health()["not_checked"] == 2
        assert desk.health()["waiting"] == 0
        desk.store.close()

    with caplog.at_level("INFO", logger="sudarshan.alerts"):
        asyncio.run(scenario())
    assert "was not found in the order book under the name the stream gave" in caplog.text


def test_one_further_look_when_the_first_could_not_be_worked_out(tmp_path, quick_looks):
    async def scenario():
        unknown = books([{**position(), "day_buy_quantity": None}], [ENTRY, stop(), target()])
        read = Reads(unknown, FLAT)
        desk, queued = _desk(tmp_path, read)
        desk.note(update("t1"), FILL)
        await _run(desk, lambda: queued)
        assert read.calls == 2 and [a.line for a in queued] == [STOP_LEFT]
        # Still unknown at the further look: nothing is said, and no third look follows.
        read = Reads(unknown)
        desk.read = read
        desk.note(update("t1"), FILL)
        await _run(desk, lambda: read.calls == 2)
        assert read.calls == 2 and len(queued) == 1 and desk.stats["not_checked"] == 3
        desk.store.close()

    asyncio.run(scenario())


def test_the_cap_holds_while_a_look_is_out_and_no_further_look_is_dropped(
    tmp_path, quick_looks, monkeypatch, caplog
):
    """v0.23.0 audit (a), with a cap of 3: three instruments are being looked at and fills on
    three others arrive meanwhile. Before, nothing waited during the look, so the three were
    taken, and the further looks went back on top: six waiting. Now the three being looked at
    keep their places: the newcomers are refused with the warning, the count never passes the
    cap, and each of the three still gets its one further look."""
    monkeypatch.setattr(leftover, "MAX_WAITING", 3)
    # wide enough that the waiting count is read before anything put back is looked at again
    monkeypatch.setattr(leftover, "SETTLE_S", 0.4)
    monkeypatch.setattr(leftover, "AGAIN_S", 0.5)

    def fill(n):
        return update(f"o{n}", symbol=f"NIFTY21OCT26{25000 + 100 * n}CE")

    async def scenario():
        calls, out, back = [], asyncio.Event(), asyncio.Event()

        async def read():  # the first look is held until the newcomers are in
            calls.append(1)
            if len(calls) == 1:
                out.set()
                await back.wait()
            raise BookUnavailable("OpenAlgo did not answer")

        desk, queued = _desk(tmp_path, read)
        for n in range(3):
            desk.note(fill(n), FILL)
        task = asyncio.create_task(desk.run())
        try:
            await asyncio.wait_for(out.wait(), 5)
            for n in range(3, 6):
                desk.note(fill(n), FILL)
            back.set()
            await wait_until(lambda: desk.stats["unread"] == 1)
            waiting = desk.health()["waiting"]
            assert waiting <= 3, f"{waiting} waiting, past the cap of 3"
            await wait_until(lambda: desk.stats["unread"] == 2 and desk.health()["waiting"] == 0)
            await asyncio.sleep(0.3)  # nothing else was taken: no third look
            return len(calls), dict(desk.stats), list(queued)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            desk.store.close()

    with caplog.at_level("WARNING", logger="sudarshan.alerts"):
        reads, stats, queued = asyncio.run(scenario())
    assert reads == 2 and stats["unread"] == 2 and stats["looks"] == 2 and queued == []
    assert "Too many fills at once to check each for orders left working" in caplog.text


def test_the_desk_says_what_the_fills_left_once_after_its_look(tmp_path, quick_looks):
    """N17.1: a part fill and then the rest are told; the look says what they left, before the
    notice about the stop, and a replay of the fill says nothing more. The entry was told before
    a restart: the book after the pause makes it known (learn)."""

    async def scenario():
        read = Reads(FLAT)
        desk, queued = _desk(tmp_path, read)
        desk.learn(update("e1", "complete"))
        at = FILL[0].at
        desk.note(update("t1", "open", action="SELL", filled_quantity=25),
                  [Alert("t1", "part", 25, "Part filled: ...", at)])  # fmt: skip
        assert desk.health()["waiting"] == 0  # a part fill starts no look
        desk.note(update("t1", action="SELL"), FILL)
        assert read.calls == 0 and queued == []
        await _run(desk, lambda: len(queued) == 2)
        assert [a.line for a in queued] == [CLOSED, STOP_LEFT]
        assert [a.kind for a in queued] == ["held", "leftover"] and desk.health()["held"] == 1
        desk.note(update("t1", action="SELL"), FILL)  # the stream replays the fill
        await _run(desk, lambda: read.calls == 2)
        assert len(queued) == 2 and desk.health()["held"] == 1
        desk.store.close()

    asyncio.run(scenario())


def test_a_fill_the_books_lag_is_said_at_the_further_look(tmp_path, quick_looks):
    async def scenario():
        lag = books([position(quantity=65, day_buy=65, day_sell=0)],
                    [ENTRY, stop(), target(status="open")])  # fmt: skip
        read = Reads(lag, FLAT)
        desk, queued = _desk(tmp_path, read)
        desk.learn(update("e1", "complete"))
        desk.note(update("t1", action="SELL"), FILL)
        await _run(desk, lambda: len(queued) == 2)
        assert read.calls == 2 and [a.line for a in queued] == [CLOSED, STOP_LEFT]
        desk.store.close()

    asyncio.run(scenario())


def test_a_sandbox_fill_and_yesterdays_fills_are_not_known(tmp_path, quick_looks):
    async def scenario():
        desk, queued = _desk(tmp_path, Reads(FLAT))
        desk.learn(update("e1", "complete", mode="analyze"))
        desk.note(update("t1", action="SELL", mode="analyze"), FILL)
        assert desk._known_of(KEY) == {} and desk._moved == {}
        desk.learn(update("e1", "complete"))
        desk.clock.start = ist(2026, 10, 22, 9, 20)  # the next day: nothing of yesterday is known
        desk.note(update("t1", action="SELL"), FILL)
        assert desk._known_of(KEY) == {"t1": 65} and desk._moved == {KEY: {"MIS": -65}}
        desk.store.close()

    asyncio.run(scenario())


# ---- review M1: what the books showed after a look becomes the base -------------------------
# BUY 130 LIMIT part-filled 65 (c1, working), then SELL 65 (d1) closes that part, then c1 fills.
C_WORKING = order("c1", "open", "BUY", "10:00:00", quantity=130, pricetype="LIMIT", price=100.0)
C_DONE = order("c1", "complete", "BUY", "10:00:00", quantity=130, pricetype="LIMIT", price=100.0)
D_DONE = order("d1", "complete", "SELL", "10:20:00")


def trade(order_id, quantity=65, action="BUY") -> dict:
    return trade_row(order_id, quantity, 100.0) | {"action": action}


AFTER_D = books([position(quantity=0, day_buy=65, day_sell=65)], [C_WORKING, D_DONE],
                [trade("c1"), trade("d1", action="SELL")])  # fmt: skip
AFTER_C = books([position(quantity=65, day_buy=130, day_sell=65)], [C_DONE, D_DONE],
                [trade("c1"), trade("c1"), trade("d1", action="SELL")])  # fmt: skip
NEW_65 = f"New position: {NAME}, you now hold 65."
C_FILLED = [Alert("c1", "filled", 130, "Filled: ...", ist(2026, 10, 21, 10, 40))]
D_FILLED = [Alert("d1", "filled", 65, "Filled: ...", ist(2026, 10, 21, 10, 40))]


def test_a_part_fill_the_desk_never_knew_is_not_counted_again_with_the_next_fill(
    tmp_path, quick_looks
):
    """Fails on the old code ("Position turned long: ..., you now hold 65"): after a restart the
    re-sync's trade book could not be read, so c1's part fill of 65 was never known; d1's look
    saw it in the books and said nothing, and c1's completion then counted all 130 as new. The
    look's books are the base now, so c1 moves 65: held 0 before, 65 after."""

    async def scenario():
        read = Reads(AFTER_D, AFTER_C)
        desk, queued = _desk(tmp_path, read)
        desk.learn(update("c1", "open", quantity=130, pricetype="LIMIT"))  # no fill known
        desk.note(update("d1", action="SELL"), D_FILLED)
        await _run(desk, lambda: read.calls == 1)
        assert queued == []  # its books show a fill it was never told: nothing is said
        desk.note(update("c1", quantity=130, filled_quantity=130), C_FILLED)
        await _run(desk, lambda: read.calls == 2)
        assert [alert.line for alert in queued] == [NEW_65]
        desk.store.close()

    asyncio.run(scenario())


def test_fills_told_out_of_order_say_nothing_wrong(tmp_path, quick_looks):
    """Fails on the old code ("Position smaller: ..., you now hold 65"): short 65 (e1), then BUY
    130 (x1) turned it long 65, but the stream told x1 first. x1's look saw e1 in the books and
    said nothing; e1, told after, then counted as the latest move. The books were the base."""
    rows = [position(quantity=65, day_buy=130, day_sell=65)]
    short = order("e1", "complete", "SELL", "10:00:00")
    through = order("x1", "complete", "BUY", "10:05:00", quantity=130)
    both = books(rows, [short, through], [trade("e1", action="SELL"), trade("x1", 130)])

    async def scenario():
        read = Reads(both)
        desk, queued = _desk(tmp_path, read)
        at = FILL[0].at
        x1 = update("x1", quantity=130, filled_quantity=130)
        desk.note(x1, [Alert("x1", "filled", 130, "Filled: ...", at)])
        await _run(desk, lambda: read.calls == 1)
        desk.note(update("e1", action="SELL"), [Alert("e1", "filled", 65, "Filled: ...", at)])
        await _run(desk, lambda: read.calls == 2)
        assert queued == []
        desk.store.close()

    asyncio.run(scenario())


def test_a_working_order_whose_fill_the_resync_could_not_read_is_in_doubt(tmp_path, quick_looks):
    """With no look between, c1's completion after the restart would count all 130 from nothing:
    "New position ..., you now hold 130" of a position held since before the restart. Its fill
    was not read, so nothing is said until a look has read it; then the next fill is said."""
    after = books([position(quantity=130, day_buy=130, day_sell=0)], [C_DONE],
                  [trade("c1"), trade("c1")])  # fmt: skip
    sold = books([position(quantity=65, day_buy=130, day_sell=65)], [C_DONE, D_DONE],
                 [trade("c1"), trade("c1"), trade("d1", action="SELL")])  # fmt: skip

    async def scenario():
        read = Reads(after, sold)
        desk, queued = _desk(tmp_path, read)
        working = update("c1", "open", quantity=130, pricetype="LIMIT")
        desk.learn(working | {"orderid": "w9"}, fills_read=False)
        desk.learn(working | {"orderid": "w9"})  # a later re-sync read its trade book
        assert desk._doubt == {}
        desk.learn(working, fills_read=False)
        assert desk._doubt == {"c1": KEY}
        desk.note(update("c1", quantity=130, filled_quantity=130), C_FILLED)
        await _run(desk, lambda: read.calls == 1)
        assert queued == [] and desk._doubt == {}
        desk.note(update("d1", action="SELL"), D_FILLED)
        await _run(desk, lambda: read.calls == 2)
        assert [alert.line for alert in queued] == [f"Position smaller: {NAME}, you now hold 65."]
        desk.store.close()

    asyncio.run(scenario())


# ---- review M1's left part: past the day's 2,000 fills, bounded and never a wrong line ---------
A_PART = [Alert("a1", "part", 65, "Part filled: ...", ist(2026, 10, 21, 10, 40))]
A_DONE = [Alert("a1", "filled", 130, "Filled: ...", ist(2026, 10, 21, 10, 40))]
A_BOOKS = books([position(quantity=130, day_buy=130, day_sell=0)],
                [order("a1", "complete", "BUY", "10:00:00", quantity=130)],
                [trade("a1"), trade("a1")])  # fmt: skip


def _other(order_id: str, strike: int) -> dict:
    return update(order_id, symbol=f"NIFTY21OCT26{strike}CE")


def test_past_the_days_cap_no_position_line_is_said_and_nothing_more_is_kept(
    tmp_path, quick_looks, monkeypatch, caplog
):
    """With a cap of 2 fills known a day: a1 part-fills 65 of 130 (known), b1 and c1 fill on two
    other contracts, so c1 passes the cap; a1 then fills the rest. The old code forgot a1 to make
    room for c1, counted its 130 as all new and said "Position turned long: ..., you now hold
    130" of a position that was 65 long before (truth: larger). Now, past the cap, nothing is
    said for the rest of the day, nothing more is kept, the log says so once and /health shows
    it; the next day the lines come back."""
    monkeypatch.setattr(leftover, "MAX_HEARD", 2)

    async def scenario():
        read = Reads(A_BOOKS)
        desk, queued = _desk(tmp_path, read)
        desk.note(update("a1", "open", quantity=130, filled_quantity=65), A_PART)
        desk.note(_other("b1", 26000), FILL)
        desk.note(_other("c1", 26100), FILL)
        desk.note(update("a1", quantity=130, filled_quantity=130), A_DONE)
        await _run(desk, lambda: desk.stats["looks"] >= 1)  # one look reads all three
        said = [alert.line for alert in queued if alert.kind == "held"]
        state = (said, len(desk._known), dict(desk._moved), desk.health()["lines_off_today"])
        desk.note(_other("d1", 26200), FILL)  # still today: nothing kept
        kept_after = len(desk._known)
        desk.clock.start = ist(2026, 10, 22, 9, 20)  # the next day
        assert desk.health()["lines_off_today"] is False
        desk.read = Reads(books([position(quantity=65, day_buy=65, day_sell=0)], [ENTRY],
                                [trade_row("e1")]))  # fmt: skip
        desk.note(update("e1"), [Alert("e1", "filled", 65, "Filled: ...", FILL[0].at)])
        await _run(desk, lambda: any(a.kind == "held" for a in queued[len(said):]))
        desk.store.close()
        return state, kept_after, [alert.line for alert in queued if alert.kind == "held"]

    with caplog.at_level("WARNING", logger="sudarshan.alerts"):
        (said, known, moved, off), kept_after, lines = asyncio.run(scenario())
    assert said == [] and known == 0 and moved == {} and off is True
    assert kept_after == 0
    assert lines == [NEW_65]  # the next day says what is true again
    warned = [r.getMessage() for r in caplog.records if "orders filled today" in r.getMessage()]
    assert warned == [leftover.LINES_OFF % 2]


def test_past_the_cap_of_orders_in_doubt_no_line_is_said(tmp_path, monkeypatch, caplog):
    """A working order the re-sync could not read is in doubt; forgetting one to make room let
    its fill be counted whole (review M1's "New position ... 130" of a position held before). The
    log says which cap was passed (v0.25.0 review L5: it said "orders filled today" of orders in
    doubt; fails there)."""
    monkeypatch.setattr(leftover, "MAX_HEARD", 1)

    async def scenario():
        desk, _queued = _desk(tmp_path, Reads(FLAT))
        desk.learn(update("w1", "open", quantity=130), fills_read=False)
        desk.learn(update("w2", "open", quantity=130), fills_read=False)
        doubts = dict(desk._doubt)
        desk.note(update("w1", quantity=130, filled_quantity=130), C_FILLED)
        desk.store.close()
        return doubts, dict(desk._moved), desk.health()["lines_off_today"]

    with caplog.at_level("WARNING", logger="sudarshan.alerts"):
        doubts, moved, off = asyncio.run(scenario())
    assert doubts == {} and moved == {} and off is True
    warned = [r.getMessage() for r in caplog.records if r.getMessage().startswith("More than")]
    assert warned == [leftover.LINES_OFF_DOUBT % "1"]
    assert "could not be read after a pause" in warned[0] and "filled today" not in warned[0]


def test_the_cap_is_written_as_the_owner_reads_a_number():
    assert leftover.LINES_OFF % messages.quantity(2000) == (
        "More than 2,000 orders filled today: the line saying what a fill left of its position is "
        "off until tomorrow, as this service can no longer count them all. Open Positions in the "
        "app to see what is held."
    )  # fmt: skip
    assert [messages.count(n, "line was", "lines were") for n in (1, 3, 2000)] == [
        "1 line was", "3 lines were", "2,000 lines were",
    ]  # fmt: skip


def test_the_position_lane_says_when_it_drops_lines_past_its_cap(caplog, monkeypatch):
    """The lane keeps one line per contract, at most MAX_PENDING: past it the oldest is not
    sent, counted and logged (before, only counted)."""
    monkeypatch.setattr(outbox, "MAX_PENDING", 2)
    lane = outbox.PositionLane(lambda _text: None, outbox.Pacer())
    at = ist(2026, 10, 21, 10, 40)
    with caplog.at_level("WARNING", logger="sudarshan.alerts"):
        lane.add([Alert(f"held:k{n}", "held", 0, f"line {n}", at) for n in range(5)])
    assert len(lane) == 2 and lane.stats["dropped"] == 3
    assert "3 lines saying what fills left of their positions are not sent" in caplog.text


def test_a_notice_waits_behind_every_order_alert():
    async def scenario():
        sent: list[str] = []

        async def send(text):
            sent.append(text)
            return outbox.SENT

        box = outbox.Outbox(send, lambda: ist(2026, 10, 21, 10, 40))
        at = ist(2026, 10, 21, 10, 40)
        box.add([Alert("leftover:abc", "leftover", 0, STOP_LEFT, at)])
        box.add([Alert("o1", "filled", 65, "Filled: BUY 65", at)])
        batch, _dropped = box._take()
        assert [alert.kind for alert in batch] == ["filled", "leftover"]

    asyncio.run(scenario())


# ---- the whole service against fakes --------------------------------------------------------


def _lines(openalgo: FakeOpenAlgo) -> list[str]:
    return [line for message in openalgo.messages for line in message.split("\n")[1:-1]]


def test_the_fill_goes_first_then_the_notice_once(settings_for, fast, quick_looks, monkeypatch):
    from sudarshan.alerts import service

    monkeypatch.setattr(service, "RESYNC_RETRY_S", (0.05, 0.05))

    async def scenario():
        async with FakeProxy() as proxy, FakeOpenAlgo() as openalgo:
            clock = RunningClock(ist(2026, 10, 21, 10, 40))
            settings = settings_for(proxy, openalgo)
            svc = AlertService(settings, owner_reader=lambda: Owner(OWNER, API_KEY), clock=clock)
            task = asyncio.create_task(svc.run())
            await wait_until(lambda: proxy.subscribed and openalgo.book_reads() == 1)
            # The entry fills and a stop is placed: a look, no notice, and what the fill left
            # (N17.1) in a message after the fill's own.
            openalgo.positions = [position(quantity=65, day_buy=65, day_sell=0)]
            openalgo.orders = [ENTRY, stop()]
            openalgo.trades = [trade_row("e1")]
            await proxy.push(update("e1", "complete"))
            await wait_until(lambda: len(openalgo.bodies) == 2)
            # The target fills; the positions row is one fill late.
            openalgo.orders = [ENTRY, stop(), target()]
            openalgo.trades = [trade_row("e1"), trade_row("t1", 65, 132.0)]
            before = len(openalgo.paths)
            fill = {"action": "SELL", "pricetype": "LIMIT", "average_price": 132.0}
            await proxy.push(update("t1", "complete", **fill))
            await wait_until(lambda: len(openalgo.bodies) == 4)
            assert _lines(openalgo) == [
                f"Filled: BUY 65 {NAME} at ₹123.45 (MIS, NFO)",
                f"New position: {NAME}, you now hold 65.",
                f"Filled: SELL 65 {NAME} at ₹132.00 (MIS, NFO)",
                CLOSED,
                STOP_LEFT,
            ]
            reads = [p for p in openalgo.paths[before:] if p.endswith("book")]
            assert reads[:3] == [  # positions first, then orders, then trades
                "/api/v1/positionbook", "/api/v1/orderbook", "/api/v1/tradebook",
            ]  # fmt: skip
            # A reconnect replays the book; the fill and the notice are not told again.
            await proxy.drop_all()
            await wait_until(lambda: proxy.connections == 2 and openalgo.book_reads() >= 3)
            await asyncio.sleep(0.5)
            assert len(openalgo.bodies) == 4
            assert svc.leftovers.health()["told"] == 1 and svc.leftovers.health()["held"] == 2
            assert svc.stats["alerts"] == 2  # what a fill left is not an order alert
            svc.stop("test")
            await asyncio.wait_for(task, 10)
            assert openalgo.open_connections == 0

    asyncio.run(scenario())


def test_the_fill_line_is_never_held_back(settings_for, fast, quick_looks, monkeypatch):
    """N17.1: the fill's line goes at once in a message of its own; what it left follows once
    the positions were read, and with positions that cannot be read nothing follows it."""
    monkeypatch.setattr(leftover, "SETTLE_S", 1.0)  # well past the burst pause, even when busy

    async def scenario():
        async with FakeProxy() as proxy, FakeOpenAlgo() as openalgo:
            clock = RunningClock(ist(2026, 10, 21, 10, 40))
            settings = settings_for(proxy, openalgo)
            svc = AlertService(settings, owner_reader=lambda: Owner(OWNER, API_KEY), clock=clock)
            task = asyncio.create_task(svc.run())
            await wait_until(lambda: proxy.subscribed and openalgo.book_reads() == 1)
            openalgo.positions = [position(quantity=65, day_buy=65, day_sell=0)]
            openalgo.orders, openalgo.trades = [ENTRY], [trade_row("e1")]
            await proxy.push(update("e1", "complete"))
            await wait_until(lambda: len(openalgo.bodies) == 2)
            notify = [i for i, path in enumerate(openalgo.paths) if path.endswith("/notify")]
            look = openalgo.paths.index("/api/v1/positionbook")
            assert notify[0] < look < notify[1]
            assert [body.split("\n")[1:-1] for body in openalgo.messages] == [
                [f"Filled: BUY 65 {NAME} at ₹123.45 (MIS, NFO)"],
                [f"New position: {NAME}, you now hold 65."],
            ]
            openalgo.positions_status = 500  # the positions cannot be read: nothing is guessed
            await proxy.push(update("x1", "complete", action="SELL"))
            await wait_until(lambda: openalgo.paths.count("/api/v1/positionbook") == 3)
            await asyncio.sleep(0.3)
            assert _lines(openalgo)[2:] == [f"Filled: SELL 65 {NAME} at ₹123.45 (MIS, NFO)"]
            svc.stop("test")
            await asyncio.wait_for(task, 10)

    asyncio.run(scenario())


STRIKES = ((OPTION, "25900"), ("NIFTY21OCT2626000CE", "26000"), ("NIFTY21OCT2626100CE", "26100"))


def test_a_position_line_never_spends_the_order_lane_s_minute(
    settings_for, fast, quick_looks, monkeypatch
):
    """Review M2, through the whole service, on a shrunk budget: 4 messages in 6 s for the whole
    process, all of them the order lane's. Three fills on three contracts, each followed by what
    it left. In the order lane the Position lines spent that budget: the order lane started five
    or six messages and the third fill's own line waited for the next "minute", about 5 s (the
    old code). In their own lane the order lane starts one message per fill, each fill's line
    goes at once, and the three Position lines follow in the slot the other lanes share. The
    count of starts decides; the waits are bounded loosely, so a busy machine cannot fail it.

    The lane counts a message sent when OpenAlgo's answer comes, not when OpenAlgo has the
    message. Reading the count as soon as the fake showed the third line failed on a busy runner
    (CI run 49198858070: the lane's second message was with the fake, its answer not yet read, so
    the count was 1). The answer to the last Position message is therefore held here until the
    test has seen its line, which is that moment every time, and the count is read after it."""
    from sudarshan.alerts import service

    monkeypatch.setattr(service, "RESYNC_RETRY_S", (0.05, 0.05))
    monkeypatch.setattr(outbox, "PER_MINUTE", 4)
    monkeypatch.setattr(outbox, "MARKET_PER_MINUTE", 0)
    monkeypatch.setattr(outbox, "MINUTE_S", 6.0)

    async def scenario():
        async with FakeProxy() as proxy, FakeOpenAlgo() as openalgo:
            svc = AlertService(settings_for(proxy, openalgo),
                               owner_reader=lambda: Owner(OWNER, API_KEY),
                               clock=RunningClock(ist(2026, 10, 21, 10, 40)))  # fmt: skip
            task = asyncio.create_task(svc.run())
            await wait_until(lambda: proxy.subscribed and openalgo.book_reads() >= 1)
            await asyncio.sleep(0.3)
            pacer, starts = svc.outbox.pacer, []
            took = pacer.took
            pacer.took = lambda lane, slots=1: (starts.append(lane), took(lane, slots))[1]
            waits = []
            answered = asyncio.Event()

            async def hold(path, payload):
                """The answer to the last Position message waits for the test: OpenAlgo has the
                message, the lane does not have its answer yet."""
                if f"{STRIKES[-1][1]} CE, you now hold" in str(payload.get("message")):
                    await answered.wait()

            openalgo.before_answer = hold
            for n, (symbol, strike) in enumerate(STRIKES):
                openalgo.positions = [*openalgo.positions,
                                      position(65, 65, 0, symbol=symbol)]  # fmt: skip
                openalgo.orders = [*openalgo.orders,
                                   order(f"e{n}", "complete", "BUY", f"10:0{n}:00", symbol=symbol)]
                openalgo.trades = [*openalgo.trades, trade_row(f"e{n}") | {"symbol": symbol}]
                sent, pushed = len(openalgo.messages), time.monotonic()
                await proxy.push(update(f"e{n}", "complete", symbol=symbol))
                own = f"Filled: BUY 65 NIFTY 21 OCT {strike} CE"
                await wait_until(lambda s=sent, o=own: any(o in m for m in openalgo.messages[s:]),
                                 10.0)  # fmt: skip
                waits.append(round(time.monotonic() - pushed, 2))
                await asyncio.sleep(0.5)  # its Position line is made meanwhile
            held = [f"New position: NIFTY 21 OCT {strike} CE, you now hold 65."
                    for _symbol, strike in STRIKES]  # fmt: skip
            try:
                await wait_until(lambda: sum(line.startswith("New position")
                                             for line in _lines(openalgo)) == 3, 15.0)  # fmt: skip
                # OpenAlgo has every line, and the lane has not counted the last message: it
                # counts a message when its answer comes, which is later (the next line).
                assert svc.positions.stats["lines"] < 3, svc.positions.stats
            finally:
                answered.set()
            await wait_until(lambda: svc.positions.stats["lines"] == 3)
            said = (starts, waits, _lines(openalgo))
            assert starts.count(outbox.ORDERS) == 3, said  # one message per fill, nothing else
            assert starts.count(outbox.POSITIONS) >= 1, said
            # Every fill's Position line reached OpenAlgo once, in the order of the fills.
            assert [line for line in said[2] if line.startswith("New position")] == held, said
            assert svc.positions.stats == {"messages": starts.count(outbox.POSITIONS), "lines": 3,
                                           "dropped": 0, "failed": 0}, said  # fmt: skip
            assert max(waits) < 3.0, said
            svc.stop("test")
            await asyncio.wait_for(task, 10)

    asyncio.run(scenario())


def test_a_position_line_waiting_at_a_stop_goes_or_is_said(
    settings_for, fast, monkeypatch, caplog
):
    """v0.24.0 left open: a line saying what a fill left, still waiting for its slot when the
    service stops, was lost with the lane's task and nothing said so. Now it gets the order lane's
    grace at a stop (``PositionLane.flush``): it goes when its slot comes within it, and what is
    still left is said in the log. The first stop holds a line behind the 1 s gap an order alert
    has just taken: the old code cancelled the lane at once (the line lost, nothing logged). The
    second holds one behind the lane's minute (one message a minute here), longer than the grace:
    it is left, and said."""
    from sudarshan.alerts import service

    monkeypatch.setattr(service, "RESYNC_RETRY_S", (0.05, 0.05))
    monkeypatch.setattr(service, "STOP_FLUSH_S", 3.0)
    monkeypatch.setattr(outbox, "MIN_GAP_S", 1.0)
    at = ist(2026, 10, 21, 10, 40)

    def held(name: str, line: str) -> list[Alert]:
        return [Alert(f"held:{name}", "held", 0, line, at)]

    async def started(openalgo, proxy, run: int) -> tuple[AlertService, asyncio.Task]:
        svc = AlertService(settings_for(proxy, openalgo), owner_reader=lambda: Owner(OWNER, API_KEY),
                           clock=RunningClock(at))  # fmt: skip
        task = asyncio.create_task(svc.run())
        await wait_until(lambda: proxy.connections == run and proxy.subscribed)
        await wait_until(lambda: openalgo.book_reads() >= run)
        await asyncio.sleep(0.2)
        return svc, task

    async def scenario():
        async with FakeProxy() as proxy, FakeOpenAlgo() as openalgo:
            svc, task = await started(openalgo, proxy, 1)
            before = len(openalgo.messages)
            await proxy.push(update("r1", "rejected", rejection_reason="no margin"))
            await wait_until(lambda: len(openalgo.messages) > before)  # it took the gap
            svc.positions.add(held("a", CLOSED))
            svc.stop("test")
            await asyncio.wait_for(task, 15)
            first = ([line for line in _lines(openalgo) if line == CLOSED], svc.positions.health())
            monkeypatch.setattr(outbox, "MIN_GAP_S", 0.05)
            monkeypatch.setattr(outbox, "POSITIONS_PER_MINUTE", 1)
            monkeypatch.setattr(service, "STOP_FLUSH_S", 1.0)
            svc, task = await started(openalgo, proxy, 2)
            svc.positions.add(held("b", NEW_65))  # takes the lane's one message of the minute
            await wait_until(lambda: NEW_65 in _lines(openalgo))
            svc.positions.add(held("c", "Position closed: C."))
            svc.stop("test")
            await asyncio.wait_for(task, 15)
            said = [line for line in _lines(openalgo) if line.startswith(("Position", "New"))]
            return first, said, svc.positions.health()

    with caplog.at_level("WARNING", logger="sudarshan.alerts"):
        first, said, left = asyncio.run(scenario())
    assert first[0] == [CLOSED] and first[1]["lines"] == 1 and first[1]["waiting"] == 0
    assert said == [CLOSED, NEW_65]
    assert left["waiting"] == 1 and left["lines"] == 1
    # v0.25.0 review L5: one line is "1 line", never "1 lines"
    assert "1 line saying what a fill left of its position was not sent before stopping" in (
        caplog.text
    )


@pytest.mark.parametrize(
    ("working", "said"),
    [([], [CLOSED]), ([stop()], [CLOSED, STOP_LEFT])],
    ids=["position-lane", "with-a-notice"],
)
def test_a_look_still_reading_the_books_at_a_stop_has_the_grace(
    settings_for, fast, quick_looks, monkeypatch, working, said
):
    """v0.25.0 review L2. The target fills just before a stop; the look at the books it starts is
    still reading them when the stop comes, and its lines come during the grace: the Position line
    in its own lane, or with an "Order left working" notice in the order lane. Both lanes' flushes
    now wait for the look, within the grace, and the desk is stopped after them. The old stop
    flushed two lanes that were empty at that moment, returned at once and then cancelled the
    desk: the look's lines were never sent and nothing said so (fails there: no line after the
    fill's own)."""
    from sudarshan.alerts import service

    monkeypatch.setattr(service, "RESYNC_RETRY_S", (0.05, 0.05))
    monkeypatch.setattr(service, "STOP_FLUSH_S", 3.0)

    async def scenario():
        async with FakeProxy() as proxy, FakeOpenAlgo() as openalgo:
            svc = AlertService(settings_for(proxy, openalgo), owner_reader=lambda: Owner(OWNER, API_KEY),
                               clock=RunningClock(ist(2026, 10, 21, 10, 40)))  # fmt: skip
            task = asyncio.create_task(svc.run())
            await wait_until(lambda: proxy.subscribed and openalgo.book_reads() == 1)
            openalgo.positions = [position(quantity=65, day_buy=65, day_sell=0)]
            openalgo.orders, openalgo.trades = [ENTRY, *working], [trade_row("e1")]
            await proxy.push(update("e1", "complete"))
            await wait_until(lambda: len(openalgo.bodies) == 2)  # the fill, then what it left
            openalgo.positions = [position()]
            openalgo.orders = [ENTRY, *working, target()]
            openalgo.trades = [trade_row("e1"), trade_row("t1", 65, 132.0)]
            gate, reading, read = asyncio.Event(), [], svc.leftovers.read

            async def held():  # the books answer late: still reading when the stop comes
                reading.append(1)
                await gate.wait()
                return await read()

            svc.leftovers.read = held
            await proxy.push(update("t1", "complete", action="SELL", pricetype="LIMIT",
                                    average_price=132.0))  # fmt: skip
            await wait_until(lambda: reading and len(openalgo.bodies) == 3)
            svc.stop("test")
            await asyncio.sleep(0.3)
            gate.set()  # inside the grace
            await asyncio.wait_for(task, 15)
            return _lines(openalgo)

    lines_sent = asyncio.run(scenario())
    assert lines_sent[2:] == [f"Filled: SELL 65 {NAME} at ₹132.00 (MIS, NFO)", *said]


def test_a_line_queued_while_the_order_alerts_flush_goes_after_them(
    settings_for, fast, monkeypatch, caplog
):
    """The review's own case (L2): at a stop a Position line reaches its lane while an order
    alert still waits behind the gap. The lane's flush goes on while the order alerts flush, so
    the line gets its turn after them. The old flush had returned at once with nothing waiting:
    the line was neither sent nor counted in "... were not sent before stopping" (fails there)."""
    from sudarshan.alerts import service

    monkeypatch.setattr(service, "RESYNC_RETRY_S", (0.05, 0.05))
    monkeypatch.setattr(service, "STOP_FLUSH_S", 5.0)
    monkeypatch.setattr(outbox, "MIN_GAP_S", 1.0)
    at = ist(2026, 10, 21, 10, 40)

    async def scenario():
        async with FakeProxy() as proxy, FakeOpenAlgo() as openalgo:
            svc = AlertService(settings_for(proxy, openalgo), owner_reader=lambda: Owner(OWNER, API_KEY),
                               clock=RunningClock(at))  # fmt: skip
            task = asyncio.create_task(svc.run())
            await wait_until(lambda: proxy.connections == 1 and proxy.subscribed)
            await wait_until(lambda: openalgo.book_reads() >= 1)
            await asyncio.sleep(0.2)
            before = len(openalgo.messages)
            await proxy.push(update("r1", "rejected", rejection_reason="no margin"))
            await wait_until(lambda: len(openalgo.messages) > before)  # r1 took the gap
            await proxy.push(update("r2", "rejected", rejection_reason="no margin"))
            await wait_until(lambda: len(svc.outbox) > 0)  # r2 waits behind the 1 s gap
            svc.stop("test")
            await asyncio.sleep(0.3)  # the grace has begun
            svc._queue([Alert("held:NFO:X", "held", 0, CLOSED, at)])  # as a look queues it
            await asyncio.wait_for(task, 15)
            return [line for line in _lines(openalgo) if line == CLOSED], svc.positions.health()

    with caplog.at_level("WARNING", logger="sudarshan.alerts"):
        sent, lane = asyncio.run(scenario())
    assert sent == [CLOSED] and lane["lines"] == 1 and lane["waiting"] == 0
    assert "not sent before stopping" not in caplog.text


def test_after_a_restart_the_book_makes_the_days_fills_known(
    settings_for, fast, quick_looks, monkeypatch
):
    """N17.1: the entry was told before a restart. The new run's re-sync reads the book (the
    entry is claimed, so it is not told again) and the target's line can then say what it left.
    The second re-sync is held back 0.6 s after its read, as a busy machine did: a fixed sleep
    before the target's fill lost that race (the fill came before the book was known, so its
    line rightly said nothing), so the test waits for the book to be known."""
    from sudarshan.alerts import service

    real, held = service.read_books, {"s": 0.0}

    async def read_books(*args):
        books = await real(*args)
        await asyncio.sleep(held["s"])
        return books

    monkeypatch.setattr(service, "read_books", read_books)

    async def scenario():
        async with FakeProxy() as proxy, FakeOpenAlgo() as openalgo:
            settings = settings_for(proxy, openalgo)
            openalgo.positions = [position(quantity=65, day_buy=65, day_sell=0)]
            openalgo.orders, openalgo.trades = [ENTRY, stop()], [trade_row("e1")]
            for run in (1, 2):
                clock = RunningClock(ist(2026, 10, 21, 10, 40))
                svc = AlertService(settings, owner_reader=lambda: Owner(OWNER, API_KEY),
                                   clock=clock)  # fmt: skip
                # Its own re-sync's read: the first run's look read the order book too, so a
                # count of reads equal to the run's number was met before this run read at all,
                # or never, when the second run's read came first (seen once in six runs).
                before = openalgo.book_reads()
                task = asyncio.create_task(svc.run())
                await wait_until(lambda run=run: proxy.connections == run and proxy.subscribed)
                await wait_until(lambda before=before: openalgo.book_reads() > before)
                if run == 1:  # told once, found by the first run's re-sync, with what it left
                    await wait_until(lambda: len(_lines(openalgo)) == 2)
                    svc.stop("restart")
                    await asyncio.wait_for(task, 10)
                    held["s"] = 0.6
            await wait_until(lambda: svc.leftovers._known_of(KEY) == {"e1": 65})
            await asyncio.sleep(0.3)
            assert _lines(openalgo)[1:] == [f"New position: {NAME}, you now hold 65."]
            openalgo.orders = [ENTRY, stop(), target()]
            openalgo.trades = [trade_row("e1"), trade_row("t1", 65, 132.0)]
            await proxy.push(update("t1", "complete", action="SELL", average_price=132.0))
            await wait_until(lambda: len(_lines(openalgo)) == 5)
            assert _lines(openalgo)[2:] == [
                f"Filled: SELL 65 {NAME} at ₹132.00 (MIS, NFO)", CLOSED, STOP_LEFT,
            ]  # fmt: skip
            svc.stop("test")
            await asyncio.wait_for(task, 10)

    asyncio.run(scenario())


class TradeBookFailsFirst(FakeOpenAlgo):
    """The trade book answers 500 to its first read (the re-sync's); the order book is fine."""

    def __init__(self):
        super().__init__()
        self.fail = 1

    def _answer(self, path, payload):
        if path == "/api/v1/tradebook" and self.fail > 0:
            self.fail -= 1
            return 500, {"status": "error", "message": "broker error"}
        return super()._answer(path, payload)


@pytest.mark.parametrize("sold_between", [True, False], ids=["sold-between", "no-look-between"])
def test_a_restart_whose_trade_book_failed_never_invents_a_position(
    settings_for, fast, quick_looks, monkeypatch, sold_between
):
    """Review M1, through the whole service. Before the restart c1 (BUY 130) part-filled 65; the
    re-sync's trade book read fails, so that part fill is not known. sold-between: d1 (SELL 65)
    fills, its look says nothing (the books show a fill never told), then c1 completes: the old
    code said "Position turned long: ..., you now hold 65" of a position that was never short;
    the truth is a new position of 65. no-look-between: c1 completes first, and the old code said
    "New position: ..., you now hold 130" of a position held since before the restart; its part
    fill was not read, so nothing is said."""
    from sudarshan.alerts import service

    monkeypatch.setattr(service, "RESYNC_RETRY_S", (0.05, 0.05))
    real, learned = AlertService._learn, []

    def learn(self, message, *args):
        learned.append(message.get("orderid"))
        return real(self, message, *args)

    monkeypatch.setattr(AlertService, "_learn", learn)
    done = books([position(quantity=130, day_buy=130, day_sell=0)], [C_DONE],
                 [trade("c1"), trade("c1")])  # fmt: skip
    expected = [f"Filled: BUY 130 {NAME} at ₹123.45 (MIS, NFO)"]

    async def scenario():
        async with FakeProxy() as proxy, TradeBookFailsFirst() as openalgo:
            openalgo.positions = [position(quantity=65, day_buy=65, day_sell=0)]
            openalgo.orders, openalgo.trades = [C_WORKING], [trade("c1")]
            clock = RunningClock(ist(2026, 10, 21, 10, 40))
            svc = AlertService(settings_for(proxy, openalgo),
                               owner_reader=lambda: Owner(OWNER, API_KEY), clock=clock)  # fmt: skip
            task = asyncio.create_task(svc.run())
            await wait_until(lambda: proxy.subscribed and openalgo.fail == 0)
            await wait_until(lambda: "c1" in learned)  # the re-sync's book, its fills unread
            if sold_between:
                openalgo.positions, openalgo.orders = AFTER_D.positions, AFTER_D.orders
                openalgo.trades = AFTER_D.trades
                await proxy.push(update("d1", action="SELL"))
                await wait_until(lambda: len(_lines(openalgo)) == 1)
                await wait_until(lambda: svc.leftovers.stats["looks"] == 1)
                await asyncio.sleep(0.3)
                expected[:0] = [f"Filled: SELL 65 {NAME} at ₹123.45 (MIS, NFO)"]
                expected.append(NEW_65)
            after = AFTER_C if sold_between else done
            openalgo.positions, openalgo.orders = after.positions, after.orders
            openalgo.trades = after.trades
            looks = svc.leftovers.stats["looks"]
            await proxy.push(update("c1", quantity=130, filled_quantity=130, pricetype="LIMIT"))
            await wait_until(lambda: svc.leftovers.stats["looks"] > looks)
            await wait_until(lambda: len(_lines(openalgo)) >= len(expected))
            await asyncio.sleep(0.3)
            assert _lines(openalgo) == expected
            svc.stop("test")
            await asyncio.wait_for(task, 10)

    asyncio.run(scenario())


def test_analyze_mode_is_never_told_on_telegram(settings_for, fast, quick_looks):
    async def scenario():
        async with FakeProxy() as proxy, FakeOpenAlgo() as openalgo:
            settings = settings_for(proxy, openalgo, SUDARSHAN_ORDER_ALERTS_SANDBOX="on")
            svc = AlertService(settings, owner_reader=lambda: Owner(OWNER, API_KEY))
            # Analyze and its books before the service starts (v0.23.0 server review M1): left
            # in Live, the first re-sync could read these books as Live fills after they were
            # set and tell a notice, about every second run.
            openalgo.analyze = True
            openalgo.positions = [position()]
            openalgo.orders = [ENTRY, stop(), target()]
            task = asyncio.create_task(svc.run())
            await wait_until(lambda: proxy.subscribed)
            await proxy.push(update("t1", "complete", action="SELL", mode="analyze"))
            await wait_until(lambda: openalgo.bodies)
            await asyncio.sleep(0.4)
            assert len(openalgo.bodies) == 1 and "/api/v1/positionbook" not in openalgo.paths
            svc.stop("test")
            await asyncio.wait_for(task, 10)

    asyncio.run(scenario())


def test_v0270_a_contract_the_positions_do_not_list_is_read_from_its_fills_only_while_fresh():
    """65 carried from yesterday and sold today, with no positions row of the contract: today's
    orders alone say "short 65". Read a moment after the fill (a row not there yet) that is what
    the fills say; an hour on, or with no clock, what is held is in no book: not checked, so no
    "Order left working" and no "Position turned short" is said of it."""
    from datetime import datetime

    from sudarshan.alerts.leftover import IST

    sold = order("x1", "complete", "SELL", "10:00:00", quantity=65)
    at = datetime(2026, 10, 21, 10, 0, 0, tzinfo=IST).timestamp()
    fresh = judge(KEY, books([], [sold, stop()]), {}, TODAY, at + 5)
    assert fresh.by_product == {"MIS": -65} and fresh.answer["checked"] is True
    for now in (at + 3600, None):
        late = judge(KEY, books([], [sold, stop()]), {}, TODAY, now)
        assert late.by_product is None and late.answer["checked"] is False
        assert [text for _said, _ids, text in lines(late, TODAY)] == []
    # a listed row is read as before, whatever the time
    listed = judge(KEY, books([position(0, 0, 65)], [sold]), {}, TODAY, at + 3600)
    assert listed.by_product == {"MIS": 0}
