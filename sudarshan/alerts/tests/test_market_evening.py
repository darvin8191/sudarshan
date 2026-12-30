"""MCX and currency (M10.2, market/evening.py and days.py): their sessions on golden vectors, what an
alert there is made of, and the engine on them: judged to 23:55, candles counted from 09:00, the day
before on their own calendar, and currency prices finer than a paisa."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest
from candles_fakes import at, day_row

from sudarshan.alerts.market import clock, evening, grain, groups, past, sessions, spec, words
from sudarshan.alerts.market.book import Book
from sudarshan.alerts.market.days import Days
from sudarshan.alerts.market.engine import State
from sudarshan.alerts.market.kinds import position
from sudarshan.alerts.market.wording import amount
from sudarshan.autologin.schedule import IST, TradingCalendar, minutes
from sudarshan.feed.markets import MarketDays

VECTORS = json.loads((Path(__file__).parent / "vectors" / "evening.json").read_text("utf-8"))
GOLD = {"instrument_key": "MCX_FO|466583", "symbol": "GOLD05FEB27FUT", "exchange": "MCX",
        "tick_size": "1", "expiry": "2027-02-05"}  # fmt: skip
DOLLAR = {"instrument_key": "NCD_FO|1234", "symbol": "USDINR27JAN27FUT", "exchange": "CDS",
          "tick_size": "0.0025", "expiry": "2027-01-27"}  # fmt: skip
EURO = DOLLAR | {"instrument_key": "NCD_FO|77", "symbol": "EURUSD27JAN27FUT", "tick_size": "0.0001"}
MENTHA = GOLD | {"instrument_key": "MCX_FO|9", "symbol": "MENTHAOIL29JAN27FUT", "tick_size": "0.1"}
#: Wednesday; NSE and MCX both trade. Friday 25 Dec was NSE's holiday with MCX's evening alone.
WED, MON, FRI = date(2026, 12, 30), date(2026, 12, 28), date(2026, 12, 25)
EVENING = at(20, 0, day=WED)


def span(texts) -> tuple[int, int] | None:
    return None if texts is None else (minutes(texts[0]), minutes(texts[1]))


@pytest.mark.parametrize("case", VECTORS["hours"], ids=[v["why"] for v in VECTORS["hours"]])
def test_a_session_vector(case):
    day = date.fromisoformat(case["day"])
    found = evening.session(case["segment"], day, trading_day=True, group=case.get("group"),
                            evening_only=case.get("evening_only", False))  # fmt: skip
    if case["hours"] is None:
        assert found is None
        return
    told = [f"{datetime.fromtimestamp(ms / 1000, IST):%Y-%m-%d %H:%M}"
            for ms in (found.start, found.end)]  # fmt: skip
    assert told == [f"{case['day']} {clock}" for clock in case["hours"]]
    assert (found.segment, found.key) == (case["segment"], sessions.day_key(day))
    assert (found.auction_until, found.close_until) == (None, None)
    assert evening.session(case["segment"], day, trading_day=False) is None


@pytest.mark.parametrize("case", VECTORS["own"], ids=lambda v: f"{v['symbol']} {v['span']}")
def test_a_contracts_own_session(case):
    grid = evening.grid_of(case["segment"], case["symbol"])
    assert grid == case["grid"]
    assert evening.own_hours(grid, WED, span(case["span"])) == span(case["hours"])


@pytest.mark.parametrize("exchange", VECTORS["refused"]["exchanges"])
def test_what_the_owner_reads_for_an_exchange_alerts_do_not_follow(exchange):
    with pytest.raises(spec.SpecError) as refused:
        spec.check(
            GOLD | {"exchange": exchange, "params": {"op": "crosses", "level": "85"}}, EVENING
        )
    assert (refused.value.field, refused.value.message) == (
        "instrument",
        VECTORS["refused"]["words"],
    )


def test_the_form_has_the_words_and_the_pairs_of_the_service():
    """The page shows them without asking (frontend position.ts, words.ts), on the same data."""
    assert VECTORS["position"]["words"] == position.NOT_FOLLOWED
    assert set(VECTORS["position"]["exchanges"]) == set(evening.EXCHANGES)
    assert VECTORS["foreign"] == list(evening.GROUPS[evening.CROSS])


@pytest.mark.parametrize("case", VECTORS["snap"], ids=lambda v: v["why"])
def test_a_level_and_a_price_in_the_segments_own_unit(case):
    exchange, symbol = case["exchange"], case["symbol"]
    segment = evening.EXCHANGES[exchange]
    per = grain.per_rupee(segment)
    level = grain.to_decimal(case["level"])
    edges = (grain.edge_up(level, per), grain.edge_down(level, per))
    assert [f"{grain.rupees(edge, per)}" for edge in edges] == [case["up"], case["down"]]
    assert grain.paise(case["price"], per) == case["units"]
    made = alert(
        {"instrument_key": f"{segment}|7", "symbol": symbol, "exchange": exchange,
         "tick_size": case["tick"], "expiry": "2027-02-05"},
        params={"op": "crosses", "level": case["level"]},
    )  # fmt: skip
    assert (made.cond.up, made.cond.down) == edges
    assert amount(made, case["units"]) == case["shown"]
    assert words.checks_at(made) == case["checks"]


def test_nses_own_table_does_not_hold_them():
    """The screener, the journal and the portfolio read it: their day never ends at 23:55."""
    for segment in evening.SEGMENTS:
        assert segment not in sessions.SEGMENTS
    assert evening.SEGMENTS.isdisjoint(sessions.sessions_of(WED, trading_day=True))


# ---- setting one -----------------------------------------------------------------------------------


def checked(instrument: dict, kind: str = "price", params: dict | None = None, now=EVENING, **more):
    params = {"op": "crosses_above", "level": "131000"} if params is None else params
    return spec.check(instrument | {"kind": kind, "params": params} | more, now, iv_unit="fraction")


def alert(instrument: dict, kind: str = "price", params: dict | None = None, id_: int = 1, **more):
    row = checked(instrument, kind, params, **more)
    return spec.Alert.of(row | {"id": id_, "version": 1, "status": "active", "updated_at": None})


CRUDE_CALL = GOLD | {"instrument_key": "MCX_FO|3", "symbol": "CRUDEOIL14JAN275000CE", "tick_size": "0.1",
                     "expiry": "2027-01-14"}  # fmt: skip


@pytest.mark.parametrize(
    ("instrument", "kind", "params"),
    [
        (GOLD, "price", {"op": "crosses", "level": "131000"}),
        (GOLD, "price", {"op": "at_or_above", "level": "131000", "source": "bid"}),
        (GOLD, "move", {"direction": "up", "percent": "1.5"}),
        (GOLD, "day_break", {"side": "high", "after": "21:00"}),
        (GOLD, "vwap", {"direction": "above"}),
        (GOLD, "time", {"at": "22:15"}),
        (GOLD, "volume", {"way": "window", "window": 60}),
        (GOLD, "volume", {"way": "day"}),
        (GOLD, "oi", {"what": "change", "direction": "up", "percent": "5"}),
        (GOLD, "prev_day", {"what": "high"}),
        (GOLD, "indicator", {"what": "price_ema", "direction": "above", "length": 20}),
        (CRUDE_CALL, "iv", {"op": "crosses_above", "level": "30"}),
        (CRUDE_CALL, "greek", {"op": "crosses_above", "level": "0.5"}),
        (DOLLAR, "price", {"op": "crosses", "level": "84.2575"}),
        (EURO, "time", {"at": "18:30"}),
    ],
)
def test_every_kind_that_makes_sense_there_is_taken(instrument, kind, params):
    made = alert(instrument, kind, params)
    assert made.expires_at == at(23, 55, day=date.fromisoformat(instrument["expiry"])) or (
        instrument in (DOLLAR, EURO))  # fmt: skip
    assert made.ends_at is None  # until its expiry, as a contract of NSE's


@pytest.mark.parametrize(
    ("instrument", "kind", "params", "said"),
    [
        (GOLD, "vix_rank", {"what": "rank", "op": "crosses_above", "level": 80}, "India VIX"),
        (GOLD, "pcr", {"op": "crosses_above", "level": "1.2"}, "are set on an index"),
        (GOLD, "max_pain", {}, "are set on an index"),
        (GOLD, "position", {"side": "profit", "amount": "5000", "product": "NRML"},
         "NSE and BSE positions only"),
        (GOLD, "time", {"at": "23:55"}, "Pick a time between 09:01 and 23:54."),
        (MENTHA, "time", {"at": "20:00"}, "Pick a time between 09:01 and 16:59."),
        (DOLLAR, "time", {"at": "18:00"}, "Pick a time between 09:01 and 16:59."),
        (GOLD, "iv", {"op": "crosses_above", "level": "30"}, "Pick a call or a put."),
        (GOLD, "price", {"op": "crosses", "level": "0.5"}, "at least ₹1,"),
    ],
)  # fmt: skip
def test_what_does_not_exist_there_is_refused_in_words(instrument, kind, params, said):
    with pytest.raises(spec.SpecError) as refused:
        checked(instrument, kind, params)
    assert said in refused.value.message


def test_a_list_takes_their_contracts():
    assert (
        groups.why_left("move", "MCX_FO|466583", "GOLD05FEB27FUT") == groups.OTHER
    )  # it can carry one
    assert groups.why_left("iv", "MCX_FO|466583", "GOLD05FEB27FUT") == groups.NOT_OPTION


# ---- the engine on them -------------------------------------------------------------------------------


HOLIDAYS = {"data": [{"date": "2026-12-25", "closed_exchanges": ["NSE", "CDS", "BCD"], "open_exchanges": [
    {"exchange": "MCX", "start_time": at(17, 0, day=FRI), "end_time": at(23, 55, day=FRI)}]}]}  # fmt: skip


@pytest.fixture
def days(tmp_path) -> Days:
    (tmp_path / "nse_holidays.txt").write_text("2026-12-25\n")
    nse = TradingCalendar(tmp_path / "nse_holidays.txt")
    MarketDays(tmp_path / "days.json", nse).keep(HOLIDAYS, None, WED, EVENING / 1000)
    return Days(nse, tmp_path / "days.json")


def market(days: Days, now: int, *alerts, day: date = WED, **more) -> clock.Market:
    """What the runtime makes of ``day`` for these alerts."""
    found, previous = days.of(day)
    grids = {a.grid for a in alerts if a.segment in evening.SEGMENTS}
    others = {g: s for g in grids if (s := days.other(g, day)) is not None}
    more.setdefault("feed", clock.Feed("connected", True, now))
    return clock.Market(sessions.day_key(day), found | others, previous,
                        befores={g: days.before(g, day) for g in grids}, **more)  # fmt: skip


def tick(instrument: dict, price: float, made: int, **more) -> dict:
    return {
        "key": instrument["instrument_key"],
        "ltp": price,
        "ltt": made,
        "ltq": 1,
        "ts_recv": made,
    } | more


def feed(book: Book, days: Days, instrument: dict, prices, *alerts, day: date = WED) -> list:
    fires = []
    for made, price, more in ((*p, {})[:3] for p in prices):
        out = book.on_tick(
            tick(instrument, price, made, **more), made, market(days, made, *alerts, day=day)
        )
        fires += [o.fire for o in out.outcomes if o.fire is not None]
    return fires


def test_a_crossing_at_22_40_is_told_and_one_after_the_close_is_not(days):
    book, gold = Book(), alert(GOLD, frequency="every_time")
    book.put(gold)
    fires = feed(book, days, GOLD, [(at(22, 39, day=WED), 130_990.0), (at(22, 40, day=WED), 131_005.0)],
                 gold)  # fmt: skip
    assert [f.value for f in fires] == [13_100_500]
    assert words.line(gold, fires[0], WED) == (
        "Alert: GOLD 5 FEB 2027 FUT crossed above ₹1,31,000.00: now ₹1,31,005.00 (MCX)")  # fmt: skip
    late = at(23, 55, 1, day=WED)
    assert clock.gate(market(days, late, gold), gold.grid, late, late, late, trade=True) == (
        clock.OUTSIDE_HOURS)  # fmt: skip


def test_a_farm_contract_is_judged_to_its_own_close(days):
    mentha = alert(MENTHA, params={"op": "crosses_above", "level": "950"})
    for moment, code in (
        (at(16, 59, day=WED), clock.OK),
        (at(17, 0, day=WED), clock.OUTSIDE_HOURS),
    ):
        assert clock.status(market(days, moment, mentha), mentha.grid, moment) == code
    # MCX itself is still open, by the exchange's own word
    status = {"MCX_FO": "NORMAL_OPEN"}
    assert clock.status(market(days, EVENING, mentha, status=status), mentha.grid, EVENING) == (
        clock.OUTSIDE_HOURS)  # fmt: skip


def test_the_exchanges_own_word_closes_it(days):
    gold = alert(GOLD)
    shut = market(days, EVENING, gold, status={"MCX_FO": "NORMAL_CLOSE", "NSE_FO": "NORMAL_CLOSE"})
    assert clock.status(shut, gold.grid, EVENING) == clock.CLOSED_BY_EXCHANGE
    only_nse = market(days, EVENING, gold, status={"NSE_FO": "NORMAL_CLOSE"})
    assert clock.status(only_nse, gold.grid, EVENING) == clock.OK


def test_candles_are_counted_from_nine_and_the_last_one_ends_with_the_session(days):
    gold = alert(GOLD, frequency="at_close", candle_min=60)
    session = market(days, EVENING, gold).sessions[gold.grid]
    assert clock.candle(session, 60, at(9, 5, day=WED)) == (
        0,
        at(9, 0, day=WED),
        at(10, 0, day=WED),
    )
    assert clock.candle(session, 60, at(23, 54, day=WED))[1:] == (
        at(23, 0, day=WED),
        at(23, 55, day=WED),
    )
    book = Book()
    book.put(gold)
    feed(book, days, GOLD, [(at(21, 58, day=WED), 130_900.0), (at(22, 10, day=WED), 131_050.0),
                            (at(23, 1, day=WED), 131_020.0)], gold)  # fmt: skip
    told = book.on_clock(at(23, 55, 5, day=WED), market(days, at(23, 55, 5, day=WED), gold))
    assert [o.fire for o in told] == []  # above since the 22:00 candle's close, which told it
    assert book.state(1).fires == 1


def test_a_gap_over_an_evening_alone_opens_above_on_their_own_calendar(days):
    """Friday's evening is MCX's session before Monday's, not Thursday's as on NSE's calendar."""
    gold = alert(GOLD, now=at(18, 0, day=FRI))
    book = Book()
    book.put(gold)
    assert feed(book, days, GOLD, [(at(23, 50, day=FRI), 130_900.0)], gold, day=FRI) == []
    assert market(days, 0, gold, day=MON).previous == 20261224  # NSE's Thursday
    fires = feed(book, days, GOLD, [(at(9, 0, 1, day=MON), 131_400.0)], gold, day=MON)
    assert [(f.opening, f.previous) for f in fires] == [(True, 13_090_000)]


