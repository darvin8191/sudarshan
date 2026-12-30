#!/usr/bin/python3 -I
# sudarshan-switches: the settings helper (sudarshan/switches/README.md says what it may do).
"""Changes one SUDARSHAN setting for the owner's phone. The only code here that runs as root (D25).

    OpenAlgo (user sudarshan)      <app>/db/sudarshan-switches/request.json: which switch, which way
      -> sudarshan-switches.path   systemd sees the file and starts the service
      -> this program, once        judges it by its own list (SWITCHES), writes the setting's line,
                                   restarts the services the list names and waits until each answers;
                                   one that does not come up: the old line goes back
      -> /var/lib/sudarshan-switches/results.json   what came of it, for the page
         /var/lib/sudarshan-switches/events.jsonl   the same for Telegram (sudarshan-alerts sends it)
    sudarshan-switches.timer       after the market's close, for a change that had to wait for it

A request is a switch's name and "on" or "off". Neither ever reaches a file or a command: each is
looked up in the list here, and the setting's name, the file, the services and the health address
come from that list. No shell is started and nothing outside this server is called. The app reads
the same list for its page; the installed copy, /usr/local/sbin/sudarshan-switches, is the one
that decides. It is root's, put there once by the owner and kept at the installed release by
sudarshan-deploy. It runs on the system's own python3 with -I, so nothing in the app's folder or
its packages is ever read as code, and in the app's folder it acts as the app's account.

The parts that decide (the judge, the hours, the settings file's text) take everything as an
argument and touch nothing; ``Host`` does the reading, the writing and the asking.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import re
import secrets
import socket
import stat
import subprocess
import sys
import time
import urllib.parse
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import fcntl
    import pwd
except ImportError:  # the app reads the list on any system; this program runs on the server alone
    fcntl = pwd = None

# ---- the list ----------------------------------------------------------------------------------

OFF, ON = "off", "on"


@dataclass(frozen=True)
class Switch:
    """One feature the page may turn on and off. Every one of them ships off in the code."""

    #: The setting's name, and the settings files it is written in (FILES).
    key: str
    files: tuple[str, ...]
    #: The services that read it at their start, restarted in this order (UNITS).
    units: tuple[str, ...]
    #: A service, and the field of its /health that says the state.
    proof: tuple[str, str] | None = None
    #: What must be there before it is turned on (Host.missing).
    needs: tuple[str, ...] = ()


#: Only what reads or tells. Never anything that can send, change or cancel an order, that changes a
#: guard, a key, an address or a security setting (README, "Never on the list").
SWITCHES: dict[str, Switch] = {
    "market_alerts": Switch(
        "SUDARSHAN_MARKET_ALERTS", ("alerts",), ("alerts",), ("alerts", "market_alerts")
    ),
    "screener": Switch(
        "SUDARSHAN_SCREENER", ("screener",), ("screener",), ("screener", "screener_state.enabled")
    ),
    "screener_record": Switch("SUDARSHAN_SCREENER_RECORD", ("screener",), ("screener",)),
    "sandbox_alerts": Switch("SUDARSHAN_ORDER_ALERTS_SANDBOX", ("alerts",), ("alerts",)),
    "push": Switch("SUDARSHAN_PUSH", ("push",), ("push",), ("push", "push")),
    "watchlists": Switch("SUDARSHAN_WATCHLISTS_V2", ("app",), ("openalgo",)),
    "charts_sync": Switch("SUDARSHAN_CHARTS_SYNC", ("app",), ("openalgo",)),
    "order_flow": Switch("SUDARSHAN_ORDER_FLOW", ("app",), ("flow",), ("flow", "flow")),
    "journal": Switch(
        "SUDARSHAN_JOURNAL",
        ("app",),
        ("journal",),
        ("journal", "journal_state.enabled"),
        ("portfolio",),
    ),
    "portfolio": Switch(
        "SUDARSHAN_PORTFOLIO",
        ("app",),
        ("portfolio",),
        ("portfolio", "portfolio_state.enabled"),
        ("token",),
    ),
    "tax": Switch("SUDARSHAN_TAX", ("app",), ("portfolio", "journal"), None, ("portfolio",)),
    "insights": Switch(
        "SUDARSHAN_PORTFOLIO_INSIGHTS", ("app",), ("portfolio",), None, ("portfolio",)
    ),
    "goals": Switch("SUDARSHAN_PORTFOLIO_GOALS", ("app",), ("portfolio",), None, ("portfolio",)),
    "signals": Switch(
        "SUDARSHAN_SIGNALS",
        ("app",),
        ("signals", "journal"),
        ("signals", "signals"),
        ("letterbox",),
    ),
    "family": Switch(
        "SUDARSHAN_FAMILY",
        ("family", "alerts"),
        ("family", "alerts"),
        ("family", "family_state.enabled"),
        ("family_set_up",),
    ),
    "feed_rest": Switch(
        "SUDARSHAN_FEED_REST", ("feed",), ("feed",), ("feed", "rest.enabled"), ("token",)
    ),
}


@dataclass(frozen=True)
class Unit:
    """A service the helper may restart, and how long it may take to answer again."""

    port: int
    wait_s: float = 60.0
    #: Not restarted in market hours, whichever way a switch goes: with OpenAlgo away nobody can
    #: place or cancel an order, and a restarted feed can meet Upstox's limit on connections.
    held: bool = False


#: ``sudarshan-<name>.service``; ``openalgo`` is OpenAlgo's own unit (``Host.unit_name``).
UNITS = {
    "openalgo": Unit(5000, 180.0, held=True),
    "feed": Unit(5580, held=True),
    "alerts": Unit(5582),
    "portfolio": Unit(5583),
    "screener": Unit(5584),
    "family": Unit(5585),
    "journal": Unit(5586),
    "signals": Unit(5588),
    "push": Unit(5589),
    "flow": Unit(5590),
}

#: The settings files: ``app`` is OpenAlgo's own .env, the others are root's, readable by one group.
FILES = ("app", "alerts", "screener", "feed", "push", "family")

# ---- the judge ---------------------------------------------------------------------------------

FORMAT = 1
MAX_REQUEST = 512  # bytes; the page's own are under 160
FRESH_S = 90  # a request is good for this long
CLOCK_SLACK_S = 5
HOUR_S = 3600
MAX_CHANGES = 12  # changes in an hour
FIELDS = frozenset({"v", "id", "at", "switch", "to"})
_IDENT = re.compile(r"[0-9a-f]{32}")

#: Why nothing was done. The sentences are the app's (sudarshan/switches/words.py).
STALE, REPEATED, TOO_MANY = "stale", "repeated", "too_many"
SAME, MARKET, MARKET_RESTART = "same", "market", "market_restart"
#: What the page never writes: a note that is not whole and plain, or names what is not on the list.
UNREADABLE, UNKNOWN = "unreadable", "unknown"
ODD = frozenset({UNREADABLE, UNKNOWN})
NO_SERVICE, OVERRIDE, FILE, BUSY = "no_service", "override", "file", "busy"
#: Somebody other than root could change what this program goes by (``Host.guarded``).
FOLDER = "folder"


@dataclass(frozen=True)
class Asked:
    """What a request says. ``why`` is empty when it can be read, else why it cannot be used."""

    why: str = ""
    ident: str = ""
    switch: str = ""
    to: str = ""
    at: int = 0


def _once(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a field is given twice")
    return found


def read_request(raw: bytes) -> Asked:
    """The request in ``raw``: one JSON object on one line, exactly the five fields, plain ASCII, a
    name and a value of the list. Anything else is refused whole; nothing of it is repaired."""
    if not raw or len(raw) > MAX_REQUEST or raw[-1:] != b"\n":
        return Asked(UNREADABLE)  # nothing, too much, or cut off half way
    if any(byte < 0x20 or byte > 0x7E for byte in raw[:-1]):
        return Asked(UNREADABLE)  # a line break, a NUL or anything that is not plain text
    try:
        said = json.loads(raw, object_pairs_hook=_once)
    except (ValueError, RecursionError):
        return Asked(UNREADABLE)
    if not isinstance(said, dict) or said.keys() != FIELDS:
        return Asked(UNREADABLE)
    ident, at, switch, to = said["id"], said["at"], said["switch"], said["to"]
    if type(said["v"]) is not int or said["v"] != FORMAT or type(at) is not int:
        return Asked(UNREADABLE)
    if not (isinstance(ident, str) and _IDENT.fullmatch(ident)):
        return Asked(UNREADABLE)
    if not isinstance(switch, str) or switch not in SWITCHES or to not in (OFF, ON):
        return Asked(UNKNOWN, ident)
    return Asked("", ident, switch, to, at)


def judge(
    asked: Asked,
    *,
    now: float,
    seen: Collection[str],
    changes: Collection[float],
    market: bool,
    current: str | None,
    missing: Sequence[str],
) -> str:
    """Whether a readable request may be done now: "" when it may, else why not. ``current`` is
    the setting as the files have it (None: they do not agree), ``missing`` what turning it on
    still needs, ``changes`` when settings were changed before, ``seen`` the ids already handled."""
    if asked.why:
        return asked.why
    if not now - FRESH_S <= asked.at <= now + CLOCK_SLACK_S:
        return STALE
    if asked.ident in seen:
        return REPEATED
    if current == asked.to:
        return SAME
    if sum(1 for at in changes if now - HOUR_S < at <= now) >= MAX_CHANGES:
        return TOO_MANY
    if market:
        if asked.to == ON:
            return MARKET
        if any(UNITS[unit].held for unit in SWITCHES[asked.switch].units):
            return MARKET_RESTART
    if missing and (asked.to == ON or missing[0] in (NO_SERVICE, OVERRIDE, FOLDER)):
        return missing[0]
    return ""


# ---- market hours --------------------------------------------------------------------------------

IST = timezone(timedelta(hours=5, minutes=30), "IST")  # India keeps no daylight saving
#: Minutes before the open in which nothing is restarted any more: a change and its way back take up
#: to a quarter of an hour. On a usual day that is from 08:30, as for the deploy tool.
EARLY = 30
SESSION = (9 * 60 - EARLY, 15 * 60 + 45)  # to the 15:45 F&O close; the pre-open is at 09:00
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_WINDOW = re.compile(r"(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})", re.ASCII)


def day_file(text: str) -> dict[date, tuple[int, int] | None]:
    """The days of one of the exchange's day files, each with its own window when it gives one:
    ``2026-11-08 14:05-15:40  # Muhurat``. Read as ``sudarshan/autologin/schedule.py`` reads them."""
    days: dict[date, tuple[int, int] | None] = {}
    for line in text.split("\n"):
        words = re.findall(r"[^ \t\v\f\r]+", line.removeprefix("\ufeff").split("#", 1)[0])
        if not words or not _DATE.fullmatch(words[0]):
            continue
        try:
            day = date.fromisoformat(words[0])
        except ValueError:
            continue
        found = _WINDOW.fullmatch(words[1]) if len(words) > 1 else None
        window = None
        if found:
            h1, m1, h2, m2 = (int(part) for part in found.groups())
            start, end = h1 * 60 + m1, h2 * 60 + m2
            if m1 < 60 and m2 < 60 and start < end <= 24 * 60:
                window = (start, end)
        days[day] = window or days.get(day)
    return days


