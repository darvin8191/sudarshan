"""Today's closing candles of the shares no screen follows (closes.py): what is read out of Upstox's
answer, asked once for up to 500 shares, asked again while it does not come, and given up on."""

from __future__ import annotations

import asyncio

import pytest

from sudarshan.alerts.market.sessions import epoch_ms, key_day
from sudarshan.feed import rest
from sudarshan.screener import closes, words
from sudarshan.screener.closes import Close, Closes
from sudarshan.screener.history import governor as gov
from sudarshan.screener.types import NO_CLOSE, NOT_CHECKED, Why

SESSION = 20261222
CLOSE_AT = epoch_ms(key_day(SESSION), 16 * 60 + 5)
TRADED = epoch_ms(key_day(SESSION), 15 * 60 + 29)
YESTERDAY = epoch_ms(key_day(20261221), 15 * 60 + 29)


def quote(key: str, **changed) -> dict:
    """One share's entry, as OpenAlgo's Upstox plugin reads it (broker/upstox/api/data.py)."""
    return {
        "instrument_token": key, "last_price": 102.5, "prev_close_price": 99.0, "volume": 5000,
        "ohlc": {"open": 100.0, "high": 103.0, "low": 99.5, "close": 102.5, "volume": 5, "ts": TRADED},
        "last_trade_time": str(TRADED), "depth": {"buy": [], "sell": []}, **changed,
    }  # fmt: skip


def answer(*items: dict) -> dict:
    return {"status": "success", "data": {f"NSE_EQ:{n}": item for n, item in enumerate(items)}}


def one(**changed):
    return closes.read(answer(quote("K", **changed)), ["K"], SESSION)


def test_a_share_that_traded_today_gives_its_finished_day():
    assert one() == {"K": Close(10_000, 10_300, 9_950, 10_250, 5_000, 9_900)}
    # the closing auction's price may be past the day's range as the answer has it
    assert one(last_price=104.0)["K"][:4] == (10_000, 10_400, 9_950, 10_400)
    assert one(last_price=99.0)["K"][:4] == (10_000, 10_300, 9_900, 9_900)
    assert one(volume=5000.0)["K"].v == 5000 and one(prev_close_price=None)["K"].cp is None


def test_a_share_that_did_not_trade_today_is_not_judged_on_its_last_day():
    old = {"open": 100.0, "high": 103.0, "low": 99.5, "ts": YESTERDAY}
    assert one(last_trade_time=str(YESTERDAY)) == {"K": None}
    assert one(last_trade_time=None, ohlc=old) == {"K": None}, "the candle's own day says it too"
    assert one(volume=0) == {"K": None}
    # neither time is given: the volume says that it traded
    assert one(last_trade_time=None, ohlc={**old, "ts": None})["K"].v == 5000


@pytest.mark.parametrize("changed", [{"ohlc": None}, {"ohlc": {}}, {"last_price": 0}, {"volume": None},
                                     {"volume": -1}, {"volume": "5000"}, {"last_price": "102.5"},
                                     {"last_price": float("nan")},
                                     {"ohlc": {"open": 9.0, "high": 8.0, "low": 7.0}}])  # fmt: skip
def test_an_entry_that_is_no_candle_is_left_out(changed):
    assert one(**changed) == {}


def test_only_shares_asked_for_are_taken_and_no_other_answer_passes():
    got = closes.read(
        answer(quote("K"), quote("OTHER"), {"instrument_token": 7}, "x"), ["K"], SESSION
    )
    assert set(got) == {"K"}
    for bad in (None, [], {}, {"data": []}, {"status": "error"}):
        with pytest.raises(ValueError):
            closes.read(bad, ["K"], SESSION)


# ---- the one call a day ----------------------------------------------------------------------------
class Upstox:
    def __init__(self, *said):
        self.said, self.asked = list(said), []

    async def __call__(self, keys):
        self.asked.append(list(keys))
        got = self.said.pop(0) if self.said else None
        if isinstance(got, Exception):
            raise got
        return answer(*(quote(k) for k in keys)) if got is None else got


def ask(book: Closes, keys, now: int = CLOSE_AT, session: int = SESSION) -> None:
    asyncio.run(book.read(keys, session, lambda: now))


def test_500_shares_are_one_call_and_nothing_is_asked_twice():
    upstox = Upstox()
    book, keys = Closes(upstox), [f"K{n}" for n in range(504)]
    ask(book, keys)
    ask(book, keys[:300])
    assert [len(asked) for asked in upstox.asked] == [500, 4]
    assert book.of("K503", SESSION).c == 10_250 and not book.waits(keys, SESSION, CLOSE_AT)
    assert book.status() == {"session": SESSION, "shares": 504, "candles": 504, "requests": 2,
                             "previous_differs": 0}  # fmt: skip
    ask(book, keys[:2], session=20261223)
    assert len(upstox.asked) == 3 and book.of("K503", 20261223) == Why(NO_CLOSE, ("unread",))


