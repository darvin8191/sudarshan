"""Names in Gujarati and Hindi in a report's PDF (M15.6, v0.26.0): drawn with their letters joined
where this server can join them, spelled in Latin letters where it cannot, never ``?`` and never
unjoined, and every figure on the same line as it would be beside a Latin name. The names are
invented. The drawing tests need Pillow's shaper (the system's libfribidi) and say so when it is
not there; a page of every kind of conjunct was read by eye when this was written."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from render_pdfread import read_pdf

from sudarshan.journal.render import doc as D
from sudarshan.journal.render import fonts, names, pdf
from sudarshan.journal.render.names import Run
from sudarshan.journal.render.tools import unpack_script_fonts

REPO = Path(__file__).resolve().parents[3]
joins = pytest.mark.skipif(not names.can_shape(), reason="this machine cannot join the letters")
GUJ, HIN = "બ્રેકઆઉટ", "ब्रेकआउट"


@pytest.fixture
def cannot_join(monkeypatch):
    monkeypatch.setattr(names, "can_shape", lambda: False)


def page_of(*blocks) -> D.ReportDoc:
    return D.ReportDoc("monthly", "202612", "Monthly statement", "December 2026", "Built", blocks,
                       "Synthetic")  # fmt: skip


def table_of(*labels) -> D.Table:
    return D.Table(
        (D.Column("Strategy", 3), D.Column("Net", 2, "r")),
        tuple((label, D.Money(125050)) for label in labels),
    )


def pictures(raw: bytes) -> int:
    """The pictures in a PDF, their soft masks aside."""
    return len(re.findall(rb"/Subtype /Image\b", raw)) - len(re.findall(rb"/SMask \d+ 0 R", raw))


# ---- a name in its parts ---------------------------------------------------------------------------
def test_a_name_is_parted_by_script_and_every_word_stands_alone():
    assert names.runs("ORB બ્રેક આઉટ 15m") == [
        Run("ORB ", None), Run("બ્રેક", "gujarati"), Run(" ", None), Run("આઉટ", "gujarati"),
        Run(" 15m", None),
    ]  # fmt: skip
    assert names.runs(GUJ + HIN) == [Run(GUJ, "gujarati"), Run(HIN, "devanagari")]
    # a joiner and a danda belong to the letters before them; a joiner alone is nothing
    assert names.runs("ક્\u200dષ।") == [Run("ક્\u200dષ।", "gujarati")]
    assert names.runs("\u200dORB") == [Run("ORB", None)]
    assert "".join(run.text for run in names.runs("A સવાર - सुबह B")) == "A સવાર - सुबह B"


def test_a_name_cut_short_never_ends_in_half_a_conjunct():
    assert names.shorter("સ્ટ્રેડલ") == "સ્ટ્રેડ"
    assert names.shorter("શક્તિ") == "શક્ત"
    assert names.shorter("શક્ત") == "શક"  # not "શક્" with its joining stroke
    assert names.shorter("ક") == ""


# ---- in Latin letters ------------------------------------------------------------------------------
@pytest.mark.parametrize(("name", "said"), [
    ("બ્રેકઆઉટ", "Brekaaut"), ("ब्रेकआउट", "Brekaaut"), ("નિફ્ટી સ્ટ્રેડલ", "Nifti Stredal"),
    ("ઓપનિંગ રેન્જ", "Opaning Renj"), ("ट्रेंड", "Trend"), ("ક્ષિતિજ", "Kshitij"),
    ("कंपनी", "Kampani"), ("फ़िफ़्टी", "Fifti"), ("श्री", "Shri"), ("ક", "Ka"),
    ("૧૫ મિનિટ", "15 Minit"), ("ORB સવાર 15m", "ORB Savar 15m"), ("Gap fade", "Gap fade"),
    ("દિવસ - 2", "Divas - 2"),
])  # fmt: skip
def test_a_name_is_spelled_the_way_it_is_said(name, said):
    assert names.latin(name) == said


def test_every_letter_of_both_scripts_is_spelled_and_none_is_lost():
    """Whatever is typed comes out as plain letters the report's fonts have."""
    for first, last in ((0x0905, 0x0939), (0x0A85, 0x0AB9)):
        for code in range(first, last + 1):
            if code in fonts.coverage("noto_devanagari") | fonts.coverage("noto_gujarati"):
                said = names.latin(chr(code))
                assert said and said.isascii() and said.isalpha(), hex(code)


# ---- where the letters cannot be joined ---------------------------------------------------------------
def test_without_a_shaper_the_name_is_in_latin_letters_and_the_report_says_why(cannot_join):
    raw = pdf.render_pdf(page_of(table_of(f"{GUJ} 15m", "ORB"), D.Paragraph((f"By {HIN} ₹5.00",))))
    text = "\n".join(read_pdf(raw).pages[0].lines)
    assert "Brekaaut 15m" in text and "By Brekaaut ₹5.00" in text
    assert "?" not in text and not names.has_indic(text) and pictures(raw) == 0
    assert names.WHY_LATIN[:60] in " ".join(text.split())
    plain = read_pdf(pdf.render_pdf(page_of(table_of("ORB")))).text
    assert names.WHY_LATIN[:30] not in " ".join(plain.split())  # said only where it happened


# ---- where they can ---------------------------------------------------------------------------------------
@joins
@pytest.mark.parametrize(("key", "language", "joined", "apart"), [
    ("noto_gujarati", "gu", "ક્ષ", "ક્\u200cષ"), ("noto_devanagari", "hi", "क्ष", "क्\u200cष"),
    ("noto_gujarati", "gu", "ત્ર", "ત્\u200cર"), ("noto_devanagari", "hi", "द्व", "द्\u200cव"),
])  # fmt: skip
def test_two_letters_joined_are_one_shape_narrower_than_the_two(key, language, joined, apart):
    font = ImageFont.truetype(str(fonts.font_path(key)), 80, layout_engine=ImageFont.Layout.RAQM)
    assert font.getlength(joined, language=language) < font.getlength(apart, language=language)


