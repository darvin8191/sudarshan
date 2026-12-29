"""M18.x: the notice file the deploy tool and the backup job write, and the small readers around it.

``events.py`` is the format both writers and the one reader (``alerts/notices.py``) share; a line
that cannot be used is skipped and nothing here ever raises. ``files.py`` is how every reader opens a
file another program writes (never a FIFO, never a symlink, never more than it needs), and
``release.py`` reads the installed release tag from ``deployed_tag``.
"""

from __future__ import annotations

import fcntl
import json
import os
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from sudarshan.ops import events
from sudarshan.ops.events import Event, parse_line, read_events, record
from sudarshan.ops.files import read_regular
from sudarshan.ops.release import installed_release
from sudarshan.tests.fdwatch import FdWatch

NOW = 1_792_000_000.0  # 2026-10-14, a number the tests only compare


def line(**fields) -> str:
    base = {"v": "1", "id": "deploy-1", "src": "deploy", "kind": "installed", "at": "1792000000"}
    return json.dumps(base | fields)


# ---- parse_line -------------------------------------------------------------------------------


def test_a_line_the_deploy_tool_writes_is_read():
    event = parse_line(line(run="20261014-1852-v0.3.3", tag="v0.3.3", backup="yes"))
    assert event == Event(
        "deploy-1", "installed", NOW, "20261014-1852-v0.3.3", "deploy",
        {"tag": "v0.3.3", "backup": "yes"},
    )  # fmt: skip
    assert event.fact("tag") == "v0.3.3" and event.fact("missing", "x") == "x"


def test_a_line_without_a_run_is_its_own_run():
    assert parse_line(line()).run == "deploy-1"
    assert parse_line(line(run="not valid!")).run == "deploy-1"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "[]",
        "null",
        '{"v": "1", "id": "a"',  # cut off by a crash
        line(v="2"),  # a format this reader does not know
        line(id=""),
        line(id="has space"),
        line(id="a" * 121),
        line(id=5),
        line(kind="exploded"),  # a kind with no words
        line(src="somebody"),
        line(at="soon"),
        line(at="0"),
        line(at="-5"),
        line(at="nan"),
        line(at="inf"),
        line(at=None),
    ],
)
def test_a_line_that_cannot_be_used_is_skipped(text):
    assert parse_line(text) is None


def test_bytes_are_read_like_text():
    assert parse_line(line().encode()) is not None
    assert parse_line(b"\xff\xfe not utf-8") is None


def test_facts_are_short_single_line_plain_text():
    event = parse_line(line(tag="v1\nHACK\x00\x1b[31m", other="x" * 500, number=7, nested={"a": 1}))
    assert "\n" not in event.fact("tag") and "\x00" not in event.fact("tag")
    assert "\x1b" not in event.fact("tag")
    assert len(event.fact("other")) == events.MAX_VALUE
    assert event.fact("number") == "7"
    assert "nested" not in event.facts  # only strings and numbers are facts


def test_the_reserved_names_are_not_facts():
    event = parse_line(line(run="r1"))
    assert not {"v", "id", "src", "kind", "at", "run"} & set(event.facts)


# ---- read_events ------------------------------------------------------------------------------


def test_a_missing_or_unusable_file_has_no_events(tmp_path):
    assert read_events(tmp_path / "none.jsonl") == []
    assert read_events(tmp_path) == []  # a directory
    (tmp_path / "empty.jsonl").write_text("")
    assert read_events(tmp_path / "empty.jsonl") == []


def test_good_lines_are_read_around_bad_ones(tmp_path):
    path = tmp_path / "events.jsonl"
    path.write_text(
        "\n".join([line(id="a"), "garbage", "", line(id="b", kind="waiting"), '{"v":"1"'])
    )
    assert [e.id for e in read_events(path)] == ["a", "b"]