def test_the_feeds_governor_takes_500_shares_in_one_request():
    asked = []

    class Feed(gov.Governor):
        async def _get(self, path):
            asked.append(path)
            return answer()

    async def scenario():
        feed = Feed("http://127.0.0.1:5580")
        await feed.quotes([f"NSE_EQ|INE{n:03d}A01010" for n in range(closes.MOST)])
        await feed.aclose()

    asyncio.run(scenario())
    (path,) = asked
    assert rest.resolve(*path.split("?"))[0] == "full-quote" and closes.MOST == rest.MAX_KEYS
    assert len(path) < 16_000, "the feed reads a request's head up to 64 KB"


def test_a_refused_call_is_asked_again_a_minute_later_and_the_check_waits_for_it():
    upstox = Upstox(gov.NoAnswer(gov.BUSY, "busy"), {"data": None})
    book, keys = Closes(upstox), ["A", "B"]
    ask(book, keys)
    assert book.waits(keys, SESSION, CLOSE_AT) and book.of("A", SESSION) == Why(
        NO_CLOSE, ("failed",)
    )
    ask(book, keys, CLOSE_AT + 59_000)
    assert len(upstox.asked) == 1, "not before the minute is over"
    ask(book, keys, CLOSE_AT + 60_000)
    assert len(upstox.asked) == 2 and book.waits(keys, SESSION, CLOSE_AT + 61_000)
    ask(book, keys, CLOSE_AT + 121_000)
    assert book.of("B", SESSION).c == 10_250 and not book.waits(keys, SESSION, CLOSE_AT + 121_000)


def test_it_is_given_up_after_a_while_and_a_switch_that_is_off_waits_for_nothing():
    book = Closes(Upstox(gov.NoAnswer(gov.GONE, "gone")))
    ask(book, ["A"])
    assert book.waits(["A"], SESSION, CLOSE_AT + closes.PATIENCE_MS - 1)
    assert not book.waits(["A"], SESSION, CLOSE_AT + closes.PATIENCE_MS)
    off = Closes(Upstox(gov.NoAnswer(gov.OFF, "off")))
    ask(off, ["A"])
    assert not off.waits(["A"], SESSION, CLOSE_AT) and off.of("A", SESSION) == Why(
        NO_CLOSE, ("off",)
    )
    assert not Closes().waits(["A"], SESSION, CLOSE_AT), "nothing was asked: nothing to wait for"


def test_a_share_the_answer_lacks_is_not_asked_for_all_evening():
    upstox = Upstox(answer(quote("A")))
    book = Closes(upstox)
    ask(book, ["A", "B"])
    ask(book, ["A", "B"], CLOSE_AT + 600_000)
    assert len(upstox.asked) == 1 and book.of("B", SESSION) == Why(NO_CLOSE, ("lacking",))


# ---- the previous close ------------------------------------------------------------------------------
def told(previous: dict[str, float], stored: dict[str, int], more: dict[str, float] | None = None):
    """The closes of shares that closed at 102.50, after the previous closes Upstox gives of them
    were held against the stored ones; ``more``: shares of a second answer that evening."""
    book = Closes(Upstox(*(answer(*(quote(k, prev_close_price=cp) for k, cp in one.items()))
                           for one in (previous, more or {}))))  # fmt: skip
    for shares in filter(None, (previous, more)):
        ask(book, [*previous, *shares])
        book.hold_against(stored)
    return book


def test_a_split_or_two_are_left_to_the_shares_own_check():
    stored = {f"K{n}": 9_900 for n in range(100)}
    book = told({key: 49.5 if key in ("K3", "K4") else 99.0 for key in stored}, stored)
    assert [k for k, close in book.found.items() if close.cp != 9_900] == ["K3", "K4"]
    assert book.status()["previous_differs"] == 2


@pytest.mark.parametrize("moved", [100, 3])  # shares more than 2% from the day before
def test_previous_closes_that_are_todays_are_not_taken_for_yesterdays(moved, caplog):
    stored = {f"K{n}": 9_900 if n < moved else 10_200 for n in range(100)}
    book = told({**dict.fromkeys(stored, 102.5), "NEW": 102.5}, stored, {"LATE": 102.5})
    assert {k: close.cp for k, close in book.found.items()} == {**stored, "NEW": None, "LATE": None}
    assert book.status()["previous_differs"] == moved
    assert caplog.text.count("is not the stored one") == 1, "said once"
    ask(book, ["K1"], session=20261223)
    assert book.status()["previous_differs"] == 0, "each day anew"


def test_a_share_that_did_not_trade_and_one_without_a_previous_close_say_nothing():
    stored = {f"K{n}": 9_900 for n in range(10)}
    book = Closes(Upstox(answer(*(quote(k, volume=0) for k in list(stored)[:5]),
                                *(quote(k, prev_close_price=None) for k in list(stored)[5:]))))  # fmt: skip
    ask(book, stored)
    book.hold_against(stored)
    assert [close and close.cp for close in book.found.values()] == [None] * 10
    assert book.status()["previous_differs"] == 0


@pytest.mark.parametrize("kind", ["untraded", "lacking", "unread", "off", "failed"])
def test_every_reason_is_said_in_words(kind):
    said = words.not_checked_words((Why(NO_CLOSE, (kind,)),))
    assert said.startswith("Not checked: ") and "could not" not in said.split(":")[0]
    assert kind not in ("off",) or "switched off" in said
    assert words.why_words(Why(NO_CLOSE, (kind,))) != words.why_words(Why(NO_CLOSE, ("x",)))
    assert NOT_CHECKED
