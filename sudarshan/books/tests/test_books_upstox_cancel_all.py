"""Live Cancel all and the orders the order book shows working (v0.25.0, M6.9).

Upstox's Cancel all (``broker/upstox/api/order_api.cancel_all_orders_api``) sent a cancel only for
an order whose raw status was "open" or "trigger pending", while the order book shows 11 more of
Upstox's statuses as open (``broker/upstox/mapping/order_data._OPEN_STATUSES``): an after-market
order, one being placed or validated, one whose change or cancel is on its way or was refused. The
Orders page counted those orders, marked them "Cancel sent", and they stayed working.

- Always: the answer names the orders the book shows open that were sent no cancel
  (``skipped_orders``), through the service (and the event the Telegram alert reads) to the Orders
  page's route, which says them in words. It answered "No open orders to cancel" when only those
  were working. Nothing new is sent.
- Behind ``SUDARSHAN_CANCEL_ALL_EVERY_OPEN`` (off unless set to on; sudarshan/books/
  cancel_all_flag.py): a cancel for every order the book shows open, by the mapping's own statuses,
  one per order as before, each refusal named in Upstox's own words without its code
  (``refusals``).
- v0.26.0, with the switch on only: one cancel per order id however often the order list shows it,
  and one time for all of them (``CANCEL_ALL_FOR_S``), each request with a limit of its own. What
  it did not reach is named (``note``). The last section below.

The golden vectors (vectors/upstox_cancel_all.json) are one order book with a row in each of the
17 statuses Upstox documents, in the shape GET /v2/order/retrieve-all returns them, and pin for
the switch off and on: every request the fake Upstox receives (with the pacing each was given),
the Upstox module's answer, the service's answer with the event it publishes, and the Orders
page route's answer. The requests with the switch off were recorded from integ/v0.25.0's module
(0fdc0aa3) before this change, which reproduces them byte for byte. The refusal words in the
vectors are invented for the test; Upstox's own are seen on the owner's first Live use.

Only the HTTP client is faked: everything from the route to ``get_api_response`` is the code under
test. Nothing here reaches another host: every proxy setting is dropped, and a connection or a
name lookup for anything but this machine is refused (its own test below).
"""

from __future__ import annotations

import copy
import json
import os
import socket
from pathlib import Path

import httpx
import pytest

import blueprints.orders as orders
import broker.upstox.api.order_api as upstox
import broker.upstox.mapping.order_data as mapping
import services.cancel_all_order_service as cancel_all_service
import utils.session as session_utils
from sudarshan.books import cancel_all_flag

GET_ORDER_BOOK = upstox.get_order_book  # the real one: the conftest stubs it in every test
ROOT = Path(__file__).resolve().parents[3]
VECTORS = json.loads(
    (Path(__file__).parent / "vectors" / "upstox_cancel_all.json").read_text(encoding="utf-8")
)
TOKEN = "test-only-access-token"
_LOCAL = ("127.0.0.1", "::1", "localhost")


# -- No outside connection ---------------------------------------------------------------------


def _refuse_outside(host) -> None:
    if host is not None and str(host) not in _LOCAL:
        raise ConnectionRefusedError(f"this test may not reach {host}")


