"""One position's profit or loss (M10.2, D9): the figure and the position (tests/vectors/
position.json), and the engine on it. The books' reads are test_market_positions.py's.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import date, datetime
from pathlib import Path

import pytest

from sudarshan.alerts.market import held, sessions, spec, words
from sudarshan.alerts.market.book import Book
from sudarshan.alerts.market.clock import Feed, Market, Pause
from sudarshan.alerts.market.held import End, Fill, Look, Row, row_of
from sudarshan.alerts.market.kinds import position
from sudarshan.autologin.schedule import IST

VECTORS = json.loads((Path(__file__).parent / "vectors" / "position.json").read_text("utf-8"))
DAY = date(2026, 12, 28)  # a Monday
KEY = "NSE_FO|54321"
SYMBOL = "NIFTY29DEC2626000CE"


def ids(name):
    return [case["name"] for case in VECTORS[name]]


@pytest.mark.parametrize("case", VECTORS["pnl"], ids=ids("pnl"))
def test_the_figure_is_the_positions_pages(case):
    got = held.pnl_at(row_of(case["row"]), round(case["price"] * 100))
    assert got == (None if case["want"] is None else round(case["want"] * 100))


@pytest.mark.parametrize("case", VECTORS["follow"], ids=ids("follow"))
def test_whether_it_is_still_the_same_position(case):
    look = Look(*case["look"])
    got = held.follow(Look(*case["tie"]), look, [Fill(*fill) for fill in case["heard"]])
    want = case["want"]
    if want == "same":
        assert got == look
    elif want == "older":
        assert got is None
    else:
        assert got == End(want["code"], want["at"], want["quantity"], want.get("seen"))


@pytest.mark.parametrize("quantity", [None, "", "x", 65.5, float("nan"), True])
def test_a_row_whose_quantity_cannot_be_read_is_no_row(quantity):
    assert row_of({"quantity": quantity, "average_price": 100, "pnl": 1, "ltp": 100}) is None


# ---- the definition ------------------------------------------------------------------------------


def fields(**changes):
    params = {"side": "profit", "amount": "5000", "product": "NRML", "book": "live"}
    base = {
        "instrument_key": KEY, "symbol": SYMBOL, "exchange": "NFO", "tick_size": "0.05",
        "expiry": "2026-12-29", "kind": "position", "params": params,
    }  # fmt: skip
    base["params"] = params | changes.pop("params", {})
    return base | changes


NOW = int(datetime(2026, 12, 28, 10, 0, tzinfo=IST).timestamp() * 1000)


def test_defaults_are_once_until_the_contract_expires():
    checked = spec.check(fields(), NOW)
    assert (checked["frequency"], checked["candle_min"], checked["ends_at"]) == ("once", None, None)
    assert checked["params"] == {
        "side": "profit", "amount": "5000", "product": "NRML", "book": "live"}  # fmt: skip


@pytest.mark.parametrize(
    "amount,kept", [("5,000", "5000"), ("5000.50", "5000.5"), ("0.05", "0.05")]
)
def test_the_amount_is_kept_in_plain_rupees(amount, kept):
    assert spec.check(fields(params={"amount": amount}), NOW)["params"]["amount"] == kept


@pytest.mark.parametrize(
    "changes,field",
    [
        ({"params": {"side": "up"}}, "side"),
        ({"params": {"amount": "0"}}, "amount"),
        ({"params": {"amount": "-2000"}}, "amount"),
        ({"params": {"amount": "5e3"}}, "amount"),
        ({"params": {"amount": "10.005"}}, "amount"),
        ({"params": {"amount": "1000000001"}}, "amount"),
        ({"params": {"product": "CNC"}}, "product"),
        ({"params": {"product": None}}, "product"),
        ({"frequency": "every_time", "cooldown_s": 60}, "frequency"),
        ({"frequency": "at_close"}, "frequency"),
        ({"frequency": "per_candle", "candle_min": 5}, "frequency"),
        ({"instrument_key": "NSE_INDEX|Nifty 50", "symbol": "NIFTY", "exchange": "NSE_INDEX",
          "expiry": None}, "instrument"),
    ],
)  # fmt: skip
def test_what_cannot_be_an_alert_on_a_position_is_refused(changes, field):
    with pytest.raises(spec.SpecError) as refused:
        spec.check(fields(**changes), NOW)
    assert refused.value.field == field


# ---- the engine on it ------------------------------------------------------------------------------


class Desk:
    """The Book with one position alert, a clock and the books' table."""

    def __init__(self, day: date = DAY, **changes):
        self.day = day
        self.sessions = sessions.sessions_of(day, trading_day=True)
        row = spec.check(fields(**changes), NOW) | {"id": 1, "version": 1, "status": "active"}
        self.alert = spec.Alert.of(row)
        self.book, self.held, self.pauses = Book(), {}, ()
        self.book.put(self.alert)
        self.volume = 0

    def read(self, now: str, **row):
        self.held = {position.place(self.alert): row_of(row, self.at(now))}

    def why(self, code):
        self.held = {position.place(self.alert): code}

    def at(self, text: str) -> int:
        hour, minute, second = (*map(int, text.split(":")), 0)[:3]
        moment = datetime(self.day.year, self.day.month, self.day.day, hour, minute, second,
                          tzinfo=IST)  # fmt: skip
        return int(moment.timestamp() * 1000)

    def market(self, now: int) -> Market:
        return Market(sessions.day_key(self.day), self.sessions, 20261224, {},
                      Feed("connected", True, now), self.pauses, held=self.held)  # fmt: skip

    def trade(self, now: str, price: float):
        at = self.at(now)
        frame = {"key": self.alert.key, "ltp": price, "ltt": at - 100, "ltq": 65, "ts_recv": at}
        return self.book.on_tick(frame, at, self.market(at))

    def fires(self, now: str, price: float) -> list[tuple[str, str]]:
        return [words.describe(self.alert, out.fire, self.day)
                for out in self.trade(now, price).outcomes if out.fire is not None]  # fmt: skip


