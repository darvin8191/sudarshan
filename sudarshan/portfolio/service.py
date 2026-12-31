"""The sudarshan-portfolio process (M7.18, design 2.1 and 7): one asyncio loop, the store, the jobs
and the sealed local API on 127.0.0.1:5583.

* **Switched off** (``SUDARSHAN_PORTFOLIO`` is not on): the store is not opened, no job runs, and
  the API answers every op with ``enabled: false`` (api.py). The service stays up so that the
  bridge learns the switch from the API and the page says so.
* **The store** is opened once at start and closed on stop, in ``open_store`` and ``close_store``
  below: the one place the store's merge fills (PB1, PB2). Until then they open nothing. The loop
  never does store work; the store owns its one writer thread and ``close_store`` ends it.
* **Jobs** register from their own modules with ``@job("name")`` (the closing record, the settle,
  the NAV fetch, the feed claims) and are started as tasks here; none exists yet.
* **Port taken** (cross-design P23): an ERROR in plain words, the jobs keep running, and the
  port is tried again every minute. The service never exits for this and never tries another
  port (X2). Exit status 2 is for a setting or key it cannot use, which a restart would not mend.
* **/health** is the ops document (the release, the version, the state) plus ``portfolio_state``
  (R14); no owner data. ``portfolio_state.analytics_token`` is the token check's last result
  (probe.py), judged from the holdings and positions reads alone: a state and a time, never
  the token. ``portfolio_state.analytics_token_ends`` is the instant the token on the server
  says it ends (E96), a number or None.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import time
from collections.abc import Awaitable, Callable
from typing import Any

from sudarshan.ops.release import installed_release
from sudarshan.tasks import cancel_and_wait
from sudarshan.vault import (
    PORTFOLIO_ALERTS_API_INFO,
    PORTFOLIO_API_INFO,
    PORTFOLIO_FAMILY_API_INFO,
    PORTFOLIO_JOURNAL_API_INFO,
    PORTFOLIO_SCREENER_API_INFO,
    WATCHLISTS_INTERNAL_INFO,
    fernet_for,
)

from . import __version__
from .api import PortfolioApi
from .config import ConfigError, Settings, merged_env, read_pepper, setup_logging
from .feedlink import release
from .migrations import SchemaTooNew
from .store import DB_FILENAME, PortfolioStore, StoreError
from .store import stop as stop_store_thread

log = logging.getLogger("sudarshan.portfolio")

SERVICE = "sudarshan-portfolio"
#: How long the service waits before it tries a taken port again (cross-design P23).
PORT_RETRY_S = 60.0
Job = Callable[["Service"], Awaitable[None]]
JOBS: dict[str, Job] = {}


def job(name: str, registry: dict[str, Job] | None = None) -> Callable[[Job], Job]:
    """Register a long-running coroutine as a job the service starts when it is switched on."""
    book = JOBS if registry is None else registry

    def register(function: Job) -> Job:
        if name in book:
            raise ValueError(f"the job {name} is registered twice")
        book[name] = function
        return function

    return register


def open_store(settings: Settings) -> Any:
    """THE SEAM, start: open portfolio.db under ``settings.state_dir``. Opening runs the
    migrations to the code's version and the first-start seeds (the owner as the one member, the
    Upstox account and tab), each in one transaction. ``SchemaTooNew`` (a file a newer release
    wrote) and ``StoreError`` come out as they are: the service keeps the portfolio off."""
    settings.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    return PortfolioStore(settings.state_dir / DB_FILENAME)


def close_store(store: Any) -> None:
    """THE SEAM, stop: dispose the engines and end the store's writer thread, so that no thread,
    file or connection outlives the service. Called once, with what ``open_store`` returned."""
    try:
        store.close()
    finally:
        stop_store_thread()


class Service:
    """The process's state, and the Desk the API serves."""

    def __init__(
        self,
        settings: Settings,
        fernet,
        *,
        jobs: dict[str, Job] | None = None,
        opener: Callable[[Settings], Any] = open_store,
        closer: Callable[[Any], None] = close_store,
        port_retry_s: float = PORT_RETRY_S,
        family_fernet=None,
        journal_fernet=None,
        watch_fernet=None,
        screener_fernet=None,
        alerts_fernet=None,
    ):
        self.settings = settings
        #: The seal of the watchlists' internal route (watchlists.py, GA8.1); None: not read.
        self.watch_fernet = watch_fernet
        self.enabled = settings.enabled
        self.api = PortfolioApi(
            self, fernet, family_fernet=family_fernet, journal_fernet=journal_fernet,
            screener_fernet=screener_fernet, alerts_fernet=alerts_fernet,
        )  # fmt: skip
        self.store: Any = None
        #: Why the portfolio is off when the switch is on (a newer file, a store that will not
        #: open), in the owner's words; the API answers every op with it.
        self.off_reason: str | None = None
        self._jobs = JOBS if jobs is None else jobs
        self._opener, self._closer, self._retry_s = opener, closer, port_retry_s
        #: The clock the ops read (epoch milliseconds); a test sets its own.
        self.clock: Callable[[], int] = lambda: int(time.time() * 1000)
        self._parts: dict[str, Any] = {}
        #: The master-contract reader and the price book; built on first use from the settings
        #: (a test puts its own here).
        self.resolver: Any = None
        self.prices: Any = None
        self.upstox: Any = None
        self.reports: Any = None  # the Upstox reports reader (reports.py), built on first use
        self._calendar: Any = None
        #: The day the settle last ran in this process (a failed one is retried at a restart).
        self.settle_tried: int | None = None
        self._amfi: Any = None
        #: The Analytics Token check (probe.py): what Upstox said to the last holdings or
        #: positions read it answered. ``/health`` shows a state and a time of it.
        self.token_check: dict[str, Any] | None = None
        self._state = "starting"
        self._tasks: dict[str, asyncio.Task] = {}
        self._stop = asyncio.Event()
        self._stop_reason = ""

    def part(self, name: str, make: Callable[[Any], Any]) -> Any:
        """The service object ``name`` (a Book, an Importer) built once for the open store."""
        have = self._parts.get(name)
        if have is None or have[0] is not self.store:
            have = self._parts[name] = (self.store, make(self.store))
        return have[1]

    def ensure_resolver(self) -> Any:
        """The master-contract reader, or None when OpenAlgo's database is not known."""
        if self.resolver is None and self.settings.openalgo_db is not None:
            from .resolver import Resolver

            self.resolver = Resolver(self.settings.openalgo_db)
        return self.resolver

    def ensure_calendar(self) -> Any:
        """The exchange's trading calendar, from the files the other services read."""
        if getattr(self, "_calendar", None) is None:
            from sudarshan.autologin.schedule import TradingCalendar

            self._calendar = TradingCalendar(
                self.settings.holidays_file, self.settings.extra_days_file, logger=log
            )
        return self._calendar

    def ensure_prices(self) -> Any:
        """The price book (prices.py), built on first use."""
        if self.prices is None:
            from .prices import PriceBook

            self.prices = PriceBook(
                self.settings.feed_url,
                self.ensure_resolver(),
                self.ensure_calendar(),
                max_claims=self.settings.max_claims,
            )
        return self.prices

    def amfi_client(self) -> Any:
        """The HTTP client of the nightly NAV fetch, built on first use and closed with the service."""
        if self._amfi is None:
            import httpx

            self._amfi = httpx.AsyncClient(timeout=30.0)
        return self._amfi

    def ensure_upstox(self) -> Any:
        """The Upstox reader (upstox.py), built on first use."""
        if self.upstox is None:
            from .probe import heard
            from .upstox import UpstoxReader, matcher

            self.upstox = UpstoxReader(
                self.settings.token_file,
                self.settings.upstox_url,
                clock=lambda: self.clock(),
                decorate=matcher(self.ensure_resolver(), self.ensure_prices()),
                calendar=self.ensure_calendar(),
            )
            self.upstox.on_verdict = lambda state, at, sig: heard(self, state, at, sig)
        return self.upstox

    def ensure_reports(self) -> Any:
        """The reports reader (reports.py): Upstox's trade history and trade-wise P&L, kept per
        financial year, read through the live book's token, budget and client."""
        if self.reports is None:
            from .reports import ReportReader

            self.reports = ReportReader(self, self.ensure_upstox())
        return self.reports

    # ---- what /health shows ---------------------------------------------------------------
    @property
    def state(self) -> str:
        return self._state

    def health(self) -> dict[str, Any]:
        """The ops document plus the service's own ``portfolio_state``: states and counts only.
        ``analytics_token`` is the token check's last result (probe.py): a state and a time;
        ``analytics_token_ends`` the instant the token itself says it ends (E96), or None."""
        from .probe import ends_of, view

        return {
            "service": SERVICE,
            "release": installed_release(self.settings.deployed_tag_file),
            "version": __version__,
            "state": "running" if self._state != "stopping" else "stopping",
            "portfolio_state": {
                "enabled": self.enabled,
                "state": self._state,
                "store": "open" if self.store is not None else "closed",
                "jobs": {
                    name: ("running" if not t.done() else "ended")
                    for name, t in self._tasks.items()
                },
                "analytics_token": view(self.token_check, self.settings.token_file),
                "analytics_token_ends": ends_of(self.settings.token_file),
                **({"reason": self.off_reason} if self.off_reason else {}),
            },
        }

    def _set_state(self, state: str) -> None:
        if state != self._state:
            log.info("state %s -> %s", self._state, state)
            self._state = state

    # ---- life cycle -----------------------------------------------------------------------
    def stop(self, reason: str = "stop") -> None:
        self._stop_reason = reason
        self._set_state("stopping")
        self._stop.set()

    async def run(self) -> None:
        """Start, serve until ``stop``, and close everything that was opened, on every path."""
        api_task = None
        try:
            if self.enabled:
                self._open()
            if self.enabled:
                for name, function in self._jobs.items():
                    self._tasks[name] = asyncio.create_task(function(self), name=f"job-{name}")
            if not self.enabled:
                # Switched off (by the switch, or kept off by its store): the feed is told to
                # drop this service's claims, retried. A plain stop or restart keeps them.
                self._tasks["release_claims"] = asyncio.create_task(
                    release(self.settings.feed_url), name="job-release-claims"
                )
                if not self.settings.enabled:
                    log.info("The portfolio is switched off (SUDARSHAN_PORTFOLIO): every request "
                             "is answered as off; nothing is read or written")  # fmt: skip
            api_task = asyncio.create_task(self._serve_api(), name="portfolio-api")
            await self._stop.wait()
        finally:
            self._set_state("stopping")
            reads = [t for r in (self.reports,) if r is not None for t in r._tasks.values()]
            await cancel_and_wait(api_task, *self._tasks.values(), *reads)
            self.reports = None
            await self.api.close()
            for held in (self.prices, self.upstox):
                if held is not None and hasattr(held, "aclose"):
                    await held.aclose()
            client, self._amfi = self._amfi, None
            if client is not None:
                await client.aclose()
            self.prices = self.upstox = None
            # M0.1 v0.28.0, as the TRINETRA view's service: closed before it is let go. Closing
            # waits for the work on the store's thread, and that work can still need it.
            store = self.store
            if store is not None:
                try:
                    self._closer(store)
                except Exception:
                    log.exception("the portfolio's store did not close cleanly")
            self.store = None
            log.info("stopped (%s)", self._stop_reason or "ended")

    def _open(self) -> None:
        """Open the store. A file a newer release wrote, or one that will not open, keeps the
        portfolio off (X7) and the service up, with the owner's sentence: a restart loop would
        only repeat it, and a newer file must not be written to."""
        try:
            self.store = self._opener(self.settings)
        except SchemaTooNew as exc:
            log.error("portfolio.db was written by a newer release (file %s, this code %s): the "
                      "portfolio stays off", exc.found, exc.known)  # fmt: skip
            self._keep_off(str(exc))
        except StoreError as exc:
            log.error("portfolio.db could not be opened (%s): the portfolio stays off", exc.cause)
            self._keep_off(str(exc))

    def _keep_off(self, reason: str) -> None:
        self.enabled, self.off_reason = False, reason

    async def _serve_api(self) -> None:
        """Bind the port; while it is taken say so and try again every minute; then hold it."""
        port = self.settings.http_port
        told = False
        while True:
            try:
                await self.api.start(port)
            except OSError as exc:
                if not told:
                    log.error(
                        "The portfolio cannot open its local API: port %d on this server is "
                        "taken (%s). The portfolio page cannot be used until it is free; "
                        "everything else the service does carries on. Free the port: this "
                        "service tries again every minute.", port, exc.strerror or exc,
                    )  # fmt: skip
                    told = True
                self._set_state("port_taken")
                await asyncio.sleep(self._retry_s)
                continue
            if told:
                log.info("port %d is free now; the portfolio's local API is open", port)
            self._set_state("running" if self.enabled else "off")
            return


