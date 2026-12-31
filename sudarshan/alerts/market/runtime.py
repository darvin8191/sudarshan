"""Market alerts at run time (M10.1, M10.9): the feed's ticks through the engine to the owner.

    sudarshan-feed -> FeedLink (ZMQ ticks and health, HTTP claims and snapshots)
      -> Book (the pure engine) -> market.db (one writer thread) -> MarketLane (Telegram, behind
      the order alerts' fills) and, with M10.7, the app's owner room

It runs in sudarshan-alerts' own asyncio loop, beside the order alerts and never inside OpenAlgo,
only while ``SUDARSHAN_MARKET_ALERTS=on``. A failure here turns market alerts off with words in
the journal; it never takes the order alerts down.

What it owes the engine (the independent review's A7, cross-design X6, X7):

- The day (A7.a-c): ``days.Days`` builds Market.sessions and the trading day before from the
  calendar files, asked again every 30 s and at midnight; the CAS keys and the expiry days of
  time alerts come from the master contract each morning (X6a).
- Feed health (A7.d, e): used as it arrives (the feed pushes it at once on a change of the
  exchange's status). A pause is the feed down, unheard for 12 s, or silent: connected and live
  but no message on the whole socket for more than GAP_S. Only the part inside a session is
  recorded; one stock's quiet (a CAS key waiting for its auction) is never a pause.
- At start (A7.f, o): a "service" pause from market.db's last ``market_seen`` to now; deliveries
  still pending more than 5 minutes after their event are marked not sent, never sent late.
- The clock (A7.g, j): ``Book.on_clock`` every second; ``now`` is the wall clock when a value is
  judged.
- Positions (M10.2, D9): ``positions.PositionWatch`` reads the books behind the alerts on a
  position (never a price) and hears the order alerts' stream (``follow_orders``); an alert whose
  position is no more stops here, in words.
- Option chains (M10.2, D9): ``chains.ChainWatch`` keeps the options nearest the money of
  each index with an alert on its chain claimed beside the alerts' own keys, and every second the
  clock job has the chain's figures judged (``_step_chains``); ``ivs.IvWatch`` does the same with
  its month-end's options for an alert on its own IV, whose last year ``ivs.IvYears`` reads once a day.
- MCX and currency (M10.2, evening.py): their sessions stand beside NSE's (``_others``) only while an
  alert on one of them is held, on the calendar the feed holds its socket by. NSE's side reads
  ``_sessions`` as ever. Outside NSE's hours a silence of prices is no pause there (``_quiet``).
- One writer (A7.k, l, n): every market.db write goes through one thread, in the order the
  decisions were made: a fire's record before any flush that carries its state; the flush every
  second and on a clean stop. A fire whose record raised NotFound (the alert was deleted) is
  never told; one whose write failed is looked up by its claim before it is told, so no fire is
  told twice.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import itertools
import json
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from cryptography.fernet import Fernet

from sudarshan.alerts.config import Settings
from sudarshan.alerts.market import (
    chain,
    clock,
    engine,
    evening,
    ownyear,
    past,
    sessions,
    spec,
    timed,
    words,
)
from sudarshan.alerts.market.book import READY, Book, says_why
from sudarshan.alerts.market.chains import ChainWatch
from sudarshan.alerts.market.clock import (
    ARRIVAL_GRACE_MS,
    GAP_S,
    HEALTH_MAX_AGE_MS,
    NO_EXPIRIES,
    Feed,
    Market,
)
from sudarshan.alerts.market.clock import Pause as Paused
from sudarshan.alerts.market.config import MarketSettings
from sudarshan.alerts.market.days import (
    MASTER_AT,
    Days,
    MasterUnavailable,
    cas_keys,
    expiry_days,
    fno_stocks,
    option_rows,
)
from sudarshan.alerts.market.feedlink import (
    HEALTH,
    FeedLink,
    FeedRefused,
    FeedUnreachable,
    Health,
    parse_health,
)
from sudarshan.alerts.market.history import Daily, Unreadable
from sudarshan.alerts.market.history import read as read_history
from sudarshan.alerts.market.history import rows as history_rows
from sudarshan.alerts.market.ivs import IvWatch, IvYears
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.kinds import MODULES, position
from sudarshan.alerts.market.lane import Group, Line, MarketLane
from sudarshan.alerts.market.members import MembersSource, OpenAlgoMembers
from sudarshan.alerts.market.positions import DOWN, OFF, UP, PositionWatch, read_books
from sudarshan.alerts.market.push import (
    ALERT_EVENT,
    APP_FULL,
    DELIVERY_EVENT,
    NONE_OPEN,
    NOT_ANSWERED,
    STATE_EVENT,
    Pusher,
    shown,
)
from sudarshan.alerts.market.splits import ADJUSTED, SplitsLink, Stopped, adjusted_line
from sudarshan.alerts.market.splits import CODE as SPLIT_CODE
from sudarshan.alerts.market.splits import line as split_line
from sudarshan.alerts.market.splits import since as split_since
from sudarshan.alerts.market.store import (
    DB_FILENAME,
    FIRST_THEN_DIGEST,
    MarketStore,
    NotFound,
    StoreError,
)
from sudarshan.alerts.market.unjudged import NO_PRICES, NO_QUOTE, Unjudged, cause_of
from sudarshan.alerts.market.warmup import INTERVALS, Warmup
from sudarshan.alerts.market.wording import lower
from sudarshan.alerts.messages import instrument
from sudarshan.alerts.outbox import OpenAlgoTelegram, Pacer, Throttle
from sudarshan.alerts.owner import Owner, OwnerError
from sudarshan.alerts.resync import BookUnavailable
from sudarshan.autologin.schedule import IST, TradingCalendar
from sudarshan.feed.client_auth import auth_headers  # FL1
from sudarshan.tasks import cancel_and_wait

log = logging.getLogger("sudarshan.alerts.market")

OWNER = "owner"
TICK_S = 1.0
#: Turns the clock job gives the frames job before judging candles (256 frames each).
SETTLE_YIELDS = 100
#: With MCX or currency alone on the feed's socket, nothing of any kind for this long is a pause: its
#: own pings are answered every 20 s, and it is closed when one is not within 20 s more.
FRAME_GAP_S = 45
#: Connected and claimed this long with no price for a key: the card says so (design 2.3).
NO_PRICES_MS = 60_000
FLUSH_MS = 1_000
SEEN_EVERY_MS = 10_000
CLAIM_RENEW_S = 600.0
CLAIM_RETRY_S = (2.0, 5.0, 10.0, 30.0, 60.0)
#: A fire whose record failed is looked up, or recorded again, after each of these waits.
RECORD_RETRY_S = (0.5, 1.0, 2.0)
#: A delivery still pending this long after its event when the service starts is not sent.
LATE_MS = 5 * 60_000
STOP_FLUSH_S = 5.0
#: A minute of a list alert's window (its ``digest_min``), in seconds; the tests shorten it.
DIGEST_MINUTE_S = 60.0
PUSH_FLUSH_S = 1.0
#: How often the history's job looks for an instrument to read (it reads from 09:05).
DAILY_CHECK_S = 20.0
#: Notes whose card follows at once: a kind of its own module starts or stops waiting.
WAITS = frozenset(code for module in MODULES.values() for code in module.NOTES) | {READY}
#: How long after a failed or empty read of OpenAlgo's master contract it is read again.
MASTER_RETRY_S = 300.0
RESTARTED = "The alert service restarted before it was sent; it is in the alert history"


def until_next_tick(now_ms: int, tick_s: float | None = None) -> float:
    """Seconds to the next whole tick of the clock job, so a candle is judged at its grace's
    end and not up to a second after it (review L11)."""
    tick = TICK_S if tick_s is None else tick_s
    step = max(1, round(tick * 1000))
    return (step - now_ms % step) / 1000


class MarketRuntime:
    """Market alerts in the alert service's loop. Dependencies come in so tests drive it."""

    def __init__(
        self,
        alerts: Settings,
        market: MarketSettings,
        *,
        owner_reader: Callable[[], Owner],
        pacer: Pacer,
        openalgo_db: Path | None = None,
        clock: Callable[[], datetime] | None = None,
        push_fernet: Fernet | None = None,
        members_fernet: Fernet | None = None,
        splits_fernet: Fernet | None = None,
        years_fernet: Fernet | None = None,
    ):
        self.settings, self.config = alerts, market
        #: Where list alerts read their lists' members (members.py): the sealed route when a key
        #: is given, a stub in tests, None while it is not wired (list alerts then wait).
        self.members: MembersSource | None = None
        self.members_fernet = members_fernet
        #: The portfolio's splits and bonuses (splits.py), read once the runtime has its client;
        #: None without a key: no price alert is stopped at one.
        self.splits: SplitsLink | None = None
        self.splits_fernet = splits_fernet
        #: NIFTY's and BANKNIFTY's own IV of the last year, from the screener's record (ivs.py, D9).
        self.years: IvYears | None = None
        self.years_fernet = years_fernet
        #: The one list-alert sync running (desk.py), cancelled with the jobs at a stop.
        self.group_task: asyncio.Task | None = None
        #: The key that seals pushes to OpenAlgo's owner room (M10.7); None: no app channel.
        self.push_fernet = push_fernet
        self.read_owner, self.pacer, self.openalgo_db = owner_reader, pacer, openalgo_db
        #: A replay (tests and the evening check only) runs on its ticks' own clock.
        self._replayed = TickClock() if market.replay and clock is None else None
        self.clock = clock or self._replayed or (lambda: datetime.now(IST))
        calendar = TradingCalendar(alerts.holidays_file, alerts.extra_days_file, logger=log)
        self.days = Days(calendar, market.market_days_file)
        self.book = Book(market.iv_unit)
        self.store: MarketStore | None = None
        self.link: FeedLink | None = None
        self.lane: MarketLane | None = None
        self.client: httpx.AsyncClient | None = None
        self.owner: Owner | None = None
        #: Called with each recorded fire for the app's owner room (M10.7); None until then.
        self.push: Callable | None = None
        self.pusher: Pusher | None = None
        #: The owner's desk listens here (desk.py): an alert that stopped or paused itself, with
        #: its reason, and every second, for the page's line (both pushed to the open apps).
        self.on_change: Callable[[int, str], None] | None = None
        self.on_second: Callable[[int], None] | None = None
        #: The page's line for a state push (the desk's), used to tell the apps to read again.
        self.on_engine: Callable[[int], dict] | None = None
        #: Time alerts whose card line moved on (sent, not sent, a new day, the expiry days read):
        #: the desk pushes their cards to the open apps at once (review L1).
        self.on_time: Callable[[list[int]], None] | None = None
        self.state, self.detail = "starting", ""
        self.stats = {"frames": 0, "judged": 0, "fires": 0}
        self._stop = asyncio.Event()
        #: The service asked to stop (stop()); not a stop market alerts made themselves.
        self._stopping = False
        #: Dropping the claims after market alerts turned themselves off (review L5).
        self._release: ReleasedClaims | None = None
        self._writer = ThreadPoolExecutor(1, thread_name_prefix="market-db")
        self._alerts: dict[int, spec.Alert] = {}
        self._channels: dict[int, dict | None] = {}
        self._prefs = {"telegram": True, "app": True}
        #: SUDARSHAN D13: the channel "On this phone" (alerts/phone.py), set by the service.
        self.phone = None
        #: Alert id -> its latest note (a candle not checked, a base changed) and when it came.
        self._notes: dict[int, tuple[engine.Reason, int]] = {}
        #: Each followed key's latest frame, as received while it was followed.
        self._last: dict[str, dict] = {}
        #: Each claimed key -> the moment the feed first answered a claim holding it: a snapshot
        #: frame received since then is current (review H1).
        self._claimed_at: dict[str, int] = {}
        self._to_seed: set[int] = set()
        self._tasks: set[asyncio.Task] = set()
        self._today: date | None = None
        self._sessions: dict = {}
        self._previous = 0
        #: MCX's and currency's, by session key, only of the alerts held: today's sessions, the ones
        #: before them (Market.befores), and whether one of those alerts is Active.
        self._grids: frozenset[str] = frozenset()
        self._others: dict = {}
        self._befores: dict[str, tuple[int, int]] = {}
        self._fno: frozenset[str] = frozenset()
        #: Underlying -> its expiry days (YYYYMMDD), from the last good read of the master.
        self._expiry: dict[str, frozenset[int]] | None = None
        #: The day of the last good read of the master, and whether it was at or after 09:00.
        self._master_read: tuple[date, bool] | None = None
        self._master_reading = False
        self._master_retry_at = 0.0
        self._health: Health | None = None
        self._feed_started: str | None = None
        self._joined: dict[str, int] = {}  # since when each kind of session had an alert (E82)
        self._pauses: list[Paused] = []
        self._down_since: int | None = None
        #: When the feed last became up (None while down): "no prices yet" needs it connected.
        self._up_since: int | None = None
        self._open: tuple[int, int, str] | None = None  # (row id, start, cause)
        self._told_open = False
        self._line_ids = 0
        self._checked_at = 0.0
        self._started: int | None = None
        self._flushed = self._seen = 0
        self._flight: asyncio.Future | None = None  # the flush whose outcome is not in yet
        self._pruned_on: date | None = None
        self._claims_wake = asyncio.Event()
        #: The earlier sessions' daily volumes for day's-volume alerts (history.py), read by the
        #: ``daily`` job: woken when an alert is set, and looked at every DAILY_CHECK_S.
        self.daily = Daily(self._read_daily, self.book.daily, self.book.set_daily)
        self._daily_wake = asyncio.Event()
        #: The candles before now, for the kinds that need them (warmup.py), read by the same job
        #: at the same pace: each morning, for an alert set later, and after a pause in checking.
        self.warmup = Warmup(self._read_candles, self.book.past, pace=self.daily.pace)
        #: The order alerts, whose stream tells a fill (follow_orders); None: not heard at all.
        self._orders = None
        #: The books behind the alerts on a position, read by the ``positions`` job.
        self.positions = PositionWatch(
            self._read_positions, self._now, self._orders_state, self._hours_of,
            changed=self._positions_changed, ended=self._position_ended, save=self._save_look,
        )  # fmt: skip
        #: The alerts whose card says that they stand past their level untold (Book.standing).
        self._standing: set[int] = set()
        #: The alerts that cannot be judged though the market is open, and what was told of them.
        self.unjudged = Unjudged()
        #: The option chains behind the put-call ratio and max pain alerts.
        self.chains = ChainWatch(self._option_rows, self._spawn)
        #: The same for the alerts on an index's own IV (D9): its month-end's options at the money.
        self.ivs = IvWatch(self._option_rows, self._spawn, self._iv_year, self._sessions_to)
        #: Held while the claims are put at the feed, and by an owner's change from its claim to
        #: its place in the Book, so a renewal never drops a key being added (desk.py).
        self._claims_lock = asyncio.Lock()
        #: (event id, channel) -> a future its answer resolves (the Settings sheet's test).
        self._waiters: dict[tuple[int, str], asyncio.Future] = {}
        self._throttle = Throttle(300.0)
        self.market = Market(0, {})

    # ---- lifecycle -------------------------------------------------------------------------
    async def run(self) -> None:
        """Until stop(); never raises: a failure turns market alerts off, order alerts go on.
        Off by themselves, they drop their claims at the feed before returning (review L5)."""
        try:
            if await self._open_store():
                await self._serve()
        except Exception:
            log.exception("market alerts stopped unexpectedly; order alerts carry on")
            self._set_state("off", words.STOPPED_UNEXPECTEDLY)
        finally:
            if self.link is not None:  # however the run ended, a cancel too (review L7)
                self.link.close()
            if self.store is not None:
                with contextlib.suppress(Exception):
                    await self._db(self.store.close)
            await asyncio.to_thread(self._writer.shutdown, True)
        if self.state == "off" and not self._stopping:  # nothing watches their keys now
            self._release = ReleasedClaims(self.config.feed_url)
            try:
                await self._release.run()
            except Exception:
                log.exception("market alerts' keys could not be dropped at the price feed")

    def stop(self, reason: str = "stop requested") -> None:
        """The service stops: the run ends, and so does a drop of the claims under way."""
        self._stopping = True
        if self._release is not None:
            self._release.stop(reason)
        self._end(reason)

    def _end(self, reason: str) -> None:
        if not self._stop.is_set():
            log.info("market alerts stopping: %s", reason)
            self._stop.set()

    async def _open_store(self) -> bool:
        path = self.settings.state_dir / DB_FILENAME
        try:
            self.store = await self._db(MarketStore, path, (OWNER,), self.config.keep_days)
        except StoreError as exc:  # its words for the owner; the cause only in the journal
            log.error("%s (%s)", exc, exc.cause)
            self._set_state("off", str(exc))
            return False
        except Exception as exc:  # SchemaTooNew: its own words
            log.error("%s", exc)
            self._set_state("off", str(exc))
            return False
        return True

    async def _serve(self) -> None:
        now = self._started = self._now()
        if removed := await self._db(self.store.prune, now):
            log.info("forgot %d market alert records older than %d days and from before the "
                     "financial year still held", removed, self.store.keep_days)  # fmt: skip
        rows, states, looks = (
            await self._db(self.store.alerts, OWNER),
            await self._db(self.store.states, OWNER),
            await self._db(self.store.looks, OWNER),
        )
        self._prefs = await self._db(self.store.prefs, OWNER)
        self.unjudged.days, self.unjudged.owed = await self._db(self.store.unjudged, OWNER)
        for row in rows:
            self._load(row, states.get(row["id"]), looks.get(row["id"]))
        self._roll(now, force=True)
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            self.client = client
            if self.members is None and self.members_fernet is not None:
                self.members = OpenAlgoMembers(self.settings.openalgo_url, client,
                                               self.members_fernet)  # fmt: skip
            if self.splits_fernet is not None:
                self.splits = SplitsLink(self.config.portfolio_url, client, self.splits_fernet)
            if self.years_fernet is not None:
                self.years = IvYears(self.config.screener_url, client, self.years_fernet)
            telegram = OpenAlgoTelegram(
                self.settings.openalgo_url, client, self._owner, self._reload_owner
            )
            self.lane = MarketLane(telegram.send_with_reason, self.clock, self.pacer,
                                   self._delivered, opening=telegram.opening)  # fmt: skip
            sender = asyncio.create_task(self._guard("telegram", self.lane.run()),
                                         name="market alerts: Telegram")  # fmt: skip
            pushing = None
            if self.push_fernet is not None:  # M10.7: the app's owner room
                self.pusher = Pusher(self.settings.openalgo_url, client, self.push_fernet,
                                     self._shown, self._not_pushed, self._resync)  # fmt: skip
                self.push = self._push_fire
                pushing = asyncio.create_task(self._guard("push", self.pusher.run()),
                                              name="market alerts: app push")  # fmt: skip
            jobs: list[asyncio.Task] = []
            try:
                await self._resend_pending(now)
                await self._restore_pauses(now)
                await self._service_pause(now)
                self.link = FeedLink(self.config.feed_zmq, self.config.feed_url, client)
                self._set_state("running", f"{len(self.book.alerts())} alerts checking")
                for name, job in (("ticks", self._frames()), ("clock", self._ticks()),
                                  ("claims", self._claims()), ("daily", self._daily()),
                                  ("positions", self.positions.run())):  # fmt: skip
                    jobs.append(asyncio.create_task(self._guard(name, job),
                                                    name=f"market alerts: {name}"))  # fmt: skip
                await self._stop.wait()
            finally:
                # A cancel can be lost inside httpx (sudarshan/tasks.py): sent again until each
                # task has ended, or the stop would wait for ever.
                try:
                    await cancel_and_wait(*jobs, self.group_task)
                    await self._shutdown()  # Telegram's queue goes while its sender still runs
                finally:
                    await cancel_and_wait(sender, pushing)

    async def _guard(self, name: str, job) -> None:
        """A job that fails stops market alerts in words; order alerts carry on."""
        try:
            await job
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("market alerts' %s job failed; market alerts stop", name)
            self._set_state("off", words.STOPPED_UNEXPECTEDLY)
            self._end(f"the {name} job failed")

    async def _shutdown(self) -> None:
        """A clean stop: the Book flushed, the pause closed, Telegram's queue sent (A7.n)."""
        now = self._now()
        with contextlib.suppress(StoreError):
            await self._flush(now, wait=True)
            self._close_pause(now)
            await self._db(self.store.set_seen, OWNER, now)
        pending = [task for task in self._tasks if not task.done()]
        if pending:
            await asyncio.wait(pending, timeout=STOP_FLUSH_S)
        if self.lane is not None and (left := await self.lane.flush(STOP_FLUSH_S)):
            log.warning("%d market alerts were not sent to Telegram before stopping", left)
        if self.pusher is not None and (left := await self.pusher.flush(PUSH_FLUSH_S)):
            log.info("%d market alert pushes to the app were left at the stop", left)
        if self.state != "off":
            self._set_state("stopped")

    # ---- alerts ----------------------------------------------------------------------------
    def _load(self, row: dict, state: engine.State | None, look=None) -> None:
        try:
            alert = spec.Alert.of(row)
        except Exception:  # a row this release cannot read: skipped, never the service
            log.exception("market alert %s could not be read; it is not checked", row.get("id"))
            return
        self._alerts[alert.id], self._channels[alert.id] = alert, row.get("channels")
        self.book.put(alert, state)
        if alert.status == "active":
            self._to_seed.add(alert.id)
        self._follow(alert, look)

    def _follow(self, alert: spec.Alert, look=None) -> None:
        """What an Active alert needs besides its own key: its position in the books, from ``look``
        (held.Look) on, or its index's options, from the strikes its state holds."""
        active = alert.status == "active"
        if active and alert.kind == position.NAME:
            self.positions.put(alert, look)
        else:
            self.positions.drop(alert.id)
        watch = self.ivs if alert.kind == chain.IV_KIND else self.chains
        if active and alert.cond.source == chain.SOURCE:
            seen = getattr(self.book.state(alert.id), "derived", None)
            watch.put(alert, seen if seen.__class__ is chain.Seen else None)
            (self.chains if watch is self.ivs else self.ivs).drop(
                alert.id
            )  # an edit changed its kind
        else:
            self._let_go(alert.id)
        self._follow_options()

    def _let_go(self, alert_id: int) -> None:
        for watch in (self.chains, self.ivs):
            watch.drop(alert_id)

    # ---- the owner's changes, from the local API (desk.py, review A7.m) --------------------------
    def owner_put(
        self, row: dict, *, reset: bool = False, resume: bool = False, look=None
    ) -> spec.Alert:
        """An owner's change the store has accepted, into the Book: its state starts again when
        the condition changed (``reset``), resumes on a resume or restart, and is kept otherwise.
        A new, reset or resumed Active alert takes its side from a current frame (``_seed``),
        through the claims job, which follows the change at once."""
        alert = spec.Alert.of(row)
        fresh = alert.id not in self._alerts
        state = None
        if reset:
            state = engine.State()
        elif resume:
            state = engine.resume(self.book.state(alert.id) or engine.State())
        self._alerts[alert.id], self._channels[alert.id] = alert, row.get("channels")
        self._notes.pop(alert.id, None)
        self.book.put(alert, state)
        if alert.status == "active" and (fresh or reset or resume):
            self._to_seed.add(alert.id)
        self._follow(alert, look)
        self._claims_wake.set()
        self._daily_wake.set()
        self._rebuild()
        return alert

    def owner_drop(self, alert_id: int) -> None:
        """A deleted alert leaves the Book at once, and its key the claims."""
        self.book.drop(alert_id)
        for kept in (self._alerts, self._channels, self._notes):
            kept.pop(alert_id, None)
        self.positions.drop(alert_id)
        self._let_go(alert_id)
        self._follow_options()
        self._to_seed.discard(alert_id)
        self._claims_wake.set()
        self._rebuild()

    def wake_claims(self) -> None:
        """Put the claims again now: a claim made for a change that was then refused goes."""
        self._claims_wake.set()

    @contextlib.asynccontextmanager
    async def claims_held(self, deadline: float | None = None):
        """No renewal puts the claims while an owner's change claims its key and takes its place
        in the Book, so the new key is never dropped and claimed again a moment later. With a
        ``deadline`` (loop time) the wait for the lock ends there with TimeoutError, and nothing
        is held (review M1)."""
        async with asyncio.timeout_at(deadline):
            await self._claims_lock.acquire()
        try:
            yield
        finally:
            self._claims_lock.release()

    def use_prefs(self, prefs: dict[str, bool]) -> None:
        self._prefs = {"telegram": bool(prefs["telegram"]), "app": bool(prefs["app"])}

    def tell(self, event_id: int, text: str, at: int) -> asyncio.Future:
        """One line on Telegram through the market lane (the Settings sheet's test); the future
        is resolved with the lane's answer, once it is recorded."""
        waiter = self._waiter(event_id, "telegram")
        self.lane.add([Line(event_id, text, _at(at))])
        return waiter

    def push_test(self, event_id: int, at: int) -> asyncio.Future:
        """The test in the open apps (M10.7); the future is resolved with the push's answer."""
        waiter = self._waiter(event_id, "app")
        self.pusher.add(ALERT_EVENT, {
            "event_id": event_id, "alert_id": 0, "symbol": "", "exchange": "",
            "title": words.TEST_TITLE, "detail": words.TEST_DETAIL, "note": "",
            "at": _at(at).isoformat(timespec="seconds"), "at_ms": at, "found_later": False,
            "opening": False, "auction": False, "test": True,
        }, event_id)  # fmt: skip
        return waiter

    def tell_digest(self, event_id: int, text: str, at: int) -> None:
        """A screener digest's line through the market lane (12 a minute, fills first on the
        Pacer, the 5-minute age limit); its delivery is written as the lane answers."""
        self.lane.add([Line(event_id, text, _at(at), page="screener")])

    def push_digest(self, event_id: int, digest: dict, said: dict, at: int) -> None:
        """A screener digest to the open apps (M10.7): kind ``screener`` with a View link to the
        Screener page; the app's delivery is written as the push answers."""
        if self.pusher is None:
            return
        screen_id = digest.get("screen_id")
        self.pusher.add(ALERT_EVENT, {
            "event_id": event_id, "alert_id": 0, "symbol": "", "exchange": "",
            "kind": "screener", "screen_id": screen_id, "run_key": digest.get("run_key"),
            "link": f"/screener?screen={screen_id}" if isinstance(screen_id, int) else "/screener",
            "title": said["title"], "detail": said["detail"], "note": said["note"],
            "at": _at(at).isoformat(timespec="seconds"), "at_ms": at, "found_later": False,
            "opening": False, "auction": False, "test": False,
        }, event_id)  # fmt: skip

    def push_state(self, data: dict) -> None:
        """A change the open apps apply to their Alerts page (the desk builds it)."""
        if self.pusher is not None:
            self.pusher.add(STATE_EVENT, data)

    def forget_waiter(self, event_id: int) -> None:
        for channel in ("telegram", "app"):
            self._waiters.pop((event_id, channel), None)

    def _waiter(self, event_id: int, channel: str) -> asyncio.Future:
        waiter = asyncio.get_running_loop().create_future()
        self._waiters[(event_id, channel)] = waiter
        return waiter

    def _resolve(self, event_id: int, channel: str, status: str) -> None:
        waiter = self._waiters.pop((event_id, channel), None)
        if waiter is not None and not waiter.done():
            waiter.set_result(status)  # after its write: the writer runs in order

    # ---- what the owner's desk reads -----------------------------------------------------------
    @property
    def prefs(self) -> dict[str, bool]:
        return dict(self._prefs)

    def alert(self, alert_id: int) -> spec.Alert | None:
        """The alert as the runtime holds it now (its status follows the engine's own stops)."""
        return self._alerts.get(alert_id)

    @property
    def down_since(self) -> int | None:
        """Since when market alerts are not checking (the feed down, unheard or silent)."""
        return self._down_since

    def last_frame(self, key: str) -> dict | None:
        return self._last.get(key)

    def no_prices(self, key: str, now: int) -> bool:
        """The feed has been up for NO_PRICES_MS, the key was asked for that long ago, and not
        one price has come for it (design 2.3, review M7)."""
        if key in self._last or self._up_since is None or self._started is None:
            return False
        since = max(self._up_since, self._claimed_at.get(key, self._started))
        return now - since >= NO_PRICES_MS

    def session_open(self, alert: spec.Alert, now: int) -> bool:
        """Whether an Active alert should be judged now: its session is open and the feed is up."""
        cas = alert.key in self.market.auction
        cls = alert.segment + sessions.AUCTION if cas else alert.grid
        printed = cas and self.book.printed(alert.key, self.market.today)
        return (self._down_since is None
                and clock.status(self.market, cls, now, printed=printed) == clock.OK)  # fmt: skip

    def why_not(self, alert: spec.Alert, now: int) -> engine.Reason | None:
        """Why an alert whose session is open cannot be judged now, as its card says it; None while it
        can. What it waits for from the feed, its earlier candles or its position's books, a first
        price at all (design 2.3, review M7), or a bid or an ask (A7.i)."""
        if not says_why(alert) and self.book.waiting(alert.id) is not None:
            return self.book.waiting_reason(alert.id, now)
        if (unread := self.book.unread(alert, self.market)) is not None:
            code, detail = unread if unread.__class__ is Waiting else (unread, None)
            return engine.Reason(code, detail)
        if self.no_prices(alert.key, now):
            return engine.Reason(NO_PRICES, now)
        source = alert.cond.source
        if source in ("bid", "ask") and (self._last.get(alert.key) or {}).get(source) is None:
            return engine.Reason(NO_QUOTE, source)
        return None

    def note_of(self, alert_id: int) -> tuple[engine.Reason, int] | None:
        """The alert's latest note (a candle not checked, its base changed) and when it came."""
        return self._notes.get(alert_id)

    def now_ms(self) -> int:
        return self._now()

    async def write(self, fn, *args, **kwargs):
        """One market.db call on the writer thread, in order with the fires (review A7.k)."""
        return await self._db(fn, *args, **kwargs)

    def _channels_of(self, alert_id: int) -> dict[str, bool]:
        """Where a fire goes: the alert's own choice, else the settings (M10.14)."""
        own = self._channels.get(alert_id) or {}
        telegram = own.get("telegram", self._prefs["telegram"])
        channels = {"telegram": bool(telegram)}
        if self.push is not None:  # the app's room (M10.7)
            channels["app"] = bool(own.get("app", self._prefs["app"]))
        return channels

    # ---- the feed --------------------------------------------------------------------------
    async def _frames(self) -> None:
        while True:
            for topic, payload in await self.link.receive():
                now = self._now()
                if topic == HEALTH:
                    if (health := parse_health(payload, now)) is not None:
                        self._on_health(health, now)
                    continue
                frame = _frame(payload)
                if self._replayed is not None and frame is not None:
                    now = self._replay_step(frame)
                if frame is None:
                    self._throttle(
                        logging.WARNING, "junk", "The price feed sent a frame that is not JSON"
                    )
                    continue
                self.stats["frames"] += 1
                self._last[topic] = frame
                if self._to_seed:
                    self._seed_from(topic, frame)
                try:
                    result = self.book.on_tick(frame, now, self.market)
                    if result.check == "ok":
                        self.stats["judged"] += 1
                    if result.outcomes:
                        self._handle(result.outcomes, now)
                except Exception:  # one bad frame costs that frame, never the stream
                    # v0.25.0 review L3: at ERROR with its traceback, throttled (it was at debug)
                    self._throttle.exception("tick", "a price frame could not be judged")
            await asyncio.sleep(0)

    def _on_health(self, health: Health, now: int) -> None:
        """Used as it arrives: the exchange's status and the feed's state (A7.d)."""
        restarted = (
            self._health is not None
            and health.started_at is not None
            and health.started_at != self._feed_started
        )
        self._health, self._feed_started = health, health.started_at or self._feed_started
        if restarted:  # its claims are on disk, but claim again at once (design 2.3)
            log.info("the price feed restarted; claiming market alerts' instruments again")
            self._claims_wake.set()
        self._watch(now)
        self._rebuild()

    def _feed_up(self, now: int) -> tuple[bool, int | None]:
        """(up, the moment it went down if it is down)."""
        health = self._health
        if health is None:  # nothing heard yet: a pause only once health is overdue
            started = self._started
            return (started is not None and now - started <= HEALTH_MAX_AGE_MS), started
        heard = now - health.heard_at <= HEALTH_MAX_AGE_MS
        state = health.state == "connected" or (self.config.replay and health.state == "replay")
        if not heard:
            return False, health.heard_at
        quiet = self._quiet(now)
        if not (state and self._live(health)):
            return False, health.heard_at - int(health.frame_age_s * 1000) if quiet else None
        age, most = (health.frame_age_s, FRAME_GAP_S) if quiet else (health.message_age_s, GAP_S)
        if age is not None and age > most:  # silence on the whole socket (A7.e)
            return False, health.heard_at - int(age * 1000)
        return True, None

    def _quiet(self, now: int) -> bool:
        """Whether a silence of prices says nothing now: an alert on MCX or currency is held, and nothing
        of NSE's or BSE's trades. A thin contract may not trade for minutes; the feed then says when
        a frame of any kind last came, and a drop is dated back to it."""
        return (bool(self._others) and self._health is not None
                and self._health.frame_age_s is not None
                and not self._inside(now, list(self._sessions.values())))  # fmt: skip

    def _watch(self, now: int) -> None:
        """Open, close and tell pauses, as far as they fall inside today's sessions."""
        up, since = self._feed_up(now)
        if not up:
            if self._down_since is None:
                self._down_since = since if since is not None else now
            self._up_since = None
        else:
            self._down_since = None
            if self._up_since is None:
                self._up_since = now
        held = self._watched()
        watched = list(held.values())
        self._joined = {key: self._joined.get(key, now) for key in held}
        inside = self._inside(now, watched)
        if self._down_since is not None and inside and self._open is None:
            # Not before there was something to check in an open market (E82): the feed rests in the
            # evening, and the first alert on MCX there made a pause of the quiet since its close.
            asked = [
                max(s.start, self._joined[key]) for key, s in held.items() if self._inside(now, [s])
            ]
            start = max(self._down_since, min(asked))
            if start < max(s.end for s in watched):  # it began before the session ended
                self._open_pause(start, "feed")
        elif self._open is not None and (self._down_since is None or not inside):
            ends = [s.end for s in watched]
            self._close_pause(
                now if inside or not ends else max(self._open[1], min(now, max(ends)))
            )
        if self._open is not None and not self._told_open:
            _, start, cause = self._open
            if words.tells_pause(start, now, len(self.book.alerts())):
                self._told_open = True
                self._tell_line(words.pause_started(start, cause), now)

    def _replay_step(self, frame: dict) -> int:
        """A replay's time moves with its ticks, and its health is as fresh as they are."""
        self._replayed.see(frame.get("ts_recv"))
        now = self._now()
        self._roll(now)
        health = self._health
        if health is not None and health.state == "replay" and health.heard_at != now:
            self._health = dataclasses.replace(health, heard_at=now)
            self._rebuild()
        return now

    def _live(self, health: Health) -> bool:
        """Subscriptions live; a replay's health does not say so, and its ticks are all there is."""
        return health.live or (self.config.replay and health.state == "replay")

    def _watched(self) -> dict:
        """The sessions market alerts check now, by kind: those of the segments their Active alerts
        are in, a closing-auction stock's its own. A pause opens only inside one of them (review L3:
        with only cash alerts, the F&O session's 15:40 end made a 15:35 outage a told pause)."""
        auction = self.market.auction
        classes = {
            alert.segment + sessions.AUCTION if alert.key in auction else alert.grid
            for alert in self.book.alerts()
        }
        return {key: held for key, held in self._today_sessions().items() if key in classes}

    def _today_sessions(self) -> dict:
        """Every session of today an alert can be in."""
        return self._sessions if not self._others else self._sessions | self._others

    def in_session(self, now: int) -> bool:
        """Inside any of today's sessions: where a list's one-minute check is allowed. MCX's and
        currency's count while a list alert has a contract there."""
        if self._inside(now, list(self._sessions.values())):
            return True
        listed = {alert.grid for alert in self.book.alerts() if alert.group_id is not None}
        return self._inside(now, [s for grid, s in self._others.items() if grid in listed])

    def other_hours(self, day: date) -> list[tuple[int, int]] | None:
        """The sessions of MCX and currency on ``day`` with an Active alert, in IST minutes: how long
        the order alerts stay connected for them (alerts/window.py). None until the alerts are read."""
        if self.state == "starting":
            return None
        found = []
        for segment in {alert.segment for alert in self.book.alerts()} & evening.SEGMENTS:
            span = self.days.others.span(segment, day)
            if span is not None and (held := evening.longest(segment, day, span)) is not None:
                found.append(held)
        return found

    @staticmethod
    def _inside(now: int, watched: list) -> bool:
        return any(s.start <= now < s.end + ARRIVAL_GRACE_MS for s in watched)

    # ---- what the engine decided -------------------------------------------------------------
    def _handle(self, outcomes, now: int) -> None:
        timed_ids: list[int] = []
        for out in outcomes:
            alert = self._alerts.get(out.alert_id)
            if alert is None:
                continue
            if out.note is not None:
                self._notes[alert.id] = (out.note, now)
            if out.fire is not None:
                self._fire(alert, out, now)
            elif out.status is not None:
                reason = words.status_reason(out.reason)
                self._submit(self.store.set_status, OWNER, alert.id, out.status, reason, now,
                             version=alert.version, was=alert.status)  # fmt: skip
            if out.status is not None:
                log.info("market alert %d %s: %s", alert.id, out.status, out.reason.code)
                self._alerts[alert.id] = dataclasses.replace(alert, status=out.status)
                self.positions.drop(alert.id)
                self._let_go(alert.id)
                self._follow_options()
                self._claims_wake.set()
                self._rebuild()
                if self.on_change is not None:  # the open apps' cards (M10.7)
                    self.on_change(alert.id, words.status_reason(out.reason))
                if out.reason.code == ADJUSTED:  # stopped without having fired: the owner is told
                    name = instrument(alert.symbol, self._today)
                    condition = lower(words.condition(alert))
                    self._tell_line(adjusted_line(name, condition, *out.reason.at), now)
            elif alert.cond.mode == spec.TIME and (
                out.fire is not None or (out.note is not None and out.note.code in timed.NOTES)
            ):
                timed_ids.append(alert.id)  # sent or not sent: its card names the next time
            elif out.note is not None and out.note.code in WAITS:
                timed_ids.append(alert.id)  # it waits for its earlier candles, or no longer
        self._time_moved(timed_ids)

    def _time_moved(self, alert_ids: list[int]) -> None:
        """Time alerts whose card line moved on: the desk pushes their cards (review L1)."""
        if alert_ids and self.on_time is not None:
            self.on_time(alert_ids)

    def _time_ids(self, *, expiry: bool = False) -> list[int]:
        """The Active time alerts; ``expiry``: only those on an underlying's expiry days."""
        return [
            alert.id for alert in self.book.alerts()
            if alert.cond.mode == spec.TIME and (
                not expiry or (alert.params.get("days") == "expiry" and alert.expiry is None))
        ]  # fmt: skip

    def _fire(self, alert: spec.Alert, out: engine.Outcome, now: int) -> None:
        fire, today, feed = out.fire, self._today, self.market.feed
        title, detail = words.describe(alert, fire, today, feed)
        line = words.line(alert, fire, today, feed)
        reason = words.status_reason(out.reason) if out.status else ""
        channels = self._channels_of(alert.id)
        record = (self.store.record_fire, OWNER, fire, out.state)
        value, level = words.amounts(alert, fire)
        if alert.kind == "time":  # no level; no value when its figures were withheld
            value, level = ("" if fire.blind else value), ""
        options = {"title": title, "detail": detail, "note": alert.note, "line": line,
                   "value": value, "level": level, "channels": channels,
                   "status": out.status, "status_reason": reason}  # fmt: skip
        future = self._submit(*record, **options)  # in the order decided: before any flush
        self._spawn(self._tell(future, record, options, alert, fire, line, channels))

    async def _tell(self, future, record, options, alert, fire, line, channels) -> None:
        try:
            event_id = await future
        except NotFound:  # deleted between the decision and its record: never told
            log.info("market alert %d fired as it was deleted; it is not told", alert.id)
            return
        except StoreError as exc:
            log.error("a market alert's fire could not be recorded (%s); checking", exc.cause)
            recovered = await self._recover(record, options, fire)
            if recovered is None:  # told before (its claim is recorded)
                return
            event_id, channels = recovered
        if event_id is None:  # told before (its claim is recorded)
            return
        self.stats["fires"] += 1
        log.info("market alert %d fired: %s", alert.id, line)
        if self.push is not None and channels.get("app"):
            self.push(event_id, alert, fire, options)
        if channels.get("telegram"):
            group = await self._digest_of(alert)
            self.lane.add([Line(event_id, line, _at(fire.at), group)])
        if self.phone is not None and any(channels.values()):  # SUDARSHAN D13
            self.phone.market(alert, fire, options)

    async def _digest_of(self, alert: spec.Alert | None) -> Group | None:
        """The list alert a fire belongs to when its lines go as "the first at once, those that
        follow in one message" (lane.py), read as it is now: its name, its check, its window.
        None for one symbol's alert, for "each alert at once", and when it cannot be read: the
        line then goes at once, never not at all."""
        if alert is None or alert.group_id is None:
            return None
        try:
            group = await self._db(self.store.group, OWNER, alert.group_id)
        except StoreError as exc:
            log.warning("list alert group %d could not be read (%s); its line goes by itself",
                        alert.group_id, exc.cause)  # fmt: skip
            return None
        if group is None or group["delivery"] != FIRST_THEN_DIGEST:
            return None
        title = words.group_title(group["name"], group["kind"], group["params"])
        return Group(group["id"], title, group["digest_min"] * DIGEST_MINUTE_S)

    async def _recover(self, record, options, fire) -> tuple[int, dict[str, bool]] | None:
        """After a failed write: (event id, the channels still to tell) of the claim's record if
        it committed after all, each channel whose delivery is still pending; else the fire
        recorded again, its state left to the Book's flush, which has the newer one; a negative
        id when it never could be (told, never twice); None when there is nothing to tell
        (review L9: a committed fire with Telegram off skipped its app push too, and a fire
        recorded again wrote its older state over a newer one)."""
        channels = options["channels"]
        for delay in RECORD_RETRY_S:
            await asyncio.sleep(delay)
            try:
                event = await self._db(self.store.event_by_claim, OWNER, fire.claim)
                if event is not None:
                    pending = {name: delivery.get("status") == "pending"
                               for name, delivery in event["deliveries"].items()}  # fmt: skip
                    return (event["id"], pending) if any(pending.values()) else None
                fn, principal, _, _ = record
                event_id = await self._db(fn, principal, fire, None, **options)
                return (event_id, channels) if event_id is not None else None
            except NotFound:
                return None
            except StoreError:
                continue
        log.error("a market alert's fire could not be recorded; it is sent without a record")
        return self._next_line_id(), channels

    def _delivered(self, ids: list[int], status: str, reason: str) -> None:
        """The market lane's answer for each message's fires (M10.5), with the messages that
        carried each (alerts report L7: the record's attempts stayed 0)."""
        now = self._now()
        lane = self.lane
        for event_id in ids:
            if event_id >= 0:
                tries = lane.attempts(event_id) if lane is not None else None
                self._submit(self.store.set_delivery, OWNER, event_id, "telegram", status, reason,
                             now, tries)  # fmt: skip
            self._resolve(event_id, "telegram", status)
        self._push_settled([event_id for event_id in ids if event_id >= 0], "telegram")

    def _push_settled(self, ids: list[int], channel: str) -> None:
        """Deliveries that left pending, to the open apps' History, as market.db holds them: read
        on the writer after their writes, so in order (contract v3). Never retried."""
        if self.pusher is None or not ids:
            return
        read = self._submit(self.store.deliveries, OWNER, ids)
        read.add_done_callback(lambda done: self._settled(done, channel))

    def _settled(self, done: asyncio.Future, channel: str) -> None:
        if done.cancelled() or done.exception() is not None or self.pusher is None:
            return
        for event_id, found in done.result().items():
            delivery = found.get(channel)
            if delivery is not None and delivery["status"] != "pending":
                self.pusher.add(DELIVERY_EVENT, {"event_id": event_id, "channel": channel,
                                                 "delivery": delivery})  # fmt: skip

    def _push_fire(self, event_id: int, alert: spec.Alert, fire: engine.Fire, said: dict) -> None:
        """A recorded fire to the open apps (M10.7): the toast's words as the event keeps them
        (``said``, the record's options), and its marks."""
        data = {
            "event_id": event_id if event_id >= 0 else None, "alert_id": alert.id, "symbol": alert.symbol,
            "exchange": alert.exchange, "title": said["title"], "detail": said["detail"],
            "note": said["note"],
            "at": _at(fire.at).isoformat(timespec="seconds"), "at_ms": fire.at,
            "found_later": fire.found_later is not None, "opening": fire.opening,
            "auction": fire.auction, "test": False,
        }  # fmt: skip
        if alert.cond.mode == spec.TIME:
            # The card's count as held now, never one more: its card push may come first (L1).
            state = self.book.state(alert.id)
            today = self.market.today
            data["fired_today"] = state.fires_session if state and state.session == today else 0
        self.pusher.add(ALERT_EVENT, data, event_id if event_id >= 0 else None)

    def _shown(self, ids: list[int], screens: int | None) -> None:
        """The app delivery of each fire a push carried: the screens it was shown on (M10.7)."""
        now = self._now()
        if screens:
            status, reason = "sent", shown(screens)
        else:
            status, reason = "not_sent", NONE_OPEN if screens == 0 else NOT_ANSWERED
        for event_id in ids:
            self._submit(self.store.set_delivery, OWNER, event_id, "app", status, reason, now)
            self._resolve(event_id, "app", status)

    def _not_pushed(self, ids: list[int]) -> None:
        """Fires whose push was dropped because too many waited: told in History as it was
        (review M2), not as OpenAlgo not answering."""
        now = self._now()
        for event_id in ids:
            self._submit(self.store.set_delivery, OWNER, event_id, "app", "not_sent", APP_FULL, now)
            self._resolve(event_id, "app", "not_sent")

    def _resync(self) -> dict | None:
        """The state push that follows a lost push: the page's line, and the order to read the
        page again."""
        if self.on_engine is None:
            return None
        now = self._now()
        return {"engine": self.on_engine(now), "alerts": [], "removed": [], "server_time": now}

    def _tell_line(self, text: str, at: int) -> None:
        """A line that is no fire (a pause): no record, so no delivery to write."""
        if self._prefs["telegram"]:
            self.lane.add([Line(self._next_line_id(), text, _at(at))])
            if self.phone is not None:  # SUDARSHAN D13
                self.phone.market_pause(text, at)

    def _next_line_id(self) -> int:
        self._line_ids -= 1
        return self._line_ids

    # ---- the clock ---------------------------------------------------------------------------
    async def _ticks(self) -> None:
        while True:
            now = self._now()
            self._roll(now)
            self._watch(now)
            await self._settle()  # frames within the grace are judged before a candle is (L11)
            self._step_chains(now)
            outcomes = self.book.on_clock(now, self.market)
            if outcomes:
                self._handle(outcomes, now)
            self._tell_unjudged(now)
            if self.on_second is not None:
                self.on_second(now)
            if now - self._flushed >= FLUSH_MS:
                await self._flush(now)
            if now - self._seen >= SEEN_EVERY_MS:
                self._seen = now
                self._submit(self.store.set_seen, OWNER, now)
            self._read_master(now)
            self._prune(now)
            await asyncio.sleep(until_next_tick(self._now()))

    def _tell_unjudged(self, now: int) -> None:
        """The alerts that have not been judged for long, and those judged again (unjudged.py)."""
        try:
            reasons, found = {}, {}
            for alert in self.book.alerts():
                if alert.cond.mode != spec.TIME and self.session_open(alert, now):
                    reason = reasons[alert.id] = self.why_not(alert, now)
                    found[alert.id] = reason and cause_of(alert.symbol, reason.code)
            active = {alert.id for alert in self.book.alerts()}
            for news in self.unjudged.step(now, self.market.today, found, active):
                owed = {} if news.again else self.unjudged.owed[news.cause]
                self._submit(self.store.set_unjudged, OWNER, news.cause,
                             self.unjudged.days[news.cause], owed)  # fmt: skip
                if not news.alerts:
                    continue
                held_up = [self._alerts[alert_id] for alert_id in news.alerts]
                names = list(dict.fromkeys(instrument(a.symbol, self._today) for a in held_up))
                if news.again:
                    line = words.judged_again(len(held_up), names, news.since, news.back)
                else:
                    why = reasons[news.alerts[0]]
                    line = words.not_judged(len(held_up), names, news.since, why)
                log.warning("%s", line)
                self._tell_line(line, now)
        except Exception:  # it costs these messages, never the judging
            self._throttle.exception("unjudged", "alerts not judged could not be counted")

    async def _settle(self) -> None:
        """Let the frames already waiting on the socket be judged before the clock judges a
        candle: under load the frames job may not have run since they arrived. Bounded."""
        for _ in range(SETTLE_YIELDS):
            if self.link is None or not self.link.waiting():
                return
            await asyncio.sleep(0)

    def _roll(self, now: int, force: bool = False) -> None:
        """Today's sessions, asked again at midnight and every 30 s (A7.c)."""
        today = datetime.fromtimestamp(now / 1000, IST).date()
        if not force and today == self._today and time.monotonic() - self._checked_at < 30:
            return
        self._checked_at = time.monotonic()
        found, previous = self.days.of(today)
        self._grids = self._grids_held()
        others = self._other_days(today)
        rolled = self._today is not None and today != self._today
        if today != self._today:
            if self._today is not None:
                self._day_summary()
            self._today, self._pauses = today, []
        elif (found, previous, others) == (self._sessions, self._previous,
                                           (self._others, self._befores)):  # fmt: skip
            return
        else:
            log.info("the trading calendar changed; today's sessions were read again")
        self._sessions, self._previous = found, previous
        self._others, self._befores = others
        self._rebuild()
        if rolled:  # a new day: each time alert's card names its time on another day (review L1)
            self._time_moved(self._time_ids())

    def others_health(self) -> dict | None:
        """/health's word on MCX and currency: how many alerts are Active there and which calendar
        they go by; None with none held."""
        if not self._grids or self._today is None:
            return None
        active = sum(1 for alert in self.book.alerts() if alert.segment in evening.SEGMENTS)
        return {"alerts_active": active, "calendar": self.days.others.note(self._today)}

    def _grids_held(self) -> frozenset[str]:
        """The session keys of the alerts held on MCX and currency, Paused and Stopped ones too: the
        page says of each when its market trades."""
        return frozenset(alert.grid for alert in self._alerts.values()
                         if alert.segment in evening.SEGMENTS)  # fmt: skip

    def _other_days(self, today: date) -> tuple[dict, dict[str, tuple[int, int]]]:
        """(their sessions today, the sessions before those) by session key; empty with none held."""
        found = {grid: self.days.other(grid, today) for grid in sorted(self._grids)}
        return ({grid: session for grid, session in found.items() if session is not None},
                {grid: self.days.before(grid, today) for grid in found})  # fmt: skip

    def _rebuild(self) -> None:
        """The Market as the runtime knows it now: what every judgement reads."""
        if self._today is not None and (grids := self._grids_held()) != self._grids:
            self._grids = grids  # the first alert there, or the last one gone
            self._others, self._befores = self._other_days(self._today)
        health = self._health
        feed = Feed(health.state, self._live(health), health.heard_at) if health else Feed()
        pauses = tuple(self._pauses)
        if self._open is not None:
            pauses += (Paused(self._open[1], None, self._open[2]),)
        auction = (
            cas_keys(self.book.alerts(), self._today, self._fno) if self._today else frozenset()
        )
        if auction != self.market.auction:  # a CAS key is claimed in full mode: its volume (X6i)
            self._claims_wake.set()
        self.market = Market(
            sessions.day_key(self._today) if self._today else 0,
            self._today_sessions(),
            self._previous,
            health.status if health else {},
            feed,
            pauses,
            self.config.replay,
            auction,
            NO_EXPIRIES if self._expiry is None else self._expiry,
            self.positions.table,
            self.chains.table,
            self.ivs.table,
            befores=self._befores,
        )

    def closes_by_auction(self, alert: spec.Alert) -> bool:
        """Whether ``alert``'s stock closes by auction today (a CAS key), as the Market will say
        once it is in the Book: the desk claims such a key in full mode before it saves."""
        return bool(self._today) and alert.key in cas_keys([alert], self._today, self._fno)

    @property
    def expiry_known(self) -> bool:
        """Whether the master contract has been read, so expiry days are known."""
        return self._expiry is not None

    def master_loaded(self, day: date) -> bool:
        """Whether ``day``'s master contract has been read at or after 09:00, once the day's login
        had downloaded it: the list alerts ask their lists again then, so a current-month future
        resolves against it (the morning build runs before, on the day's first tick)."""
        return self._master_read == (day, True)

    def _read_master(self, now: int) -> None:
        """The CAS keys' source (X6a): read at start, and again at or after 09:00, once the day's
        login has downloaded the master. Only a read that finds stock futures counts; a failed
        or empty one keeps the list there was and is tried again every 5 minutes (review M4: a
        start before 09:00 stood for the whole day, and an empty table read mid-download made
        every F&O stock an ordinary one until the close)."""
        if self.openalgo_db is None or self._today is None or self._master_reading:
            return
        moment = datetime.fromtimestamp(now / 1000, IST)
        after_nine = moment.hour * 60 + moment.minute >= MASTER_AT
        read = self._master_read
        if read is not None and read[0] == self._today and (read[1] or not after_nine):
            return
        if time.monotonic() < self._master_retry_at:
            return
        self._master_reading = True
        self._spawn(self._load_master(self._today, after_nine))

    async def _load_master(self, day: date, after_nine: bool) -> None:
        def read():  # one read of the contract list for both, kept or refused together
            return fno_stocks(self.openalgo_db), expiry_days(self.openalgo_db)

        try:
            found, expiries = await asyncio.to_thread(read)
        except MasterUnavailable:
            self._master_retry_at = time.monotonic() + MASTER_RETRY_S
            self._throttle(logging.WARNING, "master", "OpenAlgo's master contract could not be "
                           "read, or holds no stock futures yet; stocks keep the closing-auction "
                           "list and time alerts the expiry days they had, and it is read again "
                           "in 5 minutes")  # fmt: skip
            return
        finally:
            self._master_reading = False
        self._master_read, self._fno, self._expiry = (day, after_nine), found, expiries
        log.info("%d companies with stock futures close by auction today", len(found))
        self._rebuild()
        self._time_moved(self._time_ids(expiry=True))  # their next expiry day is known now

    async def _flush(self, now: int, wait: bool = False) -> None:
        """Save the states changed since the last flush. One flush is in flight at a time: the
        next waits until the last one's outcome is in (``_unsaved`` puts back what it could not
        save), or a failed flush's older states would be put back after a newer flush had saved
        the alert's later ones, and the next flush would write the older over the newer."""
        if self._flight is not None:
            if not wait:
                return  # asked again at the next tick: ``_flushed`` stays as it was
            await asyncio.wait([self._flight])  # _unsaved was added first: it has run
        self._flushed = now
        changed = self.book.changed()
        if not changed:
            return
        future = self._flight = self._submit(self.store.save_states, OWNER, changed, now)
        future.add_done_callback(lambda done: self._unsaved(done, changed))
        if wait:
            await future

    def _unsaved(self, done, changed) -> None:
        if self._flight is done:
            self._flight = None
        if not done.cancelled() and done.exception() is not None:
            self._throttle(logging.ERROR, "flush", "market alerts' state could not be saved: %s",
                           getattr(done.exception(), "cause", ""))  # fmt: skip
            self.book.restore(changed)

    def _prune(self, now: int) -> None:
        """Once a day, after the last session."""
        if self._pruned_on == self._today or not self._sessions:
            return
        if now >= max(s.end for s in self._sessions.values()) + 5 * 60_000:
            self._pruned_on = self._today
            self._submit(self.store.prune, now)

    # ---- claims ------------------------------------------------------------------------------
    async def _claims(self) -> None:
        """This service's keys at the feed: at start, on a change, after the feed restarts, and
        renewed every 10 minutes; the ZMQ topics follow at once."""
        failures = 0
        while True:
            self._claims_wake.clear()
            try:
                async with self._claims_lock:
                    keys = self.book.modes(full=self.market.auction)  # a CAS key's volume (X6i)
                    self.link.follow(keys)
                    self._last = {key: frame for key, frame in self._last.items() if key in keys}
                    answer = await self.link.put_claims(keys)
            except FeedRefused as exc:
                log.error("The price feed refused market alerts' instruments: %s", exc)
                if self.book.legs:  # without the options every other alert's key is still claimed
                    for watch in (self.chains, self.ivs):
                        watch.refuse(True)
                    self._follow_options()
            except FeedUnreachable:
                delay = CLAIM_RETRY_S[min(failures, len(CLAIM_RETRY_S) - 1)]
                failures += 1
                self._throttle(logging.WARNING, "feed", "The price feed is not answering; "
                               "market alerts ask again for their instruments")  # fmt: skip
                await self._sleep(delay)
                continue
            else:
                failures = 0
                now = self._now()
                self._claimed_at = {key: self._claimed_at.get(key, now) for key in keys}
                log.debug(
                    "claimed %d instruments (live: %s)", len(keys), answer.get("applied_live")
                )
                await self._first_figures()
            await self._seed()
            try:
                await asyncio.wait_for(self._claims_wake.wait(), CLAIM_RENEW_S)
            except TimeoutError:
                if self.chains.refused:  # ask for the options again
                    for watch in (self.chains, self.ivs):
                        watch.refuse(False)
                    self._follow_options()
            await asyncio.sleep(0.2)  # a burst of changes is one claim

    async def _daily(self) -> None:
        """Day's-volume alerts' earlier sessions (history.py): from 09:05 on a trading day, each
        instrument once a session, one call a second; at once for an alert set later."""
        while True:
            self._daily_wake.clear()
            await self._follow_splits()
            await self._read_years()
            today, held = self._today, self._today_sessions()
            if today is not None and held:
                moment, session = self.clock().astimezone(IST), sessions.day_key(today)
                if moment.date() == today:
                    alerts = [a for a in self.book.alerts() if a.grid in held]  # its market trades
                    done, failed = await self.daily.step(alerts, today, session, moment)
                    for _key, why in failed:
                        self._throttle(logging.WARNING, "daily", "The earlier sessions' volume "
                                       "could not be read from OpenAlgo (%s); day's-volume alerts "
                                       "wait and it is read again in 5 minutes", why)  # fmt: skip
                    if done:  # their cards stop saying "Waiting for the 20-day average"
                        self._time_moved([a.id for a in self.book.alerts() if a.key in done])
                    await self._warm_up()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._daily_wake.wait(), DAILY_CHECK_S)

    async def _read_years(self) -> None:
        """An index's own IV of the last year, once there is an alert on its rank (ivs.py)."""
        if self.years is None or not self.ivs.keys:
            return
        try:
            await self.years.refresh(self._now())
        except Exception:  # what is held stays; never the job's end
            log.exception("the IV of the last year could not be read")

    def _iv_year(self, symbol: str):
        return ownyear.YEAR_UNREAD if self.years is None else self.years.of(symbol)

    def _sessions_to(self, day: date, expiry: date) -> int:
        """Trading days after ``day`` up to ``expiry``, counted to a month and a half."""
        days = (date.fromordinal(n) for n in range(day.toordinal() + 1, expiry.toordinal() + 1))
        return sum(self.days.calendar.is_trading_day(each) for each in itertools.islice(days, 45))

    async def _follow_splits(self) -> None:
        """Price alerts set before a split or a bonus stop on its ex-date (splits.py): the reason on
        their cards, and one line on Telegram a share."""
        link = self.splits
        if link is None:
            return
        try:
            await link.refresh(self._now())
        except Exception:  # what is held stays; never the job's end
            log.exception("the splits and bonuses could not be read")
        if self._today is None or not link.splits:
            return
        now, today = self._now(), sessions.day_key(self._today)
        stopped: dict[Stopped, list[str]] = {}
        for alert in list(self._alerts.values()):
            split = split_since(alert, link.splits, today)
            if split is None:
                continue
            told = Stopped(instrument(alert.symbol, self._today), split)
            out = self.book.stop(alert.id, engine.Reason(SPLIT_CODE, told))
            if out is not None:
                self._handle([out], now)
                stopped.setdefault(told, []).append(lower(words.condition(alert)))
        for told, conditions in stopped.items():
            self._tell_line(split_line(told, conditions), now)

    async def _warm_up(self) -> None:
        """The candles before now that are due (warmup.py); the cards of the alerts that waited
        for them follow at once."""
        done, failed = await self.warmup.step(self.book.alerts, lambda: self.market, self._now)
        for _key, why in failed:
            self._throttle(logging.WARNING, "candles", "The earlier candles could not be read from "
                           "OpenAlgo (%s); the alerts that need them wait and it is read again in "
                           "a few minutes", why)  # fmt: skip
        if done:
            self._time_moved([i for key in done for i in self.book.candles_read(key)])

    async def _read_candles(self, alert: spec.Alert, minutes: int, count: int,
                            now: int) -> past.Read:  # fmt: skip
        owner, today = self._owner(), self._today
        if owner is None or self.client is None:
            raise Unreadable("OpenAlgo's API key could not be read")
        first = today - timedelta(days=past.days_back(minutes, count))
        session = self._today_sessions().get(alert.grid)
        begun = bool(minutes) and session is not None and now >= session.start
        last = today if begun else today - timedelta(days=1)
        found = await history_rows(self.client, self.settings.openalgo_url, owner.api_key,
                                   alert.symbol, alert.exchange, INTERVALS[minutes], first,
                                   last)  # fmt: skip
        previous, session_on = self._previous, None
        if alert.segment in evening.SEGMENTS:  # its own calendar, and its own day's hours
            previous = self.days.whole_before(alert.grid, today)
            session_on = lambda day: self.days.candles_on(alert.grid, day)  # noqa: E731
        return past.read_of(found, segment=alert.segment, minutes=minutes, count=count, today=today,
                            at=now, previous=previous, asked_from=first,
                            window_of=self.days.window, session_on=session_on)  # fmt: skip

    async def _read_daily(self, alert: spec.Alert, today: date) -> tuple[int, ...]:
        owner = self._owner()
        if owner is None or self.client is None:
            raise Unreadable("OpenAlgo's API key could not be read")
        return await read_history(self.client, self.settings.openalgo_url, owner.api_key,
                                  alert.symbol, alert.exchange, today)  # fmt: skip

    async def _seed(self) -> None:
        """New and resumed alerts take their side from a current frame (design 2.3): one this
        runtime received while it followed the key, or the feed's snapshot of the key taken
        after the key's claim was answered. The feed keeps a key's last tick for 30 days after
        it leaves the socket, and a side seeded from that tells a crossing the price made while
        nobody looked, such as a pause's (review H1). An alert with no current frame waits for
        its key's first one (``_seed_from``), which after a subscribe is the price now."""
        pending = set(self._to_seed)  # one added while the snapshot is read waits (review L2)
        if not pending:
            return
        wanted = {self._alerts[i].key for i in pending if i in self._alerts}
        missing = sorted(key for key in wanted if key not in self._last)
        snapshot: dict[str, dict] = {}
        if missing:
            with contextlib.suppress(FeedUnreachable, FeedRefused):
                snapshot = await self.link.snapshot(missing)
        for alert_id in sorted(pending):
            alert = self._alerts.get(alert_id)
            if alert is None:
                self._to_seed.discard(alert_id)
                continue
            frame = self._last.get(alert.key)
            if frame is None and self._current(alert.key, snapshot.get(alert.key)):
                frame = snapshot[alert.key]
            if frame is not None:
                self.book.seed(alert_id, frame, self.market)
                self._to_seed.discard(alert_id)

    def _current(self, key: str, frame: dict | None) -> bool:
        """A snapshot frame the feed received after this key's claim was answered."""
        claimed = self._claimed_at.get(key)
        recv = frame.get("ts_recv") if isinstance(frame, dict) else None
        return claimed is not None and isinstance(recv, int) and recv >= claimed

    def _seed_from(self, key: str, frame: dict) -> None:
        """An alert still waiting for a current frame takes its side from its key's first one,
        before that frame is judged (so it never fires on it)."""
        for alert_id in [i for i in self._to_seed if getattr(self._alerts.get(i), "key", None)
                         == key]:  # fmt: skip
            self.book.seed(alert_id, frame, self.market)
            self._to_seed.discard(alert_id)

    # ---- option chains (chains.py) -------------------------------------------------------------
    def _option_rows(self, symbol: str) -> list[dict]:
        if self.openalgo_db is None:
            raise MasterUnavailable("OpenAlgo's database is not known")
        return option_rows(self.openalgo_db, symbol, chain.UNDERLYINGS[symbol])

    def _follow_options(self) -> None:
        """The options of the chains followed now are claimed beside the alerts' own keys."""
        legs = self.chains.legs | self.ivs.legs
        if self.book.legs != legs:
            self.book.legs = legs
            self._claims_wake.set()

    async def _first_figures(self) -> None:
        """An option the feed followed before for another service may not change for a while: its
        last frame is taken from the feed's snapshot, and counts only while it is fresh as any."""
        missing = sorted(key for key in self.book.legs if key not in self._last)
        if not missing:
            return
        with contextlib.suppress(FeedUnreachable, FeedRefused):
            for key, frame in (await self.link.snapshot(missing)).items():
                if key in self.book.legs:
                    self._last.setdefault(key, frame)

    def _step_chains(self, now: int) -> None:
        """Every second: each followed chain's figures as they stand, judged for the alerts on it.
        Not while the price feed is away: the cards say so, and an option counts again once it has
        sent a frame since."""
        watches = [watch for watch in (self.chains, self.ivs) if watch.keys]
        if not watches or self._down_since is not None:
            return
        try:
            since = max((p.start for p in self._pauses if p.cause == "feed"), default=0)
            for watch in watches:
                watch.step(now, self._sessions, self._last, since)
            self._follow_options()
            for key in dict.fromkeys(key for watch in watches for key in watch.keys):
                frame = {"key": key, "ts_recv": now, chain.SOURCE: True}
                result = self.book.on_tick(frame, now, self.market)
                if result.outcomes:
                    self._handle(result.outcomes, now)
            standing = {alert.id for alert in self.book.alerts()
                        if self.book.standing(alert) is not None}  # fmt: skip
            changed, self._standing = standing ^ self._standing, standing
            self._time_moved(sorted(changed))  # their cards say it, or no longer
        except Exception:  # it costs the alerts on a chain, never the others
            for watch in watches:
                watch.fail()
            self._throttle.exception("chain", "the option chains could not be judged")

    # ---- positions (positions.py) --------------------------------------------------------------
    def follow_orders(self, service) -> None:
        """The order alerts beside these: ``service.state`` says whether their stream is up, and
        ``service.on_order`` hands on each order update of the owner's as it comes."""
        self._orders, service.on_order = service, self.positions.heard

    def _orders_state(self) -> str:
        state = OFF if self._orders is None else self._orders.state
        return state if state == OFF else UP if state == "connected" else DOWN

    async def _read_positions(self, full: bool):
        owner = self._owner()
        if owner is None or self.client is None:
            raise BookUnavailable("OpenAlgo's API key could not be read")
        return await read_books(self.client, self.settings.openalgo_url, owner.api_key, full)

    def _hours_of(self, alerts: list[spec.Alert]) -> list[tuple[int, int]]:
        found = {alert.segment for alert in alerts} & self._sessions.keys()
        return [(self._sessions[segment].start, self._sessions[segment].end) for segment in found]

    def _positions_changed(self, alert_ids: list[int]) -> None:
        """The books were read, or say nothing for now: the engine judges on it from here, on the last
        trade first (after the owner's own fill in a quiet contract no other may come for minutes),
        and the cards of these alerts follow."""
        self._rebuild()
        now = self._now()
        for alert_id in alert_ids:
            alert = self._alerts.get(alert_id)
            frame = self._last.get(alert.key) if alert is not None else None
            if frame is None or self._down_since is not None:
                continue
            try:
                if outcomes := self.book.again(alert_id, frame, now, self.market):
                    self._handle(outcomes, now)
            except (
                Exception
            ):  # as a frame's: it costs this one look, never the reading of the books
                self._throttle.exception(
                    "again", "a position could not be judged on its last trade"
                )
        self._time_moved(alert_ids)

    def _save_look(self, alert_id: int, look) -> None:
        self._submit(self.store.save_look, OWNER, alert_id, look, self._now())

    def _position_ended(self, alert: spec.Alert, end, was: int) -> None:
        """A position is no more: its alert stops, saying why; with something still held in its
        contract the owner is told, since he may count on it."""
        now, product = self._now(), alert.cond.extra[1]
        out = self.book.stop(alert.id, engine.Reason(end.code, (end, product, was)))
        if out is None:
            return
        self._handle([out], now)
        line = position.ended_line(instrument(alert.symbol, self._today), alert, end, was)
        if line:
            self._tell_line(line, now)

    # ---- pauses ------------------------------------------------------------------------------
    async def _restore_pauses(self, now: int) -> None:
        """Today's pauses, as the Book needs them after a restart (A7.f, review M6): a candle
        that held one is not judged at its close. A pause the previous run left open (it
        stopped while the feed was down) ends at the last moment that run was known running,
        market_seen, with its closing line; the service pause from there to now follows."""
        seen = await self._db(self.store.seen, OWNER)
        for pause_id, start, cause in await self._db(self.store.open_pauses, OWNER):
            end = max(start, seen or start)
            await self._db(self.store.close_pause, OWNER, pause_id, end)
            log.info("a pause left open by the last run: %s to %s", _hms(start), _hms(end))
            if words.tells_pause(start, end, len(self.book.alerts())):
                self._tell_line(words.pause_ended(start, end, cause), now)
        if held := self._today_sessions():
            since = min(s.start for s in held.values())
            self._pauses = list(await self._db(self.store.pauses, OWNER, since))
            self._rebuild()

    async def _service_pause(self, now: int) -> None:
        """From the last moment market alerts were known running to now (A7.f), inside the
        sessions their alerts are in."""
        seen = await self._db(self.store.seen, OWNER)
        self._joined = dict.fromkeys(self._watched(), 0)  # held before this start, so from its open
        watched = list(self._watched().values())
        if seen is None or now - seen <= GAP_S * 1000 or not watched:
            return
        start = max(seen, min(s.start for s in watched))
        end = min(now, max(s.end for s in watched))
        if end - start <= GAP_S * 1000:
            return
        pause_id = await self._db(self.store.open_pause, OWNER, start, "service")
        await self._db(self.store.close_pause, OWNER, pause_id, end)
        self._pauses.append(Paused(start, end, "service"))
        self._rebuild()
        if words.tells_pause(start, end, len(self.book.alerts())):
            self._tell_line(words.pause_ended(start, end, "service"), now)

    def _open_pause(self, start: int, cause: str) -> None:
        """Recorded at once on the writer thread; its row id is that call's result."""
        opened = self._writer.submit(self.store.open_pause, OWNER, start, cause)
        self._open, self._told_open = (opened, start, cause), False
        log.warning("market alerts paused since %s: %s", _hms(start), _CAUSES.get(cause, cause))
        self._rebuild()

    def _close_pause(self, end: int) -> asyncio.Future | None:
        if self._open is None:
            return None
        opened, start, cause = self._open
        self._open = None

        def close() -> None:  # on the writer thread, after the open (one thread, in order)
            if opened.exception() is None:
                self.store.close_pause(OWNER, opened.result(), end)

        closed = self._submit(close)
        self._pauses.append(Paused(start, end, cause))
        self._daily_wake.set()  # the candles made across it are read again (warmup.py)
        log.info("market alerts checking again: paused %s to %s", _hms(start), _hms(end))
        if self._told_open:
            self._tell_line(words.pause_ended(start, end, cause), end)
        self._rebuild()
        return closed

    async def _resend_pending(self, now: int) -> None:
        """Telegram lines a stop left pending: sent if fresh, else not sent (A7.o). A push to
        the app is never sent late: the app reads what it missed when it reconnects."""
        late = []
        for event in await self._db(self.store.pending, OWNER, "telegram"):
            if now - event["fired_at"] > LATE_MS:
                self._submit(self.store.set_delivery, OWNER, event["id"], "telegram",
                             "not_sent", RESTARTED, now)  # fmt: skip
                late.append(event["id"])
            else:
                group = await self._digest_of(self._alerts.get(event["alert_id"]))
                self.lane.add([Line(event["id"], event["line"], _at(event["fired_at"]), group)])
        self._push_settled(late, "telegram")  # the open apps' History shows it too (review L3)
        gone = []
        for event in await self._db(self.store.pending, OWNER, "app"):
            self._submit(self.store.set_delivery, OWNER, event["id"], "app", "not_sent",
                         RESTARTED, now)  # fmt: skip
            gone.append(event["id"])
        self._push_settled(gone, "app")

    # ---- small pieces ------------------------------------------------------------------------
    def _owner(self) -> Owner | None:
        if self.owner is None:
            self._reload_owner()
        return self.owner

    def _reload_owner(self) -> Owner | None:
        try:
            self.owner = self.read_owner()
        except OwnerError as exc:
            self._throttle(logging.WARNING, "owner", "market alerts cannot reach Telegram yet: %s",
                           exc.kind)  # fmt: skip
        except Exception:
            log.debug("reading the API key failed", exc_info=True)
        return self.owner

    def _submit(self, fn, *args, **kwargs) -> asyncio.Future:
        """Run one market.db call on the writer thread, after every call submitted before it."""
        return asyncio.wrap_future(self._writer.submit(fn, *args, **kwargs))

    async def _db(self, fn, *args, **kwargs):
        return await self._submit(fn, *args, **kwargs)

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _sleep(self, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stop.wait(), max(0.0, seconds))

    def _now(self) -> int:
        return int(self.clock().timestamp() * 1000)

    def _day_summary(self) -> None:
        sent = self.lane.stats if self.lane else {}
        log.info(
            "market alerts' day: %d frames, %d fires, %d messages, %d not sent",
            self.stats["frames"], self.stats["fires"], sent.get("messages", 0),
            sent.get("failed", 0) + sent.get("dropped", 0),
        )  # fmt: skip
        self.stats = dict.fromkeys(self.stats, 0)

    def _set_state(self, state: str, detail: str = "") -> None:
        if (state, detail) != (self.state, self.detail):
            log.info("market alerts %s%s", state, f" ({detail})" if detail else "")
            self.state, self.detail = state, detail


