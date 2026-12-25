"""What the Features page shows, read from the files with the app's own rights (D25).

``Seen`` asks the questions root's helper asks, by the helper's own code, so the page and root do
not come to different answers. Where the app's account may not look (the family view's folder) it
says what it can see, and root decides. Nothing here changes anything, opens a connection or waits:
it is a dozen small files read as ``sudarshan/ops/files.py`` reads them, a few milliseconds of the
app's one worker, under eventlet and under gthread alike.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from sudarshan.ops.files import read_regular

from . import catalogue, words
from .catalogue import FIXED, SERVICES, SWITCHES, Fixed
from .root import helper

WATCHER = "sudarshan-switches.path"
MAX_ANSWERS = 1 << 16
#: A change is over in this time, or it was cut off (the unit's TimeoutStartSec).
LONGEST_S = 1200
#: A note root has not taken after this long is not good any more.
NOT_TAKEN_S = helper.FRESH_S + helper.CLOCK_SLACK_S
#: How many of the last changes the page lists.
SHOWN = 10


@dataclass
class Seen(helper.Host):
    """The server as the app's account sees it, for one request: each file is read once."""

    _files: dict[str, bytes | None] = field(default_factory=dict, repr=False)

    @contextlib.contextmanager
    def as_app(self) -> Iterator[None]:
        yield  # this is the app's account

    @staticmethod
    def _plain(path: Path, limit: int) -> bytes | None:
        return read_regular(path, limit)

    def read_file(self, name: str) -> bytes:
        """A settings file; empty for one of root's that is not there yet. The family view's own
        cannot be read from here: ``alerts.env`` carries the same line, written with it."""
        name = "alerts" if name == "family" else name
        if name not in self._files:
            path = self.file_path(name)
            data = read_regular(path, helper.MAX_SETTINGS + 1)
            if data is None and name != "app" and not os.path.lexists(path):
                data = b""
            elif data is not None and path.stat().st_size > helper.MAX_SETTINGS:
                data = None
            self._files[name] = data
        found = self._files[name]
        if found is None:
            raise helper.Unusable(f"{name}: cannot be read from here")
        return found

    def has(self, need: str) -> bool:
        if need != "family_set_up":
            return super().has(need)
        try:  # the folder is closed to this account; the set-up's first step makes that account
            return helper.pwd.getpwnam(self.family_account) is not None
        except (KeyError, AttributeError):
            return False

    def kept(self, name: str) -> Any:
        raw = read_regular(self.state / name, MAX_ANSWERS)
        try:
            found = json.loads(raw) if raw else None
        except (ValueError, RecursionError):
            return None
        return found if isinstance(found, dict) else None

    # -- the installed part --------------------------------------------------------------------

    @cached_property
    def knows(self) -> dict[str, list]:
        """The switches of the installed copy, which can be a release older than the page."""
        found = (self.kept("state.json") or {}).get("switches")
        return found if isinstance(found, dict) else {}

    @property
    def ready(self) -> bool:
        """Whether the owner has installed root's part: its watcher starts with the server, and it
        has said which switches it knows."""
        wanted = self.units / "multi-user.target.wants" / WATCHER
        return os.path.lexists(wanted) and bool(self.knows)

    # -- market hours --------------------------------------------------------------------------

    @cached_property
    def until(self) -> str:
        """The time the market closes today ("15:45") while it is open, else ""."""
        at = datetime.fromtimestamp(self.clock(), helper.IST)
        minute = end = at.hour * 60 + at.minute
        for start, stop in sorted(helper.market_spans(at.date(), *self.day_files())):
            if start <= end < stop:
                end = stop
        return f"{end // 60:02d}:{end % 60:02d}" if end > minute else ""


def change_now(seen: Seen) -> dict | None:
    """The change that waits or runs: its id, switch, way, step and since when; None for none."""
    now = seen.clock()
    running = seen.kept("now.json")
    if running and _whole(running) and running["at"] - 5 <= now < running["at"] + LONGEST_S:
        return {key: running.get(key) for key in ("id", "switch", "to", "step", "at")}
    raw = read_regular(seen.app / helper.REQUEST_DIR / helper.REQUEST_NAME, helper.MAX_REQUEST)
    asked = helper.read_request(raw or b"")
    if asked.why:
        return None
    step = "waiting" if now - asked.at <= NOT_TAKEN_S else "not_taken"
    return {"id": asked.ident, "switch": asked.switch, "to": asked.to, "step": step,
            "at": asked.at}  # fmt: skip


