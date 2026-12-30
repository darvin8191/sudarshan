"""The API's ops (SV7) end to end: a real store and a real listener, every op of the contract
reached through a sealed request, refusals in the owner's words with the contract's codes."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from sudarshan.autologin.handoff import seal
from sudarshan.screener import contract, spec
from sudarshan.screener import scheduler as sch
from sudarshan.screener import store as store_module
from sudarshan.screener.ops import REGISTRY
from sudarshan.screener.runs import Judged, Member, record
from sudarshan.screener.service import Service, close_store, open_store
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.screener.tests.test_screener_runs import NOW, SESSION, SESSIONS, SPEC, due_for
from sudarshan.screener.tests.test_screener_service import FERNET, free_port, settings_for, until
from sudarshan.screener.types import HIT, MISS, NOT_CHECKED, Outcome, Why

HOLIDAYS = Path(__file__).resolve().parents[3] / "sudarshan/ops/deploy"


class Client:
    def __init__(self, base: str):
        self.base = base

    async def op(self, name: str, **args):
        blob = seal(FERNET, name, principal="owner", args=args)
        async with httpx.AsyncClient(trust_env=False) as client:
            answer = await client.post(f"{self.base}/v1/{name}", content=blob, timeout=10)
        return answer.status_code, answer.json()


async def served(tmp_path):
    port = free_port()
    settings = settings_for(
        port,
        SUDARSHAN_SCREENER_STATE_DIR=str(tmp_path),
        SUDARSHAN_NSE_HOLIDAYS_FILE=str(tmp_path / "none-holidays.txt"),
        SUDARSHAN_NSE_EXTRA_DAYS_FILE=str(tmp_path / "none-extra.txt"),
    )
    svc = Service(settings, FERNET, jobs={})
    svc.clock = lambda: NOW
    task = asyncio.create_task(svc.run())
    await until(lambda: svc.state == "running")
    return svc, task, Client(f"http://127.0.0.1:{port}")


def test_every_contract_op_is_registered():
    assert set(REGISTRY) == {*contract.OP_NAMES, *contract.ALERTS_OPS}
    # the market alerts' own read is no op of the owner's, so no route of the bridge reaches it (D9)
    assert not set(contract.ALERTS_OPS) & {op.name for op in contract.OPS}


def test_screens_are_created_edited_paused_and_deleted_with_versions(tmp_path):
    async def scenario():
        svc, task, client = await served(tmp_path)
        try:
            status, body = await client.op("state")
            assert (
                status == 200 and body["data"]["screens"] == [] and body["data"]["enabled"] is True
            )
            assert body["data"]["limits"] == {"active": 12, "active_used": 0, "max_keys": 320}
            engine = body["data"]["engine"]
            assert engine["line"].startswith(
                ("Market closed", "Real-time", "Waiting", "Not checking")
            )
            assert engine["real_time"] is False and body["data"]["last_run_id"] == 0
            assert body["data"]["server_time"] == NOW

            status, body = await client.op("create", spec=SPEC, request_id="r1")
            assert status == 200, body
            made = body["data"]
            assert (
                made["name"] == "Above hundred"
                and made["version"] == 1
                and made["status"] == "active"
            )
            assert made["where"] and made["alerts"] == "Alerts on" and made["list_id"] == 7
            assert made["matches"] == 0 and made["entered_today"] == 0 and made["last_run_id"] == 0
            assert made["status_reason"] is None and made["target_name"] is None
            status, again = await client.op("create", spec=SPEC, request_id="r1")
            assert again["data"]["id"] == made["id"], "a retried create returns the same screen"

            bad = {
                **SPEC,
                "where": {
                    "id": "c1",
                    "left": {"field": "close", "tf": 15},
                    "op": "gt",
                    "right": {"num": "abc"},
                },
            }
            status, body = await client.op("create", spec=bad)
            assert status == 422 and body["error"]["code"] == "refused"
            assert body["error"]["field"] == "c1.right" and body["error"]["message"].endswith(".")

            status, body = await client.op("update", id=made["id"], version=1, action="pause")
            assert (
                status == 200
                and body["data"]["status"] == "paused"
                and body["data"]["version"] == 2
            )
            status, body = await client.op("update", id=made["id"], version=1, action="resume")
            assert status == 409 and body["error"]["code"] == "version_conflict"
            assert "another screen" in body["error"]["message"]
            status, body = await client.op("update", id=made["id"], version=2, action="alerts_off")
            assert (
                status == 200
                and body["data"]["alerts_paused"] is True
                and body["data"]["version"] == 3
            )
            edited = {**SPEC, "name": "Renamed"}
            status, body = await client.op(
                "update", id=made["id"], version=3, action="edit", spec=edited
            )
            assert (
                status == 200 and body["data"]["name"] == "Renamed" and body["data"]["version"] == 4
            )
            status, body = await client.op("update", id=made["id"], version=4, action="explode")
            assert status == 400

            status, body = await client.op("delete", id=made["id"])
            assert status == 200 and body["data"]["deleted"] == made["id"]
            status, body = await client.op("results", id=made["id"])
            assert status == 404 and body["error"]["code"] == "not_found"
            status, body = await client.op("delete", id=made["id"])
            assert status == 404
        finally:
            svc.stop()
            await asyncio.wait_for(task, 5)

    asyncio.run(scenario())


def test_the_intraday_screen_limit_is_refused_in_words_and_after_close_is_free(tmp_path):
    async def scenario():
        svc, task, client = await served(tmp_path)
        try:
            for n in range(12):
                status, body = await client.op("create", spec={**SPEC, "name": f"S{n}"})
                assert status == 200, body
            status, body = await client.op("create", spec={**SPEC, "name": "one more"})
            assert status == 422 and "Up to 12 screens" in body["error"]["message"]
            eod = {**SPEC, "name": "EOD", "run": {"on": "after_close"},
                   "where": {"id": "c1", "left": {"field": "close", "tf": "D"}, "op": "gt", "right": {"num": "100"}},
                   "rank": {"by": {"field": "close", "tf": "D"}, "order": "desc"}}  # fmt: skip
            status, body = await client.op("create", spec=eod)
            assert status == 200, body
            status, body = await client.op(
                "create", spec={**SPEC, "name": "paused one"}, status="paused"
            )
            assert status == 200 and body["data"]["status"] == "paused"
            status, body = await client.op("today")
            assert status == 200 and body["data"]["screens"] == [] and body["data"]["recent"] == []
            status, body = await client.op("state")
            assert body["data"]["limits"]["active_used"] == 12
        finally:
            svc.stop()
            await asyncio.wait_for(task, 5)

    asyncio.run(scenario())


def test_results_runs_run_since_membership_and_pins_read_a_recorded_run(tmp_path):
    async def scenario():
        svc, task, client = await served(tmp_path)
        try:
            status, body = await client.op("create", spec=SPEC)
            screen = body["data"]
            judged = [
                Judged(Member("NSE_EQ|A", "AAA", "NSE", "NSE_EQ"), Outcome(HIT, values={"c1": {"l": "120.00", "r": "100.00", "forming": False}}, rank=12000), (12000, 9000)),
                Judged(Member("NSE_EQ|B", "BBB", "NSE", "NSE_EQ"), Outcome(MISS), (9000, 9000)),
                Judged(Member("NSE_EQ|C", "CCC", "NSE", "NSE_EQ"), Outcome(NOT_CHECKED, (Why("no_feed"),)), (None, None)),
            ]  # fmt: skip
            due = due_for(screen, 3)
            report = svc.store.write(
                OWNER,
                lambda tx: record(
                    tx, tx.screen(screen["id"]), tx.state(screen["id"]), due, judged, NOW
                ),
            )
            assert report.status == "done"

            status, body = await client.op("results", id=screen["id"])
            data = body["data"]
            assert data["screen_id"] == screen["id"]
            assert data["run"]["id"] == report.run_id and data["run"]["matches"] == 1
            assert data["run"]["candle"] == "10:00 to 10:15" and data["run"]["marks"] == []
            assert [r["symbol"] for r in data["rows"]] == ["AAA"]
            row = data["rows"][0]
            assert row["rank"] == 1 and row["values"] == "Close 120.00" and row["ltp"] == 12000
            assert row["change_pct"] == 33.33 and row["member_id"] is not None
            assert row["forming"] is False
            assert row["chip"]["icon"] and row["chip"]["text"], "always an icon and a word"
            assert data["not_checked"] == {
                "count": 1,
                "reasons": ["Not checked: no price from Upstox yet"],
                "groups": [
                    {
                        "reason": "Not checked: no price from Upstox yet",
                        "count": 1,
                        "symbols": ["CCC"],
                    }
                ],
            }

            status, body = await client.op("state")
            card = body["data"]["screens"][0]
            assert card["matches"] == 1 and card["entered_today"] == 1
            assert card["last_run_id"] == report.run_id
            assert body["data"]["last_run_id"] == report.run_id

            status, body = await client.op("runs", id=screen["id"], limit=10)
            assert [r["id"] for r in body["data"]["runs"]] == [report.run_id]
            assert body["data"]["more"] is False
            status, body = await client.op("run", id=report.run_id)
            assert (
                body["data"]["values_note"] is None and body["data"]["run"]["id"] == report.run_id
            )
            assert body["data"]["rows"][0]["symbol"] == "AAA"
            status, body = await client.op("run", id=999)
            assert status == 404 and "history" in body["error"]["message"]
            status, body = await client.op("runs_since", after=0)
            assert [r["id"] for r in body["data"]["runs"]] == [report.run_id]
            status, body = await client.op("today")
            assert body["data"]["screens"] == [
                {
                    "id": screen["id"],
                    "name": "Above hundred",
                    "entered": 1,
                    "exited": 0,
                    "matches": 1,
                }
            ]
            assert body["data"]["recent"][0]["symbol"] == "AAA"
            assert body["data"]["recent"][0]["kind"] == "entered"

            status, body = await client.op("membership", list=7)
            member = body["data"]["rows"][0]
            assert (
                member["symbol"] == "AAA" and member["pinned"] is False and member["chip"]["kind"]
            )
            status, body = await client.op(
                "membership_update", id=member["id"], version=member["version"], action="pin"
            )
            assert status == 200 and body["data"]["pinned"] is True and body["data"]["chip"]
            status, body = await client.op(
                "membership_update", id=member["id"], version=member["version"], action="unpin"
            )
            assert status == 409
            status, body = await client.op(
                "membership_update",
                id=member["id"],
                version=member["version"] + 1,
                action="dismiss",
            )
            assert status == 200 and body["data"]["status"] == "dismissed"
            status, body = await client.op(
                "membership_update", id=member["id"], version=member["version"] + 2, action="pin"
            )
            assert status == 422 and body["error"]["message"].endswith(".")
            status, body = await client.op(
                "membership_update",
                id=member["id"],
                version=member["version"] + 2,
                action="restore",
            )
            assert status == 200 and body["data"]["status"] == "exited"
            status, body = await client.op("membership")
            assert status == 400
            pending = svc.store.read(OWNER, lambda tx: [r["kind"] for r in tx.outbox_due(NOW)])
            assert pending.count("list_sync") == 1, "owner moves coalesce into one list sync"

            status, body = await client.op("presets")
            cards = body["data"]["presets"]
            assert len(cards) >= 8 and all(c["name"] for c in cards)
            status, body = await client.op("universes")
            kinds = {u["kind"] for u in body["data"]["universes"]}
            assert "fno_stocks" in kinds and "watchlist" not in kinds
            # only the NIFTY lists this release carries a file for are offered (v0.21.0)
            lists = {u["id"] for u in body["data"]["universes"] if u["kind"] == "index_list"}
            assert lists == {"NIFTY50", "NIFTYBANK"}
            status, body = await client.op("preview", spec=SPEC)
            assert status == 200 and body["data"]["count"] == 0 and body["data"]["label"]
            # the stored form comes back (D35): what a builder is filled in from, never the raw text
            assert body["data"]["spec"] == spec.check(SPEC)
            status, body = await client.op("preview", screen_id=screen["id"])
            assert status == 200 and body["data"]["needs"]
            assert body["data"]["spec"] == screen["spec"]
            status, body = await client.op("preview", screen_id=999)
            assert status == 404
        finally:
            svc.stop()
            await asyncio.wait_for(task, 5)

    asyncio.run(scenario())


def test_resume_and_edit_keep_to_the_active_screen_limit(tmp_path):
    """Create refused a thirteenth screen checking during the day; resume and an edit to a
    during-the-day run did not (release review MEDIUM-8)."""
    svc = Service(
        settings_for(
            1, SUDARSHAN_SCREENER_STATE_DIR=str(tmp_path), SUDARSHAN_SCREENER_MAX_ACTIVE="2"
        ),
        FERNET,
        jobs={},
    )
    svc.store = ScreenerStore(tmp_path / "screener.db")
    svc.clock = lambda: NOW

    def call(op, **args):
        return asyncio.run(REGISTRY[op](svc, args))

    try:
        made = [call("create", spec={**SPEC, "name": f"S{n}"}, status="paused") for n in range(3)]
        answers = []
        for row in made:
            try:
                answers.append(
                    call("update", id=row["id"], version=row["version"], action="resume")["status"]
                )
            except Exception as exc:  # noqa: BLE001
                answers.append(getattr(exc, "code", type(exc).__name__))
        active = [
            r for r in svc.store.read(OWNER, lambda tx: tx.screens()) if r["status"] == "active"
        ]
        assert len(active) <= 2, f"resume does not keep to the limit: {answers}"
        assert answers == ["active", "active", "refused"]
        # an after-close screen may run beside them; turning it into a during-the-day one may not
        day_close = {"field": "close", "tf": "D"}
        late = call("create", spec={
            **SPEC, "name": "Late", "run": {"on": "after_close"},
            "where": {"id": "c1", "left": day_close, "op": "gt", "right": {"num": "100"}},
            "rank": {"by": day_close, "order": "desc"},
        })  # fmt: skip
        try:
            call("update", id=late["id"], version=late["version"], action="edit", spec=SPEC)
        except Exception as exc:  # noqa: BLE001
            assert getattr(exc, "code", None) == "refused"
        else:
            raise AssertionError("an edit to a during-the-day run passed the limit")
        # an edit of a screen already counted is not refused
        first = svc.store.read(OWNER, lambda tx: tx.screen(made[0]["id"]))
        edited = call(
            "update", id=first["id"], version=first["version"], action="edit",
            spec={**SPEC, "name": "Renamed"},
        )  # fmt: skip
        assert edited["name"] == "Renamed"
    finally:
        svc.store.close()
        store_module.stop()


class EngineFacts:
    """The live source's engine facts (runtime.LiveSource.engine_facts), set by the test."""

    def __init__(self, feed="ok", trading=True):
        self.feed, self.trading = feed, trading

    def engine_facts(self, now):
        return {"master_ready": True, "trading": self.trading, "feed": self.feed,
                "feed_since": None, "loading": 0, "total": 3, "without_prices": 0}  # fmt: skip


