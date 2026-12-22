"""The pictures on a trade (M14.4): what is taken in, and what is kept.

A picture comes from the owner's phone (a photo, a screenshot) or from SUDARSHAN's own chart, made
smaller by the page before it is sent. Nothing that arrives is kept as it came:

* it must be a JPEG, PNG or WebP **by its bytes** (``kind_of``: a name or a declared type is never
  asked), and Pillow must be able to read all of it with that one decoder;
* its size is read from its header first, so a small file that unfolds into a huge picture is
  refused before it is unfolded;
* it is then **drawn again** as a plain JPEG (``redrawn``): turned upright, on white where it was
  see-through, and without anything else the file carried (where it was taken, which phone, bytes
  after the picture's end). What is stored and served is this service's own drawing.

At most ``kinds.LIMITS["photos_per_trade"]`` on a trade, each ``photo_bytes`` as kept, and
``photos_total_mb`` over all of them. They live in journal.db (``trade_photo``), so the deploy's
copy and the nightly archive hold them; a picture goes when the owner removes it, and with its
trade. A trade that has one is kept through a replay as one with a note is (``book.owned``).

Only the bridge's purpose opens the three ops: the family service has no way to ask for one.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import logging
from collections.abc import Mapping
from typing import Any, NamedTuple

from .core import kinds
from .store import Invalid, NotFound, Refused, Tx

log = logging.getLogger("sudarshan.journal")

MIME = "image/jpeg"
#: Qualities tried in turn until the picture is within its limit: a chart's thin lines and small
#: letters stay clean at the first, and a busy photo comes down to the last.
QUALITIES = (85, 75, 65, 50)
#: The base64 of the largest picture taken in; checked before it is decoded.
MAX_B64 = (kinds.LIMITS["photo_bytes"] + 2) // 3 * 4
TOTAL_BYTES = kinds.LIMITS["photos_total_mb"] * 1024 * 1024
WORDS = {
    "unread": "This picture could not be read. Take it again or make a screenshot of it, then add "
    "that.",
    "type": "This file is not a picture the journal takes. Add a JPEG, PNG or WebP picture.",
    "side": "This picture is larger than the journal keeps. Add it from the trade's sheet on your "
    "phone, which makes it smaller first.",
    "bytes": "This picture is too large even after it was made smaller. Crop it, then add it "
    "again.",
    "count": f"This trade has {kinds.LIMITS['photos_per_trade']} pictures already. Remove one, "
    "then add this one again.",
    "total": f"The journal's pictures have reached their limit of {kinds.LIMITS['photos_total_mb']} "
    "MB. Remove some you no longer need from older trades, then add this one again.",
    "trip": "This trade is not in the journal any more. Open the list again.",
    "gone": "This picture is no longer there; it may have been removed on another screen.",
}


class Picture(NamedTuple):
    """A picture as it is kept: the service's own JPEG and its size."""

    data: bytes
    width: int
    height: int


def kind_of(raw: bytes) -> str | None:
    """The one decoder ``raw`` may be read with, by its first bytes; None for anything else."""
    if raw[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "WEBP"
    return None


def decoded(encoded: str) -> bytes:
    """The bytes of a picture sent as base64."""
    if len(encoded) > MAX_B64:
        raise Invalid(WORDS["bytes"], "image_b64")
    try:
        return base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise Invalid(WORDS["unread"], "image_b64") from None


def redrawn(raw: bytes) -> Picture:
    """``raw`` as the journal keeps it, or ``Invalid`` with what to do instead."""
    from PIL import Image, ImageOps  # the service starts without it: a picture is rare

    kind = kind_of(raw)
    if kind is None:
        raise Invalid(WORDS["type"], "image_b64")
    side = kinds.LIMITS["photo_side"]
    try:
        with Image.open(io.BytesIO(raw), formats=(kind,)) as found:
            if max(found.size) > side:
                raise Invalid(WORDS["side"], "image_b64")
            found.load()  # the whole of it: a file cut short is refused, never half a picture
            upright = ImageOps.exif_transpose(found)
        # Always onto a new picture: a converted one keeps what the file said of itself, and
        # Pillow writes that (a JPEG's comment, for one) into the file it makes.
        plain = Image.new("RGB", upright.size, (255, 255, 255))
        if upright.has_transparency_data:
            clear = upright.convert("RGBA")
            plain.paste(clear, mask=clear.getchannel("A"))
        else:
            plain.paste(upright if upright.mode == "RGB" else upright.convert("RGB"))
    except Invalid:
        raise
    except Exception as exc:  # Pillow raises a different class for every way a file is broken
        log.info("a picture could not be read (%s)", type(exc).__name__)
        raise Invalid(WORDS["unread"], "image_b64") from None
    for quality in QUALITIES:
        out = io.BytesIO()
        plain.save(out, "JPEG", quality=quality, optimize=True)
        if out.tell() <= kinds.LIMITS["photo_bytes"]:
            return Picture(out.getvalue(), plain.width, plain.height)
    raise Invalid(WORDS["bytes"], "image_b64")


def add(tx: Tx, trip_id: int, kind: str, picture: Picture, request_id: str | None,
        now: int) -> Mapping[str, Any]:  # fmt: skip
    """Keep a picture on a trade. The same request sent twice keeps one."""
    if request_id is not None:
        before = tx.by_request("trade_photo", request_id)
        if before is not None:
            return before
    if tx.get("round_trip", trip_id) is None:
        raise NotFound(WORDS["trip"])
    if len(tx.photos_of(trip_id)) >= kinds.LIMITS["photos_per_trade"]:
        raise Refused(WORDS["count"])
    if tx.photos_size() + len(picture.data) > TOTAL_BYTES:
        raise Refused(WORDS["total"])
    return tx.insert(
        "trade_photo",
        {
            "round_trip_id": trip_id,
            "kind": kind,
            "width": picture.width,
            "height": picture.height,
            "bytes": len(picture.data),
            "file_mime": MIME,
            "file_sha256": hashlib.sha256(picture.data).hexdigest(),
            "file_bytes": picture.data,
        },
        now,
        request_id,
    )


def file_of(tx: Tx, photo_id: int) -> dict[str, Any]:
    """A picture's own bytes for the bridge (``PhotoFile``)."""
    row = tx.photo_bytes(photo_id)
    if row is None:
        raise NotFound(WORDS["gone"])
    return {
        "id": row["id"],
        "file_mime": row["file_mime"],
        "file_sha256": row["file_sha256"],
        "file_b64": base64.b64encode(row["file_bytes"]).decode("ascii"),
    }


def remove(tx: Tx, photo_id: int) -> None:
    """Take a picture away for good; one that is gone already is no error (a second tap)."""
    tx.remove("trade_photo", photo_id)
