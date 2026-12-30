"""The watcher's decisions: which price reaches a level, when an exit is asked for, and when the
server must say it is not watching (M5.20; the cases are README.md's table).

One event loop owns everything here. A price (``on_price``) is judged and, when it reaches a level,
the claim is taken **in the same step**, before anything is awaited: no second price, change or
removal can find the position free. The claim is written to the file, then OpenAlgo is asked once
(``gateway.exit``), and its answer decides what becomes of the claim:

* sent, or not confirmed: kept, until OpenAlgo's books show how it ended;
* anything that says nothing was sent: let go. The next price judges again, no sooner than
  ``RETRY_S``.

What is held is never guessed from prices: OpenAlgo's ``look`` says it, after something happened
(set, an order of the position changed, an exit was sent, a start, the day's open), and the exit
itself is sized there from fresh books. The engine reads no clock of its own (``clock``, ``mono``)
and does no I/O of its own: a test drives it whole.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any

from sudarshan.autologin.schedule import IST
from sudarshan.bracket import contract as c
from sudarshan.bracket import flag, rules, words
from sudarshan.bracket.record import ASKED, MAYBE, SENT, Claim, Record
from sudarshan.bracket.store import AlreadyWatched, StoreError
from sudarshan.bracket.watched import Session, Watched

log = logging.getLogger("sudarshan.bracket")

#: After a refusal the next try waits this long; the last figure repeats (default B5).
RETRY_S = (5.0, 10.0, 20.0, 40.0, 60.0)
#: Another exit of the position works, or the owner's own order is closing it: how soon again.
WAIT_FOR_OTHER_S = 5.0
#: After an exit was sent the books are looked at after these waits, then every last one, until
#: they show how it ended. An order event looks at once.
AFTER_EXIT_S = (1.0, 3.0, 6.0, 15.0, 30.0, 60.0)
#: An order event waits this long for the ones that come with it (a part fill, then the rest).
EVENT_SETTLE_S = 0.7
#: "Nothing held" with no exit of ours behind it is believed when two reads this far apart agree.
FLAT_AGAIN_S = 5.0
#: A read of the books that failed is tried again after these waits.
LOOK_AGAIN_S = (3.0, 6.0, 15.0, 30.0, 60.0)
#: Whether OpenAlgo answers and is logged in is asked this often while a session is on.
READY_EVERY_S = 30.0
#: The next day is asked about this long before it opens (the login, the hours).
BEFORE_OPEN_MS = 10 * 60_000
#: The feed says it is alive every 5 s; quiet for this long it is down.
FEED_QUIET_S = 15.0
#: Prices come many times a second while the market trades; none at all for this long is a fault.
PRICES_QUIET_S = 20.0
#: How long a fault lasts before Telegram says it (default B8), and between two about one cause.
TELL_AFTER_S = 20.0
TELL_GAP_S = 300.0
#: An exit still open this long after it was sent is told (L11).
WORKING_AFTER_S = 30.0
#: An exit OpenAlgo has not answered for this long is told, while its answer is waited for (L9).
NO_ANSWER_S = 15.0
#: The claim is written before the exit is asked for, but a slow disk holds an exit up for no
#: longer than this (R7): the claim in memory and OpenAlgo's own hold the position meanwhile.
CLAIM_WRITE_S = 1.0
#: An exit that may have gone is not read as "ended without a fill" before this: Upstox's order
#: book can be a moment behind its own answer. OpenAlgo's own hold on it lasts longer (150 s).
MAYBE_AT_LEAST_MS = 10_000
#: The same thing about one position is not told twice within this.
SAME_AGAIN_S = 300.0
#: "Exit sent" is told again only after this, for an order that Upstox keeps taking and ending.
SENT_AGAIN_S = 60.0
#: A trail's new stop reaches the file at most this often.
SAVE_EVERY_S = 1.5
#: A contract whose last trade is older than this while the feed is connected is asked about at
#: Upstox (default B9): its price there, beside what is held. No more often than every
#: ``PRICE_CHECK_S``, and never for one that trades.
PRICE_OLD_MS = 180_000
PRICE_CHECK_S = 300.0
#: The feed sends the price that stands as soon as it follows a contract, also of one that has not
#: traded today. One it has sent nothing of for this long is not being sent (W9).
UNHEARD_S = 60.0
#: What is shown of the ones that ended.
ENDED_SHOWN_MS = 24 * 3_600_000
ENDED_SHOWN = 20

#: What became of an exit that was sent and ended with the position still open: Upstox takes an
#: order, and its risk check can reject it a second later. Tried again as a refusal is (L8).
UNFILLED = "unfilled"

#: Status codes that mean the server is not doing its job; told on Telegram.
CANNOT = frozenset(
    {"off", "fault", "claim", "feed_down", "feed_silent", "no_price", "openalgo", "login", "books"}
)
#: A fault of this program's own with one position is said for this long after it last happened.
FAULT_LASTS_S = 60.0


def remind_after(lasted: float) -> float:
    """How long after a refusal was told it is told again, by how long it has lasted: each minute
    for 5 minutes, each 5 until 30, then each 15 (sudarshan/books/held_exits.remind_after)."""
    return 60.0 if lasted < 300.0 else 300.0 if lasted < 1800.0 else 900.0


class Refused(Exception):
    """An op the owner asked for was refused; ``code`` one of ``contract.ERROR_STATUS``."""

    def __init__(self, code: str, message: str, field: str | None = None):
        super().__init__(message)
        self.code, self.message, self.field = code, message, field


def _refuse(code: str, word: str) -> Refused:
    return Refused(code, words.REFUSALS[word])


class Engine:
    """Every watched position. Methods are called on the service's one event loop."""

    def __init__(
        self,
        store: Any,
        gateway: Any,
        tell: Callable[[str], None],
        *,
        stage: str,
        clock: Callable[[], int] = lambda: int(time.time() * 1000),
        mono: Callable[[], float] = time.monotonic,
    ):
        self.store, self.gateway, self.tell = store, gateway, tell
        self.stage, self.clock, self.mono = stage, clock, mono
        self.open: dict[tuple, Watched] = {}
        self.ended: list[Record] = []
        self.by_key: dict[str, list[Watched]] = {}
        #: Set when the keys to follow changed; the feed's claims job waits on it.
        self.keys_changed = asyncio.Event()
        #: The feed, as its health frames say.
        self.feed_heard: float | None = None
        self.feed_live = False
        self.prices_age: float | None = None
        self.last_price: float | None = None  # monotonic, any followed key
        self.claimed: frozenset[str] = frozenset()
        self.claim_refused = False
        #: OpenAlgo, as its answers say.
        self.openalgo_misses = 0
        self.logged_in = True
        self.ready_at = 0.0
        self.orders_up = False
        self.record_failed = False
        self._looking: set[str] = set()
        self._tasks: set[asyncio.Task] = set()
        self._told_at: dict[str, float] = {}
        self._was_ok = False
        self.stats = {"prices": 0, "exits": 0, "refusals": 0, "looks": 0}

    # ---- start and stop ----------------------------------------------------------------------
    async def load(self) -> None:
        """Read the records back (R4, R5, R6): the open ones wait for the books before a price is
        judged; a claim the last run left without an answer may have gone."""
        dropped = []
        for record in await self.store.call(self.store.load, self.clock() - ENDED_SHOWN_MS):
            if not record.open:
                self.ended.append(record)
                continue
            w = Watched(record)
            if not flag.covers(self.stage, record.book):
                self.open[record.key] = w
                dropped.append(w)
                continue
            if record.claim is not None and record.claim.state == ASKED:
                record.claim.state = MAYBE
                self._say(w, "The server restarted while an exit was on its way.")
            elif record.claim is None and record.state == c.EXITING:
                record.state = c.WATCHING  # written half way: nothing is out
            self.open[record.key] = w
        self._let_go_of(dropped)
        self._index()

    def _let_go_of(self, dropped: list[Watched]) -> None:
        """M4: the setting no longer covers these. They end, told once in one message: levels set
        on another day never come back by themselves when the setting does."""
        for w in dropped:
            self._end(w, c.OFF, quiet=True)
        if dropped:
            first, *rest = dropped
            self.tell(self._told(first).ended(c.OFF, others=self._names(rest)))

    async def finish(self, grace_s: float = 5.0) -> None:
        """Let exits on their way be answered, then write what a trail moved. A request cut off
        here leaves its claim in the file, and the next start treats it as "may have gone"."""
        pending = [w.task for w in self.open.values() if w.task is not None and not w.task.done()]
        if pending:
            await asyncio.wait(pending, timeout=grace_s)
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        for w in self.open.values():
            if w.dirty:
                self._save(w)

    def _spawn(self, coro: Any, name: str) -> asyncio.Task:
        task = asyncio.create_task(coro, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._ended_task)
        return task

    def _ended_task(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("a part of the server watch failed", exc_info=task.exception())

    def _index(self) -> None:
        self.by_key = defaultdict(list)
        for w in self.open.values():
            self.by_key[w.record.instrument_key].append(w)
        self.keys_changed.set()

    def keys(self) -> frozenset[str]:
        """The instrument keys to follow: every open position the stage covers."""
        return frozenset(
            w.record.instrument_key
            for w in self.open.values()
            if flag.covers(self.stage, w.record.book)
        )

    # ---- what the file is told ---------------------------------------------------------------
    def _save(self, w: Watched) -> asyncio.Future:
        """Hand the record to the store's thread, as it stands now; in the order handed over."""
        w.dirty, w.saved_at = False, self.mono()
        future = self.store.submit(self.store.save, w.record.copy())
        future.add_done_callback(self._saved)
        return future

    def _save_soon(self, w: Watched) -> None:
        """A trail's new stop goes to the file at once, one write at a time: a stop that moved
        up is never the looser one again after a crash. While one write is on its way the next
        waits for it and then carries the record as it stands."""
        if w.saving:
            return
        w.saving = True
        self._save(w).add_done_callback(lambda _done: self._save_next(w))

    def _save_next(self, w: Watched) -> None:
        w.saving = False
        if w.dirty and w.record.open:
            self._save_soon(w)

    def _saved(self, future: asyncio.Future) -> None:
        if future.cancelled():
            return
        failed = future.exception()
        if failed is None:
            self.record_failed = False
            return
        if not self.record_failed:
            log.critical("the server watch could not write its record (%s)",
                         getattr(failed, "cause", "") or failed)  # fmt: skip
        self.record_failed = True

    def _say(self, w: Watched, text: str) -> None:
        """One line of the position's history."""
        at = self.clock()
        w.record.happened = [*w.record.happened, {"at_ms": at, "text": text}][-40:]
        if w.record.id:
            self.store.submit(self.store.say, w.record.id, at, text).add_done_callback(self._saved)

    def _told(self, w: Watched) -> words.Told:
        return words.Told(w.record, datetime.fromtimestamp(self.clock() / 1000, IST).date())

    # ---- prices ------------------------------------------------------------------------------
    def on_price(self, key: str, price: Any, at_ms: Any) -> None:
        """One tick of a followed key: its last price and the moment it traded."""
        watched = self.by_key.get(key)
        found = rules.number(price)
        if not watched or found is None or found <= 0:
            return
        self.stats["prices"] += 1
        now, ms = self.mono(), c.whole(at_ms)
        self.last_price = now
        self._feed_back()  # a feed just lost sets aside what was heard before this price
        for w in list(watched):
            # The feed says the price that stands again and again (its snapshot, a new claim).
            # The same trade heard twice is no news: it never makes a price judged that was set
            # aside (a feed outage, a change of the levels made on another price).
            repeat = (found, ms) == (w.price, w.price_ms)
            w.price, w.price_ms = found, ms
            if not repeat:
                w.price_at, w.unfed = now, False
            self._safely(w, self._judge)

    def _feed_back(self) -> bool:
        """Whether the feed is well again just now. The moment it is lost, every price heard
        before is set aside (W1, W2): the market moved while nobody could see it, and a level
        changed meanwhile was never checked against that price. A price that comes during the
        fault is a newer trade; it is judged when the feed is well again."""
        ok = self._feed_ok()
        if not ok and self._was_ok:
            for w in self.open.values():
                w.price_at = None
        back = ok and not self._was_ok
        self._was_ok = ok
        return back

    def _safely(self, w: Watched, step: Callable[..., None], *args: Any) -> bool:
        """One step for one position. A failure nobody planned for stops neither the others nor the
        job that called it, and the position is then said not to be watched."""
        try:
            step(w, *args)
            return True
        except Exception:
            if w.fault_at is None or self.mono() - w.fault_at > FAULT_LASTS_S / 2:
                log.exception("a step of watch %d failed", w.record.id)
                w.fault_at = self.mono()
            return False

    def _judge(self, w: Watched) -> None:
        """Judge the position on its last price, and take the claim when a level is reached."""
        r, now = w.record, self.clock()
        if r.state != c.WATCHING or r.claim is not None or w.price is None:
            return
        if w.price_at is None:
            return  # W1: heard before the feed was lost, or before the levels were changed
        if not flag.covers(self.stage, r.book) or not self._feed_ok():
            return
        if self._maybe_flat(w):
            return
        s = w.session
        # T1, T2: only inside the instrument's own hours, only on a price traded in them (the
        # feed repeats yesterday's last price until the first trade), and only once the books were
        # read this session (R4).
        if s is None or not s.on(now) or w.compared != s.day or not s.traded(w.price_ms):
            return
        judged = rules.judge(r.levels(), w.price)
        if not judged.judged:
            return
        if judged.moved or judged.trailing != r.trailing:
            started = judged.trailing and not r.trailing
            r.stop_now, r.best, r.trailing = judged.stop_now, judged.best, judged.trailing
            w.dirty = True
            self._save_soon(w)
            if started:
                self._say(w, f"The trail started: the stop is now {words.rupees(r.stop_now)}.")
        if judged.leg is None or judged.level is None:
            # The price is back: the next touch is tried at once.
            w.tries, w.try_at, w.held_back_at = 0, 0.0, None
            return
        if self.mono() < w.try_at:
            return
        self._fire(w, judged.leg, judged.level, w.price)

    @staticmethod
    def _maybe_flat(w: Watched) -> bool:
        """The last read showed nothing held, and the next one, seconds away, settles it. When that
        one fails, prices are judged again: the exit reads the books itself and closes only what
        is held."""
        return w.flat_at is not None and w.look_fails == 0

    def _fire(self, w: Watched, leg: str, level: float, price: float) -> None:
        """Take the one claim and start the exit. No await between the decision and the claim."""
        r = w.record
        r.claim = Claim(
            leg, level, price, r.quantity, self.clock(), secrets.token_hex(8), held=r.quantity
        )
        r.state, r.note = c.EXITING, None
        r.version += 1
        w.epoch += 1
        w.asked_at = self.mono()
        self.stats["exits"] += 1
        w.task = self._spawn(self._exit(w, r.claim), f"exit {r.id}")

    async def _exit(self, w: Watched, claim: Claim) -> None:
        """Write the claim, ask OpenAlgo once, act on its answer."""
        if not await self._written(w):
            self._safely(w, self._tell_not_recorded)
        try:
            answer = await self.gateway.exit(w.record, claim)
        except Exception:
            log.exception("an exit request failed in a way nobody planned for; it may have gone")
            answer = {"outcome": c.UNCONFIRMED}
        if w.record.claim is not claim:
            return
        self._heard(answer)
        if not self._safely(w, self._answered, claim, answer) and w.record.claim is claim:
            claim.state = MAYBE  # never left waiting for an answer that came: the books settle it
            self._look_soon(w, 1.0)

    async def _written(self, w: Watched) -> bool:
        """Whether the claim reached the file in time. Whatever kept it from it, the exit goes (R7,
        R9): a stop not sent does more harm than a line not written, the claim in memory holds the
        position, and OpenAlgo sizes the exit from fresh books."""
        try:
            await asyncio.wait_for(asyncio.shield(self._save(w)), CLAIM_WRITE_S)
        except (StoreError, TimeoutError):
            return False
        except Exception:
            log.exception("a claim could not be written, in a way nobody planned for")
            return False
        return True

    def _tell_not_recorded(self, w: Watched) -> None:
        self.tell(self._told(w).not_recorded())

    def _answered(self, w: Watched, claim: Claim, answer: Mapping[str, Any]) -> None:
        r, out = w.record, str(answer.get("outcome") or c.UNCONFIRMED)
        said = str(answer.get("message") or "")
        w.epoch += 1
        if out != c.BUSY:
            w.held_back_at = None
        gone = str(answer.get("cancelled") or "")
        if gone:
            # L15: his own order was cancelled for this exit. Whatever became of the exit, it
            # is no longer at Upstox, and he is told so in its own message.
            self._say(w, f"{gone} was cancelled before the server's exit.")
            self.tell(self._told(w).own_cancelled(gone, sent=out in (c.SENT, c.UNCONFIRMED),
                                                  closed=out == c.FLAT))  # fmt: skip
        log.info("exit %s for watch %d (%s): %s", claim.token, r.id, claim.leg, out)
        if out in (c.SENT, c.UNCONFIRMED):
            claim.state = SENT if out == c.SENT else MAYBE
            claim.quantity = c.whole(answer.get("quantity")) or claim.quantity
            # What the books held just before it went: more than the record knew when more was
            # bought a moment ago, and the rest then goes as the next part (L14).
            claim.held = c.whole(answer.get("held")) or claim.held
            claim.orders = c.order_ids(answer.get("order_ids"))
            w.looks, w.look_at = 0, self.mono() + AFTER_EXIT_S[0]
            told = self._told(w)
            if out == c.SENT:
                self._say(w, f"{words.level_name(claim.leg).capitalize()} reached at "
                             f"{words.rupees(claim.price)}: exit sent.")  # fmt: skip
                if self._once(w, "sent", SENT_AGAIN_S):
                    self.tell(told.exit_sent(claim, gapped=self._gapped(w, claim),
                                             resting=str(answer.get("resting") or ""),
                                             gtts_unread=answer.get("gtts_unread") is True))  # fmt: skip
            else:
                self._say(w, "The exit is not confirmed. Check Orders.")
                self.tell(told.unconfirmed(claim.leg, claim.level, claim.price))
            self._save(w)
            return
        self._let_go(w)
        if out in (c.REVERSED, c.ELSEWHERE):
            self._end(w, out, held=answer.get("held"), product=answer.get("product"))
            return
        if out == c.FLAT:
            # One read that shows nothing held; a second, a moment later, settles it (P4).
            w.flat_at = self.mono()
            self._look_soon(w, FLAT_AGAIN_S)
            self._save(w)
            return
        self.stats["refusals"] += 1
        if out in (c.BUSY, c.OWN_ORDER):
            w.try_at = self.mono() + WAIT_FOR_OTHER_S
            self._look_soon(w, 1.0)
            r.note = said or None
            if out == c.BUSY:
                self._held_back(w, claim)
            elif self._once(w, out, SAME_AGAIN_S):
                self._say(w, "Your own order is closing the position; the server waits for it.")
                self.tell(self._told(w).own_order(claim.leg, claim.level, claim.price, said))
            self._save(w)
            return
        self._try_later(w, claim, out, said, str(answer.get("resting") or ""))
        self._save(w)

    def _held_back(self, w: Watched, claim: Claim) -> None:
        """L5: another exit of the position comes first. It ends in seconds as a rule, and its own
        screen tells it. One that lasts is told here: the owner's level is reached, and nothing of
        the server's has gone."""
        now = self.mono()
        if w.held_back_at is None:
            w.held_back_at = now
        lasted = now - w.held_back_at
        if lasted >= WORKING_AFTER_S and self._once(w, "held_back", remind_after(lasted) - 1):
            self.tell(self._told(w).held_back(claim.leg, claim.level, claim.price))

    def _try_later(self, w: Watched, claim: Claim, out: str, said: str, resting: str = "") -> None:
        """Nothing was closed: no new try before the ladder's next step, and the owner is told."""
        w.try_at = self.mono() + RETRY_S[min(w.tries, len(RETRY_S) - 1)]
        w.tries += 1
        self._tell_refused(w, claim, out, said, resting)

    def _once(self, w: Watched, what: str, gap_s: float) -> bool:
        """Whether ``what`` may be told about this position now (not told within ``gap_s``)."""
        now = self.mono()
        if now - w.told.get(what, -gap_s - 1.0) <= gap_s:
            return False
        w.told[what] = now
        return True

    @staticmethod
    def _gapped(w: Watched, claim: Claim) -> bool:
        """The price had jumped past the level, not just reached it (L4): by more than 1% of it
        and by more than two steps."""
        past = abs(claim.price - claim.level)
        return past > max(claim.level * 0.01, 2 * w.record.tick)

    def _let_go(self, w: Watched) -> None:
        """Nothing was sent, or the exit ended: the position may be judged again."""
        w.record.claim, w.record.state = None, c.WATCHING
        w.record.version += 1
        w.epoch += 1

    def _tell_refused(self, w: Watched, claim: Claim, out: str, said: str, resting: str) -> None:
        """L8, W4, W5: the first refusal is told at once, then by the ladder while it lasts.
        ``resting`` names the owner's own order that may be why (L6)."""
        r, now, told = w.record, self.mono(), self._told(w)
        at = (claim.leg, claim.level, claim.price)
        if out in (c.LOGIN, c.UNREACHABLE, c.OFF):
            code = {c.LOGIN: "login", c.UNREACHABLE: "openalgo", c.OFF: "off"}[out]
            note = why = words.status(code, r.book)[0]
            text = told.cannot_send(*at, code)
        elif out == c.OWN_RESTS:
            # L16: said on the sheet and on Telegram at once, with what to do; tried again (B5).
            note = why = words.own_rests(said, r.book)
            text = told.own_rests(*at, why)
        elif out == UNFILLED:
            note = why = words.not_filled(r.book, r.quantity, confirmed=claim.state == SENT)
            text = told.not_closed(*at, why)
        else:
            why = words.why_refused(said, resting)
            note = f"The exit was refused at {words.clock(self.clock())}: {why}"
            text = told.refused(*at, why)
        r.note = note
        if w.refused_at is None or w.refused_told is None or now - w.refused_told > 1800.0:
            w.refused_at = w.refused_told = now  # the first, or a new run long after the last
            w.told.pop("sent", None)  # when one goes after this, that is told
            self._say(w, note)
            self.tell(text)
        elif now - w.refused_told >= remind_after(w.refused_told - w.refused_at):
            w.refused_told = now
            self.tell(told.still_refused(claim.leg, int((now - w.refused_at) // 60), why))

    # ---- ending ------------------------------------------------------------------------------
    def _end(self, w: Watched, code: str, *, quiet: bool = False, **facts: Any) -> asyncio.Future:
        """End a watch; the answer is the write of it to the file, for a caller that must know
        it was written."""
        r = w.record
        r.state, r.claim, r.note = c.ENDED, None, None
        r.end_code, r.end_text = code, words.ended(r, code, **facts)
        r.ended_ms = self.clock()
        r.version += 1
        self.open.pop(r.key, None)
        self.ended = self._lately([*self.ended, r])
        saved = self._save(w)
        self._index()
        log.info("watch %d ended (%s)", r.id, code)
        if not quiet:
            self.tell(self._told(w).ended(code, **facts))
        return saved

    # ---- the books ---------------------------------------------------------------------------
    def on_order(self, book: str, exchange: str | None, symbol: str | None) -> None:
        """An order of this instrument changed: read the books once, a moment later."""
        name = (book, str(exchange or "").upper(), str(symbol or "").upper())
        for w in self.open.values():
            if w.record.key[:3] == name:
                self._look_soon(w, EVENT_SETTLE_S)

    def on_orders_back(self) -> None:
        """W6: the order stream is back, and what changed meanwhile was not heard."""
        for w in self.open.values():
            self._look_soon(w, 0.0)

    def wants_orders(self) -> bool:
        """Whether the order stream is worth holding: a position is watched and its hours are on,
        or near (the proxy keeps an Upstox connection open for whoever is signed in to it)."""
        now_ms = self.clock()
        return any(
            flag.covers(self.stage, w.record.book) and self._near_hours(w, now_ms)
            for w in self.open.values()
        )

    def _look_soon(self, w: Watched, wait: float) -> None:
        due = self.mono() + wait
        if w.look_at is None or due < w.look_at:
            w.look_at = due

    def _look_due(self) -> None:
        """Read the books of every position due, one request a book."""
        now = self.mono()
        for book in c.BOOKS:
            due = [
                w for w in self.open.values()
                if w.record.book == book and w.look_at is not None and w.look_at <= now
            ]  # fmt: skip
            if due and book not in self._looking and flag.covers(self.stage, book):
                self._looking.add(book)
                for w in due:
                    w.look_at = None
                self._spawn(self._look(book, due), f"books {book}")

    async def _look(self, book: str, due: list[Watched]) -> None:
        epochs = [w.epoch for w in due]
        self.stats["looks"] += 1
        try:
            answer = await self.gateway.look(book, [w.record for w in due])
        except Exception:
            log.exception("a read of the books failed in a way nobody planned for")
            answer = {"outcome": c.UNREACHABLE}  # read again: a claim may wait for it
        finally:
            self._looking.discard(book)
        self._heard(answer)
        found = answer.get("positions") if answer.get("outcome") == "ok" else None
        for i, w in enumerate(due):
            if not w.record.open:
                continue
            facts = found[i] if isinstance(found, list) and i < len(found) else None
            if not isinstance(facts, Mapping):
                self._look_failed(w)
            elif w.epoch != epochs[i]:
                self._look_soon(w, 1.0)  # read before an exit went or was answered: read again
            elif not self._safely(w, self._looked, facts):
                self._look_failed(w)

    def _look_failed(self, w: Watched) -> None:
        self._look_soon(w, LOOK_AGAIN_S[min(w.look_fails, len(LOOK_AGAIN_S) - 1)])
        w.look_fails += 1

    def _looked(self, w: Watched, facts: Mapping[str, Any]) -> None:
        """What OpenAlgo's books say of one position, corrected by the day's fills."""
        r, now = w.record, self.clock()
        session = Session.of(facts.get("session"))
        if session is not None:
            w.session = session
        if session is not None and session.stopped:
            self._end(w, c.EXPIRED)
            return
        held = facts.get("held")
        if held is None or session is None:
            self._look_failed(w)  # not worked out: never "nothing held"
            return
        w.look_fails = 0
        started = session.start_ms is not None and now >= session.start_ms
        if not started:
            return  # before the open the books may still be yesterday's: they are read at the open
        w.compared = session.day
        signed = int(held)
        same = signed > 0 if r.side == c.LONG else signed < 0
        if signed and not same:
            self._end(w, c.REVERSED, held=signed)
            return
        if not signed:
            self._nothing_held(w, facts)
            return
        w.flat_at = None
        average = rules.number(facts.get("average"))
        if average and average != r.average_now:
            r.average_now, w.dirty = average, True
        if abs(signed) != r.quantity:
            grew = abs(signed) > r.quantity
            r.quantity, w.dirty = abs(signed), True
            if r.claim is None:  # P1, P2, P3; an exit filling is told by its own words
                self._say(w, words.covers_now(r.quantity) + (
                    " Your levels stay where they are." if grew else ""))  # fmt: skip
        self._price_compared(w, rules.number(facts.get("price")), now)
        if r.claim is not None:
            self._exit_looked(w, r.claim, session.on(now), busy=facts.get("busy"),
                              filled=c.whole(facts.get("exit_filled")))  # fmt: skip
            if not r.open:
                return
        if w.dirty:
            self._save(w)
        self._judge(w)

    def _price_compared(self, w: Watched, at_upstox: float | None, now_ms: int) -> None:
        """Upstox's own last price of the contract, read with the books, beside the feed's. When
        the feed's is minutes old and Upstox's is another, the feed is not sending this contract
        although it is connected: the server says it is not watching, and puts its claim again
        (which also asks the feed for the price that stands). The sandbox's rows hold no price of
        their own that is known to be current, so only Upstox's are compared."""
        r = w.record
        if r.book != c.LIVE or at_upstox is None or w.price is None or w.price_ms is None:
            return
        if abs(at_upstox - w.price) < r.tick / 2:
            w.unfed = False
        elif now_ms - w.price_ms > PRICE_OLD_MS and not w.unfed:
            w.unfed = True
            log.warning("watch %d: the feed's last price is %d s old and Upstox shows another",
                        r.id, (now_ms - w.price_ms) // 1000)  # fmt: skip
            self.keys_changed.set()

    def _nothing_held(self, w: Watched, facts: Mapping[str, Any]) -> None:
        r = w.record
        if r.claim is not None:
            if r.claim.state == ASKED:
                self._look_soon(w, 1.0)  # its answer comes first: it says what was sent
                return
            leg, orders = r.claim.leg, str(facts.get("working") or "")
            sent, told = r.claim.state == SENT, self._told(w)
            self._say(w, "Closed: nothing is held.")
            self._end(w, c.DONE, quiet=True)
            self.tell(told.done(leg) if sent else told.settled())
            if orders and r.book == c.SANDBOX:  # Live: sudarshan-alerts tells an order left behind
                self.tell(told.left_behind(orders))
            return
        elsewhere = facts.get("elsewhere")
        if isinstance(elsewhere, Mapping) and elsewhere:
            self._end(w, c.ELSEWHERE, product=" and ".join(sorted(map(str, elsewhere))))
            return
        if w.flat_at is None or self.mono() - w.flat_at < FLAT_AGAIN_S - 1.0:
            # One read that shows nothing may be a book that has not answered whole: read again.
            w.flat_at = self.mono() if w.flat_at is None else w.flat_at
            self._look_soon(w, FLAT_AGAIN_S)
            return
        self._end(w, c.CLOSED)

    def _exit_looked(
        self, w: Watched, claim: Claim, trading: bool, busy: Any, filled: int | None = None
    ) -> None:
        """The position is still held after an exit: is that exit still working (``busy``), or did
        it end without closing it all (L9, L10, L11, L14)? ``trading``: its market is open.
        ``filled``: what the exit's own orders filled, when the books name them; without it, what
        is held now is compared with what was held."""
        r = w.record
        if claim.state == ASKED:
            self._look_soon(w, 1.0)
            return
        age_ms = self.clock() - claim.at_ms
        if busy or (claim.state == MAYBE and age_ms < MAYBE_AT_LEAST_MS):
            w.looks += 1
            self._look_soon(w, AFTER_EXIT_S[min(w.looks, len(AFTER_EXIT_S) - 1)])
            age = age_ms / 1000
            if busy and claim.state == SENT and age >= WORKING_AFTER_S:
                if self._once(w, "working", remind_after(age) - 1):
                    self.tell(self._told(w).still_working(r.quantity, int(age // 60)))
            return
        if filled is not None and filled >= claim.held > 0:
            # P7: the exit's own orders closed all that was held. What is held now was bought
            # after it: another position, which nobody asked the server to sell.
            leg, told = claim.leg, self._told(w)
            self._say(w, "Closed by the server's exit. What is held now was bought after it.")
            self._end(w, c.DONE, quiet=True, bought_after=r.quantity)
            self.tell(told.done_and_bought_again(leg, r.quantity))
            return
        closed = claim.held - r.quantity if filled is None else filled
        self._let_go(w)
        if closed >= claim.quantity > 0 and trading:
            # L14: that order filled whole and was one part of a larger exit: the rest goes now,
            # whatever the price did meanwhile. It is one exit, decided once. After a restart no
            # price has come yet, and the one that reached the level stands.
            w.tries, w.refused_at = 0, None
            self._fire(w, claim.leg, claim.level, claim.price if w.price is None else w.price)
            return
        if closed > 0:
            w.tries, w.refused_at = 0, None
            w.try_at = self.mono() + 1.0
            self._say(w, f"The exit filled in part: {r.quantity} are still open and watched.")
            self.tell(self._told(w).part_filled(r.quantity, trading=trading))
        else:
            self._try_later(w, claim, UNFILLED, "")
        self._save(w)

    # ---- OpenAlgo ----------------------------------------------------------------------------
    def _heard(self, answer: Mapping[str, Any]) -> None:
        """What every answer of OpenAlgo's says beside its own matter: that it answers, whether it
        is logged in to Upstox, and the stage it is at (M4)."""
        if answer.get("outcome") == c.UNREACHABLE:
            self.openalgo_misses += 1
            return
        if answer.get("outcome") == c.UNCONFIRMED:
            return  # it took the request and did not answer: nothing is known
        self.openalgo_misses = 0
        if isinstance(answer.get("logged_in"), bool):
            self.logged_in = answer["logged_in"]
        stage = answer.get("stage")
        if stage in flag.STAGES and stage != self.stage:
            log.warning("the server watch's stage is now %s (was %s)", stage, self.stage)
            self.stage = stage
            self.keys_changed.set()

    async def _ready(self) -> None:
        self._heard(await self.gateway.ready())

    # ---- the feed ----------------------------------------------------------------------------
    def on_feed(self, live: bool, age_s: float | None) -> None:
        """One health frame of the feed: its connection, and how long ago Upstox last sent it
        anything at all."""
        self.feed_heard, self.feed_live, self.prices_age = self.mono(), live, age_s

    def on_claims(self, keys: Iterable[str], refused: bool = False) -> None:
        """The feed took these keys, or refused them (W7)."""
        self.claimed, self.claim_refused = frozenset(keys), refused

    def _feed_code(self) -> str | None:
        """Why no price can be judged now, or None."""
        if self.claim_refused:
            return "claim"
        now = self.mono()
        if self.feed_heard is None or now - self.feed_heard > FEED_QUIET_S or not self.feed_live:
            return "feed_down"
        if self.prices_age is not None and (
            self.prices_age + (now - self.feed_heard) > PRICES_QUIET_S
        ):
            return "feed_silent"
        return None

    def _feed_ok(self) -> bool:
        return self._feed_code() is None

    # ---- the clock ---------------------------------------------------------------------------
    def beat(self) -> None:
        """Once every half second: what is due although no price came."""
        now_ms, now = self.clock(), self.mono()
        for w in list(self.open.values()):
            self._safely(w, self._by_the_clock, now_ms, now)
        self._look_due()
        if self._feed_back():
            for w in list(self.open.values()):  # W1, W2: a price that came while it was lost
                self._safely(w, self._judge)
        in_hours = any(self._near_hours(w, now_ms) for w in self.open.values())
        if in_hours and now >= self.ready_at:
            self.ready_at = now + READY_EVERY_S
            self._spawn(self._ready(), "openalgo")
        self._tell_cannot(now_ms, now)

    @staticmethod
    def _near_hours(w: Watched, now_ms: int) -> bool:
        """Inside its hours, or within ten minutes of its next open."""
        s = w.session
        if s is None:
            return False
        if s.next_start_ms is not None and now_ms >= s.next_start_ms - BEFORE_OPEN_MS:
            return True
        return (
            s.start_ms is not None
            and s.end_ms is not None
            and s.start_ms - BEFORE_OPEN_MS <= now_ms < s.end_ms
        )

    def _by_the_clock(self, w: Watched, now_ms: int, now: float) -> None:
        r, s = w.record, w.session
        if w.dirty and now - w.saved_at >= SAVE_EVERY_S:
            self._save(w)
        claim = r.claim
        if claim is not None and claim.state == ASKED and now - w.asked_at >= NO_ANSWER_S:
            if self._once(w, "no_answer", SAME_AGAIN_S):
                self._say(w, "The exit was asked for, and no answer has come yet. Check Orders.")
                self.tell(self._told(w).no_answer_yet(claim.leg, claim.level, claim.price))
        if s is None:
            return  # the first look brings it
        if s.on(now_ms):
            if w.compared != s.day and w.look_at is None and r.book not in self._looking:
                self._look_soon(w, 0.0)  # the open: the books before the first price is judged
            if r.state == c.WATCHING and w.try_at and now >= w.try_at:
                self._judge(w)  # a contract that rarely trades sends no new price to try again on
            if (
                r.book == c.LIVE
                and r.claim is None
                and w.price_ms is not None
                and now_ms - w.price_ms > PRICE_OLD_MS
                and now - w.price_checked >= PRICE_CHECK_S
                and self._feed_ok()
            ):
                w.price_checked = now  # W9: quiet, or not sent by the feed? Upstox's price says
                self._look_soon(w, 0.0)
            self._unheard(w, now)
        elif s.end_ms is not None and now_ms >= s.end_ms and r.claim is None:
            if s.last:
                self._end(w, c.EXPIRED)
                return
            if r.product == "CNC" and w.compared == s.day:
                self._end(w, c.DELIVERED)
                return
        if (
            s.next_start_ms is not None
            and now_ms >= s.next_start_ms - BEFORE_OPEN_MS
            and w.look_at is None
            and r.book not in self._looking
        ):
            self._look_soon(w, 0.0)  # the next day's hours, and whether the login is there

    def _unheard(self, w: Watched, now: float) -> None:
        """W9: a contract the feed never sent since it follows it, though it is connected. Nothing
        older is judged in its place (E71), so without this it stood at "waiting for the first
        price" for as long as that lasted, and nobody was told."""
        if w.price is not None or not self._feed_ok():
            w.unheard_at = None
        elif w.unheard_at is None:
            w.unheard_at = now
        elif now - w.unheard_at >= UNHEARD_S and not w.unfed:
            w.unfed = True
            log.warning("watch %d: the feed has sent no price of it for %d s", w.record.id,
                        int(now - w.unheard_at))  # fmt: skip
            self.keys_changed.set()

    # ---- saying it is not watching -----------------------------------------------------------
    def code(self, w: Watched, now_ms: int | None = None) -> str:
        """The one word for how this position is doing now (``words.status``)."""
        now_ms = self.clock() if now_ms is None else now_ms
        r, s = w.record, w.session
        if not flag.covers(self.stage, r.book):
            return "off"
        if r.claim is not None:
            return "unconfirmed" if r.claim.state == MAYBE else "exiting"
        if w.fault_at is not None and self.mono() - w.fault_at < FAULT_LASTS_S:
            return "fault"
        if s is not None and not s.on(now_ms) and not self._near_hours(w, now_ms):
            return "closed"
        if self.openalgo_misses >= 2:
            return "openalgo"
        if not self.logged_in:  # a sandbox exit needs it too: it fills at Upstox's quote
            return "login"
        if (
            s is None
            or (s.next_start_ms is not None and now_ms >= s.next_start_ms)
            or (s.on(now_ms) and w.compared != s.day)
        ):
            return "books" if w.look_fails >= 2 else "checking"
        if not s.on(now_ms):
            return "closed"
        if self._maybe_flat(w):
            return "checking"
        feed = self._feed_code()
        if feed is not None:
            return feed
        if w.unfed:
            return "no_price"
        if not s.traded(w.price_ms):
            return "first_price"
        return "watching" if w.price_at is not None else "next_price"

    def _faults(self, now_ms: int, now: float) -> tuple[dict[str, list[Watched]], list[Watched]]:
        """How each position is doing now: those whose fault is due to be told, by cause, and
        those that are well again after one that was."""
        due: dict[str, list[Watched]] = defaultdict(list)
        back: list[Watched] = []
        for w in self.open.values():
            code = self.code(w, now_ms)
            if code in CANNOT:
                if w.cannot != code:
                    w.cannot, w.cannot_at, w.cannot_ms = code, now, now_ms
                    w.cannot_from = w.cannot_from or now
                    w.cannot_told = False
                if not w.cannot_told and now - w.cannot_at >= TELL_AFTER_S:
                    due[code].append(w)
            elif w.cannot is not None and code not in ("checking", "exiting", "unconfirmed"):
                if w.cannot_ever and code != "closed":
                    back.append(w)
                w.cannot, w.cannot_told, w.cannot_ever = None, False, False
        return due, back

    def _tell_cannot(self, now_ms: int, now: float) -> None:
        """W1 to W8, M4: a fault that lasts is told once, one message a cause; and its end."""
        due, back = self._faults(now_ms, now)
        for code, group in due.items():
            if now - self._told_at.get(code, -TELL_GAP_S - 1.0) <= TELL_GAP_S:
                continue
            self._told_at[code] = now
            for w in group:
                w.cannot_told = w.cannot_ever = True
                self._say(w, words.status(code, w.record.book)[0])
            self.tell(self._told(group[0]).cannot_watch(
                code, self._names(group[1:]), since=words.clock(group[0].cannot_ms)
            ))  # fmt: skip
        if back:
            minutes = int((now - min(w.cannot_from or now for w in back)) // 60)
            self.tell(self._told(back[0]).watching_again(minutes, self._names(back[1:])))
            for w in back:
                self._say(w, "The server is watching again.")
        for w in self.open.values():
            if w.cannot is None:
                w.cannot_from = None

    def _names(self, group: list[Watched]) -> list[str]:
        return [f"{self._told(w).name} ({w.record.product})" for w in group]

    # ---- what the phone asks -----------------------------------------------------------------
    def shown(self, w: Watched) -> dict[str, Any]:
        now_ms = self.clock()
        code = self.code(w, now_ms)
        opens = None
        if code == "closed" and w.session is not None:
            s = w.session
            at = s.start_ms if s.start_ms is not None and now_ms < s.start_ms else s.next_start_ms
            opens = f"{words.clock(at)} on {words.day(at)}" if at else None
        since = words.clock(w.cannot_ms) if w.cannot == code else None
        last = (w.price, w.price_ms) if w.price is not None and w.price_ms else None
        text, do = words.status(code, w.record.book, since=since, opens=opens, last=last)
        return {
            **w.record.shown(),
            "status": {"code": code, "ok": code == "watching", "text": text, "do": do},
            "last_price": w.price,
            "last_price_ms": w.price_ms,
        }

    def _lately(self, ended: list[Record]) -> list[Record]:
        """Of the records that ended, those still shown: a day's, and at most ENDED_SHOWN."""
        edge = self.clock() - ENDED_SHOWN_MS
        return [r for r in ended if (r.ended_ms or 0) >= edge][-ENDED_SHOWN:]

    def state(self) -> dict[str, Any]:
        self.ended = self._lately(self.ended)
        return {
            "stage": self.stage,
            "watches": [self.shown(w) for w in self.open.values()],
            "ended": [r.shown() for r in reversed(self.ended)],
            "max": c.MAX_OPEN,
        }

    def _asked(self, record: Record, asked: Mapping[str, Any], price: float | None) -> Record:
        """``record`` with the levels the owner typed, checked against the price (S3, S9)."""
        try:
            levels = replace(
                record,
                stop=rules.price_from(asked.get("stop"), record.tick, "stop"),
                target=rules.price_from(asked.get("target"), record.tick, "target"),
                trail=rules.trail_from(asked.get("trail"), record.average, record.tick),
                stop_now=None,
                trailing=False,
            )
            rules.check(levels.levels(), price)
        except rules.Unusable as exc:
            raise Refused("refused", words.PROBLEMS[exc.code], exc.field) from None
        judged = rules.judge(levels.levels(), price)
        levels.stop_now, levels.best = judged.stop_now, judged.best
        levels.trailing = judged.trailing
        return levels

    async def set(self, facts: Mapping[str, Any], asked: Mapping[str, Any]) -> dict[str, Any]:
        """Put a position under watch. ``facts`` are OpenAlgo's own, read just now."""
        session = Session.of(facts.get("session"))
        held = c.whole(facts.get("held"))
        if session is None or not held:
            raise _refuse("refused", "hours" if held else "no_position")
        if session.stopped:
            raise _refuse("refused", "stopped")
        key = c.position_key(*(facts[k] for k in ("book", "exchange", "symbol", "product")))
        if not flag.covers(self.stage, key[0]):
            raise _refuse("refused", "live_off" if key[0] == c.LIVE else "off")
        if key in self.open:
            raise _refuse("conflict", "already")
        if len(self.open) >= c.MAX_OPEN:
            raise _refuse("refused", "full")
        now = self.clock()
        fresh = Record(
            *key, side=c.LONG if held > 0 else c.SHORT, instrument_key=str(facts["key"]),
            lot=int(facts["lot"]), tick=float(facts["tick"]), quantity=abs(held),
            average=float(facts["average"]), average_now=float(facts["average"]),
            set_ms=now, changed_ms=now,
        )  # fmt: skip
        record = self._asked(fresh, asked, rules.number(facts.get("price")))
        try:
            record.id = await self.store.call(self.store.insert, record.copy())
        except AlreadyWatched:
            raise _refuse("conflict", "already") from None
        except StoreError as exc:
            log.error("a watch could not be saved (%s)", exc.cause)
            raise Refused("unavailable", str(exc)) from exc
        w = Watched(record, session=session, look_at=None)
        if session.on(now):
            w.compared = session.day  # the books were read for this very request
        self.open[record.key] = w
        self._say(w, "The server started to watch this position.")
        self._index()
        return self.shown(w)

    def _found(self, ident: Any, version: Any) -> Watched:
        w = next((w for w in self.open.values() if w.record.id == c.whole(ident)), None)
        if w is None:
            raise _refuse("not_found", "gone")
        if c.whole(version) != w.record.version:
            raise _refuse("conflict", "exit_out" if w.record.claim is not None else "old_copy")
        return w

    async def change(self, ident: Any, version: Any, facts: Mapping[str, Any],
                     asked: Mapping[str, Any]) -> dict[str, Any]:  # fmt: skip
        """New levels for a watched position; refused on an old copy (S7) or while an exit is
        out (R1). A percent is counted from the average as it is now."""
        w = self._found(ident, version)
        r = w.record
        named = tuple(facts.get(k) for k in ("book", "exchange", "symbol", "product"))
        if None in named or c.position_key(*named) != r.key:
            # The books were read for another position than the one this watch is on: its price
            # and average must never check this one's levels.
            raise _refuse("conflict", "old_copy")
        if r.claim is not None:
            raise _refuse("conflict", "exit_out")
        average = rules.number(facts.get("average")) or r.average_now or r.average
        judged_on_it = w.price_at is not None and self._feed_ok() and self.code(w) == "watching"
        fresh_price = w.price if judged_on_it else None
        price = fresh_price or rules.number(facts.get("price"))
        changed = self._asked(replace(r, average=average), asked, price)
        changed.version, changed.changed_ms, changed.note = r.version + 1, self.clock(), None
        w.record = changed
        w.tries, w.try_at = 0, 0.0
        if fresh_price is None:
            # The new levels were checked against the books' price, not the feed's last one,
            # which may be from before an outage: that one is never judged against them.
            w.price_at = None
        self._say(w, "You changed the levels.")
        try:
            await self._save(w)
        except StoreError as exc:
            if w.record is changed and changed.claim is None:
                w.record = r  # what the owner is told is what is watched: the old levels
            raise Refused("unavailable", str(exc)) from exc
        return self.shown(w)

    async def remove(self, ident: Any, version: Any) -> dict[str, Any]:
        """Stop watching. Refused only while the exit's request has no answer yet: after that the
        order is Upstox's and stays in Orders whatever happens here."""
        w = self._found(ident, version)
        if w.record.claim is not None and w.record.claim.state == ASKED:
            raise _refuse("conflict", "exit_out")
        before = w.record.copy()
        self._say(w, "You removed it.")
        try:
            await self._end(w, c.REMOVED, quiet=True)
        except StoreError as exc:
            # Not written: after a restart the file would bring it back and it would sell. What
            # the owner is told is what is so: it is still watched, and he may try again.
            log.error("a removed watch could not be written (%s)", exc.cause)
            self.ended = [each for each in self.ended if each is not w.record]
            w.record = before
            self.open[before.key] = w
            self._index()
            raise Refused("unavailable", str(exc)) from exc
        return w.record.shown()