def test_the_engine_line_with_the_live_source_names_the_next_check(tmp_path):
    """Release review MEDIUM-3: with the live source the line never carried next_at, so "next
    check 10:45" and "Market closed · next check Mon 09:30" were never shown."""
    from sudarshan.screener import screen_ops

    svc = Service(
        settings_for(1, SUDARSHAN_SCREENER_STATE_DIR=str(tmp_path),
                     SUDARSHAN_NSE_HOLIDAYS_FILE=str(tmp_path / "none-holidays.txt"),
                     SUDARSHAN_NSE_EXTRA_DAYS_FILE=str(tmp_path / "none-extra.txt")),
        FERNET, jobs={},
    )  # fmt: skip
    svc.parts["engine"] = EngineFacts()
    active = [screen_ops.sched_screen({"id": 1, "version": 1, "spec": spec.check(SPEC)})]
    line = screen_ops.engine_line(svc, NOW, active, SESSIONS)  # Wednesday 10:15:05
    assert line["next_at"] is not None, "the live engine line never carries next_at"
    assert line["line"] == "Real-time · next check 10:30"
    saturday = NOW + 3 * 86_400_000
    svc.parts["engine"] = EngineFacts(trading=False)
    closed = screen_ops.engine_line(svc, saturday, active)
    assert closed["line"] == "Market closed · next check Mon 09:30"


