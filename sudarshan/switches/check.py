"""``python -m sudarshan.switches.check``: is root's part installed as it should be? (D25)

Step 4 of the owner's one-time install (README, "Installing it, once"). Run as the app's account it
reads and reports, PASS or FAIL a line, and changes nothing. Exit status 0 when every line passes.
It is a program of the app's, so it names the step of the README to do and never a command itself.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

from sudarshan.ops.files import read_regular

from .root import helper
from .state import Seen
from .watcher import WATCHER

PROGRAM = Path("/usr/local/sbin/sudarshan-switches")
SERVICE, TIMER = "sudarshan-switches.service", "sudarshan-switches.timer"
#: Each unit, and the unit it starts with: the two others start and stop with the watcher.
UNITS = {WATCHER: "multi-user.target", SERVICE: WATCHER, TIMER: WATCHER}
APP = Path(__file__).resolve().parents[2]
MAX_FILE = 1 << 20
AGAIN = "Do steps 1 to 3 of the README again."
#: The files of root's that it goes by or changes for a switch, beside OpenAlgo's own .env and the
#: family view's folder: it refuses every one that is no plain file of its own (helper.Host._plain).
ROOTS_FILES = ("deploy.env", "nse_holidays.txt", "nse_extra_trading_days.txt",
               *sorted({f"{name}.env" for switch in helper.SWITCHES.values()
                        for name in switch.files if name not in ("app", "family")}))  # fmt: skip

Line = tuple[bool, str]


def look(seen: Seen, program: Path = PROGRAM, root: int = 0) -> list[Line]:
    """Every line of the report, in the order of the install's steps."""
    ours = seen.app / "sudarshan" / "switches" / "root"
    lines = [_program(program, root), _same(program, ours / "helper.py")]
    lines.append(_settings(seen))
    lines.append(_units(seen, ours))
    lines.append(_watching(seen))
    knows = set(seen.knows)
    if not knows:
        lines.append((False, f"The program has not run yet. {AGAIN}"))
    elif knows != set(helper.SWITCHES):
        lines.append((False, "The program last ran as another release's. Do step 3 of the README "
                             "again."))  # fmt: skip
    else:
        lines.append((True, f"The program has run and knows all {len(knows)} switches."))
    lines.append(_letterbox(seen))
    lines.append(
        (True, "The alerts service runs, so every change is told on Telegram.")
        if seen.doing("alerts") == "active"
        else (False, "The alerts service is not running, so a change would not be told on Telegram. "
                     "Look at the System page.")
    )  # fmt: skip
    return lines


def _program(program: Path, root: int) -> Line:
    try:
        info = program.lstat()
    except OSError:
        return False, f"The program is not installed. {AGAIN}"
    if not stat.S_ISREG(info.st_mode) or info.st_uid != root or info.st_mode & 0o022:
        return False, f"Somebody other than root could change the program. {AGAIN}"
    return True, "The program is in its place, and only root can change it."


def _same(program: Path, ours: Path) -> Line:
    here, there = read_regular(ours, MAX_FILE), read_regular(program, MAX_FILE)
    if here and here == there:
        return True, "The program is this release's."
    return False, (
        "The program is not this release's. The deploy tool brings it to the next release it "
        "installs; to have it now, do steps 1 and 2 of the README again."
    )


def _settings(seen: Seen) -> Line:
    """The settings folders, and the files in the first that root would refuse a change for."""
    if not seen.guarded():
        return False, (
            "Somebody other than root could change a settings folder, so no change is made. "
            "Have the server looked at."
        )
    for name in ROOTS_FILES:
        try:
            info = (seen.etc / name).lstat()
        except FileNotFoundError:
            continue  # not every server has each of them
        if not stat.S_ISREG(info.st_mode) or info.st_uid != seen.owner or info.st_nlink != 1:
            return False, (
                f"{name} in the settings folder is not a plain file that belongs to root, so a "
                "change that needs it is refused. Have the server looked at."
            )
    return True, "Only root can change the settings folders."


def _units(seen: Seen, ours: Path) -> Line:
    for name in UNITS:
        here, there = read_regular(ours / name, MAX_FILE), read_regular(seen.units / name, MAX_FILE)
        if not there:
            return False, f"{name} is not installed. {AGAIN}"
        if here != there:
            return False, f"{name} is not this release's. {AGAIN}"
    return True, "The watcher, the service and the timer are this release's."


def _watching(seen: Seen) -> Line:
    for name, parent in UNITS.items():
        if not os.path.lexists(seen.units / f"{parent}.wants" / name):
            return False, f"{name} does not start with the server. Do step 3 of the README again."
    for name in (WATCHER, TIMER):
        if seen.control("show", "--property=ActiveState", "--value", name) != "active":
            return False, (
                f"{name} is not running. Do step 3 of the README again. If it stops again, something "
                "on the server keeps leaving requests: have the server looked at."
            )
    return True, "The watcher and the timer run, and start with the server."


def _letterbox(seen: Seen) -> Line:
    folder = seen.app / helper.REQUEST_DIR
    place = folder if folder.is_dir() else folder.parent
    if place.is_dir() and place.stat().st_uid == os.geteuid() and os.access(place, os.W_OK):
        return True, "The app can leave a request."
    return False, (
        "This account cannot leave a request where the app does. Run this as the app's account, as "
        "in step 4 of the README."
    )


def main() -> int:
    lines = look(Seen(app=APP))
    for ok, text in lines:
        sys.stdout.write(f"{'PASS' if ok else 'FAIL'}  {text}\n")
    return 0 if all(ok for ok, _text in lines) else 1


if __name__ == "__main__":
    sys.exit(main())