def test_open_interest_counts_from_the_last_figure_near_their_own_close(days):
    gold = alert(
        GOLD, "oi", {"what": "change", "direction": "up", "percent": "5"}, now=at(18, 0, day=FRI)
    )
    book = Book()
    book.put(gold)
    feed(book, days, GOLD, [(at(23, 50, day=FRI), 130_900.0, {"oi": 10_000.0})], gold, day=FRI)
    fires = feed(
        book, days, GOLD, [(at(9, 1, day=MON), 131_000.0, {"oi": 10_600.0})], gold, day=MON
    )
    assert [(f.base, f.figure[0]) for f in fires] == [(10_000, "close")]
    assert "from 10,000 (Fri 25 Dec's last figure, 23:50)" in words.line(gold, fires[0], MON)


def test_a_time_alert_at_22_15(days):
    clocked = alert(GOLD, "time", {"at": "22:15"}, now=at(18, 0, day=WED))
    book, due = Book(), at(22, 15, day=WED)
    book.put(clocked)
    feed(
        book,
        days,
        GOLD,
        [(due - 4_000, 131_000.0, {"cp": 130_000.0}), (due + 1_000, 131_200.0)],
        clocked,
    )
    out = book.on_clock(due + 5_000, market(days, due + 5_000, clocked))
    assert out[0].fire.value == 13_100_000  # the last trade before the time
    farm = alert(MENTHA, "time", {"at": "16:30"}, now=at(9, 30, day=FRI))
    book.put(farm)
    assert book.on_clock(at(18, 0, day=FRI), market(days, at(18, 0, day=FRI), farm, day=FRI)) == []


