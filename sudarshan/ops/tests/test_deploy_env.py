"""M18.2: the OpenAlgo .env settings a release ships, applied by sudarshan-deploy.

``env_sync`` and ``env_restore`` are cut out of the deploy tool exactly as they ship (the pattern of
``sudarshan/autologin/tests/test_autologin_units.py``) and run under the script's own shell
options. The last test runs the whole tool's ``--check`` with a fake ``curl``.
"""

from __future__ import annotations

import io
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
from dotenv import dotenv_values

REPO = Path(__file__).resolve().parents[3]
DEPLOY_TOOL = REPO / "sudarshan" / "ops" / "deploy" / "sudarshan-deploy"
SHIPPED_LIST = REPO / "sudarshan" / "ops" / "deploy" / "openalgo-env.conf"
LIST = b"WEBSOCKET_BROKER_LINGER_SECONDS  300  0\nMAX_WEBSOCKET_CONNECTIONS  1  3\n"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _function(name: str) -> str:
    text = DEPLOY_TOOL.read_text()
    start = text.index(f"\n{name}() {{") + 1
    return text[start : text.index("\n}\n", start) + 3]


class Server:
    """A fake server: OpenAlgo's .env, the private work dir and this deploy's backup folder."""

    def __init__(self, root: Path, env: bytes | None, settings: bytes = LIST):
        self.root, self.env = root, root / "app" / ".env"
        self.list, self.work = root / "list.conf", root / "work"
        self.backup = root / "bk" / "openalgo.env"
        for folder in (self.env.parent, self.work, self.backup.parent):
            folder.mkdir(parents=True)
        self.work.chmod(0o700)
        self.list.write_bytes(settings)
        if env is not None:
            self.env.write_bytes(env)

    def run(self, *args: str) -> subprocess.CompletedProcess:
        # As the script calls them: set -Eeuo pipefail, from an if (errexit off inside, nounset on),
        # in the UTF-8 locale a systemd service gets on Ubuntu.
        script = (
            'set -Eeuo pipefail\nlog() { echo "$*"; }\n'
            + _function("env_sync")
            + _function("env_restore")
            + 'if "$@"; then exit 0; else exit $?; fi\n'
        )
        return subprocess.run(
            ["bash", "-c", script, "deploy", *args],
            capture_output=True,
            text=True,
            errors="replace",
            cwd=self.root,
            env={**os.environ, "LC_ALL": "C.UTF-8"},
        )

    def sync(self, mode: str = "apply") -> subprocess.CompletedProcess:
        extra = [str(self.backup)] if mode == "apply" else []
        return self.run("env_sync", mode, str(self.list), str(self.env), str(self.work), *extra)

    def restore(self) -> subprocess.CompletedProcess:
        return self.run("env_restore", str(self.work), str(self.env))


def _applied(tmp_path: Path, env: bytes, settings: bytes = LIST) -> tuple[bytes, str]:
    server = Server(tmp_path, env, settings)
    done = server.sync()
    assert done.returncode == 0, done.stdout + done.stderr
    return server.env.read_bytes(), done.stdout


def _read_by_openalgo(env: bytes) -> dict[str, str | None]:
    """What OpenAlgo itself gets from the file: python-dotenv, which it loads .env with."""
    return dotenv_values(stream=io.StringIO(env.decode(errors="replace")))


def test_a_missing_key_is_added(tmp_path):
    original = b"APP_KEY = 'k'\n# MAX_WEBSOCKET_CONNECTIONS='3' is only a comment\n"
    env, out = _applied(tmp_path, original)
    assert env == original + (
        b"WEBSOCKET_BROKER_LINGER_SECONDS='300'\nMAX_WEBSOCKET_CONNECTIONS='1'\n"
    )
    assert "added WEBSOCKET_BROKER_LINGER_SECONDS='300'" in out
    assert "added MAX_WEBSOCKET_CONNECTIONS='1'" in out


