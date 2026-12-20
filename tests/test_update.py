import io
import json
import os
import re
import tarfile
from pathlib import Path

import pytest

import burpi
from burpi import update_apply
from burpi.app import Brewery, CommandError
from burpi.config import load_config
from burpi.updater import Updater, find_previous, parse_version, pick_latest, release_version

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "config" / "braumeister-plus-50.toml"

RELEASES = [
    {"tag_name": "v0.3.0-beta.2", "prerelease": True, "draft": False, "body": "beta 2"},
    {"tag_name": "v0.3.0-beta.10", "prerelease": True, "draft": False, "body": "beta 10"},
    {"tag_name": "v0.2.1", "prerelease": False, "draft": False, "body": "fixes"},
    {"tag_name": "v0.2.0", "prerelease": False, "draft": False, "body": ""},
    {"tag_name": "v9.9.9", "prerelease": False, "draft": True, "body": "draft"},
    {"tag_name": "", "prerelease": True, "draft": True},
    {"tag_name": "nightly", "prerelease": True, "draft": False},
]


def test_version_order():
    order = ["v0.1.0", "0.2.0-beta.1", "v0.2.0-beta.2", "v0.2.0-beta.10", "v0.2.0-rc.1", "v0.2.0", "v0.10.0"]
    keys = [parse_version(v) for v in order]
    assert keys == sorted(keys)
    assert parse_version("latest") is None
    assert parse_version("v1.2") is None
    assert parse_version("v1.2.3; rm -rf /") is None


def test_pick_latest_per_channel():
    assert pick_latest(RELEASES, "stable")["tag_name"] == "v0.2.1"
    assert pick_latest(RELEASES, "beta")["tag_name"] == "v0.3.0-beta.10"
    assert pick_latest([], "stable") is None


@pytest.fixture
def updater(tmp_path, monkeypatch):
    monkeypatch.setattr("burpi.updater.__version__", "0.1.0")  # the tests don't depend on the real version
    root = tmp_path / "opt"
    (root / "releases" / "v0.1.0").mkdir(parents=True)
    (root / "current").symlink_to(root / "releases" / "v0.1.0")
    calls = []

    def fetch(url):
        calls.append(url)
        return RELEASES

    u = Updater({"repo": "demo081286/BurPi"}, tmp_path / "data", fetch=fetch, install_root=root)
    u.calls = calls
    return u


def test_check_and_cache(updater):
    info = updater.check("stable")
    assert info["latest"]["tag_name"] == "v0.2.1" and info["available"] and info["can_install"]
    assert updater.check("beta")["latest"]["tag_name"] == "v0.3.0-beta.10"
    assert len(updater.calls) == 1  # cached
    updater.check("beta", force=True)
    assert len(updater.calls) == 2
    with pytest.raises(ValueError):
        updater.check("nightly")


def test_check_offline(tmp_path):
    def down(url):
        raise OSError("no network")
    info = Updater({}, tmp_path, fetch=down).check("stable")
    assert info["error"] and not info["available"]


def test_request_install(updater):
    with pytest.raises(ValueError, match="No release"):
        updater.request_install("v7.0.0")
    with pytest.raises(ValueError, match="valid"):
        updater.request_install("../../etc")
    updater.request_install("v0.2.1")
    assert json.loads(updater.request_path.read_text())["tag"] == "v0.2.1"
    with pytest.raises(ValueError, match="already"):
        updater.request_install("v0.2.0")


def test_not_installed_from_checkout(tmp_path):
    u = Updater({}, tmp_path, fetch=lambda url: RELEASES, install_root=tmp_path / "nothing")
    assert not u.check("stable")["can_install"]
    with pytest.raises(ValueError, match="install.sh"):
        u.request_install("v0.2.1")


def test_repo_must_be_plain():
    with pytest.raises(ValueError):
        Updater({"repo": "evil.com/x/../y"}, Path("/tmp"))