def test_a_last_line_without_its_newline_is_not_written_yet(tmp_path):
    """CLAUDE.md: read a file a killed process writes as possibly cut off. A power cut can keep a
    line's bytes and not its newline, and a writer still writing shows the same: whole JSON or
    not, it is not read (fails on the old code, which read a whole last line as written). The
    next record ends it first and writes its own line whole."""
    path = tmp_path / "events.jsonl"
    path.write_text(line(id="a") + "\n" + line(id="b", kind="waiting"))  # b: no newline yet
    assert [e.id for e in read_events(path)] == ["a"]
    path.write_bytes(line(id="a").encode())  # one line, cut off before its newline
    assert read_events(path) == []
    fields = {"kind": "waiting", "at": NOW, "run": "r", "src": "backup"}
    assert record(path, event_id="c", **fields) is True
    assert [e.id for e in read_events(path)] == ["a", "c"]
    assert path.read_text().endswith("}\n")


class _Syncs:
    """``events.os`` that notes each write, fsync and replace, with the file or folder each was
    made on, in order."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.names: dict[int, str] = {}

    def __getattr__(self, name):
        return getattr(os, name)

    def open(self, path, flags, *args):
        fd = os.open(path, flags, *args)
        self.names[fd] = Path(path).name or str(path)
        return fd

    def write(self, fd, data):
        self.calls.append(("write", self.names.get(fd, "?")))
        return os.write(fd, data)

    def fsync(self, fd):
        self.calls.append(("fsync", self.names.get(fd, "?")))
        return os.fsync(fd)

    def replace(self, src, dst):
        self.calls.append(("replace", Path(dst).name))
        return os.replace(src, dst)


def test_a_record_is_on_the_disk_before_it_says_true(tmp_path, monkeypatch):
    """v0.24.0 left open (a power cut): the line was written and never synced, so True could be
    taken back by a power cut, and with it a report the journal had claimed. Now the line is
    synced before True, the folder too when the file was made, and a line already there is
    synced again (its writer may have stopped before syncing it). Fails on the old code (no
    fsync at all)."""
    syncs = _Syncs()
    monkeypatch.setattr(events, "os", syncs)
    spool = tmp_path / "spool"
    path = spool / "events.jsonl"
    fields = {"kind": "waiting", "at": NOW, "run": "r", "src": "backup"}
    assert record(path, event_id="first", **fields) is True
    assert syncs.calls == [("write", "events.jsonl"), ("fsync", "events.jsonl"), ("fsync", "spool")]
    syncs.calls.clear()
    assert record(path, event_id="second", **fields) is True
    assert syncs.calls == [("write", "events.jsonl"), ("fsync", "events.jsonl")]
    syncs.calls.clear()
    assert record(path, event_id="first", **fields) is True  # there already: synced, not written
    assert syncs.calls == [("fsync", "events.jsonl")]


def test_a_compacted_file_is_on_the_disk_before_it_replaces_the_old_one(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    fields = {"kind": "waiting", "run": "r", "src": "backup"}
    for n in range(events.COMPACT_ABOVE):
        assert record(path, event_id=f"e{n}", at=NOW + n, **fields)
    syncs = _Syncs()
    monkeypatch.setattr(events, "os", syncs)
    assert record(path, event_id="last", at=NOW, **fields)  # past the threshold: compacted
    done = [call for call in syncs.calls if call[0] != "write"]
    assert done == [
        ("fsync", "events.jsonl"),  # the record, before anything else
        ("fsync", ".events.jsonl.new"),  # the new file, before it replaces the old one
        ("replace", "events.jsonl"),
        ("fsync", tmp_path.name),  # the folder, after
    ]
    assert len(read_events(path)) == events.KEEP_LINES and read_events(path)[-1].id == "last"


def test_a_folder_the_file_system_cannot_sync_is_not_a_failure(tmp_path, monkeypatch):
    import errno

    class NoFolderSync(_Syncs):
        def fsync(self, fd):
            if os.path.isdir(f"/proc/self/fd/{fd}"):
                raise OSError(errno.EINVAL, "not supported")
            return os.fsync(fd)

    monkeypatch.setattr(events, "os", NoFolderSync())
    fields = {"kind": "waiting", "at": NOW, "run": "r", "src": "backup"}
    assert record(tmp_path / "new" / "events.jsonl", event_id="x", **fields) is True


def test_a_symlink_in_place_of_the_file_is_not_followed(tmp_path):
    real = tmp_path / "real.jsonl"
    real.write_text(line() + "\n")
    link = tmp_path / "events.jsonl"
    link.symlink_to(real)
    assert read_events(link) == []
    assert len(read_events(real)) == 1


def test_a_fifo_in_place_of_the_file_never_hangs_the_reader(tmp_path):
    fifo = tmp_path / "events.jsonl"
    os.mkfifo(fifo)
    started = time.monotonic()
    assert read_events(fifo) == []
    assert time.monotonic() - started < 2


def test_a_huge_file_is_read_from_its_tail(tmp_path):
    path = tmp_path / "events.jsonl"
    filler = "x" * 1000
    rows = [line(id=f"old-{n}", pad=filler) for n in range(1500)] + [line(id="newest")]
    path.write_text("\n".join(rows) + "\n")
    assert path.stat().st_size > events.MAX_BYTES
    found = read_events(path)
    assert found and found[-1].id == "newest"
    assert all(e.id.startswith(("old-", "newest")) for e in found)  # whole lines only


# ---- record (the writers that run as the sudarshan user) --------------------------------------


def test_record_writes_one_private_line_the_reader_reads(tmp_path):
    path = tmp_path / "spool" / "events.jsonl"
    assert record(
        path, kind="waiting", event_id="backup-1", at=NOW, run="r1", src="backup", tag="v0.3.3"
    )  # fmt: skip
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    (event,) = read_events(path)
    assert (event.id, event.kind, event.at, event.run, event.src) == (
        "backup-1", "waiting", NOW, "r1", "backup",
    )  # fmt: skip
    assert event.fact("tag") == "v0.3.3"


def test_a_failed_backup_is_a_kind_the_reader_knows_and_has_its_own_file():
    assert "backup_failed" in events.KINDS
    assert events.BACKUP_SPOOL in events.DEFAULT_SPOOLS
    assert events.DEPLOY_SPOOL in events.DEFAULT_SPOOLS
    event = parse_line(
        line(
            kind="backup_failed", src="backup", id="backup-failed-20261027-space",
            run="backup-20261027-163102", why="space", free_gb="0.40", need_gb="1.20",
        )
    )  # fmt: skip
    assert (event.kind, event.src, event.run) == (
        "backup_failed", "backup", "backup-20261027-163102",
    )  # fmt: skip
    assert (event.fact("why"), event.fact("free_gb"), event.fact("need_gb")) == (
        "space", "0.40", "1.20",
    )  # fmt: skip


def test_record_does_not_write_an_id_twice(tmp_path):
    path = tmp_path / "events.jsonl"
    for _ in range(3):
        assert record(path, kind="installed", event_id="same", at=NOW, run="r", src="deploy")
    assert len(path.read_text().splitlines()) == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "exploded"},
        {"src": "somebody"},
        {"event_id": ""},
        {"event_id": "a b"},
        {"event_id": "x" * 121},
    ],
)
def test_record_refuses_what_a_reader_would_skip(tmp_path, bad):
    fields = {"kind": "installed", "event_id": "ok", "at": NOW, "run": "r", "src": "deploy"}
    path = tmp_path / "events.jsonl"
    assert record(path, **(fields | bad)) is False
    assert not path.exists()


def test_record_never_raises(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("not a folder")
    fields = {"kind": "installed", "event_id": "ok", "at": NOW, "run": "r", "src": "deploy"}
    assert record(blocker / "events.jsonl", **fields) is False  # the parent is a file
    (tmp_path / "events.jsonl").mkdir()
    assert record(tmp_path / "events.jsonl", **fields) is False  # the file is a directory


def test_record_will_not_write_through_a_symlink(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("keep")
    link = tmp_path / "events.jsonl"
    link.symlink_to(target)
    fields = {"kind": "installed", "event_id": "ok", "at": NOW, "run": "r", "src": "deploy"}
    assert record(link, **fields) is False
    assert target.read_text() == "keep"


def test_a_record_is_not_glued_to_a_line_a_crash_cut_off(tmp_path):
    """Review M2: a last line left without its newline swallowed the next record, and ``record``
    still said True, so nobody was ever told."""
    path = tmp_path / "events.jsonl"
    cut = '{"v":"1","id":"from-before","src":"backup","kind":"backup_failed","at":"17'
    path.write_text(cut)  # a crash between the bytes of a line
    fields = {"kind": "waiting", "at": NOW, "run": "r", "src": "backup"}
    assert record(path, event_id="after", **fields) is True
    assert [e.id for e in read_events(path)] == ["after"]  # on a line of its own
    assert path.read_text().startswith(cut + "\n")
    assert path.read_text().endswith("}\n")
    assert record(path, event_id="and-again", **fields) is True
    assert [e.id for e in read_events(path)] == ["after", "and-again"]
    assert "\n\n" not in path.read_text()  # a whole last line needs no extra newline


class _NarrowWrites:
    """``events.os`` with a ``write`` that takes at most a few bytes, as a pipe or a full disk may."""

    def __init__(self, take: int):
        self.take, self.calls = take, 0

    def __getattr__(self, name):
        return getattr(os, name)

    def write(self, fd, data):
        self.calls += 1
        return os.write(fd, bytes(data)[: self.take]) if self.take else 0


def test_a_write_that_takes_only_part_of_a_line_is_carried_on(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    narrow = _NarrowWrites(7)
    monkeypatch.setattr(events, "os", narrow)
    assert record(path, kind="waiting", event_id="whole", at=NOW, run="r", src="backup") is True
    assert narrow.calls > 5  # the line really did go in pieces
    assert [e.id for e in read_events(path)] == ["whole"]
    assert path.read_text().endswith("}\n")


def test_a_write_that_takes_nothing_is_a_failure_and_not_a_loop(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    monkeypatch.setattr(events, "os", _NarrowWrites(0))
    assert record(path, kind="waiting", event_id="never", at=NOW, run="r", src="backup") is False


def test_record_keeps_the_newest_lines_when_the_file_grows(tmp_path):
    path = tmp_path / "events.jsonl"
    for n in range(events.COMPACT_ABOVE + 1):
        assert record(path, kind="waiting", event_id=f"e{n}", at=NOW + n, run="r", src="backup")
    ids = [e.id for e in read_events(path)]
    assert len(ids) == events.KEEP_LINES
    assert ids[-1] == f"e{events.COMPACT_ABOVE}"
    assert ids[0] == f"e{events.COMPACT_ABOVE + 1 - events.KEEP_LINES}"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not list(tmp_path.glob(".*.new"))


def test_a_failed_compaction_does_not_undo_a_written_event(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"

    def broken(_path):
        raise OSError("disk full")

    monkeypatch.setattr(events, "_compact", broken)
    assert record(path, kind="waiting", event_id="e", at=NOW, run="r", src="backup") is True
    assert [e.id for e in read_events(path)] == ["e"]


def test_two_writers_appending_at_once_lose_nothing(tmp_path):
    path = tmp_path / "events.jsonl"

    def write(prefix: str) -> None:
        for n in range(40):
            record(path, kind="waiting", event_id=f"{prefix}{n}", at=NOW + n, run="r", src="backup")

    threads = [threading.Thread(target=write, args=(p,)) for p in "abc"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len({e.id for e in read_events(path)}) == 120


# ---- one writer at a time (v0.26.0) -----------------------------------------------------------

ROOT = Path(__file__).resolve().parents[3]
#: A second program that records one event and says what ``record`` answered.
OTHER = """
import sys
from sudarshan.ops.events import record
print(record(sys.argv[1], kind="waiting", event_id=sys.argv[2], at=1.8e9, run="r", src="backup"))
"""


def other_program(path: Path, event_id: str) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-c", OTHER, str(path), event_id],
        cwd=ROOT, stdout=subprocess.PIPE, text=True,
    )  # fmt: skip


def full_file(path: Path) -> None:
    """As many lines as a file has before the next record compacts it."""
    path.write_text("".join(line(id=f"old{n}") + "\n" for n in range(events.COMPACT_ABOVE)))


class _AtTheReplace:
    """``events.os`` that runs ``then`` once a compaction has read the file and written its shorter
    copy, just before that copy takes the file's place."""

    def __init__(self, then):
        self.then = then

    def __getattr__(self, name):
        return getattr(os, name)

    def replace(self, src, dst):
        self.then()
        return os.replace(src, dst)