@pytest.fixture(autouse=True)
def _no_outside_connection(monkeypatch):
    """Every proxy setting is dropped (the session's proxy listens on this machine and forwards
    anywhere), and a connect or a name lookup for anything but this machine is refused before it
    is made. eventlet's green socket, which this guard would not cover, is never in play: the
    process is not monkey-patched (asserted; the suite runs eventlet only in a subprocess)."""
    from utils.runtime import is_monkey_patched

    assert not is_monkey_patched("socket"), "a green socket would pass this guard"
    for name in [n for n in os.environ if n.lower().endswith("_proxy")]:
        monkeypatch.delenv(name)
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex
    real_lookup = socket.getaddrinfo

    def connect(self, address):
        _refuse_outside(address[0] if isinstance(address, tuple) else None)
        return real_connect(self, address)

    def connect_ex(self, address):
        _refuse_outside(address[0] if isinstance(address, tuple) else None)
        return real_connect_ex(self, address)

    def getaddrinfo(host, *args, **kwargs):
        _refuse_outside(host)
        return real_lookup(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


def test_the_guard_refuses_an_outside_host():
    assert not [n for n in os.environ if n.lower().endswith("_proxy")]
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as outside:
        with pytest.raises(ConnectionRefusedError):
            outside.connect(("1.1.1.1", 443))
        with pytest.raises(ConnectionRefusedError):
            outside.connect_ex(("1.1.1.1", 443))
    with pytest.raises(ConnectionRefusedError):
        socket.getaddrinfo("example.com", 443)
    # A real HTTP client gets no further: its connect is refused before a packet leaves.
    with httpx.Client(timeout=2.0) as client, pytest.raises(httpx.ConnectError):
        client.get("https://1.1.1.1/")


# -- The switch -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "on"),
    [
        (None, False), ("", False), ("off", False), ("'off'", False), ("on", True),
        (" ON ", True), ("'on'", True), ("yes", False), ("true", False), ("1", False),
    ],
)  # fmt: skip
def test_the_switch_is_off_unless_it_says_on(monkeypatch, raw, on):
    if raw is None:
        monkeypatch.delenv(cancel_all_flag.ENV, raising=False)
    else:
        monkeypatch.setenv(cancel_all_flag.ENV, raw)
    assert cancel_all_flag.every_open() is on


def test_no_release_file_turns_the_switch_on():
    """Off ships as "not written", which means off. Turning it on is the owner's choice after his
    Live check: a release that lists it on in openalgo-env.conf (the deploy writes it into
    OpenAlgo's .env) changes this test on purpose. Only the Upstox module reads it."""
    assert cancel_all_flag.ENV not in (ROOT / ".sample.env").read_text(encoding="utf-8")
    shipped = ROOT / "sudarshan" / "ops" / "deploy" / "openalgo-env.conf"
    for line in shipped.read_text(encoding="utf-8").splitlines():
        words = line.split("#", 1)[0].split()
        if words and words[0] == cancel_all_flag.ENV:
            assert words[1].strip("'\"").lower() == "off", line
    readers = [
        path.relative_to(ROOT).as_posix()
        for folder in ("blueprints", "broker", "restx_api", "sandbox", "services", "sudarshan")
        for path in (ROOT / folder).rglob("*.py")
        if "/tests/" not in path.as_posix()
        and "cancel_all_flag" in path.read_text(encoding="utf-8")
    ]
    assert readers == ["broker/upstox/api/order_api.py"]


# -- A fake Upstox, behind the real module -----------------------------------------------------


class Clock:
    """The Upstox module's clock in the tests of the time a Cancel all takes: nothing waits."""

    def __init__(self):
        self.now = 5000.0

    def monotonic(self):
        return self.now

    time = monotonic

    def sleep(self, seconds):
        self.now += seconds


class FakeUpstox:
    """Upstox as the HTTP client meets it: ``book`` for the order book, and each cancel answered
    from ``cancels`` by its order id. Every request lands in ``journal``, after the pacing the
    module gave it."""

    def __init__(self, book, cancels):
        self.book = copy.deepcopy(book)
        self.cancels = copy.deepcopy(cancels)
        self.journal: list[dict] = []
        self.clock: Clock | None = None  # set by ``timed``, for the requests that take time
        self.hangs: set[str] = set()  # orders whose cancel Upstox never answers

    def pace(self, category="standard"):
        self.journal.append({"paced": category})

    def _note(self, method, url, headers, options):
        self.journal.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers or {}),
                "options": {name: repr(value) for name, value in sorted(options.items())},
            }
        )

    def get(self, url, headers=None, **options):
        self._note("GET", url, headers, options)
        assert url == "https://api.upstox.com/v2/order/retrieve-all", url
        body = {"status": "success", "data": self.book}
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    def delete(self, url, headers=None, **options):
        self._note("DELETE", url, headers, options)
        orderid = url.split("order_id=", 1)[1]
        if orderid in self.hangs:
            self.clock.now += options.get("timeout", 120.0)  # the shared client's own limit
            raise httpx.ReadTimeout("The read operation timed out")
        answer = self.cancels[orderid]
        return httpx.Response(
            answer["http"], json=answer["body"], request=httpx.Request("DELETE", url)
        )


