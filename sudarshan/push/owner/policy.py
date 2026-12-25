"""The delivery rules, pure (D13): how late a message may still go, and how a burst is folded.

No I/O and no clock of its own: the time comes in, the decision goes out.

* **Never late as if new.** A message lives as long as its kind says (``contract.KINDS``), counted
  from when the thing happened, not from when it was sent: a market alert 5 minutes, a fill 30, a
  server notice 12 hours. What is left of that is the ``TTL`` the push service gets, so a phone that
  was away does not get an old price alert when it comes back.
* **Repeats collapse.** A message carries a tag (its order, its alert, its report). A newer one with
  the same tag takes the place of one still waiting here, and of the one already on the phone.
* **A burst is folded.** Of one kind, ``SINGLES`` notifications a minute go one by one; the rest are
  counted into a single "7 more order updates", said again at most every ``FOLD_EVERY_MS`` as the
  count grows. A basket of thirty legs, or a gap-up morning on a long list, is six notifications.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import dataclass, field

from . import contract as c

SINGLES = 5
MINUTE_MS = 60_000
#: The first count waits this long for the rest of its burst, then the count is said again no more
#: often than FOLD_EVERY_MS.
FOLD_WAIT_MS = 2_000
FOLD_EVERY_MS = 10_000
#: How long a test may wait at the push service for a phone that is away.
TEST_KEEP_MS = 60_000
SEE_ALL = "Tap to see them all in SUDARSHAN."


@dataclass(frozen=True)
class Message:
    """One notification ready to go: ``body`` is what the phone's worker reads."""

    kind: str
    tag: str
    body: bytes = field(repr=False)
    expires_ms: int
    urgency: str
    #: Not before this: a folded count waits for the rest of its burst.
    not_before_ms: int = 0
    #: It holds what "Hide details" hides: dropped, not sent, if that is turned on meanwhile.
    details: bool = False


def expiry_ms(item: c.Item) -> int:
    """The moment after which the message is history."""
    return item.at + c.BY_NAME[item.kind].keep_s * 1000


def urgency(item: c.Item) -> str:
    return c.HIGH if item.urgent else c.BY_NAME[item.kind].urgency


def phone_tag(tag: str) -> str:
    """The tag as the phone keeps it: a digest, so no order number sits in a notification's data,
    which other apps on the phone may be allowed to read."""
    return hashlib.sha256(tag.encode("utf-8")).hexdigest()[:24]


def body(*, kind: str, title: str, line: str, url: str, tag: str, at: int, renotify: bool) -> bytes:
    """What the phone's worker (``/owner-sw.js``) shows: what happened with the app's name after
    it (rule 2), the one line, where a tap goes, and when it happened."""
    return json.dumps(
        {"v": 1, "kind": kind, "title": f"{title} · {c.BRAND}", "body": line, "url": url,
         "tag": phone_tag(tag), "at": at, "renotify": renotify},
        separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")  # fmt: skip


def single(item: c.Item, hide: bool) -> Message:
    line, title = c.shown(item, hide), c.titled(item, hide)
    made = body(kind=item.kind, title=title, line=line, url=item.url, tag=item.tag,
                at=item.at, renotify=item.renotify)  # fmt: skip
    return Message(item.kind, item.tag, made, expiry_ms(item), urgency(item),
                   details=(line, title) != (c.shown(item, True), c.titled(item, True)))  # fmt: skip


def test_message(at: int) -> Message:
    made = body(kind=c.TEST, title=c.TEST_TITLE, line=c.TEST_LINE, url=c.PAGE, tag=c.TEST, at=at,
                renotify=True)  # fmt: skip
    return Message(c.TEST, c.TEST, made, at + TEST_KEEP_MS, c.HIGH)


def counted(kind: c.Kind, count: int) -> str:
    """ "1 more order update", "7 more order updates"."""
    return f"{count} more {kind.one}{'' if count == 1 else 's'}"


@dataclass
class _Burst:
    singles: deque[int] = field(default_factory=deque)
    folded: int = 0
    last_folded: int = 0  # when the newest one was counted in
    due: int = 0  # when the count goes, or last went


class Folding:
    """Which messages go one by one and which are counted into "N more"."""

    def __init__(self) -> None:
        self._kinds: dict[str, _Burst] = {}

    def take(self, item: c.Item, now: int, hide: bool) -> Message:
        """The notification this message becomes: its own, or its kind's count so far."""
        burst = self._kinds.setdefault(item.kind, _Burst())
        while burst.singles and burst.singles[0] <= now - MINUTE_MS:
            burst.singles.popleft()
        if len(burst.singles) < SINGLES:
            burst.singles.append(now)
            return single(item, hide)
        if now - burst.last_folded >= MINUTE_MS:
            burst.folded = 0  # an earlier burst's count is over: this one counts from one
        burst.folded += 1
        burst.last_folded = now
        if burst.due <= now:  # none waits to go: this one makes the next
            burst.due = max(now + FOLD_WAIT_MS, burst.due + FOLD_EVERY_MS)
        kind = c.BY_NAME[item.kind]
        tag = f"more-{item.kind}"
        made = body(kind=item.kind, title=counted(kind, burst.folded), line=SEE_ALL, url=kind.page,
                    tag=tag, at=item.at, renotify=False)  # fmt: skip
        return Message(item.kind, tag, made, expiry_ms(item), urgency(item), burst.due)
