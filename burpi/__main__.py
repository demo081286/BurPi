"""Run BurPi:  python -m burpi --config config/braumeister-plus-50.toml [--sim --speed 30]"""

from __future__ import annotations

import argparse
import logging
import signal
import threading
from pathlib import Path

from .app import Brewery
from .config import load_config
from .server import make_server

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "braumeister-plus-50.toml"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="burpi", description="BurPi brewery controller")
    ap.add_argument("-c", "--config", default=str(DEFAULT_CONFIG), help="machine profile (TOML)")
    ap.add_argument("--sim", action="store_true", help="simulate the hardware")
    ap.add_argument("--speed", type=float, default=1.0, help="simulator time factor, e.g. 30")
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(args.config)
    simulate = args.sim or cfg.get("simulator", {}).get("enabled", False)
    bcfg = cfg["burpi"]
    brewery = Brewery(cfg, simulate=simulate, speed=args.speed, data_dir=args.data_dir)
    host = args.host or bcfg.get("host", "0.0.0.0")
    port = args.port or bcfg.get("port", 8080)
    server = make_server(brewery, host, port)

    def shutdown(*_):
        server.shutting_down = True
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    brewery.start()
    mode = f"SIMULATOR x{brewery.speed:g}" if simulate else "HARDWARE"
    logging.info("BurPi running on http://%s:%s (%s, profile: %s)", host, port, mode, brewery.name)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        brewery.close()
        server.server_close()
        logging.info("BurPi stopped; all outputs off")


if __name__ == "__main__":
    main()
