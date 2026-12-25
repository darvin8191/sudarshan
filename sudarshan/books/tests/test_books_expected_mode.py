"""An order from the app that names the mode it was decided in (D22, `expected_mode.py`).

The quick-order screen can send on one press, and Live and Analyze can be switched from another
device between its look at the mode and the order. The request says which mode it was decided
in; the server refuses, with a sentence, when the pipe the order is about to take is the other
one, on the same read that picks the pipe. A request without the field goes as it always did.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

# Here, not in a test: once a test runs, pytest has put sudarshan/ first on the import path, and its
# portfolio/ hides OpenAlgo's from restx_api. Alone, this file failed so.
import restx_api  # noqa: F401
from sudarshan.books import expected_mode
from sudarshan.books.expected_mode import expecting, refusal

X = "NIFTY17NOV2625900CE"
ORDER = {
    "apikey": "key", "strategy": "Quick order", "symbol": X, "exchange": "NFO", "action": "BUY",
    "quantity": 65, "pricetype": "MARKET", "product": "MIS",
}  # fmt: skip


# -- the rule ------------------------------------------------------------------------------------


def test_a_request_that_names_no_mode_is_never_refused():
    assert refusal(True) is None and refusal(False) is None
    with expecting(None):
        assert refusal(True) is None and refusal(False) is None


@pytest.mark.parametrize(("named", "analyze"), [("analyze", True), ("live", False)])
def test_an_order_decided_in_the_mode_it_goes_to_is_sent(named, analyze):
    with expecting(named):
        assert refusal(analyze) is None


def test_an_order_decided_in_analyze_is_refused_once_the_app_is_live():
    with expecting("analyze"):
        ok, body, status = refusal(False)
    assert (ok, status) == (False, 412)
    assert body == {
        "status": "error",
        "message": "The app was switched to Live meanwhile. Nothing was sent.",
        "mode_changed": True,
        "platform_mode": "live",
    }


def test_an_order_decided_in_live_is_refused_once_the_app_analyzes():
    with expecting("live"):
        _ok, body, status = refusal(True)
    assert status == 412 and body["platform_mode"] == "analyze"
    assert body["message"] == "The app was switched to Analyze mode meanwhile. Nothing was sent."


@pytest.mark.parametrize("named", ["LIVE", " live", "sandbox", "", True, 1, ["live"], {}])
def test_a_mode_that_is_neither_word_is_refused_in_both_modes_never_guessed(named):
    with expecting(named):
        for analyze in (True, False):
            _ok, body, status = refusal(analyze)
            assert status == 412 and body["message"] == expected_mode.NOT_UNDERSTOOD


def test_the_mode_is_forgotten_when_its_request_ends_even_one_that_raised():
    with pytest.raises(RuntimeError), expecting("analyze"):
        raise RuntimeError("the view broke")
    assert refusal(False) is None


# -- taken off the request -------------------------------------------------------------------------


def _app():
    from flask import Flask

    return Flask(__name__)


def test_the_field_is_taken_off_the_body_before_the_view_reads_it_and_held_while_it_runs():
    from flask import request

    seen = {}

    @expected_mode.from_request
    def view():
        seen["body"] = dict(request.json)
        seen["refusal"] = refusal(False)
        return "done"

    with _app().test_request_context(json={**ORDER, "expected_mode": "analyze"}):
        assert view() == "done"
    assert seen["body"] == ORDER  # the order's schema never sees a field it does not know
    assert seen["refusal"][2] == 412
    assert refusal(False) is None


@pytest.mark.parametrize("body", [ORDER, [1, 2], "text", None])
def test_a_body_without_the_field_or_that_is_no_object_changes_nothing(body):
    @expected_mode.from_request
    def view():
        return refusal(True), refusal(False)

    with _app().test_request_context(json=body):
        assert view() == (None, None)


# -- where an order takes its pipe -----------------------------------------------------------------


class _Pipes:
    """The place-order service with both pipes recorded and the toggle read from a script."""

    def __init__(self, monkeypatch, reads):
        import services.place_order_service as service
        import services.sandbox_service as sandbox

        self.service = service
        self.reads = list(reads)
        self.read = 0
        self.sandbox: list[str] = []
        self.broker: list[str] = []

        def get_analyze_mode():
            self.read += 1
            return self.reads[min(self.read, len(self.reads)) - 1]

        def sandbox_place_order(order, api_key, original, prefetched_quote=None):
            self.sandbox.append(order["symbol"])
            return True, {"status": "success", "orderid": "S1", "mode": "analyze"}, 200

        class Broker:
            @staticmethod
            def place_order_api(order, auth_token):
                self.broker.append(order["symbol"])
                return type("Res", (), {"status": 200})(), {"status": "success"}, "L1"

        monkeypatch.setattr(service, "get_analyze_mode", get_analyze_mode)
        monkeypatch.setattr(sandbox, "sandbox_place_order", sandbox_place_order)
        monkeypatch.setattr(service, "import_broker_module", lambda broker: Broker)
        monkeypatch.setattr(service.bus, "publish", lambda event: None)

    def place(self):
        return self.service.place_order_with_auth(dict(ORDER), "token", "upstox", dict(ORDER))


def test_a_buy_decided_in_analyze_is_not_sent_to_the_broker_when_the_app_went_live(monkeypatch):
    pipes = _Pipes(monkeypatch, [False])
    with expecting("analyze"):
        ok, body, status = pipes.place()
    assert (ok, status) == (False, 412) and body["platform_mode"] == "live"
    assert body["message"] == "The app was switched to Live meanwhile. Nothing was sent."
    assert pipes.broker == [] and pipes.sandbox == []


def test_an_exit_decided_in_live_is_not_sent_to_the_sandbox_when_the_app_analyzes(monkeypatch):
    pipes = _Pipes(monkeypatch, [True])
    with expecting("live"):
        ok, body, status = pipes.place()
    assert (ok, status, body["platform_mode"]) == (False, 412, "analyze")
    assert pipes.broker == [] and pipes.sandbox == []


def test_the_check_and_the_pipe_are_one_read_so_a_switch_between_them_cannot_part_them(monkeypatch):
    """The toggle says Analyze when first read and Live at every later read: the order was judged
    on the first, so it goes to the sandbox it was decided for, and never to the broker."""
    pipes = _Pipes(monkeypatch, [True, False])
    with expecting("analyze"):
        ok, _body, _status = pipes.place()
    assert ok and pipes.sandbox == [X] and pipes.broker == []
    assert pipes.read == 1


@pytest.mark.parametrize(("analyze", "pipe"), [(True, "sandbox"), (False, "broker")])
def test_an_order_that_names_no_mode_goes_where_the_toggle_says_as_before(
    monkeypatch, analyze, pipe
):
    pipes = _Pipes(monkeypatch, [analyze])
    ok, _body, status = pipes.place()
    assert (ok, status) == (True, 200) and getattr(pipes, pipe) == [X]


def test_a_split_close_decided_in_the_other_mode_sends_no_slice(monkeypatch):
    import services.sandbox_service as sandbox
    import services.split_order_service as split

    sent = []
    monkeypatch.setattr(split, "get_analyze_mode", lambda: True)
    monkeypatch.setattr(split.risk_batch, "split", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        sandbox, "sandbox_place_order", lambda *a, **k: sent.append(a) or (True, {}, 200)
    )
    data = {**ORDER, "action": "SELL", "quantity": 130, "splitsize": 65}
    with expecting("live"):
        ok, body, status = split.split_order_with_auth(dict(data), "token", "upstox", dict(data))
    assert (ok, status) == (False, 412) and body["mode_changed"] is True and sent == []


# -- the app's Exit ---------------------------------------------------------------------------------


@pytest.fixture
def exit_route(monkeypatch):
    """POST /close_position behind a logged-in session; the toggle and both pipes are the test's."""
    from flask import Flask

    import blueprints.orders as orders
    import utils.session as session_utils
    from database.latency_db import init_latency_db

    init_latency_db()
    state = {"analyze": False, "live": [], "sandbox": []}

    def exit_live(place, auth_token, **position):
        state["live"].append(position["symbol"])
        return {"status": "success", "orderid": "L1"}, 200, 65

    def place_smart_order(order_data, api_key, auth_token, broker, analyze):
        assert (auth_token, broker) == ("token", "upstox") and analyze is True
        state["sandbox"].append(order_data["symbol"])
        return True, {"status": "success", "orderid": "S1"}, 200

    monkeypatch.setattr(session_utils, "is_session_valid", lambda: True)
    monkeypatch.setattr(orders, "get_auth_token", lambda user: "token")
    monkeypatch.setattr(orders, "get_analyze_mode", lambda: state["analyze"])
    # Only the sandbox needs the key; in Live it would only log the exit (a database).
    key_of = lambda user: "key" if state["analyze"] else None  # noqa: E731
    monkeypatch.setattr(orders, "get_api_key_for_tradingview", key_of)
    monkeypatch.setattr(orders, "dynamic_import", lambda *args: {"place_smartorder_api": None})
    monkeypatch.setattr(orders, "exit_live", exit_live)
    # Where sudarshan/books/single_exit.py asks for them.
    smart = "services.place_smart_order_service."
    monkeypatch.setattr(smart + "get_auth_token_broker", lambda key: ("token", "upstox"))
    monkeypatch.setattr(smart + "place_smart_order", place_smart_order)
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(orders.orders_bp)
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user"] = "owner"
        sess["broker"] = "upstox"

    def post(**more):
        body = {"symbol": X, "exchange": "NFO", "product": "MIS", **more}
        response = client.post("/close_position", json=body)
        return response.status_code, response.get_json()

    post.state = state
    return post


