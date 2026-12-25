"""The process sudarshan-bracket, whole, against fakes on this machine (``bracket_ring.py``): what
it opens and closes, a watch from the sheet to the exit, a restart in each state, and what it does
when its record, its port or a neighbour is not as it should be (README.md's table)."""

from __future__ import annotations

import asyncio
import socket
import sqlite3
import threading

import pytest

from sudarshan.bracket import contract as c
from sudarshan.bracket import engine as engine_module
from sudarshan.bracket import orders as orders_module
from sudarshan.bracket import service as service_module
from sudarshan.bracket.tests.bracket_ring import Ring, until
from sudarshan.bracket.tests.bracket_world import CE, KEY, Books
from sudarshan.bracket.words import REFUSALS
from sudarshan.tests.fdwatch import FdWatch


@pytest.fixture(autouse=True)
def _soon(monkeypatch):
    """The waits that are only patience are short here; the ones that decide are not touched."""
    monkeypatch.setattr(service_module, "BEAT_S", 0.02)
    monkeypatch.setattr(service_module, "STOP_GRACE_S", 0.3)
    monkeypatch.setattr(engine_module, "AFTER_EXIT_S", (0.1,))
    monkeypatch.setattr(engine_module, "EVENT_SETTLE_S", 0.05)
    monkeypatch.setattr(orders_module, "IDLE_S", 0.05)


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 60))


# ---- switched off --------------------------------------------------------------------------------
def test_s1_switched_off_it_opens_no_record_follows_nothing_and_asks_nobody(tmp_path):
    async def case():
        async with Ring(tmp_path) as ring:
            service = await ring.start("off")
            await until(lambda: ("DELETE", "/claims/sudarshan-protect") in ring.feed.calls)
            for op in ("state", "set", "change", "remove"):
                answer = (await ring.ask(op)).json()
                assert answer["data"] == {"enabled": False, "message": REFUSALS["off"]}
            health = await ring.health()
            assert (health["watch"], health["state"]) == ("off", "running")
            assert (service.store, service.engine, service.gateway, service.feed) == (None,) * 4
            await ring.stop()
            assert ring.openalgo.asked == [] and ring.proxy.heard == [] and ring.told == []
            assert {method for method, _ in ring.feed.calls} == {"DELETE"}
        assert not (tmp_path / "state").exists(), "no folder and no file is made"

    run(case())


# ---- one watch, whole ----------------------------------------------------------------------------
def test_l1_a_stop_set_on_the_sheet_closes_the_position_once(tmp_path):
    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            shown = await ring.set(stop=90, target=140)
            assert (shown["stop"], shown["target"], shown["state"]) == (90, 140, "watching")
            await until(lambda: ring.feed.claims == {"sudarshan-protect": {KEY: "ltpc"}})
            assert (await ring.watching())["status"]["text"].startswith(
                "The server is watching. Last price "
            )
            await until(lambda: ring.service.engine.orders_up)
            assert ring.proxy.heard[0] == {"action": "authenticate", "api_key": "a made-up key"}
            await ring.feed.price(KEY, 95)
            await ring.feed.price(KEY + "7", 10)  # another contract whose key begins the same
            await asyncio.sleep(0.1)
            assert ring.books.exits == []
            for price in (89.5, 88, 80, 60):
                await ring.feed.price(KEY, price)
            await until(lambda: ring.books.exits)
            await ring.proxy.order(orderid="1", exchange="NFO", symbol=CE, order_status="complete",
                                   filled_quantity=65)  # fmt: skip
            await until(lambda: any("closed the position" in text for text in ring.told))
            assert [(e["leg"], e["price"], e["quantity"]) for e in ring.books.exits] == [
                ("stop", 89.5, 65)
            ]
            state = await ring.state()
            assert state["watches"] == [] and state["ended"][0]["ended"]["code"] == "done"
            await until(lambda: ring.feed.claims == {})
            assert "stop reached" in ring.told[0] and CE not in "".join(ring.told)

    run(case())


def test_l12_a_trail_that_moved_the_stop_is_kept_across_a_stop_and_a_start(tmp_path):
    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            trail = {
                "gap_value": 10,
                "gap_unit": "points",
                "start_value": 5,
                "start_unit": "points",
            }
            await ring.set(stop=90, trail=trail)
            await ring.watching()
            await ring.feed.price(KEY, 130)
            await until(lambda: ring.service.engine.open and next(
                iter(ring.service.engine.open.values())).record.stop_now == 120)  # fmt: skip
            await ring.stop()
            await ring.start()
            ring.books.price = 125
            shown = await ring.watching()
            assert (shown["stop_now"], shown["best"], shown["trailing"]) == (120, 130, True)
            await ring.feed.price(KEY, 119.9)
            await until(lambda: ring.books.exits)
            assert ring.books.exits[0]["leg"] == "trail"

    run(case())


