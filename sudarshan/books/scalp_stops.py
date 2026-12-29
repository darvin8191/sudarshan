"""The scalping terminal's stops while every order waits for approval (Semi-Auto; M6.9, v0.29.0).

The server watches the stop, the target and the trail the terminal sets on a position, and closes it
when one is hit (``services/scalping_risk_monitor_service.py``). That close goes by API key, so in
Semi-Auto it waits in the Action Center like any order that does, and the watch ends with it: until the
owner approves, the position is open and the terminal no longer looks after it.

- **Words, by themselves.** ``closes_wait`` lets the terminal say it beside its stops before one is hit,
  and the owner is told the moment it happens (``stop_told``).
- **``SUDARSHAN_SCALP_STOP_AT_ONCE``** (``order_flags``; it ships off). In the book its stage covers the
  close goes at once, as his own Exit does: with his broker login, so the door that keeps an order for
  approval is not asked. Everything after that is what such a close takes in Auto: the claim, both of
  Upstox's books, the hold, and the next try when it was refused or not answered.

**A stop never acts on a position of the other side** (``other_side``): a long's stop finds a short
held, or the reverse, and it sends nothing, is done, and the owner is told.

**In every order mode, a stop is let go only when the book says that nothing is held, or its close went
out or waits.** In Live one that went out is then looked after, and rejected by Upstox after all it sets the
stop again (``stop_done``), unless he has set or removed one there meanwhile (``ACTS``). What is held is read from the book of the mode the stop was set in, as the close
itself is sized (``held_now``). A book that could not be read is not a flat position: the stop stays set and
is tried again with the next price, three seconds on at first and then less often (``Pace``).

A close goes in the mode its stop was set in, or not at all (``close``). The app can be switched between
the tick that hit the stop and the order, and what the watch read of the position is one book's. Nor does
it go for a stop he removed or changed while the books were read: the watch asks as the order leaves, and
lets go of that very stop only, never of one he has set instead (``scalping_db.same_stop``).
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any

from sudarshan.books import approval, exit_guard, expected_mode, order_flags, surface_exits
from sudarshan.books.surface_exits import Answer, Book
from utils import real_threading
from utils.keyed_locks import KeyedLocks
from utils.logging import get_logger

logger = get_logger(__name__)

NO_LOGIN = "The app is not logged in to Upstox, so the close of a stop was not sent. Log in again."
#: What ``/scalping/api/sl`` answers when the stops could not be read, or one could not be removed.
NOT_READ = "Your stops could not be read just now. Reload the page to look again."
NOT_REMOVED = "The stop could not be removed just now. It is still set. Remove it again."
#: Marks the answer of a close that was not sent because its stop is not set any more.
_NOT_SET = "stop_not_set"


def goes_at_once(mode: object) -> bool:
    """Whether the close of a stop set in ``mode`` ("live" or "analyze") asks for no approval."""
    book = order_flags.LIVE_BOOK if mode == expected_mode.LIVE else order_flags.SANDBOX_BOOK
    return order_flags.covers(order_flags.SCALP_STOP_AT_ONCE, book)


def closes_wait(api_key: str | None, mode: str) -> dict[str, str]:
    """What the terminal's page is told beside its stops: ``{"closes_wait": why}`` while a close would
    wait for approval (``approval.SEMI_AUTO``), or is not sent until the app can read whether it has to
    (``approval.UNREAD``); empty when it goes at once."""
    if not api_key or goes_at_once(mode):
        return {}
    why = approval.why_not_at_once(api_key)
    return {"closes_wait": why} if why else {}


def mode_of(state: dict[str, Any]) -> str:
    """The mode a stop was set in; the sandbox's for one that does not say, as the table has it."""
    return str(state.get("mode") or expected_mode.ANALYZE)


def position_of(state: dict[str, Any]) -> exit_guard.Position:
    return exit_guard.position_of(state["exchange"], state["symbol"], state["product"])


def of_a_short(state: dict[str, Any]) -> bool:
    """Whether a stop was set for a short position; one that does not say its side is a long's."""
    return str(state.get("side") or "").upper() == "SELL"