def market_spans(day: date, holidays: str, extra: str) -> list[tuple[int, int]]:
    """The market hours of ``day``, in minutes of it: 08:30 to 15:45 on a trading day. A day listed in
    the extra-days file has its own window, from half an hour before it; on a weekday that trades
    anyway, that as well."""
    listed = day_file(extra)
    usual = day.weekday() < 5 and day not in day_file(holidays)
    own = listed.get(day)
    spans = [SESSION] if usual or (day in listed and own is None) else []
    return spans if own is None else [*spans, (max(0, own[0] - EARLY), own[1])]


def in_market_hours(now: float, holidays: str, extra: str) -> bool:
    at = datetime.fromtimestamp(now, IST)
    minute = at.hour * 60 + at.minute
    return any(start <= minute < end for start, end in market_spans(at.date(), holidays, extra))


# ---- the text of a settings file ------------------------------------------------------------------

MAX_SETTINGS = 256 * 1024
TRUE, FALSE = {"1", "on", "true", "yes"}, {"0", "off", "false", "no"}
_BIND = re.compile(rb"^[ \t]*(?:export[ \t]+)?(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[ \t]*=[ \t]*(.*)$")


class Unusable(ValueError):
    """A settings file this program does not change: it is not what a settings file looks like."""


def _lines(data: bytes) -> list[bytes]:
    """The file's lines with their ends. Raises ``Unusable`` for one that cannot be changed a line
    at a time: a quote left open, or a line carried on by a backslash, takes the next line in."""
    if len(data) > MAX_SETTINGS or b"\0" in data:
        raise Unusable("not a settings file")
    lines = data.split(b"\n")
    ended = [line + b"\n" for line in lines[:-1]] + ([lines[-1]] if lines[-1] else [])
    for line in ended:
        found = _BIND.match(line.rstrip(b"\r\n"))
        value = found[3] if found else b""
        quote = value[:1]
        if quote in (b"'", b'"') and value.count(quote) < 2:
            raise Unusable("a value runs over several lines")
        if found and value.endswith(b"\\"):
            raise Unusable("a value runs over several lines")
    return ended


