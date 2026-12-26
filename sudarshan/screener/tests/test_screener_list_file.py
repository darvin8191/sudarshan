"""The file of a NIFTY list the owner gives (listfile.py): somebody else's bytes. What is read out of
a good one, and that nothing of a bad one gets through: its size, its text, its columns, its
symbols, and how many shares it has for the list it is given for."""

from __future__ import annotations

import pytest

from sudarshan.screener import catalog, contract, listfile

HEAD = "Company Name,Industry,Symbol,Series,ISIN Code"


def row(n: int, symbol: str | None = None) -> str:
    symbol = f"SHARE{n:03d}" if symbol is None else symbol
    return f"Invented Company {n} Ltd.,Made up,{symbol},EQ,INE{n:03d}A01010"


def file_of(count: int, *more: str, head: str = HEAD, end: str = "\r\n") -> bytes:
    return end.join([head, *(row(n) for n in range(count)), *more, ""]).encode()


def refused(data: bytes, list_id="NIFTY100") -> str:
    with pytest.raises(listfile.Unusable) as said:
        listfile.read(data, list_id)
    return str(said.value)


def test_the_three_lists_are_those_the_catalog_does_not_follow():
    unfollowed = {k: name for k, (name, followed) in catalog.INDEX_LISTS.items() if not followed}
    assert {k: name for k, (name, _about) in contract.GIVEN_LISTS.items()} == unfollowed


@pytest.mark.parametrize("list_id,count", [("NIFTY100", 100), ("NIFTY200", 201), ("NIFTY500", 504)])
def test_the_indexs_own_file_is_read(list_id, count):
    found = listfile.read(file_of(count), list_id)
    assert found == (tuple(f"SHARE{n:03d}" for n in range(count)), (), 0, 0)


def test_the_symbol_column_is_found_by_its_name_wherever_it_stands():
    lines = [
        "NIFTY 100 constituents",
        "",
        ' "SYMBOL" ,Company',
        *(f"SHARE{n:03d},x" for n in range(100)),
    ]
    assert (
        len(listfile.read(b"\xef\xbb\xbf" + "\n".join(lines).encode(), "NIFTY100").symbols) == 100
    )


def test_a_company_name_with_a_comma_or_a_line_break_in_it_moves_no_column():
    more = '"Made, Up & Sons\nLtd.",Made up,M&M,EQ,INE900A01010'
    assert listfile.read(file_of(99, more), "NIFTY100").symbols[-1] == "M&M"


def test_a_line_without_a_readable_symbol_is_counted_and_never_passed_on():
    bad = ["=HYPERLINK(1)", "<b>X</b>", "../../ETC", "reliance", "A" * 33, "", "A B"]
    found = listfile.read(
        file_of(98, *(row(200 + i, s) for i, s in enumerate(bad)), row(1)), "NIFTY100"
    )
    assert len(found.symbols) == 98 and all(listfile.SYMBOL.match(s) for s in found.symbols)
    assert (found.bad, found.bad_lines, found.repeated) == (7, (100, 101, 102, 103, 104), 1)


@pytest.mark.parametrize(
    "data,words",
    [
        (b"", listfile.EMPTY),
        (b" \r\n\t", listfile.EMPTY),
        (b"PK\x03\x04" + b"x" * 50, listfile.WORKBOOK),
        (b"\xd0\xcf\x11\xe0\xa1", listfile.WORKBOOK),
        (b"  <!DOCTYPE html><html>", listfile.WEB_PAGE),
        (b"\xff\xfeS\x00y\x00", listfile.NOT_TEXT),
        (b"Symbol\nA\x00B\n", listfile.NOT_TEXT),
        (file_of(100, "Caf\xe9").replace(b"\xc3\xa9", b"\xe9"), listfile.NOT_TEXT),
        (b"Name,ISIN\n" + b"a,b\n" * 100, listfile.NO_COLUMN),
        (b"Name,ISIN\n", listfile.NO_COLUMN),
        (file_of(100, *["x,y,,EQ,z"] * 2000), listfile.TOO_LONG),
        (b"x" * (listfile.MAX_BYTES + 1), listfile.TOO_BIG),
        (b'Symbol\n"' + b"A" * 150_000 + b'"\n', listfile.NOT_TEXT),
    ],
)
def test_a_file_that_is_something_else_says_what_and_what_to_do(data, words):
    assert refused(data) == words


@pytest.mark.parametrize("count,list_id", [(50, "NIFTY100"), (100, "NIFTY500"), (500, "NIFTY200"),
                                           (0, "NIFTY500"), (1, "NIFTY100")])  # fmt: skip
def test_the_file_of_another_index_is_not_taken_for_this_one(count, list_id):
    said = refused(file_of(count), list_id)
    assert contract.GIVEN_LISTS[list_id][0] in said and str(count) in said


@pytest.mark.parametrize("list_id", [None, "", "NIFTY50", "nifty500", ["NIFTY500"], "../NIFTY500"])
def test_only_the_three_lists_are_given(list_id):
    assert refused(file_of(100), list_id) == listfile.NO_SUCH_LIST
    with pytest.raises(listfile.Unusable):
        listfile.checked([f"SHARE{n:03d}" for n in range(100)], list_id)


def test_what_the_page_sends_back_is_held_to_the_same_rules():
    good = [f"SHARE{n:03d}" for n in range(100)]
    assert listfile.checked([*good, "SHARE000"], "NIFTY100") == tuple(good)
    for bad in (
        None,
        {},
        tuple(good),
        good[:50],
        [*good, 7],
        [*good, "<b>"],
        [*good, "a\nb"],
        good * 100,
    ):
        with pytest.raises(listfile.Unusable):
            listfile.checked(bad, "NIFTY100")
