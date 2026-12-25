"""Notices: the facts behind the Telegram messages about the server itself (M18.x).

The deploy tool runs as root and must never hold a Telegram or an OpenAlgo secret, and nothing in
the ring may be able to ask root for anything (but one of a few named switches on or off, of root's
own list: ``sudarshan/switches``, D25). So the tool only RECORDS what happened, one JSON
line in a file the ring can read, and ``sudarshan-alerts`` (``alerts/notices.py``) words the
message for the owner and sends it, once per event id. The nightly backup job (``backup.py``)
records its failures the same way, in a file of its own: it runs as the sudarshan user and cannot
write root's.

A line (every value is a string, as ``jq --arg`` writes them):

    v     "1", the format
    id    the event's id: letters, digits and . _ -, at most 120; a message is sent once per id
    src   who recorded it: deploy, backup, family, journal, watch, signals or switches
    kind  what happened (KINDS)
    at    seconds since 1970 when it happened
    run   the events of one run share it; the owner is told one run's facts in one message
    ...   the facts of that kind (tag, was, why, unit, up, backup, ...): short plain words

A reader skips what it cannot use (a format or a kind it does not know, a line that is not JSON)
and never raises: a notice is a convenience, never the reason a service stops. A last line without
its newline is not written yet, whatever it holds: its writer was cut off (a crash, a power cut) or
is still writing, so it is not read; the next record ends it first and writes its own line whole.

Durable (v0.24.0 left open). Every line here is a message the owner is told once, or a report the
desk sends once: lost, it is never told. ``record`` returns True only once its line is on the disk
(``fsync``), with the file's name in its folder when the file was made then; compaction writes the
new file to the disk before it takes the old one's place, and the folder after. The journal writes
a report's line inside the transaction that claims the report, so the line is on the disk before
the claim commits: a power cut can leave a line without its claim (written again under the same
id, kept once), never a claim without its line. The file is kept short by its writer (the newest
``KEEP_LINES`` lines).

One writer at a time (v0.26.0). The nightly backup and the monthly restore test write one file from
two processes, and the family view one from several threads. Compaction reads the file and puts a
shorter one in its place, so a line another writer added in between went with the old file although
its ``record`` had said True, and two compactions at once wrote over each other's new file. A writer
now holds the file's own lock (``flock``) from the look for its id to the end of the compaction. The
lock goes with the writer, however it ends. A writer that waited looks again whether the file it
opened is still the one in the folder, and opens the new one if a compaction replaced it. Readers
take no lock: the file changes by whole appended lines or in one rename. The deploy tool is the one
writer of its own file (``deploy.lock``).
"""

from __future__ import annotations

import errno
import fcntl
import json
import math
import os
import re
import stat
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .files import read_regular

