"""The Sailfish OS app: address rules, alerts, and what the Jolla Store requires."""

import importlib.util
import json
import re
import shutil
import subprocess
from configparser import ConfigParser
from pathlib import Path

import pytest

from burpi import __version__
from burpi.app import LANGUAGES

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "sailfish"
JS = APP / "qml" / "js"

needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_js(files, expression, value=None):
    """Runs QML's JavaScript files in Node: the last one is the scope, earlier ones are imports."""
    code = "const Qt = { locale: () => ({ name: 'en_GB' }) };\n"
    for name, alias in files:
        body = re.sub(r"^\.(pragma|import).*$", "", (JS / name).read_text(encoding="utf-8"), flags=re.M)
        if alias:
            names = re.findall(r"^(?:var|function) (\w+)", body, flags=re.M)
            code += f"const {alias} = (() => {{ {body}\nreturn {{ {', '.join(names)} }} }})();\n"
        else:
            code += body
    code += f"\nconst input = {json.dumps(value)};\nconsole.log(JSON.stringify({expression}))"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(out.stdout)


ADDRESS = [("address.js", None)]
STATE = [("alerts.js", "Alerts"), ("state.js", None)]


@needs_node
def test_typed_addresses():
    cases = {  # the same cases as BurPiAddressTest.kt, where they overlap
        "192.168.1.50": "http://192.168.1.50:8080/",
        " 192.168.1.50:8081 ": "http://192.168.1.50:8081/",
        "http://10.0.0.5:8080/api/state?x=1": "http://10.0.0.5:8080/",
        "BurPi.local": "http://burpi.local:8080/",
        "fe80::1": "http://[fe80::1]:8080/",
        "[fd00::5]:90": "http://[fd00::5]:90/",
        "https://burpi.local": "", "": "", "a b": "", "me@192.168.1.5": "", "192.168.1.5:0": "",
        "192.168.1.5:70000": "", "192.168.1.5:x": "", "..": "", "-x": "", "javascript:alert(1)": "",
    }
    got = run_js(ADDRESS, "input.map(normalize)", list(cases))
    assert dict(zip(cases, got)) == cases


@needs_node
def test_only_local_addresses_are_shown_in_the_app():
    local = ["10.1.2.3", "172.16.0.1", "172.31.0.1", "192.168.0.9", "169.254.1.1", "127.0.0.1", "burpi",
             "burpi.local", "pi.lan", "[fe80::1]", "fd12::1", "::1"]
    outside = ["8.8.8.8", "172.32.0.1", "192.169.0.1", "example.org", "burpi.local.example.org",
               "2001:db8::1", "192.168.1", "192.168.1.300", ""]
    assert run_js(ADDRESS, "input.map(isLocal)", local) == [True] * len(local)
    assert run_js(ADDRESS, "input.map(isLocal)", outside) == [False] * len(outside)


@needs_node
def test_where_the_page_may_go():
    base = "http://192.168.1.50:8080/"
    cases = {
        "http://192.168.1.50:8080/": "stay",
        "http://192.168.1.50:8080/api/brews/download": "stay",
        "http://192.168.1.77:8080/": "follow",
        "http://192.168.1.77/": "external",
        "http://192.168.1.50/": "external",
        "http://192.168.1.50:8080@evil.example/": "external",
        "http://203.0.113.5:8080/": "external",
        "https://ko-fi.com/Demo86": "external",
        "about:blank": "ignore",
        "file:///etc/passwd": "ignore",
        "": "ignore",
    }
    got = run_js(ADDRESS, f"input.map((u) => navigation({json.dumps(base)}, u))", list(cases))
    assert dict(zip(cases, got)) == cases


@needs_node
def test_only_web_links_leave_the_page():
    titles = ["burpi-open:https://github.com/x", "burpi-open:file:///etc/passwd", "burpi-open:tel:1", "BurPi",
              "burpi-download:http://192.168.1.50:8080/api/brews/download"]
    assert run_js([("page.js", None)], "input.map(linkIn)", titles) == ["https://github.com/x", "", "", "", ""]
    assert run_js([("page.js", None)], "input.map(downloadIn)", titles)[-1].endswith("/api/brews/download")


def _snapshot(*events, **extra):
    return {"language": "en", "events": [{"id": i, **e} for i, e in events], "kettles": [], **extra}