class ReleasedClaims:
    """Market alerts are off: the feed may still hold the keys an earlier run claimed (design 8),
    so they are dropped, asked again with growing waits until the feed answers."""

    WAITS_S = (0.0, 5.0, 30.0, 120.0, 600.0)

    def __init__(self, feed_url: str):
        self.feed_url = feed_url.rstrip("/")
        self._stop = asyncio.Event()

    def stop(self, reason: str = "") -> None:
        self._stop.set()

    async def run(self) -> None:
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            link = f"{self.feed_url}/claims/sudarshan-alerts"
            for wait in self.WAITS_S:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), wait)
                if self._stop.is_set():
                    return
                try:
                    answer = await client.delete(
                        link, timeout=5.0, headers=auth_headers("sudarshan-alerts")
                    )
                except httpx.HTTPError:
                    continue
                if answer.status_code == 200:
                    log.info("market alerts are off; the price feed no longer keeps their keys")
                    return


class TickClock:
    """A replay's clock: the newest frame's arrival time as it was recorded, so a recorded day
    is judged as it happened (the gate's freshness, its sessions, its candles)."""

    def __init__(self) -> None:
        self.ms: int | None = None

    def see(self, ts_recv) -> None:
        if isinstance(ts_recv, int) and (self.ms is None or ts_recv > self.ms):
            self.ms = ts_recv

    def __call__(self) -> datetime:
        if self.ms is None:
            return datetime.now(IST)
        return datetime.fromtimestamp(self.ms / 1000, IST)


#: A pause's cause, as the journal says it.
_CAUSES = {"feed": "the price feed is reconnecting or silent", "service": "not running"}


def _frame(payload: bytes) -> dict | None:
    try:
        frame = json.loads(payload)
    except ValueError:
        return None
    return frame if isinstance(frame, dict) else None


def _at(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, IST)


def _hms(ms: int) -> str:
    return _at(ms).strftime("%H:%M:%S")