def test_a_profit_fires_at_the_first_trade_that_reaches_it():
    desk = Desk()
    desk.read("10:00", quantity=65, average_price=98.4, pnl=0, ltp=98.4)
    assert desk.fires("10:00:05", 175.30) == []  # 4,998.50
    assert desk.fires("10:00:06", 175.35) == [
        ("NIFTY 29 DEC 26000 CE position reached your profit level",
         "a profit of ₹5,001.75, your level is ₹5,000.00 · long 65 (NRML), last price ₹175.35")
    ]  # fmt: skip
    assert desk.fires("10:00:07", 180) == []  # once


def test_exactly_the_amount_is_reached():
    desk = Desk(params={"amount": "910"})
    desk.read("10:00", quantity=65, average_price=98.4, pnl=0, ltp=98.4)
    assert len(desk.fires("10:00:05", 112.4)) == 1


def test_a_loss_is_told_as_one_and_kept_with_its_sign():
    desk = Desk(params={"side": "loss", "amount": "2000"})
    desk.read("10:00", quantity=-130, average_price=210.5, pnl=1300, ltp=200.5)
    assert desk.fires("10:00:05", 225.85) == []  # 1,995.50 down
    out = desk.trade("10:00:06", 225.95).outcomes[0]
    assert words.describe(desk.alert, out.fire, DAY) == (
        "NIFTY 29 DEC 26000 CE position reached your loss level",
        "a loss of ₹2,008.50, your level is ₹2,000.00 · short 130 (NRML), last price ₹225.95",
    )
    assert words.amounts(desk.alert, out.fire) == ("-₹2,008.50", "-₹2,000.00")
    assert words.line(desk.alert, out.fire, DAY) == (
        "Alert: NIFTY 29 DEC 26000 CE position reached your loss level: a loss of ₹2,008.50, your "
        "level is ₹2,000.00 · short 130 (NRML), last price ₹225.95 (NFO)"
    )


def test_a_locked_phone_is_shown_no_amount():
    from sudarshan.alerts import phone_words

    desk = Desk(params={"amount": "910"})
    desk.read("10:00", quantity=65, average_price=98.4, pnl=0, ltp=98.4)
    fire = desk.trade("10:00:05", 112.4).outcomes[0].fire
    title, detail = words.describe(desk.alert, fire, DAY)
    said = {"title": title, "detail": detail, "line": words.line(desk.alert, fire, DAY)}
    made = phone_words.market(desk.alert, fire, said)
    assert "₹" not in made["title"] and "₹910.00" in made["line"]


def test_a_gain_never_fires_a_loss_nor_a_loss_a_profit():
    gain, loss = Desk(params={"side": "loss", "amount": "1"}), Desk(params={"amount": "1"})
    for desk, price in ((gain, 500.0), (loss, 1.0)):
        desk.read("10:00", quantity=65, average_price=98.4, pnl=0, ltp=98.4)
        assert desk.fires("10:00:05", price) == []


def test_after_a_part_close_only_what_is_held_moves_the_figure():
    desk = Desk()
    desk.read("10:00", quantity=130, average_price=100, pnl=0, ltp=100)
    assert desk.fires("10:00:05", 138) == []  # 4,940 on 130
    desk.why(position.DOUBT)  # 65 sold at 138: not judged on the old size, however far it goes
    assert desk.fires("10:00:06", 150) == []
    desk.read("10:00:08", quantity=65, average_price=100, pnl=4940, ltp=138)
    assert desk.fires("10:00:09", 138.9) == []  # 4,998.50; on the old size it was 5,057
    assert len(desk.fires("10:00:10", 138.95)) == 1


