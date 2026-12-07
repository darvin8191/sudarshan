"""What the owner reads about an open interest, IV or delta alert (M10.2 types 5 to 7): the
Telegram line, the toast's halves, the card's check and its waiting words, and the replay
check's lines."""

from __future__ import annotations

import re
from datetime import date

import pytest

from sudarshan.alerts.market import check, engine, figures, sessions, words
from sudarshan.alerts.market.book import Book
from sudarshan.alerts.tests.test_market_figure_alerts import (
    BEFORE,
    DAY,
    FUTURE,
    LONG,
    OI_UP,
    OPTION,
    PUT,
    T0,
    alert,
    at,
    feed,
)

TODAY = date(2026, 12, 8)


def fired(book: Book, key: str, now: int, *days, **more) -> engine.Fire:
    out = feed(book, key, now, *days, **more).outcomes
    assert out and out[0].fire is not None, out
    return out[0].fire


def test_an_open_interest_change_says_what_it_counted_from():
    book, key = Book(), OPTION["instrument_key"]
    live = alert(OPTION, "oi", OI_UP)
    book.put(live)
    monday = (BEFORE, date(2026, 12, 4))
    feed(book, key, at(15, 44, day=BEFORE), *monday, oi=1_290_000, ltp=101.0)
    feed(book, key, at(9, 15, 3), oi=1_300_000, ltp=104.0)
    fire = fired(book, key, at(9, 31), oi=1_420_000, ltp=112.4)
    assert words.describe(live, fire, TODAY) == (
        "NIFTY 15 DEC 26000 CE open interest up 10.1%",
        "now 14.2L, from 12.9L (yesterday's last figure, 15:44) · price ₹112.40",
    )
    assert words.line(live, fire, TODAY) == (
        "Alert: NIFTY 15 DEC 26000 CE open interest up 10.1%: now 14.2L, from 12.9L "
        "(yesterday's last figure, 15:44) · price ₹112.40 (NFO)"
    )
    assert words.amounts(live, fire) == ("14.2L", "14.2L")


def test_on_a_monday_the_session_before_is_named_never_called_yesterday():
    """Review L3: Friday's last figure was "yesterday's" on a Monday."""
    book, key = Book(), FUTURE["instrument_key"]
    live = alert(FUTURE, "oi", LONG)
    book.put(live)
    monday, friday = date(2026, 12, 7), date(2026, 12, 4)
    days = (monday, friday)
    feed(book, key, at(15, 38, day=friday), friday, date(2026, 12, 3), oi=32_400_000,
         ltp=1520.0, cp=1510.0)  # fmt: skip
    feed(book, key, at(9, 15, 3, day=monday), *days, oi=32_500_000, ltp=1525.0, cp=1523.8)
    fire = fired(book, key, at(10, 5, day=monday), *days, oi=34_200_000, ltp=1542.1, cp=1523.8)
    assert words.describe(live, fire, monday) == (
        "RELIANCE 29 DEC FUT long build-up",
        "price ₹1,542.10, up 1.2% on Fri 4 Dec's close · open interest 3.42Cr, up 5.6% from "
        "3.24Cr (Fri 4 Dec's last figure, 15:38)",
    )


def test_the_first_day_says_today_s_first_figure_with_its_time():
    book, key = Book(), OPTION["instrument_key"]
    live = alert(OPTION, "oi", {"what": "change", "direction": "down", "percent": "10"})
    book.put(live)
    feed(book, key, at(9, 15, 3), oi=1_290_000)
    fire = fired(book, key, at(9, 40), oi=1_150_000)
    assert words.describe(live, fire, TODAY) == (
        "NIFTY 15 DEC 26000 CE open interest down 10.9%",
        "now 11.5L, from 12.9L (today's first figure, 09:15:03)",
    )


def test_a_build_up_says_the_price_and_the_open_interest():
    book, key = Book(), FUTURE["instrument_key"]
    live = alert(FUTURE, "oi", LONG)
    book.put(live)
    monday = (BEFORE, date(2026, 12, 4))
    feed(book, key, at(15, 44, day=BEFORE), *monday, oi=32_400_000, ltp=1520.0, cp=1510.0)
    feed(book, key, at(9, 15, 3), oi=32_500_000, ltp=1525.0, cp=1523.8)
    fire = fired(book, key, at(10, 5), oi=34_200_000, ltp=1542.1, cp=1523.8)
    assert words.describe(live, fire, TODAY) == (
        "RELIANCE 29 DEC FUT long build-up",
        "price ₹1,542.10, up 1.2% on yesterday's close · open interest 3.42Cr, up 5.6% from "
        "3.24Cr (yesterday's last figure, 15:44)",
    )