#: When an OpenAlgo symbol of a future or an option expires.
_EXPIRES = re.compile(r"(\d{2})([A-Z]{3})(\d{2})(?:FUT|\d+(?:\.\d+)?(?:CE|PE))$")


def expired(state: dict[str, Any], today: date | None = None) -> bool:
    """Whether the contract a stop is set on expired before ``today`` (India's date): nothing of it is
    held, and the feed takes it no more. Its row stays in the table when the position was closed
    another way: it was asked for once a minute for ever, and the owner told to look after a position
    that is gone. False for a share, and for what does not read as a contract."""
    found = _EXPIRES.search(str(state.get("symbol") or "").upper())
    months = exit_guard._MONTHS.split("|")
    if not found or found.group(2) not in months:
        return False
    day, month, year = found.groups()
    try:
        last = date(2000 + int(year), months.index(month) + 1, int(day))
    except ValueError:
        return False
    return last < (today or datetime.now(exit_guard.IST).date())


def other_side(state: dict[str, Any], held: int) -> bool:
    """Whether what is held is on the other side than the stop was set for: a long's stop and a short
    position, or the reverse. A stop's row stays when its position is closed another way, and it is
    for one contract, not for one position: without this a long's stop bought back a short he
    opened later. Such a stop sends nothing and is done, unless it was just set (``just_set``); a stop
    that does not say its side is a long's, as the watch reads it."""
    return held != 0 and (held < 0) != of_a_short(state)


#: A stop the watch has seen for less than this is not let go of because nothing is held, or the other
#: side is: the terminal sets its stop for an entry as the order has gone, and both of Upstox's books can
#: be that order behind. As long as an exit with no order number counts as placed just now.
SETTLES_S = exit_guard.EXIT_SHOWS_WITHIN_S


def just_set(state: dict[str, Any], now: float) -> bool:
    """Whether the watch first saw this very stop a moment ago (``seen_at``, monotonic: the sync that
    took it up). Hit in that moment, with the entry it was set for in neither book yet, it was let go
    of as one for no position, and the position then opened with nothing looking after it."""
    seen = state.get("seen_at")
    return seen is not None and now - seen < SETTLES_S


def held_now(state: dict[str, Any], api_key: str, positions: Callable[[], int | None]) -> Book:
    """What is held of the position a stop is set on, in the book of the mode it was set in.

    Upstox's positions with the order book's fills, as the close is sized under its claim a moment
    later, each read cut off after a few seconds: a position opened a moment ago is held before the
    positions list it. ``held`` None: it cannot be told now, which is never "nothing is held".
    Nor can it be told while an order approved a moment ago is not in the order book yet.

    Args:
        positions: The held quantity from the positions alone, None when they could not be read: for
            a broker whose books are not read here.
    """
    from sudarshan.books import compared
    from sudarshan.guard import readers

    position = position_of(state)
    side = "BUY" if of_a_short(state) else "SELL"
    if mode_of(state) != expected_mode.LIVE:
        return compared.sandbox_book(api_key, position, side)
    with readers.limited():
        book = surface_exits.book_reader(api_key)(*position, side)
        if not book.sized:
            held = positions()
            return Book(held=held, positions_read=held is not None)
    if compared.SENT.unlisted(position[1], book.statuses):
        # An order approved a moment ago is not listed yet: its fill is in neither book, perhaps.
        return replace(book, held=None, unlisted=True)
    return replace(book, held=0) if book.held is None and book.closed_out else book


def close(
    state: dict[str, Any],
    action: str,
    quantity: int,
    api_key: str,
    still_set: Callable[[], bool] = lambda: True,
) -> Answer:
    """Send the close of a stop that was hit, for what its watch found held.

    Args:
        still_set: Whether this very stop is still the one set, asked as the order leaves.

    Returns:
        The answer of the terminal's own close (``blueprints/scalping._reducing_exit``), or one that
        ``not_set_any_more`` knows. A refusal leaves the stop set, and the watch tries again.
    """
    from blueprints.scalping import _reducing_exit
    from sudarshan.guard import readers

    def not_now() -> Answer | None:
        if still_set():
            return None
        said = "The stop was removed or changed, so nothing was sent."
        return (
            False,
            {"status": "error", "message": said, "nothing_sent": True, _NOT_SET: True},
            409,
        )

    mode = mode_of(state)
    token = broker = None
    if goes_at_once(mode):
        from database.auth_db import get_auth_token_broker

        token, broker = get_auth_token_broker(api_key)
        if not token or not broker:  # by API key alone it would wait for approval after all
            return False, {"status": "error", "message": NO_LOGIN, "nothing_sent": True}, 403
    where = state["symbol"], state["exchange"], state["product"]
    # In Live the books it reads under its claim are cut off too: his own Exit waits for that claim.
    in_time = readers.limited() if mode == expected_mode.LIVE else nullcontext()
    with expected_mode.expecting(mode), in_time:
        return _reducing_exit(*where, action, quantity, token, broker, api_key, not_now)


