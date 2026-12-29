"""What the owner is told of a scalping stop that was hit, and how often (M6.9, v0.29.0).

A stop, a target or a trail of the scalping terminal stays set until its work is done
(``scalp_stops.lets_go``), and tries again while the price is past it, every three seconds at first
(``scalp_stops.Pace``). He is told, in
every order mode, on Telegram (by the path the risk guard's messages take) and on every open screen (by
the event the terminal's stops have):

- **at once** when its close, or a part of it, was refused; when Upstox took it and it was rejected or
  cancelled after that (``stop_done``); when it waits for his approval; and when the position is held in
  another product now, or on the other side than the stop was set for, where the stop ends with nothing
  sent;
- **after about ten seconds** (``WAIT_S``) when it could not be sent: what is held could not be read,
  another exit is on its way or not seen ended, the app is not logged in, something went wrong; when
  Upstox has not answered it for that long, which can take two minutes with no other try made meanwhile;
  and when Upstox took it and it has not filled, or cannot be seen. A moment that passes by itself is no
  news;
- **once for each of these causes while one hit lasts**, never once a try. A hit is over when no try has
  failed for ``OVER_S``: the price went back;
- **once more** when the close has gone out after all (in Live: has filled), or the book says that nothing
  is held any more: his last message said that the position is open.

Each names the contract, what was hit, at which price and when, and the way to be out: Exit in Positions,
or the Upstox app where the app cannot read or send, and for a Live position while the app is in Analyze
mode. Nothing is told of a stop he has removed or changed meanwhile, nor of one that was not acted on
because the app was switched to the other mode. What became of a close that Upstox has taken is told
whatever he has set since.

``HITS`` remembers what was told, for one stop as it is set (another price is another stop), in memory
only: after a restart he may be told once more. It is asked by the watch's workers, which can be two
threads, and by the price that comes while one of them waits, so deciding is done under one real lock held
for dict work; the telling comes after it, on a worker. Nothing here starts a thread or a timer: what is due
is told as the next try fails or the next price comes. Nothing here places, sizes or stops an order, and
nothing here raises.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import wraps
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from sudarshan.books import (
    approval,
    exit_guard,
    expected_mode,
    kept,
    scalp_stops,
    stop_done,
    surface_exits,
)
from sudarshan.books.exit_guard import _BY_MARKET_ORDER
from sudarshan.books.surface_exits import Answer, Book
from utils import real_threading
from utils.logging import get_logger

logger = get_logger(__name__)

#: The event the terminal's stops have already: ``says`` is the sentence for the screen, ``tone`` its kind.
STOP_EVENT = "scalping_sl_update"

#: Why a close did not go, did not go whole, or did not fill once it had gone: the stop is set again
#: (``UNDONE``), or nothing of it looks after the position any more (``LEFT``). These are told at once.
REFUSED, PART, MOVED, TURNED = "refused", "part", "moved", "turned"
UNDONE, LEFT = "undone", "left"
_AT_ONCE = frozenset({REFUSED, PART, MOVED, TURNED, UNDONE, LEFT})
#: These are told when they last: the last two of a close that Upstox has taken.
NOT_KNOWN, HELD, NOT_SENT, BROKE = "not_known", "held", "not_sent", "broke"
NO_ANSWER, WORKS, NOT_SEEN = "no_answer", "works", "not_seen"
#: The ones that end the stop: nothing is owed to him after them.
_ENDS = frozenset({MOVED, TURNED, LEFT})

#: The others are told when the close is not done after this long: the fourth try, three seconds apart.
WAIT_S = 9.0
OVER_S = 300.0
#: One he was told of is remembered for a trading day, so that he is told how it ended.
OWED_FOR_S = 16 * 3600.0
KEPT_AT_MOST = 64

EXIT_IN_POSITIONS = "To be out now, use Exit in Positions."
_IN_THE_UPSTOX_APP = "Close it in the Upstox app if you want out."
_POSITION_MAY_BE_OPEN = "The position may still be open."
_NOT_LOGGED_IN = "the app is not logged in to Upstox. Log in again"


@dataclass
class _Kept:
    """One hit whose close is not done."""

    began: float  # monotonic: the start of the first try that failed
    at: float  # the same moment, epoch, for the words
    price: float
    seen: float  # monotonic: the last failure
    told: set[str] = field(default_factory=set)
    owed: bool = False  # he was told that it did not go, and not yet how it ended


class Hits:
    """The stops whose close did not go, by the stop as it is set. No I/O; the clock is passed in."""

    def __init__(self) -> None:
        self._lock = real_threading.Lock()
        self._kept: dict[tuple, _Kept] = {}

    def failed(self, stop: tuple, cause: str, first: _Kept, now: float) -> _Kept | None:
        """One try of ``stop`` that failed for ``cause``: the hit as he has to be told of it now, or None.

        Args:
            first: This try, for a hit that begins with it.
        """
        with self._lock:
            self._tidy(now)
            hit = self._kept.get(stop)
            if hit is None or now - hit.seen > OVER_S:
                first.owed = hit is not None and hit.owed
                hit = self._kept[stop] = first
            hit.seen = now
            if cause in hit.told or (cause not in _AT_ONCE and now - hit.began < WAIT_S):
                return None
            hit.told.add(cause)
            hit.owed = cause not in _ENDS
            return hit

    def may_say_again(self, stop: tuple, cause: str) -> None:
        """``cause`` is news once more, though he was told of it in this hit."""
        with self._lock:
            hit = self._kept.get(stop)
            if hit is not None:
                hit.told.discard(cause)

    def ended(self, stop: tuple) -> bool:
        """The stop is done, or not set any more: whether he was told that its close did not go."""
        with self._lock:
            hit = self._kept.pop(stop, None)
        return hit is not None and hit.owed

    def _tidy(self, now: float) -> None:
        """Drop the hits that are over, and the ones seen longest ago of too many; under the lock."""
        for stop, hit in list(self._kept.items()):
            if now - hit.seen > (OWED_FOR_S if hit.owed else OVER_S):
                del self._kept[stop]
        while len(self._kept) > KEPT_AT_MOST:
            del self._kept[min(self._kept, key=lambda each: self._kept[each].seen)]

    def __len__(self) -> int:
        with self._lock:
            return len(self._kept)


HITS = Hits()


def _quietly(tell: Callable[..., None]) -> Callable[..., None]:
    """Words never cost a close: what goes wrong in ``tell`` is logged."""

    @wraps(tell)
    def told(*args: Any) -> None:
        try:
            tell(*args)
        except Exception:
            logger.exception("The owner could not be told what became of a scalping stop")

    return told


class Hit:
    """One try of the watch to close the position of a stop that was hit, and what became of it."""

    def __init__(
        self,
        state: dict[str, Any],
        reason: str | None,
        price: float,
        still_set: Callable[[], bool],
    ) -> None:
        """``still_set``: whether this very stop is still the one set, asked before he is told of it."""
        self.state, self.reason, self._still_set = state, reason, still_set
        now = time.monotonic()
        self._first = _Kept(now, time.time(), price, now)
        self._over = self._taken = False

    # -- what became of it ----------------------------------------------------------------------------
    @_quietly
    def no_key(self) -> None:
        """The app has no user or no API key, so nothing can be read or sent."""
        why = "the app has no API key to send it with. Make one on the API Key page"
        self._not_sent(why, "may still be", EXIT_IN_POSITIONS)

    @_quietly
    def not_known(self, book: Book, api_key: str) -> None:
        """What is held could not be told (``scalp_stops.held_now``)."""
        live = self._mode == expected_mode.LIVE
        if live and surface_exits._session(api_key, None, None) == (None, None):
            self._not_sent(_NOT_LOGGED_IN, "may still be", self._by_hand)
        else:
            self._not_read(_unread(book) if live else "the sandbox's positions could not be read")

    @_quietly
    def nothing_held(self, book: Book) -> None:
        """The book says that nothing is held as the stop's product: the stop is done."""
        self._over = True
        closes_a_long = str(self.state.get("side") or "").upper() != "SELL"
        moved = {
            product: quantity
            for product, quantity in book.elsewhere.items()
            if quantity and (quantity > 0) == closes_a_long
        }
        if moved:
            self._failed(MOVED, lambda hit: self._moved_words(hit, moved), cleared=True)
        elif HITS.ended(self._stop):
            self._tell(self._gone_words(), "info", cleared=True)

    @_quietly
    def other_side(self, held: int) -> None:
        """What is held is on the other side than the stop was set for (``scalp_stops.other_side``):
        nothing is sent and the stop is done."""
        self._over = True
        self._failed(TURNED, lambda hit: self._turned_words(hit, held), cleared=True)

    def taken(self) -> None:
        """Upstox has taken its close, all of it, and the stop is let go of. What he is told from here on
        is what became of that close, whatever he has set there since. Told once that nothing looks after
        the position he may have set the same stop again: when this close leaves it so too, he hears it."""
        self._over = self._taken = True
        self._still_set = lambda: True
        HITS.may_say_again(self._stop, LEFT)

    @_quietly
    def done(self, asked: str) -> None:
        """The close that went out has filled, all of it, by Upstox's order book (``stop_done``)."""
        if HITS.ended(self._stop):
            self._tell(self._after_all_words(asked, "has filled"), "success", cleared=True)

    @_quietly
    def not_done_yet(self, asked: str, found: str, no_login: bool) -> None:
        """The close that went out has not filled, or what became of it cannot be seen.

        Args:
            found: What the order book says of it (``stop_done.became``).
            no_login: The app has no Upstox login to read the order book with.
        """
        has_it = f": Upstox has it, {asked}"
        if found in (stop_done.WORKS, stop_done.WORKS_IN_PART):
            parted = found == stop_done.WORKS_IN_PART
            works = (
                ": a part of it was rejected, and the rest is still working."
                if parted
                else ", and it is still working."
            )
            way = (
                "cancel that order and close the position in the Upstox app"
                if self._elsewhere
                else "cancel that order in Orders, then use Exit in Positions"
            )
            said = (
                f"{has_it}{works} {_POSITION_MAY_BE_OPEN} Nothing more is sent. To be out another way, "
                f"{way}. The app does not send it again after that."
            )
            self._not_done(WORKS, said)
            return
        if no_login:
            why = ", but the app is not logged in to Upstox, so it cannot see what became of it."
            then = "Log in again, or look in the Upstox app."
        elif found == stop_done.NOT_READ:
            why = ", but Upstox's orders could not be read, so what became of it is not known."
            then = "Look in the Upstox app."
        else:
            why, then = ", but its order list does not show it yet.", "Look in the Upstox app."
        self._not_done(NOT_SEEN, f"{has_it}{why} {_POSITION_MAY_BE_OPEN} {then}")

    @_quietly
    def undone(
        self, asked: str, quantity: int, found: str, why: str, held: int | None, now: str
    ) -> None:
        """Upstox took its close, and it ended with less than all of it filled.

        Args:
            asked, quantity: What the close was, in words, and how much it was for.
            found: How it ended (``stop_done.REJECTED``, ``CANCELLED``, ``NEVER_CAME``).
            why: Upstox's words for a rejection.
            held: What is still held on the stop's side (signed); None when that is not known.
            now: What looks after it now (``stop_done.AGAIN``, ``ANOTHER``, ``NOTHING``).
        """
        part = held is not None and abs(held) < quantity
        which = "part of it" if part else "it"
        ended = {
            stop_done.REJECTED: f"{which} was then rejected{_because(why)}",
            stop_done.CANCELLED: f"{which} was then cancelled.",
        }.get(found, "its order list does not show it.")
        if held is None:
            left = f"How much you still hold is not known. {_POSITION_MAY_BE_OPEN}"
        else:
            left = f"{abs(held)} are still open." if part else "The position is still open."
        said = f". Upstox took its close, {asked}, but {ended} {left} {self._now_words(found, held, now)}"
        again = now == stop_done.AGAIN
        self._failed(
            UNDONE if again else LEFT, lambda hit: self._lead(hit) + said, cleared=not again
        )

    def _now_words(self, found: str, held: int | None, now: str) -> str:
        """What looks after a position whose close ended undone, and how to be out of it."""
        if now == stop_done.NOTHING:
            ended = ": this one ended with that order" if found == stop_done.CANCELLED else ""
            unset = f"No stop or target looks after it now{ended}."
            if self._elsewhere or held is None:
                return f"{unset} {_IN_THE_UPSTOX_APP}"
            return f"{unset} Set one in the scalping terminal, or use Exit in Positions to be out."
        looks = (
            f"The {self._what} is set again"
            if now == stop_done.AGAIN
            else "What you have set there since then looks after it"
        )
        if self._elsewhere:
            return (
                f"{looks}, but the app is in Analyze mode now, and acts on it only in Live. "
                f"{self._by_hand}"
            )
        tries = f"{looks} and tries again." if now == stop_done.AGAIN else f"{looks}."
        return f"{tries} {EXIT_IN_POSITIONS if held is not None else self._by_hand}"

    @_quietly
    def not_looked_after(self, asked: str) -> None:
        """Something went wrong in the app before it was known what became of a close Upstox has."""
        said = (
            f". Upstox took its close, {asked}, but something went wrong in the app, so what became of it "
            f"is not known. {_POSITION_MAY_BE_OPEN} Look in the Upstox app."
        )
        self._failed(LEFT, lambda hit: self._lead(hit) + said, cleared=True)

    @_quietly
    def answered(self, answer: Answer, action: str, quantity: int) -> None:
        """Its close was answered (``scalp_stops.close``), and the answer says what became of it."""
        _ok, response, _status = answer
        body = response if isinstance(response, dict) else {}
        asked = f"{action.lower()} {body.get('sent_quantity') or quantity}"
        if scalp_stops.not_set_any_more(answer):
            HITS.ended(self._stop)
        elif approval.waits(answer):
            self._over = True
            HITS.ended(self._stop)
            self._tell(self._waits_words(asked), "warning", cleared=True)
        elif surface_exits.placed_whole(answer):
            self._over = True
            if not scalp_stops.lets_go(answer):
                return  # more was filled meanwhile, and goes with the next try
            if HITS.ended(self._stop):
                self._tell(self._after_all_words(asked), "success", cleared=True)
        elif scalp_stops.lets_go(answer):
            self.nothing_held(Book(held=0))
        elif not expected_mode.marks(response):  # switched to the other mode: it acts in its own
            self._did_not_go(answer, body, asked)

    def unanswered(self, began: float) -> Callable[[], None] | None:
        """The try that began at ``began`` (monotonic) is still out. Asked with every price that comes,
        on the feed's thread: it looks in memory only, and gives back what tells him, for a worker, when
        he has to be told now."""
        now = time.monotonic()
        lasted = now - began
        if lasted < WAIT_S:
            return None
        self._first.began, self._first.at = began, self._first.at - lasted
        hit = HITS.failed(self._stop, NO_ANSWER, self._first, now)
        if hit is None:
            return None
        live = self._mode == expected_mode.LIVE
        who = "Upstox" if live else "the sandbox"
        then = _BY_MARKET_ORDER if live else "exit it in Positions."
        said = (
            f"{self._lead(hit)}, and {who} has not answered its close for {int(lasted)} seconds: it may "
            f"have gone through. Check Orders: if it is not there and the position is still open, {then}"
        )
        return lambda: self._say(NO_ANSWER, said)

    @_quietly
    def broke(self) -> None:
        """Something went wrong before it was known what became of it."""
        if not self._over:
            said = ": something went wrong in the app. The position may still be open."
            self._not_done(BROKE, f"{said} {self._stays} {EXIT_IN_POSITIONS}")

    def _did_not_go(self, answer: Answer, body: dict[str, Any], asked: str) -> None:
        ok, _response, status = answer
        if ok:
            self._in_part(body, asked)
        elif surface_exits.held(body, status) or not surface_exits.refused(answer):
            if body.get("why") == surface_exits.UNCONFIRMED:
                self._not_read("Upstox's positions or orders could not be read, or do not add up")
            else:
                self._not_done(HELD, f". {_sentence(body.get('message'))} {self._stays}")
        elif why := self._why_not_sent(body, status):
            self._not_sent(
                why, "is still", self._by_hand if status in (403, 429) else EXIT_IN_POSITIONS
            )
        else:
            said = (
                f", but its close, {asked}, was refused{_because(body.get('message'))} The position is "
                f"still open. {self._stays} {EXIT_IN_POSITIONS}"
            )
            self._failed(REFUSED, lambda hit: self._lead(hit) + said)

    def _in_part(self, body: dict[str, Any], asked: str) -> None:
        """Some of the orders its close went out as were refused, or not answered."""
        parts = [each for each in body.get("results") or [] if isinstance(each, dict)]
        failed = [each for each in parts if each.get("status") != "success"]
        out = sum(int(each.get("quantity") or 0) for each in parts if each not in failed)
        unknown = body.get(surface_exits.PARTS_UNKNOWN) or 0
        if len(failed) <= unknown:  # none was refused: whether all of it went is not known yet
            self._not_done(HELD, f". {surface_exits.EXIT_NOT_CONFIRMED} {self._stays}")
            return
        because = _because(*(each.get("message") for each in failed))
        why = f"The rest was refused{because}"
        if unknown:
            why = (
                f"Part of the rest was refused{because} For part of it no answer came, and it may have "
                "gone through."
            )
        said = (
            f", but only {out} of its close, {asked}, went out. {why} What is left is still open. "
            f"{self._stays} {self._by_hand if unknown else EXIT_IN_POSITIONS}"
        )
        self._failed(PART, lambda hit: self._lead(hit) + said)

    def _not_read(self, why: str) -> None:
        said = (
            f": {why}, so how much you hold is not known. The position may still be open. {self._stays} "
            f"{self._by_hand}"
        )
        self._not_done(NOT_KNOWN, said)

    def _not_sent(self, why: str, may_be: str, out_now: str) -> None:
        said = f": {why}. The position {may_be} open. {self._stays} {out_now}"
        self._not_done(NOT_SENT, said)

    @staticmethod
    def _why_not_sent(body: dict[str, Any], status: int) -> str | None:
        """Why the app itself did not send a close it answers as refused; None for a true refusal."""
        from services import order_router_service as router

        if status == 429:  # the app's own queue for Upstox (utils/broker_backpressure.py)
            return "Upstox takes only so many requests at a time, and its turn has not come"
        return {
            router.INVALID_API_KEY_MESSAGE: _NOT_LOGGED_IN,
            scalp_stops.NO_LOGIN: _NOT_LOGGED_IN,
            router.ORDER_MODE_UNREADABLE_MESSAGE: "the app could not read whether your orders wait for "
            "your approval",
            kept.NOT_KEPT: "it has to wait for your approval, and the app could not write it down",
        }.get(str(body.get("message")))

    # -- whether he is told, and where ------------------------------------------------------------------
    def _not_done(self, cause: str, said: str) -> None:
        """A cause that is told when it lasts."""

        def words(hit: _Kept) -> str:
            return f"{self._lead(hit)}, and its close is not done after {_lasted(hit)}{said}"

        self._failed(cause, words)

    def _failed(self, cause: str, words: Callable[[_Kept], str], cleared: bool = False) -> None:
        """This try failed for ``cause``: ``words`` of the hit when he has to be told of it now."""
        hit = HITS.failed(self._stop, cause, self._first, time.monotonic())
        if hit is not None:
            self._say(cause, words(hit), cleared)

    @_quietly
    def _say(self, cause: str, said: str, cleared: bool = False) -> None:
        if self._still_set():
            self._tell(said, "error" if cause in _AT_ONCE else "warning", cleared)
        else:
            HITS.ended(self._stop)

    def _tell(self, said: str, tone: str, cleared: bool) -> None:
        from extensions import emit_from_any_thread
        from sudarshan.guard import gate

        if self._mode != expected_mode.LIVE:
            named = said.startswith(self._name)
            said = f"Sandbox: {said if named else said[0].lower() + said[1:]}"
        gate._tell_owner(said)
        where = {name: self.state[name] for name in ("symbol", "exchange", "product")}
        emit_from_any_thread(STOP_EVENT, {**where, "cleared": cleared, "says": said, "tone": tone})

    # -- the words ------------------------------------------------------------------------------------------
    @property
    def _mode(self) -> str:
        return scalp_stops.mode_of(self.state)

    @property
    def _stop(self) -> tuple:
        """The stop as it is set: moved, it is another one."""
        from database.scalping_db import SL_SET_FIELDS

        where = scalp_stops.position_of(self.state)
        return (self._mode, *where, *(self.state.get(name) for name in SL_SET_FIELDS))

    @property
    def _elsewhere(self) -> bool:
        """Whether the app is in the other mode than the stop now: its Orders and Positions show that
        mode's, and the watch acts on that mode's stops."""
        from database.settings_db import get_analyze_mode

        try:
            now = expected_mode.ANALYZE if get_analyze_mode() else expected_mode.LIVE
        except SQLAlchemyError:  # he is told all the same, as for the mode the stop was set in
            logger.exception("The mode could not be read for what is told of a scalping stop")
            return False
        return now != self._mode

    @property
    def _name(self) -> str:
        return exit_guard.trader_name(scalp_stops.position_of(self.state))

    @property
    def _what(self) -> str:
        if self.reason == "target":
            return "target"
        moved = self.state.get("current_sl") != self.state.get("initial_sl")
        return "trailing stop" if self.state.get("trailing_enabled") and moved else "stop"

    @property
    def _stays(self) -> str:
        return f"The {self._what} stays set and tries again."

    @property
    def _by_hand(self) -> str:
        """How to be out where the app's own Exit may not go either."""
        live = self._mode == expected_mode.LIVE
        return exit_guard.CLOSE_BY_HAND if live else EXIT_IN_POSITIONS

    def _lead(self, hit: _Kept) -> str:
        """What was hit, at which price and when."""
        exchange, product = self.state["exchange"], self.state["product"]
        figure = f"{hit.price:.4f}" if exchange in ("CDS", "BCD") else f"{hit.price:.2f}"
        happened = "was reached" if self._what == "target" else "was hit"
        return (
            f"Your {self._what} on {self._name} as {product} {happened} at {figure} "
            f"({exit_guard.clock(hit.at)})"
        )

    def _waits_words(self, asked: str) -> str:
        return (
            f"{self._lead(self._first)}. Semi-Auto is on, so its close, {asked}, waits for your approval "
            "in the Action Center. Nothing has gone out yet, and the scalping terminal no longer watches "
            "this position. Approve it there, or use Exit in Positions to be out now."
        )

    def _after_all_words(self, asked: str, has: str = "has gone out") -> str:
        now = exit_guard.clock(time.time())
        return (
            f"The close of your {self._what} on {self._name} as {self.state['product']} {has} after all: "
            f"{asked} ({now})."
        )

    @property
    def _nothing_went(self) -> str:
        """What there is to say of the close of a stop that ends because of what is held now."""
        return "Its close was not filled" if self._taken else "Nothing was sent"

    def _gone_words(self) -> str:
        now, product = exit_guard.clock(time.time()), self.state["product"]
        return (
            f"{self._name} is not held as {product} any more ({now}), so your {self._what} on it is done. "
            "Nothing more is sent."
        )

    def _turned_words(self, hit: _Kept, held: int) -> str:
        was, now = ("short", "long") if held > 0 else ("long", "short")
        return (
            f"{self._lead(hit)}, but it was set for a {was} position and you are {now} {abs(held)} "
            f"as {self.state['product']} now. {self._nothing_went}, and this {self._what} is done: it "
            "does not look after the position you hold now. Set one for it if it has none, or use Exit "
            "in Positions to be out."
        )

    def _moved_words(self, hit: _Kept, moved: dict[str, int]) -> str:
        there = " and ".join(f"{abs(quantity)} as {product}" for product, quantity in moved.items())
        return (
            f"{self._lead(hit)}, but nothing is held as {self.state['product']} any more: you hold "
            f"{there}. {self._nothing_went}, and this {self._what} is done: it does not look after what "
            f"you hold as {' or '.join(moved)}. Set one there if it has none, or use Exit in Positions to "
            "be out."
        )


