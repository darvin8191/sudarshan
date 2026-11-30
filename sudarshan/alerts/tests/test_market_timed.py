"""Time alerts (M10.2 type 9): the hand-typed vectors in vectors/timed.json through the Book, on a
clock the test passes in (never the machine's), with the words the owner reads.

``World`` plays the runtime as far as a time alert needs it: the vectors' calendar and expiry
days, the feed's health, a restart (a new Book from the states the flush saved, with the service
pause from the last moment it was running), a snapshot frame and the owner's edit.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from sudarshan.alerts.market import clock, sessions, spec, timed, words
from sudarshan.alerts.market.book import Book
from sudarshan.alerts.market.engine import State
from sudarshan.autologin.schedule import IST, parse_window

VECTORS = json.loads((Path(__file__).parent / "vectors" / "timed.json").read_text("utf-8"))
CALENDAR = VECTORS["calendar"]
EXPIRIES = {
    base: frozenset(sessions.day_key(date.fromisoformat(day)) for day in days)
    for base, days in VECTORS["expiry_days"].items()
}


def ms(text: str) -> int:
    """'2026-11-23 09:19:59.900' -> epoch ms in IST."""
    return round(datetime.fromisoformat(text).replace(tzinfo=IST).timestamp() * 1000)


def stamp(at: int) -> str:
    return datetime.fromtimestamp(at / 1000, IST).strftime("%Y-%m-%d %H:%M:%S")


def trades(day: date) -> bool:
    iso = day.isoformat()
    return iso in CALENDAR["windows"] or (day.weekday() < 5 and iso not in CALENDAR["holidays"])


def window_of(day: date):
    text = CALENDAR["windows"].get(day.isoformat())
    return parse_window(text) if text else None


class World:
    def __init__(self, case: dict):
        self.case = case
        self.instrument = VECTORS["instruments"][case["instrument"]]
        self.fields = self.instrument | {"kind": "time", "params": case["alert"]}
        self.fields |= case.get("fields", {})
        created = ms(case["created"])
        self.row = spec.check(self.fields, created) | {
            "id": 1, "version": 1, "status": "active", "updated_at": created}  # fmt: skip
        self.alert = spec.Alert.of(self.row)
        self.book = Book()
        self.book.put(self.alert)
        self.saved: State = State()
        self.feed = "connected"
        self.pauses: list[clock.Pause] = []
        self.told: list[str] = []
        self.claims: list[str] = []

    def market(self, now: int) -> clock.Market:
        day = datetime.fromtimestamp(now / 1000, IST).date()
        found = sessions.sessions_of(day, trading_day=trades(day), window=window_of(day))
        before = sessions.previous_trading_day(day, trades)
        feed = {"connected": clock.Feed("connected", True, now),
                "down": clock.Feed("backoff", False, now), "unknown": clock.Feed()}[self.feed]  # fmt: skip
        auction = frozenset({self.alert.key}) if self.case.get("cas") else frozenset()
        expiries = EXPIRIES if self.case.get("expiry_days", True) else clock.NO_EXPIRIES
        return clock.Market(sessions.day_key(day), found, sessions.day_key(before) if before else 0,
                            {}, feed, tuple(self.pauses), False, auction, expiries)  # fmt: skip

    def frame(self, step: dict, at_key: str) -> dict:
        values = self.case.get("frame", {}) | step
        at = ms(step[at_key])
        frame = {"key": self.alert.key, "ltp": values["ltp"], "ltt": at, "ltq": 1,
                 "ts_recv": ms(step["recv"]) if "recv" in step else at + 100}  # fmt: skip
        if "cp" in values:
            frame["cp"] = values["cp"]
        if "vtt" in values:
            frame["vtt"] = values["vtt"]
        if "high" in values:
            day = datetime.fromtimestamp(at / 1000, IST).date()
            if values.get("candle") == "yesterday":
                day -= timedelta(days=1)
            frame["ohlc"] = {"ts": sessions.epoch_ms(day, 0), "open": values["ltp"],
                             "high": values["high"], "low": values["low"]}  # fmt: skip
        return frame

    def tell(self, outcomes, now: int) -> None:
        market = self.market(now)
        for out in outcomes:
            if out.fire is not None:
                today = datetime.fromtimestamp(now / 1000, IST).date()
                self.told.append(f"{stamp(now)} {words.line(self.alert, out.fire, today, market.feed)}")
                self.claims.append(out.fire.claim)
            if out.status is not None:
                self.told.append(f"{stamp(now)} {out.status}: {words.status_reason(out.reason)}")
                self.alert = dataclasses.replace(self.alert, status=out.status)
            if out.note is not None:
                session = market.sessions.get(self.alert.segment)
                self.told.append(f"{stamp(now)} note: {words.time_note(out.note, session)}")

    def flush(self) -> None:
        for _, (_, state) in self.book.changed().items():
            self.saved = state

    def step(self, step: dict) -> None:
        if "tick" in step:
            frame = self.frame(step, "tick")
            now = frame["ts_recv"]
            self.tell(self.book.on_tick(frame, now, self.market(now)).outcomes, now)
        elif "clock" in step:
            moments = step["clock"]
            if isinstance(moments, str):
                moments = [moments, moments]
            for now in range(ms(moments[0]), ms(moments[1]) + 1, 1000):
                self.tell(self.book.on_clock(now, self.market(now)), now)
        elif "feed" in step:
            self.feed = "connected" if step["feed"] == "up" else step["feed"]
        elif "seed" in step:
            now = ms(step["seed"])
            self.book.seed(self.alert.id, self.frame(step, "seed"), self.market(now))
        elif "restart" in step:
            self.flush()
            start, now = ms(step["down_since"]), ms(step["restart"])
            self.pauses.append(clock.Pause(start, now, "service"))
            self.feed = step.get("feed", "unknown")
            self.book = Book()
            self.book.put(self.alert, self.saved)
        elif "edit" in step:
            when = ms(step["when"])
            params = self.row["params"] | step["edit"]
            row = spec.check(self.fields | {"params": params}, when) | {
                "id": 1, "version": self.row["version"] + 1, "status": "active",
                "updated_at": when}  # fmt: skip
            changed = spec.changes_condition(self.row, row)
            self.row, self.alert = row, spec.Alert.of(row)
            self.book.put(self.alert, State() if changed else None)
        else:
            raise AssertionError(f"unknown step {step}")
        self.flush()


@pytest.mark.parametrize("case", VECTORS["cases"], ids=[c["name"] for c in VECTORS["cases"]])
def test_vectors(case):
    world = World(case)
    for step in case["steps"]:
        world.step(step)
    assert world.told == case["told"]
    if "claims" in case:
        assert world.claims == case["claims"]


def test_a_time_alert_is_never_judged_by_a_tick_and_claims_full_mode():
    world = World(VECTORS["cases"][0])
    frame = world.frame({"tick": "2026-11-23 09:20:00", "ltp": 25901.2}, "tick")
    result = world.book.on_tick(frame, frame["ts_recv"], world.market(frame["ts_recv"]))
    assert result.outcomes == () and world.book.state(1) == State()
    assert world.book.modes() == {"NSE_INDEX|Nifty 50": "full"}  # the day candle's high and low


def test_a_key_that_loses_its_time_alerts_forgets_its_reading():
    world = World(VECTORS["cases"][0])
    frame = world.frame({"tick": "2026-11-23 09:19:59", "ltp": 25901.2}, "tick")
    world.book.on_tick(frame, frame["ts_recv"], world.market(frame["ts_recv"]))
    assert world.book._readings["NSE_INDEX|Nifty 50"].ltp == 2590120
    world.book.drop(1)
    assert world.book._readings == {} and world.book._timed == {}


def test_planned_and_judged():
    world = World(VECTORS["cases"][0])
    monday = world.market(ms("2026-11-23 08:00:00"))
    assert timed.planned(world.alert, monday) == ms("2026-11-23 09:20:00")
    assert timed.planned(world.alert, world.market(ms("2026-11-24 08:00:00"))) is None  # holiday
    assert not timed.judged(State(), monday.today, ms("2026-11-23 09:20:00"))