def not_set_any_more(answer: Answer) -> bool:
    """Whether nothing was sent because the stop was removed or changed meanwhile."""
    return isinstance(answer[1], dict) and answer[1].get(_NOT_SET) is True


def lets_go(answer: Answer) -> bool:
    """Whether the stop is done with this answer of its close: all of it went out (what becomes of it in
    Live is for ``stop_done``), it waits for approval, or the books read as it was sized say that nothing
    is held any more. A close above the freeze quantity goes as several orders: with one refused, or not
    answered, the stop stays, and what is left goes with the next try, for what the book says is held
    then. So does what was filled between the watch's look and the book its close was sized by."""
    _ok, response, status = answer
    if approval.waits(answer):
        return True
    if surface_exits.placed_whole(answer):
        return not response.get(surface_exits.MORE_HELD)
    return surface_exits.held(response, status) and response.get("why") == surface_exits.NO_POSITION


# -- what he does with it himself -------------------------------------------------------------------------


@dataclass(frozen=True)
class Act:
    """What he last did himself with the stop of a position. ``number`` is another one for each act;
    ``stop`` is what he saved (``identity``), None when he removed it."""

    number: int = 0
    stop: tuple | None = None


class Acts:
    """His own saves and removals, by position and mode (E23). A stop whose close was rejected is set again
    only when he has done neither since it was hit: one he removed while Upstox was slow to answer stays
    removed, and of two stops whose closes were both rejected the later one is set again. The very same
    stop, saved again before the watch lets go of it, goes with it and is set again with it.

    ``writing`` holds the position's stop for one of them: his save, his removal, and whatever the watch
    writes there. So each act is either seen by the watch or comes after it. In memory only."""

    def __init__(self, kept_at_most: int = 512) -> None:
        self._writes = KeyedLocks(name="scalping stops")
        self._lock = real_threading.Lock()  # for dict work alone
        self._last: dict[tuple, Act] = {}
        self._number, self._kept_at_most = 0, kept_at_most

    def writing(self, state: dict[str, Any]) -> AbstractContextManager[None]:
        """Held while the stop of the position that ``state`` names is written, in its mode."""
        return self._writes.hold(self._key(state))

    def if_free(self, state: dict[str, Any]) -> AbstractContextManager[bool]:
        """``writing`` for the feed's thread, which waits for nobody: gives whether it holds it."""
        return self._writes.try_hold(self._key(state), 0)

    def last(self, state: dict[str, Any]) -> Act:
        """His last act on the position ``state`` names, in its mode."""
        with self._lock:
            return self._last.get(self._key(state), Act())

    def note(self, state: dict[str, Any], removed: bool = False) -> None:
        """He has just saved ``state``, or removed the stop there; asked inside ``writing``."""
        gone = removed or not state.get("is_active", True)
        key, stop = self._key(state), None if gone else identity(state)
        with self._lock:
            self._number += 1
            self._last.pop(key, None)  # the newest stands last
            self._last[key] = Act(self._number, stop)
            while len(self._last) > self._kept_at_most:
                del self._last[next(iter(self._last))]

    @staticmethod
    def _key(state: dict[str, Any]) -> tuple:
        return (mode_of(state), *position_of(state))


ACTS = Acts()


# -- how often a stop that stays set is tried ----------------------------------------------------------

