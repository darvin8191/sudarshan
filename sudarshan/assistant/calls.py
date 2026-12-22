"""A year of the assistant's calls, for the year's records pack (M17.9, U8; M19.10).

OpenAlgo's own log of them (``log/mcp.jsonl``) keeps the newest 5,000. Each call is written here
as well, a line each in a file a calendar year, as the server diary does
(``log/assistant-calls/<year>.jsonl``, the year in India), and the journal's yearly pack lists them
(``sudarshan/journal/jobs/fypack.py``). A line holds the moment, the app, the tool, what became of
it and OpenAlgo's hash of the arguments: never what was asked, and never what was answered.

``keep`` runs in OpenAlgo, after the answer is made; ``row`` runs in the journal's process, so
nothing of OpenAlgo is imported here before it is needed.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("sudarshan.assistant.calls")

FOLDER = "assistant-calls"
COLUMNS = ("time_ist", "client", "tool", "arguments_sha256", "outcome")
#: Some 300,000 calls: a year's file is never made longer than the pack will read.
YEAR_MAX_BYTES = 64 << 20
_IST = timezone(timedelta(hours=5, minutes=30))
_OUTCOMES = {
    "success": "answered", "error": "failed", "bad_arguments": "not understood",
    "busy": "refused, too many at once",
}  # fmt: skip


def app_name(name: object) -> str:
    """An AI app's name as it gave it, on one line. It is the app's own text, so what a
    spreadsheet would run as a formula is taken off its front."""
    return " ".join(str(name or "").split()).lstrip("=+-@ ")[:60] or "An AI app"


def _app(client_id: object) -> str:
    try:
        from database.oauth_db import get_client

        client = get_client(str(client_id or ""))
        return app_name(client.client_name if client else None)
    except Exception:
        log.exception("The app behind a call of the assistant could not be looked up")
        return app_name(None)


def keep(entry: Mapping[str, Any]) -> None:
    """Write down one call that OpenAlgo has just written to its own log. A line that cannot be
    kept is logged and changes nothing for the call."""
    try:
        at = time.time()
        folder = Path(os.getenv("LOG_DIR", "log")) / FOLDER
        path = folder / f"{datetime.fromtimestamp(at, _IST).year}.jsonl"
        if path.exists() and path.stat().st_size >= YEAR_MAX_BYTES:
            return
        line = {
            "at": round(at, 3),
            "client": _app(entry.get("client_id")),
            "tool": entry.get("tool"),
            "args": entry.get("params_hash"),
            "outcome": entry.get("outcome"),
        }
        folder.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as sink:
            sink.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")
    except Exception:
        log.exception("A call of the assistant could not be kept for the year's records")


def row(line: Mapping[str, Any]) -> dict[str, str]:
    """One kept line as the pack's file shows it."""
    outcome = str(line.get("outcome") or "")
    return {
        "time_ist": datetime.fromtimestamp(float(line["at"]), _IST).isoformat(timespec="seconds"),
        "client": app_name(line.get("client")),
        "tool": str(line.get("tool") or ""),
        "arguments_sha256": str(line.get("args") or ""),
        "outcome": _OUTCOMES.get(outcome, outcome.replace("_", " ")),
    }
