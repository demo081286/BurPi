import base64
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from burpi.brew.recipe import RecipeStore, validate_recipe
from burpi.brewfather.client import BrewfatherClient, BrewfatherError, post_stream
from burpi.brewfather.convert import convert_recipe
from burpi.brewfather.service import STREAM_EVERY_S, BrewfatherService
from burpi.config import Settings

RECIPE = json.loads((Path(__file__).parent / "data" / "brewfather-recipe.json").read_text())


class FakeBrewfather:
    """Answers like the Brewfather API v2 and records every call."""

    def __init__(self):
        self.calls = []
        self.recipes = [dict(RECIPE)] + [{"_id": f"r{i:03}", "name": f"Recipe {i}",
                                          "boilTime": 60, "mash": {"steps": [{"stepTemp": 66, "stepTime": 60}]}}
                                         for i in range(60)]
        self.batches = [{"_id": "B1", "name": "Batch", "batchNo": 12, "status": "Planning",
                         "recipe": dict(RECIPE)},
                        {"_id": "B2", "name": "Batch", "batchNo": 11, "status": "Completed",
                         "recipe": {"name": "Old"}}]
        self.inventory = {"fermentables": [{"_id": "ferm-pils", "name": "Pilsner Malt", "inventory": 20}],
                          "hops": [{"_id": "hop-citra", "name": "Citra", "inventory": 60},
                                   {"_id": "x", "name": "MAGNUM", "inventory": 100}],
                          "miscs": [], "yeasts": [{"_id": "yeast-verdant", "name": "Verdant IPA", "inventory": 2}]}
        self.status = 200

    def __call__(self, method, url, headers, body):
        u = urlparse(url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        self.calls.append((method, u.path, q, json.loads(body) if body else None, headers))
        if self.status != 200:
            return self.status, {"Retry-After": "60"}, b"{}"
        if u.netloc == "log.brewfather.net":
            return 200, {}, b'{"result":"OK"}'
        assert headers["Authorization"] == "Basic " + base64.b64encode(b"uid:key123456").decode()
        parts = u.path.split("/")[2:]  # after /v2

        def page(items):
            start = q.get("start_after")
            if start:
                items = items[[i["_id"] for i in items].index(start) + 1:]
            return items[:int(q.get("limit", 10))]

        if method == "GET" and parts == ["recipes"]:
            return 200, {}, json.dumps(page(self.recipes)).encode()
        if method == "GET" and parts[0] == "recipes":
            r = next((r for r in self.recipes if r["_id"] == parts[1]), None)
            return (200, {}, json.dumps(r).encode()) if r else (404, {}, b"")
        if method == "GET" and parts == ["batches"]:
            return 200, {}, json.dumps(page(self.batches)).encode()
        if method == "GET" and parts[0] == "batches" and len(parts) == 2:
            return 200, {}, json.dumps(next(b for b in self.batches if b["_id"] == parts[1])).encode()
        if method == "GET" and parts[0] == "batches" and parts[2:] == ["readings", "last"]:
            return 200, {}, b'{"sg": 1.020, "temp": 19.1}'
        if method == "PATCH" and parts[0] == "batches":
            return 200, {}, b'"Updated"'
        if method == "GET" and parts[0] == "inventory":
            return 200, {}, json.dumps(page(self.inventory[parts[1]])).encode()
        if method == "PATCH" and parts[0] == "inventory":
            return 200, {}, b'"Updated"'
        return 404, {}, b""


@pytest.fixture
def fake():
    return FakeBrewfather()


@pytest.fixture
def service(tmp_path, fake):
    settings = Settings(tmp_path / "settings.json")
    svc = BrewfatherService(settings, RecipeStore(tmp_path / "recipes"), lambda: "en",
                            sample=lambda: {"temp": 66.2, "_brewing": True}, transport=fake)
    svc.configure({"user_id": "uid", "api_key": "key123456"})
    return svc


def test_convert_full_recipe():
    r = validate_recipe(convert_recipe(RECIPE, lang="en"))
    types = [s["type"] for s in r["steps"]]
    assert types == ["heat", "action", "rest", "rest", "action", "boil",
                     "cool", "action", "rest", "cool"]
    mash_in = r["steps"][1]["message"]
    assert "6.2 kg" in mash_in and "18.5 L" in mash_in and "Saaz 10 g" in mash_in and "Gypsum 4 g" in mash_in
    lift = r["steps"][4]["message"]
    assert "12.2 L" in lift and "Lactic acid 2 ml" in lift
    boil = r["steps"][5]
    adds = [(h["name"], h["amount"], h["minutes"]) for h in boil["hops"]]
    assert adds[0] == ("Magnum (First wort)", "15 g", 60)
    assert ("Dextrose", "300 g", 60) in adds
    assert ("Citra", "25 g", 10) in adds and ("Irish Moss", "5 g", 15) in adds
    assert ("Galaxy (Flameout)", "20 g", 0) in adds
    assert not any("Gelatin" in a[0] or a[0] == "Citra" and a[2] == 3 for a in adds)  # dry hop / days
    assert r["steps"][6]["target"] == 80 and "Citra 50 g" in r["steps"][7]["message"]
    assert r["steps"][8]["minutes"] == 20
    assert r["steps"][-1]["target"] == 19  # pitch temperature from the fermentation plan
    info = r["info"]
    assert info["og"] == 1.064 and info["water"]["sparge_l"] == 12.2 and len(info["hops"]) == 7
    assert r["source"] == {"type": "brewfather", "recipe_id": "Rec1abc"}
    assert r["batch_l"] == 23 and r["style"] == "Hazy IPA"


def test_convert_minimal_and_norwegian():
    r = validate_recipe(convert_recipe({"name": "Bare boil"}, lang="nb"))
    assert [s["type"] for s in r["steps"]] == ["boil", "cool"] and r["steps"][0]["name"] == "Kok"
    with pytest.raises(ValueError):
        convert_recipe({"nope": 1})


def test_client_pages_and_errors(fake):
    c = BrewfatherClient("uid", "key123456", transport=fake)
    assert len(c.recipes()) == 61
    assert [call[2].get("start_after") for call in fake.calls] == [None, "r048"]
    with pytest.raises(BrewfatherError):
        c.update_batch("B1", measuredOg=3)
    with pytest.raises(BrewfatherError):
        c.recipe("../etc")
    fake.status = 429
    with pytest.raises(BrewfatherError, match="retry after 60"):
        c.batch("B1")
    fake.status = 401
    with pytest.raises(BrewfatherError) as exc:
        c.recipes()
    assert exc.value.status == 401


def test_settings_are_masked(service, tmp_path):
    pub = service.public_settings()
    assert pub["configured"] and "key123456" not in json.dumps(pub)
    service.configure({"user_id": "uid", "api_key": ""})  # empty keeps the key
    assert service.conf["api_key"] == "key123456"
    pub = service.configure({"stream_id": "https://log.brewfather.net/stream?id=AbC123xyz"})
    assert pub["stream_id"] == "AbC123xyz"
    with pytest.raises(ValueError):
        service.configure({"stream_id": "bad id!"})
    assert (tmp_path / "settings.json").stat().st_mode & 0o077 == 0


def test_import_and_reimport_updates_in_place(service):
    first = service.import_recipe("Rec1abc")
    again = service.import_recipe("Rec1abc")
    assert first["id"] == again["id"] == "hazy-fjord-ipa"
    assert len(service.recipes.list()) == 1
    batch = service.import_batch("B1")
    assert batch["name"] == "#12 Hazy Fjord IPA" and batch["source"]["batch_id"] == "B1"
    rows = service.list_recipes()
    assert rows[0]["local_id"] == "hazy-fjord-ipa"
    batches = service.list_batches()
    assert [b["id"] for b in batches] == ["B1"] and batches[0]["local_id"] == batch["id"]


def test_sync(service, fake):
    res = service.sync()
    assert res["added"] == 62 and res["updated"] == 0 and not res["errors"]  # 61 recipes + planned batch
    res = service.sync()
    assert res["added"] == 0 and res["updated"] == 62


def test_batch_update(service, fake):
    service.import_batch("B1")
    service.update_batch("B1", {"status": "Fermenting", "measuredOg": "1,062", "measuredBatchSize": 22})
    method, path, _, body, _ = fake.calls[-1]
    assert (method, path) == ("PATCH", "/v2/batches/B1")
    assert body == {"status": "Fermenting", "measuredOg": 1.062, "measuredBatchSize": 22.0}
    local = service.recipes.get(service.list_batches(all_statuses=True)[0]["local_id"])
    assert local["source"]["batch_status"] == "Fermenting"
    with pytest.raises(BrewfatherError):
        service.update_batch("B1", {"status": "Drinking"})
    details = service.batch_details("B1")
    assert details["last_reading"]["sg"] == 1.02


def test_inventory_check_and_deduct(service, fake):
    rid = service.import_recipe("Rec1abc")["id"]
    check = {row["name"]: row for row in service.inventory_check(rid)["items"]}
    assert check["Pilsner Malt"]["enough"] and check["Pilsner Malt"]["need"] == 5
    assert check["Citra"]["need"] == 175 and not check["Citra"]["enough"]  # 25 + 50 + 100 g
    assert check["Magnum"]["inventory_id"] == "x"  # matched by name
    assert check["Flaked Oats"]["have"] is None
    res = service.deduct_inventory(rid)
    assert "Flaked Oats" in res["not_in_inventory"]
    patches = [c for c in fake.calls if c[0] == "PATCH"]
    assert ("/v2/inventory/fermentables/ferm-pils", {"inventory_adjust": -5.0}) in [(c[1], c[3]) for c in patches]
    with pytest.raises(ValueError, match="already"):
        service.deduct_inventory(rid)
    service.import_recipe("Rec1abc")  # a refresh keeps the "already deducted" mark
    with pytest.raises(ValueError, match="already"):
        service.deduct_inventory(rid)


def test_stream(service, fake):
    assert not service.stream_tick()  # not enabled
    service.configure({"stream_enabled": True, "stream_id": "AbC123xyz"})
    assert service.stream_tick(now=1000.0)
    method, path, q, body, _ = fake.calls[-1]
    assert path == "/stream" and q == {"id": "AbC123xyz"}
    assert body["name"] == "BurPi" and body["temp"] == 66.2 and "_brewing" not in body
    assert not service.stream_tick(now=1000.0 + 60)  # Brewfather's 15 minute limit
    assert service.stream_tick(now=1000.0 + STREAM_EVERY_S)
    service.sample = lambda: {"temp": 20.0, "_brewing": False}
    assert not service.stream_tick(now=1e6)  # only while brewing
    assert post_stream("AbC123xyz", {"name": "x", "temp": 1}, transport=fake) is None


def test_auto_status_is_queued_not_sent_inline(service, fake):
    n = len(fake.calls)
    service.on_session_event("started", {"source": {"type": "brewfather", "batch_id": "B1"}})
    assert len(fake.calls) == n  # the control loop never waits for Brewfather
    jobs = []
    while not service._jobs.empty():
        jobs.append(service._jobs.get())
    assert ("status", "B1", "Brewing") in jobs
    service.simulate = True
    service.on_session_event("done", {"source": {"type": "brewfather", "batch_id": "B1"}})
    assert ("status", "B1", "Fermenting") not in [service._jobs.get() for _ in range(service._jobs.qsize())]


def test_http_brewfather_endpoints(tmp_path, fake):
    import threading
    import urllib.error
    import urllib.request

    from burpi.app import Brewery
    from burpi.config import load_config
    from burpi.server import make_server

    b = Brewery(load_config(Path(__file__).resolve().parent.parent / "config" / "generic-biab.toml"),
                simulate=True, data_dir=tmp_path)
    b.brewfather.transport = fake
    from burpi import ed25519
    from burpi.license import LicenseManager, make_key
    secret = ed25519.generate_private_key()
    b.license = LicenseManager(b.settings, public_key=ed25519.public_key(secret))
    srv = make_server(b, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]

    def call(path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST" if body is not None else "GET",
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "X-BurPi": "1"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        # Brewfather is BurPi Pro: locked until a license key is added.
        st, body = call("/api/brewfather/recipes")
        assert st == 402 and body["pro_required"]
        assert call("/api/brewfather/settings", {"user_id": "uid", "api_key": "key123456"})[0] == 402
        assert call("/api/brewfather")[1]["pro"] is False
        assert call("/api/state")[1]["pro"] is False
        key = make_key({"v": 1, "id": "T1", "to": "Tester", "plan": "yearly", "iat": 0, "exp": None}, secret)
        st, lic = call("/api/license", {"key": key})
        assert st == 200 and lic["pro"] and lic["licensee"] == "Tester"
        assert call("/api/state")[1]["pro"] is True
        st, body = call("/api/brewfather/recipes")
        assert st == 502 and "Settings" in body["error"]
        st, body = call("/api/brewfather/settings", {"user_id": "uid", "api_key": "key123456"})
        assert st == 200 and body["configured"] and "key123456" not in json.dumps(body)
        assert call("/api/brewfather/test", {})[0] == 200
        st, rows = call("/api/brewfather/recipes")
        assert st == 200 and len(rows) == 61
        st, rec = call("/api/brewfather/import", {"recipe_id": "Rec1abc"})
        assert st == 200 and rec["info"]["ibu"] == 45
        st, check = call(f"/api/brewfather/check/{rec['id']}")
        assert st == 200 and check["items"]
        st, inv = call("/api/brewfather/inventory/hops")
        assert st == 200 and inv[0]["unit"] == "g"
        assert call("/api/brewfather/inventory/beer")[0] == 400
        st, snap = call("/api/session/start", {"recipe_id": rec["id"]})
        assert st == 200 and snap["session"]["steps"][0]["type"] == "heat"
    finally:
        srv.shutting_down = True
        srv.shutdown()
        srv.server_close()
        b.close()
