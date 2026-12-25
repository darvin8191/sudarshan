"""List alerts' owner ops (M8.14, A5): group_add, group_edit, group_pause, group_resume and
group_delete on the desk, the fit check on both limits, groups_by_ref, the members client built
from the vault purpose, and a members route that is not there yet."""

from __future__ import annotations

import asyncio
import logging

import httpx
import pytest
from alerts_fakes import FakeOpenAlgo, ist, wait_until
from cryptography.fernet import Fernet
from groups_fakes import StubMembers, future, index, key, option, row
from market_fakes import FakeFeed, ms
from test_market_desk import closed, opened, refused, run
from test_market_group_sync import GROUP, MOVE, REF, make_group, members_of, ready
from test_market_runtime import Clock, record

from sudarshan.alerts.market import groups, runtime, spec
from sudarshan.alerts.market import members as members_mod
from sudarshan.alerts.market.members import OpenAlgoMembers
from sudarshan.autologin.handoff import NonceBook, open_sealed
from sudarshan.vault import WATCHLISTS_INTERNAL_INFO, fernet_for

DRAFT = {"ref": REF, "name": "Swing", "kind": "move", "params": MOVE, "frequency": "every_time",
         "cooldown_s": 300}  # fmt: skip
OWNER = {"principal": "owner"}
RANKED_WORDS = (
    "A ranked list changes with every read. Set the alert on a list or a built-in list instead."
)


def lists(n: int, ref: str = REF) -> dict:
    return {ref: [row(i) for i in range(1, n + 1)]}


async def add(office, **fields) -> dict:
    return await office.call("group_add", OWNER | {"group": DRAFT | fields})


