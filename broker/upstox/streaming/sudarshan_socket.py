"""सुदर्शन / SUDARSHAN: the Upstox market-data socket as SUDARSHAN tracks it (M18.2).

One Upstox key per symbol, in the mode its subscribers need. Upstox streams each
instrument key in one mode per connection, while OpenAlgo subscribes a symbol in
up to three modes (LTP, Quote, Depth), each with its own record in the adapter.
LTP needs `ltpc`; Quote and Depth need `full`, and Depth at 30 levels `full_d30`
(NSE and NFO, at most 50 keys a connection). The key must be streamed in the
highest mode any record needs, switched down when the last record needing more
goes, and released only with its last record.

ClientSocketMixin gives UpstoxWebSocketClient the per-key mode it streams and
Upstox's `change_mode`. AdapterSocketMixin gives UpstoxWebSocketAdapter the mode
each key needs, declares to the connection pool that every mode it was given
must be handed back (see ConnectionPool.unsubscribe), and says whether its feed
has stopped for good (feed_alive).
"""

from __future__ import annotations

import json
from collections.abc import Iterable

import websocket

# How much each Upstox mode carries; a key streamed in a higher mode serves a lower one.
MODE_RANK = {"ltpc": 1, "option_greeks": 1, "full": 2, "full_d30": 3}


class ClientSocketMixin:
    """For UpstoxWebSocketClient: the mode each key is streamed in, and change_mode.

    `_keys_by_mode` is read and changed from three threads (the proxy's loop
    switching keys down, the batch timer subscribing, the socket thread on a
    handshake), so every use of it holds `_modes_lock`, an in-memory critical
    section with no network call inside. A mode left with no key is dropped from
    it, so the combined cap, which applies only while two modes are in use, does
    not count it.
    """

    def _move_keys(self, instrument_keys: list[str], mode: str) -> None:
        """Record that these keys now stream in `mode`, and in no other.

        A sub in another mode, or a change_mode, moves a key, so the per-mode
        sets follow it: the subscription caps count each key once, and
        mode_of() can tell the adapter what Upstox is sending for it.
        """
        with self._modes_lock:
            self._drop_from_modes(instrument_keys)
            self._keys_by_mode.setdefault(mode, set()).update(instrument_keys)

    def _forget_keys(self, instrument_keys: list[str]) -> None:
        """These keys stream in no mode any more."""
        with self._modes_lock:
            self._drop_from_modes(instrument_keys)

    def _reset_modes(self) -> None:
        """No key streams: the socket closed, or a new one opened."""
        with self._modes_lock:
            self._keys_by_mode.clear()

    def _drop_from_modes(self, instrument_keys: list[str]) -> None:
        """Caller holds _modes_lock."""
        for held in self._keys_by_mode.values():
            held.difference_update(instrument_keys)
        for empty in [other for other, held in self._keys_by_mode.items() if not held]:
            del self._keys_by_mode[empty]

    def socket_open(self) -> bool:
        """Whether this connection's socket to Upstox is open now.

        Read from the socket itself (websocket-client's WebSocketApp.sock), not
        from `_connected`: an error can clear that while the socket stays open and
        Upstox keeps streaming every key.
        """
        sock = getattr(self.ws, "sock", None)
        return bool(sock is not None and getattr(sock, "connected", False))

    def mode_of(self, instrument_key: str) -> str | None:
        """The Upstox mode this connection streams the key in, or None."""
        with self._modes_lock:
            for mode, held in self._keys_by_mode.items():
                if instrument_key in held:
                    return mode
        return None

    def change_mode(self, instrument_keys: list[str], mode: str) -> bool:
        """Switch keys this connection already streams to `mode`.

        Upstox's `change_mode`, which it documents for exactly this: it
        "switches the mode for already subscribed instrument keys", with
        full -> ltpc as its example. Only ever sent for keys Upstox holds.
        """
        if not self._connected or not self.ws:
            return False
        try:
            message = self._create_subscription_message(instrument_keys, mode, "change_mode")
            self.ws.send(json.dumps(message).encode("utf-8"), opcode=websocket.ABNF.OPCODE_BINARY)
        except Exception as e:
            self.logger.error(f"Change mode error: {e}")
            return False
        self._move_keys(instrument_keys, mode)
        return True


