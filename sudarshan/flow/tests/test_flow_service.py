"""The sudarshan-flow process against its neighbours on this machine (D17): the feed's bus and claims,
the sealed API, the push, a stop and a start, the switch, and what it leaves open."""

from __future__ import annotations

import asyncio
import contextlib
import os
import socket
from datetime import date

import httpx
import pytest
from flow_ring import (
    BANKNIFTY,
    KEYS,
    MASTER,
    NIFTY,
    NIFTY_NEXT,
    WEDNESDAY,
    LocalHttp,
    Ring,
    at,
    make_master,
    picture,
    until,
)

from sudarshan.flow import contract as c
from sudarshan.flow import service as service_module
from sudarshan.flow.config import ConfigError, Settings
from sudarshan.flow.service import Service
from sudarshan.tests.fdwatch import FdWatch

CALL = {"symbol": "NIFTY29DEC2625000CE", "exchange": "NFO"}
SBIN = {"symbol": "SBIN", "exchange": "NSE"}


def run(work):
    return asyncio.run(work)


def test_it_claims_the_near_futures_in_full_and_counts_them(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            assert ring.feed.claims == {"sudarshan-flow": {NIFTY: "full", BANKNIFTY: "full"}}
            listed = await ring.data("instruments_get")
            assert [i["symbol"] for i in listed["items"]] == [
                "NIFTY29DEC26FUT", "BANKNIFTY29DEC26FUT"]  # fmt: skip
            assert [i["state"] for i in listed["items"]] == ["waiting"] * 2
            assert listed["version"] == 1 and listed["max"] == 8 and listed["items"][0]["fixed"]
            await ring.send(NIFTY, picture(at("10:00:01"), 25_000.0, 1_000))
            await ring.send(NIFTY, picture(at("10:00:02"), 25_000.0, 1_130))
            day = await ring.data("bars", {"id": "NIFTY"})
            assert day["day"] == day["today"] == "2026-12-23" and day["days"] == ["2026-12-23"]
            assert day["state"] == "counting" and day["row"] == 5 and day["before"] == 1_000
            assert day["bars"] == [[at("10:00") // 1000, 25_000.0, 25_000.0, 25_000.0, 25_000.0, 0,
                                    [[5000, 0, 130]]]]  # fmt: skip
            assert day["forming"] == at("10:00") // 1000 and day["last"] == 25_000.0
            assert day["instrument"]["expiry"] == "2026-12-29" and day["instrument"]["tick"] == 0.1

    run(work())


def test_a_page_that_is_open_is_pushed_the_forming_minute_and_nobody_else_is(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            await ring.send(NIFTY, picture(at("10:00:01"), 25_000.0, 1_000))
            await ring.send(NIFTY, picture(at("10:00:02"), 25_000.0, 1_130))
            await asyncio.sleep(0.05)
            assert ring.app.pushes == 0, "no page is open"
            said = await ring.data("watch", {"screen": "phone-1234", "id": "NIFTY"})
            assert said["lease_s"] == 30 and said["prev"] is None and len(said["bars"]) == 1
            await ring.send(NIFTY, picture(at("10:00:03"), 25_000.0, 1_195))
            await until(lambda: any(u["volume"] == 1_195 for u in ring.app.updates))
            assert ring.app.updates[-1]["bars"][-1][6] == [[5000, 0, 195]]
            before = ring.app.pushes
            for number in range(20):  # a burst goes as one push, or two
                await ring.send(NIFTY, picture(at("10:00:04") + number, 25_000.0, 1_200 + number))
            await until(lambda: ring.app.updates[-1]["volume"] == 1_219)
            assert ring.app.pushes - before <= 2
            await ring.send(BANKNIFTY, picture(at("10:00:05"), 57_000.0, 1_000))
            await ring.data("watch", {"screen": "phone-1234", "id": None})
            await ring.send(NIFTY, picture(at("10:00:06"), 25_000.0, 1_300))
            await asyncio.sleep(0.05)
            assert all(u["id"] == "NIFTY" and u["volume"] < 1_300 for u in ring.app.updates)

    run(work())


def test_a_push_that_is_not_taken_ends_nothing(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            ring.service.pusher.every_s = 0.01
            ring.app.status = 503
            await ring.data("watch", {"screen": "phone-1234", "id": "NIFTY"})
            await ring.send(NIFTY, picture(at("10:00:01"), 25_000.0, 1_000))
            await asyncio.sleep(0.05)
            ring.app.status = 200
            await ring.send(NIFTY, picture(at("10:00:02"), 25_000.0, 1_065))
            await until(lambda: ring.app.updates and ring.app.updates[-1]["volume"] == 1_065)

    run(work())


def test_a_stop_and_a_start_in_the_middle_of_a_minute(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            await ring.send(NIFTY, picture(at("10:00:01"), 25_000.0, 1_000))
            await ring.send(NIFTY, picture(at("10:00:02"), 25_000.0, 1_065))
            await ring.send(NIFTY, picture(at("10:01:02"), 25_000.0, 1_130))
            await ring.send(NIFTY, picture(at("10:01:03"), 25_000.0, 1_195))
            await ring.stop()
            await ring.feed.send(NIFTY, picture(at("10:01:10"), 25_005.0, 5_195))
            await ring.feed.send(NIFTY, picture(at("10:01:20"), 25_010.0, 9_195))
            ring.now = at("10:01:20.5")
            await ring.start()
            await until(lambda: ring.service.engine.tracks[NIFTY].count.at == at("10:01:20"))
            await ring.send(NIFTY, picture(at("10:01:21"), 25_010.0, 9_260))
            day = await ring.data("bars", {"id": "NIFTY"})
            assert day["since_ms"] == at("10:00:01") and day["before"] == 1_000
            assert day["gaps"] == [{"from_ms": at("10:01:03"), "to_ms": at("10:01:20"),
                                    "volume": 8_000, "why": "restart"}]  # fmt: skip
            assert [bar[6] for bar in day["bars"]] == [
                [[5000, 0, 65]], [[5000, 0, 130], [5002, 0, 65]]]  # fmt: skip
            counted = sum(sum(sum(cell[1:]) for cell in bar[6]) for bar in day["bars"])
            assert day["volume"] == day["before"] + counted + 8_000 == 9_260

    run(work())


def test_a_start_with_nothing_new_since_the_stop_goes_on_without_a_gap(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            await ring.send(NIFTY, picture(at("10:00:01"), 25_000.0, 1_000))
            await ring.send(NIFTY, picture(at("10:00:02"), 25_000.0, 1_065))
            await ring.restart()
            await until(lambda: ring.service.engine.tracks[NIFTY].count.broken is None)
            await ring.send(NIFTY, picture(at("10:07:00.5"), 25_000.0, 1_130))
            day = await ring.data("bars", {"id": "NIFTY"})
            assert day["gaps"] == [] and [bar[6] for bar in day["bars"]] == [[[5000, 0, 65]]] * 2

    run(work())


def test_the_owner_adds_an_option_and_a_share_and_takes_one_out(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            listed = await ring.data("instruments_set", {"version": 1, "items": [CALL, SBIN]})
            assert listed["version"] == 2
            assert [i["id"] for i in listed["items"]][2:] == ["NFO:NIFTY29DEC2625000CE", "NSE:SBIN"]
            call, share = "NSE_FO|301", "NSE_EQ|INE000A01002"  # the plain equity series
            await until(lambda: ring.feed.claims["sudarshan-flow"].keys()
                        == {NIFTY, BANKNIFTY, call, share})  # fmt: skip
            await ring.send(share, picture(at("10:00:01"), 900.0, 5_000, spread=0.05))
            await ring.send(share, picture(at("10:00:02"), 900.0, 5_010, spread=0.05))
            day = await ring.data("bars", {"id": "NSE:SBIN"})
            assert day["row"] == 0.25 and day["bars"][0][6] == [[3600, 0, 10]]
            await ring.data("instruments_set", {"version": 2, "items": [CALL]})
            await until(lambda: share not in ring.feed.claims["sudarshan-flow"])
            # what was counted stays while its days are kept, and goes on when it comes back
            day = await ring.data("bars", {"id": "NSE:SBIN"})
            assert day["bars"][0][6] == [[3600, 0, 10]] and day["state"] == "unknown"
            await ring.data("instruments_set", {"version": 3, "items": [CALL, SBIN]})
            await until(lambda: share in ring.service.feed.topics)
            await ring.send(share, picture(at("10:05:00.5"), 900.0, 8_010, spread=0.05))
            day = await ring.data("bars", {"id": "NSE:SBIN"})
            assert [(g["volume"], g["why"]) for g in day["gaps"]] == [(3_000, "let_go")]

    run(work())


@pytest.mark.parametrize(
    ("items", "code", "word"),
    [
        ([{"symbol": "NIFTY", "exchange": "NSE_INDEX"}], "refused", "index"),
        ([{"symbol": "CRUDEOIL19JAN27FUT", "exchange": "MCX"}], "refused", "exchange"),
        ([SBIN, SBIN], "refused", "twice"),
        ([{"symbol": "NIFTY29DEC26FUT", "exchange": "NFO"}], "refused", "near"),
        ([{"symbol": "NOSUCH", "exchange": "NSE"}], "refused", "not_listed"),
        ([SBIN] * 9, "refused", "full"),
        ([{"symbol": "S B", "exchange": "NSE"}], "bad_request", "bad_request"),
        (["SBIN"], "bad_request", "bad_request"),
        ("SBIN", "bad_request", "bad_request"),
    ],
)
def test_what_the_list_does_not_take(tmp_path, items, code, word):
    async def work():
        async with Ring(tmp_path) as ring:
            said = await ring.ask("instruments_set", {"version": 1, "items": items})
            assert (said["status"], said["code"], said["message"]) == ("error", code, c.WORDS[word])
            assert said["http"] == c.ERROR_STATUS[code]
            assert (await ring.data("instruments_get"))["version"] == 1

    run(work())


def test_two_screens_cannot_save_over_each_other(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            await ring.data("instruments_set", {"version": 1, "items": [SBIN]})
            said = await ring.ask("instruments_set", {"version": 1, "items": []})
            assert said["code"] == "version_conflict" and said["http"] == 409
            assert len((await ring.data("instruments_get"))["items"]) == 3

    run(work())


def test_before_the_masters_download_it_says_so_and_starts_by_itself(tmp_path):
    async def work():
        async with Ring(tmp_path, rows=()) as ring:
            listed = await ring.data("instruments_get")
            assert [i["state"] for i in listed["items"]] == ["unknown"] * 2
            said = await ring.ask("instruments_set", {"version": 1, "items": [SBIN]})
            assert (said["code"], said["message"]) == ("unavailable", c.WORDS["no_master"])
            assert ring.feed.claims == {}
            make_master(ring.db)
            await ring.service.look_up()
            await until(lambda: ring.feed.claims.get("sudarshan-flow") == {NIFTY: "full",
                                                                           BANKNIFTY: "full"})  # fmt: skip

    run(work())


def test_the_day_turns_and_the_near_future_rolls(tmp_path):
    async def work():
        tuesday, wednesday = date(2026, 12, 29), date(2026, 12, 30)
        async with Ring(tmp_path, now=at("10:00", tuesday)) as ring:
            await ring.send(NIFTY, picture(at("10:00:01", tuesday), 25_000.0, 1_000))
            await ring.send(NIFTY, picture(at("10:00:02", tuesday), 25_000.0, 1_065))
            ring.now = at("00:00:01", wednesday)
            await until(lambda: ring.service.engine.day == wednesday)
            await until(lambda: ring.feed.claims["sudarshan-flow"].keys() == {NIFTY_NEXT,
                                                                              "NSE_FO|202"})  # fmt: skip
            # before the open the page shows the last day kept, with the contract it was
            day = await ring.data("bars", {"id": "NIFTY"})
            assert day["day"] == "2026-12-29" and day["today"] == "2026-12-30"
            assert day["instrument"]["symbol"] == "NIFTY29DEC26FUT" and len(day["bars"]) == 1
            assert day["forming"] is None and day["state"] == "before"
            ring.now = at("09:15:01", wednesday)
            day = await ring.data("bars", {"id": "NIFTY"})
            assert day["day"] == "2026-12-30" and day["bars"] == [] and day["volume"] is None
            assert day["instrument"]["symbol"] == "NIFTY27JAN27FUT"
            back = await ring.data("bars", {"id": "NIFTY", "day": "2026-12-29"})
            assert back["volume"] == 1_065 and back["state"] in ("waiting", "no_feed")

    run(work())


def test_a_page_that_missed_a_minute_reads_only_what_it_lacks(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            for minute in range(4):
                await ring.send(NIFTY, picture(at(f"10:0{minute}:01"), 25_000.0, 1_000 + minute))
            whole = await ring.data("bars", {"id": "NIFTY"})
            assert [bar[0] for bar in whole["bars"]] == [at(f"10:0{m}") // 1000 for m in (1, 2, 3)]
            part = await ring.data("bars", {"id": "NIFTY", "after": at("10:02") // 1000})
            assert part["bars"] == whole["bars"][2:]
            for args in ({"after": "x"}, {"after": -5}, {"after": True}, {"day": "23-12-2026"},
                         {"day": 5}, {"id": "NOPE"}, {"id": 5}, {"id": "MCX:GOLD"}):  # fmt: skip
                said = await ring.ask("bars", {"id": "NIFTY", **args})
                assert said["code"] == "bad_request" and said["http"] == 400, args
            for args, word in (({"id": "NSE:SBIN"}, "not_followed"),
                               ({"id": "NIFTY", "day": "2026-12-22"}, "no_day")):  # fmt: skip
                said = await ring.ask("bars", args)
                assert said["code"] == "not_found" and said["message"] == c.WORDS[word]
            said = await ring.ask("watch", {"screen": "short", "id": "NIFTY"})
            assert said["code"] == "bad_request" and said["field"] == "screen"

    run(work())


def test_the_seal_is_the_only_way_in(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            said = await ring.ask("bars", {"id": "NIFTY"}, key=KEYS["push"])
            assert said["http"] == 403 and said["message"] == c.WORDS["sealed"]
            said = await ring.ask("bars", {"id": "NIFTY"}, principal="sudarshan-flow")
            assert said["http"] == 403 and said["message"] == c.WORDS["forbidden"]
            assert (await ring.ask("bars", {"id": "NIFTY"}, path="watch"))["http"] == 403
            base = f"http://127.0.0.1:{ring.service.api.port}"
            async with httpx.AsyncClient(trust_env=False) as client:
                assert (await client.get(f"{base}/v1/bars")).status_code == 405
                assert (await client.post(f"{base}/v1/nothing", content=b"x")).status_code == 404
                assert (
                    await client.post(f"{base}/v1/bars", content=b"x" * 17_000)
                ).status_code == 413
                page = {"Origin": "https://example.invalid"}
                assert (await client.get(f"{base}/health", headers=page)).status_code == 403
                from sudarshan.autologin.handoff import seal

                once = seal(KEYS["api"], "instruments_get", principal="owner", args={})
                answers = [(await client.post(f"{base}/v1/instruments_get", content=once)).status_code
                           for _ in range(2)]  # fmt: skip
                assert answers == [200, 403], "a seal opens once"

    run(work())


def test_health_says_states_and_counts_and_no_price(tmp_path):
    async def work():
        async with Ring(tmp_path) as ring:
            await ring.send(NIFTY, picture(at("10:00:01"), 25_123.0, 777_777))
            async with httpx.AsyncClient(trust_env=False) as client:
                got = await client.get(f"http://127.0.0.1:{ring.service.api.port}/health")
            health = got.json()
            assert health["service"] == "sudarshan-flow" and health["flow"] == "on"
            assert health["state"] == "running" and health["feed"] == "connected"
            assert health["states"] == {"counting": 1, "waiting": 1} and health["days_kept"] == 1
            assert health["last_picture_ms"] == at("10:00:01")
            assert "25123" not in got.text and "777777" not in got.text and "NIFTY" not in got.text

    run(work())


def test_switched_off_it_follows_nothing_lets_its_claim_go_and_says_so(tmp_path):
    async def work():
        async with Ring(tmp_path, enabled=False) as ring:
            await until(lambda: ("DELETE", "/claims/sudarshan-flow") in ring.feed.calls)
            for op in ("instruments_get", "instruments_set", "bars", "watch"):
                assert await ring.data(op) == {"enabled": False, "message": c.WORDS["off"]}
            async with httpx.AsyncClient(trust_env=False) as client:
                got = await client.get(f"http://127.0.0.1:{ring.service.api.port}/health")
            assert got.json()["flow"] == "off" and got.json()["state"] == "off"
            assert not (tmp_path / "state").exists()

    run(work())


def test_a_refused_claim_is_said_and_tried_again(tmp_path, monkeypatch):
    from sudarshan.flow import feed as feed_module

    monkeypatch.setattr(feed_module, "RETRY_S", (0.02,))

    async def work():
        async with Ring(tmp_path) as ring:
            ring.feed.refuses = (409, {"error": "over the quota"})
            ring.service.engine.keys_changed.set()
            await until(lambda: ring.service.engine.refused)
            listed = await ring.data("instruments_get")
            assert {i["state"] for i in listed["items"]} == {"refused"}
            ring.feed.refuses = None
            await until(lambda: not ring.service.engine.refused)

    run(work())


def test_a_taken_port_is_tried_again_and_never_another(tmp_path):
    async def work():
        with socket.create_server(("127.0.0.1", 0)) as other:
            port = other.getsockname()[1]
            made = Settings(enabled=False, http_port=port, state_dir=tmp_path,
                            feed_url="http://127.0.0.1:9", holidays_file=tmp_path / "none",
                            extra_days_file=tmp_path / "none")  # fmt: skip
            service = Service(made, KEYS, port_retry_s=0.02)
            task = asyncio.create_task(service.run())
            await until(lambda: service.state == "port_taken")
            other.close()
            await until(lambda: service.api.port == port)
            assert service.state == "off"
            service.stop()
            await asyncio.wait_for(task, 5)

    run(work())


def test_a_file_of_a_newer_release_keeps_it_off_with_a_sentence(tmp_path):
    import sqlite3

    state = tmp_path / "state"
    state.mkdir()
    with contextlib.closing(sqlite3.connect(state / c.DB_FILENAME)) as conn:
        conn.execute("PRAGMA user_version = 99")
        conn.commit()

    async def work():
        async with Ring(tmp_path) as ring:
            assert await ring.data("bars") == {"enabled": False, "message": c.WORDS["store_newer"]}
            assert ring.service.health()["flow"] == "off"

    run(work())


def test_a_write_that_fails_is_tried_again_whole(tmp_path, monkeypatch):
    from sudarshan.flow.store import StoreError

    monkeypatch.setattr(service_module, "SAVE_AGAIN_S", 0.02)

    async def work():
        async with Ring(tmp_path) as ring:
            store = ring.service.store
            put, fails = store.put, [True]

            def failing(writes):
                if fails[0]:
                    raise StoreError(c.WORDS["failed"], "the disk is full")
                put(writes)

            store.put = failing
            await ring.send(NIFTY, picture(at("10:00:01"), 25_000.0, 1_000))
            await ring.send(NIFTY, picture(at("10:00:02"), 25_000.0, 1_065))
            await ring.send(NIFTY, picture(at("10:01:02"), 25_000.0, 1_130))
            await asyncio.sleep(0.05)
            assert await store.call(store.load, 20261223, NIFTY) is None
            fails[0] = False
            await until(lambda: ring.service.engine.writes() == [])
            kept = await store.call(store.load, 20261223, NIFTY)
            assert [bar.buy for bar in kept.bars] == [65, 65] and kept.mark.vtt == 1_130

    run(work())


def test_the_rings_own_servers_end_a_line_on_which_nothing_was_asked():
    """A client cancelled while it connected leaves one, and the tests' stop waited for it for ever."""

    async def work():
        server = LocalHttp(lambda *_asked: (200, {}))
        port = int((await server.start()).rsplit(":", 1)[1])
        _reader, writer = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.wait_for(server.close(), 5)
        writer.close()

    run(work())


def test_nothing_is_left_open(tmp_path):
    """Files, sockets and threads: as many after ten starts and stops as after the first."""

    async def once():
        async with Ring(tmp_path) as ring:
            await ring.data("watch", {"screen": "phone-1234", "id": "NIFTY"})
            await ring.send(NIFTY, picture(at("10:00:01"), 25_000.0, 1_000))
            await ring.data("bars", {"id": "NIFTY"})

    run(once())
    watch = FdWatch()
    for _ in range(6):
        run(once())
    watch.assert_clean()


def test_the_settings(tmp_path):
    env = {"SUDARSHAN_OPENALGO_DIR": str(tmp_path), "STATE_DIRECTORY": "/var/lib/a:/var/lib/b"}
    made = Settings.from_env(env)
    assert made.enabled is False and made.http_port == 5590 and str(made.state_dir) == "/var/lib/a"
    assert made.openalgo_db == tmp_path / "db" / "openalgo.db"
    assert Settings.from_env({**env, c.SWITCH_ENV: "on"}).enabled is True
    for name, value in ((c.SWITCH_ENV, "yess"), ("SUDARSHAN_FLOW_HTTP_PORT", "0"),
                        ("SUDARSHAN_FLOW_FEED_URL", "http://192.0.2.1:5580"),
                        ("SUDARSHAN_FLOW_OPENALGO_URL", "https://127.0.0.1"),
                        ("SUDARSHAN_FLOW_FEED_ZMQ", "tcp://192.0.2.1:5581")):  # fmt: skip
        with pytest.raises(ConfigError) as refused:
            Settings.from_env({**env, name: value})
        assert name in str(refused.value)


def test_the_masters_own_kinds(tmp_path):
    from sudarshan.flow.master import Master, MasterUnavailable

    master = Master(make_master(tmp_path / "m.db", MASTER))
    near = master.near_futures(WEDNESDAY)
    assert {name: each.symbol for name, each in near.items()} == {
        "NIFTY": "NIFTY29DEC26FUT", "BANKNIFTY": "BANKNIFTY29DEC26FUT"}  # fmt: skip
    assert near["NIFTY"].tick == 10 and near["BANKNIFTY"].lot == 30
    assert master.near_futures(date(2026, 12, 29))["NIFTY"].symbol == "NIFTY29DEC26FUT"
    assert master.near_futures(date(2026, 12, 30))["NIFTY"].symbol == "NIFTY27JAN27FUT"
    assert master.find("SBIN", "NSE").key == "NSE_EQ|INE000A01002"
    assert master.find("NIFTY29DEC2625000CE", "NFO").kind == "option"
    assert master.find("NOSUCH", "NSE") is None
    with pytest.raises(MasterUnavailable):
        master.find("NOSUCH", "BFO")  # nothing of that exchange at all: it is being filled
    with pytest.raises(MasterUnavailable):
        Master(tmp_path / "none.db").near_futures(WEDNESDAY)
    assert not os.path.exists(tmp_path / "none.db")