@pytest.mark.parametrize("what, price, oi, title", [
    ("short_buildup", 1500.0, 1_060_000, "short build-up"),
    ("short_covering", 1540.0, 940_000, "short covering"),
    ("long_unwinding", 1500.0, 940_000, "long unwinding")])  # fmt: skip
def test_each_build_up_state_is_named(what, price, oi, title):
    book, key = Book(), FUTURE["instrument_key"]
    live = alert(FUTURE, "oi", {"what": what, "percent": "5"})
    book.put(live)
    feed(book, key, T0, oi=1_000_000, ltp=1523.8, cp=1523.8)
    fire = fired(book, key, T0 + 60_000, oi=oi, ltp=price, cp=1523.8)
    got, detail = words.describe(live, fire, TODAY)
    assert got == f"RELIANCE 29 DEC FUT {title}"
    assert ("open interest 10.6L, up 6.0%" in detail) is (oi > 1_000_000)
    assert ("open interest 9.4L, down 6.0%" in detail) is (oi < 1_000_000)
    assert ("down 1.6% on the previous close" in detail) is (price < 1523.8)


def test_an_iv_fire_says_whose_figure_it_is():
    book, key = Book("percent"), OPTION["instrument_key"]
    live = alert(OPTION, "iv", {"op": "crosses_above", "level": "18.5"})
    book.put(live)
    feed(book, key, T0, iv=18.2, ltp=110.0)
    fire = fired(book, key, T0 + 1000, iv=18.61, ltp=112.4)
    assert words.describe(live, fire, TODAY) == (
        "NIFTY 15 DEC 26000 CE IV crossed above 18.5%",
        "now 18.6% · price ₹112.40 · IV is Upstox's figure",
    )
    assert words.amounts(live, fire) == ("18.6%", "18.5%")
    standing = alert(OPTION, "iv", {"op": "at_or_below", "level": "12"}, 2)
    book.put(standing)
    fire = fired(book, key, T0 + 2000, iv=11.94)
    assert words.describe(standing, fire, TODAY) == (
        "NIFTY 15 DEC 26000 CE IV is at or below 12.0%",
        "now 11.9% · IV is Upstox's figure",
    )


def test_a_puts_delta_is_said_without_its_sign_and_says_so():
    book, key = Book(), PUT["instrument_key"]
    live = alert(PUT, "greek", {"op": "crosses_above", "level": "0.3"})
    book.put(live)
    feed(book, key, T0, greeks={"delta": -0.28}, ltp=95.0)
    fire = fired(book, key, T0 + 1000, greeks={"delta": -0.3094}, ltp=98.15)
    assert words.line(live, fire, TODAY) == (
        "Alert: NIFTY 15 DEC 26000 PE delta crossed above 0.30: now 0.31 (a put's delta, "
        "without its sign) · price ₹98.15 (NFO)"
    )
    call = alert(OPTION, "greek", {"op": "crosses_below", "level": "0.5"}, 2)
    book2, key2 = Book(), OPTION["instrument_key"]
    book2.put(call)
    feed(book2, key2, T0, greeks={"delta": 0.55})
    fire = fired(book2, key2, T0 + 1000, greeks={"delta": 0.49})
    assert words.describe(call, fire, TODAY) == (
        "NIFTY 15 DEC 26000 CE delta crossed below 0.50", "now 0.49")  # fmt: skip


