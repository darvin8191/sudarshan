"""The page on which the owner lets an AI app read SUDARSHAN (M17.9, S3b).

OpenAlgo's consent page names scopes (``read:account``) and says the account scope sends alerts,
which this server never does. This page says, a sentence an area, exactly what the app will be
able to read (``policy.reads``), what it can never do, where the sign-in is sent, and how to end
it. It is OpenAlgo's own form underneath: the same route, fields, CSRF token and buttons, so the
flow is unchanged (a test compares the two forms and fails when OpenAlgo's gains a field).

``install`` is called once, on OpenAlgo's blueprint before it is registered
(``blueprints/mcp_oauth.py``). It also keeps the page to the owner: a session of any other
account is refused in words before OpenAlgo's view runs. A family member's phone holds no OpenAlgo
session at all and is sent to the login page, as from every owner page.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from flask import Blueprint, request, session

from utils.logging import get_logger

from . import policy

logger = get_logger(__name__)

ENDPOINT = "authorize_endpoint"
OWNER_ONLY = (
    "Only the account owner can connect an AI app to SUDARSHAN. Log in with the owner's account, "
    "then connect it again."
)
CANNOT = (
    "Place, change or cancel an order.",
    "Change a setting, an alert, a screen or a list.",
    "Send a message to anyone.",
    "See a password, a key, a login code, an account number or a family member's name.",
)
ENDS = (
    "Disconnect the assistant on the System page ends this at once. So does a logout, a password "
    "change and the kill switch."
)

_STYLE = """
    :root { color-scheme: only light; }
    body { font-family: Barlow, 'Noto Sans Devanagari', system-ui, sans-serif; margin: 0;
           background: #F4F6F8; color: #0F1A24; display: flex; justify-content: center;
           padding: 16px; box-sizing: border-box; min-height: 100vh; }
    .card { background: #FFFFFF; border: 1px solid #E3E7EC; border-radius: 16px; padding: 20px;
            box-shadow: 0 1px 2px rgba(16,24,40,.05); max-width: 480px; width: 100%;
            box-sizing: border-box; align-self: flex-start; }
    .brand { color: #0E5A73; font-weight: 600; letter-spacing: .04em; margin: 0 0 12px; }
    h1 { font-size: 22px; line-height: 1.25; margin: 0 0 8px; overflow-wrap: anywhere; }
    h2 { font-size: 16px; margin: 18px 0 6px; }
    p { line-height: 1.5; margin: 0 0 8px; }
    ul { margin: 0; padding-left: 20px; line-height: 1.5; }
    li { margin: 4px 0; }
    .where { font-weight: 600; overflow-wrap: anywhere; }
    .meta { color: #475569; font-size: 14px; }
    .note { border: 1px solid #808A99; border-radius: 12px; padding: 12px; margin: 14px 0 0; }
    .err { color: #C3282E; font-weight: 600; margin-top: 14px; }
    .row { display: flex; flex-direction: row-reverse; gap: 12px; margin-top: 20px; }
    button { flex: 1; min-height: 52px; border-radius: 12px; font: inherit; font-weight: 600;
             font-size: 17px; cursor: pointer; }
    .approve { background: #0E5A73; border: 1px solid #0E5A73; color: #FFFFFF; }
    .deny { background: #FFFFFF; border: 1px solid #808A99; color: #0F1A24; }
    input[type=text] { min-height: 52px; font: inherit; font-size: 20px; width: 100%;
                       box-sizing: border-box; border: 1px solid #808A99; border-radius: 12px;
                       text-align: center; letter-spacing: 4px; margin-top: 8px; }
"""

# The referrer line is OpenAlgo's: its CSRF check needs the referrer on the page's own POST, and
# 'same-origin' keeps it (and the code in it) from the app's address on the way back.
TEMPLATE = (
    """\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="referrer" content="same-origin">
  <meta name="theme-color" content="#FFFFFF">
  <title>Connect an AI app: सुदर्शन SUDARSHAN</title>
  <style>"""
    + _STYLE
    + """  </style>
</head>
<body>
  <main class="card">
    <p class="brand">सुदर्शन SUDARSHAN</p>
    <h1>Let {{ client_name }} read SUDARSHAN?</h1>
    <p>An app that calls itself <strong>{{ client_name }}</strong> asks to read your account. It
       takes the sign-in back to
       <span class="where">{{ sudarshan_goes_to(redirect_uri) }}</span>.</p>
    <p><strong>If you did not start this in your own AI app just now, press Do not allow.</strong></p>

    <h2>It will be able to read</h2>
    <ul>
      {% for scope in scopes %}{% for line in sudarshan_reads(scope) %}<li>{{ line }}</li>
      {% endfor %}{% endfor %}
    </ul>
    <h2>It can never</h2>
    <ul>
      {% for line in sudarshan_cannot %}<li>{{ line }}</li>
      {% endfor %}
    </ul>
    <p class="note meta">{{ sudarshan_ends }}</p>

    {% if error %}<p class="err" role="alert">{{ error }}</p>{% endif %}

    <form method="POST" action="/oauth/authorize">
      <input type="hidden" name="client_id" value="{{ client_id }}">
      <input type="hidden" name="redirect_uri" value="{{ redirect_uri }}">
      <input type="hidden" name="scope" value="{{ scope }}">
      <input type="hidden" name="state" value="{{ state }}">
      <input type="hidden" name="code_challenge" value="{{ code_challenge }}">
      <input type="hidden" name="code_challenge_method" value="{{ code_challenge_method }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token_value }}">
      {% if requires_fresh_totp %}
      <label for="totp_code">The 6-digit code from your authenticator app</label>
      <input type="text" id="totp_code" name="totp_code" autocomplete="one-time-code"
             inputmode="numeric" pattern="[0-9]{6}" maxlength="6" required>
      {% endif %}
      <!-- Allow comes first in the markup, so Return in the code field allows; it shows on the
           right. -->
      <div class="row">
        <button type="submit" name="decision" value="approve" class="approve">Allow</button>
        <button type="submit" name="decision" value="deny" class="deny" formnovalidate>Do not allow</button>
      </div>
    </form>
  </main>
</body>
</html>
"""
)

_REFUSED = (
    """\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Connect an AI app: सुदर्शन SUDARSHAN</title>
  <style>"""
    + _STYLE
    + """  </style>
</head>
<body>
  <main class="card">
    <p class="brand">सुदर्शन SUDARSHAN</p>
    <h1>This account cannot connect an AI app</h1>
    <p>"""
    + OWNER_ONLY
    + """</p>
  </main>
</body>
</html>
"""
)


def goes_to(redirect_uri: str) -> str:
    """Where the app takes the sign-in: the host of its address, for the owner to recognise."""
    try:
        host = urlsplit(redirect_uri or "").hostname or ""
    except ValueError:
        host = ""
    if host in ("localhost", "127.0.0.1"):
        return "a program on the device you are using"
    return host or "an address it did not name"


def _words() -> dict:
    """What the page's template reads beside OpenAlgo's own values."""
    return {
        "sudarshan_reads": policy.reads,
        "sudarshan_goes_to": goes_to,
        "sudarshan_cannot": CANNOT,
        "sudarshan_ends": ENDS,
    }


def _owner_only():
    """Refuse a session of any account but the owner's, before OpenAlgo's view. No session, or
    one that has ended, is left to the view: it sends the browser to the login page."""
    if (request.endpoint or "").rpartition(".")[2] != ENDPOINT or not session.get("user"):
        return None
    from database.user_db import find_user_by_username

    owner = find_user_by_username()
    if owner is not None and session.get("user") == owner.username:
        return None
    logger.warning("An account that is not the owner's asked to connect an AI app; refused")
    return _REFUSED, 403, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}


def install(blueprint: Blueprint) -> str:
    """Put the owner check and the page's words on OpenAlgo's OAuth blueprint; returns the page."""
    blueprint.before_request(_owner_only)
    blueprint.context_processor(_words)
    return TEMPLATE
