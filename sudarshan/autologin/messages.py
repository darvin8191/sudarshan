"""What the owner reads: the status card, the "Test now" answer and the Telegram message.

Plain trader language: the cause and the next action, never a status code, an error class or an
endpoint (those stay in the server log). No Markdown control characters either, because the
Telegram path sends with parse_mode Markdown.
"""

from __future__ import annotations

from datetime import date, datetime

from .schedule import HAND_LOGIN_DEADLINE, TEST_BLOCKED, blocked_hours_on, hhmm

BRAND = "सुदर्शन / SUDARSHAN"
#: The hours Test now is refused on a usual trading day as from 3 Aug 2026; ``hours_on`` says a
#: day's own (to 15:45 from 7 Dec 2026).
HOURS = f"from {TEST_BLOCKED[0]} to {TEST_BLOCKED[1]} on a trading day"


def hours_on(day: date | None) -> str:
    """The hours Test now is refused on a usual trading day, as ``day`` has them: "from 09:00 to
    15:45 on a trading day" from 7 Dec 2026. The Auto login page shows the same words."""
    if day is None:
        return HOURS
    start, end = blocked_hours_on(day)
    return f"from {start // 60:02d}:{start % 60:02d} to {end // 60:02d}:{end % 60:02d} on a trading day"


#: Said once wherever a pause begins or is shown. Only a newly saved TOTP key or PIN ends a pause:
#: switching auto-login off and on does not, so a refused key and PIN are not sent again by mistake.
PAUSE_NOTE = (
    "Auto-login is paused until you save the TOTP key or the PIN again on the Auto login page."
)

#: Causes whose sentence already says what ends the pause: the note then only says it is paused.
NAMES_ITS_RESUME = frozenset({"account_inactive"})
#: Causes a login by hand cannot get past either: the Telegram notice does not send the owner to it.
HAND_LOGIN_REFUSED = frozenset({"account_inactive"})

# The cause only; a message that pauses gets PAUSE_NOTE added once (``paused_message``).
MESSAGES = {
    "ok": "Logged in to Upstox.",
    "account_inactive": (
        "Upstox reports no active trading segment on this account. This happens when an account "
        "has had no trade for 24 months (SEBI's rule), or when a segment was turned off with "
        "Upstox's kill switch. Reactivate it in the Upstox app (Trading segments, or Reactivate "
        "account), then save the PIN again on the Auto login page."
    ),
    "invalid_credentials": "Upstox did not accept the saved TOTP key or PIN.",
    "totp_not_enabled": (
        "TOTP is not turned on for this Upstox account. Turn it on in the Upstox app, then save "
        "the new TOTP key here."
    ),
    "not_individual_app": (
        "Upstox allows this login only for an individual (personal) API app, and the API key in "
        "OpenAlgo belongs to another kind of app."
    ),
    "paused": PAUSE_NOTE,
    "test_paused": (
        "Auto-login is paused because Upstox refused the last login. Save the TOTP key or the PIN "
        "again first, so the same ones are not sent to Upstox twice."
    ),
    "rate_limited": "Upstox is refusing logins for a few minutes because of too many attempts.",
    "too_many_attempts": "Upstox refused the login because of too many attempts.",
    "network": "Could not reach Upstox. The server's internet connection or Upstox may be down.",
    "upstox_unavailable": "Upstox's login service is not working right now.",
    "upstox_refused": (
        "Upstox refused the login. Check the TOTP key and PIN in the Upstox app; the server log "
        "has the details."
    ),
    "unexpected_response": "Upstox answered in an unexpected way. The server log has the details.",
    "secrets_missing": "The TOTP key or the PIN is not saved yet.",  # pragma: allowlist secret
    "secrets_unreadable": (
        "The saved TOTP key and PIN can no longer be read because OpenAlgo's encryption key "
        "changed. Save them again on the Auto login page."
    ),
    "secret_invalid": (
        "The saved TOTP key is not a valid key. Save it again, exactly as the Upstox app shows it."
    ),
    "not_configured": "The Upstox API key is missing from OpenAlgo's broker settings.",
    "wrong_broker": "OpenAlgo is set up for another broker. Auto-login works only with Upstox.",
    "no_user": "OpenAlgo has no user account yet.",
    "openalgo_unreachable": "OpenAlgo is not responding on this server.",
    "openalgo_busy": "OpenAlgo on this server kept asking to wait, so the login was not tried.",
    "handoff_failed": (
        "Upstox gave a new login, but OpenAlgo did not respond, so it was not saved."
    ),
    "store_failed": "Upstox gave a new login, but OpenAlgo could not save it.",
    "handoff_rejected": (
        "OpenAlgo did not accept the auto-login service's request. Restart OpenAlgo, then try "
        "Test now."
    ),
    "already_logged_in": "Upstox is already connected for today. Nothing to do.",
    # The day's own hours go in place of {hours} (message_for).
    "market_hours": (
        "Not available during market hours while Upstox is connected (usually {hours}; a special "
        "session has its own hours): Test now replaces today's login, which would cut off the "
        "live session."
    ),
    "token_unchecked": (
        "Upstox could not confirm whether the stored login still works. No new login was made "
        "during market hours, because it would end the stored one if it does."
    ),
    "disabled": "Auto-login is off.",
    "busy": "Another login attempt is running. Try again in a minute.",
    "too_soon": "Upstox allows only a few logins a minute. Try again shortly.",
    "cooling_down": "Upstox asked for a pause after too many attempts. Try again a little later.",
    "too_many": "Too many login attempts in the last 30 minutes. Try again later.",
    "crashed": "The login check stopped unexpectedly. The server log has the details.",
    "test_overran": (
        "The login test took too long and was stopped. Upstox may have ended today's login "
        "without the new one being saved. Check the Upstox connection, and log in again if it is "
        "not working."
    ),
}


def message_for(code: str, day: date | None = None) -> str:
    """The owner's words for ``code``; a sentence that names the market's hours names those of
    ``day`` (the day of the attempt), the hours as from 3 Aug 2026 when no day is given."""
    text = MESSAGES.get(code, MESSAGES["crashed"])
    return text.format(hours=hours_on(day)) if code == "market_hours" else text


def paused_message(paused_code: str, day: date | None = None) -> str:
    """The cause of a pause, then the pause and how to end it, each said once."""
    note = "Auto-login is paused until then." if paused_code in NAMES_ITS_RESUME else PAUSE_NOTE
    return f"{message_for(paused_code, day)} {note}"


def telegram_ok(at: datetime, *, test: bool) -> str:
    prefix = "Test: " if test else ""
    return f"{BRAND}\n{prefix}Upstox auto-login OK ({hhmm(at)} IST)."


def telegram_failed(
    reason: str, *, at: datetime, test: bool, next_try: datetime | None, cause: str | None = None
) -> str:
    """Failure text: the reason, then what happens next and what the owner should do. ``cause`` is
    the code behind a pause (the same as the failure's own code when the pause begins)."""
    if test:
        return f"{BRAND}\nTest: Upstox auto-login failed. {reason}"
    if cause in HAND_LOGIN_REFUSED:
        action = "Logging in by hand is refused too until the account is active again."
    elif next_try is not None:
        action = (
            f"Will try again at {hhmm(next_try)}. If that fails too, please log in by hand "
            f"before {HAND_LOGIN_DEADLINE}."
        )
    elif hhmm(at) < HAND_LOGIN_DEADLINE:
        action = f"Please log in by hand before {HAND_LOGIN_DEADLINE}."
    else:
        action = "Please log in by hand now."
    return f"{BRAND}\nUpstox auto-login failed. {reason} {action}"
