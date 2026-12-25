"""The server watch's exit under a real gunicorn, eventlet (the default) and gthread, one worker as
in production (M5.20): the real blueprint, sender, exit guard and Upstox module over a simulated
account (``bracket_account.py``) whose orders take a second and whose positions row lags the fill.

The last test is the whole way: the real ``sudarshan-bracket`` process judging a feed's prices, and
the real OpenAlgo side in gunicorn closing the position. Nothing leaves this machine.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import textwrap
import time

import pytest

from sudarshan.autologin.handoff import seal
from sudarshan.books.tests.test_books_exit_guard_gunicorn import (
    REPO,
    _free_port,
    _needs,
    _stop_process_group,
)
from sudarshan.bracket import contract as c
from sudarshan.bracket import engine as engine_module
from sudarshan.bracket import service as service_module
from sudarshan.bracket.gateway import Gateway
from sudarshan.bracket.record import Claim, Record
from sudarshan.bracket.tests.bracket_ring import KEYS, Ring, until

pytestmark = pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX")

CE = "NIFTY27OCT2625900CE"
APP = textwrap.dedent(
    """
    import os, threading, time
    import pytest
    import restx_api
    from flask import Flask, jsonify

    from services import place_order_service
    from sudarshan.books.tests import books_upstox_world as upstox_world
    from sudarshan.bracket import sender
    from sudarshan.bracket.tests.bracket_account import CE, Upstox
    import blueprints.sudarshan_bracket as bridge

    broker = Upstox({CE: 65}, 30.0)  # a fill shows in the order book at once, in the row later
    broker.hang[CE] = 1.0  # what an order takes at Upstox (cooperative under eventlet)
    patches = pytest.MonkeyPatch()
    world = upstox_world.install(patches, broker)
    place_order_service.get_analyze_mode = lambda: True  # the app is in Analyze mode (M1)
    sender.one_order = lambda exchange, symbol, quantity, lot: quantity


    class Owner:
        name, api_key, broker, token = "owner", "KEY", "upstox", "token"

        def fresh(self):
            return True


    def instrument(exchange, symbol, now_ms):
        now = int(time.time() * 1000)
        hours = {"day": time.strftime("%Y-%m-%d", time.gmtime(now / 1000 + 19800)),
                 "start_ms": now - 3600000, "end_ms": now + 3600000,
                 "next_start_ms": now + 72000000, "last": False, "stopped": False}
        return {"key": "NSE_FO|1001", "lot": 65, "tick": 0.05, "session": hours}


    sender.Owner, sender.instrument = Owner, instrument
    app = Flask(__name__)
    app.register_blueprint(bridge.sudarshan_bracket_bp)


    @app.route("/ping")
    def ping():
        return "ok"


    @app.route("/orders")
    def orders():
        return jsonify(orders=len(broker.orders), held=broker.true_qty(CE))


    @app.route("/app-exit", methods=["POST"])  # the app's own Exit, through its own route
    def app_exit():
        code, body = world.phone_exit(CE)
        return jsonify(body), code
    """
)


class Server:
    def __init__(self, tmp_path, worker: str):
        home = tmp_path / "openalgo"
        home.mkdir()
        (home / "bracket_gunicorn_app.py").write_text(APP)
        self.port, self.log = _free_port(), tmp_path / "gunicorn.log"
        self.url = f"http://127.0.0.1:{self.port}"
        env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
        env.pop("GUNICORN_CMD_ARGS", None)
        env.update(PYTHONPATH=os.pathsep.join([str(home), str(REPO)]), SUDARSHAN_BRACKET="on",
                   LOG_DIR=str(tmp_path / "log"), XDG_RUNTIME_DIR=str(tmp_path))  # fmt: skip
        command = [
            sys.executable, "-m", "gunicorn", "--worker-class", worker, "--workers", "1",
            *(["--threads", "16"] if worker == "gthread" else []),
            "--bind", f"127.0.0.1:{self.port}", "--timeout", "60", "--graceful-timeout", "2",
            "bracket_gunicorn_app:app",
        ]  # fmt: skip
        with self.log.open("wb") as log:
            self.process = subprocess.Popen(command, cwd=home, env=env, stdout=log,
                                            stderr=subprocess.STDOUT, start_new_session=True)  # fmt: skip

    # What the ring's other fakes have, so a Ring can hold this one as its OpenAlgo.
    async def start(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def ready(self, client) -> None:
        end = time.monotonic() + 60
        while time.monotonic() < end:
            try:
                if (await client.get(f"{self.url}/ping")).status_code == 200:
                    return
            except Exception:
                await asyncio.sleep(0.2)
        raise AssertionError("gunicorn did not start:\n" + self.log.read_text()[-3000:])


@pytest.fixture(params=["eventlet", "gthread"])
def server(request, tmp_path):
    _needs(request.param)
    made = Server(tmp_path, request.param)
    yield made
    _stop_process_group(made.process)


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 120))


RECORD = Record("live", "NFO", CE, "MIS", "long", "NSE_FO|1001", 65, 0.05, 65, 110.0, stop=90.0)


def test_r2_r3_the_server_the_app_and_a_repeated_request_close_it_once(server):
    import httpx

    async def case():
        async with httpx.AsyncClient(trust_env=False, timeout=60) as client:
            await server.ready(client)
            gateway = Gateway(server.url, KEYS["internal"])
            claim = Claim("stop", 90.0, 89.5, 65, 1, "token", held=65)
            blob = seal(KEYS["internal"], "exit", principal=c.INTERNAL_PRINCIPAL, book="live",
                        position={"exchange": "NFO", "symbol": CE, "product": "MIS",
                                  "side": "long"},
                        quantity=65, lot=65, price=89.5, leg="stop", token="t")  # fmt: skip
            repeat = f"{server.url}{c.INTERNAL_PREFIX}/exit"

            async def pinged() -> float:
                await asyncio.sleep(0.4)  # the first order is at Upstox now
                started = time.monotonic()
                assert (await client.get(f"{server.url}/ping")).status_code == 200
                return time.monotonic() - started

            try:
                said = await asyncio.gather(
                    *(gateway.exit(RECORD, claim) for _ in range(3)),
                    *(client.post(repeat, content=blob) for _ in range(4)),
                    client.post(f"{server.url}/app-exit"), pinged(),
                )  # fmt: skip
                after = await gateway.exit(RECORD, claim)
                facts = await gateway.look("live", [RECORD])
            finally:
                await gateway.aclose()
            books = (await client.get(f"{server.url}/orders")).json()
        ours, repeats, ping = said[:3], said[3:7], said[8]
        assert books == {"orders": 1, "held": 0}, (ours, books)
        assert sorted(r.status_code for r in repeats) == [200, 403, 403, 403]
        assert sum(answer["outcome"] == c.SENT for answer in ours) <= 1
        assert ping < 0.6, "the worker stood still while an order was at Upstox"
        assert after["outcome"] in (c.BUSY, c.FLAT), after
        assert facts["positions"][0]["held"] == 0, "seen flat from the fills; the row still lags"

    run(case())


def test_l1_m1_the_whole_way_from_a_price_to_a_flat_position(server, tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, "BEAT_S", 0.05)
    monkeypatch.setattr(engine_module, "AFTER_EXIT_S", (0.3,))

    async def case():
        ring = Ring(tmp_path)
        ring.openalgo, ring.books.symbol = server, CE
        async with ring:
            await server.ready(ring.client)
            await ring.start()
            await ring.set(stop=90, target=140)
            shown = await ring.watching()
            assert (shown["symbol"], shown["quantity"]) == (CE, 65)
            for price in (91, 89.5, 88, 87):
                await ring.feed.price("NSE_FO|1001", price)
            await until(lambda: any("closed the position" in text for text in ring.told), 20)
            books = (await ring.client.get(f"{server.url}/orders")).json()
            state = await ring.state()
        assert books == {"orders": 1, "held": 0}
        assert "Price ₹89.50, stop ₹90.00" in ring.told[0] and len(ring.told) == 2, ring.told
        assert state["watches"] == [] and json.dumps(state).count('"code": "done"') == 1

    run(case())