#: Where each producer records. The deploy tool is root and writes under its own state folder; the
#: backup job runs as the sudarshan user and writes under its unit's state directory.
DEPLOY_SPOOL = Path("/var/lib/sudarshan/events.jsonl")
BACKUP_SPOOL = Path("/var/lib/sudarshan-backup/events.jsonl")
#: The family service's export folder is made by root (mode 2750, group sudarshan), so a spool in
#: it is written 0640 (``record(..., file_mode=0o640)``) and read by the notice desk.
FAMILY_SPOOL = Path("/var/lib/sudarshan-family-export/events.jsonl")
#: The journal records the reports it has made here. It is read by the report desk (a later
#: change), never by the notice desk: a report is not a notice.
JOURNAL_SPOOL = Path("/var/lib/sudarshan-journal/events.jsonl")
#: The watch (``ops/watch``, M19.5) records each change of a check's level here, as the sudarshan
#: user, in its unit's state directory.
WATCH_SPOOL = Path("/var/lib/sudarshan-watch/events.jsonl")
#: The TRINETRA view (``sudarshan/signals``, M13) records its notices here, as the sudarshan user in
#: its unit's state directory: TRINETRA has not published today, stopped publishing, publishes again,
#: or publishes a newer format (``signals/notices.py``).
SIGNALS_SPOOL = Path("/var/lib/sudarshan-signals/events.jsonl")
#: Root's settings helper records each change made from the Features page here (D25), in this format
#: and by code of its own (``sudarshan/switches/root/helper.py``: it imports nothing of the app's).
SWITCHES_SPOOL = Path("/var/lib/sudarshan-switches/events.jsonl")
#: What the notice desk reads. A missing file is normal: the family service may not be on.
DEFAULT_SPOOLS = (
    DEPLOY_SPOOL, BACKUP_SPOOL, FAMILY_SPOOL, WATCH_SPOOL, SIGNALS_SPOOL, SWITCHES_SPOOL,
)  # fmt: skip
#: What a notice can be about. Each has its words in ``sudarshan/alerts/notices.py``, except
#: ``report`` (src journal): it carries the id of a report, its kind and the sha256 of its file and
#: no text, and belongs to the report desk, not to the notice desk.
KINDS = frozenset(
    {
        "installed",
        "rolled_back",
        "checksum_failed",
        "unit_refused",
        "webhooks_open",
        "waiting",
        "backup_failed",
        "report",
        "lockout",
        "new_device",
        "invite_used",
        "member_removed",
        "push_failing",
        "bot_token_rejected",
        "store_newer",
        "family_check_failed",
        "watch_failing",
        "watch_warning",
        "watch_fine",
        "watch_new",
        "watch_summary",
        "drill_passed",
        "drill_failed",
        "signals_quiet",
        "signals_stale",
        "signals_back",
        "signals_format",
        "switch_done",
        "switch_waits",
        "switch_put_back",
        "switch_failed",
        "switch_odd",
    }
)
FORMAT = "1"
SOURCES = frozenset({"deploy", "backup", "journal", "family", "watch", "signals", "switches"})
DEFAULT_FILE_MODE = 0o600
ID = re.compile(r"[A-Za-z0-9._-]{1,120}")
KEEP_LINES = 200
#: Compaction starts above this many lines (the deploy tool uses the same numbers).
COMPACT_ABOVE = 2 * KEEP_LINES
MAX_BYTES = 1 << 20
MAX_VALUE = 200
#: How long a writer waits for the one before it (its line, its sync and at times a compaction take
#: milliseconds, on a busy disk a second or two). After it ``record`` says False, never True.
LOCK_WAIT_S = 10.0
LOCK_POLL_S = 0.01


@dataclass(frozen=True)
class Event:
    id: str
    kind: str
    at: float
    run: str
    src: str
    facts: Mapping[str, str] = field(default_factory=dict)

    def fact(self, name: str, default: str = "") -> str:
        return self.facts.get(name, default)


def parse_line(line: str | bytes) -> Event | None:
    """One event from one line, or None if the line is not a usable event."""
    try:
        data = json.loads(line)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or str(data.get("v")) != FORMAT:
        return None
    ident, kind, src = data.get("id"), data.get("kind"), data.get("src")
    if not isinstance(ident, str) or not ID.fullmatch(ident):
        return None
    if kind not in KINDS or src not in SOURCES:
        return None
    try:
        at = float(data.get("at"))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(at) or at <= 0:
        return None
    run = data.get("run")
    run = run if isinstance(run, str) and ID.fullmatch(run) else ident
    facts = {
        str(key): _plain(value)
        for key, value in data.items()
        if key not in {"v", "id", "src", "kind", "at", "run"} and isinstance(value, str | int)
    }
    return Event(ident, kind, at, run, src, facts)


def _plain(value) -> str:
    """A fact as short single-line text."""
    text = "".join(ch if ch.isprintable() else " " for ch in str(value))
    return " ".join(text.split())[:MAX_VALUE]


def read_events(path: Path | str) -> list[Event]:
    """Every usable event in the file, in file order. A missing or unreadable file has none. A
    last line without its newline is not read: it is not written yet (the module's text)."""
    raw = read_regular(path, MAX_BYTES)
    if raw is None:
        return []
    events = []
    whole = raw[: raw.rfind(b"\n") + 1]  # complete lines only
    for line in whole.decode("utf-8", errors="replace").splitlines():
        event = parse_line(line)
        if event is not None:
            events.append(event)
    return events


