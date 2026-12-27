"""Runs BurPi inside a container (the image's entry point), in place of systemd.

    docker run ... ghcr.io/demo081286/burpi [burpi options, e.g. --sim --speed 30]

On a normal install systemd restarts a hung BurPi and forces every output off when it stops, however
it stopped (deploy/burpi.service). A container has no systemd, so this small parent process does the
same: it starts BurPi, listens for its watchdog pings, and always runs ``burpi.safeoff`` afterwards.
Docker's restart policy then starts the container again.

It can't help if the container itself is killed (``docker kill``, ``docker rm -f``): then nothing in it
gets to run. docs/docker.md warns about that.
"""

from __future__ import annotations

import array
import fcntl
import logging
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from .config import load_config
from .network import default_route_iface

log = logging.getLogger("burpi.container")

DATA_DIR = Path("/data")
PROFILES = Path(__file__).resolve().parent.parent / "config"
# The same limits as deploy/burpi.service, except for STOP_S: Docker kills the whole container 10 s
# after "docker stop" by default, and the outputs must be off before that.
WATCHDOG_S = 10.0
START_S = 90.0
STOP_S = 7.0

GPIO_CHIPS = ("/dev/gpiochip0", "/dev/gpiochip4")  # the ones gpiozero opens (4 on a Pi 5)
GPIO_GET_CHIPINFO = 0x8044B401  # struct gpiochip_info: name[32], label[32], lines


class SetupError(Exception):
    """The container is set up wrong; the message says what to change."""


def find_config(data_dir: Path, profile: str, simulate: bool) -> Path:
    """The site profile in the data folder, made from the built-in ``profile`` the first time."""
    path = data_dir / "config.toml"
    if path.exists():
        return path
    names = sorted(p.stem for p in PROFILES.glob("*.toml"))
    if not profile:
        if simulate:
            return PROFILES / "braumeister-plus-50.toml"
        raise SetupError(f"Set BURPI_PROFILE to your machine ({', '.join(names)}), "
                         "or add --sim to try BurPi without hardware")
    if profile not in names:
        raise SetupError(f"Unknown BURPI_PROFILE '{profile}'. Choose one of: {', '.join(names)}")
    data_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    shutil.copyfile(PROFILES / f"{profile}.toml", tmp)
    tmp.replace(path)
    log.info("Created %s from the %s profile", path, profile)
    return path


def chip_label(path: str) -> str:
    buf = array.array("B", bytes(68))
    fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
    try:
        fcntl.ioctl(fd, GPIO_GET_CHIPINFO, buf, True)
    finally:
        os.close(fd)
    return struct.unpack("32s32sI", buf.tobytes())[1].split(b"\0")[0].decode(errors="replace")


def check_gpio(chips, label=chip_label) -> None:
    """Refuse a GPIO chip that isn't the Pi's 40-pin header.

    A Pi 5 has several, and their numbers depend on the kernel. On the wrong one "GPIO17" is a
    line somewhere else on the board.
    """
    for path in chips:
        try:
            name = label(path)
        except OSError as exc:
            raise SetupError(f"Can't use {path} as a GPIO chip: {exc.strerror}") from None
        if not name.startswith("pinctrl-"):
            raise SetupError(f"{path} is '{name}', not the Pi's pin header. Set BURPI_GPIOCHIP to the chip "
                             "that 'gpiodetect' lists as pinctrl-rp1 (Pi 5) or pinctrl-bcm... (older)")


def bridge_gateway(route_file: str | Path = "/proc/net/route",
                   sys_net: str | Path = "/sys/class/net") -> str | None:
    """The default gateway if the container has its own network, None with host networking.

    A physical network card has a ``device`` entry in /sys; a container's virtual one doesn't.
    """
    iface = default_route_iface(route_file)
    if iface is None or (Path(sys_net) / iface / "device").exists():
        return None
    for line in Path(route_file).read_text().splitlines()[1:]:
        f = line.split()
        if f[0] == iface and f[1] == "00000000":
            return socket.inet_ntoa(struct.pack("=L", int(f[2], 16)))
    return None


def supervise(cmd: list[str], safe_off, env: dict | None = None, watchdog_s: float = WATCHDOG_S,
              start_s: float = START_S, stop_s: float = STOP_S) -> int:
    """Run ``cmd`` until it ends, hangs or we are told to stop. ``safe_off`` always runs afterwards."""
    stopping = False

    def on_signal(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    with tempfile.TemporaryDirectory(prefix="burpi-") as tmp, \
            socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notify:
        notify.bind(f"{tmp}/notify")
        notify.settimeout(0.25)
        # Its own session, so Ctrl+C in a terminal reaches BurPi once, through us.
        child = subprocess.Popen(cmd, env={**(os.environ if env is None else env),
                                           "NOTIFY_SOCKET": f"{tmp}/notify"}, start_new_session=True)
        hung = told = False
        deadline = time.monotonic() + start_s
        try:
            while child.poll() is None:
                if stopping and not told:
                    told = True
                    child.terminate()
                    deadline = time.monotonic() + stop_s
                try:
                    notify.recv(256)
                    if not told:
                        deadline = time.monotonic() + watchdog_s
                except TimeoutError:
                    pass
                if time.monotonic() > deadline:
                    log.error("BurPi %s; killing it", "did not stop in time" if told else "hangs")
                    hung = True
                    break
        finally:
            if child.poll() is None:
                child.kill()
            child.wait()
            safe_off()
    if told and not hung:
        return 0
    return child.returncode if child.returncode > 0 else 1


def healthcheck() -> int:
    path = DATA_DIR / "config.toml"
    cfg = load_config(path)["burpi"] if path.exists() else {}
    host = cfg.get("host", "0.0.0.0")
    host = "127.0.0.1" if host == "0.0.0.0" else host
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{host}:{cfg.get('port', 8080)}/api/state", timeout=4) as r:
            return 0 if r.status == 200 else 1
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["--healthcheck"]:
        return healthcheck()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    simulate = "--sim" in args
    chips = [c for c in GPIO_CHIPS if os.path.exists(c)]
    try:
        config = find_config(DATA_DIR, os.environ.get("BURPI_PROFILE", "").strip(), simulate)
        check_gpio(chips)
    except (SetupError, OSError) as exc:
        log.error("%s", exc)
        return 1
    where = ["--config", str(config), "--data-dir", str(DATA_DIR)]

    def safe_off() -> None:
        if not chips:
            return  # no GPIO in this container, so nothing it could have switched on
        try:
            subprocess.run([sys.executable, "-m", "burpi.safeoff", *where], timeout=10)
        except subprocess.TimeoutExpired:
            log.error("Could not confirm that every output is off")

    env = dict(os.environ)
    if chips:
        # Docker hides who is calling when it forwards a published port through its own proxy (IPv6,
        # for one): everybody, also from the internet, then seems to be the gateway on a private
        # address. See burpi/access.py.
        gateway = bridge_gateway()
        if gateway:
            env["BURPI_REFUSE_CLIENTS"] = gateway
            log.warning("Not using the host's network. Requests that Docker forwards from %s are refused; "
                        "use network_mode: host (docs/docker.md)", gateway)
        # A container that was killed never got to switch its outputs off.
        safe_off()
    elif not simulate:
        log.warning("No GPIO chip in this container. BurPi can only run its simulator; see docs/docker.md")
    return supervise([sys.executable, "-m", "burpi", *where, *args], safe_off, env)


if __name__ == "__main__":
    raise SystemExit(main())
