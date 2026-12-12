"""Force every GPIO output in the profile to its OFF level.

Run by systemd after BurPi stops (ExecStopPost), so the elements are off
even if the main process was killed or crashed hard:

    python -m burpi.safeoff --config /etc/burpi/config.toml --data-dir /var/lib/burpi

With ``--data-dir`` it also turns off the pins of the brewer chosen in the UI.
"""

from __future__ import annotations

import argparse
import sys

from .config import load_config


def actors_to_turn_off(config_path: str, data_dir: str | None) -> list[dict]:
    """GPIO actors of the chosen brewer, then the site profile's other pins, each pin once.

    The chosen brewer comes first: it is what actually drove the pins, so its ``active_high``
    is the one that says which level is OFF.
    """
    from .brewers import gpio_actors, resolve  # noqa: PLC0415

    actors = []
    if data_dir:
        try:
            actors += gpio_actors(resolve(config_path, data_dir)[1])
        except Exception as exc:  # noqa: BLE001 - the site pins are still turned off
            print(f"Could not read the chosen brewer: {exc}", file=sys.stderr)
    actors += gpio_actors(load_config(config_path))
    seen, out = set(), []
    for a in actors:
        if a["pin"] not in seen:
            seen.add(a["pin"])
            out.append(a)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-c", "--config", required=True)
    ap.add_argument("--data-dir", default=None)
    args = ap.parse_args(argv)
    actors = actors_to_turn_off(args.config, args.data_dir)
    try:
        from gpiozero import OutputDevice  # noqa: PLC0415
    except ImportError:
        print("gpiozero not available; nothing to do", file=sys.stderr)
        return 0
    failed = 0
    for a in actors:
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
