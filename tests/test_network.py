import json
import threading
import urllib.request
from pathlib import Path

import pytest

from burpi.app import Brewery
from burpi.config import Settings, load_config
from burpi import network
from burpi.network import (METRIC_OTHER, METRIC_PREFERRED, NetworkError, NetworkService, NmcliBackend,
                           default_route_iface, split_terse, validate_ipv4, validate_wifi)
from burpi.server import make_server

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "config" / "braumeister-plus-50.toml"

ROUTES = """Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
wlan0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0
eth0\t00000000\t0101A8C0\t0003\t0\t0\t100\t00000000\t0\t0\t0
eth0\t0001A8C0\t00000000\t0001\t0\t0\t100\t00FFFFFF\t0\t0\t0
"""


def test_split_terse_handles_escaped_colons():
    assert split_terse(r"yes:My\:Net:72") == ["yes", "My:Net", "72"]
    assert split_terse("::") == ["", "", ""]


def test_default_route_picks_lowest_metric(tmp_path):
    f = tmp_path / "route"
    f.write_text(ROUTES)
    assert default_route_iface(f) == "eth0"
    f.write_text(ROUTES.replace("\t100\t00000000", "\t700\t00000000"))
    assert default_route_iface(f) == "wlan0"
    assert default_route_iface(tmp_path / "missing") is None


def test_wifi_validation():
    validate_wifi("Brewhouse", "")
    validate_wifi("Brewhouse", "12345678")
    validate_wifi("Brewhouse", "0123456789abcdef" * 4)
    for ssid, pw in [("", "12345678"), ("x" * 33, ""), ("ok", "short"), ("ok", "x" * 64), ("ok", "bad\npassword")]:
        with pytest.raises(NetworkError):
            validate_wifi(ssid, pw)


class FakeNmcli(NmcliBackend):
    """Answers nmcli commands from a table and records the ones that change something."""

    def __init__(self, route_file, metrics=None):
        super().__init__("nmcli", route_file)
        self.calls = []
        self.metrics = metrics or {"u-eth": "-1", "u-wifi": "-1"}
        self.ipv4 = {"u-wifi": "manual\n192.168.1.60/24\n192.168.1.1\n1.1.1.1,8.8.8.8\n"}

    def _run(self, *args, timeout=15):
        a = list(args)
        if a == ["-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"]:
            return ("eth0:ethernet:connected:Wired connection 1\nwlan0:wifi:connected:Brew\\:house\n"
                    "lo:loopback:connected (externally):lo\np2p-dev-wlan0:wifi-p2p:disconnected:\n")
        if a[:4] == ["-t", "-g", "IP4.ADDRESS,IP4.GATEWAY,IP4.DNS", "device"]:
            return {"eth0": "192.168.1.50/24\n192.168.1.1\n192.168.1.1 | 1.1.1.1\n",
                    "wlan0": "192.168.1.51/24 | 10.0.0.2/8\n\n\n"}[a[-1]]
        if a == ["-t", "-f", "UUID,TYPE,DEVICE", "connection", "show", "--active"]:
            return "u-eth:802-3-ethernet:eth0\nu-wifi:802-11-wireless:wlan0\nu-lo:loopback:lo\n"
        if a[:3] == ["-t", "-g", "ipv4.method,ipv4.addresses,ipv4.gateway,ipv4.dns"]:
            return self.ipv4.get(a[-1], "auto\n\n\n\n")
        if a[:6] == ["-t", "-f", "ACTIVE,SSID,SIGNAL", "device", "wifi", "list"]:
            return "no:Other:40\nyes:Brew\\:house:77\n"
        if a[:6] == ["-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list"]:
            return " :Garage:60:\n*:Brew\\:house:77:WPA2\n :Brew\\:house:30:WPA2\n ::90:WPA2\n :Far:80:WPA1 WPA2\n"
        if a == ["-t", "-f", "NAME,UUID,TYPE", "connection", "show"]:
            return "Wired connection 1:u-eth:802-3-ethernet\nBrew\\:house:u-wifi:802-11-wireless\nlo:u-lo:loopback\n"
        if a[:3] == ["-t", "-g", "ipv4.route-metric,ipv6.route-metric"]:
            m = self.metrics[a[-1]]
            return f"{m}\n{m}\n"
        self.calls.append(a)
        if a[:3] == ["connection", "modify", "u-eth"] or a[:3] == ["connection", "modify", "u-wifi"]:
            self.metrics[a[2]] = a[4]
        return ""


