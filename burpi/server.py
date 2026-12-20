"""HTTP API + live updates (Server-Sent Events) + the web UI. Standard library only."""

from __future__ import annotations

import json
import logging
import mimetypes
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .access import AccessPolicy
from .app import Brewery, CommandError
from .brewfather.client import BrewfatherError
from .license import ProRequired
from .network import NetworkError

log = logging.getLogger(__name__)

WEB_ROOT = Path(__file__).resolve().parent.parent / "web"
MAX_BODY = 2 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    server_version = "BurPi"
    access: AccessPolicy  # set on the subclass in make_server()

    @property
    def runtime(self):
        return self.server.runtime

    @property
    def brewery(self) -> Brewery:
        # Looked up per request: choosing another brewer in the UI replaces the Brewery.
        return self.server.runtime.brewery

    def log_message(self, fmt, *args):  # quieter than the default
        log.debug("%s - %s", self.address_string(), fmt % args)

    # --- plumbing ---------------------------------------------------------
    def _send_json(self, data, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, body: bytes, filename: str, ctype: str) -> None:
        """A download: the browser (or phone) saves it as ``filename``."""
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        self._send_json({"error": message}, status)

    def _body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise CommandError("Request too large")
        return self.rfile.read(length) if length else b""

    def _json_body(self) -> dict:
        raw = self._body()
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise CommandError("Body must be JSON") from None
        if not isinstance(data, dict):
            raise CommandError("Body must be a JSON object")
        return data

    def _parts(self) -> list[str]:
        path = urlparse(self.path).path
        return [unquote(p) for p in path.strip("/").split("/") if p]

    def _dispatch(self, method: str) -> None:
        denied = self.access.check(method, self.client_address[0], self.headers)
        if denied:
            log.warning("Refused %s %s from %s: %s", method, self.path, self.client_address[0], denied)
            return self._error(HTTPStatus.FORBIDDEN, denied)
        parts = self._parts()
        try:
            if parts[:1] == ["api"]:
                self._api(method, parts[1:])
            elif method == "GET":
                self._static(parts)
            else:
                self._error(HTTPStatus.METHOD_NOT_ALLOWED, "Method not allowed")
        except CommandError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except NetworkError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except ProRequired as exc:
            self._send_json({"error": str(exc), "pro_required": True, "feature": exc.feature},
                            HTTPStatus.PAYMENT_REQUIRED)
        except BrewfatherError as exc:
            self._error(exc.status if exc.status in (400, 404) else HTTPStatus.BAD_GATEWAY, str(exc))
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            log.exception("Request failed: %s %s", method, self.path)
            try:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "Internal error")
            except OSError:
                pass

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    # --- static files -----------------------------------------------------
    def _static(self, parts: list[str]) -> None:
        rel = "/".join(parts) or "index.html"
        path = (WEB_ROOT / rel).resolve()
        if WEB_ROOT not in path.parents and path != WEB_ROOT or not path.is_file():
            path = WEB_ROOT / "index.html"  # single-page app fallback
        body = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    # --- API --------------------------------------------------------------
    def _api(self, method: str, p: list[str]) -> None:
        b = self.brewery
        if not p:
            return self._error(404, "Unknown endpoint")
        route = (method, p[0])

        if route == ("GET", "state"):
            with b.lock:
                return self._send_json(b.snapshot())
        if route == ("GET", "stream"):
            return self._stream()
        if route == ("GET", "history") and len(p) == 2:
            return self._send_json({"kettle": p[1], "points": b.history_for(p[1])})

        if route == ("GET", "recipes"):
            if len(p) == 1:
                return self._send_json(b.recipes.list())
            r = b.recipes.get(p[1])
            return self._send_json(r) if r else self._error(404, "Recipe not found")
        if route == ("POST", "recipes"):
            if len(p) == 2 and p[1] == "import":
                text = self._body().decode("utf-8", errors="replace")
                return self._send_json({"imported": b.import_beerxml(text)})
            data = self._json_body()
            overwrite = bool(data.pop("_overwrite", True))
            return self._send_json(b.recipes.save(data, overwrite=overwrite))
        if route == ("DELETE", "recipes") and len(p) == 2:
            if b.session and b.session.active and b.session.recipe.get("id") == p[1]:
                raise CommandError("This recipe is being brewed right now")
            return self._send_json({"deleted": b.recipes.delete(p[1])})

        if p[0] == "brews":
            return self._brews(method, p[1:])
        if p[0] == "usb":
            return self._usb(method, p[1:])
        if p[0] == "brewers":
            return self._brewers(method, p[1:])
        if p[0] == "brewfather":
            return self._brewfather(method, p[1:])
        if p[0] == "license" and len(p) == 1:
            return self._license(method)
        if p[0] == "network":
            return self._network(method, p[1:])

        if route == ("GET", "whats_new") and len(p) == 1:
            return self._send_json(b.whats_new())
        if route == ("POST", "welcome") and len(p) == 2 and p[1] == "done":
            b.finish_welcome()
            with b.lock:
                return self._send_json(b.snapshot())

        if route == ("GET", "update") and len(p) == 1:
            refresh = parse_qs(urlparse(self.path).query).get("refresh") == ["1"]
            return self._send_json(b.update_info(refresh=refresh))
        if route == ("POST", "update") and len(p) == 2:
            data = self._json_body()
            if p[1] == "channel":
                b.set_update_channel(str(data.get("channel", "")))
                return self._send_json(b.update_info())
            if p[1] == "install":
                b.request_update(str(data.get("tag", "")))
                return self._send_json({"requested": True})
            if p[1] == "rollback":
                b.request_rollback(str(data.get("version", "")))
                return self._send_json({"requested": True})
            return self._error(404, "Unknown endpoint")

        if method == "POST":
            data = self._json_body() if p and p[0] != "recipes" else {}
            if p[0] == "kettles" and len(p) == 2:
                b.kettle_command(p[1], mode=data.get("mode"), target=data.get("target"),
                                 power=data.get("power"), pumps=data.get("pumps"))
            elif p[0] == "autotune" and len(p) == 2:
                b.start_autotune(p[1], data.get("target"), data.get("power"))
            elif p[0] == "autotune" and len(p) == 3 and p[2] == "cancel":
                b.cancel_autotune(p[1])
            elif p[0] == "switches" and len(p) == 2:
                b.set_switch(p[1], bool(data.get("on")))
            elif p[0] == "stop":
                b.emergency_stop()
            elif p[0] == "faults" and p[1:] == ["ack"]:
                return self._send_json({"still_active": b.acknowledge_faults()})
            elif p[0] == "session" and p[1:] == ["start"]:
                b.start_session(str(data.get("recipe_id", "")), data.get("kettle_id"))
            elif p[0] == "session" and len(p) == 2:
                b.session_command(p[1])
            elif p[0] == "settings":
                b.update_settings(data)
            elif p[0] == "sim" and len(p) == 2:
                b.sim_command(p[1], dry=data.get("dry"), disconnected=data.get("disconnected"),
                              water_c=data.get("water_c"))
            else:
                return self._error(404, "Unknown endpoint")
            with b.lock:
                return self._send_json(b.snapshot())

        self._error(404, "Unknown endpoint")

    def _brewers(self, method: str, p: list[str]) -> None:
        rt = self.runtime
        if method == "GET" and not p:
            return self._send_json(rt.info())
        if method == "GET" and len(p) == 1:
            return self._send_json(rt.store.spec(p[0]))
        if method == "POST" and p == ["activate"]:
            data = self._json_body()
            return self._send_json(rt.activate(str(data.get("brewer", "")), bool(data.get("simulate"))))
        if method == "POST" and len(p) <= 1:
            return self._send_json(rt.save(self._json_body(), p[0] if p else None))
        if method == "DELETE" and len(p) == 1:
            return self._send_json(rt.delete(p[0]))
        self._error(404, "Unknown endpoint")

    def _brews(self, method: str, p: list[str]) -> None:
        """The brew log: list, look at, download, annotate, delete and export brews."""
        b = self.brewery
        q = parse_qs(urlparse(self.path).query)
        if method == "GET" and not p:
            return self._send_json(b.brew_logs())
        if method == "GET" and p == ["download"]:
            # Every brew (or ?ids=a,b) in one zip.
            ids = q.get("ids", [""])[0]
            ids = b._export_ids([i for i in ids.split(",") if i] or None)
            if not ids:
                raise CommandError("There are no brews to download yet")
            stamp = time.strftime("%Y%m%d")
            return self._send_file(b.brew_log.zip_bytes(ids), f"burpi-brews-{stamp}.zip", "application/zip")
        if method == "GET" and len(p) == 1:
            return self._send_json(b.brew_log_detail(p[0]))
        if method == "GET" and len(p) == 2 and p[1] == "download":
            brew_id = p[0]
            b.brew_log_detail(brew_id)  # 400 for an unknown brew
            fmt = q.get("format", ["zip"])[0]
            if fmt == "csv":
                return self._send_file(b.brew_log.samples_csv(brew_id), f"burpi-{brew_id}.csv",
                                       "text/csv; charset=utf-8")
            if fmt == "json":
                return self._send_file(b.brew_log.export_json(brew_id), f"burpi-{brew_id}.json",
                                       "application/json; charset=utf-8")
            if fmt == "txt":
                return self._send_file(b.brew_log.summary_text(brew_id).encode("utf-8"),
                                       f"burpi-{brew_id}.txt", "text/plain; charset=utf-8")
            if fmt == "zip":
                return self._send_file(b.brew_log.zip_bytes([brew_id]), f"burpi-{brew_id}.zip",
                                       "application/zip")
            raise CommandError("Format must be zip, csv, json or txt")
        if method == "POST" and p == ["usb"]:
            data = self._json_body()
            return self._send_json(b.export_to_usb(str(data.get("device", "")), data.get("ids")))
        if method == "POST" and len(p) == 2 and p[1] == "brewfather":
            data = self._json_body()
            return self._send_json(b.send_brew_log(p[0], status=data.get("status") or None))
        if method == "POST" and len(p) == 1:
            return self._send_json(b.update_brew_log(p[0], self._json_body()))
        if method == "DELETE" and len(p) == 1:
            return self._send_json({"deleted": b.delete_brew_log(p[0])})
        self._error(404, "Unknown endpoint")

    def _usb(self, method: str, p: list[str]) -> None:
        if method == "GET" and not p:
            return self._send_json({"drives": self.brewery.usb_drives()})
        self._error(404, "Unknown endpoint")

    def _network(self, method: str, p: list[str]) -> None:
        # Runs without the brewery lock: joining a WiFi network can take half a minute.
        net = self.brewery.network
        route = (method, p[0] if p else "")
        if route == ("GET", ""):
            return self._send_json(net.status())
        if route == ("GET", "scan"):
            return self._send_json(net.scan())
        if route == ("POST", "connect"):
            data = self._json_body()
            return self._send_json(net.connect(data.get("ssid"), data.get("password") or "",
                                               bool(data.get("hidden"))))
        if route == ("POST", "disconnect"):
            return self._send_json(net.disconnect_wifi())
        if route == ("POST", "ip"):
            data = self._json_body()
            return self._send_json(net.set_ipv4(str(data.get("link", "")), data))
        if route == ("POST", "priority"):
            return self._send_json(net.set_priority(str(self._json_body().get("priority", ""))))
        self._error(404, "Unknown endpoint")

    def _brewfather(self, method: str, p: list[str]) -> None:
        bf = self.brewery.brewfather
        q = parse_qs(urlparse(self.path).query)
        refresh = q.get("refresh") == ["1"]
        route = (method, p[0] if p else "")
        if route == ("GET", ""):
            return self._send_json(bf.public_settings())
        if route == ("POST", "settings"):
            data = self._json_body()
            # Forgetting the saved API key always works, also after a license has ended.
            if not data.get("forget"):
                self.brewery.license.require("brewfather")
            return self._send_json(bf.configure(data))
        # Everything else is BurPi Pro.
        self.brewery.license.require("brewfather")
        if route == ("POST", "test"):
            return self._send_json(bf.test())
        if route == ("GET", "recipes") and len(p) == 1:
            return self._send_json(bf.list_recipes(refresh=refresh))
        if route == ("GET", "batches") and len(p) == 1:
            return self._send_json(bf.list_batches(refresh=refresh, all_statuses=q.get("all") == ["1"]))
        if route == ("GET", "batches") and len(p) == 2:
            return self._send_json(bf.batch_details(p[1]))
        if route == ("POST", "batches") and len(p) == 2:
            return self._send_json(bf.update_batch(p[1], self._json_body()))
        if route == ("GET", "inventory") and len(p) == 2:
            return self._send_json(bf.list_inventory(p[1], refresh=refresh))
        if route == ("POST", "import"):
            data = self._json_body()
            if data.get("batch_id"):
                return self._send_json(bf.import_batch(str(data["batch_id"])))
            if data.get("recipe_id"):
                return self._send_json(bf.import_recipe(str(data["recipe_id"])))
            raise CommandError("Give a recipe_id or batch_id")
        if route == ("POST", "sync"):
            return self._send_json(bf.sync())
        if route == ("GET", "check") and len(p) == 2:
            return self._send_json(bf.inventory_check(p[1]))
        if route == ("POST", "deduct") and len(p) == 2:
            return self._send_json(bf.deduct_inventory(p[1]))
        self._error(404, "Unknown endpoint")

    def _license(self, method: str) -> None:
        lic = self.brewery.license
        if method == "GET":
            return self._send_json(lic.status())
        if method == "POST":
            return self._send_json(lic.activate(str(self._json_body().get("key", ""))))
        if method == "DELETE":
            return self._send_json(lic.remove())
        self._error(404, "Unknown endpoint")

    def _stream(self) -> None:
        b = self.brewery
        rt = self.runtime
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.wfile.write(b"retry: 2000\n\n")
        last_seq = -1
        last_sent = 0.0
        while not self.server.shutting_down and rt.brewery is b:
            with b.changed:
                b.changed.wait_for(lambda: b.seq != last_seq or self.server.shutting_down or rt.brewery is not b,
                                   timeout=15)
                if b.seq == last_seq:
                    payload = None
                elif time.monotonic() - last_sent < 0.9:
                    payload = None  # at most ~1 update per second to the browser
                else:
                    last_seq = b.seq
                    payload = json.dumps(b.snapshot(), ensure_ascii=False)
            if payload is None:
                if time.monotonic() - last_sent > 14:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_sent = time.monotonic()
                else:
                    time.sleep(0.2)
                continue
            self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
            self.wfile.flush()
            last_sent = time.monotonic()


class BurPiServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    shutting_down = False


def make_server(brewery: Brewery | None = None, host: str = "0.0.0.0", port: int = 8080,
                runtime=None) -> BurPiServer:
    """Serve one fixed ``brewery``, or a ``runtime`` (burpi.runtime.Runtime) that can switch brewers."""
    from .runtime import FixedRuntime  # noqa: PLC0415 - runtime imports this module's siblings

    runtime = runtime or FixedRuntime(brewery)
    # Network rules come from the site profile and don't change when the brewer does.
    access = AccessPolicy(runtime.brewery.config.get("security"))
    handler = type("BoundHandler", (Handler,), {"access": access})
    server = BurPiServer((host, port), handler)
    server.runtime = runtime
    return server
