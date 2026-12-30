"""The names only the app's own screens may place an order under (M5.20, v0.27.0 review 4).

An order left working is cancelled by itself only when the owner placed it himself
(``leftover_books.screen``), and "himself" is read from the name the order was placed under: the
app's order ticket names the screen it was opened on (``leftover_books.OWN_SCREENS``), its Exit
has a name of its own (``leftover_books.APP_EXIT``), the server's watch on a position names
itself (``leftover_books.WATCH``). The ticket posts to the same
address as every outside sender (``/api/v1/placeorder``, with the same API key), and nothing
stopped a TradingView alert, a script or a strategy from naming itself "Options": its stop was
then the owner's own in every record, and was cancelled for him.

So the names are kept for the app. A request to the order API that carries one of them and does
not come with the owner's own logged-in session (the app's ticket always does: it is a page of
this server) has its name changed before anything reads it: "Options" becomes "Options (outside
sender)". The order itself goes exactly as it was asked; only who it is said to be from changes,
in the order log, the sandbox's order row, the journal and Telegram alike. Nothing is refused:
an alert that exits a position must never fail over its name.

What this does not cover: a sender inside the app's own process (Flow, the strategy module, the
legs placed together) passes no HTTP request and keeps the name it gives itself; the strategy
module's own record is asked before any name is (``leftover_books._recorded``).

No I/O here: whether the request is the owner's is a question the caller answers.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sudarshan.books.leftover_books import APP_EXIT, OWN_SCREENS, WATCH

#: The names kept for the app's own senders.
RESERVED = frozenset({*OWN_SCREENS, APP_EXIT, WATCH})
#: What a kept name carries when someone else sent it.
OUTSIDE = " (outside sender)"
#: The field every order call of the API names its sender in.
FIELD = "strategy"


def kept(name: Any) -> bool:
    """Whether ``name`` is one the records would read as the app's own."""
    return isinstance(name, str) and name.strip() in RESERVED


def keep_for_the_app(body: Any, from_the_owner: Callable[[], bool]) -> bool:
    """Change a kept name in ``body`` (a request's JSON, changed in place) unless the request is
    the owner's own session's.

    Args:
        body: The request's parsed JSON.
        from_the_owner: Says whether the request came with the owner's logged-in session; asked
            only when the name is a kept one. Raising counts as no.

    Returns:
        True when the name was changed.
    """
    if not isinstance(body, dict) or not kept(body.get(FIELD)):
        return False
    try:
        if from_the_owner():
            return False
    except Exception:
        pass  # who asked cannot be told: not the app's
    body[FIELD] = f"{body[FIELD].strip()}{OUTSIDE}"
    return True
