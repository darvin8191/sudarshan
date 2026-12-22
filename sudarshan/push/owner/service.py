"""The sudarshan-push process (D13): the owner's phone notifications, one asyncio loop.

* **Switched off** (``SUDARSHAN_PUSH`` not on, the default): no record is opened, no key is made,
  nothing is sent, and every request answers as off.
* **On**: the one listener (``api.py``) takes messages from the alerts and from OpenAlgo in its
  inbox and serves the page's ops. A message is claimed once in push.db, worded for a locked phone
  (``contract.shown``), folded when it is one of a burst (``policy.Folding``) and queued for each
  phone.
* **A phone has a lane of its own** (``Lane``): one task, its messages in order. A phone whose
  push service is slow or refusing holds back nobody else's, and nothing outside this process
  waits for any of it: the alerts and OpenAlgo have their answer once the message is queued.
* **At most once.** The claim is written before the message is queued. A send is tried again only
  when the push service said no, or was never connected to; one that ended without an answer may
  have arrived, so it is not repeated. Waiting messages are kept in memory only and are lost at a
  stop: Telegram is the sure channel, this one is the quick look.
* **Port taken**: an ERROR in plain words, tried again every minute; never another port. Exit
  status 2 is for a setting it cannot use.
* **Logs** carry states and counts only: never an address, a key, a title or a line.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx

from sudarshan.autologin.schedule import IST
from sudarshan.common.push_http import make_http
from sudarshan.push import (
    InvalidSubscription,
    Outcome,
    PushResult,
    PushSender,
    Subscription,
    Vapid,
    VapidKeyError,
)
from sudarshan.tasks import cancel_and_wait
from sudarshan.vault import PUSH_API_INFO, PUSH_INBOX_INFO, fernet_for

from . import contract as c
from . import keys as owner_keys
from . import policy
from .api import ApiError, PushApi
from .config import ConfigError, Settings, read_pepper, setup_logging
from .health import document
from .migrations import SchemaTooNew
from .store import DEFAULTS, Device, PushStore, StoreError, TooManyDevices, VersionConflict

log = logging.getLogger("sudarshan.push.owner")

PORT_RETRY_S = 60.0
#: Pauses after a push service that said no or could not be reached, by failures in a row.
HOLD_S = (2.0, 5.0, 15.0, 60.0, 300.0)
#: A push service may ask for a longer pause; no more than this is honoured.
HOLD_MAX_S = 3600.0
FAILING_AFTER = 3
#: Messages one phone's lane holds; past it the oldest is dropped.
WAITING_MAX = 50
#: Ids remembered in memory too, for a record that cannot be written.
SEEN_MAX = 2000
#: A message dated further ahead than this carries a wrong clock: it counts from now.
AHEAD_MS = 60_000
TIDY_S = 6 * 3600.0
STOP_WAIT_S = 3.0
LABEL_MAX = 40
UNNAMED = "A phone"
RETRY = (Outcome.SLOW_DOWN, Outcome.FAILING)
WARN_EVERY_S = 600.0


def open_store(settings: Settings) -> PushStore:
    return PushStore(settings.state_dir / c.DB_FILENAME)


class Lane:
    """One phone's queue and the one task that sends it, in order."""

    def __init__(self, service: Service, device: Device):
        self.service = service
        self.waiting: OrderedDict[str, policy.Message] = OrderedDict()
        self.use(device)
        self.busy = False
        self.hold_until = 0
        self.task: asyncio.Task | None = None
        self._wake = asyncio.Event()

    def use(self, device: Device) -> None:
        """The phone as the record has it now (raises InvalidSubscription for an address that no
        longer passes the check)."""
        self.subscription = Subscription(device.endpoint, device.p256dh, device.auth)
        self.device, self.failures, self.last_ok_ms = device, device.failures, device.last_ok_ms

    def __len__(self) -> int:
        return len(self.waiting) + int(self.busy)

    @property
    def failing(self) -> bool:
        return self.failures >= FAILING_AFTER

    def start(self) -> None:
        self.task = asyncio.create_task(self.run(), name="push: a phone's lane")

    def add(self, message: policy.Message) -> None:
        """Queue it; a waiting one with the same tag gives its place to the newer."""
        self.waiting[message.tag] = message
        while len(self.waiting) > WAITING_MAX:
            self.waiting.popitem(last=False)
            self.service.count("dropped")
        self._wake.set()

    def drop(self, unwanted: Callable[[policy.Message], bool]) -> None:
        for tag in [tag for tag, message in self.waiting.items() if unwanted(message)]:
            del self.waiting[tag]

    async def run(self) -> None:
        while True:
            now = self.service.clock()
            for tag in [t for t, m in self.waiting.items() if m.expires_ms <= now]:
                del self.waiting[tag]  # too late to be news: never sent as if it were
                self.service.count("late")
            ready = next((m for m in self.waiting.values() if m.not_before_ms <= now), None)
            if ready is None or self.hold_until > now:
                await self._until(self._next_look(now))
                continue
            del self.waiting[ready.tag]
            self.busy = True
            try:
                if not await self._send(ready):
                    return
            finally:
                self.busy = False

    def _next_look(self, now: int) -> int | None:
        """When something here may change by itself: a message due, the end of a pause, or a
        message's end. None: only when one is added."""
        if not self.waiting:
            return None
        ends = min(message.expires_ms for message in self.waiting.values())
        due = min(message.not_before_ms for message in self.waiting.values())
        return min(ends, max(due, self.hold_until, now + 10))

    async def _until(self, at: int | None) -> None:
        self._wake.clear()
        wait = None if at is None else max(0.01, (at - self.service.clock()) / 1000)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._wake.wait(), wait)

    async def _send(self, message: policy.Message) -> bool:
        """One push; False when this phone's subscription has ended and the lane with it."""
        ttl = max(0, (message.expires_ms - self.service.clock()) // 1000)
        result = await self.service.sender.send(
            self.subscription, message.body, ttl=ttl, urgency=message.urgency
        )
        if await self.settle(result, message.kind) is False:
            return False
        if result.outcome is Outcome.SENT:
            return True
        again = result.outcome in RETRY and (result.status is not None or not result.reached)
        # Not while a newer one has its place, and not if the owner turned its kind off meanwhile.
        if again and message.tag not in self.waiting and self.service.wants(message):
            self.waiting[message.tag] = message
            self.waiting.move_to_end(message.tag, last=False)
        else:
            self.service.count("not_sent")
        return True

    async def settle(self, result: PushResult, kind: str) -> bool:
        """What the answer means for this phone. False: its subscription has ended (it is
        forgotten here and in the record)."""
        service, now = self.service, self.service.clock()
        if result.outcome is Outcome.SENT:
            self.failures, self.hold_until, self.last_ok_ms = 0, 0, now
            service.count("sent")
            await service.record(service.store.reached, self.device.mark, kind, now)
            if kind in c.BY_NAME:
                service.last_sent[kind] = now
            return True
        if result.outcome is Outcome.GONE:
            service.count("ended")
            await service.forget(self.device.mark, cancel=False)
            return False
        if result.outcome is Outcome.TOO_LARGE:
            return True  # the message's fault, not the phone's
        self.failures += 1
        wait = (
            result.retry_after
            if result.retry_after
            else HOLD_S[min(self.failures, len(HOLD_S)) - 1]
        )
        self.hold_until = now + int(min(wait, HOLD_MAX_S) * 1000)
        if self.failures == FAILING_AFTER:
            log.warning("Phone notifications: %d messages in a row did not reach one phone: %s",
                        FAILING_AFTER, result.reason)  # fmt: skip
        await service.record(service.store.missed, self.device.mark)
        return True


class Service:
    """The process's state, and the desk the API serves."""

    def __init__(
        self,
        settings: Settings,
        keys: dict[str, Any],
        *,
        opener: Callable[[Settings], PushStore] = open_store,
        http: Callable[[], httpx.AsyncClient] = make_http,
        port_retry_s: float = PORT_RETRY_S,
    ):
        self.settings = settings
        self.api = PushApi(self, keys)
        self.handlers = {
            c.PUT: self.put,
            "state": self.state_op,
            "settings_set": self.settings_set,
            "device_put": self.device_put,
            "device_remove": self.device_remove,
            "test": self.test,
        }
        #: The clock every decision reads (epoch milliseconds); a test sets its own.
        self.clock: Callable[[], int] = lambda: int(time.time() * 1000)
        self.store: PushStore | None = None
        self.vapid: Vapid | None = None
        self.sender: PushSender | None = None
        self.lanes: dict[str, Lane] = {}
        self.prefs: dict[str, Any] = {**DEFAULTS, "kinds": dict(DEFAULTS["kinds"])}
        self.last_sent: dict[str, int] = {}
        self.removed: list[str] = []  # phones the owner took out of the list (their marks)
        self.folding = policy.Folding()
        #: Why it is off although the switch is on, in the owner's words.
        self.off_reason: str | None = None
        self.counts = dict.fromkeys(
            ("taken", "sent", "not_sent", "late", "repeat", "refused", "dropped", "ended"), 0
        )
        self._seen: OrderedDict[str, None] = OrderedDict()
        self._opener, self._http, self._retry_s = opener, http, port_retry_s
        self._client: httpx.AsyncClient | None = None
        self._stop = asyncio.Event()
        self._warned: dict[str, float] = {}
        self.state = "starting"

    # ---- what /health and the ops see ----------------------------------------------------------
    @property
    def on(self) -> bool:
        return self.settings.enabled and self.off_reason is None and self.sender is not None

    def off_message(self) -> str | None:
        """The sentence every op answers instead of its own, or None when it is on."""
        if not self.settings.enabled:
            return c.WORDS["off"]
        if self.off_reason is not None:
            return self.off_reason
        return None if self.sender is not None else c.WORDS["store_failed"]

    def health(self) -> dict[str, Any]:
        return document(self)

    def outcomes(self) -> dict[str, int]:
        return {k.value: v for k, v in self.sender.stats.items()} if self.sender else {}

    def count(self, what: str) -> None:
        self.counts[what] += 1

    def _set_state(self, state: str) -> None:
        if state != self.state:
            log.info("state %s -> %s", self.state, state)
            self.state = state

    def _warn(self, kind: str, message: str, *args: Any) -> None:
        now = time.monotonic()
        if now - self._warned.get(kind, -1e9) >= WARN_EVERY_S:
            self._warned[kind] = now
            log.warning(message, *args)

    # ---- life cycle ----------------------------------------------------------------------------
    def stop(self, reason: str = "stop") -> None:
        log.info("stopping (%s)", reason)
        self._stop.set()

    async def run(self) -> None:
        """Start, serve until ``stop``, and close everything that was opened, on every path."""
        tasks: list[asyncio.Task] = []
        try:
            if self.settings.enabled:
                await self._open()
            else:
                log.info("Phone notifications are switched off (%s): nothing is sent", c.SWITCH_ENV)
            tasks.append(asyncio.create_task(self._serve_api(), name="push: the local API"))
            if self.on:
                tasks.append(asyncio.create_task(self._tidy(), name="push: tidy"))
            await self._stop.wait()
        finally:
            self._set_state("stopping")
            await self.api.close()  # nothing new is taken in
            deadline = time.monotonic() + STOP_WAIT_S
            while any(lane.busy for lane in self.lanes.values()) and time.monotonic() < deadline:
                await asyncio.sleep(0.02)  # a push on its way is counted before the record closes
            left = sum(len(lane) for lane in self.lanes.values())
            if left:
                log.info("%d waiting phone notifications are not sent: Telegram has them", left)
            await cancel_and_wait(*tasks, *(lane.task for lane in self.lanes.values()))
            self.lanes.clear()
            self.sender = None
            client, self._client = self._client, None
            if client is not None:
                await client.aclose()
            store, self.store = self.store, None
            if store is not None:
                await asyncio.to_thread(store.close)
            log.info("stopped")

    async def _open(self) -> None:
        """The record, the key and a lane for each phone. One that cannot be used keeps phone
        notifications off with the owner's sentence; nothing else is affected."""
        try:
            self.store = await asyncio.to_thread(self._opener, self.settings)
        except (SchemaTooNew, StoreError) as exc:
            log.error("push.db cannot be used (%s): phone notifications stay off", exc.cause)
            self.off_reason = str(exc)
            return
        try:
            self.vapid, made = await asyncio.to_thread(
                owner_keys.load, self.settings.state_dir, self.settings.subject
            )
        except (VapidKeyError, OSError) as exc:
            log.error("The key that signs phone notifications cannot be used (%s): they stay off",
                      type(exc))  # fmt: skip
            self.off_reason = c.WORDS["key_failed"]
            return
        if made:
            log.info("A signing key of the owner's own was made for phone notifications")
        store = self.store
        try:
            if dropped := await store.call(store.drop_other_keys, self.vapid.public_key):
                log.info("%d phones set up with an older key were forgotten; each subscribes "
                         "again when the app is opened on it", dropped)  # fmt: skip
            self.prefs = await store.call(store.settings)
            self.last_sent = await store.call(store.last_sent)
            self.removed = await store.call(store.removed)
            devices = await store.call(store.devices)
        except StoreError as exc:
            log.error("push.db cannot be read (%s): phone notifications stay off", exc.cause)
            self.off_reason = c.WORDS["store_failed"]
            return
        self._client = self._http()
        self.sender = PushSender(self._client, self.vapid)
        for device in devices:
            await self._lane_for(device)
        log.info("Phone notifications are on: %d phones, %d kinds of message", len(self.lanes),
                 sum(1 for value in self.prefs["kinds"].values() if value))  # fmt: skip

    async def _serve_api(self) -> None:
        """Bind the port; while it is taken say so and try again every minute; then hold it."""
        port, told = self.settings.http_port, False
        while True:
            try:
                await self.api.start(port)
            except OSError as exc:
                if not told:
                    log.error(
                        "The phone notifications service cannot open its local API: port %d on "
                        "this server is taken (%s). Free the port: this service tries again "
                        "every minute. Telegram is not affected.", port, exc.strerror,
                    )  # fmt: skip
                    told = True
                self._set_state("port_taken")
                await asyncio.sleep(self._retry_s)
                continue
            self._set_state("running" if self.on else "off")
            return

    async def _tidy(self) -> None:
        while True:
            await self.record(self.store.prune, self.clock())
            await asyncio.sleep(TIDY_S)

    async def record(self, write: Callable[..., Any], *args: Any) -> Any:
        """One write to push.db; a record that refuses costs the line in it, never a message."""
        if self.store is None:  # stopping
            return None
        try:
            return await self.store.call(write, *args)
        except StoreError as exc:
            self._warn("store", "push.db could not be written (%s)", exc.cause)
            return None

    # ---- the phones ----------------------------------------------------------------------------
    async def _lane_for(self, device: Device) -> None:
        held = self.lanes.get(device.mark)
        try:
            if held is not None:
                held.use(device)
                return
            lane = Lane(self, device)
        except InvalidSubscription:  # kept by an older release under a rule that has changed
            await self.record(self.store.device_remove, device.mark)
            return
        self.lanes[device.mark] = lane
        lane.start()

    async def forget(self, mark: str, *, cancel: bool = True) -> None:
        """A phone removed, or whose subscription has ended: its lane and its row."""
        lane = self.lanes.pop(mark, None)
        await self.record(self.store.device_remove, mark)
        if lane is not None and cancel:
            await cancel_and_wait(lane.task)

    # ---- the inbox -----------------------------------------------------------------------------
    async def put(self, args: dict[str, Any], principal: str) -> dict[str, Any]:
        """Messages from the alerts or OpenAlgo. The answer comes once they are queued, never
        after a push; what is not wanted (its kind off, no phone, too old, seen before) is
        counted and let go."""
        raws = args.get("items")
        if not isinstance(raws, list) or len(raws) > c.PUT_MAX:
            raise ApiError(400, "bad_request", c.WORDS["bad_request"])
        now, wanted = self.clock(), []
        for raw in raws:
            item = c.Item.read(raw)
            if item is None:
                self.count("refused")
                self._warn(
                    "item", "a message from %s was not in a form that can be sent", principal
                )
                continue
            if not self.prefs["kinds"].get(item.kind) or not self.lanes:
                continue
            if item.at > now + AHEAD_MS:
                item = c.Item(**{**item.__dict__, "at": now})
            if policy.expiry_ms(item) <= now:
                self.count("late")
                continue
            wanted.append(item)
        taken = 0
        for item in await self._fresh(wanted, now):
            message = self.folding.take(item, now, self.prefs["hide"])
            for lane in self.lanes.values():
                lane.add(message)
            self.count("taken")
            taken += 1
        return {"taken": taken}

    def wants(self, message: policy.Message) -> bool:
        """Whether the switches still let a waiting message go: its kind on, and no detail in it
        that "Hide details" has since been turned on for."""
        on = self.prefs["kinds"].get(message.kind) is True
        return on and not (message.details and self.prefs["hide"])

    async def _fresh(self, items: list[c.Item], now: int) -> list[c.Item]:
        """The ones not seen before. The memory of this run stands in for a record that cannot be
        written: a full disk costs the once-only rule across a restart, not the message."""
        new = []
        for item in items:
            if item.id in self._seen:
                self.count("repeat")
                continue
            self._seen[item.id] = None
            new.append(item)
        while len(self._seen) > SEEN_MAX:
            self._seen.popitem(last=False)
        if not new:
            return []
        claimed = await self.record(self.store.claim, [(i.id, i.kind) for i in new], now)
        if claimed is None:
            return new
        for item in new:
            if item.id not in claimed:
                self.count("repeat")
        return [item for item in new if item.id in claimed]

    # ---- the page's ops ------------------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        """What the page shows: the public key, the switches, and the phones by their marks."""
        phones = []
        for lane in self.lanes.values():
            device = lane.device
            words = c.WORDS["failing"].format(count=lane.failures) if lane.failing else None
            phones.append({"mark": device.mark, "label": device.label, "added_ms": device.added_ms,
                           "seen_ms": device.seen_ms, "last_ok_ms": lane.last_ok_ms,
                           "words": words})  # fmt: skip
        return {
            "key": self.vapid.public_key,
            "kinds": [
                {"kind": k.name, "label": k.label, "what": k.what, "money": k.money,
                 "on": self.prefs["kinds"][k.name], "last_sent_ms": self.last_sent.get(k.name)}
                for k in c.KINDS
            ],
            "hide": self.prefs["hide"],
            "version": self.prefs["version"],
            "phones": sorted(phones, key=lambda phone: phone["added_ms"]),
            "removed": self.removed,
            "server_ms": self.clock(),
        }  # fmt: skip

    async def state_op(self, args: dict[str, Any], principal: str) -> dict[str, Any]:
        return self.snapshot()

    async def settings_set(self, args: dict[str, Any], principal: str) -> dict[str, Any]:
        version, kinds, hide = args.get("version"), args.get("kinds"), args.get("hide")
        readable = (
            isinstance(version, int) and not isinstance(version, bool)
            and (hide is None or isinstance(hide, bool))
            and (kinds is None or (isinstance(kinds, dict) and all(
                kind in c.BY_NAME and isinstance(value, bool) for kind, value in kinds.items())))
            and not (kinds is None and hide is None)
        )  # fmt: skip
        if not readable:
            raise ApiError(400, "bad_request", c.WORDS["bad_request"])
        try:
            after = await self.store.call(self.store.settings_set, version, kinds, hide)
        except VersionConflict as exc:
            raise ApiError(409, "version_conflict", str(exc)) from None
        except StoreError as exc:
            raise self._store_refused(exc) from None
        self.prefs = after
        for lane in self.lanes.values():  # what waits follows the switches as they are now
            lane.drop(lambda message: not self.wants(message))
        return self.snapshot()

    async def device_put(self, args: dict[str, Any], principal: str) -> dict[str, Any]:
        """This phone's subscription, as its browser holds it now: checked whole before it is
        kept, and only one made with this service's own key."""
        if args.get("key") != self.vapid.public_key:
            raise ApiError(400, "bad_request", c.WORDS["other_key"])
        try:
            checked = Subscription.from_json(args)
        except InvalidSubscription as exc:
            raise ApiError(400, "bad_request", str(exc)) from None
        replaces = args.get("replaces")
        if replaces is not None and not c.mark_ok(replaces):
            raise ApiError(400, "bad_request", c.WORDS["bad_request"])
        given = args["keys"]
        try:
            mark, new = await self.store.call(lambda: self.store.device_put(
                endpoint=checked.endpoint, p256dh=given["p256dh"], auth=given["auth"],
                made_with=self.vapid.public_key, now=self.clock(), replaces=replaces,
                label=c.text(args.get("label"), LABEL_MAX) or UNNAMED,
            ))  # fmt: skip
            devices = await self.store.call(self.store.devices)
            self.removed = await self.store.call(self.store.removed)
        except TooManyDevices as exc:
            raise ApiError(400, "bad_request", str(exc)) from None
        except StoreError as exc:
            raise self._store_refused(exc) from None
        if replaces and replaces != mark:
            lane = self.lanes.pop(replaces, None)
            if lane is not None:
                await cancel_and_wait(lane.task)
        device = next((d for d in devices if d.mark == mark), None)
        if device is not None:
            await self._lane_for(device)
        if new:
            log.info("A phone was added to the owner's notifications (%d now)", len(self.lanes))
        return self.snapshot()

    async def device_remove(self, args: dict[str, Any], principal: str) -> dict[str, Any]:
        """A phone taken out, from any device. One that is not there any more is no error."""
        mark = args.get("mark")
        if not c.mark_ok(mark):
            raise ApiError(400, "bad_request", c.WORDS["bad_request"])
        known = mark in self.lanes
        try:
            await self.store.call(self.store.device_remove, mark, self.clock())
            self.removed = await self.store.call(self.store.removed)
        except StoreError as exc:  # still in the record: say so, and keep it here too
            raise self._store_refused(exc) from None
        await self.forget(mark)
        if known:
            log.info("A phone was taken out of the owner's notifications (%d now)", len(self.lanes))
        return self.snapshot()

    async def test(self, args: dict[str, Any], principal: str) -> dict[str, Any]:
        """One message to the phone asking, at once and whatever its lane holds; the answer is
        the push service's own, in words."""
        mark, now = args.get("mark"), self.clock()
        if not c.mark_ok(mark):
            raise ApiError(400, "bad_request", c.WORDS["bad_request"])
        lane = self.lanes.get(mark)
        if lane is None:
            return {"sent": False, "at_ms": now, "words": c.WORDS["test_gone"], "gone": True}
        message = policy.test_message(now)
        result = await self.sender.send(
            lane.subscription, message.body, ttl=policy.TEST_KEEP_MS // 1000,
            urgency=message.urgency,
        )  # fmt: skip
        still = await lane.settle(result, c.TEST)
        if not still:
            await cancel_and_wait(lane.task)
            return {"sent": False, "at_ms": now, "words": c.WORDS["test_gone"], "gone": True}
        if result.outcome is Outcome.SENT:
            clock = datetime.fromtimestamp(now / 1000, IST).strftime("%H:%M:%S")
            words = c.WORDS["test_sent"].format(time=clock)
            return {"sent": True, "at_ms": now, "words": words, "gone": False}
        words = c.WORDS["test_failed"].format(reason=result.reason.rstrip("."))
        return {"sent": False, "at_ms": now, "words": words, "gone": False}

    def _store_refused(self, exc: StoreError) -> ApiError:
        self._warn("store", "push.db could not be written (%s)", exc.cause)
        return ApiError(500, "failed", c.WORDS["failed"])


async def _serve(service: Service) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, service.stop, f"signal {sig.name}")
    try:
        await service.run()
    finally:
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.remove_signal_handler(sig)


def keys_for(pepper: str) -> dict[str, Any]:
    """The seals this service opens, derived from OpenAlgo's pepper (sudarshan/vault/keys.py)."""
    return {"api": fernet_for(pepper, PUSH_API_INFO), "inbox": fernet_for(pepper, PUSH_INBOX_INFO)}


def main() -> int:
    setup_logging()
    try:
        settings = Settings.from_env()
        setup_logging(settings.log_level)
        keys = keys_for(read_pepper(settings.env_file, os.environ))
    except ConfigError as exc:
        log.error("sudarshan-push cannot run: %s", exc)
        return 2
    try:
        asyncio.run(_serve(Service(settings, keys)))
    except Exception as exc:  # a bug: systemd restarts it
        log.error("sudarshan-push stopped unexpectedly (%s)", type(exc))
        return 1
    return 0
