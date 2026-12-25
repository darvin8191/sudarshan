"""When past days may be asked for (history/slots.py), and the one way they are (governor.py): the
feed on this machine, as the screener, bulk, with its own key, and nothing else."""

from __future__ import annotations

import asyncio
import json
from datetime import date

import httpx
import past_fakes as pf
import pytest
from past_fakes import NIFTY, FakeFeed, Reply, governor_says, ms

from sudarshan.feed.rest import MarketHours
from sudarshan.screener.history import governor as gov
from sudarshan.screener.history.slots import CLOSED, EVENING, MORNING, Slot, slot_at, special

EXTRA = "2026-11-08 14:05-15:40\n2026-12-22 17:00-18:00\n"  # a Sunday, and a second window


@pytest.mark.parametrize(
    ("at", "slot"),
    [
        # Tuesday 22 December 2026: bulk is refused to 16:05 (F&O closes at 15:45)
        (ms(2026, 12, 21, 6, 29), None),
        (ms(2026, 12, 21, 6, 30), (MORNING, 20261218, (8, 30))),  # Monday: Friday's session
        (ms(2026, 12, 21, 8, 29), (MORNING, 20261218, (8, 30))),
        (ms(2026, 12, 21, 8, 30), None),
        (ms(2026, 12, 21, 12, 0), None),
        (ms(2026, 12, 21, 16, 9), None),
        (ms(2026, 12, 21, 16, 10), (EVENING, 20261221, (23, 0))),
        (ms(2026, 12, 21, 22, 59), (EVENING, 20261221, (23, 0))),
        (ms(2026, 12, 21, 23, 0), None),
        (ms(2026, 12, 21, 0, 30), None),
        # before 7 December 2026 the F&O close was 15:40: bulk from 16:00
        (ms(2026, 11, 24, 16, 4), None),
        (ms(2026, 11, 24, 16, 5), (EVENING, 20261124, (23, 0))),
        # a weekend, and the holiday of 25 December with the weekend behind it
        (ms(2026, 12, 19, 6, 30), (CLOSED, 20261218, (23, 0))),
        (ms(2026, 12, 20, 22, 0), (CLOSED, 20261218, (23, 0))),
        (ms(2026, 12, 27, 12, 0), (CLOSED, 20261224, (23, 0))),
        (ms(2026, 12, 28, 7, 0), (MORNING, 20261224, (8, 30))),
        # the Muhurat Sunday, 14:05 to 15:40: its bulk hours are 13:35 to 16:00
        (ms(2026, 11, 8, 10, 0), (MORNING, 20261106, (13, 35))),
        (ms(2026, 11, 8, 14, 0), None),
        (ms(2026, 11, 8, 16, 5), (EVENING, 20261108, (23, 0))),
        (ms(2026, 11, 9, 7, 0), (MORNING, 20261108, (8, 30))),
        # a second session of the same day, 17:00 to 18:00: between the two nothing is over yet
        (ms(2026, 12, 22, 16, 12), (MORNING, 20261221, (16, 30))),
        (ms(2026, 12, 22, 17, 30), None),
        (ms(2026, 12, 22, 18, 26), (EVENING, 20261222, (23, 0))),
    ],
)
def test_the_three_moments_past_days_may_be_read_in(tmp_path, at, slot):
    calendar = pf.calendar_at(tmp_path, extra=EXTRA)
    found = slot_at(at, calendar, MarketHours(calendar))
    if slot is None:
        assert found is None
        return
    kind, target, (hour, minute) = slot
    midnight = (at + 19_800_000) // 86_400_000 * 86_400_000 - 19_800_000
    assert found == Slot(kind, target, midnight + (hour * 60 + minute) * 60_000)
    assert found.final is (kind != EVENING)


