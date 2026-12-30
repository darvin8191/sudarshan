"""The Order flow page's answers (D17), recorded from OpenAlgo's real bridge in front of the real
sudarshan-flow: ``frontend/src/sudarshan/flow/bridge.answers.json``.

The page's vitest suites and its headless check (``frontend/e2e/sd-order-flow.spec.ts``) answer the page
from that file, so the phone is tested against the bridge and the service as built, not against
answers written by hand. Here the service runs in this process, in a thread with its own event loop
and on a clock the test holds, against a price feed on loopback that sends invented pictures; the real
blueprint forwards each request to it, sealed, as on the server. The test records every answer again
and fails on any difference: after a deliberate change to the bridge, the service or the pictures
below, run it once with ``SUDARSHAN_WRITE_ANSWERS=1`` to write the file, then run the page's tests.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from random import Random

import httpx
from flow_bridge_app import VIEWER, csrf_headers, login_session, make_app, reset_users

import blueprints.sudarshan_flow as bp_module
from sudarshan.flow import contract as c
from sudarshan.flow.count import LATE_MS, MINUTE_MS
from utils.thread_safe_cache import LockedTTLCache

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flow" / "tests"))
from flow_ring import BANKNIFTY, NIFTY, Ring, at, until  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
ANSWERS = REPO / "frontend" / "src" / "sudarshan" / "flow" / "bridge.answers.json"
JSON_HEADERS = {"Accept": "application/json"}
SPECS = {spec.name: spec for spec in c.OPS}
TUESDAY = date(2026, 12, 22)
SBIN = {"symbol": "SBIN", "exchange": "NSE"}
CALL = {"symbol": "NIFTY29DEC2625000CE", "exchange": "NFO"}


def pictures(seed: int, first: int, last: int, *, price: int, tick: int, lot: int, lots: int,
             opened: int = 0) -> list[dict]:  # fmt: skip
    """An invented future from ``first`` to ``last`` (epoch ms), a picture every four seconds or so:
    prices in paise walk by ticks, and each volume trades at the bid or at the ask."""
    rnd = Random(seed).random
    out, when, volume, lean = [], first, opened, 0.0
    while when < last:
        lean = 0.9 * lean + 0.35 * (rnd() - 0.5)  # who presses changes slowly
        bought = rnd() < 0.5 + lean
        price += round((rnd() - 0.5 + lean) * 90) * tick
        size = (1 + int(rnd() * rnd() * lots)) * lot
        volume += size
        bid, ask = (price - tick * 2, price) if bought else (price, price + tick * 2)
        out.append({"ts_recv": when, "ltp": price / 100, "ltt": when - 40, "ltq": lot,
                    "bid": bid / 100, "ask": ask / 100, "vtt": volume})  # fmt: skip
        when += 3_000 + int(rnd() * 1_900)
    return out


class Loop:
    """An event loop in a thread of its own: ``run`` gives it a coroutine and waits for the answer."""

    def __enter__(self) -> Loop:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="flow-page-answers")
        self.thread.start()
        return self

    def run(self, work):
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(60)

    def __exit__(self, *_exc: object) -> None:
        self.run(self.loop.shutdown_asyncgens())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(15)
        self.loop.close()


class Asker:
    """One session at the real bridge; each answer is kept under a name."""

    def __init__(self, out: dict, user: str | None = "owner"):
        self.out, self.client = out, make_app().test_client()
        if user == "owner":
            login_session(self.client)
        elif user is not None:
            login_session(self.client, user)

    def __call__(self, name: str, op: str, args: dict | None = None) -> dict:
        spec, args = SPECS[op], args or {}
        path = c.API_PREFIX + spec.route
        if spec.method == "GET":
            query = {key: str(value) for key, value in args.items()}
            response = self.client.get(path, query_string=query, headers=JSON_HEADERS)
        else:
            headers = {**JSON_HEADERS, **csrf_headers(self.client)}
            response = self.client.open(path, method=spec.method, json=args, headers=headers)
        entry = {"op": op, "args": args, "method": spec.method, "path": path,
                 "status": response.status_code, "answer": response.get_json()}  # fmt: skip
        self.out[name] = entry
        return entry["answer"].get("data")


@contextmanager
def ring_at(loop: Loop, monkeypatch, folder: Path, now: int, *, enabled: bool = True):
    folder.mkdir(exist_ok=True)
    ring = Ring(folder, now=now, enabled=enabled)
    loop.run(ring.__aenter__())
    try:
        point(monkeypatch, ring)
        yield ring
    finally:
        loop.run(ring.__aexit__())


def point(monkeypatch, ring: Ring) -> None:
    monkeypatch.setenv("SUDARSHAN_FLOW_API_URL", f"http://127.0.0.1:{ring.service.api.port}")


async def play(ring: Ring, key: str, frames: list[dict]) -> None:
    for frame in frames:
        await ring.send(key, frame)


async def moment(ring: Ring, now: int, state: str) -> None:
    """The service's clock at ``now``, and the near future of NIFTY in ``state``, with a minute that
    is over by then closed: the state is read from the clock at once, a minute closes on a beat."""
    engine = ring.service.engine
    ring.now = engine.heard_ms = now
    await ring.feed.health()

    def there() -> bool:
        count = engine.tracks[NIFTY].count
        over = count is not None and count.bar is not None and (
            now >= count.bar.start_ms + MINUTE_MS + LATE_MS)  # fmt: skip
        return engine.standing("NIFTY")["state"] == state and not over

    await until(there)


async def pushed(ring: Ring, frame: dict) -> dict:
    """The update that follows one more picture, to a page that goes on holding NIFTY."""
    ring.service.engine.hold("phone-1234", "NIFTY")
    ring.app.updates.clear()
    await ring.send(NIFTY, frame)
    await until(lambda: any(u["volume"] == frame["vtt"] for u in ring.app.updates))
    return ring.app.updates[-1]


def record(tmp_path: Path, monkeypatch) -> dict:
    reset_users()
    http = httpx.Client(trust_env=False)
    monkeypatch.setattr(bp_module, "get_httpx_client", lambda: http)
    monkeypatch.setattr(bp_module, "_warned", LockedTTLCache(maxsize=8, ttl=600))
    for name in [key for key in os.environ if key.lower().endswith("_proxy")]:
        monkeypatch.delenv(name, raising=False)
    out: dict = {}
    pushes: list[dict] = []
    try:
        with Loop() as loop:
            ask = Asker(out)
            on = tmp_path / "on"
            with ring_at(loop, monkeypatch, on, at("15:36", TUESDAY)) as ring:
                loop.run(play(ring, NIFTY, pictures(3, at("15:36:01", TUESDAY), at("15:44:58", TUESDAY),
                                                    price=2_489_500, tick=10, lot=65, lots=90,
                                                    opened=8_104_200)))  # fmt: skip
                ask("list_saved", "instruments_set", {"version": 1, "items": [SBIN, CALL]})
            with ring_at(loop, monkeypatch, on, at("09:09")) as ring:
                ask("list_before", "instruments_get")
                ask("bars_before", "bars", {"id": "NIFTY"})
                loop.run(moment(ring, at("09:15:00.2"), c.WAITING))
                ask("bars_waiting", "bars", {"id": "NIFTY"})
                day = pictures(5, at("09:15:01"), at("10:02:20"), price=2_502_000, tick=10, lot=65,
                               lots=90, opened=61_750)  # fmt: skip
                quiet = range(
                    at("09:30:10"), at("09:30:40")
                )  # no picture came, and several trades did
                early = [p for p in day if p["ts_recv"] < at("09:47") and p["ts_recv"] not in quiet]
                late = [p for p in day if p["ts_recv"] >= at("09:50")]
                loop.run(play(ring, NIFTY, early))
                loop.run(ring.feed.health(live=False))
                loop.run(until(lambda: not ring.service.engine.live))
                ask("bars_no_feed", "bars", {"id": "NIFTY", "after": at("09:44") // 1000})
                loop.run(ring.feed.health())
                loop.run(until(lambda: ring.service.engine.live))
                loop.run(play(ring, NIFTY, late))
                loop.run(play(ring, BANKNIFTY, pictures(
                    9, at("10:02:01"), at("10:02:19"), price=5_712_000, tick=20, lot=30, lots=60,
                    opened=402_300)))  # fmt: skip
                ask("list", "instruments_get")
                bars = ask("bars", "bars", {"id": "NIFTY"})
                ask("bars_after", "bars", {"id": "NIFTY", "after": bars["bars"][-2][0]})
                ask("bars_kept_day", "bars", {"id": "NIFTY", "day": TUESDAY.isoformat()})
                ask("bars_nothing_yet", "bars", {"id": "NSE:SBIN"})
                ring.service.pusher.every_s = 0.01
                ask("watch", "watch", {"screen": "phone-1234", "id": "NIFTY"})
                more = pictures(21, at("10:02:21"), at("10:03:12"), price=round(bars["last"] * 100),
                                tick=10, lot=65, lots=90, opened=bars["volume"])  # fmt: skip
                pushes += [loop.run(pushed(ring, frame)) for frame in more]
                ask("watch_let_go", "watch", {"screen": "phone-1234", "id": None})
                refusals(ask, loop, ring)
                loop.run(moment(ring, at("15:45:04"), c.CLOSED))
                ask("bars_closed", "bars", {"id": "NIFTY", "after": at("10:02") // 1000})
                viewer = Asker(out, VIEWER)
                viewer("forbidden", "instruments_get")
                Asker(out, None)("unauthorized", "instruments_get")
            ask("not_answering", "instruments_get")  # the service has stopped: nobody on the port
            with ring_at(loop, monkeypatch, tmp_path / "off", at("10:00"), enabled=False):
                ask("off", "instruments_get")
    finally:
        http.close()
    return {
        "about": "Recorded by sudarshan/tests/test_flow_page_answers.py from OpenAlgo's real bridge in "
        "front of the real sudarshan-flow, on invented pictures and a fixed clock. Do not edit by hand: "
        "re-record with SUDARSHAN_WRITE_ANSWERS=1.",
        "answers": out,
        "pushes": pushes,
    }


def refusals(ask: Asker, loop: Loop, ring: Ring) -> None:
    """Every sentence the page may be refused with that the owner can bring about."""
    version = ring.service.engine.version
    nine = [{"symbol": f"INVENTED{n}", "exchange": "NSE"} for n in range(9)]
    for name, items in (
        ("list_index", [{"symbol": "NIFTY", "exchange": "NSE_INDEX"}]),
        ("list_near", [{"symbol": "NIFTY29DEC26FUT", "exchange": "NFO"}]),
        ("list_not_listed", [{"symbol": "INVENTED", "exchange": "NSE"}]),
        ("list_exchange", [{"symbol": "GOLDM05JAN27FUT", "exchange": "MCX"}]),
        ("list_full", nine),
    ):
        ask(name, "instruments_set", {"version": version, "items": items})
    ask("list_conflict", "instruments_set", {"version": version - 1, "items": []})
    ask("not_followed", "bars", {"id": "NSE:INVENTED"})
    ask("bad_request", "bars", {"id": "NIFTY", "day": "yesterday"})


def written(got: dict) -> str:
    """The file: one line an answer and a push, so a change is read answer by answer."""

    def line(value) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    answers = ",\n".join(f"{line(name)}:{line(entry)}" for name, entry in got["answers"].items())
    pushes = ",\n".join(line(push) for push in got["pushes"])
    return (f'{{"about":{line(got["about"])},\n"answers":{{\n{answers}\n}},\n"pushes":[\n{pushes}\n'
            "]}\n")  # fmt: skip


def test_the_pages_answers_are_the_bridges_as_built(tmp_path, monkeypatch):
    got = json.loads(json.dumps(record(tmp_path, monkeypatch)))
    if os.environ.get("SUDARSHAN_WRITE_ANSWERS") == "1":
        ANSWERS.write_text(written(got), encoding="utf-8")
    kept = json.loads(ANSWERS.read_text(encoding="utf-8"))
    assert kept == got, (
        "the bridge or the service answers the page differently from bridge.answers.json: "
        "re-record with SUDARSHAN_WRITE_ANSWERS=1 and run the page's tests"
    )


def test_the_recording_covers_every_op_every_refusal_and_a_gap():
    kept = json.loads(ANSWERS.read_text(encoding="utf-8"))
    answers = kept["answers"]
    assert {entry["op"] for entry in answers.values()} == set(SPECS)
    codes = {entry["answer"]["error"]["code"] for entry in answers.values()
             if entry["answer"]["status"] == "error"}  # fmt: skip
    assert codes == {"unauthorized", "forbidden", "bad_request", "not_found", "version_conflict",
                     "refused", "unavailable"}  # fmt: skip
    assert answers["off"]["answer"] == {"status": "success", "enabled": False, "data": None,
                                        "message": c.WORDS["off"]}  # fmt: skip
    states = {name: entry["answer"]["data"]["state"] for name, entry in answers.items()
              if name.startswith("bars") and "state" in (entry["answer"].get("data") or {})}  # fmt: skip
    assert states["bars_before"] == "before" and states["bars_waiting"] == "waiting"
    assert states["bars_no_feed"] == "no_feed" and states["bars_closed"] == "closed"
    assert states["bars"] == "counting"
    day = answers["bars"]["answer"]["data"]
    assert [gap["why"] for gap in day["gaps"]] == ["feed"]
    assert any(bar[5] for bar in day["bars"]), "a volume that no rule could judge"
    counted = sum(bar[5] + sum(sold + bought for _, sold, bought in bar[6]) for bar in day["bars"])
    assert counted + day["before"] + day["after"] + day["gaps"][0]["volume"] == day["volume"]


def test_the_recorded_pushes_carry_each_closed_minute_once():
    kept = json.loads(ANSWERS.read_text(encoding="utf-8"))
    last = kept["answers"]["bars"]["answer"]["data"]["bars"][-1][0]  # forming when it was read
    closed = [
        bar[0] for push in kept["pushes"] for bar in push["bars"] if bar[0] != push["forming"]
    ]
    assert closed == [last] and len(kept["pushes"]) > 8
    assert {push["prev"] for push in kept["pushes"]} == {last - 60, last}