# ---- the candles before now ------------------------------------------------------------------------------


def read(
    days: Days,
    rows,
    grid: str,
    *,
    minutes_: int = 0,
    today: date = MON,
    now: int = 0,
    count: int = 1,
):
    return past.read_of(
        rows, segment=grid.partition("+")[0], minutes=minutes_, count=count, today=today,
        at=now or at(9, 5, day=today), previous=days.whole_before(grid, today),
        asked_from=date(2026, 12, 1), window_of=days.window,
        session_on=lambda day: days.candles_on(grid, day))  # fmt: skip


THU = date(2026, 12, 24)


def test_the_day_before_is_an_evening_alone_when_the_history_has_it(days):
    gold = alert(GOLD, "prev_day", {"what": "high"}, now=at(8, 0, day=MON))
    for rows, level, whose in (
        ([day_row(THU, 130_500, high=130_800)], 13_080_000, "Thu 24 Dec's high ₹1,30,800.00"),
        ([day_row(THU, 130_500, high=130_800), day_row(FRI, 131_000, high=131_100)], 13_110_000,
         "Fri 25 Dec's high ₹1,31,100.00"),
    ):  # fmt: skip
        book = Book()
        book.put(gold)
        book.past.give(gold.key, 0, read(days, rows, gold.grid))
        state = market(days, at(9, 6, day=MON), gold, day=MON)
        assert book.today_words(gold, state, MON)== (
            f"Today's level: {whose.split()[-1]}, {whose.rpartition(' ')[0]}")  # fmt: skip
        fires = feed(book, days, GOLD, [(at(9, 6, day=MON), 130_000.0), (at(9, 7, day=MON), 131_500.0)],
                     gold, day=MON)  # fmt: skip
        assert [f.level for f in fires] == [level]
        assert whose in words.line(gold, fires[0], MON)


