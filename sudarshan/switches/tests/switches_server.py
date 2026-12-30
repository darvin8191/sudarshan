"""A pretend server for the switches' tests: folders of the test's own, services that read their
settings files when they are restarted (as systemd and dotenv read them), and a clock that a wait
moves. ``Server.host`` is root's helper on it; nothing here is a real service, account or lock."""

from __future__ import annotations

import io
import json
import os
import pwd
from pathlib import Path

from dotenv import dotenv_values

from sudarshan.switches import state
from sudarshan.switches.root import helper

#: Monday 28 Dec 2026, 20:00 in India: no market.
EVENING = 1_798_468_200.0
#: The same Monday, 11:00.
MARKET = EVENING - 9 * 3600
ME = pwd.getpwuid(os.geteuid()).pw_name
#: Which settings files each service reads at its start, the later winning, as on the server.
READS = {
    "openalgo": ("app",),
    "alerts": ("alerts",),
    "screener": ("app", "screener"),
    "feed": ("feed",),
    "push": ("push",),
    "family": ("family",),
    "portfolio": ("app",),
    "journal": ("app",),
    "signals": ("app",),
    "flow": ("app",),
}


class PowerCut(BaseException):
    """Raised where a run is killed: nothing after it happens."""


class Server:
    def __init__(self, tmp_path: Path, now: float = EVENING):
        self.now = now
        self.root = tmp_path
        for name in ("app/db", "etc", "family_etc", "state", "units/multi-user.target.wants"):
            (tmp_path / name).mkdir(parents=True)
        self.app, self.etc, self.state = tmp_path / "app", tmp_path / "etc", tmp_path / "state"
        #: The family's folder as the app sees it: there, and closed to it.
        self.closed_to_the_app = tmp_path / "family_etc_from_outside"
        self.closed_to_the_app.mkdir()
        for folder in (self.etc, tmp_path / "family_etc", self.closed_to_the_app):
            folder.chmod(0o750)  # as the deploy tool and the family's set-up make them
        self.asks = self.app / helper.REQUEST_DIR
        self.asks.mkdir(mode=0o700)
        self.lock = tmp_path / "deploy.lock"
        self.lock.write_text("")
        (self.app / ".env").write_text("API_KEY_PEPPER = 'a-secret'\nSUDARSHAN_PORTFOLIO='on'\n")
        (self.app / ".env").chmod(0o600)
        (self.etc / "alerts.env").write_text("SUDARSHAN_MARKET_ALERTS='off'\n")
        (self.etc / "deploy.env").write_text(
            'REPO="https://github.com/example/sudarshan"\nSERVICE="openalgo"\nSVC_USER=y\n'
        )
        self.tag = tmp_path / "deployed_tag"
        self.tag.write_text("v0.27.0\n")
        (self.etc / "upstox_analytics_token").write_text("not-a-token\n")
        (self.etc / "signals.env").write_text("SUDARSHAN_SIGNALS_PUBLISHER_UID=1\n")
        (tmp_path / "family_etc" / "provisioned").write_text("the family check passed\n")
        (tmp_path / "family_etc" / "family.env").write_text("SUDARSHAN_FAMILY='off'\n")
        for unit in helper.UNITS:
            name = "openalgo.service" if unit == "openalgo" else f"sudarshan-{unit}.service"
            (tmp_path / "units" / name).write_text("[Service]\n")
            (tmp_path / "units" / "multi-user.target.wants" / name).symlink_to(f"../{name}")
        self.up = dict.fromkeys(helper.UNITS, True)  # answering
        self.env: dict[str, dict[str, str]] = {}  # what each service read at its last start
        self.log: list[str] = []  # every restart, in order
        self.broken: set[str] = set()  # services that do not come up with a switch on
        self.deaf: set[str] = set()  # services that come up and do not take the switch
        self.dead: set[str] = set()  # services that never come up again
        self.ends: set[str] = set()  # services that end by themselves when there is nothing to do
        self.gives_up: set[str] = set()  # services systemd does not start again (exit status 2)
        self.at_restart = lambda unit: None
        self.boots = "the first boot"
        self.watching: bool | None = True  # what systemd says of the watcher
        for unit in helper.UNITS:
            self._start(unit)
        self.host = helper.Host(
            app=self.app, etc=self.etc, family_etc=tmp_path / "family_etc", state=self.state,
            units=tmp_path / "units", deploy_lock=self.lock, account=ME, family_account=ME,
            owner=os.geteuid(), clock=lambda: self.now, sleep=self._wait,
            monotonic=lambda: self.now, ask=self._ask, control=self._control,
            boot=lambda: self.boots,
        )  # fmt: skip

    # -- the app's side ------------------------------------------------------------------------

    def install(self) -> None:
        """The owner's one-time install, and a release with every service."""
        (self.root / "units" / state.WATCHER).write_text("[Path]\n")
        (self.root / "units" / "multi-user.target.wants" / state.WATCHER).symlink_to(
            f"../{state.WATCHER}"
        )
        self.host.run()  # the service's first start says which switches the program knows
        self.release()

    def release(self) -> None:
        folder = self.app / "sudarshan" / "ops" / "systemd"
        folder.mkdir(parents=True)
        for unit in helper.UNITS:
            (folder / f"sudarshan-{unit}.service").write_text("[Service]\n")

    def seen(self) -> state.Seen:
        """The server as one request of the app sees it."""
        return state.Seen(
            app=self.app, etc=self.etc, family_etc=self.closed_to_the_app, state=self.state,
            units=self.root / "units", family_account=ME, owner=os.geteuid(),
            clock=lambda: self.now, watched=lambda: self.watching, tag_file=self.tag,
        )  # fmt: skip

    # -- the services --------------------------------------------------------------------------

    def settings(self, unit: str) -> dict[str, str]:
        found: dict[str, str] = {}
        for name in READS[unit]:
            path = self.host.file_path(name) if hasattr(self, "host") else None
            path = path or {
                "app": self.app / ".env",
                "family": self.root / "family_etc/family.env",
            }.get(name, self.etc / f"{name}.env")
            if path.exists():
                found |= {
                    k: v or ""
                    for k, v in dotenv_values(stream=io.StringIO(path.read_text())).items()
                }
        return found

    def _start(self, unit: str) -> None:
        self.env[unit] = self.settings(unit)
        on = [entry.key for entry in helper.SWITCHES.values() if unit in entry.units
              and self.env[unit].get(entry.key) == "on"]  # fmt: skip
        self.up[unit] = unit not in self.dead and not (unit in self.broken and on)

    def _wait(self, seconds: float) -> None:
        self.now += seconds

    def _control(self, *words: str) -> str | None:
        unit = words[-1].removesuffix(".service").removeprefix("sudarshan-")
        if words[0] == "restart":
            self.log.append(unit)
            self.at_restart(unit)
            self._start(unit)
            return ""
        assert words[:3] == ("show", "--property=ActiveState", "--value"), words
        if unit in self.ends and self.env[unit].get("SUDARSHAN_MARKET_ALERTS") != "on":
            return "inactive"
        return "active" if self.up[unit] else "failed" if unit in self.gives_up else "activating"

    def _ask(self, url: str) -> tuple[int, bytes] | None:
        (unit,) = [u for u, known in helper.UNITS.items() if f":{known.port}/" in url]
        assert url == f"http://127.0.0.1:{helper.UNITS[unit].port}/" + (
            "" if unit == "openalgo" else "health"
        )
        if not self.up[unit]:
            return None
        if unit == "openalgo":
            return 302, b""
        return 200, json.dumps(self.health(unit)).encode()

    def health(self, unit: str) -> dict:
        said = self.env[unit] if unit not in self.deaf else {}
        on = {entry.key: said.get(entry.key) == "on" for entry in helper.SWITCHES.values()}
        word = {key: "on" if value else "off" for key, value in on.items()}
        return {
            "alerts": {"market_alerts": word["SUDARSHAN_MARKET_ALERTS"], "state": "idle"},
            "screener": {"screener_state": {"enabled": on["SUDARSHAN_SCREENER"]}},
            "feed": {"rest": {"enabled": on["SUDARSHAN_FEED_REST"]}},
            "push": {"push": word["SUDARSHAN_PUSH"]},
            "family": {"family_state": {"enabled": on["SUDARSHAN_FAMILY"]}},
            "portfolio": {"portfolio_state": {"enabled": on["SUDARSHAN_PORTFOLIO"]}},
            "journal": {"journal_state": {"enabled": on["SUDARSHAN_JOURNAL"]}},
            "signals": {"signals": word["SUDARSHAN_SIGNALS"]},
            "flow": {"flow": word["SUDARSHAN_ORDER_FLOW"]},
        }[unit]

    def boot(self) -> None:
        """A power cut and a start: every service starts on what its files say."""
        self.boots += " and the next"
        for unit in helper.UNITS:
            self._start(unit)

    # -- the note ------------------------------------------------------------------------------

    def note(self, switch: str, to: str, ident: str = "ab" * 16, at: float | None = None) -> bytes:
        said = {"v": 1, "id": ident, "at": int(self.now if at is None else at), "switch": switch,
                "to": to}  # fmt: skip
        return json.dumps(said).encode() + b"\n"

    def leave(self, raw: bytes) -> None:
        (self.asks / helper.REQUEST_NAME).write_bytes(raw)

    def ask_for(self, switch: str, to: str, **over) -> dict:
        """A note left and the helper run once, as systemd would: its newest answer."""
        self.leave(self.note(switch, to, **over))
        self.host._openalgo = None  # each start is a new process, which remembers nothing
        self.host.run()
        return self.answers()[0]

    def cut_off(self, switch: str, to: str, *, after_restart: bool = False, **over) -> None:
        """A change killed while its services restart: before the first has, or after all have."""
        last = helper.SWITCHES[switch].units[-1]

        def kill(unit: str) -> None:
            if not after_restart:
                raise PowerCut
            if unit == last:
                self._start(unit)
                self.host.keep = stop  # killed with the restarts done and noted

        keep = self.host.keep

        def stop(name: str, *rest) -> None:
            if name == "now.json":
                self.host.keep = keep
                raise PowerCut
            keep(name, *rest)

        self.at_restart = kill
        try:
            self.ask_for(switch, to, **over)
        except PowerCut:
            pass
        else:
            raise AssertionError("it was not cut off")
        finally:
            self.at_restart, self.host.keep = lambda unit: None, keep
        self.log.clear()

    # -- what is left behind ---------------------------------------------------------------------

    def answers(self) -> list[dict]:
        path = self.state / "results.json"
        return json.loads(path.read_text())["results"] if path.exists() else []

    def told(self) -> list[dict]:
        path = self.state / "events.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def text(self, name: str) -> str:
        return self.host.file_path(name).read_text()
