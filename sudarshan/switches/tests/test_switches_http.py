"""D25: how root's program asks a service how it is: one GET on this server, and one end to it.

The security review of 25 Dec (finding 2) held the program for as long as it liked with a service that
sent a byte now and then, because each byte began the wait anew. Real sockets here, on loopback, and
each case is held to the clock: the answer is there in time as a whole, or it is none.
"""

from __future__ import annotations

import contextlib
import socket
import threading
import time

import pytest

from sudarshan.switches.root import helper

LIMIT_S = 0.6
#: What a busy machine may add to it.
SPARE_S = 1.5


@pytest.fixture
def service():
    """``service(talk)``: the address of a listener whose every caller is handed to ``talk``."""
    open_, over = [], threading.Event()

    def start(talk) -> str:
        listener = socket.create_server(("127.0.0.1", 0))
        open_.append(listener)

        def answer(caller: socket.socket) -> None:
            with caller, contextlib.suppress(OSError):
                caller.recv(4096)
                talk(caller)

        def serve() -> None:
            with contextlib.suppress(OSError):
                while True:
                    caller, _ = listener.accept()
                    threading.Thread(target=answer, args=(caller,), daemon=True).start()

        threading.Thread(target=serve, daemon=True).start()
        return f"http://127.0.0.1:{listener.getsockname()[1]}/health"

    start.over = over
    yield start
    over.set()
    for listener in open_:
        listener.close()


def drip(first: bytes, again: bytes, over: threading.Event):
    """Sends ``first``, then ``again`` twenty times a second until the test is over."""

    def talk(caller: socket.socket) -> None:
        caller.sendall(first)
        while not over.wait(0.05):
            caller.sendall(again)

    return talk


OK = b"HTTP/1.1 200 OK\r\n"
SLOW = {
    "nothing at all": (b"", b""),
    "the first line letter by letter": (b"HTTP/1.1 2", b"0"),
    "headers without end": (OK, b"X-More: 1\r\n"),
    "a body without end": (OK + b"\r\n", b" "),
    "a body shorter than it says": (OK + b"Content-Length: 900000\r\n\r\n{", b" "),
    "a chunked body without end": (OK + b"Transfer-Encoding: chunked\r\n\r\n", b"1\r\n \r\n"),
}


@pytest.mark.parametrize("case", SLOW)
def test_an_answer_that_drips_in_is_no_answer_and_costs_no_more_than_its_limit(service, case):
    url = service(drip(*SLOW[case], service.over))
    began = time.monotonic()
    assert helper.http_get(url, timeout=LIMIT_S) is None
    assert LIMIT_S * 0.8 <= time.monotonic() - began < LIMIT_S + SPARE_S


@pytest.mark.parametrize(
    ("said", "answer"),
    [
        (OK + b"Content-Length: 2\r\n\r\n{}", (200, b"{}")),
        (OK + b"\r\n{}", (200, b"{}")),
        (OK + b"Transfer-Encoding: chunked\r\n\r\n1\r\n{\r\n1\r\n}\r\n0\r\n\r\n", (200, b"{}")),
        (b"HTTP/1.1 503 Busy\r\nContent-Length: 0\r\n\r\n", (503, b"")),
        (b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:1/x\r\nContent-Length: 0\r\n\r\n", (302, b"")),
        (b"", None),
        (b"what?\r\n\r\n", None),
    ],
    ids=["whole", "to the end", "chunked", "busy", "elsewhere", "hung up", "no such words"],
)  # fmt: skip
def test_what_a_service_says_is_taken_as_it_is_and_nothing_is_followed(service, said, answer):
    assert helper.http_get(service(lambda caller: caller.sendall(said))) == answer


def test_nobody_there_and_a_flood(service):
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
    assert helper.http_get(f"http://127.0.0.1:{port}/health") is None
    flood = service(lambda caller: caller.sendall(OK + b"\r\n" + b"x" * (helper.MAX_BODY * 3)))
    status, body = helper.http_get(flood)
    assert (status, len(body)) == (200, helper.MAX_BODY)


def test_no_proxy_is_asked_whatever_the_environment_names(service, monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    assert helper.http_get(service(lambda caller: caller.sendall(OK + b"\r\n{}"))) == (200, b"{}")


def test_a_change_whose_service_drips_is_put_back_and_told(server, service, monkeypatch):
    """The review's own case: the program is through, the old line is back, and the owner knows."""
    slow = service(drip(OK + b"\r\n", b" ", service.over))
    monkeypatch.setitem(helper.UNITS, "alerts", helper.Unit(5582, wait_s=2.0))

    def ask(url: str):
        if server.env["alerts"].get("SUDARSHAN_MARKET_ALERTS") == "on":
            return helper.http_get(slow, timeout=0.2)
        return server._ask(url)

    server.host.ask = ask
    began = time.monotonic()
    answer = server.ask_for("market_alerts", "on")
    assert time.monotonic() - began < 10
    assert (answer["outcome"], answer["why"]) == ("put_back", "down")
    assert server.host.current("market_alerts") == "off"
    assert [event["kind"] for event in server.told()] == ["switch_put_back"]
