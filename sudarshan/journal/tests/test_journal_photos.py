"""The pictures on a trade (M14.4), from the bytes that arrive to the ones that are kept: what is
taken in by its bytes and not its name, that nothing the file carried beside the picture is kept,
the limits, one picture for one request, the trade that keeps and loses them, and that no purpose
but the owner's opens one. Every picture is drawn here."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import sqlite3
import struct
import zlib

import pytest
from journal_fakes import sealed, trade_row
from PIL import Image
from test_journal_api import post, with_api
from test_journal_capture import DAY, OPT, Rig, ist_ms
from test_journal_capture import files as files  # noqa: F401  (a fixture)
from test_journal_reports import call
from test_journal_unseen import record

from sudarshan.journal import api, book, migrate, migrations, photos
from sudarshan.journal.core import kinds
from sudarshan.journal.errors import ApiError
from sudarshan.journal.store import Invalid, JournalStore, Scope

OWNER = Scope.owner()


@pytest.fixture
def rig(tmp_path, files):  # noqa: F811
    made = Rig(tmp_path, files)
    yield made
    made.stop()


def drawn(size=(320, 200), fmt="JPEG", mode="RGB", fill=(10, 120, 60), **save) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, fill).save(out, fmt, **save)
    return out.getvalue()


def noisy(side: int) -> bytes:
    """A picture no encoder makes small."""
    import random

    pixels = random.Random(7).randbytes(side * side * 3)
    out = io.BytesIO()
    Image.frombytes("RGB", (side, side), pixels).save(out, "PNG")
    return out.getvalue()


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


# ---- what is taken in ---------------------------------------------------------------------------
@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_a_real_picture_is_drawn_again_as_a_jpeg(fmt):
    made = photos.redrawn(drawn(fmt=fmt))
    assert made.data[:3] == b"\xff\xd8\xff" and (made.width, made.height) == (320, 200)
    with Image.open(io.BytesIO(made.data)) as kept:
        assert kept.format == "JPEG" and kept.size == (320, 200)
        assert all(
            abs(a - b) <= 3 for a, b in zip(kept.getpixel((9, 9)), (10, 120, 60), strict=True)
        )


@pytest.mark.parametrize("raw", [
    b"", b"\xff\xd8\xff", b"<svg xmlns='http://www.w3.org/2000/svg' onload='x()'/>",
    b"<html><script>x()</script></html>", b"%PDF-1.7\n", b"GIF89a" + b"\0" * 40,
    drawn(fmt="BMP"), drawn(fmt="GIF", mode="P", fill=1), b"PK\x03\x04" + b"\0" * 60,
    b"RIFF\x24\x00\x00\x00WAVEfmt ",
], ids=["empty", "jpeg-start-only", "svg", "html", "pdf", "gif-start", "bmp", "gif", "zip", "wav"])  # fmt: skip
def test_anything_that_is_not_a_picture_by_its_bytes_is_refused(raw):
    with pytest.raises(Invalid) as refused:
        photos.redrawn(raw)
    assert str(refused.value) in (photos.WORDS["type"], photos.WORDS["unread"])


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_a_file_cut_short_is_refused_never_half_a_picture(fmt):
    whole = drawn(size=(640, 480), fmt=fmt, **({"quality": 95} if fmt != "PNG" else {}))
    with pytest.raises(Invalid) as refused:
        photos.redrawn(whole[: len(whole) // 2])
    assert str(refused.value) == photos.WORDS["unread"]


def test_nothing_the_file_carried_beside_the_picture_is_kept():
    exif = Image.Exif()
    exif[0x010F] = "PHONE-MAKER"
    exif.get_ifd(0x8825)[2] = (23.0, 4.0, 48.0)  # where it was taken
    raw = drawn(exif=exif, comment=b"SECRET-COMMENT") + b"<script>AFTER-THE-END</script>"
    assert b"PHONE-MAKER" in raw and b"SECRET-COMMENT" in raw
    kept = photos.redrawn(raw).data
    for word in (b"PHONE-MAKER", b"SECRET-COMMENT", b"AFTER-THE-END", b"Exif", b"script"):
        assert word not in kept
    with Image.open(io.BytesIO(kept)) as picture:
        assert not picture.getexif() and "comment" not in picture.info


def test_a_picture_held_sideways_is_turned_upright_before_its_note_of_that_goes():
    exif = Image.Exif()
    exif[0x0112] = 6  # the phone was held upright: turn it a quarter
    made = photos.redrawn(drawn(size=(300, 100), exif=exif))
    assert (made.width, made.height) == (100, 300)


def test_a_see_through_picture_lies_on_white():
    made = photos.redrawn(drawn(fmt="PNG", mode="RGBA", fill=(0, 0, 0, 0)))
    with Image.open(io.BytesIO(made.data)) as kept:
        assert kept.mode == "RGB" and min(kept.getpixel((5, 5))) >= 253


def test_a_small_file_that_unfolds_into_a_huge_picture_is_refused_from_its_header(monkeypatch):
    """A PNG of a few bytes that says it is 30,000 x 30,000: nothing of it is unfolded."""

    def chunk(name, data):
        return (
            struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
        )

    header = struct.pack(">IIBBBBB", 30_000, 30_000, 8, 2, 0, 0, 0)
    bomb = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 9))
            + chunk(b"IEND", b""))  # fmt: skip
    wide = drawn(size=(kinds.LIMITS["photo_side"] + 1, 4))
    monkeypatch.setattr(Image.Image, "load", lambda self: pytest.fail("it was unfolded"))
    with pytest.raises(Invalid) as refused:
        photos.redrawn(bomb)
    assert str(refused.value) in (photos.WORDS["side"], photos.WORDS["unread"])
    with pytest.raises(Invalid) as too_wide:
        photos.redrawn(wide)
    assert str(too_wide.value) == photos.WORDS["side"]


def test_a_picture_is_kept_within_its_limit_whatever_it_shows(monkeypatch):
    made = photos.redrawn(noisy(900))  # 2.4 MB as it came
    assert len(made.data) <= kinds.LIMITS["photo_bytes"]
    monkeypatch.setitem(kinds.LIMITS, "photo_bytes", 9_000)
    with pytest.raises(Invalid) as refused:
        photos.redrawn(noisy(900))
    assert str(refused.value) == photos.WORDS["bytes"]


def test_what_is_not_base64_or_is_too_much_of_it_is_refused_before_it_is_read():
    for text, word in (("not base64!", "unread"), ("A" * (photos.MAX_B64 + 4), "bytes")):
        with pytest.raises(Invalid) as refused:
            photos.decoded(text)
        assert str(refused.value) == photos.WORDS[word]
    assert photos.decoded(b64(b"x" * kinds.LIMITS["photo_bytes"]))  # the largest one fits


# ---- on a trade -----------------------------------------------------------------------------------
def traded(rig, trade="t1", order="o1", qty=65, side="BUY", at="10:05:00"):
    record(rig, [trade_row(trade, order, side=side, qty=qty, price_u=600_000, at=ist_ms(DAY, at))])
    (trip,) = [t for t in call(rig, "trips") if t["symbol"] == OPT["symbol"]]
    return trip["id"]


def add(rig, trip, raw=None, **more):
    return call(rig, "photo_add", id=trip, kind=more.pop("kind", "photo"),
                image_b64=b64(raw or drawn()), **more)  # fmt: skip


def test_a_removed_pictures_bytes_do_not_stay_in_the_file(rig):
    """Review rv-money 8: the row went and its pages stayed, readable, in journal.db's free
    pages, and so in every copy and archive made after the picture was removed."""
    import os

    from sudarshan.journal.store import DB_FILENAME

    trip = traded(rig)
    kept = add(rig, trip, noisy(300))
    raw = base64.b64decode(call(rig, "photo_get", id=kept["id"])["file_b64"])
    part = raw[len(raw) // 2 : len(raw) // 2 + 48]  # a stretch from the middle of the picture
    where = rig.svc.settings.state_dir / DB_FILENAME

    def on_disk() -> bytes:
        with contextlib.closing(sqlite3.connect(where)) as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return b"".join(
            path.read_bytes() for path in (where, where.with_name(where.name + "-wal"))
            if os.path.exists(path)
        )  # fmt: skip

    assert len(raw) > 8_192 and part in on_disk()  # several pages of it, and it is there
    call(rig, "photo_remove", id=kept["id"])
    assert part not in on_disk()


def test_a_picture_is_added_listed_served_and_removed(rig):
    trip = traded(rig)
    version = call(rig, "trip_get", id=trip)["version"]
    first = add(rig, trip)
    second = add(rig, trip, drawn(size=(200, 400), fmt="WEBP"), kind="chart")
    sheet = call(rig, "trip_get", id=trip)
    assert sheet["photos"] == [first, second]
    assert (second["kind"], second["width"], second["height"]) == ("chart", 200, 400)
    assert set(first) == {"id", "kind", "width", "height", "bytes", "created_ms"}
    assert sheet["version"] == version  # a form open on another screen can still be saved
    served = call(rig, "photo_get", id=second["id"])
    raw = base64.b64decode(served["file_b64"])
    assert served["file_mime"] == "image/jpeg" and raw[:3] == b"\xff\xd8\xff"
    assert served["file_sha256"] == hashlib.sha256(raw).hexdigest() and len(raw) == second["bytes"]
    assert call(rig, "photo_remove", id=first["id"])["id"] == first["id"]
    assert call(rig, "photo_remove", id=first["id"])["id"] == first["id"]  # a second tap
    assert call(rig, "trip_get", id=trip)["photos"] == [second]
    with pytest.raises(ApiError) as gone:
        call(rig, "photo_get", id=first["id"])
    assert (gone.value.status, gone.value.message) == (404, photos.WORDS["gone"])


def test_the_same_request_sent_twice_keeps_one_picture(rig):
    trip = traded(rig)
    first = add(rig, trip, request_id="tap-1")
    assert add(rig, trip, request_id="tap-1") == first
    assert add(rig, trip, request_id="tap-2")["id"] != first["id"]
    assert len(call(rig, "trip_get", id=trip)["photos"]) == 2


def test_a_trade_takes_so_many_and_the_journal_so_much(rig, monkeypatch):
    trip = traded(rig)
    kept = [add(rig, trip) for _ in range(kinds.LIMITS["photos_per_trade"])]
    with pytest.raises(ApiError) as full:
        add(rig, trip)
    assert (full.value.code, full.value.message) == ("refused", photos.WORDS["count"])
    call(rig, "photo_remove", id=kept[0]["id"])
    monkeypatch.setattr(photos, "TOTAL_BYTES", sum(p["bytes"] for p in kept) - 1)
    with pytest.raises(ApiError) as total:
        add(rig, trip)
    assert (total.value.code, total.value.message) == ("refused", photos.WORDS["total"])
    assert len(call(rig, "trip_get", id=trip)["photos"]) == len(kept) - 1


def test_a_picture_for_a_trade_that_is_not_there_is_refused_in_words(rig):
    with pytest.raises(ApiError) as gone:
        add(rig, 999)
    assert (gone.value.status, gone.value.message) == (404, photos.WORDS["trip"])
    with pytest.raises(ApiError) as odd:
        add(rig, 999, kind="video")
    assert odd.value.code == "bad_request"


def test_a_trade_with_a_picture_is_kept_when_its_fills_are_paired_again(rig):
    """An earlier fill of the same contract comes in late: the pairing makes another trade, and
    the one with the picture stays as the record it was, as one with a note does."""
    trip = traded(rig)
    photo = add(rig, trip)
    assert rig.svc.store.read(OWNER, lambda tx: book.owned(tx, tx.get("round_trip", trip)))
    record(rig, [trade_row("t0", "o0", qty=65, price_u=590_000, at=ist_ms(DAY, "10:01:00"))])
    kept = call(rig, "trip_get", id=trip)
    assert kept["status"] == "orphan" and kept["photos"] == [photo]
    (now,) = [t for t in call(rig, "trips") if t["symbol"] == OPT["symbol"]]
    assert now["id"] != trip and call(rig, "trip_get", id=now["id"])["photos"] == []


def test_a_trade_that_goes_takes_its_pictures_with_it(rig):
    trip = traded(rig)
    photo = add(rig, trip)
    rig.svc.store.write(OWNER, lambda tx: tx.trip_forget(trip))
    assert rig.svc.store.read(OWNER, lambda tx: (tx.photo_bytes(photo["id"]), tx.photos_size())) == (
        None, 0,
    )  # fmt: skip


# ---- who may ask, and how much ---------------------------------------------------------------------
def test_only_the_owners_purpose_opens_a_picture():
    for name in ("photo_add", "photo_get", "photo_remove"):
        assert [p for p, opened in api.ALLOWED.items() if name in opened] == ["api"]
    assert kinds.FAMILY_OPS == ("family_day",)


def test_only_the_picture_op_takes_a_large_request():
    assert api.LIMITS["photo_add"] == kinds.PHOTO_SEAL_BYTES
    assert {n for n, most in api.LIMITS.items() if most > kinds.SEAL_LIMITS["api"]} == {"photo_add"}
    largest = sealed("photo_add", args={
        "id": 10**9, "kind": "photo", "request_id": "r" * 64,
        "image_b64": b64(b"\xff" * kinds.LIMITS["photo_bytes"]),
    })  # fmt: skip
    assert len(largest) <= kinds.PHOTO_SEAL_BYTES


def test_the_largest_picture_goes_through_the_real_listener_and_no_other_op_that_large():
    """Over the socket: the owner's seal with a picture of the full size reaches its op whole; the
    same bytes for another op, or a picture past the limit, are refused from the head alone; the
    family's key opens none of the three."""
    whole = b64(b"\xff" * kinds.LIMITS["photo_bytes"])

    async def scenario(base, calls):
        good = sealed("photo_add", id=7, kind="photo", image_b64=whole)
        assert (await post(base, "photo_add", good)).status_code == 200
        assert calls[0][0] == "photo_add" and calls[0][1]["image_b64"] == whole
        other = await post(base, "trip_update", sealed("trip_update", id=7, notes=whole))
        assert (other.status_code, other.json()["code"]) == (413, "size")
        past = await post(base, "photo_add", b"x" * (kinds.PHOTO_SEAL_BYTES + 1))
        assert (past.status_code, past.json()["code"]) == (413, "size")
        for op in ("photo_add", "photo_get", "photo_remove"):
            asked = await post(base, op, sealed(op, "family", id=1))
            assert (asked.status_code, asked.json()["code"]) == (403, "forbidden"), op
        assert len(calls) == 1

    with_api(scenario)


# ---- the file --------------------------------------------------------------------------------------
def test_step_10_adds_the_pictures_to_a_file_that_holds_trades(tmp_path, capsys):
    """journal.db forced back to step 9 with a trade in it: ``--status`` names what is to come and
    changes nothing, the step adds an empty table, and the trade is as it was."""
    path = tmp_path / "journal.db"
    store = JournalStore(path)
    store.write(OWNER, lambda tx: tx.insert("tag", {
        "kind": "label", "name": "Kept", "colour": "gold", "archived": 0}, 1))  # fmt: skip
    store.close()
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE trade_photo")
        conn.execute("PRAGMA user_version = 9")
    before = path.read_bytes()
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert "10" in capsys.readouterr().out and path.read_bytes() == before
    store = JournalStore(path)
    try:
        assert migrations.LATEST >= 10
        assert store.read(OWNER, lambda tx: tx.photos_size()) == 0
        assert "Kept" in [t["name"] for t in store.read(OWNER, lambda tx: tx.rows("tag"))]
    finally:
        store.close()
