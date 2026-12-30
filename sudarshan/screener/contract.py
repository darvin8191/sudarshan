"""The contract between the screener service, OpenAlgo's bridge and the /screener page (M9.1, 6.3).

One table (``OPS``) names every op of the sealed local API, the bridge route that carries it, its
class (read, write, preview) and how its query string is read. The bridge builds its routes from
the table, the API accepts only its names, and the page's ``types.ts`` mirrors it: a new op is a
row here and a line in each of those, nothing else. ``WORDS`` are the sentences said word for
word on every surface; anything with a number or a name in it is built where that is known.

Ports and sizes come from the cross-design rules: the service listens on 127.0.0.1:5584 only
(X2, S10), a sealed request to its API is at most 64 KiB and to OpenAlgo's internal routes at
most 16 KiB (X9).
"""

from __future__ import annotations

from typing import NamedTuple

LOCAL_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = 5584
API_PREFIX = "/sudarshan/screener/api"
INTERNAL_PREFIX = "/sudarshan/screener/internal"
#: The most a sealed request may be: the service's API (X9) and OpenAlgo's internal routes.
API_MAX_BYTES = 64 * 1024
INTERNAL_MAX_BYTES = 16 * 1024
#: What the bridge lets through a minute, per class of op (6.3: preview 6 a minute).
LIMITS_PER_MIN = {"read": 120, "write": 60, "preview": 6}
#: How long the bridge waits for the service, per class (6.3).
TIMEOUTS_S = {"read": 3, "write": 6, "preview": 6}
#: The Socket.IO events the page listens for (4.5, UI4, UI7).
EVENT_RUN = "sudarshan_screener_run"
EVENT_LISTS = "sudarshan_screener_lists"
#: The engine line as it changes (design 4.5): ``{engine, screens, removed}`` (types.ts StatePush).
EVENT_STATE = "sudarshan_screener_state"
#: The dashboard's layout changed on another screen (M9.16): ``{version}``; a page whose version is
#: older reads the dashboard again.
EVENT_DASHBOARD = "sudarshan_screener_dashboard"
#: The F&O breadth as each minute closes (M9.9): the ``breadth`` op's answer (types.ts Breadth).
EVENT_BREADTH = "sudarshan_screener_breadth"
#: Every event the bridge forwards to the owner's room. A new event is added here and nowhere else:
#: the bridge derives its set from this tuple, and a test holds it to it.
PUSH_EVENTS = (EVENT_RUN, EVENT_LISTS, EVENT_STATE, EVENT_DASHBOARD, EVENT_BREADTH)
OWNER_ROOM = "sudarshan_owner"

#: ``not_ready`` the op is not built yet; ``bad_request`` the arguments are wrong; ``not_found``
#: the thing is gone; ``version_conflict`` it changed on another screen; ``refused`` a rule says
#: no (the message says why, ``field`` names the line of the screen); ``unavailable`` the service
#: or its record could not be used just now. The bridge adds ``not_confirmed`` (a write was sent
#: and no answer came back), ``unauthorized``, ``forbidden`` and ``rate_limited``.
ERROR_CODES = (
    "not_ready",
    "bad_request",
    "not_found",
    "version_conflict",
    "refused",
    "unavailable",
    "not_confirmed",
    "unauthorized",
    "forbidden",
    "rate_limited",
)
#: The HTTP status the bridge gives each code. The page reads the code, never the status.
ERROR_STATUS = {
    "not_ready": 501,
    "bad_request": 400,
    "not_found": 404,
    "version_conflict": 409,
    "refused": 422,
    "unavailable": 503,
    "not_confirmed": 504,
    "unauthorized": 401,
    "forbidden": 403,
    "rate_limited": 429,
}

WORDS = {
    "off": "The screener is switched off on the server.",
    "not_ready": "This part of the screener is not ready yet.",
    "not_answering": (
        "The screener is not answering. Your screens are kept; checking resumes when it is back."
    ),
    "not_confirmed": "Not confirmed: open the screen to see whether the change was saved.",
    "version_conflict": (
        "This screen was changed on another screen. Nothing was saved; open it again and repeat "
        "the change."
    ),
    "forbidden": "Only the account owner can use the screener.",
    "unauthorized": "Your session has ended. Log in again.",
    "rate_limited": "Too many requests. Wait a minute, then try again.",
    "preview_limited": "Previews run six times a minute. Wait a little, then try again.",
    "gone": "This screen is no longer there; it may have been deleted on another screen.",
    "too_big": "That is too large for the screener. Shorten the screen and try again.",
    "unreadable": "That request could not be read. Open the page again, then repeat it.",
}

#: The NIFTY lists the owner gives as a file (M9.2 D4): the catalog's id -> (name, about how many
#: shares it holds). NIFTY 50 and NIFTY BANK come with the release.
GIVEN_LISTS = {
    "NIFTY100": ("NIFTY 100", 100),
    "NIFTY200": ("NIFTY 200", 200),
    "NIFTY500": ("NIFTY 500", 500),
}
#: A list older than this many days says so: NSE changes the indices in March and September.
LIST_OLD_DAYS = 200

