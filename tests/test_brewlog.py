"""The brew log: every brew recorded, the last 30 kept, exported by download and to USB."""

import csv
import io
import json
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

import pytest

from burpi.app import Brewery, CommandError
from burpi.brew.brewlog import KEEP_MIN, BrewLog
from burpi.brewfather.client import BrewfatherError
from burpi.config import load_config
from burpi.license import ProRequired
from burpi.server import make_server
from burpi.usb import parse_lsblk

from test_brewfather import FakeBrewfather

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "config" / "braumeister-plus-50.toml"


@pytest.fixture
def brewery(tmp_path):
    b = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    yield b
    b.close()


def run(b, seconds, dt=1.0):
    for _ in range(int(seconds / dt)):
        b.tick(dt)


def water_test(b):
    """The short water test recipe, start to finish (~ an hour of simulated time)."""
    b.start_session("water-test")
    run(b, 60 * 60)
    assert b.session.step["type"] == "action"
    b.session_command("confirm")
    run(b, 30)
    assert b.session.state == "done"


def test_a_brew_is_logged_start_to_finish(brewery):
    water_test(brewery)
    [row] = brewery.brew_log.list()
    assert row["result"] == "done" and row["name"] == "Quick test (water)"
    assert row["duration_s"] is not None and row["faults"] == 0
    assert 39 < row["max_temp_c"] < 42
    meta = brewery.brew_log.get(row["id"])
    assert [s["name"] for s in meta["steps"]] == ["Heat and hold", "Check", "Done"]
    assert all(s["ended_at"] for s in meta["steps"])
    types = [e["type"] for e in meta["events"]]
    for t in ("session_started", "target_reached", "action_required", "step_confirmed", "session_done"):
        assert t in types, t
    rows = list(csv.DictReader(io.StringIO(brewery.brew_log.samples_csv(row["id"]).decode())))
    assert len(rows) > 600  # one every 5 s
    assert rows[0].keys() >= {"time", "minutes", "temp_c", "target_c", "power_pct", "pumps", "step"}
    assert float(rows[-1]["minutes"]) > 50
    assert brewery.brew_log.current is None


def test_pause_skip_and_stop_are_in_the_log(brewery):
    brewery.start_session("simple-pale-ale")
    run(brewery, 60)
    brewery.session_command("pause")
    brewery.session_command("resume")
    brewery.session_command("next")
    brewery.emergency_stop()
    [row] = brewery.brew_log.list()
    assert row["result"] == "stopped"
    types = [e["type"] for e in brewery.brew_log.get(row["id"])["events"]]
    assert {"brew_paused", "brew_resumed", "step_skipped", "session_stopped", "emergency_stop"} <= set(types)


def test_only_the_newest_brews_are_kept(tmp_path, brewery):
    folder = brewery.brew_log.folder
    for i in range(KEEP_MIN + 5):
        d = folder / f"20250101-{i:06d}-old"
        d.mkdir()
        (d / "brew.json").write_text(json.dumps({"id": d.name, "started_at": 1_700_000_000 + i,
                                                 "result": "done", "recipe": {"name": f"Old {i}"}}))
    brewery.start_session("water-test")
    ids = brewery.brew_log.all_ids()
    assert len(ids) == KEEP_MIN
    assert ids[0] == brewery.brew_log.current_id  # the new brew is never pruned
    assert "20250101-000000-old" not in ids and "20250101-000034-old" in ids
    # keep can be raised in the profile, never below 30
    assert BrewLog(tmp_path / "x", keep=5).keep == KEEP_MIN
    assert BrewLog(tmp_path / "y", keep=100).keep == 100


def test_restart_continues_the_same_log(tmp_path):
    b = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    b.start_session("water-test")
    run(b, 120)
    brew_id = b.brew_log.current_id
    b.close()
    b2 = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    try:
        assert b2.brew_log.current_id == brew_id
        assert b2.brew_log.list()[0]["result"] == "running"
        assert "session_recovered" in [e["type"] for e in b2.brew_log.get(brew_id)["events"]]
        b2.session_command("stop")
        assert b2.brew_log.list()[0]["result"] == "stopped"
        assert len(b2.brew_log.list()) == 1
    finally:
        b2.close()


