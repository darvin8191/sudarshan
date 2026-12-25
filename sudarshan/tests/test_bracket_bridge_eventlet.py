"""The server watch's bridge under eventlet, the default worker (M5.20): no wait of it may stop the
hub, and nothing it shares with a real thread may be a green primitive (CLAUDE.md, "Nothing may
block or be blocked across the eventlet boundary").

Each case runs in a subprocess, as in test_journal_bridge_eventlet.py, whose first test shows that
the measurement catches a wait that blocks."""

from __future__ import annotations

import pytest
from test_journal_bridge_eventlet import run

pytest.importorskip(
    "eventlet", reason="eventlet is installed by the production installer, not by pyproject"
)


def test_the_forward_to_a_slow_service_yields_to_the_hub(tmp_path):
    result = run(
        """
        port = slow_service(json.dumps({"status": "success", "data": {"watches": []}}).encode(), 1.0)
        os.environ["SUDARSHAN_BRACKET_API_URL"] = f"http://127.0.0.1:{port}"

        from flask import Flask
        import blueprints.sudarshan_bracket as bridge
        from utils.httpx_client import get_httpx_client
        get_httpx_client()  # built once, at the first request of a real server: not measured here
        bridge._api_fernet.get()
        eventlet.sleep(0.2)
        with Flask("eventlet-bracket-bridge").app_context():
            start = time.monotonic()
            response, status = bridge._forward("state", "read")
            end = time.monotonic()
        print(json.dumps({"status": status, "body": response.get_json(), "took": end - start,
                          "ticks": ticks_between(start, end), "gap": widest_gap(start, end)}))
        """,
        tmp_path,
    )
    assert result["status"] == 200 and result["body"]["data"] == {"watches": []}
    assert 0.9 < result["took"] < 2.9
    assert result["ticks"] >= 10 and result["gap"] < 0.2


def test_an_exit_waiting_at_upstox_leaves_the_hub_running_and_holds_the_position(tmp_path):
    """The watcher's exit is a request's greenlet at the broker for a while; meanwhile the app goes
    on, a second request of the watcher is told the position is busy, and the claim it stands on
    can be taken by a real thread too."""
    result = run(
        """
        import eventlet.patcher
        real = eventlet.patcher.original("threading")
        import restx_api
        from sudarshan.books import exit_guard, surface_exits
        from sudarshan.bracket import contract as c
        from sudarshan.bracket import sender
        import blueprints.sudarshan_bracket as bridge
        import services.place_order_service as orders

        os.environ["SUDARSHAN_BRACKET"] = "on"
        held = {"quantity": 65}
        sent = []

        class Owner:
            name, api_key, broker, token = "owner", "KEY", "upstox", "token"
            def fresh(self):
                return True

        def book(token, ask, price, seen):
            return lambda *position: surface_exits.Book(held=held["quantity"])

        def at_upstox(order, *args, **kwargs):
            eventlet.sleep(0.6)
            sent.append(order["quantity"])
            held["quantity"] = 0
            return True, {"status": "success", "orderid": "261027000001"}, 200

        sender.Owner, sender._book_and_own = Owner, book
        sender.one_order = lambda exchange, symbol, quantity, lot: quantity
        orders.place_order_with_auth = at_upstox
        ask = {"book": "live", "exchange": "NFO", "symbol": "NIFTY27OCT2625900CE",
               "product": "MIS", "side": "long"}
        ask_exit = lambda: sender.exit_position(ask, 65, 65, 89.5)["outcome"]

        start = time.monotonic()
        first = eventlet.spawn(ask_exit)
        eventlet.sleep(0.1)
        second = ask_exit()
        answers = []
        thread = real.Thread(target=lambda: answers.append(ask_exit()), daemon=True)
        thread.start()
        while thread.is_alive() and time.monotonic() - start < 5:
            eventlet.sleep(0.02)
        third_took = time.monotonic() - start
        outcome = first.wait()
        end = time.monotonic()

        def contend(lock):
            got = []
            def green():
                with lock:
                    eventlet.sleep(0.2)
            def other():
                with lock:
                    got.append(1)
            holder = eventlet.spawn(green)
            eventlet.sleep(0.05)
            thread = real.Thread(target=other, daemon=True)
            thread.start()
            until = time.monotonic() + 3
            while thread.is_alive() and time.monotonic() < until:
                eventlet.sleep(0.02)
            holder.wait()
            return bool(got)

        print(json.dumps({"first": outcome, "second": second, "third": answers, "sent": sent,
                          "third_took": third_took, "gap": widest_gap(start, end),
                          "nonces": contend(bridge._nonces.lock)}))
        """,
        tmp_path,
    )
    assert (result["first"], result["second"], result["third"]) == ("sent", "busy", ["busy"])
    assert [int(quantity) for quantity in result["sent"]] == [65]
    assert result["third_took"] < 0.5, "a real thread waited behind the greenlet's exit"
    assert result["gap"] < 0.3, "the hub stood still while the exit was at Upstox"
    assert result["nonces"], "the nonce book's lock blocked a real thread"
