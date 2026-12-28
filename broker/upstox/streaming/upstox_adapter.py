# broker/upstox/streaming/upstox_adapter.py
"""
Upstox V3 WebSocket adapter implementation (synchronous).

Uses sync websocket-client (same as Angel/Dhan) to avoid asyncio event loop
conflicts with eventlet in gunicorn+eventlet deployments.
"""
import json
import math  # SUDARSHAN: no NaN or Infinity in a published tick (M11.3)
import threading
from typing import Any

from database.auth_db import get_auth_token
from utils.logging import get_logger
from websocket_proxy.base_adapter import BaseBrokerWebSocketAdapter
from websocket_proxy.mapping import SymbolMapper

from . import sudarshan_payload  # SUDARSHAN: the normalized tick payload (M11.3)
from .sudarshan_socket import AdapterSocketMixin  # SUDARSHAN: key modes, feed health
from .upstox_client import UpstoxWebSocketClient


class UpstoxWebSocketAdapter(BaseBrokerWebSocketAdapter, AdapterSocketMixin):  # SUDARSHAN
    """
    Upstox V3 WebSocket adapter implementation.

    Features:
    - Uses synchronous websocket-client (no asyncio event loop needed)
    - Processes protobuf messages decoded to dict format
    - Manages subscriptions and market data publishing
    - Compatible with eventlet/gunicorn deployments
    """

    # NOTE: there is deliberately no THREAD_JOIN_TIMEOUT here. Nothing in this
    # package joins a thread — join() under eventlet becomes a green wait that
    # raises Timeout (see UpstoxWebSocketClient.disconnect) — so a constant
    # advertising a join bound the code does not implement was only misleading.
    #
    # NOTE on Upstox V3 connection limits:
    #   Standard tier: 2 connections per user
    #   Plus tier:     5 connections per user
    # The pool size is driven by the MAX_WEBSOCKET_CONNECTIONS environment
    # variable in .env — set it to 2 if you are on Standard, or up to 5 on Plus.
    # Its generic default of 3 is ONE TOO MANY for a Standard account: the pool
    # happily builds a 3rd adapter, Upstox refuses it, and nothing about that is
    # obvious from this side (connect() returns success because the handshake runs
    # in a background thread), so UpstoxWebSocketClient names the cause explicitly
    # once a socket has failed to open several times in a row.
    #
    # The per-mode KEY caps from the same table live in UpstoxWebSocketClient
    # (MODE_KEY_LIMITS / MODE_COMBINED_LIMITS) and are enforced there, because
    # every subscribe — batched, replayed or direct — passes through its
    # subscribe(). See upstox-api-docs/21a-websocket-market-data-v3.md.

    # Upstox sends 30 levels for these exchanges only. BSE, BFO, MCX and CDS keys
    # subscribed in `full_d30` still carry 5 (checked live, 2026-12-22), so they
    # stay on `full` rather than use up one of its 50 keys.
    D30_EXCHANGES = frozenset({"NSE", "NFO"})
    D30_LEVELS = 30
    DEFAULT_LEVELS = 5

    def __init__(self):
        super().__init__()
        self.logger = get_logger("upstox_websocket")
        self.ws_client: UpstoxWebSocketClient | None = None
        self.user_id: str | None = None
        self.subscriptions: dict[str, dict[str, Any]] = {}
        self.market_status: dict[str, Any] = {}
        self.connected = False
        self.running = False
        self.lock = threading.Lock()

        # Batch subscription queue (mirrors Zerodha pattern).
        # Coalesces multiple subscribe() calls into one or two WS messages
        # (one per Upstox mode: ltpc / full) and naturally bridges the cold-
        # start race between connect() returning and _on_connect firing.
        self.subscription_queue: list[dict[str, Any]] = []
        self.batch_timer: threading.Timer | None = None
        self.batch_delay = 0.5  # seconds — long enough to absorb the WS handshake

        # Bumped by every teardown and by the handshake replay. A Timer stamps
        # the value it was armed with and refuses to act on a mismatch, which is
        # the only way to stop one that fired before cancel() could reach it.
        self._batch_generation = 0

        # Per-instrument LTPC cache. Upstox V3 sends incremental ticks where
        # `fullFeed.marketFF.ltpc` may be absent on packets that only update
        # `marketLevel`. We cache the last LTPC so quote/depth packets can
        # carry forward a non-zero LTP into validation downstream.
        self._last_ltpc: dict[str, dict[str, Any]] = {}

        # SUDARSHAN (M11.3): the same carry-forward for the day's candle and volume
        # (sudarshan_payload.DayCarry). Both are dropped per key when its feed is
        # released, and wholesale on disconnect().
        self._day_carry = sudarshan_payload.DayCarry()

        # One-shot flag so a depth request served with fewer levels than asked is
        # logged once rather than on every symbol.
        self._depth_downgrade_warned = False

        # `full_d30` is for Upstox Plus accounts and no API reports the plan.
        # A connection that closes after `full_d30` was sent and before any 30-level
        # tick arrived is treated as a refusal, so the replay uses `full` and
        # an account without Plus keeps its feed instead of reconnecting forever.
        self._d30_pending = False
        self._d30_confirmed = False
        self._d30_refused = False

    def initialize(
        self, broker_name: str, user_id: str, auth_data: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Initialize the adapter with authentication data"""
        try:
            self.user_id = user_id
            auth_token = self._get_auth_token(auth_data, user_id)
            if not auth_token:
                return self._create_error_response("AUTH_ERROR", "No authentication token found")

            # initialize() is unconditional and callers do re-run it on an
            # existing adapter (websocket_proxy/server.py re-initializes one that
            # reported an error). Dropping the reference to a client whose
            # _run_websocket loop is alive would orphan its socket and its thread
            # permanently — the same unrecoverable leak connect() guards against,
            # through a different door — so stop the old one before replacing it.
            self._release_ws_client()

            # Pass user_id so the client can re-read a fresh bearer token from
            # the database on reconnect (tokens roll over daily at ~3 AM IST).
            self.ws_client = UpstoxWebSocketClient(auth_token, user_id=user_id)
            self._wire_callbacks()

            self.logger.debug("UpstoxWebSocketClient initialized successfully")
            return self._create_success_response("Initialized Upstox WebSocket adapter")

        except Exception as e:
            self.logger.error(f"Initialization error: {e}")
            return self._create_error_response("INIT_ERROR", str(e))

    def connect(self) -> dict[str, Any]:
        """Establish WebSocket connection"""
        try:
            if self.connected:
                return self._create_success_response("Already connected")

            if not self.ws_client:
                return self._create_error_response(
                    "NOT_INITIALIZED", "WebSocket client not initialized"
                )

            # `self.connected` goes False the moment the socket drops and the
            # client's backoff holds it there for up to 30s — the same window
            # subscribe() documents below. Without this second test a caller
            # landing in it starts a SECOND _run_websocket loop, which overwrites
            # the client's `ws` slot and orphans the first socket and thread
            # beyond any reach. The client refuses re-entry too; this keeps the
            # adapter's own flags honest and reports the truth to the caller.
            if self.ws_client.running:
                self.running = True
                return self._create_success_response("Connect already in progress")

            # A previous disconnect() released the ZMQ publisher (see
            # _ensure_zmq_publisher for why it has to). Restore it before the
            # feed starts, otherwise this connect reports success, opens a real
            # socket and burns an Upstox connection slot while every tick is
            # dropped into a closed publisher.
            self._ensure_zmq_publisher()
            self._wire_callbacks()

            success = self.ws_client.connect()

            if success:
                self.connected = True
                self.running = True
                self.logger.info("Connected to Upstox WebSocket")
                return self._create_success_response("Connected to Upstox WebSocket")
            else:
                return self._create_error_response(
                    "CONNECTION_FAILED", "Failed to connect to Upstox WebSocket"
                )

        except Exception as e:
            self.logger.error(f"Connection error: {e}")
            return self._create_error_response("CONNECTION_ERROR", str(e))

    def subscribe(
        self, symbol: str, exchange: str, mode: int = 2, depth_level: int = 0
    ) -> dict[str, Any]:
        """Subscribe to market data"""
        if mode not in [1, 2, 3]:
            return self._create_error_response(
                "INVALID_MODE", f"Invalid mode {mode}. Must be 1 (LTP), 2 (Quote), or 3 (Depth)"
            )

        if not self.ws_client:
            return self._create_error_response(
                "NOT_INITIALIZED", "WebSocket client not initialized"
            )

        # `self.connected` goes False the moment the socket drops, and the client's
        # backoff can hold it there for up to 30s. Rejecting during that window
        # would fail a subscribe that the existing replay machinery is already able
        # to honour: the subscription is recorded, and _on_connect re-issues
        # everything in self.subscriptions on the next handshake. So accept while
        # the client is still running (connected or reconnecting) and only refuse
        # once it has actually been stopped.
        if not (self.connected or self.ws_client.running):
            return self._create_error_response("NOT_CONNECTED", "WebSocket is not connected")

        token_info = SymbolMapper.get_token_from_symbol(symbol, exchange)
        if not token_info:
            return self._create_error_response(
                "SYMBOL_NOT_FOUND", f"Symbol {symbol} not found for exchange {exchange}"
            )

        instrument_key = self._create_instrument_key(token_info)
        correlation_id = f"{symbol}_{exchange}_{mode}"

        # SUDARSHAN (M18.2): Depth asked for again at other levels (5 or 30) moves its one key.
        levels = self._change_depth(correlation_id, exchange, depth_level) if mode == 3 else None
        if levels is not None:
            return self._create_success_response(
                f"Depth of {symbol} on {exchange} is held at {levels} levels", actual_depth=levels
            )

        with self.lock:
            existing = self.subscriptions.get(correlation_id)
            if existing is not None:
                self.logger.debug(f"Already subscribed to {symbol} on {exchange} with mode {mode}")
                extra = {"actual_depth": existing["depth_level"]} if mode == 3 else {}
                return self._create_success_response(
                    f"Already subscribed to {symbol} on {exchange}", **extra
                )
            granted_depth = depth_level
            if mode == 3:
                granted_depth = self._grant_depth_level(instrument_key, exchange, depth_level)

            subscription_info = {
                "symbol": symbol,
                "exchange": exchange,
                "mode": mode,
                "depth_level": granted_depth,
                "token": token_info["token"],
                "instrument_key": instrument_key,
            }
            self.subscriptions[correlation_id] = subscription_info
            self.subscription_queue.append(subscription_info)
            self.logger.debug(f"Queued subscription: {correlation_id} -> {subscription_info}")

        if mode == 3 and granted_depth < depth_level and not self._depth_downgrade_warned:
            self._depth_downgrade_warned = True
            self.logger.warning(
                f"Depth {depth_level} requested for {symbol}.{exchange}; serving {granted_depth} "
                f"levels. Upstox gives 30 levels to Plus accounts only, on NSE and NFO, for up "
                f"to 50 symbols per connection."
            )

        # Defer the actual WS send by `batch_delay` seconds so multiple
        # subscribes coalesce into a single grouped-by-mode message. The
        # delay also bridges the cold-start race between connect() returning
        # and _on_connect firing — by the time the timer expires, the
        # handshake has typically completed. If it hasn't, _process_batch_
        # subscriptions defers; _on_connect will replay from self.subscriptions.
        self._start_batch_timer()

        return self._create_success_response(
            f"Subscription queued for {symbol}.{exchange}",
            symbol=symbol,
            exchange=exchange,
            mode=mode,
            **({"actual_depth": granted_depth} if mode == 3 else {}),
        )

    def _start_batch_timer(self) -> None:
        """Arm (or rearm) the batched-subscribe timer."""
        with self.lock:
            if self.batch_timer is not None:
                self.batch_timer.cancel()
            timer = threading.Timer(
                self.batch_delay,
                self._process_batch_subscriptions,
                args=(self._batch_generation,),
            )
            timer.daemon = True
            self.batch_timer = timer
            timer.start()

    def _process_batch_subscriptions(self, generation: int | None = None) -> None:
        """Drain the subscription queue and send one bulk-subscribe per mode.

        Upstox V3's `instrumentKeys` field accepts an array, so N symbols of
        the same mode collapse to a single message. Modes 2 and 3 both map
        to Upstox's `full` feed, so they coalesce into the same message.

        `generation` is the value `self._batch_generation` held when this timer
        was armed; every teardown bumps it. cancel() cannot stop a Timer that
        has already passed its cancel point, so the stamp is what keeps such a
        timer from acting against a torn-down adapter. It is None when the body
        is invoked directly rather than by a Timer, which always proceeds.
        """
        # Snapshot under lock — release before the WS send to avoid blocking
        # subsequent subscribe() calls during network I/O.
        with self.lock:
            # Clear the handle only if it is OURS. Clearing it unconditionally
            # let a timer that had passed its cancel point discard the handle to
            # whatever _start_batch_timer armed in the meantime, leaving that
            # newer timer invisible to every cancel path. A Timer IS its own
            # thread, so identity against current_thread() is the whole test.
            if self.batch_timer is threading.current_thread():
                self.batch_timer = None

            if generation is not None and generation != self._batch_generation:
                # Teardown (or a handshake replay) happened between this timer
                # firing and it reaching the lock. Whatever it was going to send
                # has already been dealt with by whoever bumped the generation.
                return

            queue = self.subscription_queue[:]
            self.subscription_queue.clear()

        if not queue:
            return

        # If the WS handshake hasn't completed, do nothing — _on_connect will
        # replay every recorded subscription from self.subscriptions (which
        # already includes everything we just dequeued).
        if not (self.ws_client and getattr(self.ws_client, "_connected", False)):
            # INFO, not DEBUG: if the socket never opens (the classic case being a
            # connection over the Upstox per-user limit), this line is the only
            # trace that a "successfully queued" subscription was never sent.
            self.logger.info(
                f"Batch deferred: WS not connected yet. {len(queue)} subscription(s) "
                f"will be sent from _on_connect."
            )
            return

        # SUDARSHAN (M18.2): each key once, in the mode its records need now.
        with self.lock:
            keys_by_mode = self._keys_by_needed_mode(sub["instrument_key"] for sub in queue)

        for mode_str, instrument_keys in keys_by_mode.items():
            try:
                self.logger.info(
                    f"Batch subscribing {len(instrument_keys)} instrument(s) in {mode_str} mode"
                )
                self._note_d30_sent(mode_str)
                self.ws_client.subscribe(instrument_keys, mode_str)
                self._settle_d30(instrument_keys, mode_str)  # SUDARSHAN (M18.2)
            except Exception as e:
                self.logger.error(f"Batch subscribe failed for mode {mode_str}: {e}")

    def unsubscribe(self, symbol: str, exchange: str, mode: int = 2) -> dict[str, Any]:
        """Unsubscribe from market data"""
        try:
            if not self.ws_client:
                return self._create_error_response(
                    "NOT_INITIALIZED", "WebSocket client not initialized"
                )

            token_info = SymbolMapper.get_token_from_symbol(symbol, exchange)
            if not token_info:
                return self._create_error_response(
                    "SYMBOL_NOT_FOUND", f"Symbol {symbol} not found for exchange {exchange}"
                )

            instrument_key = self._create_instrument_key(token_info)
            correlation_id = f"{symbol}_{exchange}_{mode}"

            with self.lock:
                if correlation_id not in self.subscriptions:
                    self.logger.debug(f"Not subscribed to {symbol} on {exchange} with mode {mode}")
                    return self._create_success_response(
                        f"Not subscribed to {symbol} on {exchange}"
                    )

                # SUDARSHAN (M11.3, M18.2): one Upstox key serves every mode of a
                # symbol. While another mode's record still needs the key, only this
                # record goes, and the key is switched down if Upstox now sends more
                # than the rest need (sudarshan_socket). It leaves Upstox with its
                # last record, never in between.
                shares_key = any(
                    sub.get("instrument_key") == instrument_key
                    for cid, sub in self.subscriptions.items()
                    if cid != correlation_id
                )
                # SUDARSHAN (M18.2): Upstox forgets every key when its socket closes,
                # so with the socket closed the last record goes now. Refusing left it
                # to the reconnect's replay, which streamed the key with no owner.
                closed = not shares_key and self._socket_closed()
                if shares_key or closed:
                    self.subscriptions.pop(correlation_id, None)
                if closed:
                    self._last_ltpc.pop(instrument_key, None)
                    self._day_carry.forget(instrument_key)

            if closed:  # SUDARSHAN (M18.2): released here; nothing to tell Upstox
                self._forget_key(instrument_key)
                self.logger.info(f"Released {symbol} on {exchange}; the Upstox socket is closed")
                return self._create_success_response(f"Unsubscribed from {symbol} on {exchange}")

            if shares_key:
                # SUDARSHAN (M18.2): the record is gone, so the release has happened.
                # Reporting a failure now would have the pool restore a mode this
                # adapter no longer holds; switching the key down is best effort.
                try:
                    self._narrow_key(instrument_key)
                except Exception:
                    self.logger.exception(f"Could not switch {instrument_key} to a lower mode")
                self.logger.debug(
                    f"Released {symbol} on {exchange} mode {mode}; another mode keeps its feed"
                )
                return self._create_success_response(f"Unsubscribed from {symbol} on {exchange}")

            success = self.ws_client.unsubscribe([instrument_key])

            if success:
                with self.lock:
                    self.subscriptions.pop(correlation_id, None)
                    # SUDARSHAN (M11.3): the key left Upstox, so its carry-forward
                    # goes too; a later subscribe starts from fresh values.
                    self._last_ltpc.pop(instrument_key, None)
                    self._day_carry.forget(instrument_key)
                self.logger.info(f"Unsubscribed from {symbol} on {exchange}")
                return self._create_success_response(f"Unsubscribed from {symbol} on {exchange}")
            else:
                return self._create_error_response(
                    "UNSUBSCRIBE_FAILED", f"Failed to unsubscribe from {symbol} on {exchange}"
                )

        except Exception as e:
            self.logger.error(f"Unsubscribe error: {e}")
            return self._create_error_response("UNSUBSCRIBE_ERROR", str(e))

    def get_market_status(self) -> dict[str, Any]:
        """Return the last `marketInfo` snapshot as Upstox sent it.

        Shape: {"segmentStatus": {...}, "casMarketStatus": {...},
        "preOpenSessionStatus": {...}} — each map keyed by segment, and each
        only present once Upstox has sent it at least once.
        """
        return dict(self.market_status)

    def get_cas_phase(self, segment: str) -> str | None:
        """Current Closing Auction Session phase for a segment (e.g. "NSE_EQ").

        One of CTS_CLOSE (~15:30, continuous trading ends), CAS_LM_START (~15:31,
        auction opens to limit + market orders), CAS_M_STOP (~15:36, limit only),
        CAS_STOP (15:38-15:40, randomised end of order entry), or None when no
        CAS update has been received for that segment. The times are the
        auction's from 7 December 2026 (SEBI circular
        HO/47/11/11(3)2025-MRD-POD2/I/23843/2026); matching follows to 15:45.
        """
        return self._phase_from_map("casMarketStatus", segment)

    def get_pre_open_phase(self, segment: str) -> str | None:
        """Current pre-open session phase for a segment, or None if unknown."""
        return self._phase_from_map("preOpenSessionStatus", segment)

    def _phase_from_map(self, map_name: str, segment: str) -> str | None:
        """Read StatusInfo.status out of one of the marketInfo status maps."""
        info = (self.market_status.get(map_name) or {}).get(segment)
        return info.get("status") if isinstance(info, dict) else None

    def disconnect(self) -> None:
        """Stop streaming and release every OS resource this adapter owns.

        The adapter stays REUSABLE: `ws_client` is kept and connect() will bring
        the feed and the ZMQ publisher back. Only cleanup() drops the client.

        This is the teardown path, not a half-measure. `.cleanup()` has no caller
        anywhere in the repository outside each broker's own destructor, and the
        destructor cannot run while the socket thread is alive because that
        thread reaches back to the adapter through the client's callbacks — so
        anything left for cleanup() to release would simply never be released.
        Everything that costs a descriptor is therefore released here.
        """
        try:
            self.running = False
            self.connected = False

            # Cancel any pending batch-subscribe timer so it doesn't fire
            # against a half-torn-down adapter, and bump the generation so one
            # that already slipped past its cancel point refuses to act.
            with self.lock:
                self._batch_generation += 1
                if self.batch_timer is not None:
                    self.batch_timer.cancel()
                    self.batch_timer = None

            if self.ws_client:
                try:
                    self.ws_client.disconnect()
                except Exception as e:
                    self.logger.warning(f"Error disconnecting WebSocket client: {e}")

            with self.lock:
                self.subscriptions.clear()
                self.subscription_queue.clear()
                self._last_ltpc.clear()
                self._day_carry.clear()  # SUDARSHAN (M11.3)

            self.cleanup_zmq()
            self.logger.info("Disconnected from Upstox WebSocket")

        except Exception as e:
            self.logger.error(f"Disconnect error: {e}")
        finally:
            self.running = False
            self.connected = False

    def cleanup(self) -> None:
        """Full teardown: stop streaming, then drop the client itself.

        A strict superset of disconnect(). The client reference is the only
        thing left for it to release, and a disconnected client holds no socket
        and no thread — which is what makes it safe that no caller invokes this.
        """
        try:
            self.disconnect()
        finally:
            self._release_ws_client()
            # Idempotent; only does anything if disconnect() failed before
            # reaching it.
            try:
                self.cleanup_zmq()
            except Exception as zmq_err:
                self.logger.error(f"Error cleaning up ZMQ during final cleanup attempt: {zmq_err}")
            self.logger.info("Upstox adapter cleaned up completely")

    # NOTE: no __del__ here on purpose. The base class already releases ZMQ from
    # its destructor, and an Upstox-specific one only added a garbage-collection-
    # time ws_client.disconnect() on an arbitrary thread — measured unreachable
    # in exactly the case it existed for (the socket thread holds a reference to
    # the adapter through the callbacks, so the adapter cannot be collected while
    # that thread lives). Teardown is deterministic: disconnect().

    # Private helper methods
    def _wire_callbacks(self) -> None:
        """Point the client's callbacks at this adapter."""
        if not self.ws_client:
            return
        self.ws_client.callbacks = {
            "on_connect": self._on_connect,
            "on_message": self._on_market_data,
            "on_error": self._on_error,
            "on_close": self._on_close,
        }

    def _release_ws_client(self) -> None:
        """Stop the current client, sever its callbacks and drop the reference.

        Severing matters as much as stopping: the callbacks are the edges that
        keep a replaced client able to write `connected = False` into an adapter
        that has since built a new one, and they are the reference cycle
        (adapter -> client -> bound method -> adapter) that keeps a dropped
        adapter alive until a gc pass.
        """
        client = self.ws_client
        if client is None:
            return
        self.ws_client = None
        try:
            client.disconnect()
        except Exception as e:
            self.logger.warning(f"Error stopping previous WebSocket client: {e}")
        finally:
            client.callbacks = dict.fromkeys(client.callbacks, None)

    def _ensure_zmq_publisher(self) -> None:
        """Re-create the ZMQ PUB socket if a previous disconnect() released it.

        disconnect() has to release it: nothing outside this package ever calls
        cleanup(), so leaving the release to cleanup()/__del__ would swap a
        dropped-tick bug for a ZMQ leak. Making the release reversible is the
        other half. Without this, a reconnected adapter returns success, opens a
        real socket, starts a real thread and holds one of the 2-or-5 Upstox
        per-user connection slots while every tick lands in a closed publisher
        and is logged away as "No ZMQ socket available for publishing".
        """
        if not getattr(self, "_zmq_cleaned_up", False):
            return

        # A pooled adapter publishes through the shared publisher, which
        # cleanup_zmq() deliberately leaves open — it only gave back the
        # instance count — so there is no socket to rebuild, just bookkeeping.
        if not getattr(self, "_uses_shared_zmq", False):
            self._initialize_shared_context()
            self.socket = self._create_socket()
            self.zmq_port = self._connect_to_zmq_bus()

        # Symmetric with the decrement cleanup_zmq() performed; without it the
        # count drifts down and a later cleanup could term() the shared context
        # out from under this socket.
        with self._context_lock:
            BaseBrokerWebSocketAdapter._instance_count += 1
        self._zmq_cleaned_up = False
        self.logger.info("ZMQ publisher re-established for adapter reuse")

    def _get_auth_token(self, auth_data: dict[str, Any] | None, user_id: str) -> str | None:
        """Get authentication token from auth_data or database"""
        if auth_data and "auth_token" in auth_data:
            return auth_data["auth_token"]
        return get_auth_token(user_id, bypass_cache=True)

    def _create_instrument_key(self, token_info: dict[str, Any]) -> str:
        """Create instrument key from token info"""
        token = token_info["token"]
        brexchange = token_info["brexchange"]
        if "|" in token:
            token = token.split("|")[-1]
        return f"{brexchange}|{token}"

    def _get_upstox_mode(self, mode: int, depth_level: int) -> str:
        """Convert internal mode to Upstox mode string.

        `depth_level` is the level subscribe() granted, not the one requested:
        only a granted 30 maps to `full_d30`. Ordinary depth stays on `full`,
        whose cap is 2000 keys against 50 for `full_d30`.
        """
        if mode == 3 and depth_level == self.D30_LEVELS and not self._d30_refused:
            return "full_d30"
        mode_map = {1: "ltpc", 2: "full", 3: "full"}
        return mode_map.get(mode, "ltpc")

    def _grant_depth_level(self, instrument_key: str, exchange: str, requested: int) -> int:
        """Depth level this connection can serve for the key (caller holds lock)."""
        if requested <= self.DEFAULT_LEVELS or exchange not in self.D30_EXCHANGES:
            return self.DEFAULT_LEVELS
        if self._d30_refused:
            return self.DEFAULT_LEVELS
        held = {
            sub["instrument_key"]
            for sub in self.subscriptions.values()
            if self._get_upstox_mode(sub["mode"], sub.get("depth_level", 0)) == "full_d30"
        }
        if instrument_key in held or len(held) < UpstoxWebSocketClient.MODE_KEY_LIMITS["full_d30"]:
            return self.D30_LEVELS
        return self.DEFAULT_LEVELS

    def _create_topic(self, exchange: str, symbol: str, mode: int) -> str:
        """Create ZMQ topic for publishing"""
        mode_map = {1: "LTP", 2: "QUOTE", 3: "DEPTH"}
        mode_str = mode_map.get(mode, "QUOTE")
        return f"{exchange}_{symbol}_{mode_str}"

    # WebSocket event handlers (called synchronously by upstox_client)
    def _on_connect(self):
        """Callback when WebSocket connection is opened.

        Handles both the initial cold start (subscriptions queued before the
        handshake completed) and reconnects (subscriptions need re-issuing).
        Sends one bulk message per Upstox mode regardless of how many
        symbols are involved.
        """
        self.logger.info("Upstox WebSocket connection opened")
        self.connected = True

        # Drain the pending queue (subscribes that arrived before handshake)
        # and merge with the persistent record; on reconnect, queue is empty
        # but self.subscriptions still has every active subscription.
        with self.lock:
            self._batch_generation += 1
            if self.batch_timer is not None:
                self.batch_timer.cancel()
                self.batch_timer = None
            self.subscription_queue.clear()
            all_subs = list(self.subscriptions.values())
            self._day_carry.forget_book()  # SUDARSHAN (M5.22): of the socket before this one

        if not all_subs or not self.ws_client:
            return

        # SUDARSHAN (M18.2): each key once, in the mode its records need.
        with self.lock:
            keys_by_mode = self._keys_by_needed_mode(sub["instrument_key"] for sub in all_subs)

        for mode_str, instrument_keys in keys_by_mode.items():
            try:
                self.logger.info(
                    f"Replaying {len(instrument_keys)} subscription(s) in {mode_str} mode "
                    f"after WS handshake"
                )
                self._note_d30_sent(mode_str)
                self.ws_client.subscribe(instrument_keys, mode_str)
                self._settle_d30(instrument_keys, mode_str)  # SUDARSHAN (M18.2)
            except Exception as e:
                self.logger.error(f"Replay subscribe failed for mode {mode_str}: {e}")

    def _on_error(self, error: str):
        """Handle WebSocket errors"""
        self.logger.error(f"WebSocket error: {error}")
        self.connected = False

    def _on_close(self):
        """Handle WebSocket closure"""
        self.logger.info("WebSocket connection closed")
        self.connected = False
        self._d30_pending = self._d30_pending and self._wants_d30()  # SUDARSHAN (M18.2)
        # disconnect() clears `running` first, so our own close is not a refusal.
        # SUDARSHAN (M18.2): two in a row; one can be the network, in the second before the first tick.
        lost = self.running and self._d30_pending and not self._d30_confirmed
        self._d30_lost += lost
        if lost and self._d30_lost >= 2:
            self._d30_refused = True
            self.logger.warning(
                "Upstox closed the connection before sending any 30-level depth; using "
                "5-level depth from now on. 30 levels need an Upstox Plus account."
            )
        self._d30_pending = False

    def _note_d30_sent(self, mode_str: str) -> None:
        """Record that `full_d30` was asked for, so a close can be read as a refusal."""
        if mode_str == "full_d30":
            self._d30_pending = True

    def _on_market_data(self, data: dict[str, Any]):
        """Handle market data messages"""
        try:
            if data.get("type") == "market_info":
                self._handle_market_info(data)
                return

            feeds = data.get("feeds", {})
            if not feeds:
                self.logger.debug(f"No feeds in market data: {list(data.keys())}")
                return

            self.logger.debug(f"Processing {len(feeds)} feed(s): {list(feeds.keys())}")

            # SUDARSHAN: currentTs is an int64, which json_format renders as a string.
            # Every payload carries it as one integer epoch-ms tick time (M11.3).
            current_ts = sudarshan_payload.tick_timestamp(data.get("currentTs"))

            for feed_key, feed_data in feeds.items():
                if feed_data.get("requestMode") == "full_d30":
                    self._d30_confirmed = True
                self._process_feed(feed_key, feed_data, current_ts)

        except Exception as e:
            self.logger.error(f"Market data handler error: {e}")

    def _handle_market_info(self, data: dict[str, Any]):
        """Handle market info messages.

        `marketInfo` carries three maps keyed by segment ("NSE_EQ", "NSE_FO", ...):
        `segmentStatus` (the MarketStatus enum), plus `casMarketStatus` and
        `preOpenSessionStatus` (StatusInfo: status + updatedTime), both added by
        Upstox on 2026-09-04. Upstox sends only the map that changed, so a CAS
        phase transition arrives with `casMarketStatus` alone — merge per map
        instead of replacing wholesale, otherwise the segmentStatus already
        learned is dropped the first time a CAS update lands.
        """
        market_info = data.get("marketInfo")
        if not market_info:
            return

        previous = {
            key: dict(self.market_status.get(key) or {})
            for key in ("casMarketStatus", "preOpenSessionStatus")
        }

        for key, incoming in market_info.items():
            existing = self.market_status.get(key)
            if isinstance(incoming, dict) and isinstance(existing, dict):
                merged = dict(existing)
                merged.update(incoming)
                self.market_status[key] = merged
            else:
                self.market_status[key] = incoming

        if "segmentStatus" in market_info:
            self.logger.debug(f"Market status update: {self.market_status['segmentStatus']}")

        # The CAS phases (CTS_CLOSE -> CAS_LM_START -> CAS_M_STOP -> CAS_STOP) are
        # NOT part of the MarketStatus enum — they only ever arrive through these
        # StatusInfo maps, which is why the maps exist. Log a genuine transition at
        # INFO (a handful per session, and repeats of an unchanged phase stay
        # silent) so the current auction phase is visible without a debug build.
        for key in ("casMarketStatus", "preOpenSessionStatus"):
            for segment, info in (market_info.get(key) or {}).items():
                if not isinstance(info, dict):
                    continue
                status = info.get("status")
                if status and status != (previous[key].get(segment) or {}).get("status"):
                    self.logger.info(f"{key} {segment}: {status}")

    def _process_feed(self, feed_key: str, feed_data: dict[str, Any], current_ts: int):
        """Process individual feed data"""
        try:
            matching_subscriptions = []
            with self.lock:
                for correlation_id, sub_info in self.subscriptions.items():
                    if sub_info.get("instrument_key") == feed_key:
                        matching_subscriptions.append((correlation_id, sub_info))
                    elif "|" in feed_key:
                        token = feed_key.split("|")[-1]
                        if sub_info.get("token") == token or sub_info.get("token") == feed_key:
                            matching_subscriptions.append((correlation_id, sub_info))

            if not matching_subscriptions:
                self.logger.warning(f"No subscription found for feed key: {feed_key}")
                return

            for correlation_id, sub_info in matching_subscriptions:
                symbol = sub_info["symbol"]
                exchange = sub_info["exchange"]
                mode = sub_info["mode"]

                topic = self._create_topic(exchange, symbol, mode)
                market_data = self._extract_market_data(feed_data, sub_info, current_ts)

                if market_data:
                    self.logger.debug(f"Publishing {symbol}.{exchange} mode={mode} topic={topic} ltp={market_data.get('ltp', 'N/A')}")
                    if mode == 3 and "buy" in market_data:  # SUDARSHAN: no empty book (M11.3)
                        depth_data = market_data.copy()
                        depth_levels = {
                            "buy": depth_data.pop("buy", []),
                            "sell": depth_data.pop("sell", []),
                            "timestamp": depth_data.get("timestamp", current_ts),
                        }
                        depth_data["depth"] = depth_levels
                        self.publish_market_data(topic, depth_data)
                    else:
                        self.publish_market_data(topic, market_data)

        except Exception as e:
            self.logger.error(f"Error processing feed for {feed_key}: {e}")

    def _extract_market_data(
        self, feed_data: dict[str, Any], sub_info: dict[str, Any], current_ts: int
    ) -> dict[str, Any]:
        """Extract market data based on subscription mode.

        Wraps the per-mode extractors with a per-instrument LTPC cache: if
        the current tick is incremental and didn't include `ltpc`, we
        backfill from the last-seen value so `ltp` is always present
        downstream. Bug observed in production: mode-3 (depth) packets that
        only update `marketLevel` were producing `Missing LTP value`
        validation failures because ltpc.get("ltp", 0) was emitting 0
        (and in some paths returning an empty dict that dropped the key
        entirely).
        """
        mode = sub_info["mode"]
        symbol = sub_info["symbol"]
        exchange = sub_info["exchange"]
        token = sub_info["token"]
        instrument_key = sub_info.get("instrument_key", token)

        base_data = {"symbol": symbol, "exchange": exchange, "token": token}

        # Cache any LTPC that arrived on this tick, regardless of mode.
        ltpc_in_tick = self._extract_tick_ltpc(feed_data)
        if ltpc_in_tick:
            with self.lock:
                self._last_ltpc[instrument_key] = ltpc_in_tick

        # SUDARSHAN (M11.3): every mode reads one LTPC, this tick's or else the last
        # one seen without its quantity and iep (see sudarshan_payload.carried_ltpc),
        # and the day's candle and volume, the book and the other figures as last known.
        ltpc = ltpc_in_tick or sudarshan_payload.carried_ltpc(self._last_ltpc.get(instrument_key))
        with self.lock:
            if "fullFeed" not in feed_data:  # SUDARSHAN (M5.22): last prices alone, no book
                self._day_carry.forget_book(instrument_key)
            day = self._day_carry.day(
                instrument_key,
                sudarshan_payload.full_feed(feed_data),
                sudarshan_payload.frame_levels(feed_data),
            )
        if mode in (2, 3) and "fullFeed" not in feed_data:
            # An ltpc frame reached a Quote or Depth subscriber: publish what the
            # LTPC knows, with no book, and leave the rest to the last tick.
            if not ltpc:
                return {}
            fields = sudarshan_payload.ltpc_only_fields(ltpc)
            return {**base_data, **fields, "timestamp": current_ts}

        # Per-mode extraction.
        if mode == 1:
            result = self._extract_ltp_data(feed_data, base_data, ltpc, current_ts)
        elif mode == 2:
            result = self._extract_quote_data(feed_data, base_data, current_ts, ltpc, day)
        elif mode == 3:
            depth_data = self._extract_depth_data(feed_data, current_ts, ltpc, day)
            depth_data.update(base_data)
            result = depth_data
        else:
            return {}

        return result

    def _extract_tick_ltpc(self, feed_data: dict[str, Any]) -> dict[str, Any]:
        """Pull LTPC from a Feed protobuf-as-dict regardless of which oneof
        branch it was sent under (`Feed.ltpc` for mode=ltpc, or
        `Feed.fullFeed.{marketFF|indexFF}.ltpc` for mode=full).
        """
        if "ltpc" in feed_data and isinstance(feed_data["ltpc"], dict):
            return feed_data["ltpc"]
        full_feed = feed_data.get("fullFeed") or {}
        ff = full_feed.get("marketFF") or full_feed.get("indexFF") or {}
        ltpc = ff.get("ltpc") or {}
        return ltpc if isinstance(ltpc, dict) else {}

    @staticmethod
    def _read_optional_double(value: Any) -> float | None:
        """Read a possibly-absent double out of a protobuf-as-dict.

        Returns None when the field was not on the wire, so callers can omit the
        key rather than publish a misleading 0.0.

        `LTPC.iep` is a `google.protobuf.DoubleValue` **wrapper**, i.e. it has
        explicit presence. `MessageToDict` walks `ListFields()`, which yields a
        message field only when `HasField()` is true, and flattens a wrapper to
        its bare `.value` — so key-presence here is exactly `HasField('iep')`
        and `value` is exactly `.value` (an explicit 0.0 IS emitted, which is the
        point of the wrapper). The dict form {"value": <double>} is accepted too
        so a differently-configured json_format cannot silently drop the field.
        """
        if value is None:
            return None
        if isinstance(value, dict):
            value = value.get("value")
            if value is None:
                return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _extract_cas_fields(self, ff: dict[str, Any]) -> dict[str, Any]:
        """Extract the Closing Auction Session / pre-open extras from a
        MarketFullFeed-as-dict (added by Upstox on 2026-09-04).

        Every one of these is additive and only populated while a pre-open or
        closing auction is actually running. Outside an auction window Upstox
        leaves them at their proto3 defaults and `MessageToDict` (default
        options) omits defaulted scalars entirely, so this returns an empty dict
        and the published payload is exactly what subscribers already receive.

        Absent fields are deliberately NOT defaulted to 0/0.0/False: during an
        auction a real zero is meaningful, so a synthetic one would be
        indistinguishable from "no auction running".
        """
        cas: dict[str, Any] = {}

        # iep arrives either on the full feed (MarketFullFeed.iep, a plain
        # double) or on the nested LTPC (a presence-tracked DoubleValue wrapper).
        iep = self._read_optional_double(ff.get("iep"))
        if iep is None:
            iep = self._read_optional_double((ff.get("ltpc") or {}).get("iep"))
        if iep is not None and math.isfinite(iep):  # SUDARSHAN: no NaN (M11.3)
            cas["indicative_equilibrium_price"] = iep

        if "rp" in ff and math.isfinite(float(ff["rp"])):  # SUDARSHAN: no NaN (M11.3)
            cas["reference_price"] = float(ff["rp"])
        if "ieq" in ff:
            cas["indicative_equilibrium_quantity"] = int(ff["ieq"])
        # iiqTotal is a SIGNED net imbalance — negative means more sell than buy
        # quantity is left unmatched at the IEP. json_format renders int64 as a
        # string, and int() on "-4200" keeps the sign: never abs() or cast this
        # unsigned, the direction of the imbalance is the whole signal.
        if "iiqTotal" in ff:
            cas["indicative_imbalance_quantity_total"] = int(ff["iiqTotal"])
        if "iiqM" in ff:
            cas["indicative_imbalance_quantity_market"] = int(ff["iiqM"])
        if "casEligible" in ff:
            cas["cas_eligible"] = bool(ff["casEligible"])

        return cas

    def _extract_ltp_data(
        self,
        feed_data: dict[str, Any],
        base_data: dict[str, Any],
        ltpc: dict[str, Any] | None = None,
        current_ts: int | None = None,
    ) -> dict[str, Any]:
        """Extract LTP data from feed.

        SUDARSHAN (M11.3): reads the LTPC wherever the frame carries it, so an LTP
        subscriber on a key Upstox streams in `full` (because a Quote or Depth
        subscription shares it) gets the whole LTPC, not just a spliced ltp. Adds
        `prev_close` and `last_trade_time` when Upstox sent them, so an index can
        show its change without a REST call, and the integer tick `timestamp`.
        """
        market_data = base_data.copy()
        tick_ltpc = self._extract_tick_ltpc(feed_data)
        if ltpc is None:
            ltpc = tick_ltpc

        if ltpc:
            market_data.update(sudarshan_payload.ltp_fields(ltpc))

        # LTPC carries the wrapper-typed iep; the other CAS fields exist only on
        # the full feed, so ltpc mode can gain this one and nothing else. Read from
        # this tick's own LTPC only: a carried-forward one never reports an auction.
        iep = self._read_optional_double(tick_ltpc.get("iep"))
        if iep is not None and math.isfinite(iep):  # SUDARSHAN: no NaN (M11.3)
            market_data["indicative_equilibrium_price"] = iep

        if current_ts is not None:
            market_data["timestamp"] = current_ts

        return market_data

    def _extract_quote_data(
        self,
        feed_data: dict[str, Any],
        base_data: dict[str, Any],
        current_ts: int,
        ltpc: dict[str, Any] | None = None,
        day: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Extract QUOTE data from feed."""
        if "fullFeed" not in feed_data:
            return {}

        full_feed = feed_data["fullFeed"]
        ff = full_feed.get("marketFF") or full_feed.get("indexFF", {})
        if ltpc is None:
            ltpc = ff.get("ltpc", {})

        market_data = base_data.copy()
        # SUDARSHAN (M11.3): the field set lives in sudarshan_payload, which Depth
        # shares, so a Quote subscriber covered by a Depth subscription receives
        # the same volume, OHLC and OI. `timestamp` is the frame's tick time; it
        # used to be the 1d candle's `ts`, the start of the trading day, which
        # made every tick look hours old.
        market_data.update(sudarshan_payload.quote_fields(ff, ltpc, day or {}))
        market_data["timestamp"] = current_ts

        # Additive CAS/pre-open extras — an empty merge outside an auction window.
        market_data.update(self._extract_cas_fields(ff))

        return market_data

    def _extract_depth_data(
        self,
        feed_data: dict[str, Any],
        current_ts: int,
        ltpc: dict[str, Any] | None = None,
        day: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Extract depth data from feed.

        SUDARSHAN (M11.3): Depth is a superset of Quote. The proxy pool asks Upstox
        only for the highest mode a symbol is held in, and a Quote subscriber
        covered by a Depth subscription receives this payload. Without the Quote
        fields beside the levels its volume, OHLC and OI froze. The existing shape
        (`ltp`, `depth.buy/sell`, `timestamp`) is unchanged.
        """
        if "fullFeed" not in feed_data:
            return {"buy": [], "sell": [], "timestamp": current_ts, "ltp": 0}

        full_feed = feed_data["fullFeed"]
        market_ff = full_feed.get("marketFF") or full_feed.get("indexFF", {})
        if ltpc is None:
            ltpc = market_ff.get("ltpc", {})
        # The last book Upstox sent: a frame that only reports a trade carries none.
        book = (day or {}).get("book") or sudarshan_payload.book_levels(market_ff)

        depth_data = {
            "buy": list(book["buy"]),
            "sell": list(book["sell"]),
            "timestamp": current_ts,
            "ltp": float(ltpc.get("ltp", 0)),
        }
        # SUDARSHAN (M11.3): every Quote field beside the levels (see docstring).
        depth_data.update(sudarshan_payload.quote_fields(market_ff, ltpc, day or {}))

        # Additive CAS/pre-open extras — an empty merge outside an auction window.
        # They sit beside `depth` in the published payload, not inside it, since
        # they describe the auction rather than a price level.
        depth_data.update(self._extract_cas_fields(market_ff))

        return depth_data
