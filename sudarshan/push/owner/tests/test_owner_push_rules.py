"""D13: what a locked phone may read, how late a message may go, and how a burst is folded. Pure."""

from __future__ import annotations

import json

import pytest
from owner_push_kit import NOW, item

from sudarshan.push import MAX_PAYLOAD
from sudarshan.push.owner import contract as c
from sudarshan.push.owner import policy

MIN = 60_000


def read(**more) -> c.Item:
    found = c.Item.read(item(**more))
    assert found is not None
    return found


def shown_of(message: policy.Message) -> dict:
    return json.loads(message.body)


def test_the_kinds_are_the_briefs_and_the_reports_and_each_has_its_own_life():
    assert [kind.name for kind in c.KINDS] == [
        "orders", "market", "screener", "automation", "server", "reports"]  # fmt: skip
    lives = {kind.name: kind.keep_s for kind in c.KINDS}
    assert lives == {"orders": 1800, "market": 300, "screener": 300, "automation": 1800,
                     "server": 43200, "reports": 43200}  # fmt: skip
    # A price alert and a fill wake the phone; a report can wait for it.
    assert {k.name for k in c.KINDS if k.urgency == "high"} == {
        "orders", "market", "screener", "automation"}  # fmt: skip
    assert {k.name for k in c.KINDS if k.money} == {"orders", "automation", "reports"}
    for kind in c.KINDS:
        assert c.page(kind.page, "") == kind.page, "a kind's own page is one a tap may open"


def test_hidden_details_never_leave_the_server():
    order = read()
    hidden = shown_of(policy.single(order, hide=True))
    assert hidden["body"] == c.HIDDEN and hidden["title"] == f"Order filled · {c.BRAND}"
    text = json.dumps(hidden, ensure_ascii=False)
    for secret in ("NIFTY", "65", "101.45", "₹", "BUY"):
        assert secret not in text, secret
    plain = policy.single(order, hide=False)
    assert "BUY 65 NIFTY 21 OCT 25900 CE at ₹101.45" in shown_of(plain)["body"]
    assert plain.details and not policy.single(order, hide=True).details


def test_a_message_with_no_money_of_his_keeps_its_line_and_a_sender_can_only_hide_more():
    notice = read(kind="server", title="Upstox login failed", line="Open the Auto login page.")
    said = shown_of(policy.single(notice, hide=True))
    assert said["body"] == "Open the Auto login page."
    assert said["title"] == f"Upstox login failed · {c.BRAND}"
    assert not policy.single(notice, hide=False).details, "nothing of it is hidden: never dropped"
    flagged = read(kind="server", line="your position gains 1,200", money=True)
    assert shown_of(policy.single(flagged, hide=True))["body"] == c.HIDDEN
    # The kind decides for orders: a sender that forgets the flag, or says no, hides all the same.
    assert shown_of(policy.single(read(money=False), hide=True))["body"] == c.HIDDEN


@pytest.mark.parametrize(("kind", "title", "line", "says"), [
    ("market", "NIFTY crossed above 26,000.00", "now 26,003.15", "Market alert"),
    ("screener", "Breakouts: 3 new", "SBIN, TCS, INFY came in", "Screener"),
])  # fmt: skip
def test_with_details_hidden_an_alert_and_a_screen_name_nothing_the_owner_watches(
    kind, title, line, says
):
    """Owner's decision (v0.27.0): what he watches is his too. The title says only what kind of
    message it is and the line that there is something to see; neither the instrument, the level
    nor the screen's name leaves the server. With the switch off it shows as it always did."""
    item = read(kind=kind, title=title, line=line, tag=f"{kind}-7")
    hidden = policy.single(item, hide=True)
    assert shown_of(hidden) == {
        "v": 1, "kind": kind, "title": f"{says} · {c.BRAND}", "body": c.HIDDEN, "url": item.url,
        "tag": policy.phone_tag(f"{kind}-7"), "at": item.at, "renotify": False,
    }  # fmt: skip
    text = hidden.body.decode("utf-8")
    for word in ("NIFTY", "26,0", "Breakouts", "SBIN", "TCS", "INFY", "crossed"):
        assert word not in text, word
    assert (c.titled(item, True), c.shown(item, True)) == (says, c.HIDDEN)
    plain = policy.single(item, hide=False)
    assert shown_of(plain)["title"] == f"{title} · {c.BRAND}" and shown_of(plain)["body"] == line
    assert plain.details and not hidden.details, "one made before the switch went on is dropped"


def test_only_the_kinds_that_name_what_he_watches_have_a_title_of_their_own_kind():
    assert {k.name: k.plain for k in c.KINDS if k.plain} == {
        "market": "Market alert", "screener": "Screener"}  # fmt: skip
    order = read()
    assert c.titled(order, True) == c.titled(order, False) == order.title


@pytest.mark.parametrize("raw", [
    None, "text", {}, {**item(), "kind": "trinetra"}, {**item(), "kind": None},
    {**item(), "title": ""}, {**item(), "title": 5}, {**item(), "line": "   "},
    {**item(), "id": "with space"}, {**item(), "id": "x" * 97}, {**item(), "id": None},
    {**item(), "at": "now"}, {**item(), "at": 0}, {**item(), "at": True},
])  # fmt: skip
def test_what_is_not_a_message_is_never_one(raw):
    assert c.Item.read(raw) is None


