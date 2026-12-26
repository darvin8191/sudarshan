"""A refusal given before the body was read must not cost the next request of that connection
(sudarshan/small_body.py).

First gunicorn's own reader on a pair of sockets, where every step is in our hands: what the
defect is, and that it is gone. Then a real worker, eventlet and gthread. No test here waits by a
clock: the next request has come when it can be seen on the connection.
"""

from __future__ import annotations

import io
import os
import select
import signal
import socket
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from sudarshan import small_body
from utils import runtime

pytestmark = pytest.mark.skipif(os.name != "posix", reason="gunicorn is POSIX")

REPO = Path(__file__).resolve().parents[2]
BODY = b'{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}'
HEAD = b"POST /mcp HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(BODY)
NEXT = b"GET /next HTTP/1.1\r\nHost: x\r\n\r\n"


@pytest.fixture
def gthread(monkeypatch):
    monkeypatch.setattr(runtime, "gthread_active", lambda: True)


def refuses(environ, start_response):
    """The assistant's door for somebody without a right: it answers and reads nothing."""
    start_response("401 Unauthorized", [("Content-Length", "2")])
    return [b"no"]


class Kept:
    """One kept connection as the worker holds it: both its ends, and gunicorn's reader."""

    def __init__(self):
        from gunicorn.config import Config
        from gunicorn.http.parser import RequestParser

        self.theirs, self.ours = socket.socketpair()
        self.cfg = Config()
        self.parser = RequestParser(self.cfg, self.ours, ("127.0.0.1", 1))

    def ask(self, app) -> bool:
        """A request whose body comes after its head, ``app``'s answer to it, and the next request
        before gunicorn clears up. True when the next one is still there for the worker to see."""
        from gunicorn.http import wsgi

        self.theirs.sendall(HEAD)
        request = next(self.parser)
        self.theirs.sendall(BODY)
        _, environ = wsgi.create(request, self.ours, ("127.0.0.1", 1), ("127.0.0.1", 2), self.cfg)
        assert b"".join(app(environ, lambda *said: None)) == b"no"
        self.theirs.sendall(NEXT)
        self.parser.finish_body()
        return bool(select.select([self.ours], [], [], 0)[0])

    def close(self) -> None:
        self.theirs.close()
        self.ours.close()


@pytest.fixture
def kept():
    pytest.importorskip("gunicorn", reason="gunicorn is installed by the production installer")
    made = Kept()
    yield made
    made.close()


def test_gunicorn_alone_takes_the_next_request_with_the_body_nobody_read(kept):
    """The defect itself. A gunicorn that has mended it needs no small_body.py any more."""
    if kept.ask(refuses):
        pytest.skip("this gunicorn leaves the next request where the worker sees it")


def test_with_the_body_read_first_the_next_request_is_still_there(kept, gthread):
    assert kept.ask(small_body.SmallBodyFirst(refuses))
    assert next(kept.parser).path == "/next"


def test_gunicorns_reader_alone_does_not_turn_a_process_into_a_worker():
    """The tests above load it in the process every other test runs in, and utils/runtime.py tells a
    gunicorn worker by the module of its base class."""
    pytest.importorskip("gunicorn", reason="gunicorn is installed by the production installer")
    loads = "import sys, gunicorn.config, gunicorn.http.parser, gunicorn.http.wsgi; "
    said = subprocess.run(
        [sys.executable, "-c", f"{loads}print('gunicorn.workers.base' in sys.modules)"],
        capture_output=True, text=True, timeout=60, check=True,
    )  # fmt: skip
    assert said.stdout.strip() == "False"


class Counted(io.BytesIO):
    """A body that tells how much of it was asked for."""

    def __init__(self, data: bytes):
        super().__init__(data)
        self.asked: list[int | None] = []

    def read(self, size=None):
        self.asked.append(size)
        return super().read(size)


def through(environ: dict) -> tuple[bytes, object]:
    """What the app inside reads, and the body it was given."""
    seen: list = []

    def app(inner, start_response):
        seen.append(inner["wsgi.input"])
        return [inner["wsgi.input"].read()]

    return b"".join(small_body.SmallBodyFirst(app)(environ, lambda *said: None)), seen[0]


@pytest.mark.parametrize("length", [1, 2, 8192, small_body.MAX_BYTES])
def test_the_app_reads_the_same_bytes(gthread, length):
    data = os.urandom(length)
    given = Counted(data)
    read, body = through({"CONTENT_LENGTH": str(length), "wsgi.input": given})
    assert read == data and body is not given
    assert given.asked == [length]  # its own bytes and not one more


def test_a_sender_who_left_in_the_middle_gives_the_app_what_came(gthread):
    assert through({"CONTENT_LENGTH": "10", "wsgi.input": Counted(b"half")})[0] == b"half"


