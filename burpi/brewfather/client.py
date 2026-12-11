"""Brewfather API v2 client (standard library only).

API docs: https://docs.brewfather.app/api
Custom Stream docs: https://docs.brewfather.app/integrations/custom-stream

Authentication is HTTP Basic with the Brewfather user id and an API key created under
Settings -> API in Brewfather. The API allows about 500 calls per hour per key, so list
calls page 50 items at a time and callers should cache results.
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

log = logging.getLogger(__name__)

API_BASE = "https://api.brewfather.app/v2"
STREAM_URL = "https://log.brewfather.net/stream"
PAGE_SIZE = 50  # the API maximum
MAX_ITEMS = 2000  # safety stop for paging
BATCH_STATUSES = ("Planning", "Brewing", "Fermenting", "Conditioning", "Completed", "Archived")
INVENTORY_KINDS = ("fermentables", "hops", "miscs", "yeasts")

# Fields PATCH /batches/:id accepts, with the allowed range.
BATCH_MEASUREMENTS = {
    "measuredMashPh": (0, 14),
    "measuredFirstWortGravity": (0.1, 1.9),
    "measuredPreBoilGravity": (0.1, 1.9),
    "measuredPostBoilGravity": (0.1, 1.9),
    "measuredOg": (0.1, 1.9),
    "measuredFg": (0.1, 1.9),
    "measuredBoilSize": (0, 10000),
    "measuredKettleSize": (0, 10000),
    "measuredFermenterTopUp": (0, 10000),
    "measuredBatchSize": (0, 10000),
    "measuredBottlingSize": (0, 10000),
    "carbonationTemp": (-50, 100),
}

# (method, url, headers, body) -> (status, headers, body). Replaced in tests.
Transport = Callable[[str, str, dict, bytes | None], tuple[int, dict, bytes]]


class BrewfatherError(Exception):
    """Something went wrong talking to Brewfather. ``status`` is the HTTP status (0 = network)."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


def urllib_transport(method: str, url: str, headers: dict, body: bytes | None,
                     timeout: float = 20) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read() or b""
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise BrewfatherError(f"Could not reach Brewfather: {reason}") from None


_ERRORS = {
    401: "Brewfather did not accept the user id or API key",
    403: "The API key is missing a scope for this (check the key's permissions in Brewfather)",
    404: "Not found in Brewfather",
    429: "Too many requests to Brewfather; try again in a few minutes",
}