def test_the_cards_check_in_words():
    assert words.condition(alert(OPTION, "oi", OI_UP)) == "Open interest up 10% or more"
    either = {"what": "change", "direction": "either", "percent": "2.5"}
    assert words.condition(alert(OPTION, "oi", either)) == "Open interest up or down 2.5% or more"
    assert words.condition(alert(FUTURE, "oi", LONG)) == (
        "Long build-up with open interest up 5% or more")  # fmt: skip
    cover = {"what": "short_covering", "percent": "5"}
    assert words.condition(alert(FUTURE, "oi", cover)) == (
        "Short covering with open interest down 5% or more")  # fmt: skip
    iv = alert(OPTION, "iv", {"op": "crosses_above", "level": "18.5"})
    assert words.condition(iv) == "IV crosses above 18.5%"
    delta = alert(PUT, "greek", {"op": "at_or_above", "level": "0.3"})
    assert words.condition(delta) == "Delta is at or above 0.30"
    assert words.checks_at(iv) is None and words.checks_at(delta) is None  # no tick, no rupee
    assert words.meta(alert(OPTION, "oi", OI_UP), TODAY) == "Once a day · until expiry 15 Dec"


def test_open_interest_in_lakhs_and_crores():
    assert [words.oi_text(n) for n in (85_300, 100_000, 1_290_000, 1_420_000, 34_200_000,
                                       9_995_000, 123_456_789)] == [
        "85,300", "1L", "12.9L", "14.2L", "3.42Cr", "100L", "12.3Cr"]  # fmt: skip


def test_waiting_words_are_sentences_never_codes():
    codes = (figures.WAITING_OI, figures.WAITING_IV, figures.WAITING_GREEKS,
             figures.IV_UNIT_UNSET, figures.OI_UNREACHABLE)  # fmt: skip
    said = [words.note_words(engine.Reason(code, T0)) for code in codes]
    assert said[:3] == ["Waiting for open interest from Upstox", "Waiting for this option's IV",
                        "Waiting for this option's delta"]  # fmt: skip
    for text in said:
        assert "_" not in text and not re.search(r"\barm(ed|ing)?\b|real-time", text, re.I)


def test_no_word_a_trader_should_not_read():
    """No codes, no "arm" words, and never "Real-time" for open interest (it comes in steps)."""
    book, key = Book("percent"), OPTION["instrument_key"]
    made = [alert(OPTION, "oi", OI_UP, 1), alert(OPTION, "iv", {"op": "at_or_above",
            "level": "18"}, 2), alert(OPTION, "greek", {"op": "at_or_above", "level": "0.4"}, 3)]  # fmt: skip
    for each in made:
        book.put(each)
    feed(book, key, T0, oi=1000, iv=17.0, greeks={"delta": 0.3}, ltp=100.0)
    outs = feed(book, key, T0 + 1000, oi=1200, iv=18.4, greeks={"delta": 0.45}, ltp=101.0).outcomes
    assert len(outs) == 3
    for out in outs:
        live = made[out.alert_id - 1]
        text = words.line(live, out.fire, TODAY) + words.condition(live)
        assert not re.search(r"\barm(ed|ing)?\b|real-time|waiting_|_buildup|greek|None", text, re.I)


def test_the_replay_check_prints_the_same_lines():
    key = OPTION["instrument_key"]
    alerts = [alert(OPTION, "oi", OI_UP, 1),
              alert(OPTION, "iv", {"op": "crosses_above", "level": "18.5"}, 2)]  # fmt: skip
    ticks = [(key, T0, {"key": key, "ts_recv": T0, "oi": 1000, "iv": 0.18, "ltp": 100.0}),
             (key, T0 + 5000, {"key": key, "ts_recv": T0 + 5000, "oi": 1100, "iv": 0.186,
                               "ltp": 101.0})]  # fmt: skip
    found = {s: sessions.session(s, DAY, trading_day=True) for s in sessions.SEGMENTS}
    told, counts = check.judge_day(ticks, alerts, DAY, found=found, previous=20261207,
                                   iv_unit="fraction")  # fmt: skip
    assert [item.text for item in told if item.text.startswith("Alert:")] == [
        "Alert: NIFTY 15 DEC 26000 CE open interest up 10.0%: now 1,100, from 1,000 (today's "
        "first figure, 10:00:00) · price ₹101.00 (NFO)",
        "Alert: NIFTY 15 DEC 26000 CE IV crossed above 18.5%: now 18.6% · price ₹101.00 · IV is "
        "Upstox's figure (NFO)",
    ]
    assert counts["judged"] == 2
    told, _ = check.judge_day(ticks, alerts, DAY, found=found, previous=20261207)
    texts = [item.text for item in told]
    assert not any("IV crossed" in text for text in texts)  # no unit: never judged
    assert "Note: Not checked: the server no longer says which unit Upstox's IV comes in" in texts
