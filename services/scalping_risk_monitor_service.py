"""
Scalping Risk Monitor — server-side, EVENT-DRIVEN stop-loss / target / trailing-SL.

The /scalping terminal lets a trader attach an SL, a target (TP) and an optional
trailing stop to each leg. These used to be evaluated in the browser, so they
stopped the moment the user left /scalping or closed the tab. This service runs
the engine server-side and is fully event-driven — there is NO polling:

  * Prices arrive as live ticks from the unified WebSocket proxy
    (services/websocket_client.py), and each tick drives one evaluation.
  * The watched-symbol set changes only when an SL is saved/deleted — the
    /scalping SL endpoints call sync(), so the monitor never polls the DB either.
  * Trailing updates and auto-clears are pushed to the browser via a SocketIO
    'scalping_sl_update' event, so the UI is event-driven too (no interval polling).

On breach the monitor fires a freeze-safe, whole-lot risk-reducing exit
(blueprints.scalping._reducing_exit) sized to the CURRENT live position, then
clears the SL only on a confirmed exit.

SUDARSHAN M6.9: that is one that went out whole or waits for approval, or a book that
says that nothing is held (sudarshan/books/scalp_stops.py, ``lets_go``). Anything else
leaves the stop set and is tried again, and the owner is told (stop_told.py beside it).
In Live a close that went out is then looked after: rejected by Upstox after all, it sets
the stop again (stop_done.py beside it).
The watch also takes its stops up again after a switch of the mode, and asks for the
feed until it is there.

FD / thread hygiene:
  * One shared WebSocket connection via the websocket_client singleton (subscribe
    LTP mode); re-subscribed automatically on reconnect via the auth callback.
  * Exit placement runs in a short-lived daemon worker so a slow broker call
    never blocks tick processing; the worker removes every scoped_session it
    touches (background threads have no Flask teardown).
  * stop() unsubscribes, disconnects the client and is registered with atexit.

Threading:
  * _on_tick() and _on_auth() run on the websocket client's dispatch thread,
    which also delivers ticks to the sandbox execution engine, the strategy
    tick feed and Flow. Under the gthread worker (and the development server)
    that is a real thread running in parallel with the request threads, the
    sync worker and the exit workers; under eventlet it is a greenlet.
  * self._lock is a real RLock (utils.real_threading), so it excludes for real
    under gthread. No critical section holds it across I/O: the websocket
    subscribe and unsubscribe (which wait up to 12s for the proxy), the SQLite
    writes and the Socket.IO emits all happen after it is released. Held across
    any of those, one slow proxy ack would stall every tick subscriber in the
    process.
"""

from __future__ import annotations

import atexit
import threading
import time
from collections.abc import Callable  # SUDARSHAN M6.9 E23
from typing import TYPE_CHECKING  # SUDARSHAN M6.9 E23

from utils import real_threading as _real_threading
from utils.logging import get_logger

if TYPE_CHECKING:
    from sudarshan.books.scalp_stops import Act

logger = get_logger(__name__)

MIN_TRAIL_PROFIT = 1.0  # don't trail until >= 1 in profit (matches the UI engine)
PERSIST_THROTTLE_SEC = 1.5  # rate-limit trailing-SL writes (latest value, bounds restart staleness)
EMIT_THROTTLE_SEC = 1.0  # debounce browser SL-update pushes
EXIT_RETRY_COOLDOWN_SEC = 3.0  # throttle retries for a leg whose exit keeps failing
# SUDARSHAN M6.9: that is the pause of the first half minute; then 10 s, after five minutes 30 s
# (sudarshan/books/scalp_stops.py, ``Pace``): each try reads Upstox's books.
# SUDARSHAN M6.9: a sync that left a stop unwatched is made again after this long, then after twice
# as long each time, up to the most.
SYNC_AGAIN_SEC, SYNC_AGAIN_AT_MOST_SEC = 5.0, 60.0
# SUDARSHAN M6.9: a stop that nothing has watched for this long is told to the owner, once, in market hours.
UNWATCHED_TOLD_AFTER_SEC = 60.0
SUBSCRIBE_MODE = "LTP"


def _slkey(symbol: str, exchange: str, product: str) -> str:
    return f"{exchange}:{symbol}:{product}"


def _symkey(symbol: str, exchange: str) -> str:
    return f"{exchange}:{symbol}"


def _client_usable(ws) -> bool:
    """Whether a websocket client can still deliver ticks, now or after it reconnects.

    ``alive`` (running, loop thread up) rather than ``connected``: a client
    between reconnects is still the one to use, and one whose loop has ended
    never comes back, so it must be fetched again (get_websocket_client
    replaces it). A client without ``alive`` falls back to ``connected``.
    """
    if ws is None:
        return False
    alive = getattr(ws, "alive", None)
    if alive is None:
        return bool(getattr(ws, "connected", False))
    return bool(alive)


def _taken(answer, symkeys: set[str]) -> set[str]:
    """SUDARSHAN M6.9: the symbols of ``symkeys`` that a subscribe's answer names as taken.

    The client never raises: not connected, no answer in time and a refused symbol all come back
    as ``{"status": "error"}`` or ``"partial"``, with one row a symbol where the proxy answered
    (services/websocket_client.py, ``subscribe``). Marked as subscribed all the same, such a
    symbol was never asked for again, and its stop was watched by nobody. An answer that is no
    such dict reads as all taken, as before.
    """
    if not isinstance(answer, dict) or "status" not in answer:
        return set(symkeys)
    rows = [row for row in answer.get("subscriptions") or [] if isinstance(row, dict)]
    if not rows:
        return set(symkeys) if answer.get("status") == "success" else set()
    took = {
        f"{row.get('exchange')}:{row.get('symbol')}" for row in rows if row.get("status") == "success"
    }
    return took & symkeys


def _has_callback(ws, event_type: str, callback) -> bool:
    """Whether ``callback`` is already registered on ``ws`` for ``event_type``."""
    return callback in (getattr(ws, "callbacks", None) or {}).get(event_type, ())


