"""BurPi Pro license keys: Ed25519, key parsing, expiry and grace, and the Brewfather gate."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from burpi import ed25519
from burpi.brew.recipe import RecipeStore
from burpi.brewfather.service import BrewfatherService
from burpi.config import Settings
from burpi.license import (GRACE_DAYS, PUBLIC_KEY, LicenseManager, ProRequired, make_key,
                           parse_key)

DAY = 86400
NOW = 1_800_000_000
SECRET = bytes.fromhex("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb")
PUBLIC = ed25519.public_key(SECRET)


def key(**payload):
    return make_key({"v": 1, "id": "BP-TEST", "to": "Ola", "plan": "yearly", "iat": NOW - DAY,
                     "exp": None, **payload}, SECRET)


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def lic(tmp_path, clock):
    return LicenseManager(Settings(tmp_path / "settings.json"), public_key=PUBLIC, clock=clock)


def test_ed25519_rfc8032_vector():
    sk = bytes.fromhex("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb")
    assert ed25519.public_key(sk).hex() == \
        "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c"
    sig = ed25519.sign(sk, b"\x72")
    assert sig.hex() == ("92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
                         "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00")
    assert ed25519.verify(ed25519.public_key(sk), b"\x72", sig)
    assert not ed25519.verify(ed25519.public_key(sk), b"\x73", sig)
    assert not ed25519.verify(ed25519.public_key(sk), b"\x72", sig[:-1] + b"\x01")


def test_parse_rejects_tampering_and_other_signers():
    k = key()
    assert parse_key(k, PUBLIC)["to"] == "Ola"
    assert parse_key(" " + k[:20] + "\n" + k[20:] + " ", PUBLIC)["to"] == "Ola"  # pasted with breaks
    body, sig = k.split(".")
    forged = json.dumps({"v": 1, "to": "Mallory", "exp": None}).encode()
    from burpi.license import b64encode
    for bad in ("hello", "BURPI1-abc", f"BURPI1-{b64encode(forged)}.{sig}", k[:-4] + "AAAA"):
        with pytest.raises(ValueError):
            parse_key(bad, PUBLIC)
    with pytest.raises(ValueError):
        parse_key(k)  # signed with the test key, not the maintainer's
    other = make_key({"v": 2}, SECRET)
    with pytest.raises(ValueError, match="newer BurPi"):
        parse_key(other, PUBLIC)


def test_no_license_locks_pro(lic):
    assert lic.status()["state"] == "none" and not lic.has("brewfather")
    with pytest.raises(ProRequired):
        lic.require("brewfather")


def test_lifetime_key(lic, clock, tmp_path):
    st = lic.activate(key(plan="lifetime"))
    assert st["pro"] and st["plan"] == "lifetime" and st["expires"] is None
    clock.t += 3650 * DAY
    assert lic.has("brewfather")
    # Saved: a new manager (another brewer profile, or a restart) sees the same license.
    again = LicenseManager(Settings(tmp_path / "settings.json"), public_key=PUBLIC, clock=clock)
    assert again.has("brewfather")
    assert lic.remove()["state"] == "none" and not lic.has("brewfather")


def test_yearly_key_expiry_and_grace(lic, clock):
    lic.activate(key(exp=NOW + 365 * DAY))
    assert lic.state == "active"
    clock.t = NOW + 366 * DAY
    assert lic.state == "grace" and lic.has("brewfather")
    assert lic.status()["grace_until"] == NOW + (365 + GRACE_DAYS) * DAY
    clock.t = NOW + (365 + GRACE_DAYS + 1) * DAY
    assert lic.state == "expired" and not lic.has("brewfather")
    with pytest.raises(ValueError, match="ended"):
        lic.activate(key(exp=NOW + 365 * DAY))
    renewed = lic.activate(key(iat=clock.t, exp=clock.t + 365 * DAY))
    assert renewed["state"] == "active"


def test_unsynced_clock_does_not_lock_out(lic, clock):
    lic.activate(key(exp=NOW + 30 * DAY))
    clock.t = 0  # a Pi without a clock battery boots in 1970 until NTP syncs
    assert lic.has("brewfather")


def test_features_list(lic):
    lic.activate(key(features=["something-else"]))
    assert not lic.has("brewfather")
    lic.activate(key(features=["brewfather"]))
    assert lic.has("brewfather")


def test_saved_key_for_another_signer_unlocks_nothing(tmp_path):
    s = Settings(tmp_path / "settings.json")
    s.set("license", {"key": key()})
    lic = LicenseManager(s)  # the real public key
    assert not lic.has("brewfather") and lic.status()["error"]


def test_brewfather_service_needs_pro(tmp_path):
    calls = []
    pro = {"on": False}
    svc = BrewfatherService(Settings(tmp_path / "s.json"), RecipeStore(tmp_path / "r"), lambda: "en",
                            sample=lambda: {"temp": 66.0, "_brewing": True},
                            transport=lambda *a: calls.append(a) or (200, {}, b"[]"),
                            pro=lambda: pro["on"])
    svc.configure({"user_id": "uid", "api_key": "key123456", "stream_id": "abc", "stream_enabled": True})
    assert svc.public_settings()["pro"] is False
    with pytest.raises(ProRequired):
        svc.list_recipes()
    assert svc.stream_tick(force=True) is False
    svc.on_session_event("started", {"source": {"type": "brewfather", "batch_id": "B1"}})
    assert svc._jobs.empty() and calls == []
    pro["on"] = True
    assert svc.list_recipes() == []
    assert svc.stream_tick(force=True) is True


def test_public_key_is_set():
    assert len(PUBLIC_KEY) == 32


def test_license_tool(tmp_path):
    tool = Path(__file__).resolve().parent.parent / "tools" / "license.py"
    priv = tmp_path / "priv.txt"
    out = subprocess.run([sys.executable, str(tool), "keygen", "--out", str(priv)],
                         check=True, capture_output=True, text=True).stdout
    public = bytes.fromhex(out.strip().splitlines()[-1])
    res = subprocess.run([sys.executable, str(tool), "issue", "--key", str(priv), "--to", "Kari"],
                         check=True, capture_output=True, text=True)
    payload = parse_key(res.stdout.strip(), public)
    assert payload["to"] == "Kari" and payload["plan"] == "yearly"
    assert 365 * DAY < payload["exp"] - payload["iat"] < 380 * DAY
    res = subprocess.run([sys.executable, str(tool), "issue", "--key", str(priv), "--to", "K",
                          "--plan", "lifetime"], check=True, capture_output=True, text=True)
    assert parse_key(res.stdout.strip(), public)["exp"] is None
    # keygen never overwrites a key by accident
    assert subprocess.run([sys.executable, str(tool), "keygen", "--out", str(priv)],
                          capture_output=True).returncode != 0
