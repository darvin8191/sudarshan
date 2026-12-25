"""What becomes of a Python package a release no longer asks for (M18.11; OpenAlgo's orjson, v0.28.0).

``uv pip install -r`` adds and changes packages and never removes one, so a package dropped for a
hole nobody has fixed stayed on the server for good, and plotly and curl_cffi use orjson whenever it
is there. ``packages_tidy`` in the deploy tool removes it inside the install. The whole tool runs on
the fake server of ``test_deploy_calendar.py``; the fake uv here keeps an environment and answers as
uv does, and one test asks the real uv, where there is one, for the words the tool reads.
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
# what the fake git says HEAD is before an install, and an earlier release
PREV = "0123456789abcdef0123456789abcdef01234567"
OLDER = "89abcdef0123456789abcdef0123456789abcdef"

# git show REF:requirements-nginx.txt prints web/list-REF; a checkout puts that release's list in the app
FAKE_GIT = r"""
case " $* " in
    *" show "*) cat "${FAKE_WEB}/list-$(sed -E 's/:.*//' <<< "${!#}")" ;;
    *" checkout "*) ref="${!#}"; cp "${FAKE_WEB}/list-${ref##*/}" "$2/requirements-nginx.txt" ;;
    *" rev-parse "*) echo 0123456789abcdef0123456789abcdef01234567 ;;
esac
"""

# The environment is web/env: a file a package, its version, then the packages it needs, one a line.
FAKE_UV = r"""
env="${FAKE_WEB:?}/env"; what="$2"; name="${!#}"
case "${what}" in
    install)
        while IFS='=' read -r pkg _ version; do
            [[ "${pkg}" =~ ^[A-Za-z] ]] || continue
            needs=""
            if [[ -f "${env}/${pkg}" ]]; then needs="$(tail -n +2 "${env}/${pkg}")"; fi
            if [[ "${pkg}==${version}" == "kaleido==1.5.2" ]]; then needs=""; fi   # it needs no orjson
            printf '%s\n%s\n' "${version}" "${needs}" > "${env}/${pkg}"
        done < "${name}" ;;
    show)
        [[ -f "${env}/${name}" ]] || { echo "warning: Package(s) not found for: ${name}" >&2; exit 1; }
        by="$(cd "${env}" && grep -lx -- "${name}" * | paste -sd, | sed 's/,/, /g')"
        printf 'Name: %s\nVersion: %s\nLocation: /venv\nRequires:\nRequired-by: %s\n' \
            "${name}" "$(head -n 1 "${env}/${name}")" "${by}" ;;
    uninstall)
        [[ ! -f "${FAKE_WEB}/env-locked" ]] || exit 2
        echo "${FAKE_SUDO_USER:-none} ${name}" >> "${FAKE_WEB}/uninstalled"
        rm -- "${env:?}/${name:?}" ;;
esac
"""


def _box(tmp_path: Path, *, prev: str, new: str, env: dict[str, str]) -> Box:
    """v1.0.0 (``prev`` is its list) installed, v1.0.1 (``new``) published, ``env`` what is there."""
    box = install_box(tmp_path)
    _shim(box.bin, "git", FAKE_GIT)
    _shim(box.bin, "uv", FAKE_UV)
    (box.web / f"list-{PREV}").write_text(prev)
    (box.web / "list-v1.0.1").write_text(new)
    (box.web / "env").mkdir()
    for name, held in env.items():
        (box.web / "env" / name).write_text("\n".join([*held.split(), ""]))
    return box


def _env(box: Box) -> dict[str, str]:
    return {f.name: f.read_text().splitlines()[0] for f in sorted((box.web / "env").iterdir())}


LIST = "# the web app\nflask==3.1.3\nkaleido==1.3.0\norjson==3.11.9\nplotly==6.6.0\n"
DROPPED = "# the web app\nflask==3.1.3\nkaleido==1.5.2\nplotly==6.6.0\n"
THERE = {"flask": "3.1.3", "kaleido": "1.3.0 orjson", "orjson": "3.11.9", "plotly": "6.6.0"}


@whole_tool
def test_a_package_the_release_dropped_is_removed_and_nothing_else_is(tmp_path):
    """The owner's own packages (no release asked for them) and a new pin are left as they are."""
    box = _box(tmp_path, prev=LIST, new=DROPPED, env={**THERE, "ta-lib": "0.6.4", "pip": "26.0"})
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert _env(box) == {
        "flask": "3.1.3",
        "kaleido": "1.5.2",
        "pip": "26.0",
        "plotly": "6.6.0",
        "ta-lib": "0.6.4",
    }
    assert "packages: removed orjson 3.11.9: v1.0.1 does not ask for it" in done.stdout
    (by,) = (box.web / "uninstalled").read_text().splitlines()
    service = re.search(r"^SVC_USER=(\S+)", (box.etc / "deploy.env").read_text(), re.M).group(1)
    assert by == f"{service} orjson"  # OpenAlgo's own user, never root on its behalf


