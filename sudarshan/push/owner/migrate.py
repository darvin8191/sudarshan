"""``python -m sudarshan.push.owner.migrate [--status]``: push.db's version and its steps (D13).

``--status`` opens the file read-only and changes nothing: it prints the file's version, this
code's version and the steps still pending. The deploy runs it before it starts the service and
logs what it says. Without ``--status`` it applies the steps, and refuses while the service holds
its port, because the service migrates the file itself at start.

Exit status: 0 up to date, applied, or steps pending under ``--status``; 2 the file is newer than
this code or could not be used.
"""

from __future__ import annotations

import argparse
import socket
import sys
from collections.abc import Sequence
from pathlib import Path

from sudarshan.push.owner import contract, migrations, store

LOCAL_HOST = "127.0.0.1"


def _say(text: str) -> None:
    sys.stdout.write(text + "\n")


def file_version(path: Path) -> int | None:
    """The file's user_version without touching it; None when there is no file."""
    if not path.exists():
        return None
    made = store.open_read_only(path)
    try:
        with made.connect() as conn:
            return migrations.version(conn)
    finally:
        made.dispose()


def service_is_up(port: int) -> bool:
    try:
        with socket.create_connection((LOCAL_HOST, port), timeout=0.5):
            return True
    except OSError:
        return False


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sudarshan.push.owner.migrate")
    parser.add_argument("--status", action="store_true", help="report only; change nothing")
    parser.add_argument("--path", type=Path, default=None, help="push.db (default: state dir)")
    parser.add_argument("--port", type=int, default=contract.PORT)
    args = parser.parse_args(argv)
    path = args.path or store.default_path()
    known = migrations.LATEST
    try:
        found = file_version(path)
    except store.StoreError as exc:
        _say(str(exc))
        return 2
    _say(f"file:    {path}")
    _say(f"version: file {'none' if found is None else found}, code {known}")
    _say(f"pending: {[n for n, _ in migrations.STEPS if n > (found or 0)] or 'none'}")
    if found is not None and found > known:
        _say(contract.WORDS["store_newer"])
        return 2
    if args.status:
        return 0
    if service_is_up(args.port):
        _say(
            "The phone notifications service is running; stop it first, or let it migrate at start."
        )
        return 2
    try:
        opened = store.PushStore(path)
    except (store.StoreError, migrations.SchemaTooNew) as exc:
        _say(str(exc))
        return 2
    opened.close()
    _say(f"applied: {opened.applied or 'nothing to do'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
