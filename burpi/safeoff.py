"""Force every GPIO output in the profile to its OFF level.

Run by systemd after BurPi stops (ExecStopPost), so the elements are off
even if the main process was killed or crashed hard:

    python -m burpi.safeoff --config /etc/burpi/config.toml
"""

from __future__ import annotations

import argparse
import sys

from .config import load_config


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-c", "--config", required=True)
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    try:
        from gpiozero import OutputDevice  # noqa: PLC0415
    except ImportError:
        print("gpiozero not available; nothing to do", file=sys.stderr)
        return 0
    failed = 0
    for a in cfg["actors"]:
        if a.get("driver") != "gpio":
            continue
        try:
            dev = OutputDevice(a["pin"], active_high=a.get("active_high", True), initial_value=False)
            dev.off()
            dev.close()
            print(f"{a['id']} (GPIO{a['pin']}) off")
        except Exception as exc:  # keep going: turn off as much as possible
            failed += 1
            print(f"{a['id']} (GPIO{a['pin']}) FAILED: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
