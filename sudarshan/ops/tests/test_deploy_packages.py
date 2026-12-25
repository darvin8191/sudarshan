"""The Python packages a release takes off the server (M0.1; OpenAlgo's orjson, v0.28.0).

``uv pip install -r`` adds and changes packages and never removes one. A package that must not stay is
named, with its reason, in ``ops/deploy/packages-out.conf``; ``packages_out`` in the deploy tool takes
out those and nothing else, and works nothing out from which package needs which: uv does not say
that ``httpx[http2]`` needs h2, so a guess from it once took a package the app needs (review of
v0.28.0). What went is noted in the install's backup folder and put back by a rollback.

The whole tool runs on the fake server of ``test_deploy_calendar.py``; the fake uv here keeps an
environment and answers as uv does, and one test asks the real uv, where there is one, for the words
the tool reads.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from test_deploy_calendar import DEPLOY_TOOL, Box, _function, _shim, whole_tool
from test_deploy_notices import install_box

ROOT = Path(__file__).resolve().parents[3]
OUT_LIST = ROOT / "sudarshan" / "ops" / "deploy" / "packages-out.conf"
PREV = (
    "0123456789abcdef0123456789abcdef01234567"  # what the fake git says HEAD is before an install
)

# git show REF:PATH prints web/tree/<REF>/<file>, and fails for a file the release does not have; a
# checkout puts that release's requirement list in the app.
FAKE_GIT = r"""
case " $* " in
    *" show "*) at="${!#}"; ref="${at%%:*}"; echo "${at#*:}" >> "${FAKE_WEB}/read"
        cat "${FAKE_WEB}/tree/${ref##*/}/$(basename "${at#*:}")" ;;
    *" checkout "*) ref="${!#}"; cp "${FAKE_WEB}/tree/${ref##*/}/requirements-nginx.txt" "$2/" ;;
    *" rev-parse "*) echo 0123456789abcdef0123456789abcdef01234567 ;;
esac
"""

# The environment is web/env: a file a package, holding its version.
FAKE_UV = r"""
env="${FAKE_WEB:?}/env"; what="$2"; name="${!#}"
put() {   # NAME[extra]==VERSION
    [[ "$1" =~ ^[A-Za-z] ]] || return 0
    local pkg="${1%%==*}"; echo "${1#*==}" > "${env}/${pkg%%[*}"
}
case "${what}" in
    install)
        if [[ " $* " == *" -r "* ]]; then while IFS= read -r line; do put "${line}"; done < "${name}"
        else for each in "$@"; do if [[ "${each}" == *==* ]]; then put "${each}"; fi; done; fi ;;
    show)
        [[ -f "${env}/${name}" ]] || { echo "warning: Package(s) not found for: ${name}" >&2; exit 1; }
        printf 'Name: %s\nVersion: %s\nLocation: /venv\nRequires:\nRequired-by:\n' \
            "${name}" "$(cat "${env}/${name}")" ;;
    uninstall)
        [[ ! -f "${FAKE_WEB}/env-locked" ]] || exit 2
        echo "${FAKE_SUDO_USER:-none} ${name}" >> "${FAKE_WEB}/uninstalled"
        rm -- "${env:?}/${name:?}" ;;