def evaluate_trail(state: dict, ltp: float) -> dict:
    """Pure trail evaluation (mirrors the browser's evaluateTrail).

    Long (BUY): stop sits below price and only rises. Short (SELL): stop sits
    above price and only falls. Returns updated highest/lowest/current_sl and
    whether the stop or target was breached this tick.
    """
    side = (state.get("side") or "BUY").upper()
    entry = state.get("entry_price") or 0.0
    trailing = bool(state.get("trailing_enabled"))
    step = state.get("trailing_step") or 0.0
    target = state.get("target") or 0.0
    current_sl = state.get("current_sl")
    if current_sl is None:
        current_sl = state.get("initial_sl")
    if current_sl is None:
        current_sl = entry

    if side == "SELL":
        prev_low = state.get("lowest_price")
        lowest = min(prev_low if prev_low is not None else entry, ltp)
        if trailing and step > 0 and (entry - ltp) >= MIN_TRAIL_PROFIT:
            candidate = lowest + step
            if candidate < current_sl:
                current_sl = candidate
        sl_hit = ltp >= current_sl  # short: stop ABOVE price
        target_hit = target > 0 and ltp <= target  # short: target BELOW price
        return {
            "highest_price": state.get("highest_price"),
            "lowest_price": lowest,
            "current_sl": current_sl,
            "breached": sl_hit or target_hit,
            "reason": "sl" if sl_hit else ("target" if target_hit else None),
        }

    # Long leg (BUY)
    prev_high = state.get("highest_price")
    highest = max(prev_high if prev_high is not None else entry, ltp)
    if trailing and step > 0 and (ltp - entry) >= MIN_TRAIL_PROFIT:
        candidate = highest - step
        if candidate > current_sl:
            current_sl = candidate
    sl_hit = ltp <= current_sl  # long: stop BELOW price
    target_hit = target > 0 and ltp >= target  # long: target ABOVE price
    return {
        "highest_price": highest,
        "lowest_price": state.get("lowest_price"),
        "current_sl": current_sl,
        "breached": sl_hit or target_hit,
        "reason": "sl" if sl_hit else ("target" if target_hit else None),
    }


