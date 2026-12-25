"""The owner's own signing key for Web Push, made once by this service and held by it alone (D13).

``$STATE_DIRECTORY/vapid_private.pem`` (mode 600 in a folder of mode 700): a P-256 key made on the
first start with the switch on. It is not the family's (``/etc/sudarshan-family/vapid_private.pem``,
which this account cannot read, as the family's cannot read this one), and a phone's subscription
opens only to the pair it was made with, so neither sender can reach the other's phones.

A key that is there is never replaced here, whatever is wrong with it: a new one ends every phone's
subscription, and that is the owner's to decide (README.md, Troubleshooting).
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from sudarshan.push import Vapid

from . import contract as c


def _make(path: Path) -> None:
    """A new key, whole or not at all: written beside its place, then given its name by a hard
    link, which fails rather than replace a file that has it already."""
    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    draft = path.with_name(f".{path.name}.{os.getpid()}")
    with contextlib.suppress(FileNotFoundError):
        draft.unlink()  # left by a start that was cut off
    descriptor = os.open(draft, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(pem)
            handle.flush()
            os.fsync(handle.fileno())
        with contextlib.suppress(FileExistsError):
            os.link(draft, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            draft.unlink()


def load(state_dir: Path, subject: str) -> tuple[Vapid, bool]:
    """The owner's pair, made first when there is none: (the pair, whether it was made now).

    Raises ``VapidKeyError`` (in words that name the file, never its content) or ``OSError``."""
    path = Path(state_dir) / c.VAPID_PRIVATE
    made = not path.exists()
    if made:
        _make(path)
    return Vapid.from_files(path, subject=subject), made