def test_a_brew_cut_off_by_a_crash_is_marked_interrupted(tmp_path):
    b = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    b.start_session("water-test")
    run(b, 60)
    brew_id = b.brew_log.current_id
    (tmp_path / "session.json").unlink()  # the session could not be restored
    b2 = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    try:
        assert b2.brew_log.current is None
        assert b2.brew_log.get(brew_id)["result"] == "interrupted"
        assert b2.brew_log.get(brew_id)["ended_at"]
    finally:
        b2.close()
        b.close()


def test_logging_errors_never_stop_the_brew(brewery, monkeypatch):
    brewery.start_session("water-test")

    def broken(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(Path, "open", broken)
    monkeypatch.setattr(Path, "write_text", broken)
    run(brewery, 120)
    brewery.session_command("pause")
    assert not brewery.safety.snapshot()
    assert "fault" not in [e["type"] for e in brewery.events]


def test_measurements_notes_and_delete(brewery):
    water_test(brewery)
    brew_id = brewery.brew_log.list()[0]["id"]
    brewery.update_brew_log(brew_id, {"measurements": {"measuredOg": "1,052", "measuredBatchSize": 23},
                                      "notes": "Good brew day"})
    meta = brewery.brew_log.get(brew_id)
    assert meta["measurements"] == {"measuredOg": 1.052, "measuredBatchSize": 23.0}
    assert meta["notes"] == "Good brew day"
    with pytest.raises(CommandError):
        brewery.update_brew_log(brew_id, {"measurements": {"measuredOg": 5}})
    with pytest.raises(CommandError):
        brewery.update_brew_log("../../etc", {"notes": "x"})
    assert brewery.delete_brew_log(brew_id)
    assert brewery.brew_log.list() == []


def test_running_brew_cant_be_deleted(brewery):
    brewery.start_session("water-test")
    with pytest.raises(CommandError):
        brewery.delete_brew_log(brewery.brew_log.current_id)


def test_export_to_usb(brewery):
    water_test(brewery)
    brewery.session_command("clear")
    water_test(brewery)
    [drive] = brewery.usb_drives()
    r = brewery.export_to_usb(drive["device"])
    assert r["written"] == 2 and r["safe_to_remove"]
    files = sorted((Path(drive["mountpoint"]) / "BurPi" / "brew-logs").glob("*.zip"))
    assert len(files) == 2
    with zipfile.ZipFile(files[0]) as z:
        names = z.namelist()
        assert {n.split("/", 1)[1] for n in names} == {"brew.json", "samples.csv", "summary.txt"}
        assert "Quick test (water)" in z.read(names[0].split("/")[0] + "/summary.txt").decode()
    with pytest.raises(CommandError):
        brewery.export_to_usb("/dev/sdz1")


def test_lsblk_finds_usb_sticks_only():
    out = json.dumps({"blockdevices": [
        {"name": "mmcblk0", "path": "/dev/mmcblk0", "tran": None, "type": "disk", "fstype": None,
         "children": [{"name": "mmcblk0p2", "path": "/dev/mmcblk0p2", "type": "part", "fstype": "ext4",
                       "mountpoints": ["/"]}]},
        {"name": "sda", "path": "/dev/sda", "tran": "usb", "type": "disk", "fstype": None, "model": "Cruzer",
         "size": "16008609792",
         "children": [{"name": "sda1", "path": "/dev/sda1", "type": "part", "fstype": "vfat", "label": "BREW",
                       "size": "16000000000", "mountpoints": [None]}]}]})
    [d] = parse_lsblk(out)
    assert d["device"] == "/dev/sda1" and d["label"] == "BREW" and d["mountpoint"] is None
    assert d["size_label"] == "16.0 GB"
    assert parse_lsblk("not json") == []


def test_download_over_http(brewery):
    water_test(brewery)
    brew_id = brewery.brew_log.list()[0]["id"]
    server = make_server(brewery, "127.0.0.1", 0)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def get(path):
        with urllib.request.urlopen(base + path, timeout=5) as r:
            return r.headers, r.read()
    try:
        _, body = get("/api/brews")
        assert json.loads(body)["brews"][0]["id"] == brew_id
        _, body = get(f"/api/brews/{brew_id}")
        detail = json.loads(body)
        assert detail["points"] and detail["sync"]["pro"] is False
        headers, body = get(f"/api/brews/{brew_id}/download")
        assert headers["Content-Disposition"] == f'attachment; filename="burpi-{brew_id}.zip"'
        assert zipfile.ZipFile(io.BytesIO(body)).testzip() is None
        headers, body = get(f"/api/brews/{brew_id}/download?format=csv")
        assert headers["Content-Type"].startswith("text/csv") and body.startswith(b"time,minutes")
        _, body = get(f"/api/brews/{brew_id}/download?format=json")
        assert json.loads(body)["samples"]
        headers, body = get("/api/brews/download")
        assert len(zipfile.ZipFile(io.BytesIO(body)).namelist()) == 3
        with pytest.raises(urllib.error.HTTPError) as e:
            get("/api/brews/nope/download")
        assert e.value.code == 400
    finally:
        server.shutting_down = True
        server.shutdown()
        server.server_close()


def _linked_brew(brewery):
    r = brewery.recipes.get("water-test")
    r["source"] = {"type": "brewfather", "batch_id": "B1"}
    brewery.recipes.save(r, overwrite=True)
    water_test(brewery)
    return brewery.brew_log.list()[0]["id"]


def test_brewfather_log_sync_needs_pro(brewery, monkeypatch):
    brew_id = _linked_brew(brewery)
    assert not brewery.license.has("brewfather")
    with pytest.raises(ProRequired):
        brewery.send_brew_log(brew_id)
    assert brewery.brew_logs()["pro"] is False


def test_brewfather_log_sync_with_pro(brewery, monkeypatch):
    monkeypatch.setattr(brewery.license, "has", lambda feature: True)
    fake = FakeBrewfather()
    bf = brewery.brewfather
    bf.transport = fake
    bf.simulate = False  # the simulator never sends anything to Brewfather on its own
    bf.configure({"user_id": "uid", "api_key": "key123456"})
    brew_id = _linked_brew(brewery)
    brewery.update_brew_log(brew_id, {"measurements": {"measuredOg": 1.05}})
    r = brewery.send_brew_log(brew_id)
    assert r["ok"] and r["batch_id"] == "B1"
    patch = [c for c in fake.calls if c[0] == "PATCH"][-1]
    assert patch[1] == "/v2/batches/B1" and patch[3] == {"status": "Fermenting", "measuredOg": 1.05}
    state = brewery.brew_log.get(brew_id)["brewfather"]
    assert state["sent_at"] and not state["pending"]
    # No internet: remembered as pending, so the worker tries again later.
    fake.status = 0
    bf.transport, bf._client = (lambda *a: (_ for _ in ()).throw(BrewfatherError("offline", 0))), None
    with pytest.raises(BrewfatherError):
        brewery.send_brew_log(brew_id)
    assert brewery.brew_log.get(brew_id)["brewfather"]["pending"]
    bf.transport, bf._client = fake, None
    fake.status = 200
    bf._retry_brew_logs(time.time())
    assert not brewery.brew_log.get(brew_id)["brewfather"]["pending"]


def test_unlinked_brew_cant_be_sent(brewery, monkeypatch):
    monkeypatch.setattr(brewery.license, "has", lambda feature: True)
    water_test(brewery)
    with pytest.raises(BrewfatherError) as e:
        brewery.send_brew_log(brewery.brew_log.list()[0]["id"])
    assert e.value.status == 400