esac
"""


def _box(tmp_path: Path, *, prev: str, new: str, env: dict[str, str], out: str | None) -> Box:
    """v1.0.0 (``prev`` is its requirement list) installed, v1.0.1 (``new``, and ``out`` its list of
    packages to take out) published, ``env`` what is installed."""
    box = install_box(tmp_path)
    _shim(box.bin, "git", FAKE_GIT)
    _shim(box.bin, "uv", FAKE_UV)
    for ref, files in {
        PREV: {"requirements-nginx.txt": prev},
        "v1.0.1": {"requirements-nginx.txt": new, "packages-out.conf": out},
    }.items():
        (box.web / "tree" / ref).mkdir(parents=True)
        for name, text in files.items():
            if text is not None:
                (box.web / "tree" / ref / name).write_text(text)
    (box.web / "env").mkdir()
    for name, version in env.items():
        (box.web / "env" / name).write_text(f"{version}\n")
    return box


def _env(box: Box) -> dict[str, str]:
    return {f.name: f.read_text().strip() for f in sorted((box.web / "env").iterdir())}


LIST = "# the web app\nflask==3.1.3\nhttpx[http2]==0.28.1\nh2==4.4.1\norjson==3.11.9\n"
DROPPED = "# the web app\nflask==3.1.3\nhttpx[http2]==0.28.1\n"
OUT = "# why\norjson   # holes with no fixed release\n"
THERE = {"flask": "3.1.3", "h2": "4.4.1", "httpx": "0.28.1", "orjson": "3.11.9"}


@whole_tool
def test_only_what_the_release_names_is_taken_out(tmp_path):
    """h2 is pinned no more and httpx needs it through an extra, which uv does not say; the owner's own
    package is nobody's business. Both stay."""
    box = _box(tmp_path, prev=LIST, new=DROPPED, env={**THERE, "ta-lib": "0.6.4"}, out=OUT)
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert set(_env(box)) == {"flask", "h2", "httpx", "ta-lib"}
    assert "packages: took out orjson 3.11.9" in done.stdout
    (by,) = (box.web / "uninstalled").read_text().splitlines()
    service = re.search(r"^SVC_USER=(\S+)", (box.etc / "deploy.env").read_text(), re.M).group(1)
    assert by == f"{service} orjson"  # OpenAlgo's own user, never root on its behalf
    (bdir,) = box.backups.iterdir()
    assert (bdir / "packages-out.txt").read_text() == "orjson==3.11.9\n"


@whole_tool
def test_a_release_after_the_one_that_dropped_it_takes_it_out_and_a_rollback_puts_it_back(tmp_path):
    """The owner's server: v0.28.0 was installed by the tool of v0.27.0, which left orjson there, so the
    release running no longer lists it. An install that fails must still end where it began."""
    box = _box(tmp_path, prev=DROPPED, new=DROPPED, env=THERE, out=OUT)
    before = _env(box)
    box.migrations = "1"
    done = box.run()
    assert done.returncode == 1 and "rollback done" in done.stdout, done.stdout + done.stderr
    assert (box.web / "uninstalled").read_text().endswith(" orjson\n")  # it had gone
    assert "packages: put back orjson==3.11.9" in done.stdout
    assert _env(box) == before
    box.migrations = "0"
    again = box.run()
    assert again.returncode == 0, again.stdout + again.stderr
    assert "orjson" not in _env(box)


@whole_tool
@pytest.mark.parametrize(
    ("new", "out", "says"),
    [
        (LIST, "Or_JSON  # x\n", "packages: or-json stays: v1.0.1 asks for it"),
        ("# nothing could be read\n", OUT, "WARNING: packages: the list v1.0.1 asks for"),
        (DROPPED, "# nothing to take out\nnumba  # not installed\n", ""),
    ],
    ids=["the release asks for it", "its list cannot be read", "not installed"],
)
def test_nothing_else_is_ever_taken_out(tmp_path, new, out, says):
    new = new.replace("orjson==", "or.json==") if "stays" in says else new
    box = _box(tmp_path, prev=LIST, new=new, env={**THERE, "or-json": "1"}, out=out)
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert set(THERE) <= set(_env(box)) and "or-json" in _env(box)
    assert says in done.stdout and "took out" not in done.stdout


@whole_tool
@pytest.mark.parametrize("out", [None, "# nothing to take out\n"], ids=["no list", "no name"])
def test_a_release_that_names_nothing_says_nothing_and_reads_nothing_more(tmp_path, out):
    box = _box(tmp_path, prev=LIST, new=DROPPED, env=THERE, out=out)
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "packages:" not in done.stdout and _env(box).keys() == THERE.keys()
    read = (box.web / "read").read_text().splitlines()
    assert read == ["sudarshan/ops/deploy/packages-out.conf"]


@whole_tool
def test_a_package_that_will_not_go_does_not_stop_the_install(tmp_path):
    box = _box(tmp_path, prev=LIST, new=DROPPED, env=THERE, out=OUT)
    (box.web / "env-locked").write_text("")
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert box.deployed() == "v1.0.1" and "orjson" in _env(box)
    assert "WARNING: packages: orjson 3.11.9 could not be taken out" in done.stdout


def _canonical(text: str) -> set[str]:
    names = re.findall(r"(?m)^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", text)
    return {re.sub(r"[-_.]+", "-", name).lower() for name in names}


