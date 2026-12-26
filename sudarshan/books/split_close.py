"""A close that goes as several orders, refused whole (M6.9, v0.29.0).

A close above the freeze quantity is a split order (``services/split_order_service.py``). OpenAlgo
answers a split "success" whatever became of its parts, and a part's own answer carries its words
only. So a close Upstox refused in every part (no funds, a market that is closed) could not be told
from one whose answer was lost: every exit of the position was held back for two and a half minutes,
an approval read "not confirmed: it may have gone through", and a stop that was hit was dropped as
done while the position stood.

Where a surface of ours sends such a close (``sent``), each refused part is counted, by the rule a
single order is judged by (``surface_exits.refused``: a 4xx, with no answer lost). When every part was
refused nothing reached Upstox, and the split is answered, and told, as the refusal it is. With one
part placed, or one whose answer is not known, it stays as OpenAlgo gives it.

A part that is neither placed nor refused may have reached Upstox, and may fill after the others. How
many there are is said in the answer (``surface_exits.PARTS_UNKNOWN``): the next close of the position is
held back for them, where it was let through as soon as the parts that were named had ended.

For every other caller of the service nothing is counted, and its answer and its event are the same to
the byte.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from events import OrderFailedEvent
from sudarshan.books.surface_exits import PARTS_UNKNOWN, Answer, refused
from utils.event_bus import bus

#: How many parts of the split being sent were refused; None where nobody asked.
_refused_parts: ContextVar[list[int] | None] = ContextVar("sudarshan_refused_parts", default=None)


@contextmanager
def asked() -> Iterator[list[int]]:
    """The split order sent inside is a close of the app's own; yields its refused parts."""
    counted: list[int] = []
    token = _refused_parts.set(counted)
    try:
        yield counted
    finally:
        _refused_parts.reset(token)


def sent(send: Callable[[], Answer]) -> Answer:
    """Send a close of the app's own as a split order, by ``send``; its answer, which says how many of
    its parts may have gone unanswered."""
    with asked() as counted:
        ok, response, status = send()
    if not ok or not isinstance(response, dict):
        return ok, response, status
    unnamed = sum(
        not (part.get("status") == "success" and part.get("orderid"))
        for part in response.get("results") or []
    )
    unknown = {PARTS_UNKNOWN: unnamed - len(counted)} if unnamed > len(counted) else {}
    return ok, {**response, **unknown}, status


def part_not_placed(status: int, lost: object = ()) -> None:
    """One part was not placed: counted when that is a refusal. ``lost``: what
    ``watch_for_unanswered_writes`` collected for it, an order sent whose answer never came."""
    counted = _refused_parts.get()
    if counted is not None and not lost and refused((False, {}, status)):
        counted.append(status)


def _reason(parts: list[dict[str, Any]]) -> str:
    """Why it was refused, in Upstox's words without its error codes: as they came when every part
    gives the same, else each as a sentence."""
    from broker.upstox.api.order_api import _refusal_words

    reasons = list(dict.fromkeys(filter(None, map(_refusal_words, parts))))
    if not reasons:
        return "The order was refused, and no reason was given."
    if len(reasons) == 1:
        return reasons[0]
    return " ".join(each if each[-1] in ".!?" else f"{each}." for each in reasons)


def refused_whole(
    parts: list[dict[str, Any]], mode: str, request: dict[str, Any], original: dict[str, Any]
) -> Answer | None:
    """The refusal a split is answered with when every one of its ``parts`` was refused; None for any
    other, and for a caller that did not ask.

    It is published as a refused order, not as a completed split. A stop that is refused is tried again
    every few seconds, and a completed split alerts the trader on Telegram each time.
    """
    counted = _refused_parts.get()
    if not counted or len(counted) != len(parts):
        return None
    said = _reason(parts)
    body: dict[str, Any] = {"status": "error", "message": said, "results": parts}
    if mode == "analyze":
        body["mode"] = mode
    bus.publish(
        OrderFailedEvent(
            mode=mode,
            api_type="splitorder",
            request_data={**request, "api_type": "splitorder"} if mode == "analyze" else request,
            response_data=body,
            api_key=original.get("apikey", ""),
            symbol=original.get("symbol", ""),
            exchange=original.get("exchange", ""),
            error_message=said,
        )
    )
    return False, body, 400
