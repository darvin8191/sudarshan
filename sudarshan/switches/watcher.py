"""Whether the owner's watcher runs, as systemd says (D25).

``sudarshan-switches.path`` is what sees a request and starts root's program. The owner can turn it
off, and systemd stops it for good when something on the server goes on leaving requests. Then a
request would wait for nobody, so the page says so before it asks for a password.

systemd is asked with ``systemctl is-active``, at most every ``KEEP_S``: a child that writes nothing
and is looked after by polling, because a wait inside C would hold up every other request of the
app's one worker (CLAUDE.md, "Runtime Constraints"). One that does not answer in ``ASK_S`` is ended.
"""

from __future__ import annotations

import subprocess
import time

from .root import helper

WATCHER = "sudarshan-switches.path"
#: systemd answers in a few milliseconds; one that is busy is not waited for longer than this.
ASK_S = 2.0
#: How long an answer is good for.
KEEP_S = 15.0
#: ``systemctl is-active``: active, not active, no such unit. Anything else is no answer.
_SAYS = {0: True, 3: False, 4: False}
#: When it was last asked and what it said, always replaced as a whole.
_last: tuple[float, bool] | None = None


def runs() -> bool | None:
    """True or False as systemd says; None when it did not say."""
    global _last
    if _last is not None and time.monotonic() - _last[0] < KEEP_S:
        return _last[1]
    said = ask()
    _last = None if said is None else (time.monotonic(), said)
    return said


def ask(wait_s: float = ASK_S) -> bool | None:
    try:
        child = subprocess.Popen(  # noqa: S603 - a fixed command, no shell
            [helper.SYSTEMCTL, "is-active", "--quiet", WATCHER],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        )
    except OSError:
        return None  # no systemd on this machine
    until, ended = time.monotonic() + wait_s, False
    while child.poll() is None:  # poll() also takes an ended child away
        if time.monotonic() >= until:
            if ended:
                return None  # it does not even end: python takes it away with its next child
            child.kill()
            until, ended = time.monotonic() + 1.0, True
        time.sleep(0.01)
    return None if ended else _SAYS.get(child.returncode)
