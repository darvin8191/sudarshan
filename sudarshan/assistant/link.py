"""Whether an AI app is connected, and when it last read (M17.9, U8): for the System page.

Two reads and no more: OpenAlgo's own table of sign-ins (``database/oauth_db.py``) and the last
lines of the connector's own log (``log/mcp.jsonl``, a line a tool call). Nothing is kept, and
nothing of a token is in the answer: an app's name as it gave it, since when it is connected, the
moment it last read and which tool, in the words an AI app shows for it. What cannot be read is
"not known", never "not connected".
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sudarshan.ops.files import read_regular
from utils.logging import get_logger

from . import policy

logger = get_logger(__name__)

#: The end of the log that is looked through for the last call: some 200 lines.
TAIL_BYTES = 64 * 1024
APPS = 5


def _ms(moment: datetime | None) -> int | None:
    """OpenAlgo keeps these in UTC with no zone written."""
    return None if moment is None else int(moment.replace(tzinfo=UTC).timestamp() * 1000)


def _apps() -> list[dict[str, Any]]:
    """The apps that hold a sign-in that is still good, the newest first."""
    from sqlalchemy.exc import OperationalError

    from database import oauth_db

    token, client = oauth_db.OAuthRefreshToken, oauth_db.OAuthClient
    try:
        live = (
            oauth_db.db_session.query(client.client_name, token.family_id, token.created_at)
            .join(token, token.client_id == client.client_id)
            .filter(token.revoked_at.is_(None), client.revoked_at.is_(None))
            .filter(token.expires_at > datetime.now(UTC).replace(tzinfo=None))
            .order_by(token.created_at.desc())
            .all()
        )
        since = _since(oauth_db, [family for _, family, _ in live])
    except OperationalError as exc:
        if "no such table" in str(exc).lower():
            return []  # remote MCP was never switched on here
        raise
    finally:
        oauth_db.db_session.remove()
    found: dict[str, dict[str, Any]] = {}
    for name, family, created in live:
        said = " ".join(str(name or "").split())[:60] or "An AI app"
        at = _ms(since.get(family) or created)
        first = found.setdefault(said, {"name": said, "since_ms": at})
        if at is not None and (first["since_ms"] is None or at < first["since_ms"]):
            first["since_ms"] = at
    return list(found.values())[:APPS]


def _since(oauth_db: Any, families: list[str]) -> dict[str, datetime]:
    """When each sign-in was first given: a refresh makes a new token of the same family."""
    from sqlalchemy import func

    token = oauth_db.OAuthRefreshToken
    if not families:
        return {}
    return dict(
        oauth_db.db_session.query(token.family_id, func.min(token.created_at))
        .filter(token.family_id.in_(families))
        .group_by(token.family_id)
        .all()
    )


def _log_file() -> Path:
    return Path(os.getenv("LOG_DIR", "log")) / "mcp.jsonl"


def _titles() -> dict[str, str]:
    from . import tools

    return {name: one.title for name, one in tools.made().items()}


def last_read(path: Path | None = None) -> dict[str, Any] | None:
    """The last call that was answered: ``{"at_ms", "what"}``, or None when there was none."""
    raw = read_regular(path or _log_file(), TAIL_BYTES) or b""
    for line in reversed(raw.decode("utf-8", "replace").splitlines()):
        try:
            entry = json.loads(line)
            at = datetime.strptime(str(entry["ts"]), "%Y-%m-%d %H:%M:%S")
        except (ValueError, KeyError, TypeError):
            continue  # a line cut off by a stop
        if entry.get("outcome") == "success":
            name = str(entry.get("tool") or "")
            return {"at_ms": _ms(at), "what": _titles().get(name) or _plain(name)}
    return None


def _plain(name: str) -> str:
    """OpenAlgo's ``get_order_book`` as ``order book``."""
    words = name.split("_")
    return " ".join(words[1:] if words[0] in ("get", "check", "calculate") else words)


def state() -> dict[str, Any]:
    """What the card shows: ``connected`` (None: could not be read), the apps, the last read and
    the sentences of what may be read."""
    try:
        apps = _apps()
    except Exception:
        logger.exception("The assistant's sign-ins could not be read for the System page")
        apps = None
    try:
        last = last_read()
    except Exception:
        logger.exception("The assistant's log could not be read for the System page")
        last = None
    return {
        "connected": None if apps is None else bool(apps),
        "apps": apps or [],
        "last_read": last,
        "reads": [policy.AREAS[area] for area in policy.areas_on()],
    }
