"""Prints the Sailfish package version for BurPi's __version__ (burpi/__init__.py).

The Jolla Store only takes digits and periods, and every version must be higher than the last:
0.4.0-beta.9 -> 0.4.0.9, 0.4.0-rc.1 -> 0.4.0.51, 0.4.0 -> 0.4.0.99.
"""

from __future__ import annotations

import re
from pathlib import Path


def rpm_version(version: str) -> str:
    m = re.fullmatch(r"(\d+\.\d+\.\d+)(?:-(beta|rc)\.(\d+))?", version)
    if not m:
        raise SystemExit(f"Can't make a Sailfish package version from {version}")
    base, kind, n = m.groups()
    last = 99
    if kind == "beta":
        last = min(int(n), 49)
    elif kind == "rc":
        last = min(50 + int(n), 98)
    return f"{base}.{last}"


if __name__ == "__main__":
    text = (Path(__file__).resolve().parent.parent / "burpi" / "__init__.py").read_text(encoding="utf-8")
    print(rpm_version(re.search(r'__version__ = "([^"]+)"', text)[1]))
