"""Brewfather for the brewery: settings, cached lists, recipe/batch import and sync,
batch updates, inventory, and live temperature to a Custom Stream.

Nothing here ever runs under the brewery lock or in the control loop: UI requests call
Brewfather from their own HTTP thread, and automatic work (batch status on start/finish,
Custom Stream readings) runs on one background worker thread.
"""

from __future__ import annotations

import logging
import queue
import re
import threading
import time
from typing import Callable

from ..brew.recipe import RecipeStore, validate_recipe
from ..config import Settings
from ..license import ProRequired
from .client import (BATCH_MEASUREMENTS, BATCH_STATUSES, INVENTORY_KINDS, BrewfatherClient,
                     BrewfatherError, Transport, post_stream)
from .convert import convert_recipe

log = logging.getLogger(__name__)

CACHE_S = 300
STREAM_EVERY_S = 15 * 60 + 5  # Brewfather ignores readings sent more often than every 15 min
LOG_RETRY_S = 10 * 60  # a brew log that couldn't be sent (no internet) is tried again this often
LIST_STATUSES = ("Planning", "Brewing", "Fermenting", "Conditioning")
DEFAULTS = {"user_id": "", "api_key": "", "stream_id": "", "stream_enabled": False,
            "stream_name": "", "auto_status": True}
_STREAM_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _recipe_summary(r: dict) -> dict:
    style = r.get("style")
    return {"id": r.get("_id"), "name": r.get("name", ""),
            "style": style.get("name", "") if isinstance(style, dict) else (style or ""),
            "author": r.get("author", ""), "type": r.get("type", ""),
            "batch_l": r.get("batchSize"), "og": r.get("og"), "abv": r.get("abv"),
            "ibu": r.get("ibu"), "color_ebc": r.get("color")}


def _batch_summary(b: dict) -> dict:
    rec = b.get("recipe") or {}
    return {"id": b.get("_id"), "name": b.get("name", ""), "batch_no": b.get("batchNo"),
            "status": b.get("status", ""), "brewer": b.get("brewer", ""),
            "brew_date": b.get("brewDate"), "recipe_name": rec.get("name", ""),
            "style": (rec.get("style") or {}).get("name", "") if isinstance(rec.get("style"), dict) else ""}


def _inventory_summary(kind: str, item: dict) -> dict:
    unit = {"fermentables": "kg", "hops": "g", "yeasts": item.get("unit") or "pkg"}.get(
        kind, item.get("unit") or "")
    return {"id": item.get("_id"), "name": item.get("name", ""), "kind": kind,
            "amount": item.get("inventory"), "unit": unit,
            "detail": item.get("supplier") or item.get("laboratory") or item.get("origin") or ""}