def test_r9_a_beat_that_keeps_failing_is_logged_once_and_the_prices_are_judged(tmp_path, caplog):
    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            await ring.set(stop=90)
            await ring.watching()

            def broken(*_args):
                raise RuntimeError("nobody planned for this")

            ring.service.engine._tell_cannot = broken  # the beat's last step
            await asyncio.sleep(0.4)  # twenty beats here; two a second on the server
            await ring.feed.price(KEY, 89.5)
            await until(lambda: ring.books.exits)

    run(case())
    failed = [r for r in caplog.records if "a beat of the server watch failed" in r.message]
    assert len(failed) == 1 and failed[0].exc_info


# ---- a restart in each state ---------------------------------------------------------------------
def test_r4_after_a_restart_the_books_are_read_before_a_price_is_judged(tmp_path):
    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            await ring.set(stop=90)
            await ring.watching()
            await ring.crash()
            ring.openalgo.asked.clear()
            ring.books.look_gate = asyncio.Event()
            ring.feed.stands = {KEY: {"ltp": 80, "ltt": ring.books.session["end_ms"] - 3_600_000}}
            await ring.start()
            await until(lambda: "look" in ring.openalgo.asked)
            await ring.feed.price(KEY, 80)  # past the stop, while the books are being read
            await asyncio.sleep(0.2)
            assert ring.books.exits == []
            assert (await ring.state())["watches"][0]["status"]["code"] == "checking"
            ring.books.look_gate.set()
            await until(lambda: ring.books.exits)
            assert len(ring.books.exits) == 1

    run(case())


@pytest.mark.parametrize("filled", [True, False])
def test_r5_a_restart_with_an_exit_on_its_way_never_repeats_it_blindly(tmp_path, filled,
                                                                       monkeypatch):  # fmt: skip
    monkeypatch.setattr(engine_module, "MAYBE_AT_LEAST_MS", 300)

    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            await ring.set(stop=90)
            await ring.watching()
            ring.books.exit_gate = asyncio.Event()  # the answer never comes
            await ring.feed.price(KEY, 89)
            await until(lambda: ring.books.exits)
            await ring.crash()
            ring.books.held = 0 if filled else 65
            ring.books.busy = None if filled else "an exit is on its way"
            await ring.start()
            for _ in range(10):
                await ring.feed.price(KEY, 85)
                await asyncio.sleep(0.05)
            assert len(ring.books.exits) == 1, "asked once, before the restart"
            if filled:
                await until(lambda: any("Nothing is held any more" in text for text in ring.told))
                return
            assert (await ring.state())["watches"][0]["status"]["code"] == "unconfirmed"
            ring.books.busy = None  # the order ended without a fill: the position is open again
            ring.books.exit_gate = None
            await until(lambda: any("exit did not close it" in text for text in ring.told))
            said = next(text for text in ring.told if "exit did not close it" in text)
            assert "that was not confirmed" in said and "took the exit order" not in said

    run(case())


def test_r6_after_a_refusal_and_a_restart_it_is_watching_again(tmp_path):
    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            await ring.set(stop=90)
            await ring.watching()
            ring.books.outcomes = [{"outcome": c.REFUSED, "message": "Margin is short."}]
            await ring.feed.price(KEY, 89)
            await until(lambda: any("Margin is short." in text for text in ring.told))
            await ring.stop()
            await ring.start()
            ring.books.price = 95
            assert (await ring.watching())["state"] == "watching"
            await ring.feed.price(KEY, 89)
            await until(lambda: len(ring.books.exits) == 2)

    run(case())


# ---- the setting changes while positions are watched ---------------------------------------------
def test_m4_a_start_with_the_setting_lowered_lets_them_go_once(tmp_path):
    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            await ring.set(stop=90)
            await ring.watching()
            await ring.stop()
            await ring.start("off")
            await until(lambda: ring.told)
            assert len(ring.told) == 1 and "switched off" in ring.told[0]
            assert (await ring.ask("state")).json()["data"]["enabled"] is False
            await ring.stop()
            await ring.start("off")
            await asyncio.sleep(0.2)
            await ring.stop()
            assert len(ring.told) == 1, "told once"
            await ring.start("on")
            assert (await ring.state())["watches"] == [], "the old levels never come back"

    run(case())


# ---- what is not as it should be -----------------------------------------------------------------
@pytest.mark.parametrize("wrong", ["newer", "broken", "folder"])
def test_r8_a_record_that_will_not_open_keeps_the_watch_off_and_says_so(tmp_path, wrong):
    path = tmp_path / "state" / c.DB_FILENAME
    path.parent.mkdir()
    if wrong == "newer":
        made = sqlite3.connect(path)
        made.execute("PRAGMA user_version = 99")
        made.commit()
        made.close()
    elif wrong == "broken":
        path.write_bytes(b"this is not a database" * 400)
    else:
        path.mkdir()
    said = REFUSALS["store_newer" if wrong == "newer" else "store_failed"]

    async def case():
        async with Ring(tmp_path) as ring:
            service = await ring.start()
            assert (await ring.ask("state")).json()["data"] == {"enabled": False, "message": said}
            health = await ring.health()
            assert health["watch"] == "off" and health["watch_state"]["reason"] == said
            await until(lambda: ring.told)
            assert ring.told == [f"Server watch: NOT watching\n{said}"]
            assert service.engine is None and ring.openalgo.asked == []

    run(case())