def test_brewery_refuses_update_while_brewing(tmp_path, updater):
    b = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    try:
        b.updater = updater
        b.start_session("water-test")
        with pytest.raises(CommandError, match="brew"):
            b.request_update("v0.2.1")
        b.session_command("stop")
        b.kettle_command("main", mode="power", power=50)
        b.tick(1.0)
        with pytest.raises(CommandError, match="heaters"):
            b.request_update("v0.2.1")
        b.kettle_command("main", mode="off")
        b.tick(1.0)
        b.request_update("v0.2.1")
        assert updater.pending()
        b.set_update_channel("beta")
        assert b.update_info()["channel"] == "beta"
        with pytest.raises(CommandError):
            b.set_update_channel("nightly")
    finally:
        b.close()


# --- the root-side installer ------------------------------------------------

def make_tarball(top="BurPi-0.2.1", extra=None) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        def add(name, data=b"", kind=tarfile.REGTYPE, mode=0o644, link=""):
            ti = tarfile.TarInfo(name)
            ti.type, ti.mode, ti.size, ti.linkname = kind, mode, len(data), link
            tar.addfile(ti, io.BytesIO(data) if data else None)
        for src in (ROOT / "burpi").rglob("*.py"):
            add(f"{top}/burpi/{src.relative_to(ROOT / 'burpi')}", src.read_bytes())
        add(f"{top}/deploy/kiosk.sh", b"#!/bin/sh\n", mode=0o755)
        for item in extra or []:
            add(*item)
    return buf.getvalue()


def test_safe_extract(tmp_path):
    update_apply.safe_extract(make_tarball(extra=[("BurPi-0.2.1/link", b"", tarfile.SYMTYPE, 0o777, "/etc")]),
                              tmp_path / "ok")
    assert (tmp_path / "ok" / "burpi" / "__main__.py").is_file()
    assert not (tmp_path / "ok" / "link").exists()
    assert (tmp_path / "ok" / "deploy" / "kiosk.sh").stat().st_mode & 0o111
    with pytest.raises(update_apply.UpdateError):
        update_apply.safe_extract(make_tarball(extra=[("BurPi-0.2.1/../../evil", b"x")]), tmp_path / "bad")


@pytest.fixture
def install(tmp_path, monkeypatch):
    root = tmp_path / "opt"
    old = root / "releases" / "v0.1.0"
    old.mkdir(parents=True)
    (root / "current").symlink_to(old)
    data = tmp_path / "data"
    data.mkdir()
    (data / "update-request.json").write_text(json.dumps({"tag": "v0.2.1"}))
    restarts = []
    monkeypatch.setattr(update_apply, "_get", lambda url, **kw: make_tarball())
    monkeypatch.setattr(update_apply, "SYSTEMD_DIR", tmp_path / "systemd")
    monkeypatch.setattr(update_apply, "POLKIT_RULE", ("burpi-network.rules", tmp_path / "polkit" / "50-burpi.rules"))
    monkeypatch.setattr(update_apply, "USB_POLKIT_RULE", ("burpi-usb.rules", tmp_path / "polkit" / "50-burpi-usb.rules"))
    monkeypatch.setattr(update_apply, "AVAHI_SERVICE", ("burpi.avahi-service", tmp_path / "avahi" / "burpi.service"))
    monkeypatch.setattr(update_apply.subprocess, "run", lambda cmd, **kw: restarts.append(cmd)
                        if cmd[0] == "systemctl" else _real_run(cmd, **kw))
    monkeypatch.setattr(update_apply, "local_state", lambda port: None)
    return root, data, restarts


_real_run = update_apply.subprocess.run


def test_update_switches_and_restarts(install, monkeypatch):
    root, data, restarts = install
    monkeypatch.setattr(update_apply, "wait_healthy", lambda port, version: version == "0.2.1")
    assert update_apply.run(str(PROFILE), data, root) == 0
    assert (root / "current").resolve() == (root / "releases" / "v0.2.1").resolve()
    assert ["systemctl", "restart", "burpi.service"] in restarts
    assert not (data / "update-request.json").exists()
    assert json.loads((data / "update-status.json").read_text())["state"] == "done"


def test_update_rolls_back_when_new_version_does_not_start(install, monkeypatch):
    root, data, restarts = install
    monkeypatch.setattr(update_apply, "wait_healthy", lambda port, version: False)
    assert update_apply.run(str(PROFILE), data, root) == 1
    assert (root / "current").resolve() == (root / "releases" / "v0.1.0").resolve()
    assert restarts.count(["systemctl", "restart", "burpi.service"]) == 2
    assert json.loads((data / "update-status.json").read_text())["state"] == "rolled_back"


