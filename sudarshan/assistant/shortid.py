"""The short id at the end of an alert's Telegram line (M17.3, AL4): ``... (index) · #482``.

The owner sends the line, or only ``#482``, to his AI app and asks why it came; ``alert_get``
looks it up. It is the number the alert already has in History, so nothing new is kept.

The id is written only while the assistant is switched on (``MCP_HTTP_ENABLED`` in OpenAlgo's
``.env``): with it off every message reads exactly as before. The alerts service asks here as it
composes a message (``sudarshan/alerts/market/lane.py``), so switching the assistant on needs no
restart of the alerts: the file is looked at once a minute at most, and read again only when it
changed. Nothing in it but that one switch is kept.
"""

from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

SWITCH = "MCP_HTTP_ENABLED"
LOOK_EVERY_S = 60.0
_ID = re.compile(r"(?<![\w#&/])#(\d{1,9})(?!\w)")

_lock = threading.Lock()
_looked: tuple[float, Path | None, float | None, bool] = (float("-inf"), None, None, False)


def tagged(text: str, event_id: int) -> str:
    """``text`` with its short id, while the assistant is on. A line that has no place in History
    (a pause, a fire that could not be recorded: a negative id) gets none."""
    return f"{text} · #{event_id}" if event_id > 0 and assistant_on() else text


def ids_in(text: str) -> list[int]:
    """The short ids in what the owner sent, in order, each once."""
    return list(dict.fromkeys(int(found) for found in _ID.findall(text or "")))


def _env_file() -> Path:
    """OpenAlgo's .env, found as the alerts service finds it."""
    folder = os.environ.get("SUDARSHAN_OPENALGO_DIR") or Path(__file__).resolve().parents[2]
    return Path(os.environ.get("SUDARSHAN_OPENALGO_ENV_FILE") or Path(folder) / ".env")


def assistant_on() -> bool:
    """Whether OpenAlgo's settings switch the assistant on. A file that cannot be read is off."""
    global _looked
    now, path = time.monotonic(), _env_file()
    with _lock:
        looked, where, changed, on = _looked
        if where == path and now - looked < LOOK_EVERY_S:
            return on
        try:
            stamp = path.stat().st_mtime
            if where != path or stamp != changed:
                on = _switch(path)
        except OSError:
            stamp, on = None, False
        _looked = (now, path, stamp, on)
        return on


def _switch(path: Path) -> bool:
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        name, _, value = line.partition("=")
        if name.strip().removeprefix("export ").strip() == SWITCH:
            return value.split("#")[0].strip().strip("'\"").lower() == "true"
    return False
