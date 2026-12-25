"""Upstox's daily candles as exact days, and the days a split or a bonus leaves unknown, on their
golden vectors (vectors/past_days.json), with properties over made-up histories beside them."""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

import pytest

from sudarshan.alerts.market.sessions import day_key
from sudarshan.screener.history import basis, days, settle
from sudarshan.screener.history.days import Day
from sudarshan.screener.history.rows import Read
from sudarshan.screener.history.slots import Slot

VECTORS = json.loads((Path(__file__).parent / "vectors" / "past_days.json").read_text("utf-8"))


def cases(group: str):
    return pytest.mark.parametrize(
        "case", VECTORS[group], ids=[case["id"] for case in VECTORS[group]]
    )


def made(rows) -> tuple[Day, ...]:
    return tuple(Day(*row) for row in rows)


def answer(rows) -> dict:
    return {"status": "success", "data": {"candles": rows}}


@cases("read")
def test_an_answer_becomes_whole_days_or_is_refused(case):
    asked = {"index": case.get("index", False), "through": case["through"],
             "keep": case.get("keep", 620)}  # fmt: skip
    if "refused" in case:
        with pytest.raises(days.Unusable, match=f"^{case['refused']}$"):
            days.read(answer(case["rows"]), **asked)
        return
    assert days.read(answer(case["rows"]), **asked) == made(case["days"])


@pytest.mark.parametrize(
    "payload",
    [None, [], {}, {"status": "success"}, {"status": "success", "data": None},
     {"status": "success", "data": {"candles": None}}, {"status": "error", "data": {"candles": []}}],
)  # fmt: skip
def test_an_answer_of_another_shape_is_refused(payload):
    with pytest.raises(days.Unusable):
        days.read(payload, index=False, through=20261222, keep=620)


def test_an_answer_longer_than_anything_asked_for_is_refused_before_it_is_read():
    row = ["2026-12-22T00:00:00+05:30", 1, 1, 1, 1, 1, 0]
    with pytest.raises(days.Unusable, match="more days than"):
        days.read(answer([row] * (days.ROWS_MAX + 1)), index=False, through=20261222, keep=620)


@cases("whole")
def test_the_days_before_a_split_or_a_hole_are_not_used(case):
    found = basis.whole_from(
        made(case["days"]), index=case.get("index", False), sessions=case.get("sessions", ())
    )
    assert found == (case["from"], case["because"])


@cases("today")
def test_todays_price_on_another_footing(case):
    assert basis.moved_today(case["close"], case["previous"], case["opened"]) is case["moved"]


@cases("footing")
def test_the_answer_after_an_ex_date_must_agree_with_the_exchange(case):
    assert basis.footing_of(made(case["days"]), *case["seen"]) == case["from"]


@cases("rebased")
def test_an_adjusted_answer_says_whose_shares_the_volumes_count(case):
    found = basis.rebased(made(case["old"]), made(case["new"]), case.get("known"))
    assert found == basis.Rebased(case["prices"], case["old_shares_to"])


@cases("shorter")
def test_a_part_of_the_history_is_told_from_the_whole(case):
    new = () if case["first"] is None else (Day(case["first"], 1, 1, 1, 1, 1),)
    assert days.shorter(new, case["held"]) is case["shorter"]


# ---- what an answer means for the instrument's read --------------------------------------------
NOW = 1_800_000_000_000


def the_read(given: dict) -> Read:
    values = dict(given)
    if "seen" in values:
        values["seen_session"], values["seen_close"] = values.pop("seen")
    return Read("NSE_EQ|A", "A", **{"state": "ok", **values})


def flat(rows) -> tuple[Day, ...]:
    """Days whose four prices are the close: [session, close] or [session, close, volume]."""
    return tuple(Day(r[0], *(r[1],) * 4, r[2] if len(r) > 2 else 10) for r in rows)


def check(found: Read, then: dict) -> None:
    expected = the_read({k: v for k, v in then.items() if k not in ("days", "wait_min")})
    names = ("state", "why", "trouble", "complete_to", "usable_from", "old_shares_to",
             "seen_session", "seen_close", "tries")  # fmt: skip
    assert {n: getattr(found, n) for n in names} == {n: getattr(expected, n) for n in names}
    wait = then.get("wait_min")
    assert found.next_at == (0 if wait is None else NOW + wait * 60_000)
    assert found.updated_at == NOW


@cases("settled")
def test_an_answer_settles_the_read_and_the_days_held(case):
    held, got = flat(case["held"]), flat(case["got"])
    kind, target = case["slot"]
    found = settle.answered(
        the_read(case.get("read", {})), held, got, slot=Slot(kind, target, 0), now=NOW,
        asked_from=case.get("asked_from", 20240101), steady=case.get("steady", True),
        index=False, sessions=case.get("sessions", ()), special=case.get("special", False),
    )  # fmt: skip
    check(found.read, case["then"])
    assert found.days == (got if case["then"]["days"] else None)
    assert found.read.read_at == (NOW if case["then"]["days"] or not (held or got) else None)


def weekdays_to(last: date, count: int) -> tuple[Day, ...]:
    out, day = [], last
    while len(out) < count:
        if day.weekday() < 5:
            out.append(Day(day_key(day), 10_000, 10_100, 9_900, 10_000, 500))
        day -= timedelta(days=1)
    return tuple(reversed(out))


