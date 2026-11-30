"""Two faults in a row (M13.12, v0.18.0): a read already known to be refused alone, then the token
itself stops being accepted.

Before this, the read's tries kept saying "the rest of the Upstox tab is not affected" until the
next holdings or positions read (the tab, or the 15:55 closing record): a try that Upstox refused
again was taken as settled by the verdict found before it was sent. Now a try refused again is
settled afresh (``UpstoxReader.judge``): by a holdings or positions answer since it was sent, or
else one holdings read. The token's refusal then wins at that try. Nothing more is asked on the
quiet path: a refresh of the whole tab settles its own tries, and while Upstox answers nothing is
asked but what is shown. Upstox is a transport in memory; nothing here leaves the machine.
"""

from __future__ import annotations

from test_portfolio_orders_trades import ist
from test_portfolio_token_judge import AT_0800, AT_1115, FOUR, go

from sudarshan.portfolio import reports
from sudarshan.portfolio import upstox as up

NOT_FUNDS = up.WORDS["not_allowed_funds"]
TOKEN = up.WORDS["token_refused"]


def test_a_try_refused_after_the_token_stopped_says_the_tokens_words_at_that_try(tmp_path):
    """The Funds view reads every 45 seconds. Funds is refused alone at 11:00 (the token is
    accepted); the token stops at 11:05. Until the 11:15 try nothing tells: the words stay as they
    were, and nothing is asked. The try is refused again and settled afresh: one holdings read,
    refused, so funds says the token's words and the System page fails at that try. Then nothing
    more is asked until Tuesday 08:01 (the token's own retry is another job)."""

    async def steps(world):
        world.upstox.status["funds"] = 401
        views = {}
        while world.clock() <= ist(8, 1, day=27):
            if world.clock() >= ist(11, 5):  # the token stops (first met at 11:05:15)
                world.upstox.status.update(dict.fromkeys(FOUR, 401))
            views[world.clock()] = (await world.view("funds"))["funds"]
            world.clock.advance(45)
        return views

    world, views = go(tmp_path, steps)
    assert views[ist(11)]["note"] == views[ist(11, 14, 15)]["note"] == NOT_FUNDS + AT_1115
    assert views[ist(11, 15)]["note"] == TOKEN
    assert views[ist(8, 0, 45, day=27)]["note"] == TOKEN
    assert world.upstox.asked("funds") == [ist(11), ist(11, 15)]
    assert world.upstox.asked("holdings") == [ist(11), ist(11, 15)]
    assert len(world.upstox.calls) == 4 and world.line == ["ok", "failed"]
    assert world.reader._paused == {}


def test_a_report_try_refused_after_the_token_stopped_says_the_tokens_words(tmp_path):
    """The trade history (the History view, Read again, the nightly read) is refused alone at
    11:00; the token stops later. Its try at 11:15 lets one holdings read through, refused: the
    report says the token's words, not that the rest of the tab is not affected."""

    async def steps(world):
        world.upstox.status["trades"] = 401
        reader = reports.ReportReader(None, world.reader)
        first, _ = await reader._call("trades", {})
        world.clock.advance(5 * 60)
        world.upstox.status.update(dict.fromkeys((*FOUR, "trades"), 401))
        world.clock.advance(10 * 60)
        then, _ = await reader._call("trades", {})
        return first, then

    world, (first, then) = go(tmp_path, steps)
    assert first == "trades_not_allowed" and then == "token_refused"
    assert world.upstox.asked("holdings") == [ist(11), ist(11, 15)]
    assert world.line == ["ok", "failed"]


def test_the_tabs_own_refresh_settles_its_tries_with_nothing_more(tmp_path):
    """The quiet path of a read refused for real: the token is accepted and the whole tab is
    read every 45 seconds from 11:00 to 11:31. Funds' try at 11:15 is settled by the holdings read
    of the same refresh: Upstox is asked for exactly what the tab shows, and funds says the rest is
    not affected throughout."""

    async def steps(world):
        world.upstox.status["funds"] = 401
        views = {}
        while world.clock() <= ist(11, 31):
            views[world.clock()] = (await world.view(*FOUR))["funds"]
            world.clock.advance(45)
        return views

    world, views = go(tmp_path, steps)
    refreshes = len(views)
    counts = {read: len(world.upstox.asked(read)) for read in FOUR}
    assert counts == {"holdings": refreshes, "positions": refreshes, "mtf": refreshes, "funds": 2}
    assert world.upstox.asked("funds") == [ist(11), ist(11, 15)]
    assert views[ist(11)]["note"] == NOT_FUNDS + AT_1115
    assert views[ist(11, 15)]["note"] == views[ist(11, 30, 45)]["note"] == NOT_FUNDS + AT_0800
    assert set(world.line) == {"ok"}


def test_nothing_more_is_asked_while_upstox_answers_the_whole_tab(tmp_path):
    """The quiet path: an hour of whole-tab refreshes and Funds views with every answer 200 asks
    Upstox exactly what is shown, and no holdings read more."""

    async def steps(world):
        for _ in range(40):
            await world.view(*FOUR)
            world.clock.advance(45)
            await world.view("funds")
            world.clock.advance(45)
        return None

    world, _ = go(tmp_path, steps)
    counts = {read: len(world.upstox.asked(read)) for read in FOUR}
    assert counts == {"holdings": 40, "positions": 40, "mtf": 40, "funds": 80}
