"""Security review v0.21.0 (S1, S5): the release's frontend is installed only when it matches the
checksum the release publishes, and only its ``dist/`` folder is taken out of the tarball.

The whole tool runs on the fake server of ``test_deploy_calendar.py``. What these pin:

  A release that has the tarball and not its ``.sha256`` is not installed. The build uploads the two
  one after the other, so a run of the timer can land between them; before this the tool said
  "continuing without checksum" and installed a frontend nothing had checked.
  A checksum that cannot be fetched, is empty, is not 64 hex characters or names another file is a
  mismatch: nothing is installed, and OpenAlgo is never stopped.
  A tarball that holds more than ``dist/`` leaves nothing else in the app's frontend folder.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import tarfile

import pytest
from test_deploy_calendar import Box, whole_tool
from test_deploy_notices import install_box

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

ASSET_URL, SUM_URL = "https://example.invalid/d", "https://example.invalid/s"


def release(box: Box, *, with_sum: bool) -> None:
    """The latest release as GitHub lists it, with or without the checksum beside the tarball."""
    assets = [{"name": "frontend-dist.tar.gz", "browser_download_url": ASSET_URL}]
    if with_sum:
        assets.append({"name": "frontend-dist.tar.gz.sha256", "browser_download_url": SUM_URL})
    api = f"https://api.github.com/repos/{box.OWNER_REPO}/releases/latest"
    box.serve(api, json.dumps({"tag_name": "v1.0.1", "assets": assets}).encode())


def untouched(box: Box) -> bool:
    """Nothing of the release went in: the page, the recorded release, and no extraction at all."""
    sudo = box.web / "sudo"
    extracted = "tar -xzf -" in sudo.read_text() if sudo.exists() else False
    page = (box.app / "frontend" / "dist" / "index.html").read_text()
    return (
        page == "old" and (box.state / "deployed_tag").read_text() == "v1.0.0\n" and not extracted
    )


@whole_tool
def test_a_release_without_its_checksum_is_not_installed(tmp_path):
    box = install_box(tmp_path)
    release(box, with_sum=False)
    done = box.run()
    assert untouched(box), done.stdout + done.stderr
    assert "has no frontend-dist.tar.gz.sha256 asset - not deploying" in done.stdout
    assert "without checksum" not in done.stdout
    assert list(box.backups.iterdir()) == []  # refused before a backup folder was made

    release(box, with_sum=True)  # the build has attached it: the next run installs
    again = box.run()
    assert again.returncode == 0, again.stdout + again.stderr
    assert (box.app / "frontend" / "dist" / "index.html").read_text() == "new"
    assert "checksum OK" in again.stdout


@whole_tool
@pytest.mark.parametrize(
    ("body", "code"),
    [
        (b"0" * 64 + b"  frontend-dist.tar.gz\n", "200"),  # another file's
        (b"", "200"),  # empty
        (b"not-a-checksum\n", "200"),
        (b"<html>Not Found</html>", "404"),  # could not be fetched
    ],
    ids=["another", "empty", "no-hex", "not-fetched"],
)
def test_a_checksum_that_does_not_match_stops_the_install(tmp_path, body, code):
    box = install_box(tmp_path)
    box.serve(SUM_URL, body, code)
    done = box.run()
    assert done.returncode == 1, done.stdout + done.stderr
    assert untouched(box), done.stdout + done.stderr
    assert "checksum mismatch for frontend-dist.tar.gz - not deploying" in done.stdout


@whole_tool
def test_only_the_dist_folder_is_taken_out_of_the_tarball(tmp_path):
    box = install_box(tmp_path)
    asset = io.BytesIO()
    with tarfile.open(fileobj=asset, mode="w:gz") as tar:
        for name, text in (("dist/index.html", b"new"), ("planted.txt", b"x"), ("src/a.ts", b"y")):
            member = tarfile.TarInfo(name)
            member.size = len(text)
            tar.addfile(member, io.BytesIO(text))
    dist = asset.getvalue()
    box.serve(ASSET_URL, dist)
    box.serve(SUM_URL, f"{hashlib.sha256(dist).hexdigest()}  frontend-dist.tar.gz\n".encode())
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    frontend = box.app / "frontend"
    assert (frontend / "dist" / "index.html").read_text() == "new"
    assert sorted(path.name for path in frontend.iterdir()) == ["dist"]
