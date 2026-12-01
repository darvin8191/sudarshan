"""The Smartlist ranking and the feed's last ticks are each sent once, never retried.

Watchlists v2 readiness L5. Both modules say so: a second Smartlist send would take no turn of the
Upstox plugin's limiter, and a second feed read would hold the request past its 0.5 s timeout. The
shared client retries a broken read once unless the request carries ``NO_READ_RETRY``, so each
read here goes through that client's real transport over a base transport that fails to connect,
and the sends are counted. No connection is opened; every value is invented.
"""

from __future__ import annotations

import httpx
import pytest

from sudarshan.watchlists import feedsnap, smartlist
from utils.httpx_client import _BrokerTransport


@pytest.fixture
def sends(monkeypatch):
    """Every send the shared client's transport makes; each one fails to connect."""
    seen: list[str] = []

    def refuse(self, request):
        seen.append(str(request.url.copy_with(query=None)))
        raise httpx.ConnectError("refused in this test", request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)
    client = httpx.Client(transport=_BrokerTransport())
    monkeypatch.setattr(smartlist, "get_httpx_client", lambda: client)
    monkeypatch.setattr(feedsnap, "get_httpx_client", lambda: client)
    yield seen
    client.close()


def test_the_shared_client_would_retry_a_read_that_does_not_say_otherwise(sends):
    """The control: without the extension, a GET that fails to connect is sent twice."""
    with pytest.raises(httpx.ConnectError):
        smartlist.get_httpx_client().get("https://api.upstox.com/v2/market/smartlist/futures")
    assert len(sends) == 2


def test_a_ranking_is_sent_once(sends, monkeypatch):
    import broker.upstox.api.rate_limiter as limiter

    monkeypatch.setattr(limiter, "apply_rate_limit", lambda kind: None)
    outcome = smartlist.fetch("fake-token", "futures", "equity", "top_gainers", 20)
    assert outcome.kind == "failed"
    assert sends == ["https://api.upstox.com/v2/market/smartlist/futures"]


def test_the_feeds_last_ticks_are_read_once(sends, monkeypatch):
    monkeypatch.setenv(feedsnap.PORT_ENV, "5999")
    assert feedsnap.read(["NSE_EQ|INE000A01010"]) == {}
    assert sends == ["http://127.0.0.1:5999/snapshot"]