@pytest.mark.parametrize("pause_days", [11, 21, 60])
def test_after_a_pause_the_newest_days_kept_are_whole_although_they_begin_later(pause_days):
    """v0.26.0 review 1: both sides are cut to the sessions kept, so after more than ten days
    without a read the answer begins later than what is held. It was refused as a part three
    times, and taken half a day later."""
    last, keep = date(2026, 12, 1), days.KEEP_SESSIONS
    held = weekdays_to(last, keep)
    got = weekdays_to(last + timedelta(days=pause_days), keep)
    assert days.shorter(got, held[0].session), "the case: it begins well after the days held"
    found = settle.answered(
        Read("NSE_INDEX|Nifty 50", "NIFTY", "ok", complete_to=held[-1].session), held, got,
        slot=Slot("evening", got[-1].session, 0), now=NOW, steady=True, index=True, sessions=(),
        asked_from=day_key(last + timedelta(days=pause_days - 930)),
    )  # fmt: skip
    assert found.days == got and found.read.state == "ok" and found.read.trouble is None
    assert found.read.complete_to == got[-1].session and found.read.next_at == 0


def test_an_answer_short_of_the_days_kept_that_begins_later_is_still_a_part():
    held = weekdays_to(date(2026, 12, 1), days.KEEP_SESSIONS)
    got = weekdays_to(date(2026, 12, 22), days.KEEP_SESSIONS - 1)
    found = settle.answered(
        Read("NSE_EQ|A", "A", "ok", complete_to=held[-1].session), held, got,
        slot=Slot("evening", got[-1].session, 0), now=NOW, steady=True, index=False, sessions=(),
        asked_from=20240101,
    )  # fmt: skip
    assert found.days is None and found.read.trouble == settle.CUT


@cases("failed")
def test_a_try_that_failed_is_counted_and_waits_longer(case):
    check(settle.failed(the_read(case["read"]), case["kind"], NOW), case["then"])


# ---- properties ------------------------------------------------------------------------------
def history(rng: random.Random, count: int) -> list[Day]:
    """Weekdays up to 22 Dec 2026, prices moving by up to 9% overnight and in the day."""
    out, day, close = [], date(2026, 12, 22), 0
    sessions = []
    while len(sessions) < count:
        if day.weekday() < 5:
            sessions.append(day_key(day))
        day -= timedelta(days=1)
    close = rng.randint(5_000, 500_000)
    for session in reversed(sessions):
        o = max(100, close * rng.randint(91, 109) // 100)
        close = max(100, o * rng.randint(91, 109) // 100)
        out.append(
            Day(session, o, max(o, close) + 5, min(o, close) - 5, close, rng.randint(1, 10**7))
        )
    return out


def split(found: list[Day], at: int, new: int, old: int, volumes: bool) -> list[Day]:
    """The history as it is given once ``old`` shares became ``new`` before day ``at``."""

    def scaled(day: Day) -> Day:
        prices = [max(1, round(p * old / new)) for p in day[1:5]]
        return Day(day.session, *prices, round(day.v * new / old) if volumes else day.v)

    return [scaled(day) for day in found[:at]] + found[at:]


#: (new shares, for old ones): splits, and bonuses down to one for twenty.
RATIOS = [(10, 1), (5, 1), (2, 1), (3, 2), (4, 3), (5, 4), (6, 5), (11, 10), (21, 20), (1, 10)]


@pytest.mark.parametrize("seed", range(12))
def test_ordinary_days_are_never_taken_for_a_split(seed):
    found = history(random.Random(seed), 300)
    assert basis.whole_from(found, index=False) == (None, None)
    assert basis.rebased(found[:-1], found) == basis.Rebased(False, None)
    for before, day in zip(found, found[1:], strict=False):
        assert not basis.moved_today(before.c, before.c, day.o)


@pytest.mark.parametrize("ratio", RATIOS, ids=lambda r: f"{r[0]}for{r[1]}")
@pytest.mark.parametrize("volumes", [True, False], ids=["volumes", "prices_only"])
def test_every_split_and_bonus_is_seen_on_its_day_and_after_it(ratio, volumes):
    """On the ex-date the exchange's previous close is the adjusted one; the evening after, the
    history comes either adjusted (used whole, its volumes only if they followed) or not (the
    days before the ex-date unknown), whatever the size of the split."""
    new, old = ratio
    for seed in range(8):
        rng = random.Random(seed)
        at = 60
        adjusted = history(rng, 80)  # as traded from the ex-date on
        raw = split(adjusted, at, old, new, True)  # what was stored before it: the old shares
        ex, previous = adjusted[at].session, adjusted[at - 1].c
        assert basis.moved_today(raw[at - 1].c, previous, None), "the morning of the ex-date"
        held = raw[:at]
        unadjusted = [*raw[:at], *adjusted[at:]]
        assert basis.footing_of(unadjusted, ex, previous) == ex
        given = split(raw[:at], at, new, old, volumes) + adjusted[at:]
        assert basis.footing_of(given, ex, previous) is None
        found = basis.rebased(held, given)
        assert found.prices
        assert found.old_shares_to == (None if volumes else raw[at - 1].session)