@needs_node
def test_alerts():
    snap = _snapshot((4, {"type": "hop_addition", "name": "Cascade", "amount": "25 g"}),
                     (5, {"type": "step_started", "name": "Boil"}),
                     (6, {"type": "fault", "code": "sensor_fault"}))

    def alerts(last):
        return run_js(STATE, f"newAlerts(input, {last})", snap)

    assert alerts(-1) == {"lastId": 6, "alerts": []}  # just connected: nothing old
    assert alerts(6) == {"lastId": 6, "alerts": []}
    assert [a["title"] for a in alerts(3)["alerts"]] == ["Add now: Cascade", "Heaters locked for safety"]
    assert len(alerts(4)["alerts"]) == 1
    assert len(alerts(99)["alerts"]) == 2  # BurPi restarted: its event numbers start over


@needs_node
def test_alerts_for_every_event_the_web_ui_notifies_about():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    body = js[js.index("function onEvent(e)"):]
    body = body[:body.index("\n}\n")]
    types = re.findall(r'case "(\w+)":[^\n]*(?:showAlert|notifyApp)\(', body)
    assert "fault" in types
    snap = _snapshot(*[(i + 1, {"type": t, "name": "x"}) for i, t in enumerate(types)])
    assert len(run_js(STATE, "newAlerts(input, 0).alerts", snap)) == len(types)


@needs_node
def test_busy():
    def busy(session, mode):
        return run_js(STATE, "busy(input)", {"session": session, "kettles": [{"id": "main", "mode": mode}]})

    assert busy(None, "off") is False
    assert busy({"state": "done"}, "off") is False
    assert busy({"state": "paused"}, "off") is True
    assert busy(None, "autotune") is True


def test_alert_texts_match_the_web_ui():
    tool = _load(ROOT / "tools" / "sailfish_strings.py")
    text = (JS / "alerts.js").read_text(encoding="utf-8")
    assert text == tool.render(), "run python3 tools/sailfish_strings.py"
    assert sorted(re.findall(r"^    (\w+): \{", text, flags=re.M)) == sorted(LANGUAGES)


def test_app_texts_are_complete():
    text = (JS / "strings.js").read_text(encoding="utf-8")
    nb, en = text.split("\n    en: {")
    keys = [re.findall(r"^        (\w+):", part, flags=re.M) for part in (nb, en)]
    assert keys[0] == keys[1]
    used = set()
    for qml in (APP / "qml").rglob("*.qml"):
        used |= set(re.findall(r'Strings\.t\("(\w+)"', qml.read_text(encoding="utf-8")))
    assert used == set(keys[0])


def test_package_version_only_goes_up():
    rpm_version = _load(APP / "version.py").rpm_version
    order = ["0.4.0-beta.9", "0.4.0-beta.10", "0.4.0-rc.1", "0.4.0", "0.4.1-beta.1", "0.5.0-beta.1"]
    versions = [rpm_version(v) for v in order]
    assert versions == ["0.4.9", "0.4.10", "0.4.51", "0.4.99", "0.4.101", "0.5.1"]
    numbers = [tuple(map(int, v.split("."))) for v in versions]
    assert numbers == sorted(numbers)
    for no_room in ("0.4.0-beta.50", "0.4.0-rc.49"):  # would collide with another version
        with pytest.raises(SystemExit):
            rpm_version(no_room)


def test_package_file_name_follows_the_store_rules():
    # The naming guide on harbour.jolla.com's upload page. Its validator script doesn't check this.
    spec = (APP / "rpm" / "harbour-burpi.spec").read_text(encoding="utf-8")
    name, release = (re.search(rf"^{k}:\s*(\S+)", spec, flags=re.M)[1] for k in ("Name", "Release"))
    version = _load(APP / "version.py").rpm_version(__version__)
    rule = r"harbour-[a-z0-9][a-z0-9._-]{2,49}-\d+(\.\d+){0,2}-[0-9._]+\.(aarch64|armv7hl|i486|noarch)\.rpm"
    for arch in ("aarch64", "armv7hl", "i486"):
        file = f"{name}-{version}-{release}.{arch}.rpm"
        assert len(file) <= 100
        assert re.fullmatch(rule, file)


def test_desktop_file_follows_the_store_rules():
    # sailfish/build.sh runs the store's own check; these are the parts that are easy to break.
    desktop = ConfigParser(interpolation=None)
    desktop.optionxform = str
    desktop.read(APP / "harbour-burpi.desktop", encoding="utf-8")
    assert desktop["Desktop Entry"]["Exec"] == desktop["Desktop Entry"]["Icon"] == "harbour-burpi"
    allowed = {"Audio", "Documents", "Downloads", "Internet", "MediaIndexing", "WebView"}
    assert set(desktop["X-Sailjail"]["Permissions"].split(";")) == allowed
    for size in (86, 108, 128, 172):
        assert (APP / "icons" / f"{size}x{size}" / "harbour-burpi.png").is_file()
