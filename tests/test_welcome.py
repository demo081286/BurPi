"""Welcome screen on first run (and after a reinstall), release notes after an upgrade."""

from pathlib import Path

import pytest

import burpi
from burpi import app as app_mod
from burpi.app import FIRST_RUN_MARKER, Brewery
from burpi.config import Settings, load_config
from burpi.updater import Updater

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "config" / "braumeister-plus-50.toml"

RELEASES = [
    {"tag_name": "v0.3.0-beta.9", "prerelease": True, "draft": False, "body": "beta 9"},
    {"tag_name": "v0.3.0-beta.10", "prerelease": True, "draft": False, "body": "beta 10"},
    {"tag_name": "v0.3.0-beta.11", "prerelease": True, "draft": False, "body": "beta 11"},
    {"tag_name": "v0.3.0-beta.12", "prerelease": True, "draft": False, "body": "not yet"},
    {"tag_name": "v0.3.0", "prerelease": False, "draft": True, "body": "draft"},
    {"tag_name": "v0.2.1", "prerelease": False, "draft": False, "body": "fixes"},
    {"tag_name": "v0.2.0", "prerelease": False, "draft": False, "body": "first"},
]


def brewery(data_dir: Path) -> Brewery:
    return Brewery(load_config(PROFILE), simulate=True, data_dir=data_dir)


@pytest.fixture
def at_beta11(monkeypatch):
    monkeypatch.setattr(app_mod, "__version__", "0.3.0-beta.11")


def test_fresh_install_shows_setup_until_done(tmp_path, at_beta11):
    b = brewery(tmp_path)
    try:
        assert b.snapshot()["welcome"] == "setup"
        b.update_settings({"language": "nb"})  # choosing a language doesn't finish it
        assert b.welcome == "setup"
        b.finish_welcome()
        assert b.snapshot()["welcome"] is None
    finally:
        b.close()
    b = brewery(tmp_path)  # stays done after a restart
    try:
        assert b.welcome is None
    finally:
        b.close()


def test_reinstall_marker_shows_setup_again(tmp_path, at_beta11):
    s = Settings(tmp_path / "settings.json")
    s.set("setup_done", True)
    s.set("seen_version", "0.3.0-beta.11")
    s.set("language", "nb")
    (tmp_path / FIRST_RUN_MARKER).touch()
    b = brewery(tmp_path)
    try:
        assert b.welcome == "setup"
        assert b.language == "nb"  # settings survive a reinstall
        assert not (tmp_path / FIRST_RUN_MARKER).exists()
    finally:
        b.close()


def test_upgrade_shows_whats_new_once(tmp_path, at_beta11):
    s = Settings(tmp_path / "settings.json")
    s.set("setup_done", True)
    s.set("seen_version", "0.3.0-beta.9")
    b = brewery(tmp_path)
    try:
        assert b.welcome == "whats_new"
        b.finish_welcome()
        assert b.welcome is None
    finally:
        b.close()


def test_install_from_before_the_welcome_screen_counts_as_upgrade(tmp_path, at_beta11):
    Settings(tmp_path / "settings.json").set("language", "en")
    b = brewery(tmp_path)
    try:
        assert b.welcome == "whats_new"
    finally:
        b.close()


def test_downgrade_shows_nothing(tmp_path, at_beta11):
    s = Settings(tmp_path / "settings.json")
    s.set("setup_done", True)
    s.set("seen_version", "0.3.0")
    b = brewery(tmp_path)
    try:
        assert b.welcome is None
    finally:
        b.close()


def notes(seen, current):
    u = Updater({}, Path("/nonexistent"), fetch=lambda url: RELEASES)
    return [r["tag_name"] for r in u.notes_since(seen, current)["releases"]]


def test_notes_since_last_seen_version():
    assert notes("0.3.0-beta.9", "0.3.0-beta.11") == ["v0.3.0-beta.11", "v0.3.0-beta.10"]
    assert notes(None, "0.3.0-beta.11") == ["v0.3.0-beta.11"]
    assert notes("0.3.0-beta.11", "0.3.0-beta.11") == []
    # A stable version lists the stable releases since, not the betas on the way.
    assert notes("0.2.0", "0.2.1") == ["v0.2.1"]
    assert notes("0.1.0", "0.3.0-beta.10") == ["v0.3.0-beta.10", "v0.3.0-beta.9", "v0.2.1", "v0.2.0"]


def test_notes_offline():
    def down(url):
        raise OSError("no network")
    out = Updater({}, Path("/nonexistent"), fetch=down).notes_since(None, burpi.__version__)
    assert out["releases"] == [] and out["error"]


def test_whats_new_lists_releases_since_last_seen(tmp_path, at_beta11):
    s = Settings(tmp_path / "settings.json")
    s.set("setup_done", True)
    s.set("seen_version", "0.3.0-beta.9")
    b = brewery(tmp_path)
    try:
        b.updater = Updater({}, tmp_path, fetch=lambda url: RELEASES)
        tags = [r["tag_name"] for r in b.whats_new()["releases"]]
        assert tags == ["v0.3.0-beta.11", "v0.3.0-beta.10"]
    finally:
        b.close()


def test_install_script_leaves_the_first_run_marker():
    text = (ROOT / "deploy" / "install.sh").read_text(encoding="utf-8")
    assert f"/var/lib/burpi/{FIRST_RUN_MARKER}" in text
