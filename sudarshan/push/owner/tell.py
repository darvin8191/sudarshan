"""OpenAlgo's own messages for the owner's phone (D13): an automation notice, a failed auto-login.

``tell`` writes to memory and returns: the request that called it never waits, whatever state the
phone service is in. One job at a time then puts what waits in the inbox of sudarshan-push on
127.0.0.1:5589, on the pool OpenAlgo's Telegram messages already use, so no thread, timer or event
loop is added to the app; that pool has five workers and the phone never holds more than one, for
at most ``CONNECT_S`` + ``READ_S`` and then not again for ``QUIET_S``. The app never talks to a push
service: the inbox is all it knows.

Telegram is told first and separately. What cannot be put in the inbox is let go, not kept: this
is the quick look, Telegram is the sure channel.

The lock is a real one (``utils.real_threading``), because a notice can come from a request, from
the Telegram bot's command and from the hub; it guards the queue only, never a send.
"""

from __future__ import annotations

import os
import time
from collections import deque
from collections.abc import Callable
from typing import Any

import httpx

from sudarshan.alerts import loopback
from sudarshan.vault import PUSH_INBOX_INFO, fernet_for, pepper_from
from utils import real_threading
from utils.httpx_client import get_httpx_client
from utils.lazy import LazyInit
from utils.logging import get_logger

from . import inbox

logger = get_logger(__name__)

PRINCIPAL = "openalgo"
BATCH = 10
WAITING_MAX = 50
CONNECT_S, READ_S = 0.5, 2.0
#: After a post that failed, or an answer that phone notifications are off, nothing is offered.
QUIET_S = 60.0

_fernet = LazyInit(
    lambda: fernet_for(pepper_from(os.environ), PUSH_INBOX_INFO), "sudarshan-push-inbox"
)


def _submit(job: Callable[[], None]) -> None:
    from services.telegram_alert_service import alert_executor

    alert_executor.submit(job)


def _post(messages: list[dict[str, Any]]) -> str:
    """One sealed ``put``, only to a port this account holds. Runs on the pool, never in a
    request; under eventlet its waits are the hub's."""
    url = inbox.put_url(os.environ)
    if loopback.holder(url) != loopback.OURS:
        return inbox.AGAIN
    try:
        answer = get_httpx_client().post(
            url,
            content=inbox.sealed(_fernet.get(), PRINCIPAL, messages),
            headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
            timeout=httpx.Timeout(READ_S, connect=CONNECT_S),
            follow_redirects=False,
        )
        return inbox.meaning(answer.status_code, answer.json())
    except (httpx.HTTPError, ValueError):
        return inbox.AGAIN


class Outlet:
    """What waits, and the one job that sends it. ``submit`` runs a job off the request; ``post``
    makes one post and answers with one of ``inbox``'s words."""

    def __init__(
        self,
        submit: Callable[[Callable[[], None]], None] = _submit,
        post: Callable[[list[dict[str, Any]]], str] = _post,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._submit, self._post, self._clock = submit, post, clock
        self._lock = real_threading.Lock()
        self._waiting: deque[dict[str, Any]] = deque(maxlen=WAITING_MAX)
        self._working = False
        self._quiet_until = 0.0

    def put(self, message: dict[str, Any]) -> bool:
        """Leave it for the job, and start one if none runs. False: it is not offered."""
        with self._lock:
            if self._clock() < self._quiet_until:
                return False
            self._waiting.append(message)
            if self._working:
                return True
            self._working = True
        try:
            self._submit(self._drain)
        except Exception:  # the pool is closing
            self._let_go()
            raise
        return True

    def _drain(self) -> None:
        try:
            while messages := self._take():
                if self._post(messages) != inbox.TAKEN:
                    self._let_go()
                    return
        except Exception:
            self._let_go()
            logger.exception("Phone notifications: the app's messages could not be put there")

    def _take(self) -> list[dict[str, Any]]:
        with self._lock:
            found = [self._waiting.popleft() for _ in range(min(BATCH, len(self._waiting)))]
            if not found:
                self._working = False  # under the lock put() checks it in: none is left behind
            return found

    def _let_go(self) -> None:
        with self._lock:
            self._waiting.clear()
            self._quiet_until = self._clock() + QUIET_S
            self._working = False


OUTLET = Outlet()


def tell(kind: str, title: str, line: str, *, key: str, **more: Any) -> bool:
    """Offer one message to the owner's phone. Never waits, never raises: whatever becomes of it
    never reaches the caller. ``key`` names the event once for good; ``url``, ``tag``, ``urgent``
    and ``renotify`` are ``inbox.message``'s."""
    try:
        at_ms = int(time.time() * 1000)
        message = inbox.message(kind, title, line, key=key, at_ms=at_ms, **more)
        return message is not None and OUTLET.put(message)
    except Exception:
        logger.exception("Phone notifications: a message could not be offered")
        return False
