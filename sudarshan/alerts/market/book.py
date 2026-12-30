"""Every Active alert by instrument key (M10.3): one feed tick in, decisions out. Pure.

The runtime hands each tick from the feed to ``on_tick`` with the time and what it knows about the
market (clock.Market), and calls ``on_clock`` about once a second for what time alone decides: a
candle's close, an end date, an expiry (a Paused alert's too: it stops at its end). Both return what happened. The Book keeps every alert's
state in memory; ``changed`` hands over the states to save in the 1 s flush, each with the
alert's version it was judged at, so the store drops one an edit has overtaken (a fire's state
also rides in its outcome, for the transaction that records the fire). Nothing here reads a
file, the clock or the network.

A tick is a feed frame as the bus carries it (sudarshan/feed/protocol.py): the key's full current
state as a dict. The Book reads only the fields the alerts on that key need, and checks each where
it uses it, so a frame is never converted whole.

An alert on a figure that is not a price (open interest, an option's IV, delta: figures.py)
judges every frame that carries the figure, at the frame's arrival, inside its contract's session
only; a frame without it leaves the alert waiting, and the page says for what.

A volume spike (volume.py) judges every frame that carries the day volume, at its arrival,
inside its session. The window way keeps the key's day volume at the start of each minute from
the first figure of the session, and starts again after a pause in checking; the day way waits
for the earlier sessions' volumes, which the runtime reads and hands in (``set_daily``).

Which values an alert judges: one on the last price judges a new trade only (its time, price or
quantity changed), at the trade's own time; one on the bid or ask judges every tick that carries
it, at the tick's arrival (``ts_recv``). A tick is judged only when the gate lets it through.

A stock that closes by auction (``Market.auction``, a CAS key) is judged on its own session,
which ends before the auction; after it its quotes are never judged. The auction's print
(clock.auction) is judged once a day, as itself, by price-level and % move alerts, and their fire
says it was the closing auction. It is the official close, so it belongs to the day's last candle
on the cash session's grid (the 15:15-15:30 candle, the day): an alert at candle close judges
that candle when the print arrives, or, with no print, when the print's time is over
(cross-design X6c). A day high or low and a VWAP take continuous trades only.

From 7 Dec 2026 an index's closing value may come after the cash close (clock.closing, review
M2): price-level and % move alerts judge it as the day's last value, in the day's last candle, and
an alert at candle close judges that candle when the value's time is over (15:45:05). With no
such value its result is the same, judged then.

The print is a trade (X6i, the owner's probe of 27 Oct 2026): a frame of a CAS key counts as it
only when its cumulative volume (``vtt``) rose against the key's last frame. From 15:20 Upstox
sends such a key one frame a minute with its ltt on the minute, the last continuous price and the
auction's crossed bid and ask; their volume does not move, so they are never a trade, a print or
judged (NOT_A_TRADE). The volume comes in full mode only, so the runtime claims a CAS key in it
(``modes(full=...)``); without a volume no frame is taken for the print, and an alert at candle
close judges its last candle when the print's time is over.

A kind with a module of its own (kinds/) may need the candles before now: ``past`` holds them
(past.py), as the runtime reads them, and each trade the gate lets through makes today's candles
of the sizes those alerts need. While they are not there the alert waits, and an outcome with a
note says when it starts to wait and when it stops (READY), so its card can follow at once.

An alert on an index's option chain (chain.py: put-call ratio, max pain) is judged once a second on
the chain's reading (``Market.chains``), at that second, inside the index's session: the runtime hands
the Book a frame of the index's key that carries the mark ``chain.SOURCE`` and nothing else, and no
other alert on the key takes it for a tick. A stretch without a reading (an option with no fresh figure)
is a pause of that alert's own: a crossing first seen after it is told so, and a candle whose close
fell into it is not judged.

A time alert (timed.py) is never judged by a tick: each trade the gate lets through (a print and
an index's closing value included) is its key's reading, and when the first trade at or after an
alert's time arrives before the judgement, the reading as it stood is kept for that alert, so a
09:20 range never holds a 09:20:01 trade. ``on_clock`` judges it, ``seed`` takes a reading from a
current frame of today's session.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any, NamedTuple

from sudarshan.alerts.market import chain, conditions, figures, splits, timed
from sudarshan.alerts.market import volume as spikes
from sudarshan.alerts.market.clock import (
    AUCTION_PRINT,
    CLOSING_VALUE,
    GAP_MS,
    OK,
    OUTSIDE_HOURS,
    Market,
    Pause,
    auction,
    candle,
    closing,
    gate,
    within,
)
from sudarshan.alerts.market.engine import (
    CLOSE_CHECK_MS,
    NOT_CHECKED,
    Obs,
    Outcome,
    Reason,
    State,
    carries,
    close,
    new_session,
    step,
    stop_reason,
    timer,
)
from sudarshan.alerts.market.grain import paise
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.kinds import MODULES
from sudarshan.alerts.market.past import Past
from sudarshan.alerts.market.sessions import AUCTION, AUCTION_SEGMENTS, INDEX_SEGMENTS, day_key
from sudarshan.alerts.market.spec import BREAK, CROSS, PER_CANDLE, REACH, TIME, Alert
from sudarshan.autologin.schedule import IST

#: A tick with nothing new for any alert on its key: no new trade, no quote one watches.
NOTHING_NEW = "nothing_new"
#: A value that is not a price (0, negative, not finite): dropped and counted.
BAD_VALUE = "bad_value"
#: A note: a % move's base changed inside the session, so its level was worked out again.
BASE_CHANGED = "base_changed"
#: The kinds a closing auction's print and an index's closing value are judged by.
AUCTION_KINDS = frozenset({"price", "move"}) | {n for n, m in MODULES.items() if m.LAST_VALUES}
#: A note: an alert that waited for the candles before now is judged again.
READY = "ready"
#: A CAS key's frame in its auction's time whose volume did not rise: the auction's book, never
#: a trade (X6i).
NOT_A_TRADE = "not_a_trade"
#: Values made after a session's end that are the day's last: a print, an index's closing value.
LAST_VALUES = frozenset({AUCTION_PRINT, CLOSING_VALUE})
#: The trades a time alert's reading takes.
READINGS = frozenset({OK, AUCTION_PRINT, CLOSING_VALUE})


def _ms(value) -> int | None:
    """An epoch-ms field of a frame; None unless it is a finite number."""
    if value.__class__ is int:
        return value
    return int(value) if value.__class__ is float and value - value == 0 else None


def _volume(value) -> int | None:
    """A frame's cumulative volume (vtt); None unless it is a finite number of at least 0."""
    count = _ms(value)
    return count if count is not None and count >= 0 else None