@pytest.fixture
def world(monkeypatch, _an_order_book_with_nothing_working):
    """The real Upstox module over the fake: the conftest's stub of the order book is put back
    to the real reader (asking for the conftest's fixture orders it first)."""
    fake = FakeUpstox(VECTORS["book"], VECTORS["cancels"])
    monkeypatch.setenv("BROKER_API_KEY", "test-only-broker-key")
    monkeypatch.delenv("SUDARSHAN_RISK_GUARD", raising=False)
    monkeypatch.setattr(upstox, "get_order_book", GET_ORDER_BOOK)
    monkeypatch.setattr(upstox, "get_httpx_client", lambda: fake)
    monkeypatch.setattr(upstox, "apply_rate_limit", fake.pace)
    return fake


def switch(monkeypatch, state: str) -> None:
    """The switch as shipped (not written at all) or on."""
    if state == "on":
        monkeypatch.setenv(cancel_all_flag.ENV, "on")
    else:
        monkeypatch.delenv(cancel_all_flag.ENV, raising=False)


def module_answer(world, monkeypatch, state):
    switch(monkeypatch, state)
    answered = upstox.cancel_all_orders_api({}, TOKEN)
    return world.journal, json.loads(json.dumps(list(answered)))


def service_answer(world, monkeypatch, state):
    switch(monkeypatch, state)
    published = []
    monkeypatch.setattr(cancel_all_service, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(cancel_all_service.bus, "publish", published.append)
    ok, body, code = cancel_all_service.cancel_all_orders_with_auth({}, TOKEN, "upstox", {})
    [event] = published
    return {
        "ok": ok,
        "code": code,
        "body": body,
        "event": {
            "canceled_count": event.canceled_count,
            "failed_count": event.failed_count,
            "response_data": event.response_data,
        },
    }


@pytest.fixture
def client(monkeypatch):
    """The orders blueprint behind a logged-in session, in Live mode (as test_books_exit_answers)."""
    from flask import Flask

    import database.settings_db as settings_db
    from database.latency_db import init_latency_db

    init_latency_db()  # the routes record their latency; a throwaway database (conftest)
    monkeypatch.setattr(session_utils, "is_session_valid", lambda: True)
    monkeypatch.setattr(orders, "get_auth_token", lambda user: TOKEN)
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(cancel_all_service, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(cancel_all_service.bus, "publish", lambda event: None)
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(orders.orders_bp)
    test_client = app.test_client()
    with test_client.session_transaction() as sess:
        sess["user"] = "owner"
        sess["broker"] = "upstox"
    return test_client


def route_answer(world, monkeypatch, client, state):
    switch(monkeypatch, state)
    response = client.post("/cancel_all_orders", json={})
    return {"code": response.status_code, "body": response.get_json()}


# -- The golden vectors ------------------------------------------------------------------------


def requests(journal, state):
    """What the fake Upstox received, for the vectors. Off, as it is. On, each request without the
    limit it was given (v0.26.0), after asserting that it has one."""
    if state == "off":
        return journal
    seen = copy.deepcopy(journal)
    for entry in seen:
        if "method" in entry:
            assert float(entry["options"].pop("timeout")) <= 5.0, entry["url"]
            entry["options"].pop("extensions", None)
    return seen


@pytest.mark.parametrize("state", ["off", "on"])
def test_the_requests_upstox_receives(world, monkeypatch, state):
    """Off, byte for byte what integ/v0.25.0 sent (this case passes on that code too); on, a
    cancel for each of the 13 orders the book shows open."""
    journal, _answered = module_answer(world, monkeypatch, state)
    assert requests(journal, state) == VECTORS[state]["requests"]


@pytest.mark.parametrize("state", ["off", "on"])
def test_the_module_s_answer(world, monkeypatch, state):
    _journal, answered = module_answer(world, monkeypatch, state)
    assert answered == VECTORS[state]["module_answer"]


@pytest.mark.parametrize("state", ["off", "on"])
def test_the_service_s_answer_and_the_event_it_publishes(world, monkeypatch, state):
    assert service_answer(world, monkeypatch, state) == VECTORS[state]["service"]
    assert requests(world.journal, state) == VECTORS[state]["requests"]


@pytest.mark.parametrize("state", ["off", "on"])
def test_the_orders_page_route_s_answer(world, monkeypatch, client, state):
    assert route_answer(world, monkeypatch, client, state) == VECTORS[state]["route"]
    assert requests(world.journal, state) == VECTORS[state]["requests"]


def _shown_open(row) -> bool:
    """What the order book shows as open, asked of the mapping itself."""
    return mapping.normalize_order_status(row.get("status")) == "open"


def test_the_vectors_cover_every_status_upstox_documents():
    shown_open = {row["order_id"] for row in VECTORS["book"] if _shown_open(row)}
    statuses = {row["status"] for row in VECTORS["book"]}
    assert len(statuses) == len(VECTORS["book"]) == 17
    documented = mapping._CANCELLED_STATUSES - {"CANCELED"}  # the other spelling is not Upstox's
    assert {status.upper() for status in statuses} == (
        mapping._OPEN_STATUSES
        | mapping._COMPLETE_STATUSES
        | mapping._REJECTED_STATUSES
        | documented
    )
    off = VECTORS["off"]["module_answer"]
    # Off: the two it always took, and the other eleven named, not sent.
    assert sorted(off[0] + off[3]["skipped_orders"]) == sorted(shown_open)
    assert len(off[0]) == 2 and len(off[3]["skipped_orders"]) == 11
    # On: one cancel for each order the book shows open, and none for a final one.
    sent = [
        r["url"].split("=")[1] for r in VECTORS["on"]["requests"] if r.get("method") == "DELETE"
    ]
    assert sorted(sent) == sorted(shown_open) and len(sent) == len(set(sent)) == 13


# -- One list, never a copy --------------------------------------------------------------------


def test_the_switch_on_takes_the_mapping_s_own_statuses(world, monkeypatch):
    """The order book's set decides: take "modified" out of it and Cancel all no longer cancels
    (or names) such an order."""
    monkeypatch.setattr(mapping, "_OPEN_STATUSES", mapping._OPEN_STATUSES - {"MODIFIED"})
    journal, answered = module_answer(world, monkeypatch, "on")
    modified = next(row["order_id"] for row in VECTORS["book"] if row["status"] == "modified")
    sent = [entry["url"] for entry in journal if entry.get("method") == "DELETE"]
    assert len(sent) == 12
    assert not any(url.endswith(modified) for url in sent)
    assert modified not in answered[0] + answered[1]


# -- What the Orders page is told when only orders Cancel all leaves are working ----------------


def test_only_orders_it_leaves_working_is_not_no_open_orders(world, monkeypatch, client):
    """The book holds an after-market order and a filled one: with the switch off nothing is sent
    and the answer names the order still working; it said "No open orders to cancel"."""
    amo = next(r for r in world.book if r["status"] == "after market order req received")
    filled = next(r for r in world.book if r["status"] == "complete")
    world.book[:] = [amo, filled]
    answer = route_answer(world, monkeypatch, client, "off")
    assert answer == {
        "code": 200,
        "body": {
            "status": "info",
            "message": (
                "No order was cancelled. 1 working order was not included. Cancel it on its own "
                "in Orders, or wait a moment if it was placed, changed or cancelled just now."
            ),
            "canceled_orders": [],
            "failed_cancellations": [],
            "skipped_orders": [amo["order_id"]],
        },
    }
    assert [entry.get("method") for entry in world.journal if "method" in entry] == ["GET"]


def test_with_the_switch_on_an_after_market_order_is_cancelled(world, monkeypatch, client):
    amo = next(r for r in world.book if r["status"] == "after market order req received")
    world.book[:] = [amo]
    answer = route_answer(world, monkeypatch, client, "on")
    assert answer["code"] == 200
    assert answer["body"]["canceled_orders"] == [amo["order_id"]]
    assert "skipped_orders" not in answer["body"]


def test_with_nothing_working_the_answer_says_so_in_the_sandboxs_words(world, monkeypatch, client):
    """The answer is as before but for its sentence (v0.25.0 review 2, L5): "No open orders
    to cancel" became the sandbox's and the toast's "No working orders to cancel."."""
    world.book[:] = [r for r in world.book if not _shown_open(r)]
    for state in ("off", "on"):
        assert route_answer(world, monkeypatch, client, state) == {
            "code": 200,
            "body": {"status": "info", "message": "No working orders to cancel."},
        }


# -- A single cancel says why Upstox refused it (v0.26.0) --------------------------------------


def test_a_single_cancel_refused_says_so_in_upstox_s_words_without_the_code(world):
    """It answered "Failed to cancel order", which names no cause: Upstox's error body carries its
    words under ``errors``, with no top-level message. The request is as before (the journal of
    the tests above), and ``keep_words`` still adds them on their own for Cancel all."""
    words = "Order is being modified. Try again later."
    refused = next(r for r in world.book if r["status"] == "modify pending")["order_id"]
    assert upstox.cancel_order(refused, TOKEN) == ({"status": "error", "message": words}, 400)
    assert upstox.cancel_order(refused, TOKEN, keep_words=True) == (
        {"status": "error", "message": words, "upstox_words": words},
        400,
    )


# -- What a refused cancel or change says (v0.26.0) ----------------------------------------------


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (
            {"status": "error", "errors": [{"errorCode": "UDAPI1", "message": "Price is off."}]},
            "Price is off.",
        ),
        (
            {"status": "error", "errors": [{"message": "UDAPI100050: Order is complete"}]},
            "Order is complete",
        ),
        ({"status": "error", "message": "Order already completed"}, "Order already completed"),
        ({"status": "error", "errors": []}, None),
        ({"status": "error"}, None),
    ],
)
def test_a_refused_cancel_or_change_names_upstox_s_reason_or_keeps_the_old_words(
    monkeypatch, body, said
):
    monkeypatch.setattr(upstox, "get_api_response", lambda *args, **kwargs: dict(body))
    monkeypatch.setattr(upstox, "transform_modify_order_data", lambda data: {})
    assert upstox.cancel_order("251021000000001", TOKEN) == (
        {"status": "error", "message": said or "Failed to cancel order"},
        400,
    )
    answer, code = upstox.modify_order({"orderid": "251021000000001"}, TOKEN)
    assert code == 400
    assert answer == {"status": "error", "message": said or "Failed to modify order"}


