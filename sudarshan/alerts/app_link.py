"""The button under a Telegram message that opens SUDARSHAN on the right page (M16.1, D25).

Whoever sends the message names a page by a word of ``PAGES``; OpenAlgo makes the button when it
posts to Telegram (``restx_api/telegram_bot.py``, and its own senders). Both ends read this file.

* **The address is the server's own setting**: ``HOST_SERVER`` in OpenAlgo's ``.env``, the address
  the owner opens the app at. Nothing else may give one, not the caller and not this repository.
  Without one a phone could open (missing, not https, this machine itself or a private network),
  there is no button and the message is what it always was.
* **The link says a page and nothing more**: no token, no order, no symbol, no figure. Telegram's
  servers see it, and whoever picks up the phone gets the login page.
* **A page that was opened signed out is opened again after the login**
  (``frontend/src/sudarshan/openAfterLogin.tsx``).

Pure but for the environment lookup.
"""

from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import urlsplit

#: word -> (the page, the button's words: the menu's own name for it).
PAGES: dict[str, tuple[str, str]] = {
    "orders": ("/orderbook", "Open Orders"),
    "positions": ("/positions", "Open Positions"),
    "market_alerts": ("/market-alerts", "Open Market alerts"),
    "screener": ("/screener", "Open Screener"),
    "reports": ("/reports", "Open Reports"),
    "trinetra": ("/trinetra", "Open TRINETRA"),
    "automation": ("/automation", "Open Automation"),
    "autologin": ("/autologin", "Open Auto login"),
    "system": ("/system", "Open System"),
    "features": ("/system/switches", "Open Features"),
    "family": ("/family-members", "Open Family"),
}
_NAME = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}")
#: Names that are never on the internet.
_LOCAL = (".local", ".localhost", ".internal", ".lan", ".home", ".test", ".example", ".invalid")


def address(env: Mapping[str, str] = os.environ) -> str:
    """The scheme, name and port of ``HOST_SERVER`` when a phone anywhere could open it, else ""."""
    try:
        found = urlsplit((env.get("HOST_SERVER") or "").strip())
        host, port = (found.hostname or "").lower(), found.port
    except ValueError:
        return ""
    plain = found.path in ("", "/") and not (found.query or found.fragment or "@" in found.netloc)
    if found.scheme != "https" or not plain or not _reachable(host):
        return ""
    name = f"[{host}]" if ":" in host else host
    return f"https://{name}" + (f":{port}" if port not in (None, 443) else "")


def _reachable(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return bool(_NAME.fullmatch(host)) and not host.endswith(_LOCAL)


def markup(page: object, env: Mapping[str, str] = os.environ) -> dict[str, Any] | None:
    """Telegram's ``reply_markup`` for a message about ``page``, or None: no such page, or no
    address."""
    known = PAGES.get(page) if isinstance(page, str) else None
    base = address(env) if known else ""
    if not base:
        return None
    path, words = known
    return {"inline_keyboard": [[{"text": words, "url": base + path}]]}


def one_page(pages: Iterable[str], otherwise: str) -> str:
    """The page of a message that tells several things: theirs when it is the same for all."""
    found = set(pages)
    return found.pop() if len(found) == 1 else otherwise