def test_update_refused_while_brewing(install, monkeypatch):
    root, data, restarts = install
    monkeypatch.setattr(update_apply, "local_state", lambda port: {"session": {"state": "running"}, "kettles": []})
    assert update_apply.run(str(PROFILE), data, root) == 1
    assert (root / "current").resolve().name == "v0.1.0"
    assert restarts == []
    st = json.loads((data / "update-status.json").read_text())
    assert st["state"] == "failed" and "brew" in st["message"]


def test_update_rejects_bad_request(install):
    root, data, restarts = install
    (data / "update-request.json").write_text(json.dumps({"tag": "v1; reboot"}))
    assert update_apply.run(str(PROFILE), data, root) == 1
    assert restarts == []


def test_version_is_a_valid_tag():
    assert parse_version(burpi.__version__) is not None


# --- going back to the previous version -------------------------------------

def fake_release(root: Path, name: str, version: str, mtime: float | None = None) -> Path:
    d = root / "releases" / name
    (d / "burpi").mkdir(parents=True)
    for src in (ROOT / "burpi").glob("*.py"):
        (d / "burpi" / src.name).write_bytes(src.read_bytes())
    for sub in ("brew", "brewfather", "control", "hal"):
        (d / "burpi" / sub).mkdir()
        for src in (ROOT / "burpi" / sub).glob("*.py"):
            (d / "burpi" / sub / src.name).write_bytes(src.read_bytes())
    init = d / "burpi" / "__init__.py"
    init.write_text(re.sub(r'__version__ = "[^"]+"', f'__version__ = "{version}"', init.read_text()))
    if mtime is not None:
        os.utime(d, (mtime, mtime))
    return d


@pytest.fixture
def installed(tmp_path):
    root = tmp_path / "opt"
    fake_release(root, "local-v0.2.0-20261201", "0.2.0", 1000)
    fake_release(root, "v0.3.0", "0.3.0", 2000)
    cur = fake_release(root, "v0.4.0-beta.1", "0.4.0-beta.1", 3000)
    fake_release(root, "v0.5.0-beta.1", "0.5.0-beta.1", 500)  # newer than current: never "back"
    (root / "releases" / ".tmp-v9.0.0").mkdir()
    (root / "current").symlink_to(cur)
    return root


def test_find_previous_picks_newest_older_version(installed):
    assert find_previous(installed, "0.4.0-beta.1")[1] == "0.3.0"
    assert find_previous(installed, "0.3.0")[1] == "0.2.0"
    assert find_previous(installed, "0.2.0") is None
    assert find_previous(installed, "not a version") is None
    assert release_version(installed / "releases" / "v0.3.0") == "0.3.0"
    assert release_version(installed / "releases" / "missing") is None


def test_request_rollback(installed, tmp_path, monkeypatch):
    monkeypatch.setattr("burpi.updater.__version__", "0.4.0-beta.1")
    u = Updater({}, tmp_path / "data", fetch=lambda url: RELEASES, install_root=installed)
    assert u.check("stable")["previous"] == "0.3.0"
    with pytest.raises(ValueError, match="previous version is 0.3.0"):
        u.request_rollback("0.2.0")
    u.request_rollback("0.3.0")
    assert json.loads(u.request_path.read_text()) | {"requested_at": 0} == \
        {"action": "rollback", "version": "0.3.0", "requested_at": 0}
    with pytest.raises(ValueError, match="already"):
        u.request_rollback("0.3.0")


def test_no_rollback_from_a_checkout(tmp_path):
    u = Updater({}, tmp_path, fetch=lambda url: RELEASES, install_root=tmp_path / "nothing")
    assert u.check("stable")["previous"] is None
    with pytest.raises(ValueError, match="install.sh"):
        u.request_rollback("0.3.0")


def test_brewery_refuses_rollback_while_brewing(tmp_path, installed, monkeypatch):
    monkeypatch.setattr("burpi.updater.__version__", "0.4.0-beta.1")
    b = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path / "bdata")
    try:
        b.updater = Updater({}, tmp_path / "data", fetch=lambda url: RELEASES, install_root=installed)
        b.start_session("water-test")
        with pytest.raises(CommandError, match="brew"):
            b.request_rollback("0.3.0")
        b.session_command("stop")
        b.request_rollback("0.3.0")
        assert b.updater.pending()
    finally:
        b.close()


