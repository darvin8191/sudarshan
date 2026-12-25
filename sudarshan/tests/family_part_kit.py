"""OpenAlgo's side of the family view's parts, under test (v0.26.0): the bridge with a note and a
contract list of the test's own, and the sealed request the family service makes for a part.

Nothing here reaches a service or a vendor: a part that asks a SUDARSHAN service on this server is
given a stand-in by its own test. Names, keys and figures are synthetic.
"""

from __future__ import annotations

import json
import os
import threading
import time
import weakref
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any

import httpx
from family_bridge_app import FakeFamily, internal_seal, make_app

import blueprints.sudarshan_family as bridge
from sudarshan.autologin.handoff import HandoffRejected, NonceBook, open_sealed
from sudarshan.family import contract
from sudarshan.family.publish import ring
from sudarshan.vault import Vault
from sudarshan.watchlists import master
from utils.lazy import LazyInit
from utils.thread_safe_cache import LockedTTLCache

MEMBER, OTHER = 2, 3


class Snapshot:
    """OpenAlgo's contract list as the readers of it see it: its rows by exchange, by symbol and
    exchange, and by instrument key."""

    def __init__(self, rows: list[Any]):
        self.by_exchange: dict[str, list[Any]] = {}
        for r in rows:
            self.by_exchange.setdefault(r.exchange, []).append(r)
        self.by_symbol_exchange = {(r.symbol, r.exchange): r for r in rows}
        self.by_token = {r.token: r for r in rows}


def listed(symbol: str, exchange: str, name: str, token: str, **more: Any) -> SimpleNamespace:
    """A row of the contract list, with the columns OpenAlgo's cache gives a reader."""
    base = {"symbol": symbol, "brsymbol": f"BR{symbol}", "exchange": exchange,
            "brexchange": exchange, "name": name, "token": token, "expiry": "", "strike": None,
            "lotsize": 1, "instrumenttype": "EQ", "tick_size": 0.05, "underlying": None}  # fmt: skip
    return SimpleNamespace(**{**base, **more})


@contextmanager
def opened(monkeypatch: Any, tmp_path: Any, rows: list[Any] | None = None,
           limits: bool = False) -> Iterator[SimpleNamespace]:  # fmt: skip
    """The bridge over a stand-in family service, a vault of this test's own and ``rows`` as the
    contract list (None: none loaded yet, as before the day's login)."""
    http = httpx.Client(trust_env=False)
    vault = LazyInit(lambda: Vault(tmp_path / "vault.db", pepper=os.environ["API_KEY_PEPPER"]),
                     "test-family-part-vault")  # fmt: skip
    snapshot = Snapshot(rows) if rows is not None else None
    readers = master.Master(lambda: snapshot)
    monkeypatch.setattr(bridge, "get_httpx_client", lambda: http)
    monkeypatch.setattr(bridge, "_warned", LockedTTLCache(maxsize=16, ttl=600))
    monkeypatch.setattr(bridge, "_family_uid", os.getuid)
    monkeypatch.setattr(bridge, "_vault_lazy", vault)
    monkeypatch.setattr(bridge, "_nonces", NonceBook(1024))
    monkeypatch.setattr(master, "shared", lambda: readers)
    monkeypatch.setattr(ring, "get_httpx_client", lambda: http)
    with FakeFamily() as family:
        monkeypatch.setenv("SUDARSHAN_FAMILY_API_URL", family.url)
        for member in (MEMBER, OTHER):
            privacy_of(member)  # a member the owner chose to show everything, unless a test says
        try:
            yield SimpleNamespace(client=make_app(rate_limits=limits).test_client(),
                                  family=family, master=readers, http=http)  # fmt: skip
        finally:
            http.close()
    weakref.ref(readers)  # the generation goes with this test's master


