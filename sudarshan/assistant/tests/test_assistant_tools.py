"""SUDARSHAN's own tools and the gate every answer leaves by (M17.3, A0): what is registered is
what the list names, read-only, with a sentence for everything that can go wrong, and OpenAlgo's
long tables cut to a chat's size."""

from __future__ import annotations

import inspect
import json
import logging

import pytest

from sudarshan.assistant import answer, policy, scrub, tools
from sudarshan.assistant.answer import NotNow


@pytest.fixture(autouse=True)
def _no_names(monkeypatch):
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(("Asha Example",)))


def test_the_tools_made_are_exactly_the_ones_the_list_calls_ours():
    assert set(tools.made()) == {tool.name for tool in policy.TOOLS if tool.ours}


def test_each_is_registered_read_only_with_a_title_and_its_arguments_described():
    seen = {}

    def openalgo_tool(toolset, **how):
        def keep(fn):
            seen[fn.__name__] = (toolset, how)
            return fn

        return keep

    made = tools.register(openalgo_tool)
    assert set(made) == set(seen) == set(tools.made())
    titles = [how["title"] for _, how in seen.values()]
    assert len(set(titles)) == len(titles)
    for name, (toolset, how) in seen.items():
        assert toolset == "account"
        assert not how.get("write") and not how.get("destructive")
        assert (how["risk"], how["open_world"]) == ("external_text", False)
        said = inspect.getdoc(made[name]) or ""
        assert len(said.splitlines()[0]) > 20, name
        signature = inspect.signature(made[name])
        assert signature.return_annotation is str
        for argument in signature.parameters.values():
            assert argument.annotation is not inspect.Parameter.empty, (name, argument.name)
            assert f"\n    {argument.name}: " in said, (name, argument.name)


def run(fn, *args, **kwargs):
    return json.loads(tools._answered(fn)(*args, **kwargs))


def test_a_reason_is_said_and_a_fault_is_logged_and_never_told(caplog):
    def off():
        raise NotNow("The journal is switched off on the server.")

    def broken():
        raise RuntimeError("no such table: round_trip")

    said = run(off)
    assert (said["available"], said["words"]) == (
        False,
        "The journal is switched off on the server.",
    )
    with caplog.at_level(logging.ERROR):
        said = run(broken)
    assert (said["available"], said["words"]) == (False, tools.COULD_NOT)
    assert "The assistant's broken could not answer" in caplog.text


def test_a_wrong_argument_is_the_callers_and_reaches_the_dispatcher():
    def one(day: str = "today"):
        return answer.reading(day, now_ms=1)

    with pytest.raises(TypeError):
        tools._answered(one)(days="today")


def test_a_family_members_name_in_a_note_does_not_leave():
    def noted():
        return answer.reading("A note.", now_ms=1, figures={"his note": "Asha said hold."})

    assert run(noted)["figures"] == {"his note": f"{scrub.MEMBER} said hold."}


def test_while_the_familys_names_are_not_known_the_owners_own_words_stay_here(monkeypatch):
    def noted():
        return answer.reading("A trade.", now_ms=1, figures={"his note": "Bela said hold.", "n": "1"},
                              rows=[{"alert": "#1", "his note": "for Bela"}], total=3, hint="Ask.")  # fmt: skip

    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(("Asha Example",), False))
    got = run(noted)
    assert got["figures"] == {"n": "1"} and got["rows"] == [{"alert": "#1"}]
    assert got["notes"] == [answer.LEFT_OUT] and got["more"] == "and 2 more. Ask."
    plain = lambda: answer.reading("Asha's tab.", now_ms=1, figures={"n": "1"})  # noqa: E731
    plain.__name__ = "plain"
    got = run(plain)  # what is known is still hidden, and nothing is said where nothing went
    assert got == {
        "read_at": got["read_at"],
        "about": "a family member's tab.",
        "figures": {"n": "1"},
    }


# -- OpenAlgo's own tables -------------------------------------------------------------------------


def candles(n: int) -> str:
    rows = [{"timestamp": 1_797_000_000 + i, "open": 100.5, "close": 101.5} for i in range(n)]
    return json.dumps({"status": "success", "data": rows}, indent=2)


def test_a_short_answer_is_only_written_without_spare_spaces():
    text = candles(3)
    said = tools.compact("get_historical_data", text)
    assert json.loads(said) == json.loads(text) and len(said) < len(text)


@pytest.mark.parametrize(
    ("name", "newest"), [("get_historical_data", True), ("get_order_book", False)]
)
def test_a_long_table_is_cut_and_says_how_many_are_left(name, newest):
    said = tools.compact(name, candles(2_000))
    got = json.loads(said)
    kept = [row["timestamp"] - 1_797_000_000 for row in got["data"]]
    assert len(said) <= tools.OPENALGO_MAX_CHARS and 100 < len(kept) < 2_000
    hidden = f"{2_000 - len(kept):,}"
    if newest:
        assert kept[-1] == 1_999 and kept == list(range(2_000 - len(kept), 2_000))
        assert got["data_more"] == (
            f"and {hidden} more. {tools.ASK_FOR_LESS} These are the newest."
        )
    else:
        assert kept == list(range(len(kept)))
        assert got["data_more"] == f"and {hidden} more. {tools.ASK_FOR_LESS}"


def test_two_long_tables_and_a_bare_list_are_cut_too():
    legs = [{"strike": 24_000 + 50 * i, "ltp": 112.5, "oi": 1_000_000} for i in range(600)]
    chain = tools.compact("get_option_chain", json.dumps({"calls": legs, "puts": legs}))
    got = json.loads(chain)
    assert len(chain) <= tools.OPENALGO_MAX_CHARS and got["calls_more"] and got["puts_more"]
    bare = json.loads(tools.compact("search_instruments", json.dumps(legs * 2)))
    assert set(bare) == {"data", "data_more"}


def test_an_answer_with_no_table_to_cut_says_it_is_too_long():
    said = tools.compact("get_quote", json.dumps({"data": {"note": "x" * 99_999}}))
    assert json.loads(said) == {"available": False, "words": tools.TOO_LONG}


def test_text_that_is_not_json_passes_within_the_limit():
    assert tools.compact("get_quote", "Error getting the quote: none") == (
        "Error getting the quote: none"
    )
    assert len(tools.compact("get_quote", "x" * 99_999)) == tools.OPENALGO_MAX_CHARS


def test_openalgos_error_text_leaves_without_the_address_it_names():
    guarded = tools.guarded(
        "get_quote", lambda **_: "Error getting quote: POST http://127.0.0.1:5000/api/v1/quotes"
    )
    assert guarded(symbol="SBIN") == f"Error getting quote: POST {scrub.HIDDEN}"


# -- what an AI app sends --------------------------------------------------------------------------


@pytest.mark.parametrize("sent", [482, "482", " #482 "])
def test_a_number_is_read_as_a_person_writes_it(sent):
    assert tools.number(sent, "The alert") == 482


@pytest.mark.parametrize("sent", ["", None, "4.5", "-1", 0, True, "abc"])
def test_a_number_it_cannot_read_says_so(sent):
    with pytest.raises(NotNow, match="^The alert is a whole number from 1 up.$"):
        tools.number(sent, "The alert")


def test_a_word_it_does_not_know_names_the_ones_it_does():
    assert tools.one_of(" Live ", {"live": 1, "sandbox": 2}, "The mode") == 1
    with pytest.raises(NotNow, match="^The mode is one of: live, sandbox.$"):
        tools.one_of("paper", {"live": 1, "sandbox": 2}, "The mode")