def test_a_group_over_a_list_is_made_with_both_numbers_said(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            office, rt, task = await ready(settings, feed, clock, StubMembers(lists(24)))
            made = await add(office)
            assert made["fit"] == (
                "This alert needs 24 instruments and 24 alerts. In use now: 0 of 200 instruments "
                "and 0 of 500 Active alerts. It fits.")  # fmt: skip
            group = made["group"]
            assert group["members"] == 24 and group["covered"] == 24 and group["status"] == "active"
            assert group["words"]["title"] == "Swing list · Up 2% on the day"
            assert len(members_of(settings, group["id"])) == 24
            assert len(rt.book.alerts()) == 24
            state = await office.call("state", OWNER)
            assert state["groups_by_ref"] == {REF: [group["id"]]}
            assert [g["id"] for g in state["groups"]] == [group["id"]]
            assert {a["group_id"] for a in state["alerts"]} == {group["id"]}
            await closed(rt, task)

    run(scenario)


def test_the_third_group_on_a_180_symbol_list_is_refused_with_both_numbers_and_nothing_made(
    alerts, quick
):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            office, rt, task = await ready(settings, feed, clock, StubMembers(lists(180)))
            first = await add(office, name="One")
            second = await add(office, name="Two", kind="vwap", params={"direction": "above"})
            assert second["fit"].endswith("In use now: 180 of 200 instruments and 180 of 500 "
                                          "Active alerts. It fits.")  # fmt: skip
            third = await refused(add(office, name="Three", kind="day_break",
                                      params={"side": "high", "after": "09:30"}))  # fmt: skip
            assert (third.status, third.code) == (409, "limit")
            assert third.message == ("It does not fit: it needs 180 alerts and 140 of the 500 are "
                                     "free. Nothing was made.")  # fmt: skip
            assert [g["id"] for g in record(settings, "groups")] == [
                first["group"]["id"],
                second["group"]["id"],
            ]
            assert len(record(settings, "alerts")) == 360 and len(rt.book.alerts()) == 360
            await closed(rt, task)

    run(scenario)


def test_the_limit_is_checked_in_the_transaction_too(alerts, quick):
    """The early check reads the Book; a change the Book has not seen yet is caught by the
    transaction, which refuses in the same words."""

    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            office, rt, task = await ready(settings, feed, clock, StubMembers(lists(30)),
                                           SUDARSHAN_MARKET_ALERTS_MAX_ACTIVE="40")  # fmt: skip
            make_group(settings, clock, range(101, 121))  # 20 Active alerts the Book does not hold
            caught = await refused(add(office))
            assert caught.code == "limit" and caught.message == (
                "It does not fit: it needs 30 alerts and 20 of the 40 are free. Nothing was made."
            )
            assert len(record(settings, "groups")) == 1
            await closed(rt, task)

    run(scenario)


@pytest.mark.parametrize("ref", ["ranked:upstox:gainers", "ranked:x"])
def test_a_ranked_list_cannot_carry_a_group(alerts, quick, ref):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers(lists(3, ref))
            office, rt, task = await ready(settings, feed, clock, stub)
            caught = await refused(add(office, ref=ref))
            assert (caught.status, caught.code, caught.message) == (400, "invalid", RANKED_WORDS)
            other = await refused(add(office, ref="screen:4"))
            assert other.code == "invalid" and "ranked" not in other.message
            assert stub.calls == [] and record(settings, "groups") == []
            await closed(rt, task)

    run(scenario)


def test_a_price_level_is_not_offered_across_a_list(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            office, rt, task = await ready(settings, feed, clock, StubMembers(lists(3)))
            caught = await refused(add(office, kind="price",
                                       params={"op": "crosses_above", "level": "100"}))  # fmt: skip
            assert caught.field == "kind" and caught.message == groups.PRICE_LEVEL
            await closed(rt, task)

    run(scenario)


def test_a_volume_spike_on_a_list_leaves_the_indices_out_and_says_so(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers({REF: [index(), row(1), row(2), future(9)], "list:8": [index()]})
            office, rt, task = await ready(settings, feed, clock, stub)
            made = await add(office, kind="volume", params={"way": "window", "times": "4"},
                             frequency=None, cooldown_s=900)  # fmt: skip
            group = made["group"]
            assert (group["members"], group["covered"]) == (3, 3)
            assert group["left_out"] == ["Indices have no traded volume and are left out: 1."]
            assert group["words"]["title"] == "Swing list · Volume in 5 minutes 4 times the usual"
            assert group["frequency"] == "every_time"
            assert set(feed.keys.values()) == {"full"}  # the day's volume comes in full mode only
            none = await refused(add(office, ref="list:8", kind="volume", params={"way": "day"},
                                     frequency=None, cooldown_s=0))  # fmt: skip
            assert (none.status, none.field, none.message) == (400, "ref", (
                "This list holds only indices, which have no traded volume. Pick another alert or "
                "another list."))  # fmt: skip
            assert len(record(settings, "groups")) == 1
            await closed(rt, task)

    run(scenario)


OI = {"what": "change", "direction": "up", "percent": "10"}


def test_open_interest_on_a_list_follows_its_contracts_each_in_its_own_mode(alerts, quick):
    """Shares have none and are left out in words; an option is claimed in its cheaper mode, and
    an edit of the group keeps that (what a member holds of its own instrument stays)."""

    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers({REF: [row(1), row(2), future(8), option(9)], "list:8": [row(1)]})
            office, rt, task = await ready(settings, feed, clock, stub)
            made = await add(office, kind="oi", params=OI, frequency=None, cooldown_s=0)
            group = made["group"]
            assert group["params"] == OI  # nothing of one instrument on the group
            assert group["left_out"] == [
                "Only futures and options have open interest; the other rows are left out: 2."]  # fmt: skip
            modes = {"NSE_FO|8": "full", "NSE_FO|9": "option_greeks"}
            assert feed.keys == modes
            edited = await office.call("group_edit", OWNER | {
                "id": group["id"], "version": group["version"],
                "group": {"kind": "oi", "params": OI | {"percent": "5"}}})  # fmt: skip
            assert edited["group"]["params"]["percent"] == "5"
            held = {m["instrument_key"]: m["params"] for m in
                    record(settings, "group_members", group["id"])}  # fmt: skip
            assert held == {"NSE_FO|8": OI | {"percent": "5", "contract": "future"},
                            "NSE_FO|9": OI | {"percent": "5", "contract": "option"}}  # fmt: skip
            assert rt.book.modes() == modes
            none = await refused(add(office, ref="list:8", kind="oi", params=OI, frequency=None,
                                     cooldown_s=0))  # fmt: skip
            assert none.message == (
                "Only futures and options have open interest, and this list holds none. Pick "
                "another alert, or a list with contracts.")  # fmt: skip
            await closed(rt, task)

    run(scenario)


@pytest.mark.parametrize(
    ("kind", "params", "said"),
    [
        ("iv", {"op": "crosses_above", "level": "25"}, "IV crosses above 25.0%"),
        (
            "greek",
            {"greek": "delta", "op": "at_or_below", "level": "0.3"},
            "Delta is at or below 0.30",
        ),
    ],
)
def test_iv_and_delta_on_a_list_follow_its_options(alerts, quick, kind, params, said):
    """Each option against one level, in the mode that carries its Greeks; the shares, the index and
    the future are left out in words. An alert of the group fires as one set alone does."""

    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers({REF: [index(), row(1), future(7), option(8), option(9)],
                                "list:8": [row(1), future(7)]})  # fmt: skip
            office, rt, task = await ready(settings, feed, clock, stub,
                                           SUDARSHAN_FEED_IV_UNIT="fraction")  # fmt: skip
            made = await add(office, kind=kind, params=params, frequency=None, cooldown_s=0)
            group = made["group"]
            assert (group["members"], group["covered"]) == (2, 2)
            assert group["left_out"] == [
                "Only options have IV and delta; the other rows are left out: 3."]  # fmt: skip
            assert group["words"]["condition"] == said
            assert feed.keys == {"NSE_FO|8": "option_greeks", "NSE_FO|9": "option_greeks"}
            await wait_until(lambda: feed.follows("NSE_FO|9"))
            for iv, delta in ((0.24, 0.35), (0.26, 0.29)):
                await feed.tick("NSE_FO|9", 98.4, iv=iv, greeks={"delta": delta})
            await wait_until(lambda: notify.messages)
            assert "S9" in notify.messages[0]
            none = await refused(add(office, ref="list:8", kind=kind, params=params,
                                     frequency=None, cooldown_s=0))  # fmt: skip
            assert (none.status, none.field, none.message) == (400, "ref", (
                "Only options have IV and delta, and this list holds none. Pick another alert, or a "
                "list with options."))  # fmt: skip
            assert len(record(settings, "groups")) == 1
            await closed(rt, task)

    run(scenario)


def test_iv_on_a_list_waits_for_its_unit_as_one_alert_does_and_delta_does_not(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers({REF: [option(8)]})
            office, rt, task = await ready(settings, feed, clock, stub)
            no = await refused(add(office, kind="iv", params={"op": "crosses", "level": "20"},
                                   frequency=None, cooldown_s=0))  # fmt: skip
            assert (no.status, no.field, no.message) == (400, "kind", spec.IV_UNIT_NEEDED)
            assert record(settings, "groups") == []
            made = await add(office, kind="greek", params={"op": "crosses", "level": "0.5"},
                             frequency=None, cooldown_s=0)  # fmt: skip
            assert made["group"]["members"] == 1
            await closed(rt, task)

    run(scenario)


def test_the_previous_day_on_a_list_and_what_is_set_on_one_symbol_only(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers({REF: [index(), row(1)]})
            office, rt, task = await ready(settings, feed, clock, stub)
            made = await add(office, kind="prev_day", params={"what": "high"}, frequency=None,
                             cooldown_s=0)  # fmt: skip
            group = made["group"]
            assert (group["members"], group["left_out"]) == (2, [])  # an index has a high too
            assert group["words"] == {
                "title": "Swing list · Breaks the previous day's high",
                "condition": "Breaks the previous day's high",
                "meta": "Once a day · ends 20 Dec"}  # fmt: skip
            assert (group["frequency"], group["candle_min"]) == ("per_candle", 0)
            for kind, params in (
                ("indicator", {"what": "price_ema", "direction": "above", "length": 20}),
                ("position", {"side": "profit", "amount": "5000", "product": "NRML"}),
                ("pcr", {"direction": "above", "level": "1.2"}),
                ("vix_rank", {"what": "rank", "direction": "above", "level": 80}),
            ):
                no = await refused(add(office, kind=kind, params=params))
                assert (no.field, no.message) == ("kind", groups.ONE_SYMBOL)
            await closed(rt, task)

    run(scenario)


def test_the_first_of_a_lists_alerts_goes_at_once_and_the_rest_as_one_message(
        alerts, quick, monkeypatch):  # fmt: skip
    """What the form promises: "Alerts that follow within 5 minutes go as one message". The same
    list with "Each alert at once" sends each."""
    monkeypatch.setattr(runtime, "DIGEST_MINUTE_S", 0.3)  # a window of 5 minutes: 1.5 s

    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers(lists(4) | {"list:8": [row(n) for n in range(11, 14)]})
            office, rt, task = await ready(settings, feed, clock, stub)
            await add(office)
            await add(office, ref="list:8", name="Gap", delivery="each")
            for n in (1, 2, 3, 4, 11, 12, 13):  # until each key's subscription has joined
                while rt.last_frame(key(n)) is None:
                    await feed.tick(key(n), 100.0, cp=100.0)
                    await asyncio.sleep(0.02)

            async def rise(*numbers):
                for n in numbers:
                    clock.advance(0.05)
                    await feed.tick(key(n), 102.5, cp=100.0)

            await rise(1)
            await wait_until(lambda: len(notify.messages) == 1)
            assert "Alert: S1 up 2.50% on the day" in notify.messages[0]
            await rise(2, 3, 4)
            await wait_until(lambda: rt.stats["fires"] == 4)
            await asyncio.sleep(0.6)
            assert len(notify.messages) == 1  # held for the window
            await wait_until(lambda: len(notify.messages) == 2, timeout=5)
            lines = notify.messages[1].split("\n")
            assert lines[1] == "Swing list · Up 2% on the day: 3 alerts, 10:00 IST"
            assert [line.split(" up ")[0] for line in lines[2:]] == ["S2", "S3", "S4"]
            await rise(11)
            await wait_until(lambda: len(notify.messages) == 3)
            await rise(12, 13)
            await wait_until(lambda: len(notify.messages) >= 4)
            assert "list ·" not in notify.messages[3]  # as each fires, not as a digest
            await wait_until(lambda: all(
                e["deliveries"]["telegram"]["status"] == "sent"
                for e in record(settings, "events")))  # fmt: skip
            await closed(rt, task)

    run(scenario)


def test_pause_resume_edit_and_delete_apply_to_every_member_in_one_transaction(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers(lists(12))
            office, rt, task = await ready(settings, feed, clock, stub)
            made = (await add(office))["group"]
            gid = made["id"]
            ids = [m["id"] for m in record(settings, "group_members", gid)]

            paused = (await office.call("group_pause", OWNER | {"id": gid, "version": 1}))["group"]
            assert paused["status"] == "paused" and paused["version"] == 2
            rows = record(settings, "group_members", gid)
            assert {m["status"] for m in rows} == {"paused"} and len(rows) == 12
            assert {m["version"] for m in rows} == {2}  # one transaction: every member moved once
            assert all(rt.alert(i).status == "paused" for i in ids)
            again = await refused(office.call("group_pause", OWNER | {"id": gid, "version": 2}))
            assert again.code == "refused" and again.message == "This alert is already paused."

            edit = {"params": MOVE | {"percent": "3"}, "frequency": "every_time", "cooldown_s": 600,
                    "name": "Swing 3"}  # fmt: skip
            edited = (
                await office.call("group_edit", OWNER | {"id": gid, "version": 2, "group": edit})
            )["group"]
            assert edited["status"] == "paused" and edited["name"] == "Swing 3"
            assert edited["words"]["condition"] == "Up 3% on the day"
            rows = record(settings, "group_members", gid)
            assert {m["params"]["percent"] for m in rows} == {"3"}
            assert {m["cooldown_s"] for m in rows} == {600} and {m["status"] for m in rows} == {
                "paused"}  # fmt: skip
            assert all(rt.alert(m["id"]).params["percent"] == "3" for m in rows)
            stale = await refused(
                office.call("group_edit", OWNER | {"id": gid, "version": 2, "group": edit})
            )
            assert stale.code == "conflict"

            resumed = (await office.call("group_resume", OWNER | {"id": gid, "version": 3}))[
                "group"
            ]
            assert resumed["status"] == "active"
            assert {m["status"] for m in record(settings, "group_members", gid)} == {"active"}
            assert all(rt.alert(i).status == "active" for i in ids)
            await wait_until(lambda: key(1) in feed.keys)
            assert ("members", REF) in stub.calls  # a resume follows its list at once

            gone = await office.call("group_delete", OWNER | {"id": gid})
            assert gone == {"deleted": True, "alerts": 12}
            assert record(settings, "groups") == [] and record(settings, "alerts") == []
            assert rt.book.alerts() == [] and all(rt.alert(i) is None for i in ids)
            assert (await refused(office.call("group_delete", OWNER | {"id": gid}))).code == "gone"
            await closed(rt, task)

    run(scenario)


def test_a_resume_that_does_not_fit_is_refused_and_changes_nothing(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            office, rt, task = await ready(settings, feed, clock, StubMembers(lists(30)),
                                           SUDARSHAN_MARKET_ALERTS_MAX_ACTIVE="40")  # fmt: skip
            gid = (await add(office))["group"]["id"]
            await office.call("group_pause", OWNER | {"id": gid, "version": 1})
            make_group(settings, clock, range(101, 121))
            for member in record(settings, "group_members", 2):
                rt.owner_put(member)
            caught = await refused(office.call("group_resume", OWNER | {"id": gid, "version": 2}))
            assert caught.code == "limit" and caught.message.endswith("Nothing was changed.")
            assert record(settings, "group", gid)["status"] == "paused"
            assert {m["status"] for m in record(settings, "group_members", gid)} == {"paused"}
            await closed(rt, task)

    run(scenario)


def test_a_list_that_cannot_be_read_makes_nothing_and_says_so(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers(lists(5))
            office, rt, task = await ready(settings, feed, clock, stub)
            stub.down = True
            caught = await refused(add(office))
            assert (caught.status, caught.code) == (503, "not_answering")
            assert caught.message == ("The watchlist could not be read just now, so nothing was "
                                      "made. Try again in a minute.")  # fmt: skip
            stub.down, stub.state = False, "off"
            assert (await refused(add(office))).code == "off"
            stub.state = "ok"
            stub.gone.add(REF)
            assert (await refused(add(office))).code == "gone"
            assert record(settings, "groups") == []
            await closed(rt, task)

    run(scenario)


def test_the_members_client_seals_under_the_vault_purpose(monkeypatch):
    monkeypatch.setattr(members_mod.loopback, "refusal", lambda url: None)

    async def scenario():
        fernet = fernet_for("p" * 48, WATCHLISTS_INTERNAL_INFO)
        seen = []

        def handler(request: httpx.Request) -> httpx.Response:
            opened_ = open_sealed(fernet, request.content, op=request.url.params["op"],
                                  seen=NonceBook(8), max_bytes=16 * 1024)  # fmt: skip
            seen.append((request.url.params["op"], opened_.get("ref")))
            return httpx.Response(
                200,
                json={"status": "ok", "data": {"version": "v1", "rows": [], "created_at": "t1"}},
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            client_ = members_mod.OpenAlgoMembers("http://127.0.0.1:5000", client, fernet)
            answer = await client_.members(REF)
            assert answer.list_key == "t1" and seen == [("members", REF)]
            other = members_mod.OpenAlgoMembers(
                "http://127.0.0.1:5000", client, fernet_for("p" * 48, b"sudarshan/other/v1")
            )
            with pytest.raises(Exception):  # noqa: B017 - a seal under another purpose never opens
                await other.version()

    import asyncio

    asyncio.run(scenario())


def test_the_service_hands_the_runtime_a_members_fernet_under_the_watchlists_purpose():
    import inspect

    from sudarshan.alerts import service

    source = inspect.getsource(service._market_parts)
    assert "members_fernet=fernet_for(pepper, WATCHLISTS_INTERNAL_INFO)" in source


def test_a_404_from_the_members_route_leaves_the_group_quiet_with_its_words(
    alerts, quick, caplog, monkeypatch
):
    monkeypatch.setattr(members_mod.loopback, "refusal", lambda url: None)

    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            group = make_group(settings, clock, [1, 2, 3])
            office, rt, task = await ready(settings, feed, clock, StubMembers())
            seals = []

            def handler(request: httpx.Request) -> httpx.Response:
                seals.append(request.url.params["op"])
                return httpx.Response(404, text="<html>Not found</html>")

            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                fernet = fernet_for("p" * 48, WATCHLISTS_INTERNAL_INFO)
                rt.members = OpenAlgoMembers("http://127.0.0.1:5000", client, fernet)
                caplog.set_level(logging.DEBUG)
                assert await office.sync(group["id"]) is None
                assert members_of(settings, group["id"]) == ["S1", "S2", "S3"]
                state = await office.call("state", OWNER)
                [card] = state["groups"]
                assert card["follow"] == (
                    "The list could not be read just now, so this alert keeps its last 3 symbols "
                    "and asks again in a minute.")  # fmt: skip
                assert card["status"] == "active" and card["status_reason"] == ""
                office._group_next = 0
                office._group_step(rt.now_ms() + 61_000)  # the minute's check: the same, quiet
                if rt.group_task is not None:
                    await rt.group_task
                assert seals and set(seals) <= {"members", "version"}
                assert not [r for r in caplog.records if r.levelno >= logging.WARNING
                            and "list" in r.getMessage().lower()]  # fmt: skip
            await closed(rt, task)

    run(scenario)


def test_a_reused_list_id_stops_the_group_with_the_deleted_list_words(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            stub = StubMembers(lists(3))
            office, rt, task = await ready(settings, feed, clock, stub)
            made = (await add(office))["group"]
            assert record(settings, "group", made["id"])["list_key"] == "2026-10-01 09:00:00"
            stub.created[REF] = "2026-10-20 12:00:00"  # OpenAlgo gave the id to another list
            brief = await office.sync(made["id"])
            assert brief["status"] == "stopped"
            assert brief["status_reason"] == "The list Swing was deleted, so this alert stopped."
            assert {m["status"] for m in record(settings, "group_members", made["id"])} == {
                "stopped"}  # fmt: skip
            await closed(rt, task)

    run(scenario)


def test_removals_apply_even_when_the_adds_do_not_fit_and_the_sync_plans_again(alerts, quick):
    """Review L13: a plan made on stale holders must never keep an alert the owner removed."""

    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            group = make_group(settings, clock, [1, 2, 3])
            stub = StubMembers({REF: [row(1), row(4), row(5)]})  # 2, 3 removed; 4, 5 added
            office, rt, task = await ready(settings, feed, clock, stub,
                                           SUDARSHAN_MARKET_ALERTS_MAX_ACTIVE="4")  # fmt: skip
            for member in record(settings, "group_members", group["id"]):
                rt.owner_put(member)
            make_group(settings, clock, [11])  # Active alerts the Book has not seen: stale holders
            brief = await office.sync(group["id"])
            names = members_of(settings, group["id"])
            assert "S2" not in names and "S3" not in names  # removed whatever the limits said
            assert names[0] == "S1" and len(names) <= 3
            assert brief is not None
            await closed(rt, task)

    run(scenario)


def test_the_morning_sync_runs_again_once_the_master_is_loaded(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 8, 30))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            make_group(settings, clock, [1])
            stub = StubMembers({REF: [row(1)]})
            office, rt, task = await ready(settings, feed, clock, stub)
            day = ist(2026, 10, 21, 8, 30).date()
            office._group_day = None
            office._group_step(rt.now_ms())  # the morning build, before the master is loaded
            await rt.group_task
            assert stub.calls == [("members", REF)]
            stub.calls.clear()
            office._group_next = 0
            rt._master_read = (day, False)  # read before 09:00: not the day's
            office._group_step(rt.now_ms())
            assert rt.group_task.done() and stub.calls == []
            rt._master_read = (day, True)  # the day's login downloaded it; the runtime read it
            office._group_next = 10**15
            office._group_step(rt.now_ms())
            await rt.group_task
            assert stub.calls == [("members", REF)]
            stub.calls.clear()
            office._group_step(rt.now_ms())  # once only
            assert stub.calls == []
            await closed(rt, task)

    run(scenario)
