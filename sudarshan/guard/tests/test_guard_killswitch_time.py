"""The kill switch's cancels share one time, so its Exit all never waits behind them (M6.9,
v0.26.0).

Each cancel could wait 120 s for Upstox, one after another: with Upstox not answering, six open
orders held Exit all back for twelve minutes. Now each waits a few seconds, a pass over the orders
or the GTTs ends after ``CANCELS_FOR_S``, and what it did not reach is said, never called
cancelled. The real services and the real Upstox module run over the simulated Upstox; its cancels
hang here for as long as the request allows, and a request with no limit is one that waits 120 s.
"""

from __future__ import annotations

import json
import time

import httpx
import pytest
from test_guard_killswitch_book import OWNER, _steps, upstox  # noqa: F401 - the fixture
from test_guard_killswitch_upstox import CE, world_module

import services.gtt_orderbook_service as gtt_book_service
from broker.upstox.api import gtt_api, order_api
from broker.upstox.mapping import gtt_data
from sudarshan.guard import killswitch, words


@pytest.fixture
def hung(upstox, monkeypatch):  # noqa: F811
    """Upstox answers every read and no cancel. The limits are cut to a tenth."""
    broker = upstox.broker
    broker.limits = []
    broker.no_cancel_answers = True
    real_delete = broker.delete

    def delete(url, headers=None, **options):
        broker.limits.append(options.get("timeout"))
        if not broker.no_cancel_answers:
            return real_delete(url, headers, **options)
        time.sleep(options.get("timeout") or 0.0)  # with no limit it is 120 s: judged below
        raise httpx.ReadTimeout("The read operation timed out")

    monkeypatch.setattr(broker, "delete", delete)
    monkeypatch.setattr(order_api, "CANCEL_LIMIT_S", 0.5)
    monkeypatch.setattr(order_api, "CANCEL_AT_LEAST_S", 0.2)
    monkeypatch.setattr(killswitch, "CANCELS_FOR_S", 1.0)
    monkeypatch.setattr(killswitch, "CANCELS_SHOW_WITHIN_S", 0.1)
    monkeypatch.setattr(killswitch, "EXIT_ALL_AGAIN_AFTER_S", 0.0)
    return broker


def test_with_no_answer_to_any_cancel_exit_all_still_goes_in_time(hung):
    """Six orders resting away from the position: the two passes over them end in time, no cancel
    is sent without a limit, and Exit all closes the position."""
    for _n in range(6):
        hung.rest(CE, "BUY", 65, kind="LIMIT", trigger=0)
    began = time.monotonic()
    steps = _steps(killswitch.activate(OWNER, exit_all=True, phrase="STOP"))
    assert hung.limits and all(hung.limits), "a cancel with no limit waits 120 s"
    assert time.monotonic() - began < 8
    assert hung.true_qty(CE) == 0  # Exit all went
    for name in ("live_orders", "live_orders_again"):
        assert steps[name]["ok"] is False
        assert (
            "not confirmed" in steps[name]["words"]
            or "may still be working" in (steps[name]["words"])
        ), steps[name]["words"]
    assert len(hung.working) == 6  # and none of them is said to be cancelled
    assert steps["live_orders"]["detail"]["cancelled"] == 0


def test_every_order_has_a_cancel_sent_for_it_within_the_time(hung):
    """The time is shared out: four orders, a fifth of a second each at least, all tried on the
    first pass; one a pass would have left the last three alone."""
    for _n in range(4):
        hung.rest(CE, "BUY", 65, kind="LIMIT", trigger=0)
    tried = []
    real = order_api.get_api_response

    def noted(endpoint, *args, **kwargs):
        if "order/cancel" in endpoint:
            tried.append(endpoint.split("order_id=")[1])
        return real(endpoint, *args, **kwargs)

    order_api.get_api_response, kept = noted, real
    try:
        with order_api.cancels_within(1.0):
            order_api.cancel_all_orders_api({}, "token")
    finally:
        order_api.get_api_response = kept
    assert tried == [order["id"] for order in hung.working]


def test_the_second_look_cancels_what_the_first_had_no_time_for(hung, monkeypatch):
    """Upstox comes back between the two looks: the second cancels everything and Exit all goes
    on it, as after a cancel not confirmed."""
    for _n in range(6):
        hung.rest(CE, "BUY", 65, kind="LIMIT", trigger=0)
    real_again = killswitch._sweep_again

    def again(*args, **kwargs):
        hung.no_cancel_answers = False
        return real_again(*args, **kwargs)

    monkeypatch.setattr(killswitch, "_sweep_again", again)
    steps = _steps(killswitch.activate(OWNER, exit_all=True, phrase="STOP"))
    assert steps["live_orders"]["ok"] is False and steps["live_orders_again"]["ok"] is True
    assert steps["live_orders_again"]["detail"]["cancelled"] == 6 and hung.working == []
    assert hung.true_qty(CE) == 0