def _key(line: bytes) -> str:
    found = _BIND.match(line.rstrip(b"\r\n"))
    return found[2].decode("ascii") if found else ""


def read_setting(data: bytes, key: str) -> str | None:
    """``key`` as a reader of the file takes it: "on", "off", or None for anything else it says.
    A missing or empty setting is "off", which is what every switch of the list is in the code."""
    raw = b""
    for line in _lines(data):
        if _key(line) == key:
            raw = _BIND.match(line.rstrip(b"\r\n"))[3]  # the last one counts
    quote = raw[:1]
    if quote in (b"'", b'"'):
        raw = raw[1 : raw.index(quote, 1)]
    else:
        raw = re.split(rb"[ \t]#", raw, maxsplit=1)[0]
    said = raw.decode("latin-1").strip().lower()
    return ON if said in TRUE else OFF if said in FALSE or not said else None


def put_lines(data: bytes, key: str, new: Sequence[bytes]) -> tuple[bytes, list[bytes]]:
    """The file with ``new`` where ``key`` was set (at the end when it was not), and the lines taken
    out. Given back those lines, it puts the setting as it was. Every other byte stays."""
    lines = _lines(data)
    taken = [line if line.endswith(b"\n") else line + b"\n" for line in lines if _key(line) == key]
    out: list[bytes] = []
    placed = False
    for line in lines:
        if _key(line) != key:
            out.append(line)
        elif not placed:
            out.extend(new)
            placed = True
    if not placed and new:
        if out and not out[-1].endswith(b"\n"):
            out[-1] += b"\r\n" if out[0].endswith(b"\r\n") else b"\n"
        out.extend(new)
    return b"".join(out), taken


def setting_line(data: bytes, key: str, to: str) -> bytes:
    """The one form a setting is written in, with the file's own line ends."""
    if to not in (OFF, ON):
        raise ValueError("a switch is on or off")
    end = b"\r\n" if data.split(b"\n", 1)[0].endswith(b"\r") else b"\n"
    return f"{key}='{to}'".encode("ascii") + end


# ---- the server ------------------------------------------------------------------------------------

REQUEST_DIR = "db/sudarshan-switches"
REQUEST_NAME = "request.json"
KEEP_RESULTS = 30
KEEP_SEEN = 200
KEEP_EVENTS = 200
MAX_BODY = 1 << 20
NAME = "sudarshan-switches"
SYSTEMCTL = "/usr/bin/systemctl"
#: The record of a change while it runs, with its way back, and of one that waits for the close.
CUT_OFF, WAITING = "undo.json", "waiting.json"
#: How often a change that was cut off is tried before the owner is told that it went wrong.
MAX_TRIES = 3
#: Where a service of SUDARSHAN reads settings of its own that win over OpenAlgo's .env (its unit's
#: EnvironmentFile): a line there would make a change in .env do nothing.
OWN_FILE = {"journal": "journal.env", "portfolio": "portfolio.env"}