class TickResult(NamedTuple):
    #: clock.OK when an alert judged the tick; otherwise why none did (a gate code, BAD_VALUE
    #: or NOTHING_NEW), for the runtime's counters.
    check: str
    #: Only the outcomes that tell something: a fire, a stop, a note.
    outcomes: tuple[Outcome, ...] = ()


class Book:
    def __init__(self, iv_unit: str | None = None) -> None:
        #: The unit of the feed's IV as the owner set it ("fraction" or "percent"); None: not
        #: set, and an IV alert is then never judged (figures.IV_UNIT_UNSET).
        self.iv_unit = iv_unit
        self._active: dict[int, Alert] = {}
        self._states: dict[int, State] = {}
        #: Instrument key -> its Active alerts, by id; ``_keys`` holds the same as tuples.
        self._groups: dict[str, dict[int, Alert]] = {}
        self._keys: dict[str, tuple[Alert, ...]] = {}
        self._trades: dict[str, tuple] = {}
        #: Alert id -> (the version it was judged at, its state), to save in the next flush.
        self._changed: dict[int, tuple[int, State]] = {}
        #: Alert id -> what it waits for from the feed (conditions.WAITING_*), while it waits.
        self._waiting: dict[int, str] = {}
        #: Stopped alerts: their state is kept only until ``changed`` has handed it over (a
        #: Paused one keeps its state, which ``engine.resume`` needs).
        self._stopped: set[int] = set()
        #: Paused alerts with an end date or a contract's expiry: ``on_clock`` stops them at it.
        self._paused: dict[int, Alert] = {}
        #: CAS key -> the day (YYYYMMDD) its closing auction's print was judged: once a day.
        self._printed: dict[str, int] = {}
        #: Instrument key -> the cumulative volume of its last frame, when the feed sends one.
        self._volumes: dict[str, int] = {}
        #: Instrument key -> its Active time alerts, and its last reading (None: a frame came,
        #: but no trade today); a key missing from ``_readings`` has sent nothing since.
        self._timed: dict[str, tuple[Alert, ...]] = {}
        self._readings: dict[str, timed.Reading | None] = {}
        #: Time alert id -> (its time today, the reading as it stood before that time).
        self._marks: dict[int, tuple[int, timed.Reading | None]] = {}
        #: Instrument key -> (the session, its day volume at each minute's start): volume.py.
        self._minutes: dict[str, tuple[int, spikes.Marks]] = {}
        #: Instrument key -> (the session, the daily volumes of the sessions before it, oldest
        #: first), as the runtime read them; a key missing here has none yet.
        self._daily: dict[str, tuple[int, tuple[int, ...]]] = {}
        #: Alert id -> the figure its waiting words carry (when it has warmed up, the days asked).
        self._detail: dict[int, Any] = {}
        #: The closed candles before now, for the kinds that need them (past.py).
        self.past = Past()
        #: The options behind the alerts on a chain (chains.ChainWatch.legs), claimed with their keys.
        self.legs: frozenset[str] = frozenset()

    # ---- the alerts ------------------------------------------------------------------------
    def put(self, alert: Alert, state: State | None = None) -> None:
        """Judge ``alert`` from now on if it is Active, with ``state`` (default: the one kept);
        a Paused one is only watched for its end date and its contract's expiry.

        The alert's state, given or kept, is queued for the next flush under this version, in
        place of anything queued before: an edit's reset or a resume reaches market.db even
        when no tick follows, and a state judged under the old version never overwrites it."""
        if state is not None:
            self._states[alert.id] = state
        kept = self._states.setdefault(alert.id, State())
        if alert.status != "stopped":
            self._changed[alert.id] = (alert.version, kept)
        self._retire(alert.id, alert.status)
        if alert.status == "active":
            self._active[alert.id] = alert
            self._groups.setdefault(alert.key, {})[alert.id] = alert
            self._index(alert.key)
        elif alert.status == "paused" and (alert.ends_at, alert.expires_at) != (None, None):
            self._paused[alert.id] = alert

    def drop(self, alert_id: int) -> State | None:
        """Forget a deleted alert; returns its last state."""
        self._retire(alert_id)
        self._changed.pop(alert_id, None)
        self._stopped.discard(alert_id)
        return self._states.pop(alert_id, None)

    def stop(self, alert_id: int, reason: Reason) -> Outcome | None:
        """Stop an Active or Paused alert for something no tick tells (a split: splits.py): it is
        judged no more from here. None for one the Book does not hold."""
        state = self._states.get(alert_id)
        if state is None:
            return None
        self._retire(alert_id, "stopped")
        return Outcome(alert_id, state, status="stopped", reason=reason)

    def state(self, alert_id: int) -> State | None:
        return self._states.get(alert_id)

    def waiting(self, alert_id: int) -> str | None:
        """What the alert waits for from the feed ("Waiting for the previous close"), if any."""
        return self._waiting.get(alert_id)

    def unread(self, alert: Alert, market: Market) -> str | Waiting | None:
        """The waiting code of an alert whose earlier candles are not there (never read today, or
        read before a pause), or whose own module says why it cannot be judged (a position's),
        before a trade has said so."""
        if says_why(alert):
            return MODULES[alert.kind].unread(alert, market)
        need = needs(alert)
        if need is None or self.past.stamp(alert.key, need[0], alert.grid, market) is not None:
            return None
        return MODULES[alert.kind].UNREAD

    def today_words(self, alert: Alert, market: Market, today) -> str | None:
        """Today's level of a kind that takes it from an earlier session (its module's words)."""
        module = MODULES.get(alert.kind)
        return None if module is None else module.today_words(alert, self.past, market, today)

    def standing(self, alert: Alert) -> str | None:
        """The words of a kind whose value stands where the alert is not told of it."""
        said = getattr(MODULES.get(alert.kind), "standing", None)
        state = self._states.get(alert.id)
        return None if said is None or state is None else said(alert, state)

    def waiting_reason(self, alert_id: int, now: int) -> Reason | None:
        """The same as a note for the words: a volume spike's carries when it has warmed up, or
        the days its average covers, in place of ``now``."""
        code = self._waiting.get(alert_id)
        return None if code is None else Reason(code, self._detail.get(alert_id, now))

    def set_daily(self, key: str, session: int, volumes) -> None:
        """The daily volumes of the sessions before ``session`` (YYYYMMDD), oldest first: what
        a day's-volume alert on ``key`` compares with for that session."""
        if any(held[0] != session for held in self._daily.values()):  # an earlier session's
            self._daily = {k: held for k, held in self._daily.items() if held[0] == session}
        self._daily[key] = (session, tuple(volumes))

    def daily(self, key: str, session: int) -> bool:
        """Whether ``key`` holds the earlier sessions' volumes for ``session``."""
        held = self._daily.get(key)
        return held is not None and held[0] == session

    def printed(self, key: str, today: int) -> bool:
        """Whether today's closing auction print of ``key`` has come (the page's words)."""
        return self._printed.get(key) == today

    def alerts(self) -> list[Alert]:
        """The Active alerts, by id."""
        return sorted(self._active.values(), key=lambda alert: alert.id)

    def modes(self, full: frozenset[str] = frozenset()) -> dict[str, str]:
        """Instrument key -> the feed mode its Active alerts need: the alert service's claim,
        the highest any of them asks for by the feed's own rank (a price alert and a delta
        alert on one option claim option_greeks, whichever was set first). A key in ``full`` (a
        CAS key: its print is known by its volume, X6i) is claimed in full mode whatever its
        alerts need."""
        modes: dict[str, str] = {}
        for alert in self._active.values():
            key = alert.key
            wanted = "full" if key in full else alert.cond.feed
            held = modes.get(key)
            modes[key] = wanted if held is None else figures.highest((held, wanted))
        for key in self.legs:
            modes[key] = figures.highest((modes.get(key, "ltpc"), "option_greeks"))
        return modes

    def changed(self) -> dict[int, tuple[int, State]]:
        """The states changed since the last call, to save: alert id -> (version, state). The
        Book forgets the list, and the states of the alerts that stopped (the store has them from
        here on)."""
        changed, self._changed = self._changed, {}
        for alert_id in self._stopped:
            self._states.pop(alert_id, None)
        self._stopped.clear()
        return changed

    def restore(self, changed: Mapping[int, tuple[int, State]]) -> None:
        """States a flush could not save go back in the queue, unless a newer one is there or
        the alert has gone."""
        for alert_id, item in changed.items():
            if alert_id in self._states and alert_id not in self._changed:
                self._changed[alert_id] = item

    # ---- what happens ----------------------------------------------------------------------
    def on_tick(self, frame: Mapping, now: int, market: Market) -> TickResult:
        """One frame from the feed, judged at ``now`` (epoch ms)."""
        key = frame.get("key")
        alerts = self._keys.get(key)
        if not alerts:
            return TickResult(NOTHING_NEW)
        chained = chain.SOURCE in frame  # the option chain's reading, no tick of the index
        recv = _ms(frame.get("ts_recv"))
        recv = now if recv is None else recv
        segment, grid_key, per = alerts[0].segment, alerts[0].grid, alerts[0].per
        cls = segment + AUCTION if key in market.auction else grid_key  # its session's key
        ltp, ltt = frame.get("ltp"), _ms(frame.get("ltt"))
        volume, last = _volume(frame.get("vtt")), self._volumes.get(key)
        if volume is not None:
            self._volumes[key] = volume
        trade = quote = None
        if ltp is not None and ltt is not None:
            identity = (ltt, ltp, frame.get("ltq"))
            if identity != self._trades.get(key):
                trade = gate(market, cls, ltt, recv, now, trade=True)
                if trade != OK and cls != grid_key:  # the closing auction's print?
                    trade = auction(market, segment, ltt, recv, now)
                    rose = volume is not None and last is not None and volume > last
                    if trade == AUCTION_PRINT and not rose:
                        trade = NOT_A_TRADE  # its volume did not move: the auction's book
                elif trade == OUTSIDE_HOURS and segment in INDEX_SEGMENTS:  # its closing value?
                    trade = closing(market, segment, ltt, recv, now)
                if trade == OK or trade == AUCTION_PRINT or trade == CLOSING_VALUE:
                    self._trades[key] = identity
                if trade == AUCTION_PRINT:
                    if self._printed.get(key) == market.today:
                        trade = None  # the day's print is judged once
                    else:
                        self._printed[key] = market.today
        outcomes: list[Outcome] = []
        judged = bad = False
        if key in self._timed and not chained:
            judged = self._read(key, frame, trade, ltt, ltp, grid_key, market, per)
        if trade in READINGS and (made := paise(ltp, per)) is not None:  # today's candles (past.py)
            grid = market.sessions[grid_key]
            self.past.trade(key, made, ltt if trade == OK else grid.end - 1, grid)
        states, today = self._states, market.today
        pauses = market.pauses and _session_pauses(market, cls)
        for alert in alerts:
            cond = alert.cond
            if cond.mode == TIME:  # judged by the clock (timed.py)
                continue
            source = cond.source
            if (source == chain.SOURCE) is not chained:
                continue
            printed = last = False
            value = got = None
            if chained:  # once a second, at that second
                if quote is None:
                    quote = gate(market, cls, recv, recv, now, trade=False)
                if quote != OK:
                    continue
                at, value = recv, 0  # its own value comes with its edges
            elif source == "ltp":
                if trade != OK and (trade not in LAST_VALUES or alert.kind not in AUCTION_KINDS):
                    continue
                raw, at, printed = ltp, ltt, trade == AUCTION_PRINT
                last = printed or trade == CLOSING_VALUE  # the day's last candle takes it
            elif source in figures.SOURCES:  # open interest, IV, delta: no price, no trade
                if quote is None:
                    quote = gate(market, cls, recv, recv, now, trade=False)
                if quote != OK:
                    continue
                at = recv
                value = figures.value(source, frame, self.iv_unit)
                if value.__class__ is str:  # the frame carries no such figure yet
                    self._wait(alert.id, value, at, outcomes)
                    continue
                if cond.up is not None:
                    self._waiting.pop(alert.id, None)
            elif source == spikes.SOURCE:  # a volume spike: the day volume, no trade
                if quote is None:
                    quote = gate(market, cls, recv, recv, now, trade=False)
                if quote != OK:
                    continue
                at = recv
                got = self._spike(alert, key, cls, frame, at, market)
                if got.__class__ is str:
                    self._wait(alert.id, got, self._detail.get(alert.id, at), outcomes)
                    continue
                self._waiting.pop(alert.id, None)
                self._detail.pop(alert.id, None)
                value = got.value
            else:
                raw = frame.get(source)  # "bid" or "ask"
                if raw is None:
                    continue
                if quote is None:
                    quote = gate(market, cls, recv, recv, now, trade=False)
                if quote != OK:
                    continue
                at = recv
            if value is None:
                value = paise(raw, per)
                if value is None:
                    bad = True
                    continue
            judged = True
            old = start_state = states[alert.id]
            if old.session != today and (moved := _adjusted(alert, old, frame, market)):
                outcomes.append(self.stop(alert.id, moved))
                continue
            up, down = cond.up, cond.down
            if got is not None:
                up, down = got.up, got.down
            elif up is None:  # a level taken from the feed (conditions.py)
                got = conditions.edges(alert, old, frame, value, at, market, self.past)
                if alert.kind in MODULES and not self._ready(alert, got, at, outcomes):
                    continue
                if got.__class__ is str:
                    if got == conditions.WAITING_CLOSE and alert.kind == "oi":
                        # a build-up keeps its first-figure base while it waits (review L7)
                        base = conditions.oi_base(alert, old, value, at, market)
                        if base.oi > 0 and base is not old.derived:
                            states[alert.id] = old._replace(derived=base)
                            self._changed[alert.id] = (alert.version, states[alert.id])
                    self._wait(alert.id, got, at, outcomes)
                    continue
                self._waiting.pop(alert.id, None)
                value, up, down = got.value, got.up, got.down
                if got.derived is not old.derived:
                    start_state = old._replace(derived=got.derived)
            if alert.at_close or alert.frequency == PER_CANDLE:
                grid = market.sessions[grid_key]  # the cash grid, a CAS key's too
                k, start, end = candle(grid, alert.candle_min, grid.end - 1 if last else at)
                due = None
                if cls != grid_key and end == grid.end and alert.kind in AUCTION_KINDS:
                    due = market.sessions[cls].auction_until + CLOSE_CHECK_MS  # waits for it
                elif (
                    grid.close_until is not None and end == grid.end and alert.kind in AUCTION_KINDS
                ):
                    due = grid.close_until + CLOSE_CHECK_MS  # an index's closing value (M2)
                before, figure = (None, None) if got is None else (got.before, got.figure)
                obs = Obs(value, at, today, up, down, k, start, end, due, before, figure)
            else:
                before = None if got is None else got.before
                obs = Obs(value, at, today, up, down, before=before)
            windowed = source == spikes.SOURCE and cond.extra[0] == spikes.WINDOW
            # the window way starts again after a pause, so nothing of it is seen "after" one
            breaks = () if windowed else pauses
            if chained:
                obs, breaks = obs._replace(anew=got.anew), _breaks(alert, start_state, at, pauses)
            out = step(alert, start_state, obs, now, market.before(grid_key), breaks)
            if chained:
                out = _chain_note(out)
            if got is not None:
                out = _context(alert, old, out, got)
            elif out.fire is not None and source in figures.SOURCES:  # an IV or delta fire
                out = out._replace(fire=out.fire._replace(price=paise(frame.get("ltp"), per)))
            done = None
            if printed and alert.at_close:
                done = _close_at_print(alert, out, obs.candle, now, pauses)
            elif printed and out.fire is not None:
                out = out._replace(fire=out.fire._replace(auction=True))
            final = (out if done is None else done).state
            if final is not old:
                states[alert.id] = final
                self._changed[alert.id] = (alert.version, final)
            for told in (out,) if done is None else (out, done):
                if told.fire is not None or told.status is not None or told.note is not None:
                    outcomes.append(_settled(alert, told))
                    if told.status is not None:  # it stopped or paused itself: judged no more
                        self._retire(alert.id, told.status)
        if judged:
            return TickResult(OK, tuple(outcomes))
        check = BAD_VALUE if bad else next((c for c in (trade, quote) if c), NOTHING_NEW)
        return TickResult(check, tuple(outcomes))

    def again(self, alert_id: int, frame: Mapping, now: int, market: Market) -> list[Outcome]:
        """The last trade of its key judged once more, for one alert whose own figures changed since (a
        position whose books were read again): no trade may follow for minutes. Only a trade the gate
        let through, of today's session, and only inside the session on a healthy feed."""
        alert, made, outcomes = self._active.get(alert_id), _ms(frame.get("ltt")), []
        if alert is None or alert.cond.source != "ltp" or not says_why(alert):
            return outcomes
        ltp, session = frame.get("ltp"), market.sessions.get(alert.grid)
        if self._trades.get(alert.key) != (made, ltp, frame.get("ltq")) or session is None:
            return outcomes
        cls = alert.segment + AUCTION if alert.key in market.auction else alert.grid
        if made < session.start or gate(market, cls, now, now, now, trade=False) != OK:
            return outcomes
        state, value = self._states[alert.id], paise(ltp, alert.per)
        got = conditions.edges(alert, state, frame, value, made, market, self.past)
        if got.__class__ is not conditions.Edges:
            return outcomes
        k, start, end = candle(session, alert.candle_min or 0, made)
        obs = Obs(got.value, made, market.today, got.up, got.down, k, start, end, None, got.before,
                  got.figure)  # fmt: skip
        out = step(alert, state, obs, now, market.before(alert.grid), _session_pauses(market, cls))
        self._apply(alert, _context(alert, state, out, got), outcomes)
        return outcomes

    def on_clock(self, now: int, market: Market) -> list[Outcome]:
        """Candles due at their close, ends and expiries (a Paused alert's too); call it about
        once a second."""
        outcomes: list[Outcome] = []
        clipped: dict[str, tuple] = {}
        for alert in [*self._active.values(), *self._paused.values()]:
            state = self._states[alert.id]
            if alert.cond.mode == TIME and alert.status == "active" and not stop_reason(alert, now):
                out = self._time_due(alert, state, now, market)
                if out is not None:
                    self._apply(alert, out, outcomes)
                continue
            pauses = market.pauses
            if pauses:
                pauses = clipped.get(alert.grid)
                if pauses is None:
                    pauses = clipped[alert.grid] = _session_pauses(market, alert.grid)
            chained = alert.cond.source == chain.SOURCE
            if chained and state.forming is not None:
                pauses = _breaks(alert, state, state.forming.end, pauses)
            out = timer(alert, state, now, market.today, pauses)
            if out is not None:
                out = _chain_note(out) if chained else _with_base(alert, state, out)
                self._apply(alert, out, outcomes)
        return outcomes

    def seed(self, alert_id: int, frame: Mapping, market: Market) -> bool:
        """Set a crossing's side from a snapshot, without firing (a new or resumed alert).

        A value from today's session seeds today's side. Yesterday's last value seeds a fixed
        level, so a gap at the next open fires as "opened above". An alert that already has a
        side keeps it: after a restart the saved side is what tells a crossing in the pause.
        """
        alert, state = self._active.get(alert_id), self._states.get(alert_id)
        if alert is not None and alert.cond.mode == TIME:
            return self._seed_reading(alert, frame, market)
        if alert is None or state.side is not None or alert.at_close:
            return False
        if alert.cond.mode not in (CROSS, BREAK, REACH):
            return False
        source = alert.cond.source
        if source in figures.SOURCES:
            value = figures.value(source, frame, self.iv_unit)
            value = None if value.__class__ is str else value
        else:
            value = paise(frame.get(source), alert.per)
        at = _ms(frame.get("ltt" if source == "ltp" else "ts_recv"))
        if value is None or at is None:
            return False
        day = day_key(datetime.fromtimestamp(at / 1000, IST).date())
        cls = alert.segment + AUCTION if alert.key in market.auction else alert.grid
        session = market.sessions.get(cls)
        today = (
            day == market.today
            and session is not None
            and (
                session.start <= at < session.end
                or (source == "ltp" and session.end <= at <= _last_until(session))
            )
        )  # a CAS key's print (the official close), or an index's closing value, seeds too
        previous = market.before(alert.grid)
        before = day == previous and carries(alert, State(day, 0), previous)
        if not (today or before) or day < state.session:
            return False
        if day != state.session:
            state = new_session(state, day)
        up, down, before = alert.cond.up, alert.cond.down, None
        if up is None:  # VWAP, or a day high or low: their level comes from today's frame
            got = conditions.edges(alert, state, frame, value, at, market, self.past)
            if got.__class__ is not conditions.Edges:
                return False
            if alert.cond.mode == REACH and got.before is None:
                return False  # set before today's open: its first trade is told, not taken as seen
            value, up, down, before = got.value, got.up, got.down, got.before
        side = 0 if alert.cond.mode == BREAK else (-1 if value < up else (1 if value > down else 0))
        if alert.cond.mode == CROSS and before is not None and before != side:
            return False  # the value before this one is known, and was on another side: a crossing
        self._states[alert_id] = state._replace(side=side, ref=value, seen_at=at)
        self._changed[alert_id] = (alert.version, self._states[alert_id])
        return True

    # ---- inside ----------------------------------------------------------------------------
    def _read(self, key, frame, trade, at, ltp, grid: str, market: Market, per: int) -> bool:
        """A trade the gate let through becomes the key's reading for its time alerts (one it
        let through before, for another alert, too); the first at or after an alert's time keeps
        the reading as it stood for that alert, when the key was followed before it, and an
        earlier trade arriving late takes that place. True when a new trade was read."""
        known = key in self._readings
        old = self._readings.setdefault(key, None)
        taken = trade in READINGS
        if not taken and not (trade is None and at is not None
                              and self._trades.get(key) == (at, ltp, frame.get("ltq"))):  # fmt: skip
            return False
        value = paise(ltp, per)
        if value is None:
            return False
        if old is not None and old.session != market.today:
            old = None
        new = timed.reading_of(frame, market, grid, value, at, trade == AUCTION_PRINT, per)
        for alert in self._timed[key]:
            due = timed.planned(alert, market)
            if due is None or timed.judged(self._states[alert.id], market.today, due):
                continue
            mark = self._marks.get(alert.id)
            held = mark is not None and mark[0] == due
            if at >= due:
                if not held and known and (old is None or old.ltt < due):
                    self._marks[alert.id] = (due, old)
            elif held and (mark[1] is None or at >= mark[1].ltt):
                self._marks[alert.id] = (due, new)
        if old is None or at > old.ltt:
            self._readings[key] = new
        return taken

    def _time_due(self, alert: Alert, state: State, now: int, market: Market) -> Outcome | None:
        at = timed.planned(alert, market)
        if at is None or now < at + CLOSE_CHECK_MS:
            return None
        key, mark = alert.key, self._marks.get(alert.id)
        reading = mark[1] if mark is not None and mark[0] == at else self._readings.get(key)
        out = timed.due(alert, state, now, market, reading, heard=key in self._readings,
                        printed=self._printed.get(key) == market.today)  # fmt: skip
        if out is not None:
            self._marks.pop(alert.id, None)
        return out

    def _seed_reading(self, alert: Alert, frame: Mapping, market: Market) -> bool:
        """A time alert's key takes its reading from a current frame (a new alert, a start):
        its last trade, when that is of today's session."""
        key = alert.key
        old = self._readings.setdefault(key, None)
        value, at = paise(frame.get("ltp"), alert.per), _ms(frame.get("ltt"))
        cls = alert.segment + AUCTION if key in market.auction else alert.grid
        session = market.sessions.get(cls)
        if value is None or at is None or session is None:
            return False
        if not session.start <= at <= max(session.end - 1, _last_until(session)):
            return False
        if old is not None and old.session == market.today and old.ltt >= at:
            return False
        self._readings[key] = timed.reading_of(frame, market, alert.grid, value, at, per=alert.per)
        return True

    def _spike(self, alert: Alert, key: str, cls: str, frame, at: int, market: Market):
        """A volume spike's Edges on this frame, or what it waits for (volume.py)."""
        now_volume = spikes.day_volume(frame)
        way, span, times = alert.cond.extra[:3]
        self._detail.pop(alert.id, None)
        if now_volume is None:
            return spikes.WAITING_VOLUME
        old = self._states[alert.id]
        if way == spikes.DAY:
            self._detail[alert.id] = span
            held = self._daily.get(key)
            if held is None or held[0] != market.today:
                return spikes.WAITING_AVERAGE
            found = spikes.average(held[1], span)
            if found is None:
                return spikes.SHORT_HISTORY
            mean, days = found
            edge = spikes.day_edge(mean, times)
            return conditions.Edges(now_volume, edge, edge, old.derived, mean, None, (way, days))
        session = market.sessions[cls]
        kept = self._minutes.get(key)
        marks = kept[1] if kept is not None and kept[0] == market.today else None
        if market.pauses:
            marks = spikes.after_pause(marks, within(market.pauses, session.start, session.end))
        marks = spikes.keep(marks, at, now_volume, session.start)
        if marks is None:
            return spikes.WAITING_VOLUME
        self._minutes[key] = (market.today, marks)
        judged = spikes.judge(marks, at, span, times, alert.cond.extra[3])
        if judged.__class__ is spikes.Warming:
            self._detail[alert.id] = judged.until
            return spikes.WARMING if judged.until < session.end else spikes.WARMING_LATE
        return conditions.Edges(judged.value, judged.up, judged.up, old.derived, judged.usual,
                                None, (way, span))  # fmt: skip

    def _ready(self, alert: Alert, got, at: int, outcomes: list[Outcome]) -> bool:
        """Whether a kind of its own module has its edges; else what it waits for is noted, and
        a note says when a wait has ended."""
        if got.__class__ is conditions.Edges:
            if self._waiting.pop(alert.id, None) is not None:
                self._detail.pop(alert.id, None)
                outcomes.append(Outcome(alert.id, self._states[alert.id], note=Reason(READY, at)))
            return True
        code, detail = got if got.__class__ is Waiting else (got, None)
        self._detail[alert.id] = detail
        self._wait(alert.id, code, at, outcomes)
        return False

    def _wait(self, alert_id: int, code: str, at: int, outcomes: list[Outcome]) -> None:
        """The feed has not sent what the alert needs; the page says so once it starts."""
        if self._waiting.get(alert_id) != code:
            self._waiting[alert_id] = code
            outcomes.append(Outcome(alert_id, self._states[alert_id], note=Reason(code, at)))

    def candles_read(self, key: str) -> list[int]:
        """The candles before now of ``key`` were read (past.give): its alerts that waited for
        them wait no more until the next trade says otherwise. Their ids, for their cards."""
        ids = [alert.id for alert in self._keys.get(key, ()) if needs(alert) is not None]
        for alert_id in ids:
            self._waiting.pop(alert_id, None)
            self._detail.pop(alert_id, None)
        return ids

    def _apply(self, alert: Alert, out: Outcome, outcomes: list[Outcome]) -> None:
        if out.state is not self._states.get(out.alert_id):
            self._states[out.alert_id] = out.state
            self._changed[out.alert_id] = (alert.version, out.state)
        if out.fire is not None or out.status is not None or out.note is not None:
            outcomes.append(_settled(alert, out))
        if out.status is not None:  # it stopped or paused itself: judged no more
            self._retire(out.alert_id, out.status)

    def _retire(self, alert_id: int, status: str | None = None) -> None:
        """Judge the alert no more; its state stays (a stopped one's until the next flush)."""
        self._waiting.pop(alert_id, None)
        self._detail.pop(alert_id, None)
        self._marks.pop(alert_id, None)
        self._paused.pop(alert_id, None)
        if status == "stopped":
            self._stopped.add(alert_id)
        elif status is not None:
            self._stopped.discard(alert_id)
        alert = self._active.pop(alert_id, None)
        if alert is not None:
            self._groups[alert.key].pop(alert_id, None)
            self._index(alert.key)

    def _index(self, key: str) -> None:
        group = self._groups.get(key)
        held = tuple(group[i] for i in sorted(group)) if group else ()
        self.past.follow(key, frozenset(n[0] for a in held if (n := needs(a)) is not None))
        timed_alerts = tuple(alert for alert in held if alert.cond.mode == TIME)
        if timed_alerts:
            self._timed[key] = timed_alerts
        else:  # its readings stop: a time alert added later waits for a current frame
            self._timed.pop(key, None)
            self._readings.pop(key, None)
        if group:
            self._keys[key] = held
        else:
            self._groups.pop(key, None)
            self._trades.pop(key, None)
            self._keys.pop(key, None)
            self._printed.pop(key, None)
            self._volumes.pop(key, None)
            self._minutes.pop(key, None)


