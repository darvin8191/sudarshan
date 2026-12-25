"""The family review of v0.26.0, fixed in v0.27.0: each finding as a test that fails on the code
it was found in. Every server binds an ephemeral port on 127.0.0.1; names and figures are invented.

1. a part switched off lets its prices go on an open socket, whatever else is switched on;
2. one member's phone cannot use up what another member's needs (the service's half; the bridge's
   is ``sudarshan/tests/test_family_parts.py``);
3. the chart and a member's kept search need both halves, as every part does;
5. a list the owner shares takes its place on the feed before a scan's rows and a chain's legs;
6. the candles of an earlier day go at the day's change, not when somebody opens a chart;
4, 7, 8 and the suspicion: one rule (``partmask.py``) for what a member's privacy and the switch's
   level leave of the journal, a goal and TRINETRA's label, applied by both halves (the
   publisher's is ``sudarshan/tests/test_family_ring.py``).
"""

from __future__ import annotations

import asyncio

import pytest
from family_partskit import PartsWorld, next_of, until
from family_planekit import MONDAY, frame, ist, list_row
from family_testkit import close
from test_family_chain import listing, spot_at
from test_family_ownlist import book_of, share
from test_family_scans import answers

from sudarshan.family import partmask, partread, words
from sudarshan.family.chart import Bars, Charts
from sudarshan.family.errors import FamilyError, StoreError

LEG, LEG_KEY = ("NIFTY17NOV2624000CE", "NFO"), "NSE_FO|24000CE17"


def run(coro):
    try:
        return asyncio.run(coro)
    finally:
        close(None)


def journal_answer(asked: dict) -> dict:
    return {"state": "ok", "totals": {"trades": 1, "won": 1, "lost": 0, "flat": 0,
                                      "won_percent": 100.0}, "money": None, "days": []}  # fmt: skip


async def ticks_reach(world: PartsWorld, sock, price: float, seconds: float = 1.0) -> bool:
    """Whether a tick of the leg published now reaches the phone."""
    try:
        async with asyncio.timeout(seconds):
            while True:
                world.feed.publish(LEG_KEY, {**frame(price, 100.0), "oi": 330_000})
                try:
                    await next_of(sock, "market_data", seconds=0.2,
                                  where=lambda m: m["data"].get("ltp") == price)  # fmt: skip
                    return True
                except TimeoutError:
                    pass
    except TimeoutError:
        return False


# ---- 1: a part switched off is let go on an open socket ------------------------------------------
@pytest.mark.parametrize("own_list_on", [False, True])
def test_a_chain_switched_off_lets_its_legs_go_at_once(tmp_path, own_list_on):
    """With the member's own list on, the switch's change forgot the list's rows, the list had no
    answer any more, and the socket lets go only once every source has one: the legs kept ticking
    for 70 s and more. Fails on the old code with the own list on."""

    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["chain"] = listing
            world.openalgo.parts["symbols"] = book_of(share(1))
            made = await world.switch(mid, "chain", "NIFTY")
            if own_list_on:
                await world.switch(mid, "own_list", "own")
            await spot_at(world, 24_020.0)
            assert (await world.get("/chain?index=NIFTY", cookie))[0] == 200
            sock = await world.phone(cookie)
            # a page's first subscribe: a symbol that waits for the member's reads, and the leg
            await world.follow(sock, ("SOMELIST", "NSE"), LEG)
            await next_of(sock, "subscribe", where=lambda m: m["status"] == "success")
            await next_of(sock, "subscribe", where=lambda m: m["status"] == "error")
            seat = next(iter(world.plane.dialect.seats.values()))
            assert LEG in seat.follows and await ticks_reach(world, sock, 121.0)
            await world.switch_off(made)
            assert (await world.get("/chain?index=NIFTY", cookie))[0] == 403
            await until(lambda: LEG not in seat.follows, seconds=3.0)
            assert not await ticks_reach(world, sock, 122.0)
            await until(lambda: LEG_KEY not in world.plane.feed.allocated, seconds=5.0)
            await sock.close()

    run(go())