class AdapterSocketMixin:
    """For UpstoxWebSocketAdapter: each key streamed in the mode its records need."""

    # Read by ConnectionPool.unsubscribe. The pool hands every mode it subscribed
    # here back to unsubscribe(), a lower one too while a higher one stays, and on
    # a downgrade subscribes the lower mode before it releases the higher one.
    # Without that, a record the pool had forgotten kept the key streaming at
    # Upstox after its last subscriber left, and a downgrade dropped the key and
    # sent it again.
    RELEASE_EVERY_MODE = True

    # Read by ConnectionPool.subscribe: Depth of a symbol that has it already, asked for at
    # other levels (5 or 30), is passed on here, because the levels are the key's Upstox mode.
    CHANGES_DEPTH = True

    # Connections that closed after 30 levels were asked for and before any came. The second in a
    # row reads as Upstox refusing them (upstox_adapter._on_close).
    _d30_lost = 0

    def _needed_modes(self) -> dict[str, str]:
        """{instrument key: the Upstox mode its records need}. Caller holds self.lock."""
        needed: dict[str, str] = {}
        for sub in self.subscriptions.values():
            key = sub.get("instrument_key")
            mode = self._get_upstox_mode(sub["mode"], sub.get("depth_level", 0))
            if MODE_RANK.get(mode, 2) > MODE_RANK.get(needed.get(key), 0):
                needed[key] = mode
        return needed

    def _keys_by_needed_mode(self, keys: Iterable[str]) -> dict[str, list[str]]:
        """{Upstox mode: [keys]}, each key once, in the mode its records need now.

        Caller holds self.lock. A lower mode subscribed beside a higher one
        therefore never switches the key down under the higher one, and a key
        whose records all went before its subscribe was sent is not sent at all.
        """
        needed = self._needed_modes()
        grouped: dict[str, list[str]] = {}
        for key in dict.fromkeys(keys):
            if key in needed:
                grouped.setdefault(needed[key], []).append(key)
        return grouped

    def _change_depth(self, correlation_id: str, exchange: str, requested: int) -> int | None:
        """Hold a symbol's Depth record at `requested` levels: the levels granted, or None
        when the symbol has no Depth record yet.

        More levels go out with the next batch, as a new subscribe does; fewer switch the key
        down at once, to what its other records still need, which frees its place among the 50.
        """
        with self.lock:
            record = self.subscriptions.get(correlation_id)
            if record is None:
                return None
            key, held = record["instrument_key"], record["depth_level"]
            granted = self._grant_depth_level(key, exchange, requested)
            record["depth_level"] = granted
            if granted > held:
                self.subscription_queue.append(record)
        if granted > held:
            self._start_batch_timer()
        elif granted < held:
            self._narrow_key(key)
        return granted

    def _settle_d30(self, keys: list[str], mode: str) -> None:
        """After a send: what became of keys sent at 30 levels while the send was on its way.

        The modes are read under the lock and sent outside it. A sheet that went back to five, or
        closed, in between found the key still at five, or not held at all, and switched nothing;
        the send then left the key at 30 levels with nobody asking for them.
        """
        for key in keys if mode == "full_d30" else ():
            with self.lock:
                wanted = key in self._needed_modes()
            if wanted:
                self._narrow_key(key)
            else:
                self.ws_client.unsubscribe([key])

    def _wants_d30(self) -> bool:
        """Whether any record still needs 30 levels: a close after the last one went is not
        Upstox refusing them."""
        with self.lock:
            return "full_d30" in self._needed_modes().values()

    @property
    def feed_alive(self) -> bool:
        """False once this adapter's Upstox feed has stopped for good.

        That is when the client has given up reconnecting (its socket thread has
        ended), or Upstox refuses the stored login, as it does from 03:30 until
        the next login. The proxy then rebuilds the adapter with the current
        login instead of reusing it (see _PooledAdapterWrapper.connected); a
        reused one would accept subscriptions and never send a tick. A socket
        that is merely reconnecting is alive.
        """
        client = self.ws_client
        if client is None or not getattr(client, "running", False):
            return False
        thread = getattr(client, "_ws_thread", None)
        if thread is None or not thread.is_alive():
            return False
        return not getattr(client, "_authorize_refusals", 0)

    def _socket_closed(self) -> bool:
        """True when the Upstox socket is closed now, so Upstox holds no key of ours."""
        socket_open = getattr(self.ws_client, "socket_open", None)
        return socket_open is not None and not socket_open()

    def _forget_key(self, instrument_key: str) -> None:
        """A key released while the socket was closed: no mode streams it.

        Never raises: the record is already gone, and a failure reported now would
        have the pool restore a mode this adapter no longer holds.
        """
        forget = getattr(self.ws_client, "_forget_keys", None)
        if forget is None:
            return
        try:
            forget([instrument_key])
        except Exception:
            self.logger.exception(f"Could not forget {instrument_key} on the closed socket")

    def _narrow_key(self, instrument_key: str) -> None:
        """A record of this key has gone: switch it down if Upstox sends more than the rest need.

        Nothing is sent for a key Upstox does not hold yet (its subscribe is
        still queued) or while the socket is down: the batch and the replay
        after a reconnect already send each key in the mode its records need.
        """
        with self.lock:
            needed = self._needed_modes().get(instrument_key)
        client = self.ws_client
        mode_of = getattr(client, "mode_of", None)
        current = mode_of(instrument_key) if mode_of else None
        if needed is None or current is None:
            return
        if MODE_RANK.get(current, 2) > MODE_RANK.get(needed, 2):
            if client.change_mode([instrument_key], needed):
                self.logger.info(
                    f"Switched {instrument_key} from {current} to {needed}: "
                    f"no subscriber needs {current} any more"
                )
