"""Names written in Gujarati or Hindi, in a report's PDF (M15.6, v0.26.0).

A strategy or a tag may be named in the owner's own script. Those letters cannot be set one after
another: a vowel sign stands before the consonant it follows, a conjunct is one shape of two or
three letters, a mark sits over the syllable. fpdf2 does that only with a package this project does
not carry (``uharfbuzz``), and drawing the letters unjoined would misspell the name. So:

* **Drawn** (``picture``). Pillow, which this project does carry, joins letters properly when the
  system's ``libfribidi`` is there (``can_shape``). Each word is drawn once with the vendored Noto
  Sans Gujarati or Noto Sans Devanagari at 600 dots an inch and placed on the line among the
  Latin words, with the word itself as the picture's text for a screen reader.
* **In Latin letters** (``latin``) where it is not: the name spelled the way it is spoken, never
  ``?`` and never unjoined, and the report says why at its end (``WHY_LATIN``). No system library
  is installed for this; a server that has it draws the names by itself.

Any other script has no font here and stays ``?`` (``pdf.clean``).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import NamedTuple

from sudarshan.journal.render import fonts

WHY_LATIN = (
    "Names you wrote in Gujarati or Hindi are in Latin letters in this file, because this server "
    "has no part that can join those letters. The app shows them as you typed them."
)
#: Script -> its font, and the language the shaper is told.
SCRIPTS = {"gujarati": ("noto_gujarati", "gu"), "devanagari": ("noto_devanagari", "hi")}
#: Pixels to a point of type: 600 dots an inch.
PX_PER_PT = 600 / 72
JOINERS = "\u200c\u200d"
DANDAS = "\u0964\u0965"
_INDIC = re.compile(r"[\u0900-\u097f\u0a80-\u0aff]")


def has_indic(text: str) -> bool:
    return _INDIC.search(text) is not None


def _script(ch: str) -> str | None:
    if "\u0a80" <= ch <= "\u0aff":
        return "gujarati"
    return "devanagari" if "\u0900" <= ch <= "\u097f" else None


class Run(NamedTuple):
    """Letters of one kind that stand together; ``script`` None is what the text fonts draw."""

    text: str
    script: str | None


def runs(text: str) -> list[Run]:
    """``text`` in runs of one script. A joiner or a danda goes with the letters before it; a
    space is always plain, so each word of a name is a run of its own."""
    out: list[Run] = []
    for ch in text:
        script = _script(ch)
        if ch in JOINERS or (ch in DANDAS and out and out[-1].script is not None):
            script = out[-1].script if out else None
            if script is None:
                continue
        if out and out[-1].script == script:
            out[-1] = Run(out[-1].text + ch, script)
        else:
            out.append(Run(ch, script))
    return out


@lru_cache(maxsize=1)
def can_shape() -> bool:
    """Whether this server's Pillow can join the letters."""
    from PIL import features

    return bool(features.check("raqm"))


class Picture(NamedTuple):
    """A drawn word: its picture, where that lies from the line's start and its baseline, and how
    far the line goes on after it, all in points."""

    image: object
    left: float
    top: float
    width: float
    height: float
    advance: float


@lru_cache(maxsize=512)
def picture(run: Run, size_pt: float, ink: tuple[int, int, int]) -> Picture:
    """``run`` drawn at ``size_pt`` in ``ink``, on nothing."""
    from PIL import Image, ImageDraw, ImageFont

    key, language = SCRIPTS[run.script or "devanagari"]
    font = ImageFont.truetype(
        str(fonts.font_path(key)), round(size_pt * PX_PER_PT),
        layout_engine=ImageFont.Layout.RAQM,
    )  # fmt: skip
    scale = round(size_pt * PX_PER_PT) / size_pt
    x0, y0, x1, y1 = font.getbbox(run.text, anchor="ls", language=language)
    left, top = int(x0) - 1, int(y0) - 1
    size = (max(1, int(x1) + 2 - left), max(1, int(y1) + 2 - top))
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).text((-left, -top), run.text, font=font, fill=255, anchor="ls",
                              language=language)  # fmt: skip
    image = Image.new("RGBA", size, (*ink, 0))
    image.putalpha(mask)
    return Picture(image, left / scale, top / scale, size[0] / scale, size[1] / scale,
                   font.getlength(run.text, language=language) / scale)  # fmt: skip


def shorter(text: str) -> str:
    """``text`` without its last letter, never ending in half a conjunct."""
    text = text[:-1]
    while text and (text[-1] in JOINERS or text[-1] in "\u094d\u0acd"):
        text = text[:-1]
    return text


# ---- in Latin letters ---------------------------------------------------------------------------
_VOWELS = dict(
    zip("अआइईउऊऋऌएऐऑओऔऍऎऒ", "a a i i u u ru lu e ai o o au e e o".split(), strict=True)
)
_SIGNS = dict(zip("ािीुूृेैॉोौॅॆॊ", "a i i u u ru e ai o o au e e o".split(), strict=True))
_LETTERS = dict(zip(
    "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
    "k kh g gh ng ch chh j zh ny t th d dh n t th d dh n p f b bh m y r l v sh sh s h l".split(),
    strict=True,
))  # fmt: skip
_NUKTA = {"क": "q", "ख": "kh", "ग": "gh", "ज": "z", "झ": "zh", "ड": "d", "ढ": "dh", "फ": "f"}
_VIRAMA, _NUKTA_SIGN = "\u094d", "\u093c"


def _devanagari(text: str) -> str:
    """Gujarati letters as the Devanagari ones at the same place of their block."""
    return "".join(chr(ord(c) - 0x180) if "\u0a80" <= c <= "\u0aff" else c for c in text)


def _word(word: str) -> str:
    out: list[str] = []
    pending = False  # a consonant whose own "a" is not decided yet
    last = len(word) - 1
    for i, ch in enumerate(word):
        if ch in _LETTERS:
            if pending:
                out.append("a")
            out.append(_LETTERS[ch])
            pending = True
        elif ch == _NUKTA_SIGN:
            if out and i and word[i - 1] in _NUKTA:
                out[-1] = _NUKTA[word[i - 1]]
        elif ch == _VIRAMA:
            pending = False
        elif ch in _SIGNS:
            out.append(_SIGNS[ch])
            pending = False
        else:
            if pending:
                out.append("a")
                pending = False
            if ch in _VOWELS:
                out.append(_VOWELS[ch])
            elif ch in "\u0901\u0902":  # said through the nose: "m" before a lip letter
                out.append("m" if i < last and word[i + 1] in "पफबभम" else "n")
            elif ch == "\u0903":
                out.append("h")
            elif "\u0966" <= ch <= "\u096f":
                out.append(str(ord(ch) - 0x966))
            elif ch in DANDAS:
                out.append(".")
            elif not _INDIC.match(ch):
                out.append(ch)
    if pending and not any(v in "".join(out) for v in "aeiou"):
        out.append("a")  # one consonant alone is said with its vowel; a longer word drops it
    return "".join(out)


def latin(text: str) -> str:
    """``text`` with its Gujarati and Hindi words spelled in Latin letters the way they are said,
    plainly (no dots, no bars), each starting with a capital; everything else as it was."""
    import unicodedata

    out = []
    for run in runs(text):
        if run.script is None:
            out.append(run.text)
            continue
        said = _word(unicodedata.normalize("NFD", _devanagari(run.text)))
        out.append(said[:1].upper() + said[1:])
    return "".join(out)