def test_without_the_whole_session_before_the_read_is_tried_again(days):
    with pytest.raises(past.Unreadable):
        read(days, [day_row(date(2026, 12, 23), 130_500)], "MCX_FO")


def test_intraday_candles_of_an_evening_alone_and_of_a_day_that_was_closed_here(days):
    from candles_fakes import row

    rows = [row(at(h, 0, day=THU), 130_000 + h) for h in range(9, 24)]
    rows += [row(at(h, 0, day=FRI), 131_000 + h) for h in range(17, 24)]
    found = read(days, rows, "MCX_FO", minutes_=60, count=20)
    assert len(found.bars) == 22 and found.bars[0].start == at(9, 0, day=THU)
    assert found.open_start == at(9, 0, day=MON) and found.eve == 13_102_300
    # candles on a day the calendar has closed are candles all the same
    odd = read(days, [row(at(10, 0, day=date(2026, 12, 26)), 5.0), *rows], "MCX_FO", minutes_=60)
    assert len(odd.bars) == 23


# ---- currency, finer than a paisa ---------------------------------------------------------------------------


NOON = at(12, 0, day=WED)


def test_a_dollar_is_counted_in_ten_thousandths(days):
    dollar = alert(DOLLAR, params={"op": "crosses_above", "level": "84.2575"}, now=NOON - 60_000,
                   frequency="every_time")  # fmt: skip
    assert (dollar.per, dollar.cond.up, dollar.cond.down) == (10_000, 842_575, 842_575)
    book = Book()
    book.put(dollar)
    fires = feed(
        book, days, DOLLAR, [(NOON, 84.2550), (NOON + 1000, 84.2575), (NOON + 2000, 84.26)], dollar
    )
    assert [f.value for f in fires] == [
        842_575
    ]  # in paise the first would have been the level's too
    assert words.condition(dollar) == "Crosses above ₹84.2575"
    assert words.line(dollar, fires[0], WED) == (
        "Alert: USDINR 27 JAN 2027 FUT crossed above ₹84.2575: now ₹84.2575 (CDS)")  # fmt: skip
    assert words.amounts(dollar, fires[0]) == ("₹84.2575", "₹84.2575")
    assert words.checks_at(dollar) is None
    off = alert(DOLLAR, params={"op": "crosses_above", "level": "84.2560"}, now=NOON)
    assert words.checks_at(off) == "Checks at ₹84.2575 (nearest tick)"


