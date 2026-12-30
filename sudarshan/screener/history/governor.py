"""The only way past days are asked for: the feed's REST governor on this server (M18.9).

    GET http://127.0.0.1:5580/upstox/v3/historical-candle/{key}/days/1/{to}/{from}
    GET http://127.0.0.1:5580/upstox/v3/historical-candle/{key}/minutes/15/{to}/{from}
    GET http://127.0.0.1:5580/upstox/v2/option/chain?instrument_key=..&expiry_date=..
    GET http://127.0.0.1:5580/upstox/v3/market-quote/quotes?instrument_key=..,..
    GET http://127.0.0.1:5580/upstox/v2/expired-instruments/expiries?instrument_key=..
    GET http://127.0.0.1:5580/upstox/v2/expired-instruments/option/contract?instrument_key=..&expiry_date=..
    GET http://127.0.0.1:5580/upstox/v2/expired-instruments/historical-candle/{key}/day/{to}/{from}

as ``sudarshan-screener``, priority ``bulk``, with this service's own key. Never Upstox itself: the
address is the feed's, on this server only (config.py refuses any other), no proxy the environment
names is used and no redirect is followed. Nothing is retried here; each answer that cannot be used
is one ``NoAnswer`` whose ``kind`` says what the reader does next:

    about the way there: the whole pass stops for a while, no instrument is counted against
        OFF       the governor is switched off (SUDARSHAN_FEED_REST)
        HOURS     the market needs Upstox: bulk waits for its hours to end
        BUSY      SUDARSHAN's share is in use, or Upstox asked for a slower pace
        TOKEN     Upstox refuses the Analytics Token, or there is none
        GONE      the feed does not answer, or it is restarting
        FAULT     the feed does not take this service's key or request: SUDARSHAN's own mistake
    about the one instrument asked for
        SILENT    Upstox did not answer in time, or with an error of its own
        BROKEN    the answer is cut off, too large or no JSON
        REFUSED   Upstox does not know this instrument, or this range
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from datetime import date
from typing import Any
from urllib.parse import quote

import httpx

from sudarshan.feed.client_auth import with_auth  # FL1

CLIENT = "sudarshan-screener"
OFF, HOURS, BUSY, TOKEN, GONE, FAULT = "off", "hours", "busy", "token", "gone", "fault"
SILENT, BROKEN, REFUSED = "silent", "broken", "refused"
#: The kinds that say nothing about the instrument asked for.
WHOLE = frozenset({OFF, HOURS, BUSY, TOKEN, GONE, FAULT})
#: The governor waits up to 30 s for a request's turn and up to 30 s for Upstox.
TIMEOUT = httpx.Timeout(70.0, connect=2.0)
TOTAL_S = 80.0
HEALTH_TIMEOUT_S = 5.0
#: Three years of days are 60 KB; the widest option chain and 500 quotes are under 1 MB each.
MAX_BYTES = 3 << 20
RETRY_MS = 60_000
RETRY_MAX_S = 24 * 3600
#: The governor's own reasons (X-Sudarshan-Reason), and what each means here.
_REASONS = {
    "off": OFF,
    "bulk-hours": HOURS,
    "busy": BUSY,
    "rate-limited": BUSY,
    "token": TOKEN,
    "restarting": GONE,
    "client": FAULT,
    "not-allowed": FAULT,
    "bad-request": FAULT,
    "too-large": BROKEN,
    "no-answer": SILENT,
}


class NoAnswer(Exception):
    """A call that gave nothing to use; ``str()`` is for the journal, never for the page."""

    def __init__(self, kind: str, words: str, retry_ms: int = RETRY_MS):
        super().__init__(words)
        self.kind, self.retry_ms = kind, retry_ms

    @property
    def whole(self) -> bool:
        """Whether it stops the pass, rather than counting against the instrument."""
        return self.kind in WHOLE


def _retry_ms(headers) -> int:
    raw = (headers.get("Retry-After") or "").strip()
    if raw.isdigit() and 0 < int(raw) <= RETRY_MAX_S:
        return int(raw) * 1000
    return RETRY_MS


def refusal(status: int, headers) -> NoAnswer | None:
    """What an answer that is not 200 means; None for a 200."""
    if status == 200:
        return None
    reason, retry = headers.get("X-Sudarshan-Reason"), _retry_ms(headers)
    if reason is not None:
        return NoAnswer(_REASONS.get(reason, SILENT), f"the governor answered: {reason}", retry)
    if headers.get("X-Sudarshan-Waited-Ms") is None:  # the feed's own answer, not Upstox's
        return NoAnswer(FAULT, f"the feed answered {status}: it does not take this service's call")
    if status == 401:
        return NoAnswer(TOKEN, "Upstox refused the Analytics Token", retry)
    if status == 429:
        return NoAnswer(BUSY, "Upstox asked for a slower pace", retry)
    if status >= 500:
        return NoAnswer(SILENT, f"Upstox answered {status}")
    return NoAnswer(REFUSED, f"Upstox answered {status}")


class Governor:
    """One HTTP client for as long as the reader lives, closed with it."""

    def __init__(self, feed_url: str, *, client: httpx.AsyncClient | None = None):
        self.url = feed_url.rstrip("/")
        self._client = client or httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=TIMEOUT,
            limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def switched_on(self) -> bool | None:
        """The governor's switch as the feed's /health says it; None while the feed does not
        answer (a restart), which says nothing about the switch."""
        try:
            answer = await self._client.get(f"{self.url}/health", timeout=HEALTH_TIMEOUT_S)
            rest = answer.json().get("rest")
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        enabled = rest.get("enabled") if isinstance(rest, dict) else None
        return enabled if isinstance(enabled, bool) else None

    async def days(self, key: str, first: date, last: date) -> Any:
        """The instrument's daily candles from ``first`` to ``last``, as Upstox sends them."""
        path = f"/v3/historical-candle/{quote(key, safe='')}/days/1/{last}/{first}"
        return await self._get(path)

    async def candles_15(self, key: str, first: date, last: date) -> Any:
        """The instrument's 15-minute candles from ``first`` to ``last``, under a month of them."""
        path = f"/v3/historical-candle/{quote(key, safe='')}/minutes/15/{last}/{first}"
        return await self._get(path)

    async def chain(self, key: str, expiry: date) -> Any:
        """The whole option chain of the index ``key`` for one expiry, as Upstox sends it."""
        return await self._get(
            f"/v2/option/chain?instrument_key={quote(key, safe='')}&expiry_date={expiry}"
        )

    async def quotes(self, keys: Sequence[str]) -> Any:
        """What up to 500 shares did today (closes.py), as Upstox sends it."""
        return await self._get(
            f"/v3/market-quote/quotes?instrument_key={quote(','.join(keys), safe='')}"
        )

    async def expired_expiries(self, key: str) -> Any:
        """The expiries of the index ``key`` that are over, as far back as Upstox gives them."""
        return await self._get(
            f"/v2/expired-instruments/expiries?instrument_key={quote(key, safe='')}"
        )

    async def expired_contracts(self, key: str, expiry: date) -> Any:
        """The options of the index ``key`` that expired on ``expiry``."""
        return await self._get(
            f"/v2/expired-instruments/option/contract?instrument_key={quote(key, safe='')}"
            f"&expiry_date={expiry}"
        )

    async def expired_days(self, key: str, first: date, last: date) -> Any:
        """An expired contract's daily candles; ``key`` as ``expired_contracts`` gives it."""
        path = f"/v2/expired-instruments/historical-candle/{quote(key, safe='')}/day/{last}/{first}"
        return await self._get(path)

    async def _get(self, path: str) -> Any:
        headers = with_auth(CLIENT, {"X-Sudarshan-Client": CLIENT, "X-Sudarshan-Priority": "bulk"})
        try:
            async with asyncio.timeout(TOTAL_S):
                async with self._client.stream(
                    "GET", f"{self.url}/upstox{path}", headers=headers
                ) as answer:
                    failed = refusal(answer.status_code, answer.headers)
                    if failed is not None:
                        raise failed
                    body = await self._body(answer)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise NoAnswer(GONE, "the feed does not answer") from None
        except (httpx.HTTPError, TimeoutError) as exc:
            raise NoAnswer(SILENT, f"the answer broke off: {type(exc).__name__}") from None
        try:
            return json.loads(body)
        except ValueError:  # an answer cut in the middle is no JSON
            raise NoAnswer(BROKEN, "the answer is not whole") from None

    @staticmethod
    async def _body(answer: httpx.Response) -> bytes:
        found = bytearray()
        async for chunk in answer.aiter_bytes():
            found += chunk
            if len(found) > MAX_BYTES:
                raise NoAnswer(BROKEN, "the answer is larger than any history")
        return bytes(found)


__all__ = [
    "BROKEN", "BUSY", "CLIENT", "FAULT", "GONE", "HOURS", "OFF", "REFUSED", "SILENT", "TOKEN",
    "WHOLE", "Governor", "NoAnswer", "refusal",
]  # fmt: skip
