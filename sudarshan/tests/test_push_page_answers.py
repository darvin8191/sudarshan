"""The Phone notifications page's answers (D13), recorded from OpenAlgo's real bridge in front of
the real sudarshan-push: ``frontend/src/sudarshan/push/bridge.answers.json``.

The page's vitest suite and its headless check (``frontend/e2e/sd-phone-notifications.spec.ts``)
answer the page from that file, so the phone is tested against the bridge and the service as built.
The service runs in this process on a free port with a fixed clock and a fixed signing key; the push
service behind it is a fake in memory. The test records every answer again and fails on any
difference: after a deliberate change, run it once with ``SUDARSHAN_WRITE_ANSWERS=1`` to write the
file, then run the page's tests. Every phone, key and address is invented.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from push_bridge_app import VIEWER, csrf_headers, login_session, make_app, reset_users

import blueprints.sudarshan_push as bp_module
from sudarshan.push.owner import contract
from sudarshan.push.owner.service import Service, keys_for
from utils.thread_safe_cache import LockedTTLCache

PUSH = Path(__file__).resolve().parents[1] / "push"
sys.path[:0] = [str(PUSH / "tests"), str(PUSH / "owner" / "tests")]
from owner_push_kit import FakePushService, Phone, free_port, settings_for  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
ANSWERS = REPO / "frontend" / "src" / "sudarshan" / "push" / "bridge.answers.json"
SPECS = {spec.name: spec for spec in contract.OPS}
NOW = 1794890700000  # Tue 17 Nov 2026 10:15 IST (an invented trading day)


class Clock:
    """The service's clock: still, moved only by the test."""

    def __init__(self) -> None:
        self.at = NOW

    def __call__(self) -> int:
        return self.at


def fixed_key(folder: Path) -> None:
    """A signing key that is the same on every run, so the recorded public key is too."""
    made = ec.derive_private_key(26_12_2026, ec.SECP256R1())
    folder.mkdir(parents=True, mode=0o700)
    path = folder / contract.VAPID_PRIVATE
    path.write_bytes(made.private_bytes(serialization.Encoding.PEM,
                                        serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))  # fmt: skip
    path.chmod(0o600)