@whole_tool
def test_a_release_installed_by_an_older_tool_is_caught_up_with(tmp_path):
    """The tool is always one install behind the release that brings it, so what v1.0.0's own install
    left is found through the release that install replaced (its kept backup names it)."""
    box = _box(tmp_path, prev=DROPPED, new=DROPPED, env={**THERE, "kaleido": "1.5.2"})
    (box.web / f"list-{OLDER}").write_text(LIST)
    kept = box.backups / "20261001-170000-v1.0.0"
    kept.mkdir()
    (kept / "prev_ref").write_text(f"{OLDER}\n")
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert set(_env(box)) == {"flask", "kaleido", "plotly"}


@whole_tool
def test_a_dropped_package_something_installed_needs_stays(tmp_path):
    """Two that only need each other go, whatever their order; one the owner's package needs stays."""
    env = {**THERE, "aa-inner": "1", "zz-outer": "2 aa-inner", "shared": "3", "mine": "4 shared"}
    prev = LIST + "Aa_Inner==1\nzz.outer==2\nshared==3\n"
    box = _box(tmp_path, prev=prev, new=DROPPED, env=env)
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert set(_env(box)) == {"flask", "kaleido", "plotly", "shared", "mine"}


@whole_tool
def test_a_rollback_installs_the_dropped_package_again(tmp_path):
    box = _box(tmp_path, prev=LIST, new=DROPPED, env=THERE)
    box.migrations = "1"
    done = box.run()
    assert done.returncode == 1 and "rollback done" in done.stdout, done.stdout + done.stderr
    assert (box.web / "uninstalled").read_text().endswith(" orjson\n")  # it had gone
    assert _env(box) == {
        "flask": "3.1.3",
        "kaleido": "1.3.0",
        "orjson": "3.11.9",
        "plotly": "6.6.0",
    }


MANY = "".join(f"p{i}==1\n" for i in range(12))


@whole_tool
@pytest.mark.parametrize(
    ("prev", "new", "says"),
    [(LIST, "# nothing could be read\n", False), (LIST + MANY, DROPPED, True)],
    ids=["an empty list", "more than one release drops"],
)
def test_a_list_that_was_not_read_whole_removes_nothing(tmp_path, prev, new, says):
    env = {**THERE, **{f"p{i}": "1" for i in range(12)}}
    box = _box(tmp_path, prev=prev, new=new, env=env)
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert set(_env(box)) == set(env)
    assert ("too many to be one release's: none is removed" in done.stdout) is says


@whole_tool
def test_a_package_that_will_not_go_does_not_stop_the_install(tmp_path):
    box = _box(tmp_path, prev=LIST, new=DROPPED, env=THERE)
    (box.web / "env-locked").write_text("")
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert box.deployed() == "v1.0.1" and "orjson" in _env(box)
    assert done.stdout.count("WARNING: packages: orjson could not be removed") == 1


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
def test_the_real_uv_says_who_needs_a_package_and_removes_only_the_one_named(tmp_path):
    """``Required-by:`` is uv's own wording; what a package needs only for an extra is not a need."""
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
    _installed(site, "shared", "1.0")
    _installed(site, "mine", "1.0", ("shared", 'orjson; extra == "fast"'))
    (app / "requirements-nginx.txt").write_text("flask==3.1.3\n")
    script = "\n".join(
        [
            "set -Eeuo pipefail",
            f'APP_DIR="{app}"; tag=v2; prev_ref={PREV}',
            'log() { echo "$*"; }',
            'as_svc() { if [[ "$1" == git ]]; then printf "orjson==3.11.9\\nshared==1.0\\n"; else "$@"; fi; }',
            re.search(r"^PKG_MOST=\d+", DEPLOY_TOOL.read_text(), re.M).group(0),
            _function("pkg_names"),
            _function("packages_tidy").replace("/usr/local/bin/uv", str(uv)),
            "packages_tidy",
        ]
    )
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "packages: removed orjson 3.11.9: v2 does not ask for it\n", done.stderr
    left = sorted(info.name for info in site.glob("*.dist-info"))
    assert left == ["mine-1.0.dist-info", "shared-1.0.dist-info"]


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
