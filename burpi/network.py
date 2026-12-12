"""Network status and WiFi setup through NetworkManager (``nmcli``).

Raspberry Pi OS Bookworm and newer manage the network with NetworkManager, so BurPi
talks to it with ``nmcli``: it reads which links are up, scans for WiFi networks,
joins one, and sets which link carries traffic when both Ethernet and WiFi are
connected. That choice is made with route metrics: the preferred kind of link gets
the lower metric, so the kernel sends traffic out through it.

The real network is used whenever NetworkManager is there, also in simulator
mode (see ``choose_backend``). A fake network is only used in the simulator on
machines without it.

The ``burpi`` service user needs permission to change the network; the installer
adds a polkit rule for that (``deploy/burpi-network.rules``).
"""

from __future__ import annotations

import ipaddress
import logging
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

PRIORITIES = ("ethernet", "wifi")
METRIC_PREFERRED = 100   # NetworkManager's own default for Ethernet
METRIC_OTHER = 600       # ... and for WiFi
NM_TYPES = {"ethernet": "802-3-ethernet", "wifi": "802-11-wireless"}


class NetworkError(Exception):
    """A network command that failed; the message is shown in the UI."""


def split_terse(line: str) -> list[str]:
    """Split one line of ``nmcli -t`` output: fields are ':'-separated, '\\:' is a literal colon."""
    fields, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


def validate_wifi(ssid: str, password: str) -> None:
    if not isinstance(ssid, str) or not ssid or len(ssid.encode("utf-8")) > 32 or "\0" in ssid:
        raise NetworkError("The network name must be 1-32 characters")
    if not isinstance(password, str):
        raise NetworkError("The password must be text")
    if password and not (8 <= len(password) <= 63 and password.isprintable()
                         or len(password) == 64 and all(c in "0123456789abcdefABCDEF" for c in password)):
        raise NetworkError("A WiFi password has 8-63 characters")


def validate_ipv4(data: dict) -> dict:
    """Check an IP setup from the UI and return it normalised.

    ``{"method": "auto"}`` is DHCP. ``{"method": "manual", "address": "192.168.1.60",
    "prefix": "24" or "255.255.255.0", "gateway": "192.168.1.1", "dns": "1.1.1.1, 8.8.8.8"}``
    is a static address; the prefix may also be given as ``address/24``.
    """
    method = str(data.get("method", "")).strip()
    if method in ("auto", "dhcp"):
        return {"method": "auto"}
    if method not in ("manual", "static"):
        raise NetworkError("Choose DHCP or a static address")
    addr = str(data.get("address", "")).strip()
    prefix = str(data.get("prefix", "")).strip()
    if "/" in addr:
        addr, prefix = addr.split("/", 1)
    try:
        ip = ipaddress.IPv4Address(addr)
    except ValueError:
        raise NetworkError(f"'{addr}' is not an IPv4 address like 192.168.1.60") from None
    try:
        iface = ipaddress.IPv4Interface(f"{ip}/{prefix or 24}")
    except ValueError:
        raise NetworkError(f"'{prefix}' is not a subnet: use e.g. 24 or 255.255.255.0") from None
    if not 8 <= iface.network.prefixlen <= 30:
        raise NetworkError("The subnet must be between /8 and /30")
    if ip in (iface.network.network_address, iface.network.broadcast_address):
        raise NetworkError(f"{ip} can't be used by a device on {iface.network}")
    if ip.is_loopback or ip.is_multicast or ip.is_unspecified:
        raise NetworkError(f"{ip} can't be used here")
    gw = str(data.get("gateway", "")).strip()
    if gw:
        try:
            gw_ip = ipaddress.IPv4Address(gw)
        except ValueError:
            raise NetworkError(f"The gateway '{gw}' is not an IPv4 address") from None
        if gw_ip not in iface.network:
            raise NetworkError(f"The gateway {gw} is not on the same network as {iface.with_prefixlen}")
        if gw_ip == ip:
            raise NetworkError("The gateway can't be BurPi's own address")
    raw_dns = data.get("dns", "")
    parts = raw_dns if isinstance(raw_dns, list) else str(raw_dns).replace(";", ",").replace(" ", ",").split(",")
    dns = []
    for d in (str(x).strip() for x in parts):
        if not d:
            continue
        try:
            dns.append(str(ipaddress.IPv4Address(d)))
        except ValueError:
            raise NetworkError(f"The DNS server '{d}' is not an IPv4 address") from None
    if len(dns) > 3:
        raise NetworkError("Give at most three DNS servers")
    return {"method": "manual", "address": iface.with_prefixlen, "gateway": gw, "dns": dns}