def test_the_engine_line_is_pushed_to_an_open_page_when_it_changes(tmp_path):
    """The page reads the state on open and on reconnect only: the line is pushed as it changes,
    so it never stays "Real-time" after the feed stops."""
    from sudarshan.screener import contract, screen_ops

    svc = Service(
        settings_for(1, SUDARSHAN_SCREENER_STATE_DIR=str(tmp_path),
                     SUDARSHAN_NSE_HOLIDAYS_FILE=str(tmp_path / "none-holidays.txt"),
                     SUDARSHAN_NSE_EXTRA_DAYS_FILE=str(tmp_path / "none-extra.txt")),
        FERNET, jobs={},
    )  # fmt: skip
    svc.store = ScreenerStore(tmp_path / "screener.db")
    svc.clock = lambda: NOW
    facts = svc.parts["engine"] = EngineFacts()
    try:
        svc.store.write(OWNER, lambda tx: tx.screen_insert("S", spec.check(SPEC), "active", NOW))
        last = screen_ops.engine_push(svc, None)
        last = screen_ops.engine_push(svc, last)  # nothing changed: nothing more
        facts.feed = "reconnecting"
        last = screen_ops.engine_push(svc, last)
        pushes = svc.store.read(OWNER, lambda tx: tx.outbox_due(NOW + 1, 10))
        states = [
            p["payload"] for p in pushes if p["payload"].get("_event") == contract.EVENT_STATE
        ]
        assert [s["engine"]["state"] for s in states] == ["feed_down"], (
            "the engine line is never pushed to the page"
        )
        assert states[0]["engine"]["line"].startswith(
            "Not checking · the price feed is reconnecting"
        )
        assert states[0]["screens"] == [] and states[0]["removed"] == []
    finally:
        svc.store.close()
        store_module.stop()
