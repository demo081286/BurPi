#!/usr/bin/env python3
"""Make BurPi Pro license keys (maintainers only).

    python3 tools/license.py keygen --out ~/burpi-pro-private-key.txt
    python3 tools/license.py issue --key ~/burpi-pro-private-key.txt --to "Ola Nordmann"
    python3 tools/license.py issue --key ... --to "Kari" --plan lifetime
    python3 tools/license.py check BURPI1-...

`keygen` prints the public key: put it in PUBLIC_KEY in burpi/license.py. Keep the private key
file out of git and somewhere safe (a password manager). Anyone with it can make keys, and if it
is lost, keys can't be made for this public key any more.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from burpi import ed25519  # noqa: E402
from burpi.license import FEATURES, PLANS, make_key, parse_key  # noqa: E402

# A subscription key ends a few days after the paid period, so a renewal that is a day late
# doesn't interrupt anyone. BurPi adds its own grace period on top (GRACE_DAYS).
PLAN_DAYS = {"lifetime": None, "yearly": 365 + 7, "monthly": 31 + 3}


def _read_private(path: str) -> bytes:
    raw = Path(path).expanduser().read_text(encoding="utf-8").strip()
    key = bytes.fromhex(raw)
    if len(key) != 32:
        raise SystemExit(f"{path} does not hold a 32-byte hex private key")
    return key


def keygen(args) -> None:
    out = Path(args.out).expanduser()
    if out.exists() and not args.force:
        raise SystemExit(f"{out} exists. Use --force to replace it (old keys stop working).")
    secret = ed25519.generate_private_key()
    out.write_text(secret.hex() + "\n", encoding="utf-8")
    os.chmod(out, 0o600)
    print(f"Private key written to {out}. Keep it secret and out of git.")
    print(f"Public key for burpi/license.py:\n{ed25519.public_key(secret).hex()}")


def issue(args) -> None:
    secret = _read_private(args.key)
    now = int(time.time())
    days = args.days if args.days is not None else PLAN_DAYS[args.plan]
    payload = {
        "v": 1,
        "id": args.id or f"BP-{datetime.now(timezone.utc):%Y%m%d}-{secrets.token_hex(3).upper()}",
        "to": args.to,
        "plan": args.plan,
        "iat": now,
        "exp": now + days * 86400 if days else None,
    }
    if args.features:
        unknown = set(args.features) - set(FEATURES)
        if unknown:
            raise SystemExit(f"Unknown feature(s): {', '.join(sorted(unknown))}")
        payload["features"] = args.features
    key = make_key(payload, secret)
    parse_key(key, ed25519.public_key(secret))  # never hand out a key that doesn't verify
    print(key)
    print(json.dumps(payload, ensure_ascii=False), file=sys.stderr)


def check(args) -> None:
    public = _read_public(args)
    payload = parse_key(args.license, public)
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _read_public(args) -> bytes | None:
    if args.key:
        return ed25519.public_key(_read_private(args.key))
    return None


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("keygen", help="make a new signing key pair")
    g.add_argument("--out", required=True)
    g.add_argument("--force", action="store_true")
    i = sub.add_parser("issue", help="make a license key")
    i.add_argument("--key", required=True, help="private key file")
    i.add_argument("--to", required=True, help="the buyer's name, shown in BurPi")
    i.add_argument("--plan", choices=PLANS, default="yearly", help="default: yearly (the BurPi Pro subscription)")
    i.add_argument("--days", type=int, help="override how long the key lasts (0 = forever)")
    i.add_argument("--id", help="license id (default: generated)")
    i.add_argument("--features", nargs="+", help=f"limit to these features ({', '.join(FEATURES)})")
    c = sub.add_parser("check", help="verify a license key and show what it holds")
    c.add_argument("license")
    c.add_argument("--key", help="private key file, to check against its public key")
    args = ap.parse_args(argv)
    {"keygen": keygen, "issue": issue, "check": check}[args.cmd](args)


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