# -- One cancel per order, within one time (v0.26.0, the switch on) ------------------------------


def working(number, **row):
    """An open order of an invented account, ``number`` in its id."""
    template = next(r for r in VECTORS["book"] if r["status"] == "open")
    return {**template, "order_id": f"2612230000{number:05d}", **row}


@pytest.fixture
def timed(world, monkeypatch):
    """The fake with a clock: a cancel it never answers takes as long as its request allows, and
    every other order it knows is cancelled at once."""
    world.clock = Clock()
    monkeypatch.setattr(upstox, "time", world.clock)
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: "NIFTY29DEC2625900CE")

    def holds(rows, hangs=()):
        world.book[:] = rows
        for row in rows:
            done = {"status": "success", "data": {"order_id": row["order_id"]}}
            world.cancels[row["order_id"]] = {"http": 200, "body": done}
        world.hangs = {rows[at]["order_id"] for at in hangs}
        return [row["order_id"] for row in rows]

    world.holds = holds
    return world


def cancels_sent(world) -> list[str]:
    return [e["url"].split("order_id=")[1] for e in world.journal if e.get("method") == "DELETE"]


def test_an_order_listed_twice_gets_one_cancel(timed, monkeypatch):
    first, second = working(1), working(2)
    timed.holds([first, second, copy.deepcopy(first)])
    _journal, answered = module_answer(timed, monkeypatch, "on")
    assert cancels_sent(timed) == [first["order_id"], second["order_id"]]
    assert answered == [[first["order_id"], second["order_id"]], [], []]


