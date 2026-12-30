"""Subscription claims per client on the local API (M18.1), mixed into FeedService.

PUT /claims/<client> {"keys": {KEY: MODE}} replaces that client's whole set in one step and
renews it; DELETE /claims/<client> drops it; GET /claims lists every client. The effective set
is computed in subscriptions.py; this sends Upstox only what changed, on the live socket, under
the same lock as /subscribe and the resubscribe after a connect, and commits the change under
that lock too: ``unsub`` for keys nobody holds any more, ``change_mode`` (and a fresh snapshot
entry) for keys whose effective mode changed, lowered ones first, and ``sub`` for keys new to
the socket. Without a live socket the change applies at the next connect, which sends the whole
effective set.
"""

from __future__ import annotations

import logging

from websockets.exceptions import ConnectionClosed

from .subscriptions import Change, validate_claims
from .window import iso

log = logging.getLogger("sudarshan.feed")


class ClaimsMixin:
    async def put_claims(self, client, keys) -> dict:
        client, keys = validate_claims(client, keys)
        async with self._send_lock:
            change = self.subs.put_claims(client, keys, self.clock())  # CapError: no change
            live = await self._apply_change(change)
        self._claims_changed()  # M10.2: MCX or currency may be followed from now, or no more
        log.info("claims of %s: %d keys (%s; live: %s)", client, len(keys), _said(change), live)
        return {"ok": True, "claimed": len(keys), "subscribed": self.subs.counts(),
                "applied_live": live}  # fmt: skip

    async def drop_claims(self, client) -> dict:
        client, _ = validate_claims(client, {})
        async with self._send_lock:
            change = self.subs.drop_claims(client)
            live = await self._apply_change(change)
        self._claims_changed()
        log.info("claims of %s dropped (%s; live: %s)", client, _said(change), live)
        return {"ok": True, "subscribed": self.subs.counts(), "applied_live": live}

    def claims_view(self) -> dict:
        clients = {}
        for client, claim in sorted(self.subs.claims.items()):
            modes: dict[str, int] = {}
            for mode in claim["keys"].values():
                modes[mode] = modes.get(mode, 0) + 1
            clients[client] = {"renewed_at": iso(claim["renewed_at"]), "keys": len(claim["keys"]),
                               "by_mode": modes}  # fmt: skip
        return {"clients": clients, "subscribed": self.subs.counts()}

    def _carried(self, change: Change) -> tuple[Change, bool]:
        """(the part of a change the open socket takes now, whether that is all of it); the service
        narrows it while its socket carries MCX and currency alone (M10.2)."""
        return change, True

    def _claims_changed(self) -> None:
        """Told after every change of the claims (M10.2: the service looks for MCX and currency)."""

    async def _apply_change(self, change: Change) -> bool:
        """Tell the live socket what changed (caller holds _send_lock); False: at next connect."""
        for key in change.moved:
            self.store.reset(key)  # do not carry the old mode's fields into the new one
        # E71: what a key sent before it left the socket says nothing of it now
        self._seen.difference_update(change.new)
        ws = self._ws
        if ws is None or not self._live:
            return False
        change, whole = self._carried(change)  # M10.2: after NSE's window, MCX and currency only
        try:
            for method, keys, mode in change.batches():
                await self._send(ws, method, keys, mode)
        except ConnectionClosed:
            return False
        return whole


def _said(change: Change) -> str:
    return f"{len(change.new)} new, {len(change.moved)} re-moded, {len(change.gone)} gone"