def test_a_taken_port_does_not_stop_the_watching(tmp_path, caplog):
    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            await ring.set(stop=90)
            await ring.stop()
            holder = socket.socket()
            holder.bind(("127.0.0.1", 0))
            holder.listen()
            port = holder.getsockname()[1]
            real = Ring.start

            async def start_on(stage="on"):
                service_module_settings = service_module.Service.__init__

                def with_port(self, settings, keys, **parts):
                    object.__setattr__(settings, "http_port", port)
                    service_module_settings(self, settings, keys, **parts)

                service_module.Service.__init__ = with_port
                try:
                    return await real(ring, stage)
                finally:
                    service_module.Service.__init__ = service_module_settings

            service = await start_on()
            assert service.state == "port_taken"
            await until(lambda: service.engine is not None and service.engine._feed_ok())
            await until(lambda: ring.feed.claims.get("sudarshan-protect") == {KEY: "ltpc"})
            for _ in range(20):
                await ring.feed.price(KEY, 89)
                await asyncio.sleep(0.05)
                if ring.books.exits:
                    break
            assert len(ring.books.exits) == 1, "watched without its own API"
            holder.close()
            await until(lambda: service.state == "running")
            assert service.api.port == port

    run(case())
    told = [r.message for r in caplog.records if r.levelname == "ERROR" and "taken" in r.message]
    assert len(told) == 1 and "tries again every minute" in told[0]


def test_w4_openalgo_gone_is_said_and_an_exit_is_tried_again(tmp_path, monkeypatch):
    monkeypatch.setattr(engine_module, "RETRY_S", (0.1,))
    monkeypatch.setattr(engine_module, "READY_EVERY_S", 0.05)

    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            await ring.set(stop=90)
            await ring.watching()
            await ring.openalgo.close()
            await until(lambda: ring.service.engine.openalgo_misses >= 2)
            shown = (await ring.state())["watches"][0]["status"]
            assert shown["code"] == "openalgo" and "stop order in the Upstox app" in shown["do"]
            await ring.feed.price(KEY, 89)
            await until(lambda: any("exit NOT sent" in text for text in ring.told))
            port = int(ring.openalgo.url.rsplit(":", 1)[1])
            again = ring.openalgo.http
            again.server = await asyncio.start_server(again._serve, "127.0.0.1", port)
            await until(lambda: ring.books.exits)  # the price is still past the stop

    run(case())


def test_w6_the_books_are_read_once_when_the_order_stream_comes_back(tmp_path, monkeypatch):
    monkeypatch.setattr(orders_module, "RETRY_S", (0.05,))

    async def case():
        async with Ring(tmp_path) as ring:
            await ring.start()
            await ring.set(stop=90)
            await ring.watching()
            await until(lambda: ring.service.engine.orders_up)
            await asyncio.sleep(0.2)
            before = len(ring.books.looks)
            ring.books.held = 130  # bought by hand while nobody listened
            await ring.proxy.drop()
            await until(lambda: len(ring.books.looks) > before)
            await until(lambda: ring.service.engine.orders_up)
            assert (await ring.state())["watches"][0]["quantity"] == 130

    run(case())


# ---- closing what was opened ---------------------------------------------------------------------
def test_every_start_and_stop_closes_all_it_opened(tmp_path):
    async def cycle(ring: Ring, stage: str) -> None:
        await ring.start(stage)
        if stage == "on":
            await ring.set(stop=90)
            shown = await ring.watching()
            await ring.ask("remove", id=shown["id"], version=shown["version"])
        await ring.stop()

    async def case():
        async with Ring(tmp_path) as ring:
            for stage in ("on", "off"):
                await cycle(ring, stage)  # warm-up
            tasks, threads = asyncio.all_tasks(), {t.name for t in threading.enumerate()}
            watch = FdWatch()
            for _ in range(5):
                for stage in ("on", "off"):
                    await cycle(ring, stage)
            await asyncio.sleep(0.2)
            assert len(asyncio.all_tasks()) <= len(tasks)
            left = {t.name for t in threading.enumerate()} - threads
            assert not [name for name in left if name.startswith("bracket")]
            await asyncio.to_thread(watch.assert_clean)

    run(case())


def test_a_sandbox_watch_says_so_and_asks_for_the_sandbox(tmp_path):
    async def case():
        async with Ring(tmp_path, Books(book=c.SANDBOX)) as ring:
            await ring.start("sandbox")
            await ring.set(target=120)
            await ring.watching()
            await ring.feed.price(KEY, 121)
            await until(lambda: ring.books.exits)
            assert ring.books.exits[0]["book"] == "sandbox"
            await until(lambda: len(ring.told) >= 2)
            assert all(text.startswith("Sandbox: ") for text in ring.told)

    run(case())