@pytest.mark.parametrize(
    ("line", "becomes"),
    [
        (b"MAX_WEBSOCKET_CONNECTIONS='3'", b"MAX_WEBSOCKET_CONNECTIONS='1'"),
        (b"MAX_WEBSOCKET_CONNECTIONS = '3'", b"MAX_WEBSOCKET_CONNECTIONS = '1'"),
        (b'MAX_WEBSOCKET_CONNECTIONS="3"', b"MAX_WEBSOCKET_CONNECTIONS='1'"),
        (b"MAX_WEBSOCKET_CONNECTIONS=3", b"MAX_WEBSOCKET_CONNECTIONS='1'"),
        (b"export MAX_WEBSOCKET_CONNECTIONS=3  # upstream", b"export MAX_WEBSOCKET_CONNECTIONS='1'  # upstream"),
        (b"  MAX_WEBSOCKET_CONNECTIONS\t= '3'#x ", b"  MAX_WEBSOCKET_CONNECTIONS\t= '1'#x "),
        (b"'MAX_WEBSOCKET_CONNECTIONS'='3'", b"'MAX_WEBSOCKET_CONNECTIONS'='1'"),
        (b"MAX_WEBSOCKET_CONNECTIONS='3' # stray byte \xfe", b"MAX_WEBSOCKET_CONNECTIONS='1' # stray byte \xfe"),
    ],
)  # fmt: skip
def test_a_shipped_default_is_replaced(tmp_path, line, becomes):
    original = b"A='x'\n" + line + b"\nWEBSOCKET_BROKER_LINGER_SECONDS='0'\n"
    assert _read_by_openalgo(original)["MAX_WEBSOCKET_CONNECTIONS"] == "3"  # the form really says 3
    env, out = _applied(tmp_path, original)
    assert env == b"A='x'\n" + becomes + b"\nWEBSOCKET_BROKER_LINGER_SECONDS='300'\n"
    assert "set MAX_WEBSOCKET_CONNECTIONS='1'" in out
    read = _read_by_openalgo(env)
    assert read["MAX_WEBSOCKET_CONNECTIONS"] == "1"
    assert read["WEBSOCKET_BROKER_LINGER_SECONDS"] == "300"


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        (b"MAX_WEBSOCKET_CONNECTIONS='2'", "the owner chose its value"),
        (b"MAX_WEBSOCKET_CONNECTIONS = 2  # mine", "the owner chose its value"),
        (b"MAX_WEBSOCKET_CONNECTIONS=''", "the owner chose its value"),
        (b"MAX_WEBSOCKET_CONNECTIONS='3 '", "the owner chose its value"),
        (b"MAX_WEBSOCKET_CONNECTIONS=3#x", "the owner chose its value"),  # python-dotenv reads 3#x
        (b"MAX_WEBSOCKET_CONNECTIONS='2' # stray byte \xff", "the owner chose its value"),
        (b"MAX_WEBSOCKET_CONNECTIONS='3'\nMAX_WEBSOCKET_CONNECTIONS='3'", "sets it 2 times"),
        (b"MAX_WEBSOCKET_CONNECTIONS='3' trailing", "a form this tool does not rewrite"),
        (b'MAX_WEBSOCKET_CONNECTIONS="${OTHER}"', "a form this tool does not rewrite"),
    ],
)
def test_an_owner_value_is_left_alone(tmp_path, line, reason):
    original = b"A='x'\n" + line + b"\nWEBSOCKET_BROKER_LINGER_SECONDS='300'\n"
    env, out = _applied(tmp_path, original)
    assert env == original
    assert "MAX_WEBSOCKET_CONNECTIONS left alone: " in out and reason in out
    assert "nothing to change" in out


def test_a_second_run_changes_nothing(tmp_path):
    server = Server(tmp_path, b"MAX_WEBSOCKET_CONNECTIONS='3'\n")
    assert server.sync().returncode == 0
    before = server.env.stat()
    again = server.sync()
    assert again.returncode == 0
    assert "nothing to change" in again.stdout
    after = server.env.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)  # not rewritten


def test_every_other_line_stays_byte_for_byte(tmp_path):
    head = (
        b"# OpenAlgo .env\nENV_CONFIG_VERSION = '1.0.7'\n\n   # indented, trailing spaces   \n"
        b"APP_KEY = 'abc\\def'  # a backslash\nBROKER_API_SECRET=\"p@ss#word\"\nTABS\t=\t'x'\t\n"
        b"NOTE='\xe0\xa4\xb8\xe0\xa5\x81'\nRAW=\xff\xfe\x00z\n"
    )
    tail = b"ENABLE_CONNECTION_POOLING='true'\nLAST = 'no newline at the end'"
    env, _ = _applied(tmp_path, head + b"MAX_WEBSOCKET_CONNECTIONS = '3'\n" + tail)
    assert env == (
        head + b"MAX_WEBSOCKET_CONNECTIONS = '1'\n" + tail + b"\n"
        b"WEBSOCKET_BROKER_LINGER_SECONDS='300'\n"
    )


def test_windows_line_endings_are_kept(tmp_path):
    env, _ = _applied(tmp_path, b"A='x'\r\nMAX_WEBSOCKET_CONNECTIONS='3'\r\n")
    expected = (
        b"A='x'\r\nMAX_WEBSOCKET_CONNECTIONS='1'\r\nWEBSOCKET_BROKER_LINGER_SECONDS='300'\r\n"
    )
    assert env == expected


def _other_owner() -> tuple[int, int]:
    """Ids a test may give a file: any as root, else this user and one of their other groups."""
    if os.geteuid() == 0:
        return 4242, 4343
    groups = [g for g in os.getgroups() if g != os.getegid()]
    if not groups:
        pytest.skip("needs root or a second group to tell the group apart")
    return os.geteuid(), groups[0]


def test_owner_group_and_mode_are_kept(tmp_path):
    uid, gid = _other_owner()
    server = Server(tmp_path, b"MAX_WEBSOCKET_CONNECTIONS='3'\n")
    os.chown(server.env, uid, gid)
    server.env.chmod(0o640)
    done = server.sync()
    assert done.returncode == 0, done.stdout + done.stderr
    live, backup = server.env.stat(), server.backup.stat()
    assert (live.st_uid, live.st_gid, stat.S_IMODE(live.st_mode)) == (uid, gid, 0o640)
    assert (backup.st_uid, backup.st_gid, stat.S_IMODE(backup.st_mode)) == (uid, gid, 0o600)
    assert server.backup.read_bytes() == b"MAX_WEBSOCKET_CONNECTIONS='3'\n"