class BrewfatherClient:
    def __init__(self, user_id: str, api_key: str, transport: Transport | None = None,
                 base_url: str = API_BASE):
        if not user_id or not api_key:
            raise BrewfatherError("Brewfather user id and API key are required", 401)
        token = base64.b64encode(f"{user_id}:{api_key}".encode()).decode()
        self._auth = f"Basic {token}"
        self.transport = transport or urllib_transport
        self.base_url = base_url.rstrip("/")
        self.calls = 0

    # --- plumbing ---------------------------------------------------------
    def request(self, method: str, path: str, params: dict | None = None, body=None):
        url = self.base_url + path
        if params:
            clean = {k: (str(v).lower() if isinstance(v, bool) else v)
                     for k, v in params.items() if v is not None}
            url += "?" + urllib.parse.urlencode(clean)
        headers = {"Authorization": self._auth, "Accept": "application/json",
                   "User-Agent": "BurPi"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        self.calls += 1
        status, resp_headers, raw = self.transport(method, url, headers, data)
        if status >= 400:
            msg = _ERRORS.get(status) or f"Brewfather answered HTTP {status}"
            if status == 429:
                retry = {k.lower(): v for k, v in resp_headers.items()}.get("retry-after")
                if retry:
                    msg += f" (retry after {retry} s)"
            elif status == 400:
                detail = raw.decode("utf-8", "replace").strip()[:200]
                if detail:
                    msg += f": {detail}"
            raise BrewfatherError(msg, status)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw.decode("utf-8", "replace")

    def _list(self, path: str, params: dict | None = None, limit: int = MAX_ITEMS) -> list[dict]:
        items: list[dict] = []
        last = None
        while len(items) < limit:
            page = self.request("GET", path, {**(params or {}), "limit": PAGE_SIZE,
                                              "start_after": last})
            if not isinstance(page, list):
                raise BrewfatherError("Unexpected answer from Brewfather")
            items.extend(page)
            if len(page) < PAGE_SIZE or not page[-1].get("_id"):
                break
            last = page[-1]["_id"]
        return items[:limit]

    # --- recipes ------------------------------------------------------------
    def recipes(self, complete: bool = False) -> list[dict]:
        return self._list("/recipes", {"complete": complete})

    def recipe(self, recipe_id: str) -> dict:
        return self.request("GET", f"/recipes/{_id(recipe_id)}")

    # --- batches ------------------------------------------------------------
    def batches(self, status: str | None = None, complete: bool = False) -> list[dict]:
        if status is not None and status not in BATCH_STATUSES:
            raise BrewfatherError(f"Unknown batch status '{status}'", 400)
        return self._list("/batches", {"status": status, "complete": complete})

    def batch(self, batch_id: str) -> dict:
        return self.request("GET", f"/batches/{_id(batch_id)}")

    def update_batch(self, batch_id: str, status: str | None = None, **measured) -> None:
        body = {}
        if status is not None:
            if status not in BATCH_STATUSES:
                raise BrewfatherError(f"Unknown batch status '{status}'", 400)
            body["status"] = status
        for key, value in measured.items():
            if key not in BATCH_MEASUREMENTS:
                raise BrewfatherError(f"Brewfather has no batch field '{key}'", 400)
            if value is not None:
                lo, hi = BATCH_MEASUREMENTS[key]
                value = float(value)
                if not lo <= value <= hi:
                    raise BrewfatherError(f"'{key}' must be between {lo:g} and {hi:g}", 400)
            body[key] = value
        if not body:
            raise BrewfatherError("Nothing to send to Brewfather", 400)
        self.request("PATCH", f"/batches/{_id(batch_id)}", body=body)

    def batch_last_reading(self, batch_id: str) -> dict | None:
        return self.request("GET", f"/batches/{_id(batch_id)}/readings/last")

    def batch_readings(self, batch_id: str) -> list[dict]:
        return self.request("GET", f"/batches/{_id(batch_id)}/readings") or []

    def batch_brewtracker(self, batch_id: str) -> dict | None:
        return self.request("GET", f"/batches/{_id(batch_id)}/brewtracker")

    # --- inventory ----------------------------------------------------------
    def inventory(self, kind: str, in_stock: bool = False) -> list[dict]:
        _kind(kind)
        return self._list(f"/inventory/{kind}", {"inventory_exists": True if in_stock else None,
                                                  "complete": True})

    def adjust_inventory(self, kind: str, item_id: str, delta: float) -> None:
        """Add (positive) or remove (negative) stock. Units are Brewfather's: kg, g, pkg, ..."""
        _kind(kind)
        self.request("PATCH", f"/inventory/{kind}/{_id(item_id)}",
                     body={"inventory_adjust": round(float(delta), 4)})


def _id(value: str) -> str:
    value = str(value or "")
    if not value or not all(c.isalnum() or c in "-_" for c in value):
        raise BrewfatherError("Invalid Brewfather id", 400)
    return value


def _kind(kind: str) -> None:
    if kind not in INVENTORY_KINDS:
        raise BrewfatherError(f"Unknown inventory type '{kind}'", 400)


def post_stream(stream_id: str, sample: dict, transport: Transport | None = None) -> None:
    """Send one reading to a Brewfather Custom Stream (at most once per 15 min per device)."""
    stream_id = _id(stream_id)
    url = f"{STREAM_URL}?id={urllib.parse.quote(stream_id)}"
    body = json.dumps(sample).encode()
    status, _, raw = (transport or urllib_transport)(
        "POST", url, {"Content-Type": "application/json", "User-Agent": "BurPi"}, body)
    if status >= 400:
        raise BrewfatherError(f"Custom Stream answered HTTP {status}", status)
    try:
        ok = json.loads(raw or b"{}").get("result")
    except (json.JSONDecodeError, AttributeError):
        ok = None
    if ok not in (None, "OK", "success"):
        raise BrewfatherError(f"Custom Stream refused the reading: {ok}")