def give(kind: str, ref: str, level: str = "view", member: int = MEMBER, until: int | None = None,
         key: str | None = None) -> None:  # fmt: skip
    """Note a switch as the bridge notes one the service confirmed."""

    def note(shares: dict) -> bool:
        shares[key or f"s{len(shares) + 1}"] = {"kind": kind, "ref": ref, "level": level,
                                                "member": member, "until": until}  # fmt: skip
        return True

    bridge._note_change(note)


def privacy_of(member: int = MEMBER, **shown: bool) -> None:
    """Note a member's privacy as the bridge notes it once the service confirmed it: every
    category shown but those named false. ``privacy_of(member, noted=False)`` forgets it."""
    if shown.pop("noted", True) is False:
        bridge._privacy_change(lambda members: members.pop(str(member), None) is not None)
        return
    choice = {c: shown.get(c, True) for c in contract.CATEGORIES}

    def note(members: dict) -> bool:
        members[str(member)] = choice
        return True

    bridge._privacy_change(note)


def path_of(op: str) -> str:
    return contract.INTERNAL_PREFIX + op


def ask(client: Any, op: str, headers: dict | None = None, blob: bytes | None = None,
        **fields: Any) -> Any:  # fmt: skip
    """The part ``op`` as the family service asks for it, for member 2 unless a field says so."""
    body = blob if blob is not None else internal_seal(op=op, **{"member_id": MEMBER, **fields})
    return client.post(path_of(op), data=body,
                       headers={"Content-Type": "application/octet-stream", **(headers or {})})  # fmt: skip


def data_of(response: Any) -> Any:
    assert response.status_code == 200, response.get_json()
    assert response.headers["Cache-Control"] == "no-store"
    return response.get_json()["data"]


def refused(response: Any, status: int, code: str) -> dict:
    body = response.get_json()
    assert (response.status_code, body["code"]) == (status, code), body
    assert set(body) == {"status", "code", "message"} and body["message"].endswith(".")
    return body


def now_ms() -> int:
    return int(time.time() * 1000)


class FakeRing:
    """A SUDARSHAN service on this server as the publisher meets it: ``POST /v1/<op>`` opened with
    the service's own key, once, for the principal ``owner``. ``answers[op]`` gives the data (a
    value, or a callable of the args), or whole bytes to send as they are; ``calls`` holds what was
    asked. On 127.0.0.1 at a free port, as the service's own setting names it."""

    def __init__(self, name: str):
        self.name = name
        self.answers: dict[str, Any] = {}
        self.calls: list[tuple[str, dict]] = []
        self.refused: list[str] = []
        self.off: str | None = None
        self._nonces = NonceBook(1024)
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                status, answer = fake._answer(self.path, body)
                data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.05}, daemon=True)  # fmt: skip

    def _answer(self, path: str, body: bytes) -> tuple[int, Any]:
        op = path.removeprefix("/v1/")
        try:
            message = open_sealed(ring.SERVICES[self.name].seal.get(), body, op=op,
                                  seen=self._nonces, max_bytes=65536)  # fmt: skip
        except HandoffRejected as exc:
            self.refused.append(str(exc))
            return 403, {"status": "error", "error": {"code": "forbidden", "message": "No."}}
        assert message["principal"] == "owner"
        self.calls.append((op, message["args"]))
        if self.off is not None:
            return 200, {"status": "success", "data": {"enabled": False, "message": self.off}}
        answer = self.answers.get(op)
        answer = answer(message["args"]) if callable(answer) else answer
        if isinstance(answer, bytes) or (isinstance(answer, tuple) and len(answer) == 2):
            return answer if isinstance(answer, tuple) else (200, answer)
        return 200, {"status": "success", "data": answer}

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self) -> FakeRing:
        self.thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)


@contextmanager
def ring_service(monkeypatch: Any, name: str) -> Iterator[FakeRing]:
    """A fake of the service ``name``, at the address its own setting now gives."""
    with FakeRing(name) as fake:
        monkeypatch.setenv(f"SUDARSHAN_{ring.SERVICES[name].setting}_API_URL", fake.url)
        yield fake