def until(check, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < deadline, "the condition did not come true in time"
        time.sleep(0.01)


def listening(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) == 0


@contextmanager
def running(service: Service):
    """The service in a thread of its own, with its own event loop, stopped on the way out."""
    held: dict = {}

    async def go() -> None:
        held["loop"] = asyncio.get_running_loop()
        await service.run()

    thread = threading.Thread(target=lambda: asyncio.run(go()), name="push-answers", daemon=True)
    thread.start()
    try:
        until(lambda: service.state in ("running", "off") and listening(service.settings.http_port))
        yield service
    finally:
        held["loop"].call_soon_threadsafe(service.stop)
        thread.join(15)
        assert not thread.is_alive()


def ask(client, op: str, args: dict | None = None) -> dict:
    """One request to the real bridge, built from the contract's route for ``op``."""
    spec = SPECS[op]
    path = contract.API_PREFIX + spec.route
    headers = {"Accept": "application/json"}
    if spec.method == "GET":
        response = client.get(path, headers=headers)
    else:
        response = client.open(path, method=spec.method, json=args or {},
                               headers={**headers, **csrf_headers(client)})  # fmt: skip
    return {"op": op, "method": spec.method, "path": path, "status": response.status_code,
            "answer": response.get_json()}  # fmt: skip


def data_of(entry: dict) -> dict:
    assert entry["answer"]["status"] == "success", entry
    return entry["answer"]["data"]


def record_on(out: dict, owner, tmp_path: Path, monkeypatch) -> None:
    fake, clock = FakePushService(), Clock()
    settings = settings_for(tmp_path / "on")
    fixed_key(settings.state_dir)
    monkeypatch.setenv("SUDARSHAN_PUSH_API_URL", f"http://127.0.0.1:{settings.http_port}")
    service = Service(settings, keys_for(os.environ["API_KEY_PEPPER"]), http=fake.http)
    service.clock = clock
    with running(service):
        out["empty"] = ask(owner, "state")
        key = data_of(out["empty"])["key"]
        phone, other = Phone(1), Phone(2)
        out["added"] = ask(owner, "device_put", phone.args(key, label="Pixel 9 · Chrome"))
        mark = data_of(out["added"])["phones"][0]["mark"]
        version = data_of(out["added"])["version"]
        kinds = {"orders": True, "market": True, "server": True}
        out["kinds_on"] = ask(owner, "settings_set", {"version": version, "kinds": kinds})
        out["conflict"] = ask(owner, "settings_set", {"version": version, "hide": False})
        version = data_of(out["kinds_on"])["version"]
        out["details_shown"] = ask(owner, "settings_set", {"version": version, "hide": False})
        out["tested"] = ask(owner, "test", {"mark": mark})
        fake.queue(phone, 500)
        out["test_failed"] = ask(owner, "test", {"mark": mark})
        fake.queue(phone, 500, 500)
        for _ in range(2):  # three in a row: the list says so beside the phone
            ask(owner, "test", {"mark": mark})
        clock.at = NOW + 600_000
        out["two_phones"] = ask(
            owner, "device_put", other.args(key, label="Android phone · Chrome")
        )
        fake.queue(phone, 410)
        out["test_gone"] = ask(owner, "test", {"mark": mark})
        out["after_gone"] = ask(owner, "state")
        for n in range(3, 7):
            ask(owner, "device_put", Phone(n).args(key, label=f"Phone {n} · Chrome"))
        out["too_many"] = ask(owner, "device_put", Phone(9).args(key, label="Phone 9 · Chrome"))
        out["removed"] = ask(owner, "device_remove", {"mark": data_of(ask(owner, "state"))[
            "phones"][-1]["mark"]})  # fmt: skip
        out["other_key"] = ask(owner, "device_put", phone.args("B" * 87))
        out["bad_request"] = ask(owner, "settings_set", {"version": "one"})
        out["unauthorized"] = ask(make_app().test_client(), "state")
        viewer = make_app().test_client()
        login_session(viewer, VIEWER)
        out["forbidden"] = ask(viewer, "state")
    out["not_answering"] = ask(owner, "state")  # the service has stopped: nobody on the port


def record(tmp_path: Path, monkeypatch) -> dict:
    reset_users()
    http = httpx.Client(trust_env=False)
    monkeypatch.setattr(bp_module, "get_httpx_client", lambda: http)
    monkeypatch.setattr(bp_module, "_warned", LockedTTLCache(maxsize=8, ttl=600))
    out: dict = {}
    owner = make_app().test_client()
    login_session(owner)
    try:
        record_on(out, owner, tmp_path, monkeypatch)
        port = free_port()
        monkeypatch.setenv("SUDARSHAN_PUSH_API_URL", f"http://127.0.0.1:{port}")
        settings = settings_for(tmp_path / "off", enabled=False, http_port=port)
        with running(Service(settings, keys_for(os.environ["API_KEY_PEPPER"]))):
            out["off"] = ask(owner, "state")
    finally:
        http.close()
    return {
        "about": "Recorded by sudarshan/tests/test_push_page_answers.py from OpenAlgo's real bridge "
        "in front of the real sudarshan-push, with invented phones at a fixed clock. Do not edit by "
        "hand: re-record with SUDARSHAN_WRITE_ANSWERS=1.",
        "now_ms": NOW,
        "answers": out,
    }


def test_the_pages_answers_are_the_bridges_as_built(tmp_path, monkeypatch):
    got = record(tmp_path, monkeypatch)
    if os.environ.get("SUDARSHAN_WRITE_ANSWERS") == "1":
        ANSWERS.parent.mkdir(parents=True, exist_ok=True)
        ANSWERS.write_text(json.dumps(got, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    kept = json.loads(ANSWERS.read_text(encoding="utf-8"))
    assert kept == got, (
        "the bridge or the service answers the page differently from bridge.answers.json: "
        "re-record with SUDARSHAN_WRITE_ANSWERS=1 and run the page's tests"
    )


def test_the_recording_covers_every_op_and_holds_no_address_and_no_key_of_a_phone():
    text = ANSWERS.read_text(encoding="utf-8")
    kept = json.loads(text)["answers"]
    assert {entry["op"] for entry in kept.values()} == set(SPECS)
    codes = {entry["answer"]["error"]["code"] for entry in kept.values()
             if entry["answer"]["status"] == "error"}  # fmt: skip
    assert codes == {"unauthorized", "forbidden", "bad_request", "version_conflict", "unavailable"}
    # what the page is told of a phone is its mark, its name and its times: never its address
    for word in ("googleapis", "SYNTH", "p256dh", '"auth"', "endpoint"):
        assert word not in text, word
    assert kept["empty"]["answer"]["data"]["hide"] is True, "details are hidden from the start"
    assert not any(kind["on"] for kind in kept["empty"]["answer"]["data"]["kinds"])