def test_a_line_another_program_adds_during_a_compaction_is_kept(tmp_path, monkeypatch):
    """The backup and the restore test write one file from two processes. The second one records
    while the first is between reading the file and replacing it: its line went with the old file
    although its ``record`` had said True (fails on the old code). It now waits its turn, and
    writes into the new file."""
    path = tmp_path / "events.jsonl"
    full_file(path)
    started = []

    def second_writer():
        started.append(other_program(path, "from-the-other"))
        try:  # on the old code it is done at once; with the lock it is still waiting
            started[0].wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass

    monkeypatch.setattr(events, "os", _AtTheReplace(second_writer))
    try:
        assert record(path, kind="waiting", event_id="mine", at=NOW, run="r", src="backup") is True
        said, _ = started[0].communicate(timeout=30)
    finally:
        for program in started:
            program.kill()
            program.wait()
    assert said.strip() == "True"
    ids = [e.id for e in read_events(path)]
    assert ids[-2:] == ["mine", "from-the-other"]
    assert len(ids) == events.KEEP_LINES + 1  # compacted once, and nothing else lost
    assert not list(tmp_path.glob(".*.new"))


def test_programs_that_record_at_once_keep_every_line_through_compactions(tmp_path):
    """Four programs at once on a file at its limit: each line that ``record`` said True for is
    among the newest, whichever program compacted. (The case above is the proof: here the old
    code lost a line only when two of them happened to meet.)"""
    path = tmp_path / "events.jsonl"
    full_file(path)
    many = OTHER.replace("print(record(", "for n in range(30): print(record(").replace(
        "event_id=sys.argv[2]", 'event_id=f"{sys.argv[2]}{n}"'
    )
    programs = [
        subprocess.Popen(
            [sys.executable, "-c", many, str(path), f"p{k}-"], cwd=ROOT, stdout=subprocess.PIPE, text=True,
        )
        for k in range(4)
    ]  # fmt: skip
    try:
        said = [p.communicate(timeout=60)[0].split() for p in programs]
    finally:
        for program in programs:
            program.kill()
            program.wait()
    assert said == [["True"] * 30] * 4
    ids = [e.id for e in read_events(path)]
    assert {f"p{k}-{n}" for k in range(4) for n in range(30)} <= set(ids)
    assert len(ids) == len(set(ids))


