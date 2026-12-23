"""Prints the Sailfish package version for BurPi's __version__ (burpi/__init__.py).

The Jolla Store only takes major.minor.patch, in digits, and every version must be higher than the
last. So the patch number holds BurPi's patch number times 100, plus the beta or rc:
0.4.0-beta.9 -> 0.4.9, 0.4.0-rc.1 -> 0.4.51, 0.4.0 -> 0.4.99, 0.4.1-beta.1 -> 0.4.101.
"""

from __future__ import annotations

import re
from pathlib import Path


def rpm_version(version: str) -> str:
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-(beta|rc)\.(\d+))?", version)
    if not m:
        raise SystemExit(f"Can't make a Sailfish package version from {version}")
    major, minor, patch, kind, n = m.groups()
    number = int(n or 0)
    if kind and not 1 <= number <= (49 if kind == "beta" else 48):
        raise SystemExit(f"No room for {version} between the Sailfish package versions")
    last = {"beta": number, "rc": 50 + number, None: 99}[kind]
    return f"{major}.{minor}.{int(patch) * 100 + last}"


if __name__ == "__main__":
    text = (Path(__file__).resolve().parent.parent / "burpi" / "__init__.py").read_text(encoding="utf-8")
    print(rpm_version(re.search(r'__version__ = "([^"]+)"', text)[1]))