@pytest.fixture
def routes(tmp_path):
    f = tmp_path / "route"
    f.write_text(ROUTES)
    return f


def test_nmcli_status_and_scan(routes):
    nm = FakeNmcli(routes)
    st = nm.status()
    assert st["primary"] == "ethernet"
    assert st["ethernet"] == {"present": True, "connected": True, "device": "eth0", "connecting": False,
                              "ip": "192.168.1.50", "prefix": 24, "gateway": "192.168.1.1",
                              "dns": ["192.168.1.1", "1.1.1.1"], "ipv4": {"method": "auto"}}
    assert st["wifi"]["ipv4"] == {"method": "manual", "address": "192.168.1.60/24", "gateway": "192.168.1.1",
                                  "dns": ["1.1.1.1", "8.8.8.8"]}
    assert st["wifi"]["ssid"] == "Brew:house"
    assert st["wifi"]["signal"] == 77
    assert st["wifi"]["ip"] == "192.168.1.51"
    nets = nm.scan()
    assert [n["ssid"] for n in nets] == ["Brew:house", "Far", "Garage"]  # connected first, then by signal
    assert nets[0]["active"] and nets[0]["secure"] and not nets[2]["secure"]


def test_priority_sets_route_metrics_once(routes):
    nm = FakeNmcli(routes)
    nm.apply_priority("wifi")
    assert nm.metrics == {"u-eth": str(METRIC_OTHER), "u-wifi": str(METRIC_PREFERRED)}
    assert ["device", "reapply", "wlan0"] in nm.calls and ["device", "reapply", "eth0"] in nm.calls
    nm.calls.clear()
    nm.apply_priority("wifi")
    assert nm.calls == []  # nothing changes, so nothing is touched


def test_connect_passes_password_only_as_argument(routes, tmp_path):
    nm = FakeNmcli(routes)
    net = NetworkService(Settings(tmp_path / "s.json"), backend=nm)
    net.connect("Brewhouse", "hoppy-days")
    assert nm.calls[0] == ["--wait", "40", "device", "wifi", "connect", "Brewhouse", "password", "hoppy-days"]
    with pytest.raises(NetworkError):
        net.connect("Brewhouse", "short")


def test_no_networkmanager_means_unavailable(tmp_path):
    net = NetworkService(Settings(tmp_path / "s.json"), backend=None)
    assert net.status()["available"] is False
    with pytest.raises(NetworkError):
        net.scan()