def test_a_writer_that_never_finishes_costs_a_notice_and_never_a_hang(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    fields = {"kind": "waiting", "at": NOW, "run": "r", "src": "backup"}
    assert record(path, event_id="before", **fields) is True
    monkeypatch.setattr(events, "LOCK_WAIT_S", 0.2)
    held = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)
        started = time.monotonic()
        assert record(path, event_id="refused", **fields) is False
        assert 0.2 <= time.monotonic() - started < 5
        assert [e.id for e in read_events(path)] == ["before"]  # a reader takes no lock
    finally:
        os.close(held)  # and the lock goes with its holder
    assert record(path, event_id="after", **fields) is True
    assert [e.id for e in read_events(path)] == ["before", "after"]


def test_a_program_killed_with_the_lock_does_not_keep_it(tmp_path):
    """The lock is the kernel's, on the open file: nothing is left behind to clean up."""
    path = tmp_path / "events.jsonl"
    path.write_text(line(id="a") + "\n")
    hold = "import fcntl, sys, time; f = open(sys.argv[1], 'a'); fcntl.flock(f, fcntl.LOCK_EX); print('held', flush=True); time.sleep(60)"
    holder = subprocess.Popen(
        [sys.executable, "-c", hold, str(path)], stdout=subprocess.PIPE, text=True
    )
    try:
        assert holder.stdout.readline().strip() == "held"
    finally:
        holder.kill()
        holder.wait()
        holder.stdout.close()
    assert record(path, kind="waiting", event_id="b", at=NOW, run="r", src="backup") is True
    assert [e.id for e in read_events(path)] == ["a", "b"]