def test_the_apps_exit_decided_in_analyze_is_not_sent_to_upstox_when_the_app_went_live(exit_route):
    status, body = exit_route(expected_mode="analyze")
    assert status == 412 and body["platform_mode"] == "live"
    assert body["message"] == "The app was switched to Live meanwhile. Nothing was sent."
    assert exit_route.state["live"] == [] and exit_route.state["sandbox"] == []


def test_the_apps_exit_decided_in_live_is_not_sent_to_the_sandbox(exit_route):
    exit_route.state["analyze"] = True
    status, body = exit_route(expected_mode="live")
    assert status == 412 and body["platform_mode"] == "analyze"
    assert exit_route.state["live"] == [] and exit_route.state["sandbox"] == []


def test_the_apps_exit_goes_in_the_mode_it_names_and_as_before_when_it_names_none(exit_route):
    assert exit_route(expected_mode="live")[0] == 200
    assert exit_route()[0] == 200
    assert exit_route.state["live"] == [X, X]
    exit_route.state["analyze"] = True
    assert exit_route(expected_mode="analyze")[0] == 200
    assert exit_route()[0] == 200
    assert exit_route.state["sandbox"] == [X, X]


# -- the half exit (the scalping terminal's reducing close) ------------------------------------------


@pytest.fixture
def scalping(monkeypatch):
    import blueprints.scalping as scalping
    from sudarshan.books import surface_exits

    sent, books = [], []

    def place_order(order_data, api_key, auth_token, broker):
        sent.append((order_data["symbol"], int(order_data["quantity"])))
        return True, {"status": "success", "orderid": "261027000001"}, 200

    def book_reader(*args):
        def read(*position):
            books.append(position)
            return surface_exits.Book(positions_read=False, orders_read=False)

        return read

    monkeypatch.setattr("services.place_order_service.place_order", place_order)
    monkeypatch.setattr(scalping, "_is_derivative", lambda exchange: False)
    monkeypatch.setattr(surface_exits, "book_reader", book_reader)
    scalping.sent, scalping.books = sent, books
    yield scalping
    del scalping.sent, scalping.books


