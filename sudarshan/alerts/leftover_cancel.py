"""An order left working after its position closed: OpenAlgo is asked to cancel it (M5.20, N10.4).

    LeftoverDesk names an order left working (leftover.py) -> take(), while the setting is on
      -> OpenAlgo's sealed route (blueprints/sudarshan_books.py): it reads the books itself,
         applies its own rule, cancels at most once through the app's own cancel, and answers
         what became of each order (sudarshan/books/leftover_cancel.py)
      -> one line in the order lane: "Target filled; your stop on ... was cancelled", or what
         could not be done and what to do about it

This service decides nothing about an order: it asks, once per notice, and tells the answer. The
setting is ``SUDARSHAN_LEFTOVER_CANCEL`` in OpenAlgo's ``.env``, read each time it matters, so
off (the default) means no request is made at all and the desk's line goes as it always has. An
answer that never came is said as one that may have gone. When the books could not be judged the
question is asked once more a minute later, then told.

The desk's once-only record of a notice (alerts.db) is made when its line is told, never before:
when OpenAlgo finds the position held again meanwhile, nothing is said and nothing is recorded,
so the same order left behind later is still told.

A sandbox fill asks too, at the stage ``sandbox`` or ``on``: the desk speaks of Live only, so a
sandbox order that is left is never named here, but one that was cancelled by itself is told,
with "Sandbox:" before it, because the app did something nobody tapped.

Its own task and its own queue: a look for another contract never waits for a cancel. Bounded:
at most MAX_WAITING questions wait; past that the desk's line goes as if the setting were off.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import date, datetime

import httpx
from cryptography.fernet import Fernet

from sudarshan.autologin.handoff import seal
from sudarshan.autologin.schedule import IST

from . import loopback, messages
from .orders import Alert, classify, parse
from .outbox import Throttle

log = logging.getLogger("sudarshan.alerts")

ENV = "SUDARSHAN_LEFTOVER_CANCEL"
PATH = "/sudarshan/books/internal/leftover"
OP = "leftover"
KIND = "leftover"  # a line of the order lane listed after the orders' own (messages.py)
LIVE, SANDBOX = "live", "sandbox"
#: One answer reads three books and may cancel; an Upstox cancel can take long.
TIMEOUT_S = 40.0
CONNECT_TIMEOUT_S = 2.0
#: After a sandbox fill, before it is asked: its books are written before it is heard.
SETTLE_S = 1.0
#: The one further question, when the books could not be judged.
AGAIN_S = 60.0
MAX_WAITING = 50
#: Sandbox fills remembered, so a repeated update asks once.
MAX_HEARD = 500
#: At a stop, how long a question already asked may still take.
CLOSE_WAIT_S = 3.0

#: Why an order was left (sudarshan/books/leftover_rule.py), as the owner reads it.
WHY = {
    "later": "you placed it after the position closed",
    "earlier": "it was placed before this position was opened",
    "changed": "you changed it after the position closed",
    "more": "together with the orders like it, it is for more than you held, so which one was "
    "this position's cannot be told",
    "other_product": "it is in another product than the position was",
    "not_his": "a strategy, an alert or a script placed it",
    "not_known": "who placed it could not be told",
    "linked": "a GTT placed it, and Upstox ends a GTT's other order itself",
    "moving": "it was being changed at that moment",
    "by_hand": "you closed the position yourself, at market",
    "closed_by_other": "a strategy, an alert or a script closed the position",
    "closed_by_unknown": "who closed the position could not be told",
    "stale": "the position closed more than three minutes before",
    "delivery": "shares held for delivery are not judged",
    "asked_before": "its cancel was asked for once already",
}
#: Why nothing of the contract was judged, by the answer's state.
WHY_NOT_ASKED = {
    "unchecked": "Upstox's books could not be read in time",
    "busy": "an exit of this position was still being placed",
    "semi_auto": "OpenAlgo is in Semi-Auto mode",
    "mode_unread": "OpenAlgo could not read whether your orders wait for your approval",
    "no_login": "OpenAlgo has no working Upstox login",
}
CLOSED_BY = {"stop": "Stop filled", "target": "Target filled", "watch": "The server closed it"}


def stage(value: str | None) -> str:
    """The setting as OpenAlgo reads it: off unless it clearly says sandbox or on."""
    said = (value or "").strip().strip("'\"").lower()
    return said if said in ("sandbox", "on") else "off"


# ---- the words ---------------------------------------------------------------------------------
def _details(row: dict, places: int) -> str:
    """'SELL 65, trigger ₹88.00' or 'SELL 65 at ₹132.00'."""
    left = max(0, int(row.get("quantity") or 0) - int(row.get("filled") or 0))
    said = f"{messages.clean(row.get('side'), 8).upper()} {messages.quantity(left)}"
    trigger, price = float(row.get("trigger") or 0), float(row.get("price") or 0)
    if row.get("kind") == "stop" and trigger > 0:
        return f"{said}, trigger {messages.money(trigger, places)}"
    return f"{said} at {messages.money(price, places)}" if price > 0 else said


def _name(row: dict) -> str:
    kind = "stop" if row.get("kind") == "stop" else "target"
    return f"the rest of your {kind}" if int(row.get("filled") or 0) > 0 else f"your {kind}"


def _way(rows: list[dict]) -> str:
    return "short" if str(rows[0].get("side") or "").upper() == "SELL" else "long"


def outcome_lines(symbol: str, exchange: str, answer: dict, today: date) -> list[str]:
    """What was done, one sentence each: cancelled, refused, not confirmed, filled first."""
    places = 4 if messages.clean(exchange, 12).upper() in messages.CURRENCY_EXCHANGES else 2
    contract = messages.instrument(symbol, today)
    lead = CLOSED_BY.get(answer.get("closed_by"), "The position closed")
    by: dict[str, list[dict]] = {}
    for row in answer.get("results") or []:
        by.setdefault(str(row.get("outcome")), []).append(row)
    said = []
    if done := by.get("cancelled"):
        if len(done) == 1:
            said.append(
                f"{lead}; {_name(done[0])} on {contract} was cancelled ({_details(done[0], places)})."
            )
        else:
            each = "; ".join(f"{_name(row)} ({_details(row, places)})" for row in done)
            said.append(
                f"{lead}; {messages.quantity(len(done))} orders on {contract} were cancelled: {each}."
            )
    for row in by.get("refused", []):
        when = "If it triggers" if row.get("kind") == "stop" else "If it fills"
        said.append(
            f"{lead}, but {_name(row)} on {contract} could not be cancelled and is still working "
            f"({_details(row, places)}). {when} it opens a new {_way([row])} position. Cancel it "
            "in Orders now."
        )
    for row in by.get("not_confirmed", []):
        said.append(
            f"{lead}. The cancel of {_name(row)} on {contract} is not confirmed "
            f"({_details(row, places)}): it may have gone through. Check Orders, and cancel it "
            "there if it still works."
        )
    for row in by.get("filled", []):
        said.append(
            f"{lead}, and {_name(row)} on {contract} filled too before it could be cancelled "
            f"({_details(row, places)}). You may now be {_way([row])}: check Positions, and exit "
            "it if you do not want it."
        )
    return said


@dataclass(frozen=True)
class _Ask:
    book: str
    exchange: str
    symbol: str
    name: str  # the line's key in the order lane
    #: The orders the desk named and its own line about them (Live); None in the sandbox.
    orders: tuple[str, ...] | None = None
    line: str = ""
    #: The desk's line for some of those orders only, and its once-only record of the notice.
    line_for: Callable[[tuple[str, ...]], str] | None = None
    claim: Callable[[], bool] = lambda: True
    again: bool = False
    due: float = 0.0


class LeftoverCanceller:
    """Asks OpenAlgo to cancel what the desk names, and queues what it answered.

    Args:
        base_url: OpenAlgo on this server.
        client: The service's one HTTP client (it reads no proxy from the environment).
        fernet: The key only a process that can read OpenAlgo's .env can make; None: never asks.
        setting: Reads the setting's value now.
        queue: Takes the alerts for the order lane.
        clock: The service clock (aware datetimes).
    """

    def __init__(
        self,
        base_url: str,
        client: httpx.AsyncClient,
        fernet: Fernet | None,
        setting: Callable[[], str | None],
        queue: Callable[[list[Alert]], None],
        clock: Callable[[], datetime],
    ):
        self.url = base_url.rstrip("/") + PATH
        self.client, self.fernet, self.setting = client, fernet, setting
        self.queue, self.clock = queue, clock
        self._waiting: deque[_Ask] = deque()
        self._heard: OrderedDict[str, bool] = OrderedDict()
        self._asking: _Ask | None = None
        self._wake = asyncio.Event()
        self._closing = asyncio.Event()
        self.throttle = Throttle(300.0)
        self.stats = {"asked": 0, "cancelled": 0, "left": 0, "no_answer": 0}

    # ---- what asks ---------------------------------------------------------------------------
    def covers(self, book: str) -> bool:
        if self.fernet is None or self._closing.is_set():
            return False
        try:
            now = stage(self.setting())
        except Exception:  # an unreadable setting is off, never an error in the data path
            self.throttle.exception("setting", "the setting for orders left working was not read")
            return False
        return now == "on" or (now == "sandbox" and book == SANDBOX)

    def take(
        self,
        exchange: str,
        symbol: str,
        orders: tuple[str, ...],
        name: str,
        line: str,
        line_for: Callable[[tuple[str, ...]], str],
        claim: Callable[[], bool],
    ) -> bool:
        """The desk's notice about a Live contract. True when it is asked about first, and its
        line is then this object's to claim and send; False: the desk does both, as before."""
        if not self.covers(LIVE):
            return False
        if any(each is not None and each.name == name for each in (*self._waiting, self._asking)):
            return True  # the same notice is being asked about already
        if len(self._waiting) >= MAX_WAITING:
            return False
        self._add(_Ask(LIVE, exchange, symbol, name, orders, line, line_for, claim))
        return True

    def sandbox_fill(self, message: dict) -> None:
        """An order update of the sandbox: once per order that has ended with a fill. Only a note
        in memory; Telegram is told of a sandbox order only when one is cancelled by itself."""
        update = parse(message)
        if update is None or not update.sandbox:
            return
        decision = classify(update, "all")
        if decision is None or decision[0] not in ("filled", "part_cancelled"):
            return
        if update.order_id in self._heard or not self.covers(SANDBOX):
            return
        self._heard[update.order_id] = True
        while len(self._heard) > MAX_HEARD:
            self._heard.popitem(last=False)
        if len(self._waiting) < MAX_WAITING:
            name = f"{KIND}:sandbox:{update.order_id}"
            due = time.monotonic() + SETTLE_S
            self._add(_Ask(SANDBOX, update.exchange, update.symbol, name, due=due))

    def _add(self, ask: _Ask) -> None:
        self._waiting.append(ask)
        self._wake.set()

    # ---- the task ----------------------------------------------------------------------------
    def busy(self) -> bool:
        """A question is out: its line may still be queued."""
        return self._asking is not None

    def close(self) -> None:
        """At a stop: what waits is told as if the setting were off, and one already asked gets
        CLOSE_WAIT_S more."""
        self._closing.set()
        while self._waiting:
            self._tell_plain(self._waiting.popleft())
        self._wake.set()

    async def run(self) -> None:
        while not self._closing.is_set():
            self._wake.clear()
            now = time.monotonic()
            ask = next((each for each in self._waiting if each.due <= now), None)
            if ask is None:
                wait = min((each.due - now for each in self._waiting), default=None)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), wait)
                continue
            self._waiting.remove(ask)
            self._asking = ask
            try:
                await self._settle(ask)
            except Exception:  # a bug costs one question; its line is still told
                self.throttle.exception("ask", "asking for an order left working failed")
                self._tell_plain(ask)
            finally:
                self._asking = None

    async def _settle(self, ask: _Ask) -> None:
        self.stats["asked"] += 1
        asked: Awaitable = asyncio.ensure_future(self._ask(ask))
        stopping = asyncio.ensure_future(self._closing.wait())
        try:
            await asyncio.wait({asked, stopping}, return_when=asyncio.FIRST_COMPLETED)
            if not asked.done():
                await asyncio.wait({asked}, timeout=CLOSE_WAIT_S)
            answer = asked.result() if asked.done() else None
        finally:
            for task in (asked, stopping):
                task.cancel()
            await asyncio.gather(asked, stopping, return_exceptions=True)
        if answer is not None and answer.get("again") and not ask.again:
            if not self._closing.is_set():
                self._waiting.append(replace(ask, again=True, due=time.monotonic() + AGAIN_S))
                return
        self._told(ask, answer)

    async def _ask(self, ask: _Ask) -> dict | None:
        """OpenAlgo's answer; ``{"state": "not_sent"}`` when nothing left this service, None when
        a request went and no usable answer came (it may have been acted on)."""
        refused = loopback.refusal(self.url)
        if refused:
            self.throttle(logging.WARNING, "listener", "An order left working was not asked about: %s", refused)  # fmt: skip
            return {"state": "not_sent"}
        orders = None if ask.orders is None else list(ask.orders)
        blob = seal(
            self.fernet, OP, book=ask.book, exchange=ask.exchange, symbol=ask.symbol, orders=orders
        )
        try:
            answer = await self.client.post(
                self.url,
                content=blob,
                headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
                timeout=httpx.Timeout(TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
            )
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return {"state": "not_sent"}
        except httpx.HTTPError:
            return None
        try:
            body = answer.json()
        except ValueError:
            body = None
        if isinstance(body, dict) and body.get("status") == "success":
            return body
        # A refusal of the request itself (its seal, its size, too many): nothing was judged.
        return {"state": "not_sent"} if 400 <= answer.status_code < 500 else None

    # ---- the answer --------------------------------------------------------------------------
    def _told(self, ask: _Ask, answer: dict | None) -> None:
        if answer is None:
            self.stats["no_answer"] += 1
            self._tell_plain(
                ask,
                " SUDARSHAN asked for the cancel and got no answer, so it may already be "
                "cancelled: check Orders.",
            )
            return
        today = self.clock().astimezone(IST).date()
        said = outcome_lines(ask.symbol, ask.exchange, answer, today)
        rows = answer.get("results") or []
        self.stats["cancelled"] += sum(1 for row in rows if row.get("outcome") == "cancelled")
        if ask.book == SANDBOX:
            self._tell(ask, [f"Sandbox: {line[0].lower()}{line[1:]}" for line in said])
            return
        left = self._left(ask, answer, rows)
        self._tell(ask, [*said, *(left if left and ask.claim() else [])])

    def _left(self, ask: _Ask, answer: dict, rows: list[dict]) -> list[str]:
        """The desk's own line for the orders that still work, with why each was not cancelled."""
        state = str(answer.get("state") or "")
        if state == "held":
            return []  # something is held again: a newer fill, which gets a look of its own
        spoken = {
            str(row.get("orderid")) for row in rows if row.get("outcome") not in ("left", "asked_before")
        }  # fmt: skip
        still = tuple(each for each in ask.orders or () if each not in spoken)
        if not still or ask.line_for is None:
            return []
        self.stats["left"] += len(still)
        whys = [
            WHY.get(str(row.get("why") or row.get("outcome")))
            for row in rows
            if str(row.get("orderid")) in still
        ]
        whys = list(dict.fromkeys(why for why in whys if why))
        if not whys and state in WHY_NOT_ASKED:
            whys = [WHY_NOT_ASKED[state]]
        line = ask.line_for(still)
        return [f"{line} Not cancelled for you: {'; '.join(whys)}." if whys else line]

    def _tell_plain(self, ask: _Ask, more: str = "") -> None:
        """The desk's own line, as it goes with the setting off."""
        if ask.line and ask.claim():
            self._tell(ask, [ask.line + more])

    def _tell(self, ask: _Ask, lines: list[str]) -> None:
        """No await between a claim and this: a line claimed is a line queued."""
        if not lines:
            return
        now = self.clock()
        self.queue([Alert(f"{ask.name}:{n}" if n else ask.name, KIND, 0, line, now)
                    for n, line in enumerate(lines)])  # fmt: skip


def canceller_for(settings, client: httpx.AsyncClient, queue, clock) -> LeftoverCanceller:
    """The service's own, with the key from OpenAlgo's pepper (which this process holds already)
    and the setting read from OpenAlgo's ``.env`` as it is at that moment, so a change needs no
    restart here. Without a usable pepper it never asks, and orders are told only."""
    import os

    from sudarshan.vault import BOOKS_LEFTOVER_INFO, VaultKeyError, fernet_for, pepper_from

    from .config import read_openalgo_env

    try:
        fernet = fernet_for(pepper_from(os.environ), BOOKS_LEFTOVER_INFO)
    except VaultKeyError:
        fernet = None
    return LeftoverCanceller(
        settings.openalgo_url, client, fernet,
        lambda: read_openalgo_env(settings.env_file).get(ENV), queue, clock,
    )  # fmt: skip
