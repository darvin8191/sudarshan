"""The ring's services as the assistant meets them, on 127.0.0.1 only: one sealed fake that opens
every request with that service's real key, and the real journal in a thread.

Every value is synthetic; nothing here opens an outside connection.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from sudarshan.assistant import ring
from sudarshan.autologin.handoff import HandoffRejected, NonceBook, open_sealed
from sudarshan.vault import fernet_for


class Refused(Exception):
    """An answer that is not a success: ``Refused("off", "The journal is switched off.")``."""

    def __init__(self, code: str, message: str = "", status: int = 409):
        super().__init__(code)
        self.code, self.message, self.status = code, message, status


class FakeRing:
    """All the services on one port, each under its own path (``/journal/v1/<op>``).

    A request must open under its service's own key, for the op of its path, with the owner's
    principal; each is kept in ``calls`` as ``(service, op, args)``. ``answers[(service, op)]`` is
    the data, a callable taking the args, or a ``Refused``. An op with no answer is a 501.
    """

    def __init__(self):
        self.answers: dict[tuple[str, str], Any] = {}
        self.calls: list[tuple[str, str, dict]] = []
        self.headers: list[dict[str, str]] = []
        self.raw: dict[str, tuple[int, bytes]] = {}
        self._nonces = NonceBook(4096)
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # quiet
                pass

            def do_POST(self):
                blob = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                fake.headers.append(dict(self.headers))
                status, data = fake._answer(self.path, blob)
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"

    def _answer(self, path: str, blob: bytes) -> tuple[int, bytes]:
        name, _, rest = path.lstrip("/").partition("/")
        op = rest.rpartition("/")[2]
        if name in self.raw:
            return self.raw[name]
        service = ring.SERVICES[name]
        assert f"/{rest}" == f"{service.path}{op}", path
        key = fernet_for(os.environ["API_KEY_PEPPER"], service.info)
        try:
            message = open_sealed(key, blob, op=op, seen=self._nonces)
        except HandoffRejected:
            return self._error(403, "forbidden", "")
        if message.pop("principal", None) != "owner":
            return self._error(403, "forbidden", "")
        message.pop("op"), message.pop("nonce")
        args = message if service.flat else message.pop("args")
        assert service.flat or not message, message
        self.calls.append((name, op, args))
        said = self.answers.get((name, op), Refused("not_ready", status=501))
        try:
            data = said(args) if callable(said) else said
            if isinstance(data, Refused):
                raise data
        except Refused as exc:
            return self._error(exc.status, exc.code, exc.message, flat=service.flat)
        return 200, json.dumps({"status": "success", "data": data}).encode()

    @staticmethod
    def _error(status: int, code: str, message: str, flat: bool = False) -> tuple[int, bytes]:
        error = {"code": code, "message": message}
        body = {"status": "error", **(error if flat else {"error": error})}
        return status, json.dumps(body).encode()

    def point(self, monkeypatch, *names: str) -> None:
        """OpenAlgo's settings, so that these services (all of them) are asked here."""
        for name in names or tuple(ring.SERVICES):
            service = ring.SERVICES[name]
            monkeypatch.setenv(f"SUDARSHAN_{service.env}_API_URL", f"{self.url}/{name}")

    def asked(self, name: str) -> list[tuple[str, dict]]:
        return [(op, args) for service, op, args in self.calls if service == name]

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(5)


class Running:
    """A real service's own API on a free port of 127.0.0.1, its loop in a thread. ``close`` runs
    ``ending`` (a coroutine function) on that loop, then ends it."""

    def __init__(self, api: Any, ending: Any = None):
        self._api, self._ending = api, ending
        self.loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        assert self._ready.wait(20), "the service's API did not start"
        self.url = f"http://127.0.0.1:{api.port}"

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._api.start(0))
        self._ready.set()
        self.loop.run_forever()
        self.loop.run_until_complete(self._api.close())
        if self._ending is not None:
            self.loop.run_until_complete(self._ending())
        self.loop.close()

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(20)
