"""The container's entry point (burpi/container.py) and the files in docker/."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from burpi import container
from burpi.access import AccessPolicy
from burpi.config import load_config
from burpi.updater import Updater

ROOT = Path(__file__).resolve().parent.parent
PING = """
import os, signal, socket, sys, time
s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.connect(os.environ["NOTIFY_SOCKET"])
"""


@pytest.fixture(autouse=True)
def keep_signal_handlers():
    old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    yield
    for s, h in old.items():
        signal.signal(s, h)


def run(code: str, **limits) -> tuple[int, int, float]:
    """(exit code, how many times the outputs were forced off, seconds)"""
    off = []
    t = time.monotonic()
    rc = container.supervise([sys.executable, "-c", PING + code], lambda: off.append(1), **limits)
    return rc, len(off), time.monotonic() - t


def test_outputs_off_after_a_crash():
    assert run("sys.exit(3)")[:2] == (3, 1)
    assert run("os.kill(os.getpid(), signal.SIGKILL)")[:2] == (1, 1)


def test_hang_is_killed_and_outputs_go_off():
    rc, off, took = run("s.send(b'READY=1'); time.sleep(60)", watchdog_s=0.5)
    assert (rc, off) == (1, 1) and took < 10


def test_pings_keep_it_alive():
    rc, off, took = run("""
for _ in range(15): s.send(b'WATCHDOG=1'); time.sleep(0.1)""", watchdog_s=0.8, start_s=5)
    assert off == 1 and took >= 1.4


@pytest.mark.parametrize("handler, expected", [
    ("lambda *_: sys.exit(0)", 0),  # a clean stop
    ("signal.SIG_IGN", 1),          # doesn't listen: killed after stop_s, though it still pings
])
def test_docker_stop(handler, expected):
    threading.Timer(1.0, os.kill, (os.getpid(), signal.SIGTERM)).start()
    rc, off, took = run(f"""
signal.signal(signal.SIGTERM, {handler})
while True: s.send(b'WATCHDOG=1'); time.sleep(0.05)""", stop_s=0.5)
    assert (rc, off) == (expected, 1) and took < 10


def test_stops_before_docker_kills_the_container():
    assert container.STOP_S < 10  # docker stop's default; the rest is for burpi.safeoff


def test_profile_is_copied_once(tmp_path):
    with pytest.raises(container.SetupError, match="generic-biab"):
        container.find_config(tmp_path, "", simulate=False)
    with pytest.raises(container.SetupError):
        container.find_config(tmp_path, "../secret", simulate=False)
    assert container.find_config(tmp_path, "", simulate=True).parent == ROOT / "config"
    path = container.find_config(tmp_path, "generic-biab", simulate=False)
    assert load_config(path)
    path.write_text("# mine")
    assert container.find_config(tmp_path, "braumeister-plus-50", simulate=False).read_text() == "# mine"


def test_only_the_pin_header_is_accepted():
    for ok in ("pinctrl-rp1", "pinctrl-bcm2711", "pinctrl-bcm2835"):
        container.check_gpio(["/dev/gpiochip0"], label=lambda _: ok)
    with pytest.raises(container.SetupError, match="BURPI_GPIOCHIP"):
        container.check_gpio(["/dev/gpiochip0"], label=lambda _: "gpio-brcmstb@107d508500")


def test_docker_gateway_is_refused(tmp_path, monkeypatch):
    route = tmp_path / "route"
    route.write_text("Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n"
                     "eth0\t00000000\t010011AC\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
                     "eth0\t000011AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n")
    (tmp_path / "net" / "eth0").mkdir(parents=True)
    gateway = container.bridge_gateway(route, tmp_path / "net")
    assert gateway == "172.17.0.1"
    (tmp_path / "net" / "eth0" / "device").mkdir()  # a real network card: host networking
    assert container.bridge_gateway(route, tmp_path / "net") is None

    assert AccessPolicy({}).client_allowed(gateway)
    monkeypatch.setenv("BURPI_REFUSE_CLIENTS", gateway)
    policy = AccessPolicy({"allowed_networks": ["172.17.0.0/16"]})
    assert not policy.client_allowed(gateway) and not policy.client_allowed(f"::ffff:{gateway}")
    assert policy.client_allowed("192.168.1.20") and policy.client_allowed("127.0.0.1")


def test_updates_come_from_a_new_image(tmp_path, monkeypatch):
    monkeypatch.setenv("BURPI_CONTAINER", "1")
    u = Updater({}, tmp_path, fetch=lambda _: [])
    assert u.check("beta")["container"] and not u.check("beta")["can_install"]
    with pytest.raises(ValueError, match="docker compose pull"):
        u.request_install("v9.0.0")


def test_compose_file_keeps_the_safety_settings():
    text = (ROOT / "docker" / "compose.yaml").read_text()
    code = "\n".join(line.split("#")[0] for line in text.splitlines())
    assert "network_mode: host" in code and "ports:" not in code and "privileged" not in code
    assert "restart: unless-stopped" in code
    assert int(re.search(r"stop_grace_period: (\d+)s", code)[1]) > container.STOP_S + 10
    example = (ROOT / "docker" / ".env.example").read_text()
    for name in re.findall(r"\$\{(\w+)", code):
        assert f"\n{name}=" in example, name
    for p in (ROOT / "config").glob("*.toml"):
        assert p.stem in example


def test_image_has_what_burpi_reads():
    ignore = (ROOT / ".dockerignore").read_text().split()
    dockerfile = (ROOT / "Dockerfile").read_text()
    for folder in ("burpi", "web", "recipes", "config"):
        assert f"!{folder}" in ignore and f"COPY {folder} ./{folder}" in dockerfile
    subprocess.run([sys.executable, "-c", "import burpi.container"], cwd=ROOT, check=True)
