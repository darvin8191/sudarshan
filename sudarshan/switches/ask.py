"""The app's side of a change: the note root's helper reads (D25).

One small file, ``<app>/db/sudarshan-switches/request.json``: which switch, on or off, when, and an
id made here. The app decides nothing by writing it; root judges it by its own list
(``root/helper.py``). It is written under another name and renamed into place, so systemd never
starts root for half a note, and one waits at a time.
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import stat
import threading
from pathlib import Path

from . import state
from .root import helper

#: One change at a time, also between two requests this worker answers at once. The app runs as one
#: worker process (CLAUDE.md, "Runtime Constraints"), and nothing under the lock waits.
_one = threading.Lock()


def leave(seen: state.Seen, switch: str, to: str) -> str | None:
    """Leave the note that asks for ``switch`` to go ``to``. Its id, or None while another change
    waits or runs. Raises ``OSError`` when the note cannot be written."""
    if switch not in helper.SWITCHES or to not in (helper.OFF, helper.ON):
        raise ValueError("not a switch of the list")
    with _one:
        now = state.change_now(seen)
        if now and now["step"] != "not_taken":
            return None
        ident = secrets.token_hex(16)
        note = {"v": helper.FORMAT, "id": ident, "at": int(seen.clock()), "switch": switch,
                "to": to}  # fmt: skip
        _write(_folder(seen.app), json.dumps(note).encode("ascii") + b"\n")
        return ident


def _folder(app: Path) -> Path:
    """The folder the watcher looks in, this account's alone."""
    folder = app / helper.REQUEST_DIR
    folder.mkdir(mode=0o700, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(str(folder))
    if stat.S_IMODE(info.st_mode) != 0o700:
        folder.chmod(0o700)
    return folder


def _write(folder: Path, data: bytes) -> None:
    beside = folder / f".{secrets.token_hex(8)}.new"
    fd = os.open(beside, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        # A note root never took (its watcher is stopped) is replaced: root would call it too old.
        os.replace(beside, folder / helper.REQUEST_NAME)
    except BaseException:
        with contextlib.suppress(OSError):
            beside.unlink()
        raise