class BrewfatherService:
    def __init__(self, settings: Settings, recipes: RecipeStore, lang: Callable[[], str],
                 sample: Callable[[], dict | None] | None = None, simulate: bool = False,
                 transport: Transport | None = None, device_name: str = "BurPi",
                 pro: Callable[[], bool] | None = None):
        self.settings = settings
        self.recipes = recipes
        self.lang = lang
        self.sample = sample or (lambda: None)
        self.simulate = simulate
        self.transport = transport
        self.device_name = device_name
        # Brewfather is a BurPi Pro feature: nothing talks to Brewfather without a license.
        self.pro = pro or (lambda: True)
        self.lock = threading.RLock()
        self._cache: dict[str, tuple[float, object]] = {}
        self._client: BrewfatherClient | None = None
        self.last_error = ""
        self.stream_last: float | None = None
        self.stream_error = ""
        self._jobs: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        # Brew log sync (BurPi Pro, like all of Brewfather). Set by the brewery.
        self.brew_log = None
        self._next_log_retry = 0.0

    # --- settings -----------------------------------------------------------
    @property
    def conf(self) -> dict:
        return {**DEFAULTS, **(self.settings.get("brewfather") or {})}

    @property
    def configured(self) -> bool:
        c = self.conf
        return bool(c["user_id"] and c["api_key"])

    def public_settings(self) -> dict:
        c = self.conf
        key = c["api_key"]
        return {
            "pro": self.pro(),
            "configured": self.configured,
            "user_id": c["user_id"],
            "api_key_set": bool(key),
            "api_key_hint": f"…{key[-4:]}" if len(key) >= 8 else ("…" if key else ""),
            "stream_id": c["stream_id"],
            "stream_enabled": bool(c["stream_enabled"]),
            "stream_name": c["stream_name"] or self.device_name,
            "auto_status": bool(c["auto_status"]),
            "simulate": self.simulate,
            "stream_last": self.stream_last,
            "stream_error": self.stream_error,
            "last_error": self.last_error,
            "statuses": list(BATCH_STATUSES),
            "measurements": list(BATCH_MEASUREMENTS),
        }

    def configure(self, data: dict) -> dict:
        c = {k: v for k, v in self.conf.items() if k in DEFAULTS}
        if "user_id" in data:
            c["user_id"] = str(data["user_id"] or "").strip()
        if data.get("api_key"):  # empty means "keep the saved key"
            c["api_key"] = str(data["api_key"]).strip()
        if data.get("forget"):
            c["user_id"] = c["api_key"] = ""
        if "stream_id" in data:
            sid = str(data["stream_id"] or "").strip()
            if sid.startswith("http"):  # the whole URL pasted from Brewfather
                m = re.search(r"[?&]id=([^&]+)", sid)
                sid = m.group(1) if m else ""
            if sid and not _STREAM_ID.match(sid):
                raise ValueError("The Custom Stream id looks wrong. Copy it from Brewfather: "
                                 "Settings > Power-ups > Custom Stream.")
            c["stream_id"] = sid
        if "stream_name" in data:
            c["stream_name"] = str(data["stream_name"] or "").strip()[:40]
        for flag in ("stream_enabled", "auto_status"):
            if flag in data:
                c[flag] = bool(data[flag])
        for field in ("user_id", "api_key"):
            if c[field] and not re.fullmatch(r"[A-Za-z0-9_\-.]{2,128}", c[field]):
                raise ValueError(f"The Brewfather {field.replace('_', ' ')} looks wrong")
        with self.lock:
            self.settings.set("brewfather", c)
            self._client = None
            self._cache.clear()
            self.last_error = ""
        return self.public_settings()

    def client(self) -> BrewfatherClient:
        if not self.pro():
            raise ProRequired("brewfather")
        with self.lock:
            if not self.configured:
                raise BrewfatherError("Connect Brewfather in Settings first", 401)
            if self._client is None:
                c = self.conf
                self._client = BrewfatherClient(c["user_id"], c["api_key"], transport=self.transport)
            return self._client

    def _call(self, fn: Callable, *args, **kwargs):
        try:
            result = fn(*args, **kwargs)
            self.last_error = ""
            return result
        except BrewfatherError as exc:
            self.last_error = str(exc)
            raise

    def _cached(self, key: str, refresh: bool, fetch: Callable):
        with self.lock:
            hit = self._cache.get(key)
            if hit and not refresh and time.monotonic() - hit[0] < CACHE_S:
                return hit[1]
        value = self._call(fetch)
        with self.lock:
            self._cache[key] = (time.monotonic(), value)
        return value

    def test(self) -> dict:
        c = self.client()
        self._call(c.request, "GET", "/recipes", {"limit": 1})
        return {"ok": True}

    # --- browsing -----------------------------------------------------------
    def list_recipes(self, refresh: bool = False) -> list[dict]:
        rows = self._cached("recipes", refresh, lambda: self.client().recipes())
        return self._mark_imported([_recipe_summary(r) for r in rows], "recipe_id")

    def list_batches(self, refresh: bool = False, all_statuses: bool = False) -> list[dict]:
        rows = self._cached("batches", refresh, lambda: self.client().batches())
        out = [_batch_summary(b) for b in rows]
        if not all_statuses:
            out = [b for b in out if b["status"] in LIST_STATUSES]
        out.sort(key=lambda b: (-(b["batch_no"] or 0)))
        return self._mark_imported(out, "batch_id")

    def list_inventory(self, kind: str, refresh: bool = False) -> list[dict]:
        if kind not in INVENTORY_KINDS:
            raise ValueError(f"Unknown inventory type '{kind}'")
        rows = self._cached(f"inv:{kind}", refresh, lambda: self.client().inventory(kind))
        out = [_inventory_summary(kind, i) for i in rows]
        return sorted(out, key=lambda i: i["name"].lower())

    def batch_details(self, batch_id: str) -> dict:
        c = self.client()
        b = self._call(c.batch, batch_id)
        out = _batch_summary(b)
        out["measured"] = {k: b.get(k) for k in BATCH_MEASUREMENTS if b.get(k) is not None}
        try:
            out["last_reading"] = self._call(c.batch_last_reading, batch_id)
        except BrewfatherError:
            out["last_reading"] = None
        return out

    def _local_by_source(self) -> dict[tuple[str, str], str]:
        found = {}
        for r in self.recipes.list():
            src = r.get("source") or {}
            if src.get("type") != "brewfather":
                continue
            if src.get("batch_id"):
                found[("batch_id", src["batch_id"])] = r["id"]
            elif src.get("recipe_id"):
                found[("recipe_id", src["recipe_id"])] = r["id"]
        return found

    def _mark_imported(self, rows: list[dict], key: str) -> list[dict]:
        local = self._local_by_source()
        for row in rows:
            row["local_id"] = local.get((key, row["id"]))
        return rows

    # --- import & sync ------------------------------------------------------
    def _save(self, converted: dict, key: str, remote_id: str) -> dict:
        local_id = self._local_by_source().get((key, remote_id))
        if local_id:
            old = self.recipes.get(local_id) or {}
            converted["id"] = local_id
            if old.get("source", {}).get("inventory_deducted"):
                converted["source"]["inventory_deducted"] = old["source"]["inventory_deducted"]
            return self.recipes.save(converted, overwrite=True)
        return self.recipes.save(validate_recipe(converted), overwrite=False)

    def import_recipe(self, recipe_id: str) -> dict:
        r = self._call(self.client().recipe, recipe_id)
        return self._save(convert_recipe(r, lang=self.lang()), "recipe_id", r.get("_id") or recipe_id)

    def import_batch(self, batch_id: str) -> dict:
        b = self._call(self.client().batch, batch_id)
        rec = b.get("recipe")
        if not isinstance(rec, dict) or not rec.get("name"):
            raise BrewfatherError("This batch has no recipe in Brewfather", 404)
        return self._save(convert_recipe(rec, lang=self.lang(), batch=b), "batch_id", b.get("_id") or batch_id)

    def sync(self) -> dict:
        """Import or refresh every Brewfather recipe and every batch that is planned or brewing."""
        c = self.client()
        recipes = self._call(c.recipes, complete=True)
        batches = self._call(c.batches, complete=True)
        added = updated = 0
        errors: list[str] = []
        local = self._local_by_source()
        jobs = [(r, None, "recipe_id", r.get("_id")) for r in recipes]
        jobs += [(b.get("recipe"), b, "batch_id", b.get("_id")) for b in batches
                 if b.get("status") in ("Planning", "Brewing")]
        for rec, batch, key, rid in jobs:
            try:
                if not isinstance(rec, dict):
                    raise ValueError("no recipe")
                existed = (key, rid) in local
                self._save(convert_recipe(rec, lang=self.lang(), batch=batch), key, rid)
                updated += existed
                added += not existed
            except (ValueError, KeyError, TypeError) as exc:
                errors.append(f"{(rec or {}).get('name') or rid}: {exc}")
        with self.lock:
            self._cache["recipes"] = (time.monotonic(), [_recipe_light(r) for r in recipes])
            self._cache["batches"] = (time.monotonic(), batches)
        return {"added": added, "updated": updated, "errors": errors}

    # --- batches ------------------------------------------------------------
    def update_batch(self, batch_id: str, data: dict) -> dict:
        status = data.get("status") or None
        measured = {}
        for k in BATCH_MEASUREMENTS:
            v = data.get(k)
            if v in (None, ""):
                continue
            try:
                measured[k] = float(str(v).replace(",", "."))
            except ValueError:
                raise ValueError(f"'{k}' must be a number") from None
        self._call(self.client().update_batch, batch_id, status=status, **measured)
        with self.lock:
            self._cache.pop("batches", None)
        if status:
            self._set_local_batch_status(batch_id, status)
        return {"ok": True, "sent": {**measured, **({"status": status} if status else {})}}

    def _set_local_batch_status(self, batch_id: str, status: str) -> None:
        rid = self._local_by_source().get(("batch_id", batch_id))
        r = self.recipes.get(rid) if rid else None
        if r:
            r["source"]["batch_status"] = status
            self.recipes.save(r, overwrite=True)

    # --- inventory ----------------------------------------------------------
    def _needs(self, recipe: dict) -> list[dict]:
        info = recipe.get("info") or {}
        needs = []
        for f in info.get("fermentables", []):
            needs.append(("fermentables", f, f.get("kg"), "kg"))
        for h in info.get("hops", []):
            needs.append(("hops", h, h.get("g"), "g"))
        for m in info.get("miscs", []):
            needs.append(("miscs", m, m.get("value"), m.get("unit") or ""))
        for y in info.get("yeasts", []):
            needs.append(("yeasts", y, y.get("amount") or 1, y.get("unit") or "pkg"))
        merged: dict[tuple, dict] = {}
        for kind, item, amount, unit in needs:
            if not amount or not item.get("name"):
                continue
            key = (kind, item.get("id") or item["name"].lower())
            row = merged.setdefault(key, {"kind": kind, "name": item["name"], "ref": item.get("id"),
                                          "need": 0.0, "unit": unit})
            row["need"] = round(row["need"] + float(amount), 4)
        return list(merged.values())

    def inventory_check(self, recipe_id: str) -> dict:
        recipe = self.recipes.get(recipe_id)
        if not recipe or not recipe.get("info"):
            raise ValueError("This recipe has no ingredient list (import it from Brewfather)")
        stock = {kind: self.list_inventory(kind, refresh=True) for kind in INVENTORY_KINDS}
        rows = []
        for need in self._needs(recipe):
            items = stock[need["kind"]]
            match = next((i for i in items if need["ref"] and i["id"] == need["ref"]), None) or \
                next((i for i in items if i["name"].strip().lower() == need["name"].strip().lower()), None)
            have = match["amount"] if match else None
            rows.append({**need, "inventory_id": match["id"] if match else None,
                         "have": have, "enough": have is not None and have >= need["need"] - 1e-6})
        return {"recipe_id": recipe_id, "items": rows,
                "deducted": (recipe.get("source") or {}).get("inventory_deducted")}

    def deduct_inventory(self, recipe_id: str) -> dict:
        check = self.inventory_check(recipe_id)
        if check["deducted"]:
            raise ValueError("The ingredients for this recipe were already taken from the inventory")
        c = self.client()
        done, skipped = [], []
        for row in check["items"]:
            if not row["inventory_id"]:
                skipped.append(row["name"])
                continue
            self._call(c.adjust_inventory, row["kind"], row["inventory_id"], -row["need"])
            done.append(row["name"])
        recipe = self.recipes.get(recipe_id)
        recipe.setdefault("source", {})["inventory_deducted"] = time.time()
        self.recipes.save(recipe, overwrite=True)
        with self.lock:
            for kind in INVENTORY_KINDS:
                self._cache.pop(f"inv:{kind}", None)
        return {"deducted": done, "not_in_inventory": skipped}

    # --- brew log sync (BurPi Pro) --------------------------------------------
    # Brewfather's API takes a batch's status and measured values, but no notes, files or
    # temperature curves (the curve goes live to the Custom Stream while brewing). So a brew log
    # becomes: the measurements the brewer typed in, plus the batch status.
    def log_sync_info(self, meta: dict) -> dict:
        src = (meta.get("recipe") or {}).get("source") or {}
        batch_id = src.get("batch_id") if src.get("type") == "brewfather" else None
        return {"pro": bool(self.pro()), "configured": self.configured, "batch_id": batch_id,
                "state": meta.get("brewfather")}

    def send_brew_log(self, brew_id: str, status: str | None = None, auto: bool = False) -> dict:
        """Send a logged brew's measurements (and a status) to its Brewfather batch."""
        if self.brew_log is None:
            raise BrewfatherError("The brew log isn't available", 400)
        if not self.pro():
            raise ProRequired("brewfather")
        meta = self.brew_log.get(brew_id)
        if meta is None:
            raise BrewfatherError("Unknown brew", 404)
        info = self.log_sync_info(meta)
        if not info["batch_id"]:
            raise BrewfatherError("This brew isn't linked to a Brewfather batch. Import the batch "
                                  "from Brewfather and brew that.", 400)
        if self.simulate and auto:
            return {"ok": False, "skipped": "simulator"}
        if status is None and meta.get("result") == "done" and self.conf["auto_status"]:
            status = "Fermenting"
        data = {**(meta.get("measurements") or {}), **({"status": status} if status else {})}
        if not data:
            if auto:
                return {"ok": False, "skipped": "nothing to send"}
            raise BrewfatherError("Nothing to send yet: add the measurements first", 400)
        state = {"batch_id": info["batch_id"], "sent_at": None, "fields": [], "error": "",
                 "pending": False, "tried_at": time.time()}
        try:
            result = self.update_batch(info["batch_id"], data)
        except BrewfatherError as exc:
            # Network trouble (status 0) or Brewfather down: try again later on our own.
            state.update(error=str(exc), pending=exc.status == 0 or exc.status >= 500,
                         fields=sorted(data), status=status)
            self.brew_log.set_brewfather(brew_id, state)
            raise
        state.update(sent_at=time.time(), fields=sorted(result["sent"]), status=status)
        self.brew_log.set_brewfather(brew_id, state)
        return {"ok": True, **state}

    def queue_brew_log(self, brew_id: str) -> None:
        """Send a brew log in the background, if Pro is on and the brew has a linked batch."""
        if self.pro() and self.configured and not self.simulate:
            self._jobs.put(("brewlog", brew_id))

    def _retry_brew_logs(self, now: float) -> None:
        if now < self._next_log_retry or self.brew_log is None or not self.pro() or not self.configured:
            return
        self._next_log_retry = now + LOG_RETRY_S
        for row in self.brew_log.list()[:10]:
            if (row.get("brewfather") or {}).get("pending"):
                try:
                    self.send_brew_log(row["id"], status=row["brewfather"].get("status"), auto=True)
                except BrewfatherError as exc:
                    log.info("Brewfather: brew log %s still not sent: %s", row["id"], exc)

    # --- automatic work (background thread) ----------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._worker, name="brewfather", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._jobs.put(None)
        if self._thread:
            self._thread.join(timeout=3)

    def on_session_event(self, kind: str, recipe: dict) -> None:
        """Called by the brewery (under its lock): only queue work here."""
        if not self.pro():
            return
        src = (recipe or {}).get("source") or {}
        if kind in ("started", "done") and src.get("batch_id") and self.conf["auto_status"] \
                and self.configured and not self.simulate:
            status = "Brewing" if kind == "started" else "Fermenting"
            self._jobs.put(("status", src["batch_id"], status))
        if kind == "started":
            self._jobs.put(("stream_now",))

    def _worker(self) -> None:
        while not self._stop.is_set():
            try:
                job = self._jobs.get(timeout=30)
            except queue.Empty:
                job = ("stream",)
            if job is None:
                break
            try:
                if job[0] == "brewlog":
                    self.send_brew_log(job[1], auto=True)
                    log.info("Brewfather: brew log %s sent", job[1])
                elif job[0] == "status":
                    self.update_batch(job[1], {"status": job[2]})
                    log.info("Brewfather batch %s set to %s", job[1], job[2])
                elif job[0] in ("stream", "stream_now"):
                    self.stream_tick(force=job[0] == "stream_now")
                    self._retry_brew_logs(time.time())
            except Exception as exc:  # never let the worker die
                log.warning("Brewfather: %s", exc)

    def stream_tick(self, force: bool = False, now: float | None = None) -> bool:
        c = self.conf
        if not (c["stream_enabled"] and c["stream_id"]) or self.simulate or not self.pro():
            return False
        now = time.time() if now is None else now
        if self.stream_last and now - self.stream_last < STREAM_EVERY_S:
            return False
        sample = self.sample()
        if not sample or (not force and not sample.pop("_brewing", False)):
            return False
        sample.pop("_brewing", None)
        sample = {"name": c["stream_name"] or self.device_name, "temp_unit": "C",
                  "device_source": "BurPi", "report_source": "BurPi", **sample}
        try:
            post_stream(c["stream_id"], sample, transport=self.transport)
            self.stream_error = ""
            self.stream_last = now
            return True
        except BrewfatherError as exc:
            self.stream_error = str(exc)
            self.stream_last = now  # don't hammer the endpoint after an error
            raise


def _recipe_light(r: dict) -> dict:
    keep = ("_id", "name", "style", "author", "type", "batchSize", "og", "abv", "ibu", "color")
    return {k: r.get(k) for k in keep}