def test_a_percent_and_a_day_high_there(days):
    move = alert(DOLLAR, "move", {"direction": "up", "percent": "0.1"}, now=NOON - 60_000)
    broke = alert(DOLLAR, "day_break", {"side": "high", "after": "09:30"}, id_=2, now=NOON - 60_000)
    book = Book()
    book.put(move)
    book.put(broke)
    candle = {"open": 84.2, "high": 84.2825, "low": 84.19, "close": 84.28, "ts": at(0, 0, day=WED)}
    frames = [(NOON, 84.2800, {"cp": 84.2, "ohlc": candle}), (NOON + 1000, 84.2850, {"cp": 84.2})]
    fires = feed(book, days, DOLLAR, frames, move, broke)
    assert [(f.alert_id, f.base, f.value) for f in fires] == [
        (1, 842_000, 842_850), (2, 842_825, 842_850)]  # fmt: skip
    assert words.line(move, fires[0], WED).startswith(
        "Alert: USDINR 27 JAN 2027 FUT up 0.10% on the day: ₹84.2850 (previous close ₹84.2000)")  # fmt: skip


def test_one_foreign_currency_in_another_has_no_rupee_sign(days):
    euro = alert(EURO, params={"op": "crosses_above", "level": "1.0850"}, now=NOON)
    assert words.condition(euro) == "Crosses above 1.0850"
    late = at(19, 0, day=WED)
    assert clock.status(market(days, late, euro), euro.grid, late) == clock.OK
    dollar = alert(DOLLAR, params={"op": "crosses_above", "level": "84"}, now=NOON)
    assert clock.status(market(days, late, dollar), dollar.grid, late) == clock.OUTSIDE_HOURS


