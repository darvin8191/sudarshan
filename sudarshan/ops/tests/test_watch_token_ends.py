"""The Analytics Token's last day, over the watch's runs (E96, v0.31.2).

The check's levels and facts are in ``watch_vectors.json``. Here: the days are counted on India's
calendar in whole numbers, and over a fortnight of runs the owner is told three things and each
once: the warning 14 days before, the reminder 3 days before, and that a new token is in place.
Every instant is made up; no token is anywhere in these tests."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sudarshan.ops import events
from sudarshan.ops.watch import checks, run

#: 17 Aug 2027 at 10:00 in India, and 16 Aug 2028 at 10:00 there.
ENDS, LATER = 1_818_477_000, 1_850_013_000
#: Midnight in India at the start of 3 Aug 2027: 21,047 days to 17 Aug less 14, less 5 h 30 min.
AUG_3 = (21_047 - 14) * 86_400 - 19_800
READ_AT = 1_793_770_000


@pytest.mark.parametrize(
    ("written", "days"),
    [
        ("1970-01-01", 0),
        ("1970-12-31", 364),
        ("2000-02-29", 11_016),  # 30 years, 7 leap days among them, January and 28 days
        ("2000-03-01", 11_017),
        ("2027-08-17", 21_047),  # 57 years, 14 leap days, and 228 days of 2027 before it
        ("2028-02-29", 21_243),
        ("2100-03-01", 47_541),  # 2100 is not a leap year: 130 years, 32 leap days, 59 days
    ],
)
def test_a_date_is_counted_in_days_from_1970(written: str, days: int) -> None:
    assert checks._day_number(written) == days


@pytest.mark.parametrize(
    "written", ["", "2027-8-17", "27-08-17", "2027/08/17", "2027-13-01", "2027-00-10",
                "2027-08-00", "2027-08-32", "2027-08-1\u0667", "2027-08-17T10:00", None, 20270817],
)  # fmt: skip
def test_what_is_not_a_date_is_not_counted(written: object) -> None:
    assert checks._day_number(written) is None


def readings(day: int, *, state: str = "ok", ends: int | None = ENDS, changed: bool = False,
             answered: bool = True) -> dict[str, Any]:  # fmt: skip
    """One run's readings on the ``day``-th day from 3 Aug 2027 (0 is that day), at noon."""
    token: dict[str, Any] = {
        "state": state,
        "at": READ_AT,
        **({"changed": True} if changed else {}),
    }
    portfolio = {
        "state": "running",
        "portfolio_state": {
            "enabled": True,
            "analytics_token": token,
            "analytics_token_ends": ends,
        },
    }
    return {
        "now": AUG_3 + day * 86_400 + 12 * 3600,
        "ist_date": f"2027-08-{3 + day:02d}",
        "health": {"portfolio": portfolio if answered else None},
    }


def clock_of(seen: dict[str, Any]) -> Callable[[], float]:
    return lambda: float(seen["now"])


def gather_of(seen: dict[str, Any]) -> Callable[..., dict[str, Any]]:
    return lambda *args, **kwargs: seen


def one_run(settings: run.Settings, seen: dict[str, Any]) -> int:
    return run.run_once(
        settings, clock=clock_of(seen), gather=gather_of(seen), installing=bool, env={}
    )


def told(tmp_path: Path, runs: list[dict[str, Any]]) -> list[tuple[str, str, str, str]]:
    """What the watch recorded over ``runs``: each event's kind and its ``was``, ``days`` and
    ``what`` facts, for the token's check alone."""
    settings = run.Settings(tmp_path / "state", tmp_path / "app", tmp_path / "app" / ".env")
    for seen in runs:
        assert one_run(settings, seen) == 0
    return [
        (e.kind, e.fact("was"), e.fact("days"), e.fact("what"))
        for e in events.read_events(settings.spool)
        if e.fact("check") == "analytics_token"
    ]


def test_the_owner_is_told_at_14_days_at_3_days_and_when_a_new_token_is_in_place(
    tmp_path: Path,
) -> None:
    runs = [
        readings(-1),  # 2 Aug: 15 days left
        readings(0),  # 3 Aug: 14 days left, the warning
        readings(0),
        readings(5),
        readings(10),  # 13 Aug: 4 days left
        readings(11),  # 14 Aug: 3 days left, the reminder
        readings(11),
        readings(11, answered=False),  # the portfolio restarting
        readings(12),
        readings(13, state="unknown", ends=LATER, changed=True),  # a new token, not read with yet
        readings(13, ends=LATER),  # read with: accepted
        readings(14, ends=LATER),
    ]
    assert told(tmp_path, runs) == [
        ("watch_warning", "fine", "14", ""),
        ("watch_new", "", "3", "ends_soon"),
        ("watch_fine", "warning", "", ""),
    ]


def test_a_reminder_missed_by_a_look_that_could_not_read_is_given_by_the_next(
    tmp_path: Path,
) -> None:
    runs = [readings(0), readings(11, answered=False), readings(12), readings(12)]
    assert told(tmp_path, runs) == [
        ("watch_warning", "fine", "14", ""),
        ("watch_new", "", "2", "ends_soon"),
    ]


def test_a_token_first_seen_in_its_last_days_is_told_once(tmp_path: Path) -> None:
    """The release that brings this installed 2 days before the end: one warning, no reminder
    on top of it."""
    runs = [readings(12), readings(12), readings(13), readings(14)]
    assert told(tmp_path, runs) == [("watch_warning", "fine", "2", "")]


def test_a_token_with_no_ending_is_never_warned_of(tmp_path: Path) -> None:
    runs = [readings(0, ends=None), readings(11, ends=None), readings(14, ends=None)]
    assert told(tmp_path, runs) == []


def test_the_events_carry_the_instant_and_never_more_of_the_token(tmp_path: Path) -> None:
    settings = run.Settings(tmp_path / "state", tmp_path / "app", tmp_path / "app" / ".env")
    assert one_run(settings, readings(0)) == 0
    (event,) = events.read_events(settings.spool)
    assert (event.kind, event.fact("ends"), event.fact("when")) == (
        "watch_warning", str(ENDS), str(READ_AT),
    )  # fmt: skip
    assert event.at == AUG_3 + 12 * 3600