@pytest.mark.parametrize(
    ("session", "is_special"),
    [(20261108, True), (20261106, False), (20261222, False), (20261107, False), (20261225, False)],
    ids=[
        "a Sunday opened",
        "a Friday",
        "a weekday with a second window",
        "a Saturday",
        "a holiday",
    ],
)
def test_a_special_session_is_one_the_extra_days_file_alone_opens(tmp_path, session, is_special):
    assert special(pf.calendar_at(tmp_path, extra=EXTRA), session) is is_special


def test_a_slot_never_meets_the_hours_bulk_is_refused_in(tmp_path):
    """Every five minutes of ten weeks, special sessions among them."""
    calendar = pf.calendar_at(tmp_path, extra=EXTRA)
    hours = MarketHours(calendar)
    for at in range(ms(2026, 11, 2), ms(2027, 1, 10), 300_000):
        found = slot_at(at, calendar, hours)
        assert found is None or (hours.end_of(at / 1000) is None and found.ends > at)


@pytest.mark.parametrize(
    ("status", "headers", "kind", "retry_ms"),
    [
        (503, {"X-Sudarshan-Reason": "off", "Retry-After": "60"}, gov.OFF, 60_000),
        (503, {"X-Sudarshan-Reason": "bulk-hours", "Retry-After": "1800"}, gov.HOURS, 1_800_000),
        (503, {"X-Sudarshan-Reason": "busy", "Retry-After": "7"}, gov.BUSY, 7_000),
        (503, {"X-Sudarshan-Reason": "rate-limited"}, gov.BUSY, 60_000),
        (503, {"X-Sudarshan-Reason": "token", "Retry-After": "60"}, gov.TOKEN, 60_000),
        (503, {"X-Sudarshan-Reason": "restarting", "Retry-After": "x"}, gov.GONE, 60_000),
        (502, {"X-Sudarshan-Reason": "too-large"}, gov.BROKEN, 60_000),
        (504, {"X-Sudarshan-Reason": "no-answer"}, gov.SILENT, 60_000),
        (403, {"X-Sudarshan-Reason": "client"}, gov.FAULT, 60_000),
        (403, {"X-Sudarshan-Reason": "not-allowed"}, gov.FAULT, 60_000),
        (400, {"X-Sudarshan-Reason": "bad-request"}, gov.FAULT, 60_000),
        (503, {"X-Sudarshan-Reason": "a new one"}, gov.SILENT, 60_000),
        (401, {}, gov.FAULT, 60_000),  # the feed's own: this service's key
        (404, {}, gov.FAULT, 60_000),
        (401, {"X-Sudarshan-Waited-Ms": "0"}, gov.TOKEN, 60_000),  # Upstox's
        (429, {"X-Sudarshan-Waited-Ms": "0"}, gov.BUSY, 60_000),
        (500, {"X-Sudarshan-Waited-Ms": "0"}, gov.SILENT, 60_000),
        (400, {"X-Sudarshan-Waited-Ms": "0"}, gov.REFUSED, 60_000),
        (404, {"X-Sudarshan-Waited-Ms": "0"}, gov.REFUSED, 60_000),
    ],
)
def test_what_an_answer_that_is_none_means(status, headers, kind, retry_ms):
    found = gov.refusal(status, httpx.Headers(headers))
    assert (found.kind, found.retry_ms, found.whole) == (kind, retry_ms, kind in gov.WHOLE)


def test_every_reason_the_governor_gives_is_known():
    """rest.py's own words: a reason added there is given a meaning here."""
    import re
    from pathlib import Path

    from sudarshan.feed import rest

    given = set(
        re.findall(r'Refused\(\s*\d+(?: if [^,]+)?, "([a-z-]+)"', Path(rest.__file__).read_text())
    )
    given |= set(re.findall(r'Refused\(504 if timed_out else 502, "([a-z-]+)"',
                            Path(rest.__file__).read_text()))  # fmt: skip
    assert given and given <= set(gov._REASONS)


def go(scenario) -> None:
    asyncio.run(asyncio.wait_for(scenario(), 60))