def test_no_env_value_is_ever_printed(tmp_path):
    secrets = [b"pepper-zq1", b"broker-zq2", b"owner-zq3", b"odd-zq4", b"twice-zq5"]
    server = Server(
        tmp_path,
        b"API_KEY_PEPPER = 'pepper-zq1'\nBROKER_API_SECRET=\"broker-zq2\"\n"
        b"MAX_WEBSOCKET_CONNECTIONS='owner-zq3'\nWEBSOCKET_BROKER_LINGER_SECONDS='odd-zq4' x\n"
        b"OTHER_MANAGED=twice-zq5\nOTHER_MANAGED=twice-zq5\n",
        LIST + b"OTHER_MANAGED  on  off\n",
    )
    runs = [server.sync("check"), server.sync(), server.sync(), server.restore()]
    shown = "".join(r.stdout + r.stderr for r in runs)
    assert all(r.returncode == 0 for r in runs), shown
    assert "left alone" in shown  # every managed key was looked at
    for secret in secrets:
        assert secret.decode() not in shown


def test_rollback_puts_the_original_back(tmp_path):
    uid, gid = _other_owner()
    original = b"APP_KEY='k'\nMAX_WEBSOCKET_CONNECTIONS='3'\n"
    server = Server(tmp_path, original)
    os.chown(server.env, uid, gid)
    server.env.chmod(0o640)
    assert server.sync().returncode == 0
    assert server.env.read_bytes() != original
    # The failed start rewrote .env, as OpenAlgo does when it saves a FERNET_SALT (mode 600).
    server.env.write_bytes(b"FERNET_SALT='new'\n")
    server.env.chmod(0o600)
    done = server.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    restored = server.env.stat()
    assert server.env.read_bytes() == original
    assert (restored.st_uid, restored.st_gid, stat.S_IMODE(restored.st_mode)) == (uid, gid, 0o640)


def test_rollback_without_a_settings_step_changes_nothing(tmp_path):
    server = Server(tmp_path, b"A='x'\n")
    before = server.env.stat()
    assert server.restore().returncode == 0
    assert server.env.stat().st_ino == before.st_ino


def _snapshot(*roots: Path) -> dict[str, tuple]:
    """Every file and folder under ``roots``: bytes, inode, mtime and mode."""
    return {
        str(p): (p.read_bytes() if p.is_file() else b"", p.stat().st_ino, p.stat().st_mtime_ns,
                 p.stat().st_mode)
        for root in roots for p in [root, *(sorted(root.rglob("*")) if root.is_dir() else [])]
    }  # fmt: skip