def _adjusted(alert: Alert, old: State, frame: Mapping, market: Market) -> Reason | None:
    """Why a price alert on a share stops at the first trade of a session, before it is judged: the
    exchange has adjusted the previous close, as for a split or a bonus (splits.py)."""
    if alert.kind != "price" or alert.cond.source != "ltp":
        return None
    if alert.segment not in AUCTION_SEGMENTS or old.session != market.previous:
        return None
    end, close = conditions.previous_end(alert.segment, market.previous), paise(frame.get("cp"))
    if not splits.adjusted(old.ref, old.seen_at, end, close):
        return None
    return Reason(splits.ADJUSTED, (old.ref, close))


def _breaks(alert: Alert, state: State, at: int, pauses: tuple) -> tuple:
    """What an alert on an option chain takes for a pause up to ``at``: the stretch since its last
    reading, when that is a pause's length (its options' figures were not all there). One judged on
    every reading counts the price feed's pauses too; at candle close only a close it has no
    reading of is left out, whatever was missed before it."""
    f = state.forming
    last = state.seen_at if not alert.at_close or f is None or f.judged else f.at
    own = (Pause(last, at, chain.SOURCE),) if last is not None and at - last > GAP_MS else ()
    return own if alert.at_close else (*pauses, *own)


def _chain_note(out: Outcome) -> Outcome:
    if out.note is None or out.note.code != NOT_CHECKED:
        return out
    return out._replace(note=Reason(chain.NO_CLOSE, out.note.at))