def test_the_one_spelling_and_who_asks(tmp_path, monkeypatch):
    """Through a proxy the environment names nothing goes, and the key file's token goes along."""
    keys = tmp_path / "keys"
    keys.mkdir()
    (keys / gov.CLIENT).write_text("k" * 43 + "\n")
    monkeypatch.setenv("SUDARSHAN_FEED_CLIENTS_DIR", str(keys))
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")

    async def scenario():
        async with FakeFeed(pf.calendar_at(tmp_path)) as feed:
            asker = gov.Governor(feed.url + "/")
            try:
                payload = await asker.days(NIFTY, date(2026, 12, 1), date(2026, 12, 22))
                assert payload["data"]["candles"][0][0] == "2026-12-22T00:00:00+05:30"
                assert len((await asker.chain(NIFTY, date(2026, 12, 24)))["data"]) == 40
                assert await asker.switched_on() is True
                feed.on = False
                assert await asker.switched_on() is False
                assert feed.asked == [
                    (NIFTY, "2026-12-01", "2026-12-22"),
                    (NIFTY, "chain", "2026-12-24"),
                ]
                sent = feed.headers[0]
                assert sent["authorization"] == "Bearer " + "k" * 43
                assert (sent["x-sudarshan-client"], sent["x-sudarshan-priority"]) == (
                    gov.CLIENT,
                    "bulk",
                )
                await feed.stop()
                assert await asker.switched_on() is None, "a feed that is away says nothing"
                with pytest.raises(gov.NoAnswer) as away:
                    await asker.days(NIFTY, date(2026, 12, 1), date(2026, 12, 22))
                assert away.value.kind == gov.GONE
            finally:
                await asker.aclose()

    go(scenario)


@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        (Reply(200, b"[" + b"1," * 2_000_000), gov.BROKEN),  # longer than any history
        (Reply(200, b'{"status"'), gov.BROKEN),
        (Reply(200, b"\xff\xfe\x00"), gov.BROKEN),
        (Reply(200, b"x" * 900, cut_at=10), gov.SILENT),
        (Reply(302, b"", {"Location": "http://127.0.0.1:1/", "X-Sudarshan-Waited-Ms": "0"}), gov.REFUSED),
        (governor_says("busy"), gov.BUSY),
    ],
    ids=["too-long", "half-json", "not-text", "cut", "redirect", "busy"],
)  # fmt: skip
def test_an_answer_that_cannot_be_used_says_why(tmp_path, reply, kind):
    async def scenario():
        async with FakeFeed(pf.calendar_at(tmp_path)) as feed:
            asker = gov.Governor(feed.url)
            feed.replies.append(reply)
            try:
                with pytest.raises(gov.NoAnswer) as found:
                    await asker.days(NIFTY, date(2026, 12, 1), date(2026, 12, 22))
                assert found.value.kind == kind
            finally:
                await asker.aclose()

    go(scenario)


def test_an_answer_that_never_ends_is_given_up(tmp_path, monkeypatch):
    monkeypatch.setattr(gov, "TOTAL_S", 0.3)

    async def scenario():
        async with FakeFeed(pf.calendar_at(tmp_path)) as feed:
            asker = gov.Governor(feed.url)
            feed.replies.append(Reply(delay_s=1.0))
            try:
                with pytest.raises(gov.NoAnswer) as found:
                    await asker.days(NIFTY, date(2026, 12, 1), date(2026, 12, 22))
                assert found.value.kind == gov.SILENT
            finally:
                await asker.aclose()

    go(scenario)


def test_the_switch_is_read_only_from_a_whole_answer(tmp_path):
    async def scenario():
        async with FakeFeed(pf.calendar_at(tmp_path)) as feed:
            asker = gov.Governor(feed.url)
            for body in ({}, {"rest": None}, {"rest": {}}, {"rest": {"enabled": "yes"}}, []):
                feed._reply = lambda *a, body=body: Reply(200, json.dumps(body).encode())
                assert await asker.switched_on() is None
            await asker.aclose()

    go(scenario)