def default_route_iface(route_file: str | Path = "/proc/net/route") -> str | None:
    """The interface of the IPv4 default route with the lowest metric (the one traffic uses)."""
    try:
        lines = Path(route_file).read_text().splitlines()[1:]
    except OSError:
        return None
    best = None
    for line in lines:
        f = line.split()
        if len(f) < 8 or f[1] != "00000000" or f[7] != "00000000":
            continue
        if not int(f[3], 16) & 0x1:  # RTF_UP
            continue
        metric = int(f[6])
        if best is None or metric < best[0]:
            best = (metric, f[0])
    return best[1] if best else None


# --------------------------------------------------------------------------- nmcli
class NmcliBackend:
    def __init__(self, nmcli: str = "nmcli", route_file: str | Path = "/proc/net/route"):
        self.nmcli = nmcli
        self.route_file = route_file

    def _run(self, *args: str, timeout: float = 15) -> str:
        env = {**os.environ, "LC_ALL": "C"}
        try:
            p = subprocess.run([self.nmcli, *args], capture_output=True, text=True, timeout=timeout, env=env)
        except FileNotFoundError:
            raise NetworkError("NetworkManager (nmcli) is not installed") from None
        except subprocess.TimeoutExpired:
            raise NetworkError("The network did not answer in time") from None
        if p.returncode != 0:
            msg = (p.stderr or p.stdout).strip().removeprefix("Error:").strip()
            low = msg.lower()
            if "not authorized" in low or "insufficient privileges" in low or "permission denied" in low:
                raise NetworkError("BurPi is not allowed to change the network. Run 'sudo ./deploy/install.sh' "
                                   "once (it adds /etc/polkit-1/rules.d/50-burpi-network.rules), "
                                   f"or update BurPi again. ({msg})")
            if "networkmanager is not running" in low:
                raise NetworkError("NetworkManager is not running on this system")
            raise NetworkError(msg or f"nmcli failed ({p.returncode})")
        return p.stdout

    def _rows(self, *args: str, timeout: float = 15) -> list[list[str]]:
        return [split_terse(line) for line in self._run("-t", *args, timeout=timeout).splitlines() if line]

    def devices(self) -> list[dict]:
        out = []
        for f in self._rows("-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"):
            if len(f) >= 4 and f[1] in ("ethernet", "wifi"):
                out.append({"device": f[0], "kind": f[1], "state": f[2], "connection": f[3]})
        return out

    def _ip(self, device: str) -> dict:
        """The address, prefix, gateway and DNS servers a device has right now (DHCP or static)."""
        try:
            out = self._run("-t", "-g", "IP4.ADDRESS,IP4.GATEWAY,IP4.DNS", "device", "show", device)
        except NetworkError:
            return {}
        lines = (out.splitlines() + ["", "", ""])[:3]
        first = lines[0].split("|")[0].strip()
        info: dict = {}
        if first:
            addr, _, prefix = first.partition("/")
            info["ip"] = addr
            if prefix.isdigit():
                info["prefix"] = int(prefix)
        if lines[1].strip():
            info["gateway"] = lines[1].strip()
        dns = [d.strip() for d in lines[2].split("|") if d.strip()]
        if dns:
            info["dns"] = dns
        return info

    def _active(self) -> dict[str, str]:
        """device -> UUID of the connection active on it."""
        out = {}
        for f in self._rows("-f", "UUID,TYPE,DEVICE", "connection", "show", "--active"):
            if len(f) >= 3 and f[2]:
                out[f[2]] = f[0]
        return out

    def _ipv4_setting(self, uuid: str) -> dict:
        """What the saved connection asks for: DHCP ("auto") or a static address."""
        out = self._run("-t", "-g", "ipv4.method,ipv4.addresses,ipv4.gateway,ipv4.dns", "connection", "show", uuid)
        lines = (out.splitlines() + ["", "", "", ""])[:4]
        method = lines[0].strip() or "auto"
        cfg: dict = {"method": "manual" if method == "manual" else "auto"}
        if method == "manual":
            cfg["address"] = lines[1].split(",")[0].strip()
            cfg["gateway"] = lines[2].strip()
            cfg["dns"] = [d.strip() for d in lines[3].split(",") if d.strip()]
        return cfg

    def status(self) -> dict:
        st = {"ethernet": {"present": False, "connected": False},
              "wifi": {"present": False, "connected": False}}
        for d in self.devices():
            cur = st[d["kind"]]
            connected = d["state"] == "connected"
            if cur["present"] and (cur["connected"] or not connected):
                continue  # keep the first connected device of each kind
            cur.update(present=True, connected=connected, device=d["device"],
                       connecting=d["state"].startswith("connecting"))
            if connected:
                cur.update(self._ip(d["device"]))
        try:
            active = self._active()
        except NetworkError:
            active = {}
        for kind in PRIORITIES:
            uuid = active.get(st[kind].get("device"))
            if uuid:
                try:
                    st[kind]["ipv4"] = self._ipv4_setting(uuid)
                except NetworkError:
                    pass
        wifi = st["wifi"]
        if wifi["connected"]:
            try:
                for f in self._rows("-f", "ACTIVE,SSID,SIGNAL", "device", "wifi", "list", "--rescan", "no"):
                    if len(f) >= 3 and f[0] == "yes":
                        wifi["ssid"] = f[1]
                        wifi["signal"] = int(f[2]) if f[2].isdigit() else None
                        break
            except NetworkError:
                pass
        iface = default_route_iface(self.route_file)
        st["primary"] = next((k for k in PRIORITIES if st[k].get("device") == iface and st[k]["connected"]), None)
        return st

    def ensure_wifi_on(self) -> None:
        """Raspberry Pi OS keeps the WiFi radio off until it's set up: switch it on if needed."""
        wifi = [d for d in self.devices() if d["kind"] == "wifi"]
        if not wifi:
            raise NetworkError("No WiFi adapter found")
        if all(d["state"] == "unavailable" for d in wifi):
            self._run("radio", "wifi", "on")
            for _ in range(10):  # the adapter takes a moment to come up
                time.sleep(0.5)
                if any(d["state"] != "unavailable" for d in self.devices() if d["kind"] == "wifi"):
                    return
            raise NetworkError("The WiFi adapter is switched off (rfkill). Set the WiFi country in "
                               "'sudo raspi-config' > Localisation Options > WLAN Country, then try again")

    def scan(self) -> list[dict]:
        self.ensure_wifi_on()
        try:
            rows = self._rows("-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list", "--rescan", "yes",
                              timeout=30)
        except NetworkError:
            rows = self._rows("-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list", timeout=30)
        seen: dict[str, dict] = {}
        for f in rows:
            if len(f) < 4 or not f[1]:
                continue  # hidden networks have no name to show
            net = {"ssid": f[1], "signal": int(f[2]) if f[2].isdigit() else 0,
                   "secure": f[3] not in ("", "--"), "active": f[0] == "*"}
            old = seen.get(net["ssid"])
            if not old or net["active"] or (net["signal"] > old["signal"] and not old["active"]):
                seen[net["ssid"]] = net
        return sorted(seen.values(), key=lambda n: (not n["active"], -n["signal"]))

    def connect(self, ssid: str, password: str, hidden: bool = False) -> None:
        # nmcli has no way to take the password on stdin for this command. It is only on
        # nmcli's command line while it runs, on a Pi that only the brewery uses.
        self.ensure_wifi_on()
        args = ["--wait", "40", "device", "wifi", "connect", ssid]
        if password:
            args += ["password", password]
        if hidden:
            args += ["hidden", "yes"]
        self._run(*args, timeout=50)

    def disconnect(self, device: str) -> None:
        self._run("device", "disconnect", device)

    def set_ipv4(self, kind: str, cfg: dict) -> None:
        dev = next((d for d in self.devices() if d["kind"] == kind), None)
        if not dev:
            raise NetworkError(f"No {'WiFi' if kind == 'wifi' else 'Ethernet'} adapter found")
        uuid = self._active().get(dev["device"])
        if not uuid and kind == "wifi":
            raise NetworkError("Connect to a WiFi network first, then set its IP address")
        if not uuid:  # cable unplugged: change the saved wired profile, or make one
            uuid = next((f[1] for f in self._rows("-f", "NAME,UUID,TYPE", "connection", "show")
                         if len(f) >= 3 and f[2] == NM_TYPES["ethernet"]), None)
            if not uuid:
                self._run("connection", "add", "type", "ethernet", "ifname", dev["device"], "con-name", "BurPi Ethernet")
                uuid = self._run("-t", "-g", "connection.uuid", "connection", "show", "BurPi Ethernet").strip()
            active = False
        else:
            active = True
        if cfg["method"] == "manual":
            self._run("connection", "modify", uuid, "ipv4.method", "manual", "ipv4.addresses", cfg["address"],
                      "ipv4.gateway", cfg["gateway"], "ipv4.dns", ",".join(cfg["dns"]))
        else:
            self._run("connection", "modify", uuid, "ipv4.method", "auto", "ipv4.addresses", "",
                      "ipv4.gateway", "", "ipv4.dns", "")
        if active:
            self._run("--wait", "20", "connection", "up", uuid, timeout=30)

    def apply_priority(self, priority: str) -> None:
        """Give the preferred kind of link the lower route metric on every saved connection."""
        active = {d["connection"]: d["device"] for d in self.devices() if d["state"] == "connected"}
        for f in self._rows("-f", "NAME,UUID,TYPE", "connection", "show"):
            if len(f) < 3:
                continue
            name, uuid, ctype = f[0], f[1], f[2]
            kind = next((k for k, t in NM_TYPES.items() if t == ctype), None)
            if not kind:
                continue
            want = str(METRIC_PREFERRED if kind == priority else METRIC_OTHER)
            have = self._run("-t", "-g", "ipv4.route-metric,ipv6.route-metric", "connection", "show", uuid).split()
            if have == [want, want]:
                continue
            self._run("connection", "modify", uuid, "ipv4.route-metric", want, "ipv6.route-metric", want)
            if name in active:
                try:
                    self._run("device", "reapply", active[name])
                except NetworkError as exc:
                    log.warning("Could not reapply %s: %s", active[name], exc)