@pytest.mark.parametrize("environ", [
    {}, {"CONTENT_LENGTH": ""}, {"CONTENT_LENGTH": "0"},
    {"CONTENT_LENGTH": str(small_body.MAX_BYTES + 1)}, {"CONTENT_LENGTH": "9" * 5000},
    {"CONTENT_LENGTH": "-5"}, {"CONTENT_LENGTH": "5.0"}, {"CONTENT_LENGTH": "five"},
    {"CONTENT_LENGTH": "\u0665"},  # a five of another script: a digit to Python, none to HTTP
    {"HTTP_TRANSFER_ENCODING": "chunked"},
    {"HTTP_TRANSFER_ENCODING": "chunked", "CONTENT_LENGTH": "5"},
])  # fmt: skip
def test_no_body_a_long_one_and_one_of_unknown_length_are_left_alone(gthread, environ):
    given = Counted(b"hello")
    assert through({**environ, "wsgi.input": given}) == (b"hello", given)
    assert given.asked == [None]  # by the app alone


def test_under_eventlet_and_the_development_server_nothing_is_touched(monkeypatch):
    monkeypatch.setattr(runtime, "gthread_active", lambda: False)
    given = Counted(b"hello")
    assert through({"CONTENT_LENGTH": "5", "wsgi.input": given}) == (b"hello", given)
    assert given.asked == [None]


APP = textwrap.dedent(
    '''
    """Refuses a POST and reads nothing of it. It says when the request's head has come (its body is
    sent only then), and its answer is over once the next request can be seen on the connection."""
    import os, socket, time

    from sudarshan.small_body import SmallBodyFirst

    class Answer:
        def __init__(self, said, link):
            self.said, self.link = said, link

        def __iter__(self):
            return iter([self.said])

        def close(self):
            while (here := self.link.recv(8192, socket.MSG_PEEK)) and b"/next" not in here:
                time.sleep(0.01)

    def refuses(environ, start_response):
        said = type(environ["wsgi.input"]).__name__.encode()
        start_response("401 Unauthorized", [("Content-Length", str(len(said)))])
        return Answer(said, environ["gunicorn.socket"]) if environ["PATH_INFO"] == "/mcp" else [said]

    inside = SmallBodyFirst(refuses)

    def app(environ, start_response):
        if environ["PATH_INFO"] == "/mcp":
            os.write(int(os.environ["HEAD_HAS_COME"]), b"h")
        return inside(environ, start_response)
    '''
)


def answer(link: socket.socket) -> bytes:
    """The body of one answer."""
    got, length = b"", None
    while length is None or len(got) < length:
        more = link.recv(4096)
        assert more, f"the worker closed the connection after {got!r}"
        got += more
        if length is None and b"\r\n\r\n" in got:
            head, _, got = got.partition(b"\r\n\r\n")
            length = next(int(line.split(b":")[1]) for line in head.split(b"\r\n")
                          if line.lower().startswith(b"content-length:"))  # fmt: skip
    return got


@pytest.fixture(params=["eventlet", "gthread"])
def worker(request, tmp_path):
    """A real worker of each kind on the small app: its name, the port it listens on, where it says
    that a head has come, and its log."""
    pytest.importorskip("gunicorn", reason="gunicorn is installed by the production installer")
    if request.param == "eventlet":
        pytest.importorskip("eventlet", reason="eventlet is installed by the production installer")
    (tmp_path / "small_body_app.py").write_text(APP, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "GUNICORN_CMD_ARGS"}
    env["PYTHONPATH"] = os.pathsep.join(
        [str(tmp_path), str(REPO), *filter(None, [env.get("PYTHONPATH")])]
    )
    log = tmp_path / "gunicorn.log"
    head_has_come, says_so = os.pipe()
    env.update(HEAD_HAS_COME=str(says_so), XDG_RUNTIME_DIR=str(tmp_path))
    # listened on here and handed on: a request sent before the worker is up waits in its queue
    with socket.create_server(("127.0.0.1", 0)) as listener, log.open("wb") as sink:
        port = listener.getsockname()[1]
        process = subprocess.Popen(
            [sys.executable, "-m", "gunicorn", "--worker-class", request.param, "--workers", "1",
             *(["--threads", "4"] if request.param == "gthread" else []), "--keep-alive", "75",
             "--bind", f"fd://{listener.fileno()}", "--graceful-timeout", "1", "small_body_app:app"],
            cwd=tmp_path, env=env, stdout=sink, stderr=subprocess.STDOUT, start_new_session=True,
            pass_fds=[listener.fileno(), says_so],
        )  # fmt: skip
    os.close(says_so)  # gunicorn's alone now: when it has gone, the reading end says so
    yield request.param, port, head_has_come, log
    os.close(head_has_come)
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=20)


def test_a_real_worker_answers_the_request_after_a_refusal(worker):
    kind, port, head_has_come, log = worker
    # 60 s: a worker that never answers ends the test, and nothing is measured by it
    with socket.create_connection(("127.0.0.1", port), timeout=60) as link:
        try:
            link.sendall(HEAD)
            assert os.read(head_has_come, 1) == b"h", log.read_text()[-4000:]
            link.sendall(BODY)
            first = answer(link)
            link.sendall(NEXT)
            assert answer(link)  # the one that was lost
        except OSError as error:
            raise AssertionError(f"{error!r}\n{log.read_text()[-4000:]}") from error
    # read before the app ran under gthread, gunicorn's own body under eventlet
    assert first == {"gthread": b"BytesIO", "eventlet": b"Body"}[kind]
