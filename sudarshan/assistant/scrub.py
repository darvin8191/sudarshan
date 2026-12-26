"""What never leaves in an answer, whatever a tool put there (M17.9, A0).

The tools choose what they say and choose nothing secret. This is the net under them, on every
answer of every tool, OpenAlgo's own included (its error texts can hold the address a request went
to): one pass over the finished text, just before it goes out.

Taken out: the values of every setting that is a key, a secret, a token, a password, a PIN or a
salt, OpenAlgo's own API key, web and e-mail addresses, the server's name and IP addresses, sign-in
tokens, long runs that can only be one, phone numbers, and the names of family members as the
portfolio and the family view know them. A name the owner typed into a note that SUDARSHAN does not
know as a member's cannot be told from any other word; the README says so.

One address goes through: the link that opens a drafted screen on this app's own Screener page
(``draftlink.py``), when the draft in it holds nothing of the above.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterable, Mapping
from typing import NamedTuple
from urllib.parse import urlsplit

from utils.logging import get_logger
from utils.thread_safe_cache import LockedTTLCache

from . import draftlink

logger = get_logger(__name__)

HIDDEN = "[hidden]"
MEMBER = "a family member"
#: A setting whose name holds one of these words is a secret, whatever its value looks like.
_SECRET_NAMES = re.compile(r"KEY|SECRET|TOKEN|PASSW|PEPPER|SALT|TOTP|(?:^|_)PIN(?:$|_)", re.I)
#: Settings that hold an address of this server.
_ADDRESS_NAMES = ("HOST_SERVER", "MCP_PUBLIC_URL", "REDIRECT_URL", "WEBSOCKET_URL", "NGROK_URL")
#: A value shorter than this is a word or a number that ordinary text can hold.
_MIN_SECRET = 8
#: What a member row may be called without naming anyone: hiding these would garble every sentence.
_NOT_A_NAME = frozenset(
    "me my self myself owner family joint home mum mom mother dad papa father wife husband son "
    "daughter brother sister kids child parents".split()
)
_PATTERNS = (
    re.compile(r"\b[Bb]earer\s+[\w.~+/=-]{8,}"),
    re.compile(r"\beyJ[\w-]{6,}\.[\w-]{6,}\.[\w-]{6,}"),  # a signed token
    re.compile(r"\b(?:https?|wss?)://[^\s\"'\\<>]+"),
    # An e-mail address. At most 64 characters before the @ (the longest a mailbox name may be)
    # and no boundary in front: an unbounded run was tried again from each of its characters,
    # seconds on a long answer of hyphens or dots. A longer run before an @ loses its last 64.
    re.compile(r"[\w.+-]{1,64}@[\w-]+\.[\w.-]+\b"),
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b"),
    re.compile(r"\b[A-Fa-f0-9]{32,}\b"),
    re.compile(r"(?<![\w+/=.-])(?=[\w+/=-]*\d)(?=[\w+/=-]*[A-Za-z])[\w+/=-]{40,}"),
)
#: A mobile number, looked for only where the owner types (a note): a bare count of ten digits in
#: a market answer is a volume.
_PHONE = re.compile(r"(?<![\w+])(?<!\d[,.])(?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\w|[,.]\d)")
#: The members' names, asked for at most every ten minutes and kept when they cannot be read.
_NAMES_TTL_S = 600
#: While a book does not answer it is asked again after this long, not by every question.
_RETRY_S = 15
_fresh = LockedTTLCache(maxsize=1, ttl=_NAMES_TTL_S)
_tried = LockedTTLCache(maxsize=1, ttl=_RETRY_S)
#: What each book last said, by service; a book that has not answered yet is not in it.
_last: dict[str, tuple[str, ...]] = {}


class Names(NamedTuple):
    """The family members' names, longest first. ``whole`` is False while a book that should
    answer has not, not once since the start: whom else to hide is then not known."""

    known: tuple[str, ...]
    whole: bool = True


def _secrets(environ: Mapping[str, str]) -> set[str]:
    found = set()
    for name, value in environ.items():
        value = (value or "").strip().strip("'\"")
        if len(value) < _MIN_SECRET or value[0] == "/" or any(ch.isspace() for ch in value):
            continue  # a short word, a folder, a sentence
        if _SECRET_NAMES.search(name):
            found.add(value)
    for name in _ADDRESS_NAMES:
        host = _host((environ.get(name) or "").strip().strip("'\""))
        if host and host not in ("localhost", "127.0.0.1"):
            found.add(host)
    server = sys.modules.get("openalgo_mcp_server")
    key = getattr(server, "api_key", None)
    if isinstance(key, str) and len(key) >= _MIN_SECRET:
        found.add(key)
    return found


def _host(address: str) -> str:
    try:
        return urlsplit(address if "//" in address else f"//{address}").hostname or ""
    except ValueError:
        return ""


def _asked_names() -> Names:
    """The members' names, as the portfolio and the family view say them. They are asked for only to
    be hidden."""
    from . import ring
    from .answer import NotNow

    whole = True
    for service, op, field in (("portfolio", "state", "name"),
                               ("family", "member_list", "display_name")):  # fmt: skip
        try:
            data = ring.ask(service, op)
        except ring.Off:  # it has no members to name, and those it named before stay hidden
            _last.setdefault(service, ())
            continue
        except NotNow:
            whole = whole and service in _last
            continue
        rows = data.get("members") if isinstance(data, dict) else data
        values = [row.get(field) for row in rows or () if isinstance(row, dict)]
        _last[service] = tuple(
            " ".join(value.split()) for value in values if isinstance(value, str) and value.strip()
        )
    names = {name for said in _last.values() for name in said}
    return Names(tuple(sorted(names, key=lambda name: (-len(name), name))), whole)


def member_names() -> Names:
    """The family members' names, asked for at most once in ten minutes, and once in 15 seconds
    while a book does not answer."""
    kept = _fresh.get("names")
    if kept is None:
        kept = _tried.get_or_load("names", _asked_names)
        if kept.whole:
            _fresh["names"] = kept
    return kept


def _parts(name: str) -> list[str]:
    """The whole name and its first word: a surname alone is half the companies on the exchange."""
    words = name.split()
    return [
        part
        for part in dict.fromkeys((name, words[0] if words else ""))
        if len(part) >= 3 and part.lower() not in _NOT_A_NAME
    ]


def clean(
    text: str, *, names: Iterable[str] | None = None, environ: Mapping[str, str] | None = None
) -> str:
    """``text`` with every secret and address taken out, but for the app's own link to a drafted
    screen. ``names`` is given for an answer that may hold the owner's own words: the members'
    names and any mobile number go too."""
    known = os.environ if environ is None else environ
    told = None if names is None else tuple(names)
    text, links = draftlink.aside(text, known, lambda part: _clean(part, told, known) == part)
    return draftlink.back(_clean(text, told, known), links)


def _clean(text: str, names: Iterable[str] | None, environ: Mapping[str, str]) -> str:
    for value in sorted(_secrets(environ), key=len)[::-1]:
        text = text.replace(value, HIDDEN)
    for pattern in _PATTERNS:
        text = pattern.sub(HIDDEN, text)
    if names is None:
        return text
    text = _PHONE.sub(HIDDEN, text)
    for name in names:
        for part in _parts(name):
            text = re.sub(rf"(?<!\w){re.escape(part)}(?!\w)", MEMBER, text, flags=re.I)
    return text