@pytest.mark.parametrize("code", sorted(set(position.NOTES) - {position.FAILED}))
def test_whatever_keeps_the_books_unread_keeps_it_unjudged_and_is_said(code):
    desk = Desk()
    desk.why(code)
    assert desk.fires("10:00:05", 500) == []
    waiting = desk.book.unread(desk.alert, desk.market(desk.at("10:00:05")))
    assert waiting == code
    said = position.NOTES[code]
    assert said.startswith(("Waiting", "Reading", "Not checking")) and "₹" not in said
    desk.read("10:00:10", quantity=65, average_price=98.4, pnl=0, ltp=98.4)
    assert len(desk.fires("10:00:11", 500)) == 1  # judged again at the next trade


def test_a_position_never_read_is_waited_for():
    desk = Desk()
    assert desk.fires("10:00:05", 500) == []
    assert desk.book.unread(desk.alert, desk.market(0)) == position.UNREAD


def test_no_average_price_is_not_judged():
    desk = Desk()
    desk.read("10:00", quantity=65, average_price=0, pnl=320, ltp=110)
    assert desk.fires("10:00:05", 500) == []
    assert desk.book.unread(desk.alert, desk.market(0)) == position.NO_AVERAGE


def test_the_other_book_is_never_read_for_it():
    desk = Desk(params={"book": "sandbox"})
    desk.held = {("live", "NFO", SYMBOL, "NRML"): row_of(
        {"quantity": 65, "average_price": 98.4, "pnl": 0, "ltp": 98.4})}  # fmt: skip
    assert desk.fires("10:00:05", 500) == []
    desk.read("10:01", quantity=65, average_price=98.4, pnl=0, ltp=98.4)
    ((title, _),) = desk.fires("10:01:05", 500)
    assert title == "NIFTY 29 DEC 26000 CE sandbox position reached your profit level"


def test_once_a_day_starts_again_with_the_day_on_that_days_books():
    desk = Desk(frequency="per_candle", candle_min=0)
    desk.read("10:00", quantity=65, average_price=98.4, pnl=0, ltp=98.4)
    assert len(desk.fires("10:00:05", 180)) == 1
    assert desk.fires("11:00:05", 190) == []
    desk.day = date(2026, 12, 29)
    desk.sessions = sessions.sessions_of(desk.day, trading_day=True)
    desk.why(position.UNREAD)  # yesterday's row is no figure of today's
    assert desk.fires("09:15:01", 190) == []
    desk.read("09:15:02", quantity=65, average_price=98.4, pnl=0, ltp=180)  # counted from the close
    assert desk.fires("09:15:03", 190) == []  # 650 today
    assert len(desk.fires("09:20:00", 260)) == 1


def test_after_the_feed_was_away_for_a_minute_it_says_so():
    desk = Desk()
    desk.read("10:00", quantity=65, average_price=98.4, pnl=0, ltp=98.4)
    desk.trade("10:00:05", 100)
    desk.pauses = (Pause(desk.at("10:00:10"), desk.at("10:01:10")),)
    fire = desk.trade("10:01:12", 180).outcomes[0].fire
    assert words.line(desk.alert, fire, DAY).endswith(
        "(NFO) (seen after a pause in market alerts, 10:00 to 10:01)"
    )


def test_a_stale_or_late_trade_is_not_judged():
    desk = Desk()
    desk.read("10:00", quantity=65, average_price=98.4, pnl=0, ltp=98.4)
    at = desk.at("10:00:05")
    frame = {"key": KEY, "ltp": 500, "ltt": at, "ltq": 65, "ts_recv": at}
    assert desk.book.on_tick(frame, at + 6000, desk.market(at + 6000)).check == "stale"
    after = desk.at("15:45:06")
    frame = {"key": KEY, "ltp": 500, "ltt": after, "ltq": 65, "ts_recv": after}
    assert desk.book.on_tick(frame, after, desk.market(after)).check == "outside_hours"


def test_the_contracts_expiry_ends_it():
    desk = Desk()
    desk.day = date(2026, 12, 29)
    outcomes = desk.book.on_clock(desk.at("15:46"), desk.market(desk.at("15:46")))
    assert [out.reason.code for out in outcomes] == ["expired"]