def test_a_record_leaves_no_file_open(tmp_path, monkeypatch):
    """The backup, the watch and the family service run for months: a record that succeeds, waits
    for another, or gives up closes what it opened."""
    path = tmp_path / "events.jsonl"
    fields = {"kind": "waiting", "at": NOW, "run": "r", "src": "backup"}
    assert record(path, event_id="first", **fields) is True
    open_files = FdWatch()
    for n in range(20):
        assert record(path, event_id=f"e{n}", **fields) is True
    monkeypatch.setattr(events, "LOCK_WAIT_S", 0.05)
    held = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert record(path, event_id="refused", **fields) is False
    finally:
        os.close(held)
    open_files.assert_clean()


# ---- files.read_regular -----------------------------------------------------------------------


def test_read_regular_reads_a_small_file_whole(tmp_path):
    path = tmp_path / "f"
    path.write_bytes(b"one\ntwo\n")
    assert read_regular(path, 100) == b"one\ntwo\n"
    assert read_regular(path, 8) == b"one\ntwo\n"  # exactly the limit is not cut


def test_read_regular_reads_the_tail_from_a_whole_line(tmp_path):
    path = tmp_path / "f"
    path.write_bytes(b"first\nsecond\nthird\n")
    assert read_regular(path, 14) == b"second\nthird\n"  # cut just after a line's end
    assert read_regular(path, 13) == b"third\n"  # the first line may be cut, so it is dropped
    assert read_regular(path, 5) == b""  # not one whole line fits