def ink(key: str, text: str, layout, language: str | None = None) -> list[bytes]:
    """``text`` drawn from one place on a small sheet, as rows of dark and light, the part under
    the letters' top line only (the marks above it are not the letter)."""
    font = ImageFont.truetype(str(fonts.font_path(key)), 40, layout_engine=layout)
    sheet = Image.new("L", (110, 60), 0)
    ImageDraw.Draw(sheet).text((20, 45), text, font=font, fill=255, anchor="ls", language=language)
    raw = sheet.tobytes()
    return [bytes(v > 128 for v in raw[y * 110 : (y + 1) * 110]) for y in range(24, 60)]


def moved_by(letter: list[bytes], pair: list[bytes]) -> int:
    """How far to the right the letter stands in the pair from where it stands alone."""

    def fits(dx: int) -> int:
        return sum(1 for a, b in zip(letter, pair, strict=True)
                   for x in range(110 - dx) if a[x] and b[x + dx])  # fmt: skip

    return max(range(40), key=fits)


@joins
@pytest.mark.parametrize(("key", "language", "letter", "sign"), [
    ("noto_gujarati", "gu", "ક", "િ"), ("noto_devanagari", "hi", "क", "ि"),
])  # fmt: skip
def test_the_short_i_stands_before_the_letter_it_is_said_after(key, language, letter, sign):
    """Typed after its consonant, drawn before it: the letter makes room for it. Set one after
    another, as fpdf2 would, the letter stays where it was and the name is misspelled."""
    joined, plain = ImageFont.Layout.RAQM, ImageFont.Layout.BASIC
    alone = ink(key, letter, joined, language)
    assert moved_by(alone, ink(key, letter + sign, joined, language)) >= 6
    assert moved_by(alone, ink(key, letter + sign, plain)) <= 1


@joins
def test_a_named_strategy_is_drawn_and_its_figures_stay_on_their_line():
    raw = pdf.render_pdf(page_of(table_of(GUJ, HIN, "ORB")))
    page = read_pdf(raw).pages[0]
    assert pictures(raw) == 2 and "?" not in read_pdf(raw).text
    nets = [t for t in page.texts if t.string == "+₹1,250.50"]
    assert len(nets) == 3 and len({round(t.x, 1) for t in nets}) == 1
    gaps = {round(a.y - b.y, 1) for a, b in zip(nets, nets[1:], strict=False)}
    assert len(gaps) == 1  # a drawn name's row is as high as any other
    assert names.WHY_LATIN[:30] not in " ".join(read_pdf(raw).text.split())


@joins
def test_a_paragraph_with_a_name_keeps_every_rupee_sign_and_wraps():
    line = " · ".join(f"{GUJ} {n} +₹{n},000.00 (2)" for n in range(1, 9))
    raw = pdf.render_pdf(page_of(D.Paragraph(("By strategy: " + line,))))
    page = read_pdf(raw).pages[0]
    text = " ".join(t.string for t in page.texts)
    assert text.count("₹") == 8 and all(f"{n},000.00" in text for n in range(1, 9))
    lines = {round(t.y, 1) for t in page.texts if ",000.00" in t.string}
    assert len(lines) >= 2
    assert max(t.x for t in page.texts) < pdf.PAGE_W * 72 / 25.4  # nothing runs off the page


@joins
def test_a_long_name_is_cut_with_dots_within_its_column():
    name = "એક્સપાયરી દિવસની સ્ટ્રેટેજી ખૂબ લાંબા નામ સાથે અને વધુ શબ્દો " * 2
    raw = pdf.render_pdf(page_of(table_of(name)))
    dots = [t for t in read_pdf(raw).pages[0].texts if t.string.endswith("...")]
    assert len(dots) == 1
    assert dots[0].x < (pdf.MARGIN + pdf.CONTENT_W * 3 / 5) * 72 / 25.4


@joins
def test_the_same_report_is_the_same_bytes():
    made = [pdf.render_pdf(page_of(table_of(GUJ, HIN)), created_ms=1) for _ in range(2)]
    assert made[0] == made[1]


# ---- the fonts ---------------------------------------------------------------------------------------------
def test_the_script_fonts_are_the_packages_own_unpacked(tmp_path):
    """What is vendored is what the tool makes from the packages the app's pages carry."""
    modules = REPO / "frontend" / "node_modules"
    if not (modules / "@fontsource" / "noto-sans-gujarati").is_dir():
        pytest.skip("the frontend's packages are not installed here")
    from fontTools.ttLib import TTFont

    for script, name in unpack_script_fonts.SCRIPTS.items():
        made = unpack_script_fonts.unpack(modules, script, tmp_path)
        with TTFont(made) as new, TTFont(fonts.FONT_DIR / made.name) as kept:
            assert (
                new.getGlyphOrder() == kept.getGlyphOrder()
                and new.getBestCmap() == kept.getBestCmap()
            )
            assert [t for t in new.keys() if t != "head"] == [t for t in kept.keys() if t != "head"]
            for table in ("GSUB", "GPOS", "glyf"):
                assert new.getTableData(table) == kept.getTableData(table), (name, table)
        licence = f"OFL-NotoSans{name}.txt"
        assert (tmp_path / licence).read_text() == (fonts.FONT_DIR / licence).read_text()


def test_the_script_fonts_are_small():
    for key in fonts.SCRIPT_FONTS:
        assert fonts.font_path(key).stat().st_size < 250_000