class ScalpingRiskMonitor:
    """Singleton event-driven monitor for scalping SL / target / trailing stops."""

    _instance: ScalpingRiskMonitor | None = None
    _singleton_lock = threading.Lock()

    def __new__(cls) -> ScalpingRiskMonitor:
        with cls._singleton_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._init_once()
            return cls._instance

    def _init_once(self) -> None:
        # Real, not green: _on_tick() and _on_auth() run on the websocket
        # client's dispatch thread (a real thread under gthread and the dev
        # server), while sync(), _clear_state() and the exit workers take this
        # from their own threads. Held for in-memory bookkeeping only; see the
        # Threading note at the top of this module and utils/real_threading.
        self._lock = _real_threading.RLock()
        self._states: dict[str, dict] = {}  # slkey -> state (in-memory source of truth)
        self._subscribed: set[str] = set()  # symkey currently subscribed on the feed
        self._ws = None
        self._callbacks_registered = False
        self._exit_inflight: set[str] = set()
        # SUDARSHAN M6.9 E23: the app stops, so nothing looks after a close any more.
        self._stopping = _real_threading.Event()
        self._last_exit_attempt: dict[str, float] = {}
        self._last_persist: dict[str, float] = {}
        self._last_emit: dict[str, float] = {}
        # A stop cleared while sync() was reading the database must not be
        # brought back by the rows it read. Each clear bumps _clear_gen and,
        # while a sync is in flight, records the key it cleared; a sync drops
        # every row cleared after it started. Entries are kept only while some
        # sync that predates them is still running, so this stays tiny.
        self._clear_gen = 0
        self._cleared: dict[str, int] = {}
        self._sync_token = 0
        self._syncs_in_flight: dict[int, int] = {}
        # Background sync coalescing — sync() does blocking WS subscribe calls (up to
        # ~12s for the proxy ack), so it must NEVER run on a request thread.
        # request_sync() schedules it on a single daemon worker and coalesces repeats.
        self._sync_lock = threading.Lock()
        self._sync_pending = False
        self._sync_thread: threading.Thread | None = None
        # SUDARSHAN M6.9: set by a request, so that one made while the worker waits is not kept
        # waiting; and whether the worker waits at all, which it does from start() to stop().
        self._sync_asked = _real_threading.Event()
        self._sync_again = False
        # SUDARSHAN M6.9: whether the last sync could read the stops; and the symbols of the stops
        # he was told nothing watches, until one of them is watched again.
        self._stops_read = False
        self._unwatched_told: set[str] = set()
        atexit.register(self.stop)

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        """Initial reconcile at boot (non-blocking). Idles when nothing is set."""
        self._sync_again = True  # SUDARSHAN M6.9
        self._stopping.clear()  # SUDARSHAN M6.9 E23
        self.request_sync()

    def request_sync(self, read: bool = True) -> None:
        """Schedule a reconcile on the background worker (NEVER blocks the caller).

        Coalesces bursts: if a sync is already running, just flag that another is
        needed so it re-runs once. Safe to call from request threads.

        SUDARSHAN M6.9: ``read`` False asks the feed only (``_feed_again``); the table is not read
        again, and a worker that waits between two tries of its own goes on waiting.
        """
        with self._sync_lock:
            self._sync_pending = True
            if read:  # SUDARSHAN M6.9
                self._sync_asked.set()
            if self._sync_thread is not None and self._sync_thread.is_alive():
                return
            self._sync_thread = threading.Thread(
                target=self._sync_worker, name="scalping-sync", daemon=True
            )
            self._sync_thread.start()

    def _sync_worker(self) -> None:
        missed = 0  # SUDARSHAN M6.9: how many syncs running left a stop unwatched
        unwatched_since = 0.0  # SUDARSHAN M6.9: when the first of them did
        while True:
            with self._sync_lock:
                if not self._sync_pending:
                    self._sync_thread = None
                    return
                self._sync_pending = False
                asked = self._sync_asked.is_set()  # SUDARSHAN M6.9: by a request, not by its own wait
                self._sync_asked.clear()  # SUDARSHAN M6.9
            watched = False
            try:
                # SUDARSHAN M6.9: its own next try asks the feed only. The table is not read again,
                # so a trail that has moved since it was last written stays where it is.
                watched = self.sync() if asked or not self._stops_read else self._feed_again()
            except Exception as e:
                logger.exception("Scalping risk monitor sync error: %s", e)
            missed = missed + 1 if watched is False else 0  # SUDARSHAN M6.9
            if missed == 1:
                unwatched_since = time.monotonic()
            if missed:
                if time.monotonic() - unwatched_since >= UNWATCHED_TOLD_AFTER_SEC:
                    self._tell_unwatched()
                self._wait_for_next_sync(missed)
            else:
                self._unwatched_told.clear()

    def _feed_again(self) -> bool:
        """SUDARSHAN M6.9: ask the feed once more for the symbols it has not taken. What is watched
        stays as it is in memory; whether every stop is watched now."""
        with self._lock:
            wanted = {_symkey(s["symbol"], s["exchange"]) for s in self._states.values()}
        if not wanted:
            return True
        if not self._ensure_ws():
            return False
        with self._lock:
            missing = wanted - self._subscribed
        if missing:
            self._subscribe(missing)
        with self._lock:
            return wanted <= self._subscribed

    def _tell_unwatched(self) -> None:
        """SUDARSHAN M6.9: stops are set that nothing has watched for a minute: the owner is told,
        once a stop, while its market is open (sudarshan/books/stop_told.py, ``unwatched``)."""
        try:
            from sudarshan.books import stop_told

            with self._lock:
                unwatched = [
                    dict(state)
                    for state in self._states.values()
                    if _symkey(state["symbol"], state["exchange"]) not in self._subscribed
                ]
                read = self._stops_read
            self._unwatched_told &= {_symkey(s["symbol"], s["exchange"]) for s in unwatched} | {""}
            new = [
                s for s in unwatched if _symkey(s["symbol"], s["exchange"]) not in self._unwatched_told
            ]
            if read and not new or (not read and "" in self._unwatched_told):
                return
            told = stop_told.unwatched(new, read)
            self._unwatched_told |= {_symkey(s["symbol"], s["exchange"]) for s in told or []}
            if not read and told is not None:
                self._unwatched_told.add("")
        except Exception:
            logger.exception("The owner could not be told that a scalping stop is not watched")
        finally:
            self._remove_session("database.market_calendar_db")
            self._remove_sessions()

    def _wait_for_next_sync(self, missed: int) -> None:
        """SUDARSHAN M6.9: after a sync that left a stop set and not watched (the app has just
        started and the feed is not up, he is not logged in yet, the stops could not be read), wait
        a little and ask for the next: nothing else does, until a stop is saved or deleted. A stop
        saved meanwhile ends the wait. Only while the watch runs (start() to stop())."""
        if not self._sync_again:
            return
        wait = min(SYNC_AGAIN_SEC * 2 ** min(missed - 1, 8), SYNC_AGAIN_AT_MOST_SEC)
        _real_threading.wait_for(self._sync_asked, wait, poll=0.5)
        with self._sync_lock:
            self._sync_pending = self._sync_pending or self._sync_again

    def stop(self) -> None:
        """Tear down the feed subscription/connection (FD hygiene)."""
        self._sync_again = False  # SUDARSHAN M6.9: the sync worker waits for nothing more
        self._sync_asked.set()
        self._stopping.set()  # SUDARSHAN M6.9 E23
        ws = self._ws
        if ws is not None:
            try:
                ws.unsubscribe_all()
            except Exception:
                pass
            try:
                ws.disconnect()
            except Exception:
                pass
        with self._lock:
            self._ws = None
            self._subscribed.clear()
            self._callbacks_registered = False

    def is_running(self) -> bool:
        return self._ws is not None and getattr(self._ws, "connected", False)

    def protected_count(self) -> int:
        """How many positions a stop or target is watching now."""
        with self._lock:
            return len(self._states)

    # ------------------------------------------------------------------ sync (event)
    def sync(self) -> bool:
        """Reconcile watched symbols with the active SL states.

        Called at startup and by the SL save/delete endpoints — never on a timer.
        Rebuilds the in-memory state from the DB and subscribes/unsubscribes the
        feed to exactly the set of symbols that have an active SL.

        SUDARSHAN M6.9: also after the mode was switched, and again for a while after a sync that
        returned False: a stop may be set that nothing watches yet (``_wait_for_next_sync``).
        """
        from database.scalping_db import get_active_sl_states

        with self._lock:
            self._sync_token += 1
            token = self._sync_token
            self._syncs_in_flight[token] = self._clear_gen
        try:
            return self._sync_from(get_active_sl_states, token)
        finally:
            with self._lock:
                self._syncs_in_flight.pop(token, None)
                if self._syncs_in_flight:
                    oldest = min(self._syncs_in_flight.values())
                    self._cleared = {k: g for k, g in self._cleared.items() if g > oldest}
                else:
                    self._cleared.clear()

    def _sync_from(self, get_active_sl_states, token: int) -> bool:
        """The body of sync(), registered as in flight under ``token``."""
        try:
            # Only watch SLs for the CURRENT trading mode so sandbox SLs never
            # drive live exits (and vice-versa).
            mode = self._mode()  # SUDARSHAN M6.9: None reads the stops of both, one over the other
            rows = None if mode is None else get_active_sl_states(mode=mode)
        finally:
            self._remove_session("database.scalping_db")
        self._stops_read = rows is not None  # SUDARSHAN M6.9
        if rows is None:  # SUDARSHAN M6.9: not read is not "none is set": what is watched stays
            logger.error("Scalping risk monitor: the stops could not be read; what it watches stays")
            return False
        from sudarshan.books import scalp_stops

        rows = [r for r in rows if not scalp_stops.expired(r)]  # SUDARSHAN M6.9: nothing is held

        # Update in-memory state + compute the subscription diff under the lock; the
        # actual subscribe/unsubscribe (blocking WS calls) happen OUTSIDE the lock so
        # they never block tick processing (_on_tick).
        with self._lock:
            # Rows cleared by an exit after this sync started are stale: the
            # read may have happened before the delete. Reinstalling one would
            # breach again on the next tick with no cooldown left, and a
            # positionbook that does not yet show the first exit would send a
            # second, full-size one.
            started_at = self._syncs_in_flight.get(token, self._clear_gen)
            cleared = {k for k, g in self._cleared.items() if g > started_at}
            rows = [
                r for r in rows if _slkey(r["symbol"], r["exchange"], r["product"]) not in cleared
            ]
            now = time.monotonic()  # SUDARSHAN M6.9
            self._states = {
                _slkey(r["symbol"], r["exchange"], r["product"]): self._as_seen(r, now) for r in rows
            }
            wanted_syms = {_symkey(r["symbol"], r["exchange"]) for r in rows}
            to_remove = self._subscribed - wanted_syms

        if not wanted_syms:
            if to_remove:
                self._unsubscribe(to_remove)
            return True

        if not self._ensure_ws():
            # Not logged in / proxy unavailable yet — retried on the next sync.
            return False

        with self._lock:
            to_add = wanted_syms - self._subscribed
            to_remove = self._subscribed - wanted_syms
        if to_add:
            self._subscribe(to_add)
        if to_remove:
            self._unsubscribe(to_remove)
        with self._lock:  # SUDARSHAN M6.9: a subscribe that failed leaves its symbol out
            return wanted_syms <= self._subscribed

    def _as_seen(self, row: dict, now: float) -> dict:
        """SUDARSHAN M6.9: a stop as it is watched, with when the watch first saw this very one
        (scalp_stops.just_set). Under the lock."""
        from database.scalping_db import same_stop

        before = self._states.get(_slkey(row["symbol"], row["exchange"], row["product"]))
        known = before is not None and same_stop(before, row)
        return {**row, "seen_at": before.get("seen_at") if known else now}

    # ------------------------------------------------------------------ ws plumbing
    def _ensure_ws(self) -> bool:
        if _client_usable(self._ws):
            return True
        api_key = self._resolve_api_key()
        if not api_key:
            return False
        try:
            from services.websocket_client import get_websocket_client

            ws = get_websocket_client(api_key)
        except Exception as e:
            logger.debug("Scalping risk monitor: feed not available yet: %s", e)
            return False
        with self._lock:
            if ws is not self._ws:
                # A replacement client holds none of our subscriptions, so none
                # may be skipped as already made. At worst one is made twice.
                self._subscribed.clear()
            self._ws = ws
        # Checked on the client itself, not remembered here: the shared client
        # is replaced when it stops for good, and the replacement may or may
        # not already carry these (it adopts the old client's callbacks).
        if not _has_callback(ws, "market_data", self._on_tick):
            ws.register_callback("market_data", self._on_tick)
        if not _has_callback(ws, "auth", self._on_auth):
            # Re-subscribe after a (re)connect — the client re-auths but does not
            # restore subscriptions itself.
            ws.register_callback("auth", self._on_auth)
        self._callbacks_registered = True
        return True

    def _subscribe(self, symkeys: set[str]) -> None:
        if not symkeys or self._ws is None:
            return
        symbols = [{"exchange": k.split(":", 1)[0], "symbol": k.split(":", 1)[1]} for k in symkeys]
        try:
            answer = self._ws.subscribe(symbols, mode=SUBSCRIBE_MODE)  # blocking (off-lock)
            taken = _taken(answer, symkeys)  # SUDARSHAN M6.9: only what the feed took is marked
            with self._lock:
                self._subscribed |= taken
            if taken != symkeys:
                logger.warning(
                    "Scalping risk monitor: the feed did not take %s", sorted(symkeys - taken)
                )
        except Exception as e:
            logger.warning("Scalping risk monitor subscribe failed: %s", e)

    def _subscribe_or_ask_again(self, symkeys: set[str]) -> None:
        """SUDARSHAN M6.9: ``_subscribe`` where no worker looks at what became of it: after a
        reconnect, and for a stop set again as the old one was let go of. What the feed did not take
        there was asked for by nobody, and its stop was shown as set and watched by nobody. The sync
        worker asks from here on, and tells the owner when it lasts."""
        self._subscribe(symkeys)
        with self._lock:
            taken = symkeys <= self._subscribed
        if not taken:
            self.request_sync(read=False)

    def _unsubscribe(self, symkeys: set[str]) -> None:
        if not symkeys or self._ws is None:
            return
        symbols = [{"exchange": k.split(":", 1)[0], "symbol": k.split(":", 1)[1]} for k in symkeys]
        try:
            self._ws.unsubscribe(symbols, mode=SUBSCRIBE_MODE)  # blocking (off-lock)
        except Exception as e:
            logger.debug("Scalping risk monitor unsubscribe failed: %s", e)
        with self._lock:
            self._subscribed -= symkeys

    def _on_auth(self, data: dict) -> None:
        if data.get("status") != "success":
            return
        # Re-subscribe after a (re)connect. Snapshot + clear under the lock, then do
        # the blocking subscribe OUTSIDE the lock so ticks aren't blocked. Every
        # symbol an active stop needs, not only the ones that were subscribed: a
        # subscribe attempted while the feed was reconnecting failed, and would
        # otherwise wait for the next save or delete of a stop.
        with self._lock:
            syms = set(self._subscribed)
            syms |= {_symkey(s["symbol"], s["exchange"]) for s in self._states.values()}
            self._subscribed.clear()
        if syms:
            self._subscribe_or_ask_again(syms)  # SUDARSHAN M6.9

    # ------------------------------------------------------------------ tick handler
    def _on_tick(self, data: dict) -> None:
        try:
            symbol = data.get("symbol")
            exchange = data.get("exchange")
            inner = data.get("data") or {}
            ltp = inner.get("ltp")
            if ltp is None:
                ltp = inner.get("last_price")
            if symbol is None or exchange is None or ltp is None:
                return
            ltp = float(ltp)
            if ltp <= 0:
                return
        except (TypeError, ValueError):
            return

        # The mode is read before the lock: it may touch the settings database,
        # and nothing that can wait belongs inside the lock (see the module note).
        current_mode = self._mode()
        exits: list[tuple[str, dict, str | None]] = []
        persists: list[tuple[str, dict]] = []
        with self._lock:
            # A symbol can carry both an MIS and an NRML leg.
            matches = [
                (k, s)
                for k, s in self._states.items()
                if s.get("symbol") == symbol and s.get("exchange") == exchange
            ]
            for key, state in matches:
                # Skip SLs whose mode no longer matches (user flipped mode without
                # a resync) — never act on a sandbox SL while live, or vice-versa.
                # If mode is unknown (current_mode None), don't skip; the exit
                # worker's live-position check is the backstop.
                if current_mode and state.get("mode") and state.get("mode") != current_mode:
                    continue
                has_sl = state.get("current_sl") is not None or state.get("initial_sl") is not None
                has_target = (state.get("target") or 0) > 0
                if not has_sl and not has_target:
                    continue
                result = evaluate_trail(state, ltp)
                if result["breached"]:
                    exits.append((key, state, result["reason"]))
                    continue
                moved = (
                    result["current_sl"] != state.get("current_sl")
                    or result["highest_price"] != state.get("highest_price")
                    or result["lowest_price"] != state.get("lowest_price")
                )
                if moved:
                    state["current_sl"] = result["current_sl"]
                    state["highest_price"] = result["highest_price"]
                    state["lowest_price"] = result["lowest_price"]
                    # A copy: the write and the emit happen after the release,
                    # and must carry the values this tick produced.
                    persists.append((key, dict(state)))
        # The decisions were made under the lock; the work they call for (an
        # exit thread, a SQLite write, a Socket.IO emit) is done after it.
        for key, state, reason in exits:
            self._dispatch_exit(key, state, reason, ltp)
        for key, snapshot in persists:
            self._maybe_persist(key, snapshot)

    def _maybe_persist(self, key: str, state: dict) -> None:
        # Persist the LATEST trailed stop, rate-limited so a fast market can't storm
        # SQLite writes (which would contend the shared DB and slow every request).
        # The write always uses the current in-memory state, so staleness on a
        # restart is bounded to <= PERSIST_THROTTLE_SEC (then it re-trails on the next
        # tick). MUST carry `mode` or the upsert would write the wrong row.
        # Called without the lock held; only the throttle bookkeeping takes it.
        now = time.monotonic()
        with self._lock:
            if now - self._last_persist.get(key, 0.0) < PERSIST_THROTTLE_SEC:
                return
            self._last_persist[key] = now
        try:
            from database.scalping_db import upsert_sl_state
            from sudarshan.books import scalp_stops

            with scalp_stops.ACTS.if_free(state) as free:  # SUDARSHAN M6.9 E23
                if not free:  # he writes there just now: the next price writes where the trail stands
                    return
                upsert_sl_state(
                    {
                        "symbol": state["symbol"],
                        "exchange": state["exchange"],
                        "product": state["product"],
                        "mode": state.get("mode"),
                        "current_sl": state["current_sl"],
                        "highest_price": state.get("highest_price"),
                        "lowest_price": state.get("lowest_price"),
                        "only_if": state,  # SUDARSHAN M6.9: this stop, not one he has just set instead
                    }
                )
        except Exception as e:
            logger.debug("Trailing persist failed for %s: %s", key, e)
        finally:
            self._remove_session("database.scalping_db")
        self._emit_update(key, state, throttled=True)

    # ------------------------------------------------------------------ exit
    def _dispatch_exit(self, key: str, state: dict, reason: str | None, ltp: float) -> None:
        self._tell_if_unanswered(key, state, reason, ltp)  # SUDARSHAN M6.9
        now = time.monotonic()
        # The in-flight check and its marker are one decision, made under the
        # lock: exit workers clear the marker from their own threads.
        with self._lock:
            if self._states.get(key) is not state:
                # Cleared (or replaced by a sync) since the tick decided: an
                # exit already completed for it, or the next tick re-decides.
                return
            if key in self._exit_inflight:
                return
            # SUDARSHAN M6.9: less often the longer its close has not gone (scalp_stops.Pace)
            if now - self._last_exit_attempt.get(key, 0.0) < self._pause(state, now):
                return
            self._last_exit_attempt[key] = now
            self._exit_inflight.add(key)
            snapshot = dict(state)
        worker = threading.Thread(
            target=self._exit_and_after,  # SUDARSHAN M6.9 E23
            args=(key, snapshot, reason, ltp),
            name=f"scalping-exit-{snapshot.get('symbol')}",
            daemon=True,
        )
        worker.start()

    def _tell_if_unanswered(
        self, key: str, state: dict, reason: str | None, ltp: float
    ) -> None:
        """SUDARSHAN M6.9: a try that is out for about ten seconds is told to the owner, once a hit:
        Upstox can take two minutes to answer, and no other try is made meanwhile. Decided here, on
        the feed's thread, from memory; told on a thread of its own, as an exit is made."""
        try:
            with self._lock:
                began = self._last_exit_attempt.get(key) if key in self._exit_inflight else None
                snapshot = dict(state)
            if began is None:
                return
            from sudarshan.books import stop_told

            hit = stop_told.Hit(snapshot, reason, ltp, lambda: self._still_set(key, snapshot))
            tell = hit.unanswered(began)
            if tell is None:
                return

            def told() -> None:
                try:
                    tell()
                finally:
                    self._remove_sessions()

            threading.Thread(target=told, name="scalping-exit-told", daemon=True).start()
        except Exception:  # a word that cannot be said never costs the exit after it
            logger.exception("Whether a scalping exit has been answered could not be told")

    def _exit_and_after(self, key: str, state: dict, reason: str | None, ltp: float) -> None:
        """SUDARSHAN M6.9 E23: one exit, and then, on the same worker, what becomes of a close that went
        out in Live. The exit has ended by then as it did before."""
        after = self._exit_worker(key, state, reason, ltp)
        if after is not None:
            after()

    def _exit_worker(
        self, key: str, state: dict, reason: str | None, ltp: float
    ) -> Callable[[], None] | None:  # SUDARSHAN M6.9 E23: what is left to do after it
        symbol = state["symbol"]
        exchange = state["exchange"]
        product = state["product"]
        hit = None  # SUDARSHAN M6.9
        why = None  # SUDARSHAN M6.9: why this try left the stop set, for the pace of the next
        out, began = None, time.monotonic()  # SUDARSHAN M6.9 E23: a close to look after
        try:
            from sudarshan.books import scalp_stops, stop_done, stop_told

            last_act = scalp_stops.ACTS.last(state)  # SUDARSHAN M6.9 E23: his own, as it is hit
            # SUDARSHAN M6.9: this try, and what the owner is told of it: once a hit and cause.
            hit = stop_told.Hit(state, reason, ltp, lambda: self._still_set(key, state))
            # Guard the detection->exit race: only act if the GLOBAL mode still matches
            # this SL's mode. Exit routing (place_order/positionbook) follows the live
            # get_analyze_mode(); if the user toggled analyze/live since detection, this
            # SL now belongs to the other mode — skip (don't clear) so we never act on,
            # or wrongly clear, the wrong mode's position. It'll be re-evaluated on a
            # tick once the mode matches again.
            sl_mode = state.get("mode")
            cur_mode = self._mode()
            if sl_mode and cur_mode is not None and sl_mode != cur_mode:
                logger.info(
                    "Scalping auto-exit for %s skipped — mode changed (SL=%s, current=%s)",
                    symbol,
                    sl_mode,
                    cur_mode,
                )
                return None
            auth = self._resolve_auth()
            if auth is None:
                logger.error(
                    "Scalping auto-exit for %s: no auth (not logged in) — will retry", symbol
                )
                hit.no_key()  # SUDARSHAN M6.9
                why = "no key"
                return None
            exit_api_key, auth_token, broker = auth
            # SUDARSHAN M6.9: the book of the mode the stop was set in, sized as the close will be.
            # One that could not be read is not a flat position: the stop stays, and is tried again.
            book = scalp_stops.held_now(
                state,
                exit_api_key,
                lambda: self._live_net_qty(
                    symbol, exchange, product, exit_api_key, auth_token, broker
                ),
            )
            net_qty = book.held
            if self._mode() != cur_mode:  # SUDARSHAN M6.9: it may be the other mode's book, as above
                logger.info("Scalping auto-exit for %s skipped — mode changed as it was read", symbol)
                return None
            mode = state.get("mode")
            if net_qty is None:
                logger.warning(
                    "Scalping auto-exit for %s: what is held is not known — still set, will retry",
                    symbol,
                )
                hit.not_known(book, exit_api_key)
                why = "not known"
                return None
            other_side = scalp_stops.other_side(state, net_qty)  # SUDARSHAN M6.9
            if (net_qty == 0 or other_side) and scalp_stops.just_set(state, time.monotonic()):
                # SUDARSHAN M6.9: the entry it was set for may be in neither book yet: looked at
                # again in a moment, and let go of when they still say so then.
                logger.info("Scalping SL for %s was just set, %s is held — kept", symbol, net_qty)
                why = "just set"
                return None
            if net_qty == 0:
                hit.nothing_held(book)  # SUDARSHAN M6.9
                self._clear_state(key, symbol, exchange, product, mode, only=state)
                logger.info("Scalping SL for %s already flat — cleared", symbol)
                return None

            if other_side:  # SUDARSHAN M6.9: set for the other side
                hit.other_side(net_qty)
                self._clear_state(key, symbol, exchange, product, mode, only=state)
                logger.info("Scalping SL for %s is for the other side — cleared, nothing sent", symbol)
                return None

            action = "SELL" if net_qty > 0 else "BUY"
            qty = abs(net_qty)

            # SUDARSHAN M6.9: _reducing_exit, in the mode the stop was set in, and at once in
            # Semi-Auto with the switch for it on. Not for a stop he removed or changed while the
            # books were read.
            answer = scalp_stops.close(
                state, action, qty, exit_api_key, lambda: self._still_set(key, state)
            )
            # SUDARSHAN M6.9 E23: in Live one that went out can still be rejected. What he is told of
            # it waits for what becomes of it.
            out = stop_done.looked_after(state, book, answer, action, qty, exit_api_key)
            if out is None:
                hit.answered(answer, action, qty)
            else:
                self._as_it_stands(key, state)
                hit.taken()
            _ok, resp, _code = answer
            if scalp_stops.not_set_any_more(answer):
                self._clear_state(key, symbol, exchange, product, mode, only=state)
                logger.info("Scalping SL for %s was removed or changed — nothing sent", symbol)
            elif scalp_stops.lets_go(answer):  # SUDARSHAN M6.9: not with a part refused or lost
                act = self._clear_state(key, symbol, exchange, product, mode, only=state)
                if act.stop == scalp_stops.identity(state):
                    last_act = act  # E23: he had saved this very stop again, and it goes with it
                logger.info(
                    "Scalping auto-exit (%s) %s %s %d @~%.2f",
                    reason or "sl",
                    action,
                    symbol,
                    qty,
                    ltp,
                )
            else:
                msg = resp.get("message") if isinstance(resp, dict) else resp
                msg = msg or "not all that is held went out"  # SUDARSHAN M6.9
                why = scalp_stops.why_not(answer)
                logger.error(
                    "Scalping auto-exit FAILED for %s — still OPEN, will retry: %s", symbol, msg
                )
        except Exception as e:
            logger.exception("Scalping auto-exit error for %s: %s", symbol, e)
            why = "broke"
            if hit is not None:  # SUDARSHAN M6.9
                hit.broke()
        finally:
            # SUDARSHAN M6.9: before the next try may begin, which would take this one's own claim
            # for an exit that he asked for, and be quick again
            if out is None or why is not None:  # E23: else what becomes of it says
                self._tried(state, why)
            with self._lock:
                self._exit_inflight.discard(key)
            self._remove_sessions()
        if out is None:  # SUDARSHAN M6.9 E23
            return None

        def set_again(why: str) -> bool:
            return self._set_again(key, state, began, last_act, why)

        return lambda: self._look_after(state, out, exit_api_key, hit, set_again)

    def _as_it_stands(self, key: str, state: dict) -> None:
        """SUDARSHAN M6.9 E23: ``state``, a stop as it was when it was hit, with its trail where the watch
        has it now: the price can go back up while Upstox answers, and set again it goes on from there."""
        from database.scalping_db import same_stop

        with self._lock:
            now = self._states.get(key, state)
            if same_stop(now, state) and now.get("mode") == state.get("mode"):
                for name in ("highest_price", "lowest_price", "current_sl"):
                    state[name] = now.get(name)

    def _look_after(self, state: dict, close, api_key: str, hit, set_again) -> None:
        """SUDARSHAN M6.9 E23: look after a close that went out, on the worker that sent it, until it is
        known what became of it (sudarshan/books/stop_done.py). The stop is let go of by then: one set
        for the same position meanwhile, or in the other mode, is hit and closed as any other."""
        from sudarshan.books import stop_done

        def wait(seconds: float) -> bool:
            self._remove_sessions()  # none is held while it waits
            return _real_threading.wait_for(self._stopping, seconds, poll=0.1)

        try:
            if not stop_done.look_after(state, close, api_key, hit, wait, set_again):
                self._tried(state, None)
        except Exception:
            logger.exception("What became of the close of a scalping stop could not be looked after")
            hit.not_looked_after(close.words)
        finally:
            self._remove_sessions()

    def _set_again(self, key: str, state: dict, began: float, last_act, why: str) -> bool:
        """SUDARSHAN M6.9 E23: set a stop again whose close was rejected after it had gone out, unless he
        has done anything with the stop there since (``last_act``: his last one by then). A sync takes it
        up, as it does one that he saves."""
        from database.scalping_db import set_sl_state_again
        from sudarshan.books import scalp_stops

        with scalp_stops.ACTS.writing(state):
            if scalp_stops.ACTS.last(state) != last_act:
                return False
            # Before it can be hit again: the pace of its tries, and when the last of them began.
            self._tried(state, why)
            with self._lock:
                ours = self._last_exit_attempt.setdefault(key, began) == began
            again = set_sl_state_again(state)
        if again:
            self.request_sync()
            self._emit_update(key, state)  # the terminal reads its stops again
            return True
        with self._lock:
            if ours and self._last_exit_attempt.get(key) == began:
                del self._last_exit_attempt[key]
        return False

    def _pause(self, state: dict, now: float) -> float:
        """SUDARSHAN M6.9: how long after its last try this stop is tried again: 3 seconds at first,
        then less often, 3 again when an exit was asked for its position (scalp_stops.Pace). Asked
        with a price, on the feed's thread: memory only."""
        try:
            from sudarshan.books import scalp_stops

            return scalp_stops.PACE.pause(
                scalp_stops.identity(state), now, scalp_stops.presses(state), EXIT_RETRY_COOLDOWN_SEC
            )
        except Exception:  # the pace never costs a try
            logger.exception("How long a scalping stop waits for its next try could not be told")
            return EXIT_RETRY_COOLDOWN_SEC

    def _tried(self, state: dict, why: str | None) -> None:
        """SUDARSHAN M6.9: one try ended: ``why`` its close did not go, None when the stop is done."""
        try:
            from sudarshan.books import scalp_stops

            scalp_stops.PACE.tried(
                scalp_stops.identity(state), why, time.monotonic(), scalp_stops.presses(state)
            )
        except Exception:
            logger.exception("The pace of a scalping stop's tries could not be kept")

    def _still_set(self, key: str, state: dict) -> bool:
        """SUDARSHAN M6.9: whether this very stop is the one set now. What is saved decides, which
        the page's save and removal write before they answer; what is watched follows it a moment
        later, and decides only when the table cannot be read."""
        from database.scalping_db import get_active_sl_states, same_stop

        try:
            rows = get_active_sl_states(mode=state.get("mode"))
        finally:
            self._remove_session("database.scalping_db")
        if rows is None:
            with self._lock:
                rows = list(self._states.values())
        return any(
            _slkey(r["symbol"], r["exchange"], r["product"]) == key and same_stop(r, state)
            for r in rows
        )

    def _clear_state(
        self,
        key: str,
        symbol: str,
        exchange: str,
        product: str,
        mode: str | None = None,
        only: dict | None = None,  # SUDARSHAN M6.9
    ) -> Act:  # SUDARSHAN M6.9 E23: his last one there as it is let go of
        """SUDARSHAN M6.9: ``only``: the stop to let go of. One he has set instead of it meanwhile
        stays, saved and watched. When the table cannot be written it raises, and the stop stays:
        its next hit finds what is held and lets go then."""
        from database.scalping_db import delete_sl_state, same_stop
        from sudarshan.books import scalp_stops

        leg = {"symbol": symbol, "exchange": exchange, "product": product, "mode": mode}
        symkey = _symkey(symbol, exchange)
        # SUDARSHAN M6.9 E23: not amid a save of his, nor one between the table and what is watched
        with scalp_stops.ACTS.writing(leg):
            try:
                delete_sl_state(symbol, exchange, product, mode=mode, only=only)
            finally:
                self._remove_session("database.scalping_db")
            act = scalp_stops.ACTS.last(leg)
            with self._lock:
                # SUDARSHAN M6.9 E23: nor is the same stop of the other mode, watched since a switch
                now_set = self._states.get(key, only)
                if only is not None and not (
                    same_stop(now_set, only) and now_set.get("mode") == only.get("mode")
                ):
                    return act
                self._states.pop(key, None)
                self._last_persist.pop(key, None)
                self._last_exit_attempt.pop(key, None)
                self._last_emit.pop(key, None)
                # A sync reading the database right now may have read this row
                # before the delete above; tell it not to bring the stop back.
                self._clear_gen += 1
                if self._syncs_in_flight:
                    self._cleared[key] = self._clear_gen
                read_again = bool(self._syncs_in_flight) and only is not None  # SUDARSHAN M6.9
                # Drop the feed subscription if no other leg needs this symbol.
                # Decided here, done after the release: the unsubscribe waits for
                # the proxy's ack, and ticks for every symbol wait on this lock.
                need_unsub = not any(
                    _symkey(s["symbol"], s["exchange"]) == symkey for s in self._states.values()
                )
        if read_again:  # SUDARSHAN M6.9: that sync leaves out one he has just set instead, too
            self.request_sync()
        if need_unsub:
            self._unsubscribe({symkey})
            # A stop saved for the same symbol while the unsubscribe was in
            # flight saw it still subscribed and did not subscribe again.
            with self._lock:
                wanted_again = symkey not in self._subscribed and any(
                    _symkey(s["symbol"], s["exchange"]) == symkey for s in self._states.values()
                )
            if wanted_again:
                self._subscribe_or_ask_again({symkey})  # SUDARSHAN M6.9
        self._emit_update(key, None, cleared=True, symbol=symbol, exchange=exchange, product=product)
        return act

    # ------------------------------------------------------------------ emit
    def _emit_update(
        self,
        key: str,
        state: dict | None,
        throttled: bool = False,
        cleared: bool = False,
        symbol: str | None = None,
        exchange: str | None = None,
        product: str | None = None,
    ) -> None:
        if throttled:
            now = time.monotonic()
            with self._lock:
                if now - self._last_emit.get(key, 0.0) < EMIT_THROTTLE_SEC:
                    return
                self._last_emit[key] = now
        try:
            from extensions import socketio

            payload = {
                "symbol": symbol or (state or {}).get("symbol"),
                "exchange": exchange or (state or {}).get("exchange"),
                "product": product or (state or {}).get("product"),
                "cleared": cleared,
            }
            if state is not None:
                payload["current_sl"] = state.get("current_sl")
                payload["target"] = state.get("target")
            socketio.emit("scalping_sl_update", payload)
        except Exception as e:
            logger.debug("scalping_sl_update emit failed: %s", e)

    # ------------------------------------------------------------------ helpers
    def _live_net_qty(self, symbol, exchange, product, api_key, auth_token, broker) -> int | None:
        """SUDARSHAN M6.9: None when the positions could not be read; 0 is "nothing is held"."""
        from services.positionbook_service import get_positionbook

        try:
            ok, resp, _code = get_positionbook(
                api_key=api_key, auth_token=auth_token, broker=broker
            )
        except Exception as e:
            logger.debug("Positionbook fetch error: %s", e)
            return None  # SUDARSHAN M6.9
        if not ok or not isinstance(resp, dict) or not isinstance(resp.get("data"), list):
            return None  # SUDARSHAN M6.9
        ex = (exchange or "").upper()
        pr = (product or "").upper()
        for p in resp.get("data") or []:
            if (
                p.get("symbol") == symbol
                and (p.get("exchange") or "").upper() == ex
                and (p.get("product") or "").upper() == pr
            ):
                try:
                    return int(float(p.get("quantity") or 0))
                except (TypeError, ValueError):
                    return None  # SUDARSHAN M6.9
        return 0

    def _mode(self) -> str | None:
        """Current trading mode ('analyze'/'live') for segregating SLs.

        NOT cached here on purpose: get_analyze_mode() is already TTL-cached AND
        invalidated on toggle (set_analyze_mode), so it's both cheap and fresh. A
        local cache would create a window where breach detection (cached mode) and
        exit routing (live get_analyze_mode) disagree right after a toggle — which
        could clear/act on the wrong mode's SL and drop protection. Returns None if
        undeterminable; callers then degrade safely (the exit worker's live-position
        check + the per-exit mode guard still protect).
        """
        try:
            from database.settings_db import get_analyze_mode

            return "analyze" if get_analyze_mode() else "live"
        except Exception:
            return None
        finally:
            self._remove_session("database.settings_db")

    def _resolve_api_key(self) -> str | None:
        from database.auth_db import get_api_key_for_tradingview
        from database.user_db import find_user_by_username

        try:
            user = find_user_by_username()
            if not user:
                return None
            return get_api_key_for_tradingview(user.username)
        finally:
            self._remove_session("database.user_db")

    def _resolve_auth(self):
        """Resolve (api_key, auth_token, broker) for positionbook + exits.

        Pass the api_key ONLY (auth_token/broker None) and let the service layer
        route by mode — sandbox in analyze mode, live otherwise. Required because
        place_order validates a mandatory `apikey` regardless of auth path, and
        get_positionbook routes by param presence (auth_token+broker would force
        the live book and hide sandbox positions). Returns None if no api_key.
        """
        from database.auth_db import get_api_key_for_tradingview
        from database.user_db import find_user_by_username

        try:
            user = find_user_by_username()
            if not user:
                return None
            api_key = get_api_key_for_tradingview(user.username)
            if not api_key:
                return None
            return api_key, None, None
        finally:
            self._remove_session("database.user_db")

    def _remove_session(self, module_name: str) -> None:
        try:
            import importlib

            mod = importlib.import_module(module_name)
            sess = getattr(mod, "db_session", None)
            if sess is not None:
                sess.remove()
        except Exception:
            pass

    def _remove_sessions(self) -> None:
        for module_name in (
            "database.scalping_db",
            "database.symbol",
            "database.user_db",
            "database.auth_db",
            "database.settings_db",
            "database.telegram_db",  # SUDARSHAN M6.9: read to tell the owner
        ):
            self._remove_session(module_name)

    def watches(self, symbol: str, exchange: str, product: str, mode: str) -> bool:
        """SUDARSHAN M6.9 (v0.15.0 verify V1b): whether a stop loss or target is set on this leg
        in ``mode``, so this monitor sends its own exit when one is reached, and again every few
        seconds while a refused one stays due. In memory only, under the lock; no I/O."""
        key = _slkey(symbol, str(exchange or "").upper(), str(product or "").upper())
        with self._lock:
            state = self._states.get(key)
            if state is None or (state.get("mode") and state.get("mode") != mode):
                return False
            return (
                state.get("current_sl") is not None
                or state.get("initial_sl") is not None
                or (state.get("target") or 0) > 0
            )


# Module-level singleton + accessors.
scalping_risk_monitor = ScalpingRiskMonitor()


def get_scalping_risk_monitor() -> ScalpingRiskMonitor:
    return scalping_risk_monitor


def start_scalping_risk_monitor() -> None:
    """Start (initial sync) the singleton monitor. Safe to call multiple times."""
    get_scalping_risk_monitor().start()


def notify_sl_changed() -> None:
    """Event hook: an SL was saved/deleted — reconcile the watched symbol set.

    Non-blocking: schedules the reconcile on the monitor's background worker so the
    HTTP request that triggered it returns immediately (sync() does blocking WS
    subscribe calls and must never run on a request thread).
    """
    try:
        get_scalping_risk_monitor().request_sync()
    except Exception as e:
        logger.debug("Scalping risk monitor sync skipped: %s", e)