def record(
    path: Path | str,
    *,
    kind: str,
    event_id: str,
    at: float,
    run: str,
    src: str,
    file_mode: int = DEFAULT_FILE_MODE,
    **facts: str,
) -> bool:
    """Append one event to the file; True when it is there. Never raises.

    For the writers that run as the sudarshan user (the root deploy tool does the same in bash).
    An id already in the file is not written again. The file is created private (mode 600) and
    compacted to its newest ``KEEP_LINES`` lines once it has grown past ``COMPACT_ABOVE``. True
    means the line is on the disk (``fsync``), the one written now or the one already there: a
    power cut cannot take back what True said, nor can another writer's compaction (one writer at
    a time, the module's words; False when the one before it does not finish in ``LOCK_WAIT_S``).

    ``file_mode`` is the mode a new file is created with (0o640 for a spool another account
    reads), set on the file itself once it is made: ``os.open`` takes the umask off its mode, and
    the family unit runs with UMask=0077, which would leave a 0600 spool the notice desk cannot
    read. A file that exists keeps its mode, and compaction keeps it too. A folder is made only
    when it is missing (private, 0o700): one that exists is never changed.
    """
    path = Path(path)
    if kind not in KINDS or src not in SOURCES or not ID.fullmatch(event_id):
        return False
    line = {"v": FORMAT, "id": event_id, "src": src, "kind": kind, "at": f"{at:.0f}", "run": run}
    line.update({name: _plain(value) for name, value in facts.items()})
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        payload = (json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        fd, made = _open_alone(path, file_mode)
        try:
            if not any(event.id == event_id for event in read_events(path)):
                _append(fd, payload)
            os.fsync(fd)  # also a line already there: its writer may have stopped before this
            if made:
                _sync_folder(path.parent)  # the new file's name, or a power cut can lose the file
            try:
                _compact(path)
            except OSError:
                pass  # the event is written; a file left long is trimmed by the next writer
        finally:
            os.close(fd)  # the lock goes with it
    except OSError:
        return False
    return True


def _open_alone(path: Path, file_mode: int) -> tuple[int, bool]:
    """The file open for appending with its lock held, and whether this call made it. A writer that
    waited opens the file again: a compaction may have replaced it, and the old one is no longer in
    the folder."""
    deadline, made = time.monotonic() + LOCK_WAIT_S, False
    while True:
        fd, new = _open_for_append(path, file_mode)
        made = made or new
        try:
            if _locked(fd) and _is_the_file(fd, path):
                return fd, made
        except BaseException:
            os.close(fd)
            raise
        os.close(fd)
        if time.monotonic() >= deadline:
            raise TimeoutError(errno.ETIMEDOUT, "another writer holds the file")
        time.sleep(LOCK_POLL_S)


def _locked(fd: int) -> bool:
    """Whether this open file now has the lock (never a wait inside the kernel)."""
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _is_the_file(fd: int, path: Path) -> bool:
    """Whether the open file is still the one in the folder under this name."""
    try:
        here, held = os.stat(path, follow_symlinks=False), os.fstat(fd)
    except FileNotFoundError:
        return False
    return (here.st_dev, here.st_ino) == (held.st_dev, held.st_ino)


def _open_for_append(path: Path, file_mode: int) -> tuple[int, bool]:
    """The file open for appending, made with exactly ``file_mode`` when it is not there yet, and
    whether this call made it. A symbolic link is refused (O_NOFOLLOW; O_EXCL never follows one
    either)."""
    flags = os.O_RDWR | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags | os.O_CREAT | os.O_EXCL, file_mode)
    except FileExistsError:
        return os.open(path, flags), False
    try:
        os.fchmod(fd, file_mode)  # made by this call: the umask took bits off the mode
    except BaseException:
        os.close(fd)
        raise
    return fd, True


def _sync_folder(folder: Path) -> None:
    """The folder's entries on the disk (a file made or replaced in it). A file system that
    cannot sync a folder (it refuses with EINVAL) keeps the names as it keeps them."""
    fd = os.open(folder, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise
    finally:
        os.close(fd)


def _append(fd: int, payload: bytes) -> None:
    """All of ``payload`` at the end of the file, on a line of its own.

    A last line a crash left without its newline is ended first: the record would otherwise be
    glued to it and both lost, while ``record`` said it was there. A write that takes only part of
    the bytes is carried on until they are all in.
    """
    size = os.fstat(fd).st_size
    if size and os.pread(fd, 1, size - 1) != b"\n":
        payload = b"\n" + payload
    view = memoryview(payload)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError(errno.EIO, "nothing could be written")
        view = view[written:]


def _compact(path: Path) -> None:
    """Keep the newest KEEP_LINES lines once the file has more than COMPACT_ABOVE."""
    raw = read_regular(path, MAX_BYTES)
    if raw is None:
        return
    lines = raw[: raw.rfind(b"\n") + 1].decode("utf-8", errors="replace").splitlines()
    if len(lines) <= COMPACT_ABOVE:
        return
    keep = "\n".join(lines[-KEEP_LINES:]) + "\n"
    mode = stat.S_IMODE(path.stat().st_mode)
    tmp = path.with_name(f".{path.name}.new")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), mode)  # the umask took bits off the creation mode
            handle.write(keep)
            handle.flush()
            os.fsync(handle.fileno())  # on the disk before it takes the old file's place
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, path)
    _sync_folder(path.parent)
