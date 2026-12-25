"""SUDARSHAN M5.20: the server watch's exits against every other surface, with real threads.

Under the gthread worker the watcher's request, the owner's tap on Exit and a TradingView alert are
real threads that arrive together. Whoever is first, one order goes and the position ends flat: the
claim is ``sudarshan.books.exit_guard``'s, taken by ``sudarshan.bracket.sender`` as by every
other surface. The same sealed request delivered to several threads at once is opened by one.

The first test asserts the defect itself with the claim taken away, so the rest cannot pass
vacuously. Upstox is an in-memory account (``sudarshan/bracket/tests/bracket_account.py``) whose
positions row shows a fill late, as Upstox's does. No network, no account.
"""

# ruff: noqa: F811 - the fixture ``account`` is imported

from __future__ import annotations

import os
import threading

import pytest

from sudarshan.books.tests import books_upstox_world as upstox_world
from sudarshan.bracket import contract as c
from sudarshan.bracket import sender
from sudarshan.bracket.tests.bracket_account import CE, account, ask_exit  # noqa: F401

THREADS = 8


def together(*calls):
    """Every call in its own thread, all let go by one barrier; their answers in order."""
    start = threading.Barrier(len(calls))
    answers: list = [None] * len(calls)

    def run(index, call):
        start.wait(10)
        answers[index] = call()

    threads = [threading.Thread(target=run, args=pair, daemon=True) for pair in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert not any(thread.is_alive() for thread in threads), "a surface never got its answer"
    return answers


def test_without_the_claim_two_exits_reverse_the_position(account, monkeypatch):
    """The defect: two exits sized from the same books both go."""
    broker = account(lag=30.0)

    def unclaimed(mode, exchange, symbol, product, send, **kwargs):
        return send()

    monkeypatch.setattr(sender.surface_exits, "exit_once", unclaimed)
    together(ask_exit, ask_exit)
    assert broker.true_qty(CE) < 0


@pytest.mark.parametrize("lag", [0.0, 30.0])
def test_r2_the_server_and_every_other_surface_together_close_it_once(account, lag):
    broker = account(lag=lag)
    broker.hang[CE] = 0.2  # the first order is on its way to Upstox for a while
    world = upstox_world.World(broker)
    others = [lambda: world.phone_exit(CE), lambda: world.flow_close(CE),
              lambda: world.tv_smart_exit(CE), world.app_exit_all]  # fmt: skip
    answers = together(*others, *[ask_exit] * (THREADS - len(others)))
    assert len(broker.orders) == 1 and broker.true_qty(CE) == 0, answers
    said = [answer["outcome"] for answer in answers[len(others) :]]
    assert set(said) <= {c.SENT, c.BUSY, c.FLAT, c.UNSIZED} and said.count(c.SENT) <= 1, said


def test_r2_an_exit_after_anothers_fill_sells_nothing_although_the_row_lags(account):
    broker = account(lag=30.0)
    world = upstox_world.World(broker)
    assert world.phone_exit(CE)[0] == 200
    answers = together(*[ask_exit] * THREADS)
    assert broker.true_qty(CE) == 0 and len(broker.orders) == 1, answers
    assert c.SENT not in {answer["outcome"] for answer in answers}


def test_r3_one_sealed_request_given_to_many_threads_is_opened_by_one(monkeypatch):
    from flask import Flask

    import blueprints.sudarshan_bracket as bridge
    from sudarshan.autologin.handoff import NonceBook, seal
    from sudarshan.vault import BRACKET_INTERNAL_INFO, fernet_for
    from utils import real_threading

    asked = []
    monkeypatch.setattr(sender, "exit_position",
                        lambda *args: asked.append(args) or {"outcome": c.SENT})  # fmt: skip
    monkeypatch.setattr(bridge, "_nonces", NonceBook(100, lock=real_threading.RLock()))
    key = fernet_for(os.environ["API_KEY_PEPPER"], BRACKET_INTERNAL_INFO)
    monkeypatch.setattr(bridge, "_internal_fernet", type("Key", (), {"get": lambda self: key})())
    app = Flask("gthread-bracket")
    app.register_blueprint(bridge.sudarshan_bracket_bp)
    blob = seal(key, "exit", principal=c.INTERNAL_PRINCIPAL, book="live", quantity=65, lot=65,
                price=89.5, leg="stop", token="t",
                position={"exchange": "NFO", "symbol": CE, "product": "MIS", "side": "long"})  # fmt: skip

    def deliver():
        path = f"{c.INTERNAL_PREFIX}/exit"
        return app.test_client().post(path, data=blob).status_code

    codes = together(*[deliver] * THREADS)
    assert sorted(codes) == [200] + [403] * (THREADS - 1) and len(asked) == 1
