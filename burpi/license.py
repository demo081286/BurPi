"""BurPi Pro: offline license keys that unlock paid features (today: the Brewfather integration).

BurPi itself is free. A Pro license is a short text key, signed by the maintainer with Ed25519,
that BurPi checks on the device without calling home:

    BURPI1-<base64url(payload JSON)>.<base64url(signature)>

The payload says who the key is for and what it unlocks:

    {"v": 1, "id": "BP-2026-0001", "to": "Ola Nordmann", "plan": "lifetime",
     "iat": 1766275200, "exp": null, "features": ["brewfather"]}

* ``plan`` is a label for the UI: "lifetime" (one-time purchase), "yearly" or "monthly".
* ``exp`` is a Unix time, or null for a key that never ends. Subscriptions get a key that ends
  a little after the paid period; renewing means a new key. After ``exp`` the key keeps working
  for ``GRACE_DAYS`` so a late renewal never locks anyone out in the middle of a brew day.
* ``features`` lists what the key unlocks. Missing means every Pro feature.

The source is open, so anyone *can* patch the check out. That is fine: Pro is how brewers who
use these features help pay for the project, not DRM. Keys are made with ``tools/license.py``.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import re
import threading
import time

from . import ed25519
from .config import Settings

log = logging.getLogger(__name__)

# The maintainer's license signing key (public half). The private half never goes in git.
PUBLIC_KEY = bytes.fromhex("d70426f9dc88de61c414dfe61df955ee660e42385d741c470ddfe6721cda2311")
PREFIX = "BURPI1-"
FEATURES = ("brewfather",)
PLANS = ("lifetime", "yearly", "monthly")
GRACE_DAYS = 14
# Where the UI sends people who want Pro.
INFO_URL = "https://github.com/demo081286/burpi/blob/main/docs/pro.md"
SETTINGS_KEY = "license"


class ProRequired(Exception):
    """A Pro feature was used without a valid license (HTTP 402)."""

    def __init__(self, feature: str = "brewfather"):
        super().__init__("This is a BurPi Pro feature. Add a license key in Settings > BurPi Pro.")
        self.feature = feature


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def parse_key(key: str, public_key: bytes | None = None) -> dict:
    """Check a key's signature and shape. Returns the payload, or raises ValueError."""
    key = re.sub(r"\s+", "", str(key or ""))
    if not key.startswith(PREFIX) or key.count(".") != 1:
        raise ValueError("That is not a BurPi Pro license key")
    body, sig = key[len(PREFIX):].split(".")
    try:
        raw, signature = _b64decode(body), _b64decode(sig)
    except (binascii.Error, ValueError):
        raise ValueError("The license key is damaged. Copy it again, all of it.") from None
    if not ed25519.verify(public_key or PUBLIC_KEY, raw, signature):
        raise ValueError("The license key is not valid. Copy it again, all of it.")
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("The license key is not valid") from None
    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise ValueError("This license key needs a newer BurPi. Update BurPi first.")
    exp = payload.get("exp")
    if exp is not None and not isinstance(exp, (int, float)):
        raise ValueError("The license key is not valid")
    features = payload.get("features")
    if features is not None and not (isinstance(features, list) and all(isinstance(f, str) for f in features)):
        raise ValueError("The license key is not valid")
    return payload


def make_key(payload: dict, private_key: bytes) -> str:
    """Sign a payload into a key (used by tools/license.py and the tests)."""
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return PREFIX + b64encode(raw) + "." + b64encode(ed25519.sign(private_key, raw))


def _state(payload: dict | None, now: float) -> str:
    if payload is None:
        return "none"
    exp = payload.get("exp")
    iat = payload.get("iat") or 0
    # A Pi without a real-time clock starts in the past until it syncs the time. Don't lock
    # anyone out for that: a clock that is earlier than the day the key was made is not trusted.
    if exp is None or now < iat or now <= exp:
        return "active"
    if now <= exp + GRACE_DAYS * 86400:
        return "grace"
    return "expired"


class LicenseManager:
    """The device's Pro license, kept in settings.json and shared by every brewer profile."""

    def __init__(self, settings: Settings, public_key: bytes | None = None,
                 clock=time.time):
        self.settings = settings
        self.public_key = public_key or PUBLIC_KEY
        self.clock = clock
        self.lock = threading.Lock()
        self.payload: dict | None = None
        self.error = ""
        saved = (settings.get(SETTINGS_KEY) or {}).get("key")
        if saved:
            try:
                self.payload = parse_key(saved, self.public_key)
            except ValueError as exc:
                # E.g. a key for another signing key. Keep it on disk, but it unlocks nothing.
                self.error = str(exc)
                log.warning("Saved BurPi Pro license is not valid: %s", exc)

    @property
    def state(self) -> str:
        return _state(self.payload, self.clock())

    def has(self, feature: str) -> bool:
        """True when a valid, unexpired license unlocks this feature. Cheap: call it freely."""
        with self.lock:
            payload = self.payload
        if payload is None or _state(payload, self.clock()) not in ("active", "grace"):
            return False
        features = payload.get("features")
        return features is None or feature in features

    def require(self, feature: str) -> None:
        if not self.has(feature):
            raise ProRequired(feature)

    def status(self) -> dict:
        with self.lock:
            payload = self.payload
        state = _state(payload, self.clock())
        out = {"pro": state in ("active", "grace"), "state": state, "error": self.error,
               "info_url": INFO_URL, "features": list(FEATURES), "grace_days": GRACE_DAYS}
        if payload:
            exp = payload.get("exp")
            out.update({
                "id": payload.get("id", ""),
                "licensee": payload.get("to", ""),
                "plan": payload.get("plan", "lifetime" if exp is None else ""),
                "issued": payload.get("iat"),
                "expires": exp,
                "grace_until": exp + GRACE_DAYS * 86400 if exp is not None else None,
                "features": [f for f in FEATURES if payload.get("features") is None
                             or f in payload["features"]],
            })
        return out

    def activate(self, key: str) -> dict:
        payload = parse_key(key, self.public_key)
        if _state(payload, self.clock()) == "expired":
            raise ValueError("This license key has ended. Use the newest key you received.")
        with self.lock:
            self.payload = payload
            self.error = ""
            self.settings.set(SETTINGS_KEY, {"key": re.sub(r"\s+", "", key), "activated": self.clock()})
        log.info("BurPi Pro license %s activated", payload.get("id", ""))
        return self.status()

    def remove(self) -> dict:
        with self.lock:
            self.payload = None
            self.error = ""
            self.settings.set(SETTINGS_KEY, {})
        return self.status()