def says_why(alert: Alert) -> bool:
    """Whether the alert's kind works out by itself why it cannot be judged now: no trade need say so,
    and what one said before does not hold any more."""
    return hasattr(MODULES.get(alert.kind), "unread")


def needs(alert: Alert) -> tuple[int, int] | None:
    """(candle minutes, how many closed candles) an alert reads before it can be judged (0
    minutes: day candles); None for a kind that needs none."""
    module = MODULES.get(alert.kind)
    return None if module is None else module.needs(alert)


def _settled(alert: Alert, out: Outcome) -> Outcome:
    """A fire of a kind with its own module, as it is recorded and told."""
    module = MODULES.get(alert.kind)
    if out.fire is None or module is None:
        return out
    return out._replace(fire=module.settle(alert, out.fire))


def _last_until(session) -> int:
    """The last moment a value after the session's end may be the day's (a print, an index's
    closing value), or 0 when none may be."""
    return session.auction_until or session.close_until or 0


def _close_at_print(
    alert: Alert, out: Outcome, last: int, now: int, pauses: tuple
) -> Outcome | None:
    """At candle close: the closing auction's price is the day's last candle's close, so that
    candle is judged as the print arrives (cross-design X6c), its fire marked as the auction's."""
    f = out.state.forming
    if out.status is not None or f is None or f.judged or f.candle != last:
        return None
    done = _with_base(alert, out.state, close(alert, out.state, now, pauses))
    if done.fire is not None:
        done = done._replace(fire=done.fire._replace(auction=True))
    return done