def test_an_order_listed_twice_is_cancelled_once_by_id(hung, monkeypatch):
    """The orders Cancel all leaves are cancelled by id: once each however often the order list
    shows them, and one that any row shows ended not at all."""
    from sudarshan.guard import readers

    rows = [
        {"order_id": "7", "status": "after market order req received"},
        {"order_id": "7", "status": "after market order req received"},
        {"order_id": "8", "status": "modify pending"},
        {"order_id": "8", "status": "cancelled"},
        {"order_id": "9", "status": "complete"},
    ]
    monkeypatch.setattr(readers, "live_order_rows", lambda token: rows)
    sent = []

    def cancel(orderid, auth):
        sent.append(orderid)
        return {"status": "success", "orderid": orderid}, 200

    monkeypatch.setattr(order_api, "cancel_order", cancel)
    assert killswitch._cancel_the_rest(OWNER, [], {}) == (["7"], [], {"7"})
    assert sent == ["7"]


class GttUpstox:
    """Upstox's GTT book and its cancel, which hangs or answers, as the GTT module meets them."""

    def __init__(self, count, hangs):
        self.count, self.hangs, self.limits = count, hangs, []

    def get(self, url, headers=None, **options):
        rows = [
            {
                "gtt_order_id": f"GTT-C26{n:04d}",
                "type": "SINGLE",
                "exchange": "NSE_FO",
                "instrument_token": "NSE_FO|1001",
                "quantity": 65,
                "product": "D",
                "trading_symbol": "NIFTY 25900 CE 27 OCT 26",
                "created_at": 1761539400000000,
                "rules": [
                    {
                        "strategy": "ENTRY",
                        "status": "PENDING",
                        "trigger_type": "BELOW",
                        "trigger_price": 80.0,
                        "transaction_type": "SELL",
                    }
                ],
            }
            for n in range(self.count)
        ]
        return self._answer(200, {"status": "success", "data": rows})

    def request(self, method, url, headers=None, content=None, **options):
        self.limits.append(options.get("timeout"))
        gtt = json.loads(content)["gtt_order_id"]
        if gtt in self.hangs:
            time.sleep(options.get("timeout") or 0.0)
            raise httpx.ReadTimeout("The read operation timed out")
        return self._answer(200, {"status": "success", "data": {"gtt_order_ids": [gtt]}})

    @staticmethod
    def _answer(status, body):
        return world_module.FakeResponse(status, body)


@pytest.fixture
def gtts(monkeypatch):
    def build(count, hangs=()):
        fake = GttUpstox(count, {f"GTT-C26{n:04d}" for n in hangs})
        monkeypatch.setattr(gtt_book_service, "get_analyze_mode", lambda: False)
        monkeypatch.setattr(gtt_data, "get_oa_symbol", lambda brsymbol, exchange: CE)
        monkeypatch.setattr(gtt_api, "get_httpx_client", lambda: fake)
        monkeypatch.setattr(gtt_api, "apply_rate_limit", lambda kind: None)
        monkeypatch.setattr(order_api, "CANCEL_LIMIT_S", 0.5)
        monkeypatch.setattr(order_api, "CANCEL_AT_LEAST_S", 0.2)
        monkeypatch.setattr(killswitch, "CANCELS_FOR_S", 1.0)
        return fake

    return build


def test_the_gtt_cancels_share_a_time_too_and_none_waits_without_a_limit(gtts):
    fake = gtts(12, hangs=range(12))
    began = time.monotonic()
    ok, said, detail = killswitch._cancel_live_gtts(OWNER)
    assert time.monotonic() - began < 3
    assert fake.limits and all(fake.limits)
    tried = len(fake.limits)
    assert 0 < tried < 12 and ok is False
    assert detail["not_confirmed"] == tried and len(detail["failed"]) == 12
    assert said == words.ks_gtts_cancelled(0, 12, tried)
    assert f"{12 - tried} GTTs could not be cancelled" in said
    assert "may be cancelled or may still be waiting" in said


def test_a_gtt_cancel_with_no_answer_is_never_called_refused(gtts):
    gtts(2, hangs=[1])
    ok, said, detail = killswitch._cancel_live_gtts(OWNER)
    assert (ok, detail["cancelled"], detail["not_confirmed"]) == (False, 1, 1)
    assert said == (
        "1 GTT cancelled. 1 GTT cancel is not confirmed: Upstox did not answer in time, so the "
        "GTT may be cancelled or may still be waiting. Check GTTs."
    )


def test_with_upstox_answering_every_gtt_is_cancelled(gtts):
    fake = gtts(30)
    ok, said, detail = killswitch._cancel_live_gtts(OWNER)
    assert ok is True and said == "30 GTTs cancelled." and detail == {"cancelled": 30, "failed": []}
    assert len(fake.limits) == 30


def test_a_gtt_cancel_from_a_screen_waits_as_it_did(gtts):
    """Outside the kill switch nothing changes: the request carries no limit of its own."""
    fake = gtts(1)
    body, status = gtt_api.cancel_gtt_order("GTT-C260000", "token")
    assert status == 200 and fake.limits == [None], body
