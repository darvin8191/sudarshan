"""Whether Live Cancel all takes every order the order book shows working:
``SUDARSHAN_CANCEL_ALL_EVERY_OPEN`` (M6.9, v0.25.0).

Upstox's Cancel all (``broker/upstox/api/order_api.cancel_all_orders_api``) sends a cancel only for
an order whose raw status is "open" or "trigger pending". The order book shows 11 more of Upstox's
statuses as open (``broker/upstox/mapping/order_data._OPEN_STATUSES``): an after-market order, one
being placed or validated, one whose change or cancel is on its way or was refused. Those stay
working after Cancel all. Since v0.25.0 its answer names them (``skipped_orders``), and the Orders
page says how many were left and marks only the orders a cancel was sent for.

- ``off`` (the default): Cancel all sends exactly the cancels it sent before, byte for byte.
- ``on``: it sends a cancel, one per order as before, for every order the order book shows as
  open, by the mapping's own statuses (one list, never a copy). Each cancel Upstox refuses is
  named in the answer with Upstox's own words, without its error code (``refusals``).
  Since v0.26.0 an order listed twice gets one cancel, one that any row shows ended gets none,
  and the cancels share 30 seconds (order_api ``CANCEL_ALL_FOR_S``): each waits a few seconds for
  its answer, never 120, and the orders it had no time for are named as still open (``note``).

Sending is behind the switch because it sends cancels that were not sent before
(.claude/rules/sudarshan.md, "Feature flags"). It is read on every call; any other value reads as
``off``, with one warning in the log. It lives in OpenAlgo's ``.env``
(``SUDARSHAN_CANCEL_ALL_EVERY_OPEN='on'``), which no release writes yet: "not written" is off. It
is turned on, once the owner chooses to, by a release that lists it on in
``sudarshan/ops/deploy/openalgo-env.conf`` (the deploy writes it before OpenAlgo starts), as
every setting of that file reaches the server.
"""

from __future__ import annotations

import os

from utils.logging import get_logger

logger = get_logger(__name__)

ENV = "SUDARSHAN_CANCEL_ALL_EVERY_OPEN"
OFF, ON = "off", "on"

_warned_about: str | None = None


def every_open() -> bool:
    """Whether Live Cancel all sends a cancel for every order the order book shows as open."""
    global _warned_about
    raw = os.environ.get(ENV)
    if raw is None:
        return False
    value = raw.strip().strip("'\"").lower()
    if value == ON:
        return True
    if value and value != OFF and raw != _warned_about:
        _warned_about = raw
        logger.warning(f"{ENV} has a value it does not know; it stays off")
    return False