@pytest.mark.parametrize("ended", ["complete", "cancelled", "rejected"])
@pytest.mark.parametrize("ended_first", [True, False])
def test_an_order_that_one_row_shows_ended_gets_none(
    timed, monkeypatch, client, ended, ended_first
):
    rows = [working(1, status=ended), working(1)]
    timed.holds(rows if ended_first else rows[::-1])
    answer = route_answer(timed, monkeypatch, client, "on")
    assert cancels_sent(timed) == []
    assert answer["body"] == {"status": "info", "message": "No working orders to cancel."}


def test_with_upstox_not_answering_every_order_still_gets_a_cancel_within_the_time(
    timed, monkeypatch, client
):
    """13 orders and no answer to any cancel: it took 13 times 120 s (26 minutes)."""
    ids = timed.holds([working(n) for n in range(13)], hangs=range(13))
    began = timed.clock.now
    answer = route_answer(timed, monkeypatch, client, "on")
    assert cancels_sent(timed) == ids
    assert timed.clock.now - began <= upstox.CANCEL_ALL_FOR_S + 1
    assert answer["code"] == 502
    assert answer["body"]["not_confirmed_cancellations"] == ids
    assert "13 are not confirmed and may have gone through" in answer["body"]["message"]
    assert "skipped_orders" not in answer["body"]