#: Until this long after a close first did not go for one reason, a try this far from the last. Each
#: try reads Upstox's positions and orders, two or three reads. Every 3 seconds for as long as the
#: price stayed past the stop, one refused stop used about 1,800 of the 2,000 reads Upstox allows in
#: half an hour, and his own Exit needs those reads too.
PACES = ((30.0, 3.0), (300.0, 10.0))
SLOWEST_S = 30.0
#: A hit is over when no try has failed for this long (``stop_told.OVER_S``): the next begins quick.
PACE_OVER_S = 300.0


@dataclass
class _Tries:
    since: float  # monotonic: when the close first did not go for this reason, or he pressed
    why: str
    last: float  # the last try that failed
    pressed: int  # ``presses`` as that try ended


class Pace:
    """When a stop that stays set is tried again: every 3 seconds for the first half minute, then
    every 10, after five minutes every 30. It begins again when the reason its close did not go for
    changes, and when an exit was asked for that position meanwhile, by him or by anything else
    (``presses``): the next price is then tried, unless the last try was under 3 seconds ago. An exit
    that a strategy tries again and again asks all the time, and the stop read both books with every
    price. No I/O; the clock is passed in. Asked with every price on the feed's thread and told by the
    exit's worker, so under one real lock held for dict work."""

    def __init__(self) -> None:
        self._lock = real_threading.Lock()
        self._kept: dict[tuple, _Tries] = {}

    def pause(self, stop: tuple, now: float, pressed: int, quickest: float) -> float:
        """How long after its last try ``stop`` may be tried again. ``quickest``: the pause of the
        first half minute, and of a stop no try of which has failed."""
        with self._lock:
            tries = self._kept.get(stop)
            if tries is None or now - tries.last > PACE_OVER_S:
                return quickest
            if pressed != tries.pressed:
                tries.since, tries.pressed = now, pressed
                return quickest
            lasted = now - tries.since
        if lasted < PACES[0][0]:
            return quickest
        return next((every for until, every in PACES if lasted < until), SLOWEST_S)

    def tried(self, stop: tuple, why: str | None, now: float, pressed: int) -> None:
        """One try of ``stop`` ended. ``why``: the reason its close did not go, None when the stop
        is done with it or was not acted on."""
        with self._lock:
            for each, tries in list(self._kept.items()):
                if now - tries.last > PACE_OVER_S:
                    del self._kept[each]
            if why is None:
                self._kept.pop(stop, None)
                return
            tries = self._kept.get(stop)
            if tries is None or tries.why != why:
                tries = self._kept[stop] = _Tries(now, why, now, pressed)
            tries.last, tries.pressed = now, pressed

    def __len__(self) -> int:
        with self._lock:
            return len(self._kept)


PACE = Pace()


def identity(state: dict[str, Any]) -> tuple:
    """A stop as it is set: its mode, its position, and what he set. Moved, it is another one."""
    from database.scalping_db import SL_SET_FIELDS

    return (mode_of(state), *position_of(state), *(state.get(name) for name in SL_SET_FIELDS))


def presses(state: dict[str, Any]) -> int:
    """How often an exit was asked for the position of a stop, in the book of its mode."""
    book = (
        order_flags.LIVE_BOOK if mode_of(state) == expected_mode.LIVE else order_flags.SANDBOX_BOOK
    )
    return exit_guard.EXITS.presses(book, position_of(state))


#: A figure in a refusal: the margin that is missing or the price it was judged at moves with every try.
_FIGURE = re.compile(r"\d[\d,.]*")


def without_figures(said: object) -> str:
    """A refusal's words as they stay from try to try: "you need 5,234.50 more" and "you need 5,301.00
    more" are one reason."""
    return _FIGURE.sub("#", str(said or ""))


def why_not(answer: Answer) -> str:
    """The reason a close did not go, as one word or sentence that stays the same from try to try:
    ``exit_once``'s own reason where it has one (its sentences carry a time), else what was said
    without its figures."""
    _ok, response, status = answer
    body = response if isinstance(response, dict) else {}
    return f"{status}: {body.get('why') or without_figures(body.get('message'))}"


def mode_switched() -> None:
    """The app was switched between Live and Analyze: the watch, where it runs, takes up the stops of
    the mode it is in now. It is told of a stop saved or removed only, so after a switch and back one
    was shown as set and watched by nobody."""
    service = sys.modules.get("services.scalping_risk_monitor_service")
    if service is not None:
        service.notify_sl_changed()
