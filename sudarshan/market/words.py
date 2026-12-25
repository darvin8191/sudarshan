"""The sentences the Market today bridge answers with (D24), written for a trader."""

from __future__ import annotations

SIGNIN_TODAY = "Today's Upstox login is needed to read newer FII and DII figures."
OTHER_BROKER = "FII and DII figures come from Upstox. Sign in to Upstox to read them."
WAIT = "Upstox asked us to wait. Try again in a minute."
FAILED = "Upstox did not send the FII and DII figures. Try again in a minute."
FAILED_NEWER = "Upstox did not send newer FII and DII figures. Try again in a minute."
UNREAD = (
    "Upstox sent these figures in a form SUDARSHAN cannot read yet. There is nothing for you to do: "
    "the app needs an update."
)
NOTHING = "Upstox has no FII and DII figures for these days yet. Try again later."
SESSION = "Sign in to SUDARSHAN again to read this page."
OWNER_ONLY = "This page is for the owner's sign-in only."
BUSY = "Too many reads at once. Try again in a moment."
PICK_AGAIN = "Open Market today again: a part of the request did not come."
LIST_FAILED = "The list of the index's shares could not be read on the server."

#: How a read ended (``flows._refresh``) to the state the phone reads and its sentence.
STATES: dict[str, tuple[str, str | None]] = {
    "ok": ("ok", None),
    "token": ("signin", SIGNIN_TODAY),
    "broker": ("signin", OTHER_BROKER),
    "wait": ("wait", WAIT),
    "failed": ("unavailable", FAILED),
    "unread": ("unavailable", UNREAD),
}