class _Timed(socket.socket):
    """A connection that is given up at one moment, however slowly its answer drips in."""

    until = 0.0

    def recv_into(self, *words: Any) -> int:
        left = self.until - time.monotonic()
        if left <= 0:
            raise TimeoutError("the answer took too long")
        self.settimeout(left)
        return super().recv_into(*words)


def http_get(url: str, timeout: float = 3.0) -> tuple[int, bytes] | None:
    """One GET on this server: (status, body), or None when the whole answer, headers and body, was
    not there within ``timeout``. No proxy is asked and no redirect is followed."""
    at = urllib.parse.urlsplit(url)
    try:
        with _Timed(socket.AF_INET, socket.SOCK_STREAM) as line:
            line.until = time.monotonic() + timeout
            line.settimeout(timeout)
            line.connect((at.hostname, at.port))
            asking = http.client.HTTPConnection(at.hostname, at.port)
            asking.sock = line
            asking.request("GET", at.path, headers={"Connection": "close", "User-Agent": NAME})
            with asking.getresponse() as answer:
                return answer.status, answer.read(MAX_BODY)
    except (OSError, ValueError, http.client.HTTPException):
        return None


def systemctl(*words: str) -> str | None:
    """What ``systemctl`` with these words prints; None when it says no, or could not run or end."""
    try:
        done = subprocess.run(
            [SYSTEMCTL, *words],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            timeout=240 if words[0] == "restart" else 20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("ascii", errors="replace").strip() if done.returncode == 0 else None


def boot_id() -> str:
    """This start of the server, by its own name for it; "" when it gives none."""
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        return ""


def say(text: str) -> None:
    """One line in the system's journal: a switch's name, a way and an outcome, never a setting."""
    sys.stdout.write(f"{text}\n")
    sys.stdout.flush()


def _field(document: Any, path: str) -> str | None:
    """The state a health document gives at ``path``: "on", "off" or None. A TRINETRA reader that is
    switched on and waits for its set-up says ``not_set_up``: the switch itself is on."""
    for name in path.split("."):
        document = document.get(name) if isinstance(document, dict) else None
    if document is True or document in (ON, "not_set_up"):
        return ON
    return OFF if document is False or document == OFF else None


@dataclass
class Host:
    """The server: its folders, its accounts, its services. A test gives it folders of its own."""

    app: Path = Path("/opt/sudarshan/apps/openalgo")
    etc: Path = Path("/etc/sudarshan")
    family_etc: Path = Path("/etc/sudarshan-family")
    state: Path = Path("/var/lib/sudarshan-switches")
    units: Path = Path("/etc/systemd/system")
    deploy_lock: Path = Path("/var/lib/sudarshan/deploy.lock")
    account: str = "sudarshan"
    family_account: str = "sudarshan-family"
    #: Who owns the settings folders: root.
    owner: int = 0
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    monotonic: Callable[[], float] = time.monotonic
    ask: Callable[[str], tuple[int, bytes] | None] = http_get
    control: Callable[..., str | None] = systemctl
    boot: Callable[[], str] = boot_id
    #: How often a restarted service is asked, and how long it must keep answering to count as up.
    poll_s: float = 1.0
    settle_s: float = 3.0
    #: How long a service that answers may take to say the new state.
    proof_s: float = 25.0
    _openalgo: str | None = field(default=None, repr=False)

    # -- accounts ------------------------------------------------------------------------------

    @contextlib.contextmanager
    def as_app(self) -> Iterator[None]:
        """Act as the app's account: its folder is its own to plant links in, so root opens, writes
        and removes nothing there by a path. Nothing to change when this already runs as it."""
        who = pwd.getpwnam(self.account)
        if os.geteuid() == who.pw_uid:
            yield
            return
        groups, gid = os.getgroups(), os.getegid()
        os.setgroups([who.pw_gid])
        os.setegid(who.pw_gid)
        os.seteuid(who.pw_uid)
        try:
            yield
        finally:
            os.seteuid(0)
            os.setegid(gid)
            os.setgroups(groups)

    # -- the request ---------------------------------------------------------------------------

    def take(self) -> bytes | None:
        """The request's bytes, and the request gone: None when there is none (the app took it back,
        or never wrote one). It is renamed first, so of the app and this program only one gets it,
        and whatever sits there (a link, a folder, a pipe) can never start this service again."""
        folder = self.app / REQUEST_DIR
        with self.as_app():
            for left in folder.glob(".taken-*"):  # by a run that was killed
                self._discard(left)
            mine = folder / f".taken-{secrets.token_hex(8)}"
            try:
                os.rename(folder / REQUEST_NAME, mine)
            except FileNotFoundError:
                return None
            except OSError as trouble:  # the folder is the app's: it can close it to itself
                say(f"switches: the request could not be taken: {trouble.strerror}")
                return None
            try:
                return self._plain(mine, MAX_REQUEST + 1) or b""
            finally:
                self._discard(mine)

    @staticmethod
    def _discard(path: Path) -> None:
        with contextlib.suppress(OSError):
            if path.is_dir() and not path.is_symlink():
                path.rmdir()
            else:
                path.unlink()

    @staticmethod
    def _plain(path: Path, limit: int) -> bytes | None:
        """At most ``limit`` bytes of a plain file of this account's own that has no second name;
        None for anything else. Never waits on a pipe and never follows a link."""
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC
        try:
            fd = os.open(path, flags)
        except OSError:
            return None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1:
                return None
            data = b""
            while len(data) < limit and (part := os.read(fd, limit - len(data))):
                data += part
            return data
        except OSError:
            return None
        finally:
            os.close(fd)

    # -- the settings files --------------------------------------------------------------------

    def guarded(self) -> bool:
        """Whether only root can change what this program goes by: the two folders of settings files,
        and in the first the day files and the name of OpenAlgo's unit. When not, nothing is done."""
        for folder in (self.etc, self.family_etc):
            try:
                info = folder.lstat()
            except FileNotFoundError:
                continue  # no family view on this server
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != self.owner or info.st_mode & 0o022:
                return False
        try:
            self.unit_name("openalgo")
        except Unusable:
            return False
        return True

    def own_text(self, name: str) -> str:
        """A file of root's in the settings folder, "" when it is not there. Raises ``Unusable`` for
        one that is not plain: a link, or somebody else's."""
        path = self.etc / name
        data = self._plain(path, MAX_SETTINGS + 1)
        if data is None and os.path.lexists(path):
            raise Unusable(f"{name}: not a plain file of root's")
        return (data or b"").decode("utf-8", errors="replace")

    def file_path(self, name: str) -> Path:
        if name == "app":
            return self.app / ".env"
        return self.family_etc / "family.env" if name == "family" else self.etc / f"{name}.env"

    def read_file(self, name: str) -> bytes:
        """A settings file's bytes; empty for one of root's that is not there yet. Raises
        ``Unusable`` for anything that is not a plain file of its owner's."""
        path = self.file_path(name)
        with self.as_app() if name == "app" else contextlib.nullcontext():
            data = self._plain(path, MAX_SETTINGS + 1)
            if data is None:
                if name == "app" or os.path.lexists(path) or not path.parent.is_dir():
                    raise Unusable(f"{name}: not a plain settings file")
                return b""
            return data

    def write_file(self, name: str, data: bytes) -> None:
        """The settings file replaced whole: written beside it, on the disk, then renamed over it. The
        app's own keeps its mode and is written as the app's account. One of root's stays root's,
        with the group it has and never open to more than that group may read (mode 640): one the
        owner closed further stays so."""
        path = self.file_path(name)
        with self.as_app() if name == "app" else contextlib.nullcontext():
            info = path.lstat() if name == "app" or os.path.lexists(path) else None
            if info is not None and not stat.S_ISREG(info.st_mode):
                raise Unusable(f"{name}: not a plain settings file")
            mode = 0o640 if info is None else stat.S_IMODE(info.st_mode)
            beside = path.with_name(f".{path.name}.{secrets.token_hex(8)}.switches")
            fd = os.open(beside, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                with os.fdopen(fd, "wb") as handle:
                    if name != "app" and os.geteuid() == 0:
                        reader = self.family_account if name == "family" else self.account
                        os.fchown(fd, 0, info.st_gid if info else pwd.getpwnam(reader).pw_gid)
                    os.fchmod(fd, mode if name == "app" else mode & 0o640)
                    handle.write(data)
                    handle.flush()
                    os.fsync(fd)
                os.replace(beside, path)
            except BaseException:
                self._discard(beside)
                raise
            self._sync(path.parent)

    def sweep(self) -> None:
        """Take away what a killed run left beside a settings file: a whole copy of it."""
        for name in FILES:
            path = self.file_path(name)
            with self.as_app() if name == "app" else contextlib.nullcontext():
                for left in path.parent.glob(f".{path.name}.*.switches"):
                    self._discard(left)

    @staticmethod
    def _sync(folder: Path) -> None:
        with contextlib.suppress(OSError):
            fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def current(self, switch: str) -> str | None:
        """The switch as its files have it; None when one says something else than on or off, or two
        do not agree (a change by hand of one of them): either way may then be asked for."""
        said = {
            read_setting(self.read_file(name), SWITCHES[switch].key)
            for name in SWITCHES[switch].files
        }
        return said.pop() if len(said) == 1 else None

    # -- what must be there --------------------------------------------------------------------

    def missing(self, switch: str) -> list[str]:
        """What stands in the way: folders that are not root's alone, a service that is not installed
        or not started with the server, a line of a service's own file that would win, and what
        turning it on needs first."""
        if not self.guarded():
            return [FOLDER]
        entry, out = SWITCHES[switch], []
        for unit in entry.units:
            if unit != "openalgo" and not (
                (self.units / self.unit_name(unit)).is_file()
                and os.path.lexists(self.units / "multi-user.target.wants" / self.unit_name(unit))
            ):
                out.append(NO_SERVICE)
                break
        for unit in entry.units:
            own = self.etc / OWN_FILE[unit] if unit in OWN_FILE else None
            if own is not None and "app" in entry.files and os.path.lexists(own):
                if any(
                    _key(line) == entry.key
                    for line in _lines(self._plain(own, MAX_SETTINGS + 1) or b"")
                ):
                    out.append(OVERRIDE)
                    break
        for need in entry.needs:
            try:
                if not self.has(need):
                    out.append(need)
            except (OSError, Unusable):
                out.append(need)
        return out

    def has(self, need: str) -> bool:
        """Whether what a switch needs first is there (``Switch.needs``)."""
        if need == "token":
            return (self.etc / "upstox_analytics_token").stat().st_size > 0
        if need == "letterbox":
            return (self.etc / "signals.env").is_file()
        if need == "family_set_up":
            return (self.family_etc / "provisioned").is_file()
        return self.current(need) == ON  # another switch, on

    def day_files(self) -> tuple[str, str]:
        """The exchange's holidays and its extra days, as every service here reads them. With no file
        only weekends are closed; one that is not plain raises ``Unusable``."""
        return self.own_text("nse_holidays.txt"), self.own_text("nse_extra_trading_days.txt")

    def market_open(self) -> bool:
        return in_market_hours(self.clock(), *self.day_files())

    # -- the services --------------------------------------------------------------------------

    def unit_name(self, unit: str) -> str:
        """A service's unit. OpenAlgo's is the one the deploy tool restarts, by the same file of root's;
        raises ``Unusable`` when that file is not plain."""
        if unit != "openalgo":
            return f"sudarshan-{unit}.service"
        if self._openalgo is None:
            found = re.findall(
                r"^SERVICE=(['\"]?)([A-Za-z0-9][A-Za-z0-9_.@-]*)\1\s*$",
                self.own_text("deploy.env"),
                re.M,
            )
            name = found[-1][1].removesuffix(".service") if found else "openalgo"
            self._openalgo = f"{name}.service"
        return self._openalgo

    def restart(self, units: Sequence[str]) -> bool:
        """Every one of them restarted, in order; False when systemd could not do one."""
        done = [self.control("restart", self.unit_name(unit)) is not None for unit in units]
        return all(done)

    def doing(self, unit: str) -> str | None:
        """What systemd says of a service: active, inactive, activating, failed, ..."""
        return self.control("show", "--property=ActiveState", "--value", self.unit_name(unit))

    def answers(self, unit: str) -> dict | None:
        """A service that is up: its health document (an empty one for OpenAlgo), else None."""
        if self.doing(unit) != "active":
            return None
        port = UNITS[unit].port
        got = self.ask(f"http://127.0.0.1:{port}/{'' if unit == 'openalgo' else 'health'}")
        if got is None:
            return None
        if unit == "openalgo":
            return {} if got[0] in (200, 302) else None
        try:
            document = json.loads(got[1]) if got[0] == 200 else None
        except (ValueError, RecursionError):
            return None
        return document if isinstance(document, dict) else None

    def fine(self, unit: str, to: str) -> bool:
        """Whether a service is as it should be: up and answering, or, with a feature just turned
        off, ended by itself (the alerts service does when nothing is left for it to do)."""
        return self.answers(unit) is not None or (to == OFF and self.doing(unit) == "inactive")

    def comes_up(self, unit: str, to: str) -> bool:
        """Whether a restarted service is fine within its time and still is a moment later."""
        until = self.monotonic() + UNITS[unit].wait_s
        while True:
            if self.fine(unit, to):
                self.sleep(self.settle_s)
                if self.fine(unit, to):
                    return True
            if self.doing(unit) == "failed" or self.monotonic() >= until:
                return False  # systemd has given it up, or its time is over
            self.sleep(self.poll_s)

    def says(self, switch: str, to: str) -> bool:
        """Whether the service that has a word for it says the switch is ``to`` now."""
        proof = SWITCHES[switch].proof
        if proof is None:
            return True
        until = self.monotonic() + self.proof_s
        while _field(self.answers(proof[0]), proof[1]) != to:
            if to == OFF and self.doing(proof[0]) == "inactive":
                return True
            if self.monotonic() >= until:
                return False
            self.sleep(self.poll_s)
        return True

    # -- its own records -----------------------------------------------------------------------

    def keep(self, name: str, document: Any, mode: int = 0o640) -> None:
        """One of its own files, replaced whole. Mode 640: the app reads it; 600: root only."""
        path = self.state / name
        path.parent.mkdir(mode=0o700, exist_ok=True)
        beside = path.with_name(f".{path.name}.new")
        data = document if isinstance(document, bytes) else json.dumps(document).encode() + b"\n"
        fd = os.open(beside, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as handle:
            os.fchmod(fd, mode)
            handle.write(data)
            handle.flush()
            os.fsync(fd)
        os.replace(beside, path)
        self._sync(path.parent)

    def kept(self, name: str) -> Any:
        """One of its own files, or None when it is not there or not whole."""
        try:
            return json.loads((self.state / name).read_bytes())
        except (OSError, ValueError, RecursionError):
            return None

    def forget(self, name: str) -> None:
        (self.state / name).unlink(missing_ok=True)

    def ledger(self) -> tuple[list[str], list[float]]:
        """The ids of the requests seen, and when settings were changed in the last hour."""
        found = self.kept("ledger.json")
        lists = [
            found.get(name) if isinstance(found, dict) else None for name in ("seen", "changes")
        ]
        seen, changes = (one if isinstance(one, list) else [] for one in lists)
        return (
            [one for one in seen if isinstance(one, str)],
            [one for one in changes if isinstance(one, int | float)],
        )

    def note_ledger(self, *, seen: str = "", changed: float | None = None) -> None:
        ids, changes = self.ledger()
        if seen:
            ids.append(seen)
        if changed is not None:
            changes = [at for at in changes if changed - HOUR_S < at <= changed] + [changed]
        self.keep("ledger.json", {"seen": ids[-KEEP_SEEN:], "changes": changes}, 0o600)

    def answer(self, asked: Asked, outcome: str, why: str = "") -> None:
        """What came of a request, for the page and for Telegram. A refusal is told on the page
        alone, except one the page could never have asked for: that is told to the owner. That a
        change waits for the close is told too, and gives way to what comes of it."""
        now = int(self.clock())
        said = {"id": asked.ident, "switch": asked.switch, "to": asked.to, "outcome": outcome,
                "why": why, "asked_at": asked.at, "at": now}  # fmt: skip
        found = self.kept("results.json")
        before = found.get("results") if isinstance(found, dict) else None
        waited = {"id": asked.ident, "outcome": "waits"}
        before = [one for one in (before if isinstance(before, list) else [])
                  if not (isinstance(one, dict) and one.items() >= waited.items())]  # fmt: skip
        self.keep("results.json", {"v": FORMAT, "results": [said, *before][:KEEP_RESULTS]})
        self.forget("now.json")
        say(f"switches: {asked.switch or 'a request'} {asked.to}: {outcome} {why}".rstrip())
        if outcome == "waits":
            self.tell("switch_waits", f"switch-waits-{asked.ident}", now, asked, why)
        elif outcome in ("done", "put_back", "failed"):
            self.tell(f"switch_{outcome}", f"switch-{asked.ident}", now, asked, why)
        elif why in ODD:
            self.tell("switch_odd", f"switch-odd-{now // (12 * HOUR_S)}", now, asked, why)

    def tell(self, kind: str, ident: str, now: int, asked: Asked, why: str) -> None:
        """One line in the notice file sudarshan-alerts reads (sudarshan/ops/events.py has the
        format; a line's id is told once). A notice that cannot be written never stops a change."""
        path = self.state / "events.jsonl"
        try:
            old = path.read_bytes() if path.exists() else b""
            lines = [
                line for line in old.split(b"\n") if line.startswith(b"{") and line.endswith(b"}")
            ]
            if any(f'"id": "{ident}"'.encode() in line for line in lines):
                return
            line = {"v": "1", "id": ident, "src": "switches", "kind": kind, "at": str(now),
                    "run": ident, "switch": asked.switch, "to": asked.to, "why": why}  # fmt: skip
            lines.append(json.dumps(line).encode())
            self.keep("events.jsonl", b"\n".join(lines[-KEEP_EVENTS:]) + b"\n")
        except (OSError, ValueError):
            say("switches: the notice for Telegram could not be written")

    # -- one run -------------------------------------------------------------------------------

    @contextlib.contextmanager
    def locked(self, path: Path, *, make: bool) -> Iterator[bool]:
        """Hold ``path`` alone while the block runs: False when another holds it, or, for a lock
        that is not this program's to make, when it is there and cannot be opened."""
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | (os.O_CREAT if make else 0)
        try:
            fd = os.open(path, flags, 0o600)
        except FileNotFoundError:
            yield True  # no deploy tool on this server, so nothing to keep out of the way of
            return
        except OSError:
            yield False
            return
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                yield False
                return
            yield True
        finally:
            os.close(fd)

    def run(self) -> bool:
        """What systemd starts: finish what was cut off, then the one request that waits, if any.
        False when an install was in the way of finishing: it is to be started again soon."""
        with self.locked(self.state / "lock", make=True) as alone:
            if not alone:
                return True  # another run is at work: it takes the next request too
            self.sweep()
            with self.locked(self.deploy_lock, make=False) as free:
                guarded = self.guarded()
                if free and guarded:
                    self.finish()
                raw = self.take()
                if raw is not None:
                    self.handle(raw, free=free and self.kept(CUT_OFF) is None)
            self.keep(
                "state.json",
                {"v": FORMAT, "at": int(self.clock()),
                 "switches": {name: [OFF, ON] for name in SWITCHES}},
            )  # fmt: skip
            return free or not guarded or self.kept(CUT_OFF) is None

    def handle(self, raw: bytes, *, free: bool) -> None:
        """One request, to its answer. Whatever goes wrong, there is one."""
        asked = read_request(raw)
        seen, changes = self.ledger()
        try:
            why, current, missing = asked.why, None, []
            if not why:
                current, missing = self.current(asked.switch), self.missing(asked.switch)
                why = judge(asked, now=self.clock(), seen=seen, changes=changes,
                            market=self.market_open(), current=current, missing=missing)  # fmt: skip
        except (Unusable, OSError, KeyError):
            why = FILE
        if asked.ident and asked.ident not in seen:
            self.note_ledger(seen=asked.ident)
        if not why and not free:
            why = BUSY  # an install, or the nightly backup's upload
        if why:
            self.answer(asked, "same" if why == SAME else "refused", why)
            return
        self.change(asked)

    def stage(self, asked: Asked, step: str) -> None:
        """What runs now, for the page. One that cannot be written holds nothing up."""
        with contextlib.suppress(OSError):
            self.keep("now.json", {"id": asked.ident, "switch": asked.switch, "to": asked.to,
                                   "step": step, "at": int(self.clock())})  # fmt: skip

    def change(self, asked: Asked) -> None:
        """The line written, the services restarted and asked; the old line back when one of them
        does not come up or does not say the new state."""
        entry = SWITCHES[asked.switch]
        self.stage(asked, "saving")
        try:
            old = {}
            for name in entry.files:
                data = self.read_file(name)
                taken = put_lines(data, entry.key, [])[1]
                old[name] = [line.decode("latin-1") for line in taken]
                self.keep(f"before/{name}.env", data, 0o600)
        except (Unusable, OSError, KeyError):
            self.answer(asked, "refused", FILE)
            return
        self.note_ledger(changed=self.clock())
        undo = {
            "id": asked.ident,
            "switch": asked.switch,
            "to": asked.to,
            "at": asked.at,
            "old": old,
            "boot": self.boot(),
        }
        self.keep(CUT_OFF, undo, 0o600)  # before the first write: the way back is on the disk
        try:
            for name in entry.files:
                data = self.read_file(name)  # again: OpenAlgo may have saved another line meanwhile
                line = setting_line(data, entry.key, asked.to)
                self.write_file(name, put_lines(data, entry.key, [line])[0])
        except (Unusable, OSError, KeyError):
            self.put_back(asked, old, FILE)
            return
        self.stage(asked, "restarting")
        restarted = self.restart(entry.units)
        with contextlib.suppress(OSError):
            self.keep(CUT_OFF, undo | {"restarted": restarted}, 0o600)
        self.stage(asked, "checking")
        why = self.trouble(asked) if restarted else "down"
        if why:
            self.put_back(asked, old, why)
            return
        self.forget(CUT_OFF)
        self.answer(asked, "done")

    def trouble(self, asked: Asked) -> str:
        """Why a change does not stand: "down" or "unsaid"; "" when it does."""
        if not all(self.comes_up(unit, asked.to) for unit in SWITCHES[asked.switch].units):
            return "down"
        return "" if self.says(asked.switch, asked.to) else "unsaid"

    def put_back(self, asked: Asked, old: dict[str, list[str]], why: str) -> None:
        """The setting as it was, and the services on it again."""
        entry = SWITCHES[asked.switch]
        self.stage(asked, "putting_back")
        written = True
        for name in entry.files:
            lines = [line.encode("latin-1") for line in old.get(name) or []]
            try:
                self.write_file(name, put_lines(self.read_file(name), entry.key, lines)[0])
            except (Unusable, OSError, KeyError):
                written = False
        restarted = self.restart(entry.units)
        was = OFF if asked.to == ON else ON
        up = restarted and all(self.comes_up(unit, was) for unit in entry.units)
        self.forget(CUT_OFF)
        self.answer(asked, "put_back" if written and up else "failed", why)

    def finish(self) -> None:
        """What was cut off: the last change, then one that waited for the market's close."""
        self.recover()
        if (self.state / WAITING).exists() and self.closed():
            os.replace(self.state / WAITING, self.state / CUT_OFF)
            self.recover()

    def closed(self) -> bool:
        """Whether the market is surely closed: day files that cannot be read say nothing."""
        try:
            return not self.market_open()
        except Unusable:
            return False

    def recover(self) -> None:
        """A change that a power cut, a stop or a kill cut off: it stands when its services have started
        on it since, came up and say so, else the old line goes back. In market hours nothing that is
        held then is restarted for it: its record waits for the close. Told either way."""
        undo = self.kept(CUT_OFF)
        if undo is None:
            return
        try:
            asked = Asked("", undo["id"], undo["switch"], undo["to"], int(undo["at"]))
            entry = SWITCHES[asked.switch]
            old = {name: list(undo["old"][name]) for name in entry.files}
            tries = int(undo.get("tries", 0)) + 1
        except (KeyError, TypeError, ValueError, AttributeError):
            say(
                "switches: the record of a change that was cut off cannot be read; nothing is undone"
            )
            self.forget(CUT_OFF)
            return
        self.keep(CUT_OFF, undo | {"tries": tries}, 0o600)  # a try that is not counted is not made
        if tries > MAX_TRIES:
            self.forget(CUT_OFF)
            self.answer(asked, "failed", "cut_off")
            return
        say(f"switches: {asked.switch} {asked.to}: was cut off; finishing it")
        later = any(UNITS[unit].held for unit in entry.units) and not self.closed()
        self.stage(asked, "checking")
        stands = False
        with contextlib.suppress(Unusable, OSError):
            stands = self.current(asked.switch) == asked.to
            if stands and not undo.get("restarted") and undo.get("boot") == self.boot():
                stands = not later and self.restart(entry.units)  # they still ran on the old line
            stands = stands and not self.trouble(asked)
        if stands:
            self.forget(CUT_OFF)
            self.answer(asked, "done", "cut_off")
        elif later:
            self.keep(WAITING, undo | {"tries": 0}, 0o600)
            self.forget(CUT_OFF)
            self.answer(asked, "waits", "cut_off")
        else:
            self.put_back(asked, old, "cut_off")


def main() -> int:
    if len(sys.argv) > 1:
        sys.stderr.write(
            "sudarshan-switches takes no words: systemd starts it when the app asks.\n"
        )
        return 2
    if os.geteuid() != 0:
        sys.stderr.write("sudarshan-switches is started by systemd, as root.\n")
        return 2
    os.umask(0o027)
    try:
        return (
            0 if Host().run() else 1
        )  # 1: systemd starts it again in a moment (the unit's Restart=)
    except (
        OSError
    ) as trouble:  # a full disk, say: a change it cut off is finished at that next start
        say(f"switches: ended early: {trouble.strerror}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