def test_read_regular_refuses_what_is_not_a_plain_file(tmp_path):
    assert read_regular(tmp_path / "missing", 10) is None
    assert read_regular(tmp_path, 10) is None
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    started = time.monotonic()
    assert read_regular(fifo, 10) is None
    assert time.monotonic() - started < 2
    real = tmp_path / "real"
    real.write_text("x")
    link = tmp_path / "link"
    link.symlink_to(real)
    assert read_regular(link, 10) is None


def test_read_regular_does_not_read_a_device_that_never_ends():
    assert read_regular(Path("/dev/zero"), 10) is None


# ---- release.installed_release ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "tag"),
    [
        ("v0.3.3\n", "v0.3.3"),
        ("v0.3.3", "v0.3.3"),
        ("  v10.20.30  \n", "v10.20.30"),
        ("", None),
        ("none\n", None),
        ("v0.3\n", None),
        ("v0.3.3-rc1\n", None),
        ("v0.3.3\nv0.3.4\n", None),
        ("0.3.3\n", None),
        ("v0.3.3" + " " * 100 + "x", None),  # longer than a tag can be
        ("v1.2.3\x00", None),
    ],
)
def test_the_installed_release_is_the_tag_in_the_file(tmp_path, text, tag):
    path = tmp_path / "deployed_tag"
    path.write_bytes(text.encode())
    assert installed_release(path) == tag


def test_the_installed_release_is_none_when_it_cannot_be_read(tmp_path):
    assert installed_release(tmp_path / "missing") is None
    assert installed_release(tmp_path) is None
    fifo = tmp_path / "deployed_tag"
    os.mkfifo(fifo)
    assert installed_release(fifo) is None
    real = tmp_path / "real"
    real.write_text("v0.3.3\n")
    link = tmp_path / "link"
    link.symlink_to(real)
    assert installed_release(link) is None