def test_the_shipped_list_names_no_package_the_release_asks_for_and_gives_each_a_reason():
    lines = [line for line in OUT_LIST.read_text(encoding="utf-8").splitlines() if line.strip()]
    entries = [line for line in lines if not line.startswith("#")]
    assert [line.split("#")[0].strip() for line in entries] == ["orjson"]
    assert all(len(line.partition("#")[2].strip()) > 20 for line in entries)
    asked = _canonical((ROOT / "requirements-nginx.txt").read_text(encoding="utf-8"))
    locked = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    assert len(asked) > 100
    assert not _canonical("\n".join(entries)) & (asked | {each["name"] for each in locked})


# ---- the real uv ------------------------------------------------------------------------------


def _installed(site: Path, name: str, version: str, needs: tuple[str, ...] = ()) -> None:
    """A package as an installer leaves it: a module, and its dist-info with a RECORD."""
    (site / f"{name}.py").write_text("")
    info = site / f"{name}-{version}.dist-info"
    info.mkdir()
    lines = [f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"]
    lines += [f"Requires-Dist: {each}\n" for each in needs]
    (info / "METADATA").write_text("".join(lines))
    (info / "INSTALLER").write_text("uv")
    files = [f"{name}.py", *(f"{info.name}/{each}" for each in ("METADATA", "INSTALLER", "RECORD"))]
    (info / "RECORD").write_text("".join(f"{each},,\n" for each in files))


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")
def test_the_real_uv_is_read_right_and_removes_only_the_one_named(tmp_path):
    """``Version:`` is uv's own wording; a package that uses orjson when it is there stays."""
    app, uv = tmp_path / "app", shutil.which("uv")
    app.mkdir()
    made = subprocess.run(
        [uv, "venv", "--quiet", "--offline", "--python", sys.executable, str(app / ".venv")],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert made.returncode == 0, made.stderr
    (site,) = (app / ".venv").glob("lib/python3*/site-packages")
    _installed(site, "orjson", "3.11.9")
    _installed(site, "plotly", "6.6.0", ('orjson; extra == "fast"',))
    show = 'case "${!#}" in *requirements-nginx.txt) echo plotly==6.6.0 ;; *out.conf) echo "orjson # x" ;; esac'
    tool = DEPLOY_TOOL.read_text()
    script = "\n".join(
        [
            "set -Eeuo pipefail",
            f'APP_DIR="{app}"; bdir="{tmp_path}"; tag=v2',
            'log() { echo "$*"; }',
            f'as_svc() {{ if [[ "$1" == git ]]; then {show}; else "$@"; fi; }}',
            *re.findall(r"^(?:PKG_LIST|UV_PIP)=.*", tool, re.M),
            *map(_function, ("pkg_names", "release_names", "packages_out")),
            "packages_out",
        ]
    ).replace("/usr/local/bin/uv", str(uv))
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("packages: took out orjson 3.11.9 ("), done.stderr
    assert (tmp_path / "packages-out.txt").read_text() == "orjson==3.11.9\n"
    assert [info.name for info in site.glob("*.dist-info")] == ["plotly-6.6.0.dist-info"]


# ---- the server is ARM64 ----------------------------------------------------------------------

SERVER_PYTHON = 12  # the 3.x of the server and of CI: a package with no wheel for it is built there


def _runs_on_the_server(wheel: str) -> bool:
    """name-version(-build)-python-abi-platform.whl on 64-bit ARM Linux with glibc."""
    python, abi, platform = (part.split(".") for part in wheel.removesuffix(".whl").split("-")[-3:])
    if not any(p == "any" or ("manylinux" in p and "aarch64" in p) for p in platform):
        return False
    if "none" in abi or "abi3" in abi:
        minors = [int(tag[3:] or 0) for tag in python if re.fullmatch(r"(py|cp)3\d*", tag)]
        return any(minor <= SERVER_PYTHON for minor in minors)
    return f"cp3{SERVER_PYTHON}" in abi


def test_every_locked_package_has_a_wheel_for_the_server():
    """A small ARM64 server that has to build a package from its source can fail the install."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    packages = [each for each in lock["package"] if "registry" in each["source"]]
    assert len(packages) > 200
    without = {
        each["name"]
        for each in packages
        if not any(_runs_on_the_server(w["url"].rsplit("/", 1)[1]) for w in each.get("wheels", []))
    }
    assert without == {"pywin32"}  # for Windows only