def test_a_share_is_judged_at_the_closing_auctions_price_too():
    share = {"instrument_key": "NSE_EQ|INE001", "symbol": "SBIN", "exchange": "NSE", "expiry": None}
    desk = Desk(params={"product": "MIS", "amount": "100"}, **share)
    desk.read("15:20", quantity=100, average_price=800, pnl=0, ltp=800)
    desk.sessions = sessions.sessions_of(DAY, trading_day=True)
    market = desk.market
    desk.market = lambda now: market(now)._replace(auction=frozenset({"NSE_EQ|INE001"}))
    at = desk.at("15:29:50")
    desk.book.on_tick({"key": "NSE_EQ|INE001", "ltp": 800, "ltt": at, "ltq": 1, "ts_recv": at,
                       "vtt": 100}, at, desk.market(at))  # fmt: skip
    at = desk.at("15:38:09")
    out = desk.book.on_tick({"key": "NSE_EQ|INE001", "ltp": 801.5, "ltt": at, "ltq": 9,
                             "ts_recv": at, "vtt": 5000}, at, desk.market(at))  # fmt: skip
    detail = words.describe(desk.alert, out.outcomes[0].fire, DAY)[1]
    assert (
        detail
        == "a profit of ₹150.00, your level is ₹100.00 · long 100 (MIS), closing auction price ₹801.50"
    )


# ---- the card's words ------------------------------------------------------------------------------


def test_the_cards_words():
    desk = Desk()
    assert words.condition(desk.alert) == "Position at a profit of ₹5,000.00 or more (NRML)"
    assert desk.book.today_words(desk.alert, desk.market(0), DAY) is None
    desk.read("10:42", quantity=65, average_price=98.4, pnl=3120, ltp=146.4)
    assert desk.book.today_words(desk.alert, desk.market(0), DAY) == (
        "Read at 10:42: long 65, a profit of ₹3,120.00 at ₹146.40"
    )
    sandbox = Desk(params={"book": "sandbox", "side": "loss", "amount": "250.5"})
    assert words.condition(sandbox.alert) == (
        "Sandbox position at a loss of ₹250.50 or more (NRML)"
    )


AT = int(datetime(2026, 12, 28, 10, 42, tzinfo=IST).timestamp() * 1000)


NOTHING = " It watches nothing now; set it again if you still want it."


@pytest.mark.parametrize(
    "end,product,card,then",
    [
        # a close that was heard is told by the order alerts; one that nobody heard, by nobody else
        (End(held.CLOSED, AT, 0), "NRML", "Position closed at 10:42 on 28 Dec", None),
        (End(held.CLOSED, None, 0), "NRML", "Position closed; no order update came for it", ""),
        (End(held.TURNED, AT, -65), "NRML",
         "Position closed and turned at 10:42 on 28 Dec: you now hold it short 65. This alert was "
         "for the long one", NOTHING),
        (End(held.REOPENED, AT, 65), "NRML",
         "Position closed at 10:42 on 28 Dec, then opened again. This alert was for the first one",
         NOTHING),
        (End(held.REOPENED, None, 65), "NRML",
         "This position may have been closed and opened again: enough was traded to close it. Set "
         "the alert again for what you hold now", NOTHING),
        (End(held.GONE, None, 0), "NRML",
         "Your positions no longer list it under NRML, and no order closed it: it was converted, "
         "or moved to your holdings", NOTHING),
        # last seen on an earlier day: that day's orders cannot be asked any more, so "no order
        # closed it" would be a guess (an MIS position squared off while the app was in Analyze)
        (End(held.GONE, None, 0, AT), "MIS",
         "Your positions no longer list it under MIS: after 10:42 on 28 Dec it was squared off, or "
         "converted to another product", NOTHING),
        (End(held.GONE, None, 0, AT), "CNC",
         "Your positions no longer list it under CNC: after 10:42 on 28 Dec it was sold, or moved to "
         "your holdings", NOTHING),
        (End(held.GONE, None, 0, AT), "NRML",
         "Your positions no longer list it under NRML: after 10:42 on 28 Dec it was closed, or "
         "converted", NOTHING),
    ],
)  # fmt: skip
def test_why_it_ended(end, product, card, then):
    alert = Desk().alert
    book, _, *edges = alert.cond.extra
    cond = dataclasses.replace(alert.cond, extra=(book, product, *edges))
    alert = dataclasses.replace(alert, cond=cond, params=alert.params | {"product": product})
    reason = words.engine.Reason(end.code, (end, product, 65))
    assert words.status_reason(reason) == card
    line = position.ended_line("NIFTY 29 DEC 26000 CE", alert, end, 65)
    said = ("Alert ended: NIFTY 29 DEC 26000 CE: position at a profit of ₹5,000.00 or more "
            f"({product}). {card}.")  # fmt: skip
    assert line == ("" if then is None else said + then)


def test_a_row_is_told_apart_from_a_reason():
    """The table holds rows and reasons side by side (Market.held)."""
    row = row_of({"quantity": 65, "average_price": 1, "pnl": 1, "ltp": 1})
    assert row.__class__ is Row and dataclasses.is_dataclass(row) is False