@pytest.mark.parametrize(("named", "platform"), [("analyze", "live"), ("live", "analyze")])
def test_a_half_exit_decided_in_the_other_mode_reads_no_book_and_sends_nothing(
    scalping, monkeypatch, named, platform
):
    monkeypatch.setattr(scalping, "_current_mode", lambda: platform)
    with expecting(named):
        ok, body, status = scalping._reducing_exit(X, "NFO", "MIS", "SELL", 65, None, None, "key")
    assert (ok, status, body["platform_mode"]) == (False, 412, platform)
    assert scalping.sent == [] and scalping.books == []


def test_a_scalping_close_that_names_no_mode_goes_as_before(scalping, monkeypatch):
    monkeypatch.setattr(scalping, "_current_mode", lambda: "analyze")
    ok, _body, _status = scalping._reducing_exit(X, "NFO", "MIS", "SELL", 65, None, None, "key")
    assert ok and scalping.sent == [(X, 65)]


# -- one request's own, under threads and under eventlet ---------------------------------------------


def test_two_requests_on_two_threads_each_keep_their_own_mode():
    """gthread: both hold their mode at the same moment, and each is judged on its own."""
    both_hold = threading.Barrier(2, timeout=10)
    verdicts = {}

    def request(named):
        with expecting(named):
            both_hold.wait()
            verdicts[named] = refusal(False)

    threads = [threading.Thread(target=request, args=(named,)) for named in ("analyze", "live")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert verdicts["analyze"][2] == 412 and verdicts["live"] is None


def test_a_pool_thread_carries_no_mode_into_its_next_request():
    def first():
        with expecting("analyze"):
            return refusal(False)

    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(first).result(10)[2] == 412
        assert pool.submit(refusal, False).result(10) is None


def test_two_requests_on_green_threads_each_keep_their_own_mode():
    """eventlet, in a process of its own (the patching cannot be undone): two green threads hold
    different modes across a switch of the hub, and a third that names none is not refused."""
    pytest.importorskip("eventlet", reason="eventlet is installed by the production installer")
    script = textwrap.dedent(
        """
        import eventlet
        eventlet.monkey_patch()
        from sudarshan.books.expected_mode import expecting, refusal

        def request(named):
            if named is None:
                eventlet.sleep(0)
                return refusal(False)
            with expecting(named):
                eventlet.sleep(0.05)
                return refusal(False)

        pool = eventlet.GreenPool()
        analyze, live, unnamed = [pool.spawn(request, named) for named in ("analyze", "live", None)]
        assert analyze.wait()[2] == 412, "decided in Analyze, the app Live: refused"
        assert live.wait() is None, "decided in Live: sent"
        assert unnamed.wait() is None, "no mode named: as before"
        print("GREEN OK")
        """
    )
    root = Path(__file__).resolve().parents[3]
    done = subprocess.run(
        [sys.executable, "-W", "ignore", "-c", script],
        cwd=root, capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip
    assert done.returncode == 0 and "GREEN OK" in done.stdout, done.stderr[-2000:]