def test_network_api_in_simulator(tmp_path, monkeypatch):
    monkeypatch.setenv("BURPI_NETWORK", "sim")  # never the machine's real network in tests
    b = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    b.network.refresh()
    server = make_server(b, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/api"

    def call(path, body=None):
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-BurPi": "1"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        _, snap = call("/state")
        assert snap["network"]["primary"] == "ethernet"
        assert snap["kettles"][0]["target_tolerance_c"] > 0
        _, nets = call("/network/scan")
        assert "Brewhouse" in [n["ssid"] for n in nets]
        code, err = call("/network/connect", {"ssid": "Brewhouse", "password": "wrong-password"})
        assert code == 400 and "password" in err["error"]
        code, st = call("/network/connect", {"ssid": "Brewhouse", "password": "hoppy-days"})
        assert code == 200 and st["wifi"]["ssid"] == "Brewhouse" and st["primary"] == "ethernet"
        _, st = call("/network/priority", {"priority": "wifi"})
        assert st["primary"] == "wifi" and st["priority"] == "wifi"
        assert b.settings.get("network_priority") == "wifi"
        assert call("/network/priority", {"priority": "carrier-pigeon"})[0] == 400
        code, st = call("/network/ip", {"link": "ethernet", "method": "manual", "address": "192.168.1.70/24",
                                        "gateway": "192.168.1.1", "dns": "1.1.1.1"})
        assert code == 200 and st["ethernet"]["ip"] == "192.168.1.70" and st["ethernet"]["ipv4"]["method"] == "manual"
        code, err = call("/network/ip", {"link": "ethernet", "method": "manual", "address": "nope"})
        assert code == 400 and "IPv4" in err["error"]
        _, st = call("/network/ip", {"link": "ethernet", "method": "auto"})
        assert st["ethernet"]["ip"] == "192.168.1.50"
        _, st = call("/network/disconnect", {})
        assert not st["wifi"]["connected"] and st["primary"] == "ethernet"
    finally:
        server.shutdown()
        b.close()


def test_real_network_is_used_whenever_networkmanager_is_there(monkeypatch):
    monkeypatch.delenv("BURPI_NETWORK", raising=False)
    monkeypatch.setattr(network.shutil, "which", lambda name: "/usr/bin/nmcli")
    assert isinstance(network.choose_backend(simulate=True), NmcliBackend)  # simulator on a real Pi
    assert isinstance(network.choose_backend(simulate=False), NmcliBackend)
    monkeypatch.setattr(network.shutil, "which", lambda name: None)
    assert isinstance(network.choose_backend(simulate=True), network.SimBackend)
    assert network.choose_backend(simulate=False) is None
    monkeypatch.setenv("BURPI_NETWORK", "off")
    assert network.choose_backend(simulate=True) is None


def test_wifi_radio_is_switched_on_before_scanning(routes, monkeypatch):
    monkeypatch.setattr(network.time, "sleep", lambda s: None)

    class RadioOff(FakeNmcli):
        radio = False

        def _run(self, *args, timeout=15):
            if list(args) == ["-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"]:
                return f"eth0:ethernet:connected:Wired\nwlan0:wifi:{'disconnected' if self.radio else 'unavailable'}:\n"
            if list(args) == ["radio", "wifi", "on"]:
                self.radio = True
            return super()._run(*args, timeout=timeout)

    nm = RadioOff(routes)
    assert nm.scan()
    assert ["radio", "wifi", "on"] in nm.calls


def test_permission_errors_explain_the_fix(monkeypatch):
    class P:
        returncode, stdout = 1, ""
        stderr = "Error: Failed to add/activate new connection: Not authorized to control networking."
    monkeypatch.setattr(network.subprocess, "run", lambda *a, **kw: P())
    with pytest.raises(NetworkError, match="polkit"):
        NmcliBackend("nmcli").connect("Brewhouse", "hoppy-days")


def test_ipv4_validation():
    assert validate_ipv4({"method": "dhcp"}) == {"method": "auto"}
    assert validate_ipv4({"method": "static", "address": "192.168.1.60", "prefix": "255.255.255.0",
                          "gateway": "192.168.1.1", "dns": "1.1.1.1; 8.8.8.8"}) == {
        "method": "manual", "address": "192.168.1.60/24", "gateway": "192.168.1.1", "dns": ["1.1.1.1", "8.8.8.8"]}
    assert validate_ipv4({"method": "manual", "address": "10.0.0.5/8"})["address"] == "10.0.0.5/8"
    bad = [{"method": "magic"}, {"method": "manual", "address": "192.168.1.300"},
           {"method": "manual", "address": "192.168.1.0", "prefix": "24"},
           {"method": "manual", "address": "192.168.1.255", "prefix": "24"},
           {"method": "manual", "address": "192.168.1.60", "prefix": "33"},
           {"method": "manual", "address": "192.168.1.60", "gateway": "10.0.0.1"},
           {"method": "manual", "address": "192.168.1.60", "gateway": "192.168.1.60"},
           {"method": "manual", "address": "192.168.1.60", "dns": "dns.example"},
           {"method": "manual", "address": "192.168.1.60", "dns": "1.1.1.1 1.0.0.1 8.8.8.8 8.8.4.4"}]
    for b in bad:
        with pytest.raises(NetworkError):
            validate_ipv4(b)


def test_static_ip_and_back_to_dhcp(routes, tmp_path):
    nm = FakeNmcli(routes)
    net = NetworkService(Settings(tmp_path / "s.json"), backend=nm)
    net.set_ipv4("ethernet", {"method": "manual", "address": "192.168.1.60", "prefix": "24",
                              "gateway": "192.168.1.1", "dns": "1.1.1.1"})
    assert nm.calls[0] == ["connection", "modify", "u-eth", "ipv4.method", "manual", "ipv4.addresses",
                           "192.168.1.60/24", "ipv4.gateway", "192.168.1.1", "ipv4.dns", "1.1.1.1"]
    assert nm.calls[1] == ["--wait", "20", "connection", "up", "u-eth"]
    nm.calls.clear()
    net.set_ipv4("wifi", {"method": "auto"})
    assert nm.calls[0] == ["connection", "modify", "u-wifi", "ipv4.method", "auto", "ipv4.addresses", "",
                           "ipv4.gateway", "", "ipv4.dns", ""]
    with pytest.raises(NetworkError):
        net.set_ipv4("bluetooth", {"method": "auto"})