#: How an op's query string is read: a whole number, text, a flag (1, true, yes).
QUERY_TYPES = ("int", "str", "flag")


class OpSpec(NamedTuple):
    """One op of the sealed local API and the bridge route that carries it.

    ``query`` lists the GET parameters the bridge reads into ``args`` and how (``QUERY_TYPES``);
    a POST or PATCH takes its args from the JSON body, and ``<id>`` in the route is always
    ``args["id"]``, whatever the body says. ``list_file``: the body is the owner's file of the
    NIFTY list ``?list=`` names (listfile.py), which the bridge reads itself; the op gets the
    symbols, never the file.
    """

    name: str
    method: str
    route: str
    cls: str
    query: tuple[tuple[str, str], ...] = ()
    list_file: bool = False


OPS = (
    OpSpec("state", "GET", "/state", "read"),
    OpSpec("create", "POST", "/screens", "write"),
    OpSpec("update", "PATCH", "/screens/<id>", "write"),
    OpSpec("delete", "DELETE", "/screens/<id>", "write", query=(("remove_added", "flag"),)),
    OpSpec("preview", "POST", "/preview", "preview"),
    OpSpec("results", "GET", "/screens/<id>/results", "read"),
    OpSpec(
        "runs", "GET", "/screens/<id>/runs", "read", query=(("before", "int"), ("limit", "int"))
    ),
    OpSpec("runs_since", "GET", "/runs/since", "read", query=(("after", "int"), ("limit", "int"))),
    OpSpec("run", "GET", "/runs/<id>", "read"),
    # One run's results as a CSV file (M9.16, GA7.5): ``{filename, text}``, as every export answers.
    OpSpec("run_csv", "GET", "/runs/<id>/csv", "read"),
    OpSpec("membership", "GET", "/membership", "read", query=(("list", "int"), ("screen", "int"))),
    OpSpec("membership_update", "PATCH", "/membership/<id>", "write"),
    OpSpec("presets", "GET", "/presets", "read"),
    OpSpec("universes", "GET", "/universes", "read"),
    # A NIFTY list from the owner's own file (M9.2 D4): looked at, then kept once he agrees.
    OpSpec("list_check", "POST", "/lists/check", "write", list_file=True),
    OpSpec("list_keep", "POST", "/lists", "write"),
    OpSpec("today", "GET", "/today", "read"),
    # The owner opened his alerts (M3.8, GA7.6): ``{screen_id?, through?}``.
    OpSpec("alerts_seen", "POST", "/alerts/seen", "write"),
    # The dashboard (M9.16): a widget is addressed by its screen and its kind, never by an id.
    OpSpec("dashboard", "GET", "/dashboard", "read"),
    OpSpec("widget", "GET", "/dashboard/widgets/<id>", "read", query=(("kind", "str"),)),
    OpSpec("widget_add", "POST", "/dashboard/widgets", "write"),
    OpSpec("widget_update", "PATCH", "/dashboard/widgets/<id>", "write"),
    OpSpec(
        "widget_remove",
        "DELETE",
        "/dashboard/widgets/<id>",
        "write",
        query=(("kind", "str"), ("version", "int")),
    ),
    OpSpec("widget_order", "POST", "/dashboard/order", "write"),
    # How a screen's own entries moved after they entered (M9.20): ``days`` 10, 30 or 100.
    OpSpec(
        "returns", "GET", "/screens/<id>/returns", "read", query=(("days", "int"), ("all", "flag"))
    ),
    # The day's closing record of NIFTY or BANKNIFTY (M9.25): answered while only the record runs.
    OpSpec("day_record", "GET", "/day_record", "read", query=(("underlying", "str"),)),
    # The futures' closing open interest of the session before today, for the build-up board
    # (M11.11 N6.1): ``{session, expected, rows: [{symbol, exchange, oi, at}], words}``, the rows
    # only when ``session`` is ``expected``; answered while only the record runs.
    OpSpec("oi_record", "GET", "/oi_record", "read"),
    # How many F&O stocks are above VWAP, above yesterday's close or in a build-up (M9.9), at the
    # last closed minute: ``{at, line, figures}``, empty while no Active screen follows them.
    OpSpec("breadth", "GET", "/breadth", "read"),
)
OP_NAMES = tuple(op.name for op in OPS)
#: The market alerts' own reads, under a key and a principal of their own: no route of OpenAlgo's bridge
#: reaches them, and the owner's key does not open them (``iv_year``: record_ops.py, M10.2 D9).
ALERTS_OPS = ("iv_year",)
ALERTS_PRINCIPAL = "sudarshan-alerts"
#: The membership moves the owner may make (PATCH /membership/<id>, ``{"action": ..., "version"}``).
MEMBERSHIP_ACTIONS = ("pin", "unpin", "dismiss", "restore")
#: The screen moves (PATCH /screens/<id>): ``edit`` carries ``spec``; the others only ``version``.
SCREEN_ACTIONS = ("edit", "pause", "resume", "alerts_on", "alerts_off")

#: OpenAlgo's internal routes the service calls (sealed under the internal purpose, 6.3): the
#: op is named inside the seal.
INTERNAL_OPS = ("watchlist_read", "watchlist_apply", "push")