def _with_base(alert: Alert, state: State, out: Outcome) -> Outcome:
    """A % move judged at a candle's close says its base, as one judged on a trade does."""
    derived = state.derived
    if out.fire is not None and alert.kind == "move" and derived is not None:
        out = out._replace(fire=out.fire._replace(base=derived[2]))
    return out


def _session_pauses(market: Market, segment: str) -> tuple:
    """Today's pauses as they fall inside the segment's session (clock.within)."""
    session = market.sessions.get(segment)
    return within(market.pauses, session.start, session.end) if session is not None else ()


def _context(alert: Alert, old: State, out: Outcome, got: conditions.Edges) -> Outcome:
    """A condition's words on its fire (a % move's base, the high broken), and its notes."""
    if out.fire is not None and (got.base is not None or got.price is not None):
        # a fire at a candle's close has the figure of that candle's own last value (engine.close)
        figure = got.figure if out.fire.figure is None else out.fire.figure
        out = out._replace(fire=out.fire._replace(base=got.base, price=got.price, figure=figure))
    derived = old.derived
    if (
        alert.kind == "move"
        and derived is not None
        and got.derived is not derived
        and derived[0] == got.derived[0]
        and out.note is None
    ):
        out = out._replace(note=Reason(BASE_CHANGED, out.state.seen_at or 0))
    return out