# --------------------------------------------------------------------------- simulator
class SimBackend:
    """A pretend network for the simulator and tests: Ethernet plugged in, a few WiFi networks."""

    NETWORKS = [("Brewhouse", 82, True), ("Garage", 61, False), ("Neighbour 5G", 38, True)]

    def __init__(self):
        self.ethernet = True
        self.wifi_ssid: str | None = None
        self.priority = "ethernet"
        self.passwords = {"Brewhouse": "hoppy-days"}
        self.ipv4 = {"ethernet": {"method": "auto"}, "wifi": {"method": "auto"}}
        self.dhcp = {"ethernet": "192.168.1.50", "wifi": "192.168.1.51"}

    def _addr(self, kind: str) -> dict:
        cfg = self.ipv4[kind]
        if cfg["method"] == "manual":
            ip, _, prefix = cfg["address"].partition("/")
            out = {"ip": ip, "prefix": int(prefix)}
            if cfg["gateway"]:
                out["gateway"] = cfg["gateway"]
            if cfg["dns"]:
                out["dns"] = list(cfg["dns"])
        else:
            out = {"ip": self.dhcp[kind], "prefix": 24, "gateway": "192.168.1.1", "dns": ["192.168.1.1"]}
        return {**out, "ipv4": dict(cfg)}

    def status(self) -> dict:
        wifi = {"present": True, "connected": self.wifi_ssid is not None, "device": "wlan0"}
        if self.wifi_ssid:
            signal = next((s for n, s, _ in self.NETWORKS if n == self.wifi_ssid), 70)
            wifi.update(ssid=self.wifi_ssid, signal=signal, **self._addr("wifi"))
        eth = {"present": True, "connected": self.ethernet, "device": "eth0"}
        if self.ethernet:
            eth.update(self._addr("ethernet"))
        up = [k for k, s in (("ethernet", eth), ("wifi", wifi)) if s["connected"]]
        primary = self.priority if self.priority in up else (up[0] if up else None)
        return {"ethernet": eth, "wifi": wifi, "primary": primary}

    def scan(self) -> list[dict]:
        return [{"ssid": n, "signal": s, "secure": sec, "active": n == self.wifi_ssid} for n, s, sec in self.NETWORKS]

    def connect(self, ssid: str, password: str, hidden: bool = False) -> None:
        known = {n: sec for n, _, sec in self.NETWORKS}
        if ssid not in known:
            raise NetworkError(f"No network with SSID '{ssid}' found")
        if known[ssid] and password != self.passwords.get(ssid, password):
            raise NetworkError("Secrets were required, but not provided (wrong password?)")
        if known[ssid] and not password:
            raise NetworkError("This network needs a password")
        self.wifi_ssid = ssid

    def disconnect(self, device: str) -> None:
        if device == "wlan0":
            self.wifi_ssid = None

    def apply_priority(self, priority: str) -> None:
        self.priority = priority

    def set_ipv4(self, kind: str, cfg: dict) -> None:
        if kind == "wifi" and not self.wifi_ssid:
            raise NetworkError("Connect to a WiFi network first, then set its IP address")
        self.ipv4[kind] = dict(cfg)


