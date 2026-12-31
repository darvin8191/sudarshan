"""B9: the way in for a TRINETRA that runs on a server of its own: what its one key may do here
(``ops/signals/post.sh``) and the set-up that makes and takes away that way (``remote.sh``).

Both run whole on a folder of the test's own (``BOOTSTRAP_ROOT``; post.sh is given it as its argument, as
authorized_keys could), with a fake account list. The way itself, with a real sshd, accounts and the
running service, was walked on a copy of the server: a document read within a second, no shell, no tunnel,
no file copy, and refused from another address."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from sudarshan.signals.inbox import Letterbox

SIGNALS = Path(__file__).resolve().parents[1] / "signals"
POST, REMOTE = SIGNALS / "post.sh", SIGNALS / "remote.sh"
AT = 1798728154616
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI" + "b" * 43
FAKES = {
    "getent": '[[ "$1" == passwd ]] || exit 2\ngrep "^$2:" "$FAKE_PASSWD" || exit 2',
    "useradd": 'echo "useradd $*" >> "$FAKE_LOG"\n'
    'echo "${@: -1}:x:4321:4321::/var/lib/trinetra-post:/bin/sh" >> "$FAKE_PASSWD"',
    "usermod": 'echo "usermod $*" >> "$FAKE_LOG"',
    "userdel": 'echo "userdel $*" >> "$FAKE_LOG"\nsed -i "/^$1:/d" "$FAKE_PASSWD"',
    "runuser": 'shift 3\nexec "$@"',
    "sshd": "exit 0",
    "id": 'if [[ "$1" == -Gn ]]; then echo "${FAKE_GROUPS:-$2}"; else exec /usr/bin/id "$@"; fi',
}


@pytest.fixture
def server(tmp_path):
    root = tmp_path / "root"
    (root / "etc" / "sudarshan").mkdir(parents=True)
    (root / "etc" / "sudarshan" / "deploy.env").write_text("APP_DIR=/opt/sudarshan/apps/openalgo\n")
    (root / "etc" / "ssh").mkdir()
    (root / "etc" / "ssh" / "ssh_host_ed25519_key.pub").write_text(
        "ssh-ed25519 AAAAhost root@here\n"
    )
    fakes = tmp_path / "bin"
    fakes.mkdir()
    for name, body in FAKES.items():
        (fakes / name).write_text(f"#!/usr/bin/env bash\n{body}\n")
        (fakes / name).chmod(0o755)
    (tmp_path / "passwd").write_text("sudarshan:x:7777:7777::/nonexistent:/usr/sbin/nologin\n")
    (tmp_path / "log").write_text("")
    key = tmp_path / "trinetra.pub"
    key.write_text(f"{KEY} ubuntu@elsewhere\n")
    env = {**os.environ, "BOOTSTRAP_ROOT": str(root), "FAKE_PASSWD": str(tmp_path / "passwd"),
           "FAKE_LOG": str(tmp_path / "log"), "PATH": f"{fakes}:{os.environ['PATH']}"}  # fmt: skip
    return root, env, key


def remote(env, *args):
    return subprocess.run(["bash", str(REMOTE), *map(str, args)], env=env, capture_output=True, text=True,
                          timeout=60)  # fmt: skip


def mode(path: Path) -> int:
    return stat.S_IMODE(path.lstat().st_mode)


def everything(folder: Path) -> dict:
    return {str(p.relative_to(folder)): (mode(p), p.read_bytes() if p.is_file() else None)
            for p in sorted(folder.rglob("*"))}  # fmt: skip


# ---- the set-up -----------------------------------------------------------------------------------------


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="needs shellcheck")
def test_both_scripts_are_clean():
    assert subprocess.run(["shellcheck", str(POST), str(REMOTE)]).returncode == 0


def test_the_first_run_makes_the_way_in_and_the_second_changes_nothing(server):
    root, env, key = server
    done = remote(env, "--key", key, "--from", "203.0.113.7")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (
        "PASS. TRINETRA's server can hand in its documents, and do nothing else here."
        in done.stdout
    )
    assert "for TRINETRA's known hosts: ssh-ed25519 AAAAhost" in done.stdout
    asked = Path(env["FAKE_LOG"]).read_text()
    assert "--system" in asked and "--shell /bin/sh" in asked and "--no-create-home" in asked
    assert "usermod --password * trinetra-post" in asked  # no password, and no locked account
    lines = (root / "var/lib/trinetra-post/.ssh/authorized_keys").read_text().splitlines()
    assert lines[1:] == [
        'from="203.0.113.7",restrict,command="/usr/local/lib/sudarshan/trinetra-post" '
        f"{KEY} trinetra"
    ]
    program = root / "usr/local/lib/sudarshan/trinetra-post"
    assert program.read_bytes() == POST.read_bytes() and mode(program) == 0o755
    # root's own folders: the account cannot change its key or what the key runs
    assert mode(root / "var/lib/trinetra-post/.ssh") == 0o755
    assert mode(root / "var/lib/trinetra-post/state") == 0o700
    assert mode(root / "var/spool/sudarshan-signals/in") == 0o1733
    number = (root / "etc/sudarshan/signals.env").read_text().splitlines()[-1]
    assert number == "SUDARSHAN_SIGNALS_PUBLISHER_UID=4321"
    before = everything(root)
    again = remote(env, "--key", key, "--from", "203.0.113.7")
    assert again.returncode == 0 and "PASS. Nothing was changed" in again.stdout, again.stdout
    assert "\nchanged: " not in again.stdout and everything(root) == before


def test_a_new_key_or_address_takes_the_old_ones_place(server):
    root, env, key = server
    assert remote(env, "--key", key, "--from", "203.0.113.7").returncode == 0
    key.write_text(KEY.replace("b", "c") + "\r\n\r\n")  # as Windows saves it
    assert remote(env, "--key", key, "--from", "203.0.113.8,2001:db8::5").returncode == 0
    text = (root / "var/lib/trinetra-post/.ssh/authorized_keys").read_text()
    assert text.count("ssh-ed25519") == 1 and "c" * 43 in text and "b" * 43 not in text
    assert 'from="203.0.113.8,2001:db8::5",restrict' in text


def test_a_dry_run_changes_nothing(server):
    root, env, key = server
    before = everything(root)
    done = remote(env, "--key", key, "--from", "203.0.113.7", "--dry-run")
    assert done.returncode == 0 and "would change: new account trinetra-post" in done.stdout
    assert everything(root) == before and Path(env["FAKE_LOG"]).read_text() == ""


@pytest.mark.parametrize("text", [
    "-----BEGIN OPENSSH " + "PRIVATE KEY-----\nb3BlbnNzaC1rZXk\n",
    "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQC7 me\n",
    f'command="/bin/sh" {KEY}\n',
    f"{KEY}\n{KEY}\n",
    f'{KEY}" ssh-ed25519\n',  # the key goes on where it should end
    "",
])  # fmt: skip
def test_only_one_plain_public_key_is_taken(server, text):
    root, env, key = server
    key.write_text(text)
    done = remote(env, "--key", key, "--from", "203.0.113.7")
    assert done.returncode == 2 and "Nothing was changed." in done.stdout
    assert Path(env["FAKE_LOG"]).read_text() == "" and not (root / "var/lib/trinetra-post").exists()


@pytest.mark.parametrize("where", ["", "*", "203.0.113.0/24", "trinetra.example", "203.0.113.256",
                                   '203.0.113.7",command="/bin/sh', ",".join(f"192.0.2.{n}" for n in range(1, 6))])  # fmt: skip
def test_only_plain_addresses_are_taken(server, where):
    root, env, key = server
    done = remote(env, "--key", key, "--from", where)
    assert done.returncode == 2 and not (root / "var/lib/trinetra-post").exists()


def test_another_account_of_that_name_or_one_in_other_groups_is_refused(server):
    root, env, key = server
    listed = Path(env["FAKE_PASSWD"])
    kept = listed.read_text()
    listed.write_text(kept + "trinetra-post:x:1001:1001::/home/someone:/bin/bash\n")
    done = remote(env, "--key", key, "--from", "203.0.113.7")
    assert done.returncode == 2 and "another account named trinetra-post" in done.stdout
    listed.write_text(kept + "trinetra-post:x:4321:4321::/var/lib/trinetra-post:/bin/sh\n")
    done = remote(
        env | {"FAKE_GROUPS": "trinetra-post sudo"}, "--key", key, "--from", "203.0.113.7"
    )
    assert done.returncode == 2 and "in other groups too (trinetra-post sudo)" in done.stdout
    assert not (root / "var/lib/trinetra-post").exists()


def test_taken_away_the_letterbox_believes_no_account_that_gets_the_number_next(server):
    root, env, key = server
    assert remote(env, "--key", key, "--from", "203.0.113.7").returncode == 0
    done = remote(env, "--remove")
    assert done.returncode == 0 and "PASS. The way is shut." in done.stdout
    assert done.stdout.index("the key is gone") < done.stdout.index(
        "the account trinetra-post is gone"
    )
    assert not (root / "etc/sudarshan/signals.env").exists()
    assert not (root / "var/lib/trinetra-post").exists()
    assert not (root / "usr/local/lib/sudarshan/trinetra-post").exists()
    assert "trinetra-post" not in Path(env["FAKE_PASSWD"]).read_text()
    again = remote(env, "--remove")
    assert again.returncode == 0 and "There was nothing to take away." in again.stdout


def test_taking_it_away_leaves_the_number_of_a_publisher_that_is_not_this_one(server):
    root, env, _key = server
    named = root / "etc/sudarshan/signals.env"
    named.write_text("SUDARSHAN_SIGNALS_PUBLISHER_UID=1500\n")
    assert remote(env, "--remove").returncode == 0 and named.exists()


# ---- what the key may do ----------------------------------------------------------------------------------


@pytest.fixture
def box(tmp_path):
    folder = tmp_path / "var/spool/sudarshan-signals/in"
    folder.mkdir(parents=True)
    folder.chmod(0o1733)
    state = tmp_path / "var/lib/trinetra-post/state"
    state.mkdir(parents=True)
    return tmp_path, folder, state / "sent"


def hand_in(root: Path, asked: str | None, body: bytes = b""):
    env = {"PATH": os.environ["PATH"]} | ({} if asked is None else {"SSH_ORIGINAL_COMMAND": asked})
    return subprocess.run(["bash", str(POST), str(root)], env=env, input=body, capture_output=True,
                          timeout=30)  # fmt: skip


def test_a_document_comes_whole_into_the_letterbox_and_its_reader_takes_it(box):
    root, folder, sent = box
    body = '{"v":1,"label":"ઉપર"}'.encode()
    done = hand_in(root, f"{AT}-12 {len(body)}", body)
    assert (done.returncode, done.stdout, done.stderr) == (0, b"taken\n", b"")
    path = folder / f"{AT}-12.json"
    assert path.read_bytes() == body and mode(path) == 0o644 and os.listdir(folder) == [path.name]
    assert sent.read_text() == f"{AT}-12\n"
    scan = Letterbox(folder, os.geteuid()).scan()
    assert [one.name for one in scan.found] == [path.name] and scan.refused == []


def test_check_says_ready_and_leaves_nothing(box):
    root, folder, sent = box
    done = hand_in(root, "check")
    assert (done.returncode, done.stdout) == (0, b"ready\n") and os.listdir(folder) == []
    assert not sent.exists()


@pytest.mark.parametrize("asked", [
    None, "", "id", "check; id", f"{AT}-1", f"{AT}-1 5; id", f"{AT}-1 5\nid", "../../x 5", f"{AT}/-1 5",
    f"{AT}-1 0", f"{AT}-1 16385", f"{AT}-1 99999", f"{AT}-1234567890 5", "$(id) 5", f" {AT}-1 5",
    "/usr/lib/openssh/sftp-server",
])  # fmt: skip
def test_anything_else_is_refused_and_writes_nothing(box, asked):
    root, folder, _sent = box
    done = hand_in(root, asked, b"hello")
    assert done.returncode == 2 and done.stdout == b"" and done.stderr.startswith(b"refused: ")
    assert os.listdir(folder) == []


@pytest.mark.parametrize(("said", "came"), [(10, 5), (5, 10), (16_384, 40_000)])
def test_a_document_that_broke_half_way_or_is_too_long_leaves_nothing(box, said, came):
    root, folder, _sent = box
    done = hand_in(root, f"{AT}-1 {said}", b"x" * came)
    assert done.returncode == 2 and b"not as long as was said" in done.stderr
    assert os.listdir(folder) == []


def test_what_nobody_collects_is_kept_to_the_newest_three_hundred(box):
    root, folder, sent = box
    names = [f"{AT + n}-{n}" for n in range(1, 301)]
    for name in names:
        (folder / f"{name}.json").write_text("{}")
    sent.write_text("".join(f"{name}\n" for name in names) + "")
    assert hand_in(root, f"{AT + 301}-301 2", b"{}").returncode == 0
    there = {path.name for path in folder.iterdir()}
    assert len(there) == 300 and f"{names[0]}.json" not in there and f"{AT + 301}-301.json" in there
    assert sent.read_text().splitlines() == [*names[1:], f"{AT + 301}-301"]


def test_without_a_letterbox_it_says_so(tmp_path):
    done = hand_in(tmp_path, "check")
    assert done.returncode == 2 and b"no letterbox on this server" in done.stderr


def test_the_scripts_name_no_path_of_another_system():
    ours = ("/etc/sudarshan", "/etc/ssh/ssh_host_ed25519_key.pub", "/var/lib/", "/var/spool/sudarshan-signals",
            "/usr/local/lib/sudarshan", "/usr/bin", "/bin", "/run/sshd", "/dev/null", "/usr/bin/env")  # fmt: skip
    for script in (POST, REMOTE):
        code = "\n".join(
            line for line in script.read_text().splitlines() if not line.lstrip().startswith("#")
        )
        for path in re.findall(r"(?<![\w$}.])/(?:etc|var|usr|run|home|opt|root|srv)[\w./-]*", code):
            assert path.startswith(ours), (script.name, path)