def test_a_message_is_one_plain_line_cut_to_length():
    found = read(title="Order\nfilled\u202e", line="x" * 500)
    assert found.title == "Order filled" and len(found.line) == c.LINE_MAX
    assert found.line.endswith("...")
    longest = read(line="ગ" * 400, title="क" * 200)
    assert len(policy.single(longest, hide=False).body) < MAX_PAYLOAD
    assert len(policy.single(longest, hide=False).body) < 2600  # fits Firefox's bridge too


@pytest.mark.parametrize(("url", "opens"), [
    ("/orderbook?row=2412230001", "/orderbook?row=2412230001"),
    ("/market-alerts?alert=7", "/market-alerts?alert=7"),
    ("/reports?report=31", "/reports?report=31"),
    ("/orderbook?act=cancelall", "/orderbook"),
    ("/positions?row=x&act=exit", "/orderbook"),
    ("/positions?%61ct=exitall", "/orderbook"),
    ("/positions?row=x&%41CT=exit", "/orderbook"),
    ("/positions?a%63t=exit&row=x", "/orderbook"),
    ("/positions?ACT=exitall", "/orderbook"),
    ("/positions?act", "/orderbook"),
    ("/positions?+act=exitall", "/orderbook"),
    ("/positions?row=contract%7C1", "/positions?row=contract%7C1"),
    ("/positions?row=fact=1", "/positions?row=fact=1"),
    ("/family/positions", "/orderbook"),
    ("https://example.invalid/", "/orderbook"),
    ("//example.invalid/orderbook", "/orderbook"),
    ("/orderbook/../family", "/orderbook"),
    ("/api/v1/placeorder", "/orderbook"),
    ("javascript:alert(1)", "/orderbook"),
    (None, "/orderbook"),
])  # fmt: skip
def test_a_tap_opens_one_of_the_owners_pages_and_never_a_step_that_acts(url, opens):
    assert read(url=url).url == opens


def test_the_order_number_is_not_in_what_the_phone_keeps_as_a_tag():
    body = shown_of(policy.single(read(tag="order-2412230001"), hide=True))
    assert "2412230001" not in body["tag"] and len(body["tag"]) == 24
    assert body["tag"] == policy.phone_tag("order-2412230001")


def test_a_life_counts_from_when_it_happened():
    alert = read(kind="market", at=NOW - 4 * MIN)
    assert policy.expiry_ms(alert) == NOW + 1 * MIN
    assert policy.urgency(alert) == "high"
    assert policy.urgency(read(kind="server")) == "normal"
    assert policy.urgency(read(kind="server", urgent=True)) == "high"


def test_a_burst_goes_one_by_one_then_as_one_count():
    folding, now = policy.Folding(), NOW
    made = [folding.take(read(n=n), now + n, hide=False) for n in range(30)]
    singles = [m for m in made if m.tag != "more-orders"]
    folded = [m for m in made if m.tag == "more-orders"]
    assert len(singles) == policy.SINGLES == 5 and len(folded) == 25
    # A lane holds one per tag, so thirty legs are six notifications.
    assert len({m.tag for m in made}) == 6
    last = shown_of(folded[-1])
    assert last["title"] == f"25 more order updates · {c.BRAND}" and last["url"] == "/orderbook"
    assert last["renotify"] is False and "NIFTY" not in json.dumps(last)
    # The count waits for the rest of its burst, and every one of the burst waits for the same moment.
    assert {m.not_before_ms for m in folded} == {now + 5 + policy.FOLD_WAIT_MS}


def test_a_count_is_said_again_at_most_every_ten_seconds_and_starts_again_after_a_minute():
    folding = policy.Folding()
    for n in range(5):
        folding.take(read(n=n), NOW, hide=True)
    first = folding.take(read(n=5), NOW, hide=True)
    assert shown_of(first)["title"].startswith("1 more order update ·")  # one, not "1 updates"
    # The count went at first.not_before_ms; the next one waits ten seconds from there.
    later = folding.take(read(n=6), first.not_before_ms + 1, hide=True)
    assert later.not_before_ms == first.not_before_ms + policy.FOLD_EVERY_MS
    assert shown_of(later)["title"].startswith("2 more order updates")
    # A minute on, singles go again; a new burst counts from one.
    after = NOW + 3 * MIN
    again = [folding.take(read(n=20 + n), after, hide=True) for n in range(6)]
    assert [m.tag for m in again[:5]] == [f"orders-{20 + n}" for n in range(5)]
    assert shown_of(again[5])["title"].startswith("1 more order update ·")


def test_kinds_fold_apart():
    folding = policy.Folding()
    for n in range(9):
        folding.take(read(n=n, kind="market"), NOW, hide=True)
    assert folding.take(read(n=1), NOW, hide=True).tag == "orders-1"


def test_the_owner_sentences_are_plain_words():
    for key, words in c.WORDS.items():
        assert words.endswith((".", ".  ")) or key == "test_failed", key
        for banned in ("HTTP", "404", "410", "endpoint", "subscription", "VAPID", "Exception",
                       "arm ", "armed", "paper"):  # fmt: skip
            assert banned not in words, (key, banned)