def test_what_the_time_did_not_reach_is_named_and_counted(timed, monkeypatch, client):
    """40 orders, no answer to any: each cancel has two seconds at least, so 15 are sent in the
    30, and the other 25 are said to be still open, by name, and what to do."""
    ids = timed.holds([working(n) for n in range(40)], hangs=range(40))
    began = timed.clock.now
    answer = route_answer(timed, monkeypatch, client, "on")
    sent = cancels_sent(timed)
    assert sent == ids[:15] and timed.clock.now - began <= upstox.CANCEL_ALL_FOR_S + 2
    note = (
        "Cancel all ran out of time before it reached 25 working orders, so they are "
        "still open: " + "BUY 65 NIFTY 25900 CE, " * 4 + "BUY 65 NIFTY 25900 CE and 20 more. "
        "Cancel them in Orders, or send Cancel all again."
    )
    assert answer["code"] == 502
    assert answer["body"]["not_confirmed_cancellations"] == sent
    assert answer["body"]["skipped_orders"] == ids[15:]
    assert answer["body"]["note"] == note
    assert answer["body"]["message"].endswith(f"before cancelling again. {note}")


def test_one_order_that_hangs_does_not_cost_the_others_their_cancel(timed, monkeypatch, client):
    ids = timed.holds([working(n) for n in range(13)], hangs=[0])
    began = timed.clock.now
    answer = route_answer(timed, monkeypatch, client, "on")
    assert answer["body"]["canceled_orders"] == ids[1:]
    assert answer["body"]["not_confirmed_cancellations"] == ids[:1]
    assert timed.clock.now - began <= upstox.CANCEL_LIMIT_S


def test_a_cancel_alone_waits_five_seconds_at_most_and_the_last_is_never_cut_short(
    timed, monkeypatch
):
    timed.holds([working(1)], hangs=[0])
    began = timed.clock.now
    module_answer(timed, monkeypatch, "on")
    assert timed.clock.now - began == upstox.CANCEL_LIMIT_S
    limits = [float(e["options"]["timeout"]) for e in timed.journal if e.get("method") == "DELETE"]
    assert limits == [upstox.CANCEL_LIMIT_S]
    # Even with 40 to send, each has the two seconds Upstox needs to answer on a slow day.
    timed.journal.clear()
    timed.holds([working(n) for n in range(40)], hangs=range(40))
    module_answer(timed, monkeypatch, "on")
    limits = [float(e["options"]["timeout"]) for e in timed.journal if e.get("method") == "DELETE"]
    assert min(limits) >= upstox.CANCEL_AT_LEAST_S