@pytest.fixture
def rollback_env(installed, tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (data / "update-request.json").write_text(json.dumps({"action": "rollback", "version": "0.3.0"}))
    restarts = []
    monkeypatch.setattr(update_apply, "_get", lambda url, **kw: pytest.fail("rollback must not download"))
    monkeypatch.setattr(update_apply, "SYSTEMD_DIR", tmp_path / "systemd")
    monkeypatch.setattr(update_apply, "POLKIT_RULE", ("burpi-network.rules", tmp_path / "polkit" / "50-burpi.rules"))
    monkeypatch.setattr(update_apply, "USB_POLKIT_RULE", ("burpi-usb.rules", tmp_path / "polkit" / "50-burpi-usb.rules"))
    monkeypatch.setattr(update_apply, "AVAHI_SERVICE", ("burpi.avahi-service", tmp_path / "avahi" / "burpi.service"))
    monkeypatch.setattr(update_apply.subprocess, "run", lambda cmd, **kw: restarts.append(cmd)
                        if cmd[0] == "systemctl" else _real_run(cmd, **kw))
    monkeypatch.setattr(update_apply, "local_state", lambda port: None)
    return installed, data, restarts


def test_rollback_switches_to_previous(rollback_env, monkeypatch):
    root, data, restarts = rollback_env
    monkeypatch.setattr(update_apply, "wait_healthy", lambda port, version: version == "0.3.0")
    assert update_apply.run(str(PROFILE), data, root) == 0
    assert (root / "current").resolve().name == "v0.3.0"
    assert ["systemctl", "restart", "burpi.service"] in restarts
    assert not (data / "update-request.json").exists()
    st = json.loads((data / "update-status.json").read_text())
    assert st["state"] == "done" and st["action"] == "rollback" and st["tag"] == "v0.3.0"
    assert (root / "releases" / "v0.4.0-beta.1").is_dir()  # kept, so it can be installed again


def test_rollback_stays_when_old_version_does_not_start(rollback_env, monkeypatch):
    root, data, restarts = rollback_env
    monkeypatch.setattr(update_apply, "wait_healthy", lambda port, version: False)
    assert update_apply.run(str(PROFILE), data, root) == 1
    assert (root / "current").resolve().name == "v0.4.0-beta.1"
    assert restarts.count(["systemctl", "restart", "burpi.service"]) == 2
    assert json.loads((data / "update-status.json").read_text())["state"] == "failed"


def test_rollback_refused_while_heating(rollback_env, monkeypatch):
    root, data, restarts = rollback_env
    monkeypatch.setattr(update_apply, "local_state", lambda port: {"kettles": [{"output": 40}]})
    assert update_apply.run(str(PROFILE), data, root) == 1
    assert (root / "current").resolve().name == "v0.4.0-beta.1"
    assert restarts == []
    assert "heating" in json.loads((data / "update-status.json").read_text())["message"]


@pytest.mark.parametrize("version", ["0.2.0", "../../etc", None, "0.5.0-beta.1"])
def test_rollback_only_to_the_previous_version(rollback_env, version):
    root, data, restarts = rollback_env
    (data / "update-request.json").write_text(json.dumps({"action": "rollback", "version": version}))
    assert update_apply.run(str(PROFILE), data, root) == 1
    assert (root / "current").resolve().name == "v0.4.0-beta.1"
    assert restarts == []


def test_install_avahi_announces_the_configured_port(tmp_path, monkeypatch):
    release = tmp_path / "release"
    (release / "deploy").mkdir(parents=True)
    (release / "deploy" / "burpi.avahi-service").write_text("<port>@PORT@</port>")
    dst = tmp_path / "avahi" / "burpi.service"
    monkeypatch.setattr(update_apply, "AVAHI_SERVICE", ("burpi.avahi-service", dst))
    update_apply.install_avahi(release, 8080)
    assert not dst.exists()  # no avahi-daemon (no services folder): nothing to do
    dst.parent.mkdir()
    update_apply.install_avahi(release, 9090)
    assert dst.read_text() == "<port>9090</port>"
