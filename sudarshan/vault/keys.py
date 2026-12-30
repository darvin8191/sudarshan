"""Keys for the owner vault, derived from OpenAlgo's own secret and never equal to it.

OpenAlgo encrypts broker tokens with a Fernet key stretched (PBKDF2) from ``API_KEY_PEPPER`` in
its ``.env``. The vault reuses that secret as input keying material only: HKDF-SHA256 with a fixed
salt and a fixed ``info`` string per purpose gives keys that are independent of OpenAlgo's key
and of each other. Knowing one derived key reveals nothing about the pepper or the other keys.

Rotating the pepper (``upgrade/rotate_pepper.py``) therefore makes every vault secret unreadable.
That is detected through :func:`key_fingerprint` and reported as "save the secrets again"; the
vault is never decrypted with a guessed key.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from collections.abc import Mapping

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

#: Same floor OpenAlgo's ``database/auth_db.py`` enforces for the pepper.
MIN_PEPPER_LEN = 32
#: Public, fixed salt: it only separates these derivations from any other HKDF use of the pepper.
HKDF_SALT = b"sudarshan/hkdf-salt/v1"
#: Encrypts secrets at rest in the vault (``db/sudarshan-vault/sudarshan_vault.db``).
VAULT_INFO = b"sudarshan/vault/secrets/v1"
#: Seals the worker's loopback calls to OpenAlgo (authenticates them and hides the token).
HANDOFF_INFO = b"sudarshan/autologin/handoff/v1"
#: Seals OpenAlgo's bridge to the market alerts' local API (sudarshan-alerts, 127.0.0.1:5582).
ALERTS_API_INFO = b"sudarshan/alerts/api/v1"
#: Seals the market alerts' pushes to OpenAlgo's owner room (sudarshan-alerts to OpenAlgo).
ALERTS_PUSH_INFO = b"sudarshan/alerts/push/v1"
#: Seals the screener's digests to the market alerts: their own purpose, so the alerts API
#: refuses a digest under the bridge's seal and a bridge op under this one.
ALERTS_SCREENER_DIGEST_INFO = b"sudarshan/alerts/screener-digest/v1"
#: Seals OpenAlgo's bridge to the portfolio's local API (sudarshan-portfolio, 127.0.0.1:5583).
PORTFOLIO_API_INFO = b"sudarshan/portfolio/api/v1"
#: Seals OpenAlgo's bridge to the screener's local API (sudarshan-screener, 127.0.0.1:5584).
SCREENER_API_INFO = b"sudarshan/screener/api/v1"
#: Seals the market alerts' one read of the screener (principal sudarshan-alerts): ``iv_year``, NIFTY's
#: and BANKNIFTY's own ATM IV of the last year, for the IV rank alert (M10.2, D9).
SCREENER_ALERTS_API_INFO = b"sudarshan/screener/api/alerts/v1"
#: Seals the screener's calls into OpenAlgo (its watchlist and push routes).
SCREENER_INTERNAL_INFO = b"sudarshan/screener/internal/v1"
#: Seals the market alerts' reads of OpenAlgo's watchlist members route (list alerts, M8.14).
WATCHLISTS_INTERNAL_INFO = b"sudarshan/watchlists/internal/v1"
#: Seals OpenAlgo's owner bridge to the family service's admin ops (sudarshan-family, 5585; P6).
FAMILY_ADMIN_INFO = b"sudarshan/family/admin/v1"
#: Seals the market alerts' "orders changed" nudges to the family service (no order data in them).
FAMILY_NUDGE_INFO = b"sudarshan/family/nudge/v1"
#: Seals the family service's calls to OpenAlgo's one internal route (the shared watchlists).
FAMILY_INTERNAL_INFO = b"sudarshan/family/internal/v1"
#: Seals the family service's read-only portfolio calls under a viewer principal (reads only).
PORTFOLIO_FAMILY_API_INFO = b"sudarshan/portfolio/api/family/v1"
#: Seals the journal's read-only portfolio calls (principal sudarshan-journal; account reads, G2).
PORTFOLIO_JOURNAL_API_INFO = b"sudarshan/portfolio/api/journal/v1"
#: Seals the screener's one portfolio read (principal sudarshan-screener): ``ex_dates``, the
#: corporate actions' ex-dates for its "days to ex-date" line (M9.13).
PORTFOLIO_SCREENER_API_INFO = b"sudarshan/portfolio/api/screener/v1"
#: Seals the market alerts' one portfolio read (principal sudarshan-alerts): ``splits``, the splits
#: and bonuses a price alert set before one stops at (M10.2).
PORTFOLIO_ALERTS_API_INFO = b"sudarshan/portfolio/api/alerts/v1"
#: Seals OpenAlgo's bridge to the journal's local API (sudarshan-journal, 127.0.0.1:5586; P7).
JOURNAL_API_INFO = b"sudarshan/journal/api/v1"
#: Seals the alerts' report desk calls to the journal: report_get, report_file and delivery only.
JOURNAL_DELIVERY_INFO = b"sudarshan/journal/delivery/v1"
#: Seals the market alerts' "orders changed" nudges to the journal (no order data in them).
JOURNAL_NUDGE_INFO = b"sudarshan/journal/nudge/v1"
#: Seals the family service's read of the journal's counts-only family line (no money field).
JOURNAL_FAMILY_INFO = b"sudarshan/journal/family/v1"
#: Seals OpenAlgo's bridge to the TRINETRA view's local API (sudarshan-signals, 127.0.0.1:5588;
#: M13): the page's reads and its one setting.
SIGNALS_API_INFO = b"sudarshan/signals/api/v1"
#: Seals the journal's reads of the TRINETRA view: state_at and state only.
SIGNALS_JOURNAL_INFO = b"sudarshan/signals/journal/v1"
#: Seals the TRINETRA view's pushes to OpenAlgo's owner room (sudarshan-signals to OpenAlgo).
SIGNALS_PUSH_INFO = b"sudarshan/signals/push/v1"
#: Seals the TRINETRA view's changes for the alerts' signals desk (sudarshan-signals to
#: sudarshan-alerts): their own purpose, so the alerts API opens no other op under it.
ALERTS_SIGNALS_INFO = b"sudarshan/alerts/signals/v1"
#: Seals the alerts' question about an order left working when its position closed (N10.4:
#: sudarshan-alerts to OpenAlgo's sudarshan/books route, which may cancel it).
BOOKS_LEFTOVER_INFO = b"sudarshan/books/leftover/v1"
#: Seals OpenAlgo's bridge to the owner's phone notifications (sudarshan-push, 127.0.0.1:5589;
#: D13): the page's switches, phones and test. Not the family's push, which has no key of ours.
PUSH_API_INFO = b"sudarshan/push/api/v1"
#: Seals the messages the alerts and OpenAlgo put in that service's inbox: it opens nothing else.
PUSH_INBOX_INFO = b"sudarshan/push/inbox/v1"
#: Seals OpenAlgo's bridge to the server watch's local API (sudarshan-bracket, 127.0.0.1:5587;
#: M5.20): the owner's set, change and remove, with what OpenAlgo's books say of the position.
BRACKET_API_INFO = b"sudarshan/bracket/api/v1"
#: Seals the server watch's requests to OpenAlgo: what is held, whether it is logged in, and the
#: exit of a watched position. The one key of these with which an order can be asked for: only
#: the exit of a position OpenAlgo's own books show held.
BRACKET_INTERNAL_INFO = b"sudarshan/bracket/internal/v1"
#: Seals OpenAlgo's bridge to order flow's local API (sudarshan-flow, 127.0.0.1:5590; D17): the
#: owner's list, an instrument's minutes and what an open page holds.
FLOW_API_INFO = b"sudarshan/flow/api/v1"
#: Seals order flow's pushes to OpenAlgo's owner room (sudarshan-flow to OpenAlgo).
FLOW_PUSH_INFO = b"sudarshan/flow/push/v1"
#: Every purpose: a key derived for one never opens another's seal (a test holds them apart).
PURPOSES = (
    VAULT_INFO,
    HANDOFF_INFO,
    ALERTS_API_INFO,
    ALERTS_PUSH_INFO,
    ALERTS_SCREENER_DIGEST_INFO,
    PORTFOLIO_API_INFO,
    SCREENER_API_INFO,
    SCREENER_ALERTS_API_INFO,
    SCREENER_INTERNAL_INFO,
    WATCHLISTS_INTERNAL_INFO,
    FAMILY_ADMIN_INFO,
    FAMILY_NUDGE_INFO,
    FAMILY_INTERNAL_INFO,
    PORTFOLIO_FAMILY_API_INFO,
    PORTFOLIO_JOURNAL_API_INFO,
    PORTFOLIO_SCREENER_API_INFO,
    PORTFOLIO_ALERTS_API_INFO,
    JOURNAL_API_INFO,
    JOURNAL_DELIVERY_INFO,
    JOURNAL_NUDGE_INFO,
    JOURNAL_FAMILY_INFO,
    SIGNALS_API_INFO,
    SIGNALS_JOURNAL_INFO,
    SIGNALS_PUSH_INFO,
    ALERTS_SIGNALS_INFO,
    BOOKS_LEFTOVER_INFO,
    PUSH_API_INFO,
    PUSH_INBOX_INFO,
    BRACKET_API_INFO,
    BRACKET_INTERNAL_INFO,
    FLOW_API_INFO,
    FLOW_PUSH_INFO,
)
_FINGERPRINT_LABEL = b"sudarshan/vault/key-fingerprint/v1"


class VaultKeyError(ValueError):
    """The pepper is missing or too short to derive a key from."""


def pepper_from(env: Mapping[str, str | None]) -> str:
    """Return ``API_KEY_PEPPER`` from ``env``, checked like OpenAlgo checks it.

    Raises:
        VaultKeyError: when it is missing or shorter than ``MIN_PEPPER_LEN``.
    """
    pepper = (env.get("API_KEY_PEPPER") or "").strip()
    if len(pepper) < MIN_PEPPER_LEN:
        raise VaultKeyError("API_KEY_PEPPER is missing or too short in OpenAlgo's .env")
    return pepper


def derive_key(pepper: str, info: bytes) -> bytes:
    """32 bytes for one purpose (``info``), derived from the pepper with HKDF-SHA256."""
    if not pepper or len(pepper) < MIN_PEPPER_LEN:
        raise VaultKeyError("API_KEY_PEPPER is missing or too short")
    if not info:
        raise ValueError("a purpose (info) is required")
    hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=HKDF_SALT, info=info)
    return hkdf.derive(pepper.encode("utf-8"))


def fernet_for(pepper: str, info: bytes) -> Fernet:
    """A Fernet cipher keyed for one purpose."""
    return Fernet(base64.urlsafe_b64encode(derive_key(pepper, info)))


def key_fingerprint(pepper: str, info: bytes) -> str:
    """A short public id of the derived key, stored next to each ciphertext.

    A PRF output under the key with its own label: it identifies the key without revealing it,
    so a reader can tell "this was written under another key" without trying to decrypt.
    """
    digest = hmac.new(derive_key(pepper, info), _FINGERPRINT_LABEL, hashlib.sha256).hexdigest()
    return digest[:16]