def test_check_changes_nothing(tmp_path):
    server = Server(tmp_path, b"APP_KEY='k'\nMAX_WEBSOCKET_CONNECTIONS='3'\n")
    before = _snapshot(server.env.parent, server.backup.parent, server.list)
    done = server.sync("check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _snapshot(server.env.parent, server.backup.parent, server.list) == before
    assert list(server.work.iterdir()) == []  # its private copy of .env is gone again
    assert "would set MAX_WEBSOCKET_CONNECTIONS='1'" in done.stdout
    assert "would add WEBSOCKET_BROKER_LINGER_SECONDS='300'" in done.stdout


def test_no_env_file_changes_nothing(tmp_path):
    server = Server(tmp_path, None)
    done = server.sync()
    assert done.returncode == 0
    assert done.stdout.count("\n") == 1 and "there is no" in done.stdout
    assert not server.env.exists() and not server.backup.exists()


def test_a_symlinked_env_is_not_followed(tmp_path):
    secret = tmp_path / "elsewhere"
    secret.write_bytes(b"MAX_WEBSOCKET_CONNECTIONS='3'\nKEY='zq-private'\n")
    server = Server(tmp_path, None)
    server.env.symlink_to(secret)
    for mode in ("check", "apply"):
        done = server.sync(mode)
        assert done.returncode == 0
        assert "not a plain file" in done.stdout and "zq-private" not in done.stdout
    assert server.env.is_symlink()
    assert secret.read_bytes() == b"MAX_WEBSOCKET_CONNECTIONS='3'\nKEY='zq-private'\n"
    assert not server.backup.exists()


def test_a_value_running_over_lines_leaves_the_file_alone(tmp_path):
    original = b"CERT='-----BEGIN\nMAX_WEBSOCKET_CONNECTIONS='3'\n-----END'\n"
    env, out = _applied(tmp_path, original)
    assert env == original
    assert "running over several lines" in out


@pytest.mark.parametrize(
    "bad",
    [
        b"MAX_WEBSOCKET_CONNECTIONS\n",
        b"9KEY 1\n",
        b"KEY 1 2\nKEY 3\n",
        b"KEY 'one'\n",
        b"KEY a$b\n",
        b'KEY "1"\n',
        b"KEY 1 3 *\n",
    ],
)
def test_a_bad_list_is_refused(tmp_path, bad):
    server = Server(tmp_path, b"MAX_WEBSOCKET_CONNECTIONS='3'\n", bad)
    done = server.sync()
    assert done.returncode == 1
    assert "settings: list line" in done.stdout
    assert server.env.read_bytes() == b"MAX_WEBSOCKET_CONNECTIONS='3'\n"
    assert not server.backup.exists()


def test_the_shipped_list_on_a_fresh_install(tmp_path):
    """On a .env made from .sample.env, the shipped list changes exactly its own keys."""
    sample = (REPO / ".sample.env").read_bytes()
    env, out = _applied(tmp_path, sample, SHIPPED_LIST.read_bytes())
    before, after = _read_by_openalgo(sample), _read_by_openalgo(env)
    assert after["MAX_WEBSOCKET_CONNECTIONS"] == "1"
    assert after["WEBSOCKET_BROKER_LINGER_SECONDS"] == "300"
    assert after["SUDARSHAN_RISK_GUARD"] == "sandbox"  # M5.13: Analyze mode first
    assert after["UPSTOX_ORDER_MAX_PER_SECOND"] == "5"  # M5.14: orders paced at 5 a second
    assert after["SUDARSHAN_PORTFOLIO"] == "on"  # M7: the portfolio is switched on by the release
    assert after["SUDARSHAN_WATCHLISTS_V2"] == "on"  # M8.4: Watchlists v2, on since v0.31.0
    assert after["SUDARSHAN_JOURNAL"] == "on"  # M14, M15: the journal is switched on by the release
    assert after["SUDARSHAN_AUTOMATION"] == "sandbox"  # M12.11: automation in the sandbox first
    assert after["SUDARSHAN_GTT_PROTECT"] == "sandbox"  # M5.6: Protect in the sandbox first
    assert after["SUDARSHAN_TAX"] == "on"  # M7.27: the tax working paper is switched on
    assert after["SUDARSHAN_PORTFOLIO_INSIGHTS"] == "on"  # M7.36: insights, a release after tax
    assert after["SUDARSHAN_PORTFOLIO_GOALS"] == "on"  # M7.34, M7.40: goals, a release after that
    assert after["SUDARSHAN_SIGNALS"] == "off"  # M13: the TRINETRA view ships off
    assert after["SUDARSHAN_CHARTS_SYNC"] == "on"  # M4.18: one chart on every device, as well
    for name in ("LEFTOVER_CANCEL", "LEGS_TOGETHER", "CONVERT_POSITION"):
        assert after[f"SUDARSHAN_{name}"] == "off"  # M5.20, M11.7, M6.9: order features ship off
    assert after["SUDARSHAN_SCALP_STOP_AT_ONCE"] == "off"  # M6.9: a stop's close waits as before
    assert after["SUDARSHAN_BRACKET"] == "off"  # M5.20: the server watch ships off
    assert after["SUDARSHAN_ORDER_FLOW"] == "off"  # D17: order flow ships off
    assert after["OPENALGO_MCP_READ_ONLY"] == "1"  # M17.9: the assistant's three settings
    assert after["MCP_OAUTH_WRITE_SCOPE_ENABLED"] == "False"
    assert after["MCP_OAUTH_REQUIRE_APPROVAL"] == "True"
    assert after["MCP_LOOPBACK_URL"] == "http://127.0.0.1:5000"  # E74: it asks the app here
    assert after["MCP_HTTP_ENABLED"] == "False"  # and remote MCP itself stays off
    assert after["VALID_BROKERS"] == "upstox"  # M18.2: Select Broker lists Upstox only
    managed = {
        "VALID_BROKERS",
        "SUDARSHAN_AUTOMATION",
        "SUDARSHAN_GTT_PROTECT",
        "OPENALGO_MCP_READ_ONLY",
        "MCP_OAUTH_WRITE_SCOPE_ENABLED",
        "MCP_OAUTH_REQUIRE_APPROVAL",
        "MCP_LOOPBACK_URL",
        "SUDARSHAN_PORTFOLIO",
        "SUDARSHAN_WATCHLISTS_V2",
        "SUDARSHAN_JOURNAL",
        "SUDARSHAN_TAX",
        "SUDARSHAN_PORTFOLIO_INSIGHTS",
        "SUDARSHAN_PORTFOLIO_GOALS",
        "SUDARSHAN_SIGNALS",
        "SUDARSHAN_CHARTS_SYNC",
        "SUDARSHAN_LEFTOVER_CANCEL",
        "SUDARSHAN_LEGS_TOGETHER",
        "SUDARSHAN_CONVERT_POSITION",
        "SUDARSHAN_SCALP_STOP_AT_ONCE",
        "SUDARSHAN_BRACKET",
        "SUDARSHAN_ORDER_FLOW",
        "MAX_WEBSOCKET_CONNECTIONS",
        "WEBSOCKET_BROKER_LINGER_SECONDS",
        "SUDARSHAN_RISK_GUARD",
        "UPSTOX_ORDER_MAX_PER_SECOND",
    }
    assert {k: v for k, v in after.items() if k not in managed} == {
        k: v for k, v in before.items() if k not in managed
    }
    assert "left alone" not in out


@pytest.mark.parametrize("owners", [b"off", b"'off'", b"on"])
def test_the_automation_stage_has_no_old_value_so_the_owners_choice_stays(tmp_path, owners):
    """M12.11: the release sets automation to the sandbox where .env does not name it. An owner
    who turned it off keeps it off through every later deploy, and no deploy of this list ever
    moves it to "on": the line lists no old value, and its value is sandbox."""
    words = [
        line.split("#", 1)[0].split()
        for line in SHIPPED_LIST.read_text().splitlines()
        if line.split("#", 1)[0].strip()
    ]
    assert [w for w in words if w[0] == "SUDARSHAN_AUTOMATION"] == [
        ["SUDARSHAN_AUTOMATION", "sandbox"]
    ]
    original = b"APP_KEY='k'\nSUDARSHAN_AUTOMATION=" + owners + b"\n"
    env, out = _applied(tmp_path, original, SHIPPED_LIST.read_bytes())
    assert env.startswith(original), "the owner's line stays byte for byte"
    assert "SUDARSHAN_AUTOMATION left alone: the owner chose its value" in out


def test_the_app_reads_the_shipped_automation_line_as_the_sandbox_stage(tmp_path, monkeypatch):
    """What the deploy writes is what sudarshan/automation/flag.py reads: sandbox, never on."""
    from sudarshan.automation import flag

    env, _out = _applied(tmp_path, b"APP_KEY='k'\n", SHIPPED_LIST.read_bytes())
    written = _read_by_openalgo(env)["SUDARSHAN_AUTOMATION"]
    monkeypatch.setenv(flag.ENV, written)
    assert flag.stage() == flag.SANDBOX
    monkeypatch.delenv(flag.ENV)
    assert flag.stage() == flag.OFF  # and without the line it is off


@pytest.mark.parametrize("owners", [b"off", b"'off'", b"on"])
def test_the_protect_stage_has_no_old_value_so_the_owners_choice_stays(tmp_path, owners):
    """M5.6 (G2): the release sets Protect to the sandbox where .env does not name it. An owner
    who turned it off keeps it off, and no deploy of this list ever moves it to "on": the line
    lists no old value, and its value is sandbox."""
    words = [
        line.split("#", 1)[0].split()
        for line in SHIPPED_LIST.read_text().splitlines()
        if line.split("#", 1)[0].strip()
    ]
    assert [w for w in words if w[0] == "SUDARSHAN_GTT_PROTECT"] == [
        ["SUDARSHAN_GTT_PROTECT", "sandbox"]
    ]
    original = b"APP_KEY='k'\nSUDARSHAN_GTT_PROTECT=" + owners + b"\n"
    env, out = _applied(tmp_path, original, SHIPPED_LIST.read_bytes())
    assert env.startswith(original), "the owner's line stays byte for byte"
    assert "SUDARSHAN_GTT_PROTECT left alone: the owner chose its value" in out


def test_the_app_reads_the_shipped_protect_line_as_the_sandbox_stage(tmp_path, monkeypatch):
    """What the deploy writes is what sudarshan/books/protect_flag.py reads: sandbox, never on.
    At that stage a Protect request goes to the sandbox whatever the app's mode."""
    from sudarshan.books import protect_check, protect_flag

    env, _out = _applied(tmp_path, b"APP_KEY='k'\n", SHIPPED_LIST.read_bytes())
    written = _read_by_openalgo(env)["SUDARSHAN_GTT_PROTECT"]
    monkeypatch.setenv(protect_flag.ENV, written)
    assert protect_flag.stage() == protect_flag.SANDBOX
    assert protect_check.sandbox_only({"strategy": protect_check.STRATEGY}) is True
    monkeypatch.delenv(protect_flag.ENV)
    assert protect_flag.stage() == protect_flag.OFF  # and without the line it is off


@pytest.mark.parametrize("owners", [b"off", b"'off'", b"0"])
def test_the_journal_switch_has_no_old_value_so_an_owners_off_stays(tmp_path, owners):
    """JE2: the release turns the journal on where .env does not name it; an owner who turned it
    off keeps it off through every later deploy, because the line lists no old value."""
    words = [
        line.split("#", 1)[0].split()
        for line in SHIPPED_LIST.read_text().splitlines()
        if line.split("#", 1)[0].strip()
    ]
    assert [w for w in words if w[0] == "SUDARSHAN_JOURNAL"] == [["SUDARSHAN_JOURNAL", "on"]]
    original = b"APP_KEY='k'\nSUDARSHAN_JOURNAL=" + owners + b"\n"
    env, out = _applied(tmp_path, original, SHIPPED_LIST.read_bytes())
    assert env.startswith(original), "the owner's line stays byte for byte"
    assert _read_by_openalgo(env)["SUDARSHAN_JOURNAL"] == owners.decode().strip("'")
    assert "SUDARSHAN_JOURNAL left alone: the owner chose its value" in out


#: The switches of the same phase that a release leaves off (design p7 2.4: one a release).
#: v0.13.0 switched the tax paper on, v0.14.0 insights and v0.15.0 goals: none is left.
LATER_SWITCHES: tuple[str, ...] = ()
#: The switches of the phase the shipped list sets, in the order it lists them.
PHASE_ON = ("SUDARSHAN_TAX", "SUDARSHAN_PORTFOLIO_INSIGHTS", "SUDARSHAN_PORTFOLIO_GOALS")


def _shipped_words() -> list[list[str]]:
    return [
        line.split("#", 1)[0].split()
        for line in SHIPPED_LIST.read_text().splitlines()
        if line.split("#", 1)[0].strip()
    ]


def _list_without(*keys: str) -> bytes:
    """The shipped list as an earlier release wrote it: without the lines of these keys."""
    return b"".join(
        line + b"\n"
        for line in SHIPPED_LIST.read_bytes().split(b"\n")
        if not line.startswith(tuple(key.encode() for key in keys))
    )


def test_the_release_switches_tax_insights_and_goals_on(tmp_path):
    """A server on a release before these switches: its .env holds what that release's list wrote
    and names none of the three. This list adds the tax line, the insights line and the goals
    line at the end, in that order, and nothing else. No switch of the phase is left for a later
    release."""
    words = _shipped_words()
    assert [w for w in words if w[0] in PHASE_ON] == [[key, "on"] for key in PHASE_ON]
    assert not LATER_SWITCHES
    earlier = _list_without(*PHASE_ON)
    before, _ = _applied(tmp_path / "earlier", (REPO / ".sample.env").read_bytes(), earlier)
    assert not set(PHASE_ON) & set(_read_by_openalgo(before))
    env, out = _applied(tmp_path / "now", before, SHIPPED_LIST.read_bytes())
    after = _read_by_openalgo(env)
    assert env.startswith(before), "every earlier line stays byte for byte"
    assert env[len(before) :] == (
        b"SUDARSHAN_TAX='on'\nSUDARSHAN_PORTFOLIO_INSIGHTS='on'\nSUDARSHAN_PORTFOLIO_GOALS='on'\n"
    )
    assert all(after[key] == "on" for key in PHASE_ON)
    chosen = before + b"SUDARSHAN_PORTFOLIO_GOALS='off'\n"
    kept, _ = _applied(tmp_path / "chosen", chosen, SHIPPED_LIST.read_bytes())
    assert _read_by_openalgo(kept)["SUDARSHAN_PORTFOLIO_GOALS"] == "off"


def test_a_server_on_the_tax_release_gains_the_insights_and_goals_lines(tmp_path):
    """v0.13.0's list had the tax line and neither later line: this one adds exactly those two."""
    earlier = _list_without("SUDARSHAN_PORTFOLIO_INSIGHTS", "SUDARSHAN_PORTFOLIO_GOALS")
    before, _ = _applied(tmp_path / "earlier", (REPO / ".sample.env").read_bytes(), earlier)
    assert _read_by_openalgo(before)["SUDARSHAN_TAX"] == "on"
    env, _ = _applied(tmp_path / "now", before, SHIPPED_LIST.read_bytes())
    assert env.startswith(before), "every earlier line stays byte for byte"
    assert env[len(before) :] == (
        b"SUDARSHAN_PORTFOLIO_INSIGHTS='on'\nSUDARSHAN_PORTFOLIO_GOALS='on'\n"
    )


def test_a_server_on_the_insights_release_gains_only_the_goals_line(tmp_path):
    """v0.14.0's list had the tax and insights lines and no goals line: this one adds exactly one
    line, and changes no other."""
    earlier = _list_without("SUDARSHAN_PORTFOLIO_GOALS")
    before, _ = _applied(tmp_path / "earlier", (REPO / ".sample.env").read_bytes(), earlier)
    read = _read_by_openalgo(before)
    assert read["SUDARSHAN_TAX"] == "on" and read["SUDARSHAN_PORTFOLIO_INSIGHTS"] == "on"
    assert "SUDARSHAN_PORTFOLIO_GOALS" not in read
    env, _ = _applied(tmp_path / "now", before, SHIPPED_LIST.read_bytes())
    assert env.startswith(before), "every earlier line stays byte for byte"
    assert env[len(before) :] == b"SUDARSHAN_PORTFOLIO_GOALS='on'\n"


@pytest.mark.parametrize("owners", [b"off", b"'off'", b"0"])
def test_the_goals_switch_has_no_old_value_so_an_owners_off_stays(tmp_path, owners):
    original = b"APP_KEY='k'\nSUDARSHAN_PORTFOLIO_GOALS=" + owners + b"\n"
    env, out = _applied(tmp_path, original, SHIPPED_LIST.read_bytes())
    assert env.startswith(original), "the owner's line stays byte for byte"
    assert _read_by_openalgo(env)["SUDARSHAN_PORTFOLIO_GOALS"] == owners.decode().strip("'")
    assert "SUDARSHAN_PORTFOLIO_GOALS left alone: the owner chose its value" in out


@pytest.mark.parametrize("owners", [b"off", b"'off'", b"0"])
def test_the_insights_switch_has_no_old_value_so_an_owners_off_stays(tmp_path, owners):
    original = b"APP_KEY='k'\nSUDARSHAN_PORTFOLIO_INSIGHTS=" + owners + b"\n"
    env, out = _applied(tmp_path, original, SHIPPED_LIST.read_bytes())
    assert env.startswith(original), "the owner's line stays byte for byte"
    assert _read_by_openalgo(env)["SUDARSHAN_PORTFOLIO_INSIGHTS"] == owners.decode().strip("'")
    assert "SUDARSHAN_PORTFOLIO_INSIGHTS left alone: the owner chose its value" in out


@pytest.mark.parametrize("owners", [b"off", b"'off'", b"0"])
def test_the_tax_switch_has_no_old_value_so_an_owners_off_stays(tmp_path, owners):
    original = b"APP_KEY='k'\nSUDARSHAN_TAX=" + owners + b"\n"
    env, out = _applied(tmp_path, original, SHIPPED_LIST.read_bytes())
    assert env.startswith(original), "the owner's line stays byte for byte"
    assert _read_by_openalgo(env)["SUDARSHAN_TAX"] == owners.decode().strip("'")
    assert "SUDARSHAN_TAX left alone: the owner chose its value" in out


def test_the_shipped_list_is_whole_and_reads(tmp_path):
    """CI: the list in the repo is not empty, ends with a newline (the deploy tool takes a list
    only when it arrived whole, and one it cannot take stops every install of the release) and
    reads with the tool's own parser."""
    data = SHIPPED_LIST.read_bytes()
    assert data.strip(), "the settings list is empty"
    assert data.endswith(b"\n"), "the settings list does not end with a newline"
    done = Server(tmp_path, (REPO / ".sample.env").read_bytes(), data).sync("check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "list line" not in done.stdout


def test_an_empty_list_changes_nothing(tmp_path):
    """A release whose settings list is empty (or missing) sets nothing."""
    env, out = _applied(tmp_path, b"MAX_WEBSOCKET_CONNECTIONS='3'\n", b"")
    assert env == b"MAX_WEBSOCKET_CONNECTIONS='3'\n"
    assert out.startswith("settings: nothing to change in "), out


def test_the_deploy_applies_it_between_checkout_and_start():
    text = DEPLOY_TOOL.read_text()
    begin = text.index("\nrollback() {")
    rollback = text[begin : text.index("\n}\n", begin)]
    assert 'env_restore "${tmp}/env" "${ENV_FILE}"' in rollback
    stop = text.index('\nsystemctl stop "${SERVICE}"\n')
    checkout = text.index('checkout -f --detach "refs/tags/${tag}"')
    apply = text.index("if ! env_sync apply ")
    start = text.index('\nsystemctl start "${SERVICE}"\n')
    assert text.index('env_sync check "${env_conf}"') < stop < checkout < apply < start
    assert 'env_sync apply "${env_conf}" "${ENV_FILE}" "${tmp}/env" "${bdir}/openalgo.env"' in text


FAKE_CURL = r"""#!/usr/bin/env bash
# A fake curl for --check: the latest release, and the settings list at its tag.
out="" write="" url=""
while [[ $# -gt 0 ]]; do
    case "$1" in -o) out="$2"; shift 2 ;; -w) write="$2"; shift 2 ;; -H) shift 2 ;; -*) shift ;; *) url="$1"; shift ;; esac
done
echo "${url}" >> "${FAKE_CURL_LOG}"
case "${url}" in
    https://api.github.com/repos/owner/sudarshan/releases/latest)
        body='{"tag_name": "v9.9.9", "assets": [{"name": "frontend-dist.tar.gz", "browser_download_url": "https://example.invalid/a"}]}'
        code=200 ;;
    https://raw.githubusercontent.com/owner/sudarshan/v9.9.9/sudarshan/ops/deploy/openalgo-env.conf)
        code="${FAKE_LIST_CODE}"; body="$(cat "${FAKE_LIST}")" ;;
    *) code=404; body="" ;;
esac
if [[ "${code}" == "000" ]]; then [[ -n "${write}" ]] && printf '000'; exit 7; fi
if [[ -n "${out}" ]]; then printf '%s\n' "${body}" > "${out}"; else printf '%s\n' "${body}"; fi
[[ -n "${write}" ]] && printf '%s' "${code}"
exit 0
"""


@pytest.mark.skipif(
    shutil.which("jq") is None or shutil.which("flock") is None, reason="needs jq and flock"
)
@pytest.mark.parametrize(
    ("list_code", "says"),
    [
        ("200", ["would set MAX_WEBSOCKET_CONNECTIONS='1'", "would add WEBSOCKET_BROKER_LINGER_SECONDS='300'",
                 "would add SUDARSHAN_RISK_GUARD='sandbox'",
                 "would add UPSTOX_ORDER_MAX_PER_SECOND='5'"]),
        ("404", ["settings: nothing to change in"]),
        ("000", ["settings: could not fetch the list of v9.9.9"]),
    ],
)  # fmt: skip
def test_the_check_option_reports_without_changing(tmp_path, list_code, says):
    """The whole tool with --check: it reports what the latest release would change, and only that."""
    etc, state, app, bin_dir = (tmp_path / d for d in ("etc", "state", "app", "bin"))
    for folder in (etc, state, app, bin_dir, tmp_path / "tmp"):
        folder.mkdir()
    (etc / "deploy.env").write_text(
        f"REPO=https://github.com/owner/sudarshan\nASSET=frontend-dist.tar.gz\nAPP_DIR={app}\n"
        "SVC_USER=nobody\nSERVICE=openalgo\n"
    )
    (etc / "nse_holidays.txt").write_text("")
    (app / ".env").write_bytes(b"APP_KEY = 'zq-secret'\nMAX_WEBSOCKET_CONNECTIONS='3'\n")
    (bin_dir / "curl").write_text(FAKE_CURL)
    (bin_dir / "curl").chmod(0o755)
    script = (
        DEPLOY_TOOL.read_text()
        .replace("/etc/sudarshan/", f"{etc}/")
        .replace('STATE="/var/lib/sudarshan"', f'STATE="{state}"')
    )
    (tmp_path / "sudarshan-deploy.sh").write_text(script)  # one argument holds at most 128 KiB
    before = _snapshot(app)
    done = subprocess.run(
        ["bash", "-c", f'. "{tmp_path / "sudarshan-deploy.sh"}"', "sudarshan-deploy", "--check"],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "TMPDIR": str(tmp_path / "tmp"),
            "FAKE_CURL_LOG": str(tmp_path / "curl.log"),
            "FAKE_LIST": str(SHIPPED_LIST),
            "FAKE_LIST_CODE": list_code,
        },
    )
    shown = done.stdout + done.stderr
    assert done.returncode == 0, shown
    assert "latest release: v9.9.9 | deployed: none" in done.stdout
    for line in says:
        assert line in done.stdout, shown
    assert "zq-secret" not in shown
    assert _snapshot(app) == before
    assert sorted(p.name for p in state.iterdir()) == ["deploy.lock"]
    assert list((tmp_path / "tmp").iterdir()) == []  # its private copy went with its temp folder
    assert "/v9.9.9/sudarshan/ops/deploy/openalgo-env.conf" in (tmp_path / "curl.log").read_text()


@pytest.mark.parametrize("owners", [b"on", b"'on'", b"1"])
def test_the_trinetra_switch_ships_off_and_an_owners_value_stays(tmp_path, owners):
    """K3 (M13): the release adds SUDARSHAN_SIGNALS off where .env does not name it; the line has
    no old value, so an owner who turned the view on keeps it on through every later deploy."""
    assert [w for w in _shipped_words() if w[0] == "SUDARSHAN_SIGNALS"] == [
        ["SUDARSHAN_SIGNALS", "off"]
    ]
    env, _out = _applied(tmp_path / "fresh", b"APP_KEY='k'\n", SHIPPED_LIST.read_bytes())
    assert _read_by_openalgo(env)["SUDARSHAN_SIGNALS"] == "off"
    original = b"APP_KEY='k'\nSUDARSHAN_SIGNALS=" + owners + b"\n"
    env, out = _applied(tmp_path / "owner", original, SHIPPED_LIST.read_bytes())
    assert env.startswith(original), "the owner's line stays byte for byte"
    assert _read_by_openalgo(env)["SUDARSHAN_SIGNALS"] == owners.decode().strip("'")
    assert "SUDARSHAN_SIGNALS left alone: the owner chose its value" in out


@pytest.mark.parametrize("key", ["SUDARSHAN_CHARTS_SYNC", "SUDARSHAN_WATCHLISTS_V2"])
@pytest.mark.parametrize("owners", [b"off", b"'off'", b"0"])
def test_the_two_switches_he_uses_ship_on_and_an_owners_off_stays(tmp_path, key, owners):
    """M4.18, M8.4: on by the release where .env does not name them (v0.31.0). An owner who turned
    one off keeps it off through every later deploy: the line lists no old value, and "off", which
    the Features page writes for him, must never be taken for a default."""
    assert [w for w in _shipped_words() if w[0] == key] == [[key, "on"]]
    original = b"APP_KEY='k'\n" + key.encode() + b"=" + owners + b"\n"
    env, out = _applied(tmp_path, original, SHIPPED_LIST.read_bytes())
    assert env.startswith(original), "the owner's line stays byte for byte"
    assert _read_by_openalgo(env)[key] == owners.decode().strip("'")
    assert f"{key} left alone: the owner chose its value" in out


# -- VALID_BROKERS: Select Broker lists Upstox only -----------------------------------------------


def _broker_line() -> list[str]:
    (line,) = [w for w in _shipped_words() if w[0] == "VALID_BROKERS"]
    return line


def test_the_samples_broker_list_is_one_the_deploy_replaces():
    """The value is upstox, and the old values are full lists OpenAlgo shipped: today's .sample.env
    list among them, so an upstream merge that adds a broker to it fails here until its list is
    added (an .env made from it would otherwise keep every broker)."""
    words = _broker_line()
    assert words[1] == "upstox"
    sample = _read_by_openalgo((REPO / ".sample.env").read_bytes())["VALID_BROKERS"]
    assert sample in words[2:]
    assert all("upstox" in old.split(",") and old.count(",") >= 30 for old in words[2:])


@pytest.mark.parametrize("index", range(5))
def test_an_upstream_default_list_becomes_upstox(tmp_path, index):
    """Each list .sample.env shipped since before the fork's base, written as .sample.env writes
    it, is replaced in place; every other line stays."""
    old = _broker_line()[2 + index]
    original = b"APP_KEY = 'k'\nVALID_BROKERS = '" + old.encode() + b"'\nFLASK_PORT='5000'\n"
    env, out = _applied(tmp_path, original, SHIPPED_LIST.read_bytes())
    assert b"\nVALID_BROKERS = 'upstox'\nFLASK_PORT='5000'\n" in env
    assert _read_by_openalgo(env)["VALID_BROKERS"] == "upstox"
    assert "set VALID_BROKERS='upstox' in place of a default an earlier release shipped" in out


def test_a_missing_broker_list_is_added_as_upstox(tmp_path):
    env, out = _applied(tmp_path, b"APP_KEY='k'\n", SHIPPED_LIST.read_bytes())
    assert _read_by_openalgo(env)["VALID_BROKERS"] == "upstox"
    assert "added VALID_BROKERS='upstox'" in out


@pytest.mark.parametrize("owners", [b"'upstox,zerodha'", b"'zerodha'", b"upstox,dhan"])
def test_a_broker_list_the_owner_wrote_stays(tmp_path, owners):
    original = b"APP_KEY='k'\nVALID_BROKERS=" + owners + b"\n"
    env, out = _applied(tmp_path, original, SHIPPED_LIST.read_bytes())
    assert env.startswith(original), "the owner's line stays byte for byte"
    assert "VALID_BROKERS left alone: the owner chose its value" in out


def test_select_broker_then_lists_upstox_alone(tmp_path, monkeypatch):
    """What the deploy writes is what Select Broker lists (utils.broker_keys.enabled_brokers)."""
    from utils import broker_keys

    sample = (REPO / ".sample.env").read_bytes()
    env, _out = _applied(tmp_path, sample, SHIPPED_LIST.read_bytes())
    monkeypatch.setenv("VALID_BROKERS", _read_by_openalgo(env)["VALID_BROKERS"])
    assert broker_keys.enabled_brokers() == ["upstox"]


def test_sudarshan_needs_no_other_broker_plugin():
    """Nothing SUDARSHAN ships imports another broker's plugin, so listing Upstox alone takes
    nothing from it (OpenAlgo loads a broker's plugin only for a login to that broker)."""
    import re

    pattern = re.compile(r"(?:from|import)\s+broker\.(\w+)")
    found = {
        match.group(1): str(path.relative_to(REPO))
        for path in (REPO / "sudarshan").rglob("*.py")
        if "tests" not in path.parts
        for match in pattern.finditer(path.read_text(encoding="utf-8"))
    }
    assert set(found) <= {"upstox"}, found