async def _serve(service: Service) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, service.stop, f"signal {sig.name}")
    try:
        await service.run()
    finally:
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.remove_signal_handler(sig)


def main() -> int:
    setup_logging()
    try:
        settings = Settings.from_env()
        pepper = read_pepper(merged_env(None, _openalgo_env(settings)))
    except ConfigError as exc:
        log.error("sudarshan-portfolio cannot run: %s", exc)
        return 2
    setup_logging({"SUDARSHAN_PORTFOLIO_LOG_LEVEL": settings.log_level})
    fernet = fernet_for(pepper, PORTFOLIO_API_INFO)
    try:
        service = Service(
            settings,
            fernet,
            family_fernet=fernet_for(pepper, PORTFOLIO_FAMILY_API_INFO),
            journal_fernet=fernet_for(pepper, PORTFOLIO_JOURNAL_API_INFO),
            watch_fernet=fernet_for(pepper, WATCHLISTS_INTERNAL_INFO),
            screener_fernet=fernet_for(pepper, PORTFOLIO_SCREENER_API_INFO),
            alerts_fernet=fernet_for(pepper, PORTFOLIO_ALERTS_API_INFO),  # M10.2
        )
        asyncio.run(_serve(service))
    except Exception:  # a bug: systemd restarts it
        log.exception("sudarshan-portfolio stopped unexpectedly")
        return 1
    return 0


def _openalgo_env(settings: Settings) -> dict[str, str]:
    from .config import read_openalgo_env

    return read_openalgo_env(settings.env_file) if settings.env_file.exists() else {}