#: A stop that is set and that nothing watches, and the same when the stops could not be read.
_UNWATCHED = (
    "{0} set, but the app gets no prices for {1} just now: the price feed is not connected, or has "
    "not taken {2}. Until it does, nothing watches {1} and {3} nothing. The app keeps asking. Look "
    "after the position yourself, or use Exit in Positions to be out."
)
_STOPS_UNREAD = (
    "The app has not been able to read your scalping stops for a minute, so a stop you set in the "
    "terminal may be watched by nobody. Look after your positions yourself until this passes, or "
    "use Exit in Positions to be out."
)


def unwatched(states: list[dict[str, Any]], read: bool = True) -> list[dict[str, Any]] | None:
    """Tell the owner that stops are set which nothing watches (the watch asks after about a minute
    of it, once a stop), by the channels a hit is told by. Only for the ones whose market is open
    now: at night nothing has to watch them.

    Args:
        states: The stops the price feed has not taken.
        read: False when the stops' table itself could not be read, so which are set is not known.

    Returns:
        The stops he was told of; for ``read`` False an empty list when he was told, None when
        the market is closed.
    """
    from database.market_calendar_db import is_market_open
    from extensions import emit_from_any_thread
    from sudarshan.guard import gate

    if not read:
        if not is_market_open():
            return None
        gate._tell_owner(_STOPS_UNREAD)
        emit_from_any_thread(
            STOP_EVENT, {"cleared": False, "says": _STOPS_UNREAD, "tone": "warning"}
        )
        return []
    told = [state for state in states if is_market_open(str(state.get("exchange") or ""))]
    if not told:
        return told
    names = [
        f"{exit_guard.trader_name(scalp_stops.position_of(state))} as {state['product']}"
        for state in told
    ]
    listed = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    one = len(told) == 1
    said = _UNWATCHED.format(
        f"Your stop on {listed} is" if one else f"Your stops on {listed} are",
        "it" if one else "them",
        "this contract" if one else "these contracts",
        "it closes" if one else "they close",
    )
    if scalp_stops.mode_of(told[0]) != expected_mode.LIVE:
        said = f"Sandbox: {said}"
    gate._tell_owner(said)
    where = {name: told[0][name] for name in ("symbol", "exchange", "product")}
    emit_from_any_thread(STOP_EVENT, {**where, "cleared": False, "says": said, "tone": "warning"})
    return told


def _unread(book: Book) -> str:
    """What could not be read of a Live position, or does not add up."""
    if book.unlisted:
        return "an order you approved a moment ago is not in Upstox's order list yet"
    if not book.positions_read:
        return "Upstox's positions could not be read"
    if not book.orders_read:
        return "Upstox's orders could not be read"
    if not book.listed:
        return "Upstox's positions do not list it"
    return "Upstox's positions and orders do not add up for it"


def _because(*messages: object) -> str:
    """The first reason a refusal gave, without Upstox's error code, to end a sentence with."""
    from broker.upstox.api.order_api import _refusal_words
    from utils.httpx_client import UNANSWERED_ORDER_MESSAGE

    given = (
        _refusal_words({"message": each}) for each in messages if each != UNANSWERED_ORDER_MESSAGE
    )
    said = next(filter(None, given), "")
    return f": {_sentence(said)}" if said else ", and no reason was given."


def _sentence(said: object) -> str:
    text = str(said or "").strip()
    return text if not text or text[-1] in ".!?" else f"{text}."


def _lasted(hit: _Kept) -> str:
    seconds = hit.seen - hit.began
    return f"{int(seconds)} seconds" if seconds < 90 else f"{int(seconds // 60)} minutes"