def choose_backend(simulate: bool):
    """The real network whenever NetworkManager is there, also in simulator mode.

    The network belongs to the Pi, not to the brewer: someone trying BurPi in the simulator on
    the real Pi (no sensors wired up yet) still needs to set up WiFi. The fake network is only
    used in the simulator on machines without NetworkManager. ``BURPI_NETWORK=sim|nmcli|off``
    overrides this (tests, development on a laptop whose network should be left alone).
    """
    choice = os.environ.get("BURPI_NETWORK", "").strip().lower()
    nmcli = shutil.which("nmcli")
    if choice == "off":
        return None
    if choice == "sim":
        return SimBackend()
    if nmcli:
        return NmcliBackend(nmcli)
    if choice == "nmcli":
        log.warning("BURPI_NETWORK=nmcli, but nmcli was not found")
        return None
    return SimBackend() if simulate else None


# --------------------------------------------------------------------------- service
class NetworkService:
    """Keeps a cached network status for the UI and runs the WiFi commands."""

    REFRESH_S = 10.0

    def __init__(self, settings, simulate: bool = False, backend=None, on_change=None):
        self.settings = settings
        if backend is None:
            backend = choose_backend(simulate)
        self.backend = backend
        self.on_change = on_change
        self._lock = threading.Lock()      # guards _status
        self._cmd_lock = threading.Lock()  # one network command at a time
        self._status: dict = {}
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        if isinstance(backend, SimBackend):
            backend.priority = self.priority

    @property
    def available(self) -> bool:
        return self.backend is not None

    @property
    def priority(self) -> str:
        p = self.settings.get("network_priority", "ethernet")
        return p if p in PRIORITIES else "ethernet"

    # --- lifecycle --------------------------------------------------------
    def start(self) -> None:
        if not self.available:
            return
        self._thread = threading.Thread(target=self._loop, name="network", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=3)

    def _loop(self) -> None:
        if "network_priority" in self.settings.data:  # only touch NetworkManager if the brewer chose
            try:
                with self._cmd_lock:
                    self.backend.apply_priority(self.priority)
            except NetworkError as exc:
                log.warning("Could not apply the network priority: %s", exc)
        while not self._stop.is_set():
            self.refresh()
            self._wake.wait(self.REFRESH_S)
            self._wake.clear()

    def refresh(self) -> dict:
        try:
            st = self.backend.status() if self.available else {}
        except NetworkError as exc:
            log.debug("Network status failed: %s", exc)
            st = {"error": str(exc)}
        with self._lock:
            changed = st != self._status
            self._status = st
        if changed and self.on_change:
            self.on_change()
        return st

    # --- for the UI -------------------------------------------------------
    def status(self) -> dict:
        with self._lock:
            st = dict(self._status)
        return {"available": self.available, "simulated": isinstance(self.backend, SimBackend),
                "priority": self.priority, "primary": None,
                "ethernet": {"present": False, "connected": False},
                "wifi": {"present": False, "connected": False}, **st}

    def _need(self) -> None:
        if not self.available:
            raise NetworkError("Network setup needs NetworkManager (nmcli), which this system doesn't have")

    def scan(self) -> list[dict]:
        self._need()
        with self._cmd_lock:
            return self.backend.scan()

    def connect(self, ssid: str, password: str = "", hidden: bool = False) -> dict:
        self._need()
        validate_wifi(ssid, password)
        with self._cmd_lock:
            self.backend.connect(ssid, password, bool(hidden))
            try:
                self.backend.apply_priority(self.priority)  # the new connection gets the right metric
            except NetworkError as exc:
                log.warning("Could not apply the network priority: %s", exc)
        self.refresh()
        return self.status()

    def disconnect_wifi(self) -> dict:
        self._need()
        dev = self.status()["wifi"].get("device")
        if not dev:
            raise NetworkError("No WiFi adapter found")
        with self._cmd_lock:
            self.backend.disconnect(dev)
        self.refresh()
        return self.status()

    def set_ipv4(self, link: str, data: dict) -> dict:
        self._need()
        if link not in PRIORITIES:
            raise NetworkError(f"Link must be one of {', '.join(PRIORITIES)}")
        cfg = validate_ipv4(data)
        with self._cmd_lock:
            self.backend.set_ipv4(link, cfg)
        self.refresh()
        return self.status()

    def set_priority(self, priority: str) -> dict:
        if priority not in PRIORITIES:
            raise NetworkError(f"Priority must be one of {', '.join(PRIORITIES)}")
        self.settings.set("network_priority", priority)
        if self.available:
            with self._cmd_lock:
                self.backend.apply_priority(priority)
            self.refresh()
        return self.status()