def test_a_turn_at_the_pacer_after_the_time_is_not_waited_for(timed, monkeypatch, client):
    """Upstox's budget is used up after five requests and the sixth's turn is a minute away: it is
    not sent then, its slot is given back, and its order is named as still open. It waited, up to
    half an hour under eventlet, and cancelled an order the trader may have placed since."""
    from broker.upstox.api import rate_limiter

    monkeypatch.setattr(rate_limiter, "time", timed.clock)
    pacer = rate_limiter.SlidingWindowLimiter("orders", 5, 5, 5, kind="order")
    monkeypatch.setattr(
        upstox, "apply_rate_limit", lambda kind="standard": kind == "order" and pacer.acquire()
    )
    ids = timed.holds([working(n) for n in range(7)])
    began = timed.clock.now
    answer = route_answer(timed, monkeypatch, client, "on")
    assert cancels_sent(timed) == ids[:5] and timed.clock.now - began < 5
    assert answer["code"] == 200 and answer["body"]["canceled_orders"] == ids[:5]
    assert answer["body"]["skipped_orders"] == ids[5:]
    assert "before it reached 2 working orders, so they are still open" in answer["body"]["message"]
    assert pacer.depth() == 5  # nothing is left booked for later


def test_the_order_list_is_read_within_a_limit_of_its_own(timed, monkeypatch):
    timed.holds([working(1)])
    module_answer(timed, monkeypatch, "on")
    [read] = [e for e in timed.journal if e.get("method") == "GET"]
    assert float(read["options"]["timeout"]) == upstox.CANCEL_ALL_READ_S
    # Inside a caller's shorter limit (the kill switch's four seconds) that one stands.
    timed.journal.clear()
    token = upstox._READ_LIMIT.set(4.0)
    try:
        module_answer(timed, monkeypatch, "on")
    finally:
        upstox._READ_LIMIT.reset(token)
    [read] = [e for e in timed.journal if e.get("method") == "GET"]
    assert float(read["options"]["timeout"]) == 4.0


def test_an_order_list_that_does_not_come_cancels_nothing_and_says_so(timed, monkeypatch):
    def hangs(url, headers=None, **options):
        raise httpx.ReadTimeout("The read operation timed out")

    monkeypatch.setattr(timed, "get", hangs)
    answered = service_answer_of_any_event(timed, monkeypatch)
    assert cancels_sent(timed) == []
    assert answered == (
        False,
        "Nothing was cancelled: the orders could not be read from the broker. "
        "Check Orders and try again.",
        424,
    )


def service_answer_of_any_event(world, monkeypatch):
    switch(monkeypatch, "on")
    monkeypatch.setattr(cancel_all_service, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(cancel_all_service.bus, "publish", lambda event: None)
    ok, body, code = cancel_all_service.cancel_all_orders_with_auth({}, TOKEN, "upstox", {})
    return ok, body["message"], code


def test_a_name_that_cannot_be_looked_up_never_costs_the_answer(timed, monkeypatch, client):
    """The cancels have gone by then: what became of them is said, the order by Upstox's name."""

    def broken(token, exchange):
        raise RuntimeError("the symbol table is locked")

    ids = timed.holds([working(n) for n in range(16)], hangs=range(16))
    monkeypatch.setattr(upstox, "get_symbol", broken)
    answer = route_answer(timed, monkeypatch, client, "on")
    assert answer["body"]["skipped_orders"] == ids[15:]
    assert (
        "before it reached 1 working order, so it is still open: "
        "BUY 65 NIFTY 25900 CE 29 DEC 26. Cancel it in Orders" in answer["body"]["note"]
    )


def test_a_run_inside_another_ends_when_the_earlier_one_does(timed):
    """The kill switch gives its cancels one time; Cancel all's own inside it is no longer."""
    with upstox.cancels_within(10):
        with upstox.cancels_within(30):
            timed.clock.now += 10
            assert upstox.cancel_time_over() and upstox.cancel_limit() == 0
        assert upstox.cancel_order("261223000000001", TOKEN) == (upstox.CANCEL_NOT_REACHED, 429)
    assert not upstox.cancel_time_over() and upstox.cancel_limit() is None
    assert [e for e in timed.journal if "method" in e] == []


def test_the_alert_on_telegram_says_the_note(timed, monkeypatch):
    from sudarshan.books import telegram_words

    timed.holds([working(n) for n in range(16)], hangs=range(16))
    answered = service_answer(timed, monkeypatch, "on")
    told = telegram_words.cancel_all_left_lines(answered["event"]["response_data"])
    [said] = [line for line in told if "ran out of time" in line]
    assert "1 working order, so it is still open: BUY 65 NIFTY 25900 CE" in said
    assert not any("not included" in line for line in told)