def test_switches_that_cannot_be_read_again_are_off_and_the_socket_lets_go(tmp_path):
    """Less, never more: a member whose switches could not be read after a change was left with
    no answer at all, so nothing they followed was ever let go."""

    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["chain"] = listing
            await world.switch(mid, "chain", "NIFTY")
            await spot_at(world, 24_020.0)
            assert (await world.get("/chain?index=NIFTY", cookie))[0] == 200
            sock = await world.phone(cookie)
            await world.follow(sock, LEG)
            await next_of(sock, "subscribe", where=lambda m: m["status"] == "success")
            seat = next(iter(world.plane.dialect.seats.values()))
            switches, read = world.plane.switches, world.service.store.read

            async def broken(*args, **kwargs):
                raise StoreError("database is locked")

            world.service.store.read = broken
            try:
                await switches.changed()
            finally:
                world.service.store.read = read
            assert switches.known(mid) and switches.kept(mid) == {}
            await until(lambda: LEG not in seat.follows, seconds=3.0)
            await sock.close()

    run(go())


# ---- 2: each member at their own pace -------------------------------------------------------------
def test_one_members_journal_days_stop_at_their_own_pace_and_cost_nobody_else(tmp_path):
    """The journal's route had no pace: 150 different days were 150 requests at OpenAlgo's sealed
    door, whose limit was one for every member. Fails on the old code: all 150 went through."""

    async def go():
        async with PartsWorld(tmp_path) as world:
            a, cookie_a = await world.member()
            b, cookie_b = await world.member()
            world.openalgo.parts["journal"] = journal_answer
            for mid in (a, b):
                await world.switch(mid, "journal", "trades", "restricted")
            answered = []
            for n in range(150):
                day = 20260101 + n % 28 + 100 * (n // 28)
                answered.append(await world.get(f"/journal?day={day}", cookie_a))
            asked = [c for c in world.openalgo.part_calls if c[0] == "journal"]
            assert len(asked) == partread.READS_A_MINUTE
            assert [status for status, _ in answered].count(200) == partread.READS_A_MINUTE
            status, said = answered[-1]
            assert (status, said["code"], said["message"]) == (
                503,
                "busy",
                words.WORDS["part_busy"],
            )
            # a day already read is still answered from what is kept, and the other member is served
            assert (await world.get("/journal?day=20260101", cookie_a))[0] == 200
            assert (await world.get("/journal?day=20260105", cookie_b))[0] == 200
            assert (
                len([c for c in world.openalgo.part_calls if c[0] == "journal"]) == len(asked) + 1
            )

    run(go())


def test_the_pace_counts_before_anything_is_asked_or_kept():
    now = [0.0]
    pace = partread.Pace(2, "part_busy", monotonic=lambda: now[0])
    pace.take(1)
    pace.take(1)
    with pytest.raises(FamilyError) as refused:
        pace.take(1)
    assert refused.value.code == "busy" and str(refused.value) == words.WORDS["part_busy"]
    pace.take(2)  # another member's count is their own
    now[0] = 59.9
    with pytest.raises(FamilyError):
        pace.take(1)  # a refusal is not counted: a minute after the second, there is room again
    now[0] = 60.0
    pace.take(1)
    now[0] = 200.0
    pace.take(3)
    assert set(pace._asked) == {3}  # members who left are not kept

    class Client:
        calls = 0

        async def part(self, op, member, **fields):
            Client.calls += 1
            return {}

    reader = partread.PartReader(Client(), words="journal_down", clock=lambda: 0,
                                 pace=partread.Pace(1, "part_busy"))  # fmt: skip

    async def go():
        await reader.read({"id": 1, "role": "viewer"}, "journal", day=1)
        with pytest.raises(FamilyError):
            await reader.read({"id": 1, "role": "viewer"}, "journal", day=2)

    asyncio.run(go())
    assert Client.calls == 1 and len(reader._kept) == 1


def test_adding_to_the_own_list_is_paced_before_openalgo_is_asked(tmp_path, monkeypatch):
    from sudarshan.family import ownlist

    monkeypatch.setattr(ownlist, "CHANGES_A_MINUTE", 3)

    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["symbols"] = book_of(share(1))
            await world.switch(mid, "own_list", "own")
            codes = []
            for n in range(6):  # a symbol OpenAlgo does not know: asked every time, never kept
                status, said = await world.post("/own_list", cookie, symbol=f"NONE{n}",
                                                exchange="NSE")  # fmt: skip
                codes.append((status, said.get("message")))
            assert codes[:3] == [(400, words.WORDS["own_unknown"])] * 3
            assert codes[3:] == [(503, words.WORDS["own_busy"])] * 3
            assert [op for op, _ in world.openalgo.part_calls].count("symbols") == 3

    run(go())


# ---- 3: both halves ---------------------------------------------------------------------------
def test_a_chart_needs_openalgos_note_as_well_as_the_services_row(tmp_path):
    """The chart reads nothing of OpenAlgo's, so it opened on the service's own row alone. Fails
    on the old code: 200."""

    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            status, _ = await world.admin("share_set", kind="chart", ref="prices", level="view",
                                          member_id=mid)  # fmt: skip
            assert status == 200 and not world.openalgo.switched  # the row; no note at OpenAlgo
            path = "/chart?symbol=NIFTY&exchange=NSE_INDEX&span=day"
            status, answer = await world.get(path, cookie)
            assert (status, answer["code"]) == (403, "not_shared")
            world.openalgo.switched[(mid, "chart", "prices")] = "view"
            world.plane.charts.forget(mid)
            assert (await world.get(path, cookie))[0] == 200
            world.plane.charts.forget(mid)
            world.openalgo.down = True  # no answer is not a yes
            status, answer = await world.get(path, cookie)
            assert (status, answer["message"]) == (503, words.WORDS["chart_down"])

    run(go())


def test_a_kept_search_answers_only_the_member_who_made_it(tmp_path):
    """A search was kept ten minutes for every member, so a member the service has a row for and
    OpenAlgo's note does not was answered from another's. Fails on the old code: 200 with hits."""

    async def go():
        async with PartsWorld(tmp_path) as world:
            a, cookie_a = await world.member()
            world.openalgo.parts["symbols"] = book_of(share(1))
            await world.switch(a, "own_list", "own")
            assert (await world.get("/symbols?q=OWN", cookie_a))[0] == 200
            b, cookie_b = await world.member()
            status, _ = await world.admin("share_set", kind="own_list", ref="own", level="view",
                                          member_id=b)  # fmt: skip
            assert status == 200  # the service's row alone
            for path in ("/symbols?q=OWN", "/own_list"):
                status, answer = await world.get(path, cookie_b)
                assert (status, answer.get("code")) == (403, "not_shared"), path
            assert (await world.get("/symbols?q=OWN", cookie_a))[0] == 200  # still theirs

    run(go())


def test_the_own_lists_prices_wait_for_openalgos_note_too(tmp_path):
    async def go():
        async with PartsWorld(tmp_path, feed=True) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["symbols"] = book_of(share(1))
            made = await world.switch(mid, "own_list", "own")
            status, _ = await world.post("/own_list", cookie, symbol="OWN1", exchange="NSE")
            assert status == 200
            await world.switch_off(made)
            # switched on again at the service alone: the rows are there, the note is not
            status, _ = await world.admin("share_set", kind="own_list", ref="own", level="view",
                                          member_id=mid)  # fmt: skip
            assert status == 200
            sock = await world.phone(cookie)
            await world.follow(sock, ("OWN1", "NSE"))
            refused = await next_of(sock, "subscribe", where=lambda m: m["status"] == "error")
            assert refused["symbols"] == [{"symbol": "OWN1", "exchange": "NSE"}]
            assert world.plane.own.keys(mid) == set()
            await sock.close()

    run(go())


# ---- 5: a shared list comes first on the feed ------------------------------------------------------
def test_a_shared_list_takes_its_place_before_a_scans_row_followed_earlier(tmp_path):
    """The quota holds the three indices and one more. A scan's row followed first kept the place,
    and another member's shared list was "not real-time". Fails on the old code."""

    async def go():
        async with PartsWorld(tmp_path, feed=True, max_claims=4) as world:
            a, cookie_a = await world.member()
            b, cookie_b = await world.member()
            answers(world)
            await world.switch(a, "scan", "7")
            await world.get("/scans/7", cookie_a)
            world.openalgo.add(7, "Swing", [list_row(1)])
            world.openalgo.shared.add(("member", b, 7))
            assert (await world.admin("share_set", kind="watchlist", ref="7", level="view",
                                      member_id=b))[0] == 200  # fmt: skip
            await world.get("/watchlists", cookie_b)
            sock_a, sock_b = await world.phone(cookie_a), await world.phone(cookie_b)
            await world.follow(sock_a, ("HIT1", "NSE"))
            await next_of(sock_a, "subscribe", where=lambda m: m["status"] == "success")
            await until(lambda: "NSE_EQ|HIT0000001" in world.plane.feed.allocated)
            await world.follow(sock_b, ("LIST1", "NSE"))
            await next_of(sock_b, "subscribe", where=lambda m: m["status"] == "success")
            await until(lambda: "NSE_EQ|LIST0000001" in world.plane.feed.allocated, seconds=5.0)
            assert "NSE_EQ|HIT0000001" not in world.plane.feed.allocated
            await sock_a.close()
            await sock_b.close()

    run(go())


def test_the_claim_orders_shared_lists_then_chains_then_scans_then_own_lists():
    from sudarshan.family.viewer_ws import Dialect, Seat

    class Source:
        def __init__(self, keys):
            self.held = keys

        def keys(self, member_id):
            return set(self.held)

    class Books:
        def book_keys(self):
            return {"book"}

    async def judge(_):
        return None

    async def go():
        dialect = Dialect(judge=judge, symbols=None, books=Books())
        shared, own, chains, scans = (
            Source({"list"}),
            Source({"own"}),
            Source({"leg"}),
            Source({"hit"}),
        )
        dialect.sources += [shared, own, chains, scans]
        dialect.last += [chains, scans, own]
        dialect.seats["s"] = Seat("s", {"id": 1})
        for n, key in enumerate(("own", "hit", "leg", "list", "book")):  # followed in this order
            dialect.by_key[key] = {("s", (key, "NSE"))}
            dialect.order[key] = n
        assert dialect.wanted() == (["book"], ["list", "leg", "hit", "own"])

    asyncio.run(go())


# ---- 6: yesterday's candles go at the day's change -------------------------------------------------
def test_candles_of_an_earlier_day_go_with_the_first_tick_of_the_next(tmp_path):
    """They stayed until somebody opened a chart: twenty days of option legs nobody follows any
    more were all still held. Fails on the old code: 60 symbols a day kept."""
    now = [ist(MONDAY, 9, 15)]
    charts = Charts(http=None, feed_url="http://127.0.0.1:1", etc_dir=tmp_path, symbols=None,
                    dialect=None, market=None, switches=None, clock=lambda: now[0],
                    client=None)  # fmt: skip
    day = 86_400_000
    for n in range(5):
        now[0] = ist(MONDAY, 9, 15) + n * day
        for leg in range(60):
            for minute in range(3):
                charts.tick(
                    f"NSE_FO|{n}-{leg}", {"ltp": 100.0, "timestamp": now[0] + minute * 60_000}
                )
        assert len(charts.bars) == 60, n
    assert isinstance(charts.bars, Bars)


# ---- 4, 7, 8, the suspicion: one rule for both halves ---------------------------------------------
TOTALS = {"trades": 37, "won": 21, "lost": 14, "flat": 2, "won_percent": 56.76}
CASH = {"net_paise": 9_000, "gross_paise": 10_000, "charges_paise": 1_000,
        "charges_estimated": True, "charges_missing": 3}  # fmt: skip
DAYS = [{"day": 20261221, "trades": 5, "won": 3, "net_paise": 700}]


@pytest.mark.parametrize(
    ("pnl", "orders", "amounts", "totals", "money", "days"),
    [
        (True, True, True, TOTALS, CASH, DAYS),
        (True, True, False, TOTALS, None, [{**DAYS[0], "net_paise": None}]),
        (False, True, True, {**dict.fromkeys(TOTALS), "trades": 37}, None,
         [{"day": 20261221, "trades": 5, "won": None, "net_paise": None}]),
        (True, False, True, {**dict.fromkeys(TOTALS), "won_percent": 57.0},
         {**CASH, "charges_missing": None},
         [{"day": 20261221, "trades": None, "won": None, "net_paise": 700}]),
        (True, False, False, {**dict.fromkeys(TOTALS), "won_percent": 57.0}, None, []),
        (False, False, True, dict.fromkeys(TOTALS), None, []),
    ],
    ids=["all", "no money", "P&L hidden", "orders hidden", "orders hidden, no money", "both"],
)  # fmt: skip
def test_the_journals_rule(pnl, orders, amounts, totals, money, days):
    assert partmask.journal(TOTALS, CASH, DAYS, pnl=pnl, orders=orders, amounts=amounts) == (
        totals, money, days)  # fmt: skip
    if not orders:  # nothing left adds up to, or bounds, the number of trades
        left = [v for v in (*totals.values(), *(money or {}).values()) if type(v) is int]
        assert not {37, 21, 14, 2, 3, 5} & set(left)


def test_the_journals_rule_keeps_a_zero_of_missing_charges_and_no_totals():
    cash = {**CASH, "charges_missing": 0}
    assert partmask.journal(None, cash, [], pnl=True, orders=False, amounts=True) == (
        None, cash, [])  # fmt: skip


GOAL = {"id": 7, "name": "A house", "percent": 42.1, "on_track": True, "value_paise": 1,
        "target_paise": 2, "monthly_paise": 3, "months_left": 48, "problem": False}  # fmt: skip


@pytest.mark.parametrize(
    ("pnl", "amounts", "problem", "percent", "on_track", "value"),
    [
        (True, True, False, 42.1, True, 1),
        (True, False, False, None, True, None),  # without the amounts: not how far either
        (False, True, False, None, None, None),
        (True, True, True, None, None, None),
    ],
    ids=["with the amounts", "without", "P&L hidden", "not worked out"],
)
def test_a_goals_rule(pnl, amounts, problem, percent, on_track, value):
    out = partmask.goal({**GOAL, "problem": problem}, pnl=pnl, amounts=amounts)
    assert (out["percent"], out["on_track"], out["value_paise"]) == (percent, on_track, value)
    assert (out["name"], out["months_left"]) == ("A house", 48)
    assert (out["target_paise"] is None, out["monthly_paise"] is None) == (value is None,) * 2


@pytest.mark.parametrize("words_", ["Trending up", "range bound", "Risk-off", "FII distribution",
                                    "Range with a downward lean, volatile",
                                    "  Strong   uptrend "])  # fmt: skip
def test_a_label_of_the_known_words_passes(words_):
    assert partmask.label(words_) == " ".join(words_.split())


@pytest.mark.parametrize("text", ["Above 25000", "Buy NIFTY", "Trending up 71.5%", "up/down",
                                  "Trending\nup", "", " ", None, 5, ["up"], "up " * 14,
                                  "Sell on rise", "INFY strong", "up - down",
                                  "up,down", "up, 25000", ", up"])  # fmt: skip
def test_a_label_with_anything_else_in_it_is_left_out(text):
    assert partmask.label(text) is None


def test_the_service_passes_trinetras_label_only_when_it_is_the_known_words(tmp_path):
    """The suspicion: the label went on as free text, here as at the publisher."""

    def reading(asked: dict) -> dict:
        row = {"bias": "bull", "quality": "ok", "since": 1, "as_of": 2}
        return {"state": "ok", "fresh": "fresh", "read_at": 3, "rows": [
            {**row, "instrument": "NIFTY", "label": "Buy above 25000"},
            {**row, "instrument": "BANKNIFTY", "label": "Range bound"},
            {**row, "instrument": "INFY", "label": "Trending up"}]}  # fmt: skip

    async def go():
        async with PartsWorld(tmp_path) as world:
            mid, cookie = await world.member()
            world.openalgo.parts["regime"] = reading
            await world.switch(mid, "regime", "market")
            rows = (await world.get("/regime", cookie))[1]["data"]["rows"]
            assert [(r["instrument"], r["label"]) for r in rows] == [
                ("NIFTY", None), ("BANKNIFTY", "Range bound")]  # fmt: skip

    run(go())
