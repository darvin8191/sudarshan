"""The HTTP client that posts to the browsers' push services, for both senders: the family's
(``sudarshan/family/push.py``) and the owner's own (``sudarshan/push/owner``). Moved here from the
family's module (D13), so there is one allow-list and one log filter, not two.

* ``PushOnly`` sends only to a push service's host (``sudarshan.push.PUSH_SERVICES``), over https on
  443, with no user name in the address: a client made here can reach nothing else.
* ``HideEndpoints`` keeps a phone's address out of httpx's own log lines. Importing this module puts
  it on.
* ``make_http`` is the client: the cancel-safe transport under ``PushOnly``, no proxy from the
  environment, no redirect followed. Whoever makes one closes it.

Nothing here holds a key, a subscription or a setting, so the two senders share code and no data.
"""

from __future__ import annotations

import logging
import re

import httpx

from sudarshan.common import safe_http
from sudarshan.push import PUSH_SERVICES


class HideEndpoints(logging.Filter):
    """httpx logs each request's address at INFO, and a push endpoint is a secret (RFC 8030
    section 8.5: whoever holds it can push to the phone): this filter, on httpx's own logger,
    writes ``/<subscription>`` in place of a push service's path, whatever level anyone sets."""

    PATTERN = re.compile(r"https://([a-z0-9.-]+)(?::443)?/[^\s\"']*")

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            text = record.getMessage()
        except Exception:  # a record that cannot be formatted is not ours to judge
            return True

        def hide(found: re.Match) -> str:
            host = found.group(1)
            if any(service.serves(host) for service in PUSH_SERVICES):
                return f"https://{host}/<subscription>"
            return found.group(0)

        hidden = self.PATTERN.sub(hide, text)
        if hidden != text:
            record.msg, record.args = hidden, ()
        return True


def hide_endpoints() -> None:
    """Put ``HideEndpoints`` on httpx's logger once (the import of this module does it)."""
    target = logging.getLogger("httpx")
    if not any(isinstance(f, HideEndpoints) for f in target.filters):
        target.addFilter(HideEndpoints())


hide_endpoints()


class HostRefused(Exception):
    """A push to a place that is not a push service: raised before anything is sent."""


class PushOnly(httpx.AsyncBaseTransport):
    """A transport that sends only to a push service's host, over https on 443, with no user name
    in the address: a push client cannot reach anything else."""

    def __init__(self, inner: httpx.AsyncBaseTransport | None = None):
        self.inner = inner if inner is not None else safe_http.transport(retries=0)

    @staticmethod
    def permits(url: httpx.URL) -> bool:
        return (url.scheme == "https" and url.port in (None, 443) and not url.userinfo
                and any(service.serves(url.host) for service in PUSH_SERVICES))  # fmt: skip

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not self.permits(request.url):
            raise HostRefused("a push client may not reach that address")
        return await self.inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self.inner.aclose()


def make_http(inner: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=PushOnly(inner), trust_env=False, follow_redirects=False)
