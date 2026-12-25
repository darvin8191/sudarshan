"""Redact replayable credentials embedded in public webhook URL paths."""

from __future__ import annotations

import re
from typing import Any

# The first path segment after each prefix is the credential. Flow may retain a
# non-secret symbol suffix, so the match stops at the next slash. Keeping this
# as one expression makes the same rule usable for a bare Flask path, a full
# URL, a Werkzeug request line, and arbitrary application-log text.
_URL_CREDENTIAL = re.compile(
    # SUDARSHAN M12.2: the Automation alert link, /sudarshan/tv/<token>, is one more. Any run of
    # slashes before the secret (/sudarshan/tv//<token>, which the router answers with a
    # redirect that the traffic log keeps) is part of the prefix, so that form is masked too.
    r"(?P<prefix>/(?:(?:strategy|flow|chartink|agent)/webhook|sudarshan/tv)/+)[^/\s?#'\"<>]+",
    flags=re.IGNORECASE,
)

# SUDARSHAN M2.9 (review L8): a family invite link carries its one-time code in the path. The
# shell route (/family/join/<code>) and the family API route (/family/api/join/<code>) both name
# it, and the traffic log (logs.db) keeps paths, so the code is masked like a webhook secret.
_INVITE_CODE = re.compile(r"(?P<prefix>/family/(?:api/)?join/)[^/\s?#'\"<>]+", re.IGNORECASE)

# Broker OAuth callbacks carry short-lived but replayable credentials in query
# parameters. Keep this URL-specific so an ordinary application line such as
# ``HTTP status code=200`` remains untouched while callback ``code=...`` is
# masked. The names cover the aliases accepted by ``blueprints/brlogin.py``.
# The OAuth state is one too: it completes the pending broker login it was
# issued for (utils/broker_login.py), and Zerodha carries it in
# ``redirect_params``.
_QUERY_CREDENTIAL = re.compile(
    r"(?P<prefix>[?&](?:"
    r"api[_-]?session|token(?:[_-]?id)?|request[_-]?token|auth[_-]?code|"
    r"access[_-]?token|session|code|state|redirect[_-]?params"
    r")=)[^&#\s'\"<>]+",
    flags=re.IGNORECASE,
)

# Slack and Discord incoming webhooks (alert channels). The whole path after
# the fixed prefix is the credential: anybody holding it can post into the
# trader's channel. OpenAlgo never logs one on purpose; this catches the ones a
# library puts in an exception or a debug line.
_ALERT_WEBHOOK = re.compile(
    r"(?P<prefix>hooks\.slack\.com(?::\d+)?/services/|"
    r"(?:ptb\.|canary\.)?discord(?:app)?\.com(?::\d+)?/api(?:/v\d{1,2})?/webhooks/)"
    r"[^\s?#'\"<>]+",
    flags=re.IGNORECASE,
)


def redact_url_credentials(value: Any) -> str:
    """Return ``value`` with shipped path and query credentials masked."""
    redacted = _URL_CREDENTIAL.sub(r"\g<prefix><redacted>", str(value))
    redacted = _INVITE_CODE.sub(r"\g<prefix><redacted>", redacted)  # SUDARSHAN M2.9
    redacted = _ALERT_WEBHOOK.sub(r"\g<prefix><redacted>", redacted)
    return _QUERY_CREDENTIAL.sub(r"\g<prefix>[REDACTED]", redacted)