def _whole(said: Mapping[str, Any]) -> bool:
    at = said.get("at")
    return (
        isinstance(said.get("id"), str)
        and said.get("switch") in SWITCHES
        and said.get("to") in (helper.OFF, helper.ON)
        and isinstance(at, int | float)
        and not isinstance(at, bool)
    )


def answers(seen: Seen) -> list[dict]:
    """Root's last answers, newest first, that this release has words for."""
    found = (seen.kept("results.json") or {}).get("results")
    found = found if isinstance(found, list) else []
    return [one for one in found if isinstance(one, dict) and _whole(one)]


def why_not(seen: Seen, switch: str, to: str) -> tuple[str, str]:
    """Why ``switch`` cannot be turned ``to`` now, by the judge root uses: (code, sentence), both
    empty when it can."""
    now = seen.clock()
    try:
        code = helper.judge(
            helper.Asked("", "0" * 32, switch, to, int(now)),
            now=now,
            seen=(),
            changes=(),
            market=bool(seen.until),
            current=seen.current(switch),
            missing=seen.missing(switch),
        )
    except (helper.Unusable, OSError):
        code = helper.FILE
    if not code and seen.ready and switch not in seen.knows:
        code = words.OLDER
    return code, words.why_not(code, switch, to, seen.until or words.USUAL_CLOSE) if code else ""


def _switch(seen: Seen, switch: str, group: str) -> dict:
    said, units = SWITCHES[switch], helper.SWITCHES[switch].units
    try:
        state = seen.current(switch)
    except (helper.Unusable, OSError):
        state = None
    refused = {}
    for to in (helper.ON, helper.OFF):
        code, sentence = why_not(seen, switch, to)
        if code in (helper.MARKET, helper.MARKET_RESTART):
            sentence = words.waits(to, switch, seen.until)
        refused[to] = "" if code == helper.SAME else sentence
    return {
        "id": switch,
        "group": group,
        "title": said.title,
        "what": said.what,
        "note": said.note,
        "off_note": said.off,
        "state": state,  # None: the files do not say, or do not agree
        "restarts": [SERVICES[unit].restarts for unit in units],
        "restarts_app": "openalgo" in units,
        "why_not": refused,
    }


def shipped(seen: Seen, switch: str) -> bool:
    """Whether this release has the service the switch is for (a branch still being built may not)."""
    folder = seen.app / "sudarshan" / "ops" / "systemd"
    return all(
        unit == "openalgo" or (folder / f"sudarshan-{unit}.service").is_file()
        for unit in helper.SWITCHES[switch].units
    )


def _fixed(seen: Seen, env: Mapping[str, str]) -> list[dict]:
    """The settings changed on the server alone, as they are in force: in this process, and for the
    order alerts in the file that service reads."""
    return [
        {
            "id": name,
            "title": entry.title,
            "why": entry.why,
            "state": _order_alerts(seen, entry) if name == "order_alerts" else stage(env, entry),
        }
        for name, entry in FIXED.items()
        if not entry.part or (seen.app / entry.part).is_file()
    ]


def stage(env: Mapping[str, str], entry: Fixed) -> str:
    """The stage as its own code reads it: a word it knows, and anything else is off."""
    said = (env.get(entry.key) or "").strip().strip("'\"").lower()
    if said == entry.on:
        return catalogue.ON
    return catalogue.SANDBOX if said == "sandbox" and entry.sandbox else catalogue.OFF


def _order_alerts(seen: Seen, entry: Fixed) -> str:
    """On, as that service has it, unless its file says off."""
    try:
        text = seen.read_file("alerts").decode("utf-8", errors="replace")
    except helper.Unusable:
        return "Cannot be read from here"
    said = dotenv_values(stream=io.StringIO(text), interpolate=False).get(entry.key) or ""
    return catalogue.OFF if said.strip().lower() in helper.FALSE else catalogue.ON


def page(seen: Seen, env: Mapping[str, str] = os.environ) -> dict:
    """Everything the page shows."""
    now = change_now(seen)
    if now:
        now |= {"title": words.title(now["switch"]), "text": words.step(now["step"], now["switch"])}
    last = []
    for one in answers(seen)[:SHOWN]:
        ok, text = words.result(one)
        last.append({"id": one["id"], "switch": one["switch"], "to": one["to"], "ok": ok,
                     "text": text, "at": one["at"]})  # fmt: skip
    return {
        "ready": seen.ready,
        "market_until": seen.until,
        "switches": [
            _switch(seen, switch, group)
            for group, switches in catalogue.GROUPS.items()
            for switch in switches
            if shipped(seen, switch)
        ],
        "fixed": _fixed(seen, env),
        "change": now,
        "last": last,
    }
