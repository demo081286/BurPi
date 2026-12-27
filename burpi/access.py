"""Who may talk to BurPi.

BurPi switches kilowatts of heating, so the API must only be usable from the
brewery's own network: the touch screen, phones, tablets and PCs at home.
Three checks run on every request:

1. **Client address** - only loopback and private/link-local addresses
   (192.168.x.x, 10.x.x.x, 172.16-31.x.x, fe80::, fd00::/8 ...), plus any
   extra networks listed in ``[security] allowed_networks`` (e.g. a VPN).
   In a container, ``BURPI_REFUSE_CLIENTS`` names Docker's own gateway, which stands in for
   callers from anywhere (set by burpi/container.py); it is refused whatever the lists say.
2. **Host header** - blocks DNS rebinding, where a web page on the internet
   points its own domain at the Pi's address. Allowed: IP addresses,
   ``localhost``, the Pi's hostname, ``*.local`` / ``*.lan`` / ``*.home.arpa``
   and anything in ``[security] allowed_hosts``.
3. **Cross-site requests** - any web page can make a browser send a POST to
   http://192.168.1.50:8080 ("CSRF"). Commands (POST/DELETE) must therefore
   carry the ``X-BurPi`` header, which browsers refuse to send cross-site
   without the server's permission, and an ``Origin`` header, when present,
   must match the host the request was sent to.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse

LOCAL_SUFFIXES = (".local", ".lan", ".home.arpa", ".localdomain")
COMMAND_HEADER = "X-BurPi"


def _split_host(host: str) -> str:
    """'burpi.local:8080' -> 'burpi.local', '[fe80::1]:8080' -> 'fe80::1'."""
    host = host.strip().lower()
    if host.startswith("["):
        return host[1:].split("]", 1)[0]
    if host.count(":") == 1:
        host = host.split(":", 1)[0]
    return host.rstrip(".")


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


class AccessPolicy:
    def __init__(self, cfg: dict | None = None):
        cfg = cfg or {}
        self.networks = [ipaddress.ip_network(n, strict=False) for n in cfg.get("allowed_networks", [])]
        self.refused = {ipaddress.ip_address(a) for a in os.environ.get("BURPI_REFUSE_CLIENTS", "").split()}
        hostname = socket.gethostname().lower()
        self.hosts = {"localhost", hostname, hostname.split(".")[0]}
        self.hosts.update(h.lower().rstrip(".") for h in cfg.get("allowed_hosts", []))

    def client_allowed(self, addr: str) -> bool:
        try:
            ip = ipaddress.ip_address(addr.split("%", 1)[0])
        except ValueError:
            return False
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if ip in self.refused:
            return False
        if ip.is_loopback or ip.is_link_local or (ip.is_private and not ip.is_unspecified):
            return True
        return any(ip in n for n in self.networks)

    def host_allowed(self, host: str | None) -> bool:
        if not host:
            return True  # HTTP/1.0 clients (curl -0, scripts); browsers always send Host
        name = _split_host(host)
        return _is_ip(name) or name in self.hosts or name.endswith(LOCAL_SUFFIXES)

    def check(self, method: str, client: str, headers) -> str | None:
        """Return None if the request may proceed, else a short reason."""
        if not self.client_allowed(client):
            return "Only devices on the local network can use BurPi"
        host = headers.get("Host")
        if not self.host_allowed(host):
            return "Unknown host name; add it to [security] allowed_hosts"
        if method in ("GET", "HEAD"):
            return None
        if headers.get(COMMAND_HEADER) is None:
            return f"Commands need the {COMMAND_HEADER} header"
        origin = headers.get("Origin")
        if origin and origin != "null":
            o = urlparse(origin)
            if not host or o.netloc.lower() != host.strip().lower():
                return "Cross-site request refused"
        elif origin == "null":
            return "Cross-site request refused"
        return None
