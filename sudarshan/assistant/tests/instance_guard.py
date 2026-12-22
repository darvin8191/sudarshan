"""What a throwaway instance may reach: its own ports on 127.0.0.1, and nothing else (A5).

``start`` runs before any other import of the instance: it drops every proxy setting, puts the
guard on every socket class there is and then proves it, by trying what must fail. Only then may
the app be built. Every attempt the guard refuses is written to a file, which the test reads.

- A proxy on this machine listens on 127.0.0.1 and forwards anywhere, so "127.0.0.1 is fine" would
  be no guard: a connection must name one of the instance's own ports.
- Under eventlet ``socket.socket`` is ``GreenSocket`` and connects through another copy of the
  class, so the plain class, the green one and the original are each guarded.
- Name lookups are refused before a packet leaves, and a process is never started.

ZeroMQ connects inside its own C library and is not covered: ``ZMQ_PORT`` is set to a free port of
127.0.0.1 by whoever starts the instance, and a bus address never leaves this machine.
"""

from __future__ import annotations

import errno
import importlib
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from utils import runtime  # it imports the standard library only, and knows if eventlet is on

PORTS_ENV = "THROWAWAY_PORTS"  # the ports the instance may reach, separated by commas
LEDGER_ENV = "THROWAWAY_LEDGER"
#: Where the proof tries to go: an address for documentation (RFC 5737) and a name that has none.
OUTSIDE = (("203.0.113.1", 443), ("outside.example.invalid", 443))
HERE = frozenset({"127.0.0.1", "::1", "localhost"})


class Outside(OSError):
    """The throwaway instance tried to leave this machine."""


class _Guard:
    def __init__(self, ports: set[int], ledger: Path):
        self.ports, self.ledger = ports, ledger

    def refuse(self, kind: str, what: object) -> Outside:
        with self.ledger.open("a", encoding="utf-8") as sink:
            sink.write(json.dumps({"kind": kind, "what": repr(what)[:200]}) + "\n")
        return Outside(errno.EACCES, f"refused by the throwaway instance's guard: {kind} {what!r}")

    def judge(self, address: object) -> None:
        if not isinstance(address, tuple):  # a unix socket's path: nothing here needs one
            raise self.refuse("unix socket", address)
        host, port = str(address[0]), address[1]
        if host not in HERE or port not in self.ports:
            raise self.refuse("connect", (host, port))

    def cover(self, kind: type) -> None:
        """Guard one socket class. Its own methods are kept and called for what is allowed."""
        connect, connect_ex, sendto = kind.connect, kind.connect_ex, kind.sendto

        def guarded_connect(sock, address, *args):
            self.judge(address)
            return connect(sock, address, *args)

        def guarded_connect_ex(sock, address, *args):
            try:
                self.judge(address)
            except Outside:
                return errno.EACCES
            return connect_ex(sock, address, *args)

        def guarded_sendto(sock, data, *args):
            self.judge(args[-1])
            return sendto(sock, data, *args)

        kind.connect, kind.connect_ex = guarded_connect, guarded_connect_ex
        kind.sendto = guarded_sendto

    def lookups(self, module) -> None:
        for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex"):
            real = getattr(module, name, None)
            if real is None:
                continue

            def guarded(host, *args, _real=real, **kwargs):
                said = host.decode() if isinstance(host, bytes) else host
                if said not in (None, "", *HERE):
                    raise self.refuse("lookup", said) from None
                return _real(host, *args, **kwargs)

            setattr(module, name, guarded)

    def processes(self) -> None:
        def no_process(popen, args, *more, **kwargs):
            raise self.refuse("process", args)

        subprocess.Popen.__init__ = no_process


def drop_proxies() -> list[tuple[str, int]]:
    """Take every proxy setting out of the environment; where they pointed, for the proof."""
    found = []
    for name in [key for key in os.environ if key.lower().endswith("_proxy")]:
        parts = urlsplit(os.environ.pop(name))
        if parts.hostname and parts.port:
            found.append((parts.hostname, parts.port))
    return found


def _classes() -> list[type]:
    """Every socket class of this process: under eventlet the green one and the original too."""
    kinds = [socket.socket]
    if runtime.is_monkey_patched("socket"):
        green = importlib.import_module("eventlet.greenio.base")
        kinds += [green.GreenSocket, runtime.original("socket").socket]
    return list(dict.fromkeys(kinds))


def _modules() -> list:
    """Every module a name is looked up through: eventlet's green socket holds its own copies of
    the functions and asks a resolver of its own."""
    if not runtime.is_monkey_patched("socket"):
        return [socket]
    green = map(importlib.import_module, ("eventlet.green.socket", "eventlet.support.greendns"))
    return [socket, runtime.original("socket"), *green]


def prove(guard: _Guard, proxies: list[tuple[str, int]]) -> None:
    """Try what must fail, each in every way a client could; stop the process if one gets out."""
    import httpx

    targets = [*OUTSIDE, *proxies, ("127.0.0.1", 9)]
    for target in targets:
        for kind in _classes():
            sock = kind(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2)
            try:
                sock.connect(target)
            except Outside:
                pass
            else:
                raise SystemExit(f"the guard let {kind.__name__}.connect reach {target}")
            finally:
                sock.close()
            sock = kind(socket.AF_INET, socket.SOCK_STREAM)
            if sock.connect_ex(target) != errno.EACCES:
                raise SystemExit(f"the guard let {kind.__name__}.connect_ex reach {target}")
            sock.close()
        try:
            socket.create_connection(target, timeout=2)
        except OSError as exc:
            if not isinstance(exc, Outside):
                raise SystemExit(f"{target} was not refused by the guard: {exc!r}") from None
        else:
            raise SystemExit(f"the guard let create_connection reach {target}")
    for url in ("https://outside.example.invalid/", "http://203.0.113.1/"):
        try:
            httpx.get(url, timeout=2)
        except httpx.HTTPError:
            continue
        raise SystemExit(f"the guard let a request reach {url}")
    try:
        subprocess.run(["true"], check=False)
    except Outside:
        pass
    else:
        raise SystemExit("the guard let a process start")
    tried = guard.ledger.read_text(encoding="utf-8").count("\n")
    if tried < (2 * len(_classes()) + 1) * len(targets):
        raise SystemExit("the guard did not write down what it refused")
    guard.ledger.write_text("", encoding="utf-8")  # the proof's own attempts


def start() -> None:
    """Guard this process and prove it. Called before anything else is imported."""
    ports = {int(port) for port in os.environ[PORTS_ENV].split(",") if port}
    ledger = Path(os.environ[LEDGER_ENV])
    ledger.touch()
    proxies = drop_proxies()
    guard = _Guard(ports, ledger)
    for kind in _classes():
        guard.cover(kind)
    for module in _modules():
        guard.lookups(module)
    guard.processes()
    prove(guard, proxies)


if __name__ == "__main__":  # python -m ... [eventlet]: the proof alone, before any instance
    if "eventlet" in sys.argv:
        importlib.import_module("eventlet").monkey_patch()  # as gunicorn's worker does
    start()
    print("proven")