def test_an_alert_of_nses_is_made_of_what_it_was():
    share = {"instrument_key": "NSE_EQ|INE062A01020", "symbol": "SBIN", "exchange": "NSE",
             "tick_size": "0.05"}  # fmt: skip
    made = alert(share, params={"op": "crosses_above", "level": "812.40"}, now=NOON)
    assert (made.grid, made.per, made.cond.up) == ("NSE_EQ", 100, 81_240)
    assert State().ref is None and clock.Market(20261230, {}).before("NSE_EQ") == 0
    assert clock.Market(20261230, {}, 20261229).before("NSE_EQ") == 20261229


# ---- the words of a market's day ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("grid", "now", "said"),
    [
        ("MCX_FO", at(20, 0, day=WED), "MCX trades until 23:55."),
        ("MCX_FO", at(8, 0, day=WED), "MCX opens at 09:00 today and trades until 23:55."),
        ("MCX_FO", at(11, 0, day=FRI), "MCX opens at 17:00 today and trades until 23:55."),
        ("MCX_FO", at(11, 0, day=date(2026, 12, 26)),
         "MCX is closed now. It opens Mon 09:00 and trades until 23:55."),
        ("MCX_FO", at(23, 56, day=WED), "MCX is closed now. It opens Thu 09:00 and trades until 23:55."),
        ("MCX_FO+farm", at(18, 0, day=FRI),
         "MCX is closed now. It opens Mon 09:00 and trades until 17:00."),
        ("NCD_FO", at(11, 0, day=WED), "MCX trades until 17:00."),
    ],
)  # fmt: skip
def test_when_a_market_trades_in_words(days, grid, now, said):
    day = datetime.fromtimestamp(now / 1000, IST).date()
    assert words.market_day("MCX", days.other(grid, day), days.next_other(grid, now), now) == said
