"""Checks on the files in deploy/ that are easy to break and only fail on a real Pi."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_scripts_are_executable_in_git():
    # docs/install.md tells people to run ./deploy/install.sh, so git must store the +x bit.
    out = subprocess.run(["git", "ls-files", "-s", "deploy/*.sh"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    modes = {line.split("\t")[1]: line.split()[0] for line in out.splitlines()}
    assert modes, "no scripts found in deploy/"
    for path, mode in modes.items():
        assert mode == "100755", f"{path} is not executable in git (mode {mode})"


def test_service_gives_lgpio_a_writable_directory():
    unit = (ROOT / "deploy" / "burpi.service").read_text()
    assert "StateDirectory=burpi" in unit
    assert "Environment=LG_WD=/var/lib/burpi" in unit


def test_kiosk_autostart_entry_runs_the_installed_script():
    entry = (ROOT / "deploy" / "burpi-kiosk.desktop").read_text()
    assert "Exec=/opt/burpi/kiosk.sh" in entry
    install = (ROOT / "deploy" / "install.sh").read_text()
    assert "/etc/xdg/autostart/burpi-kiosk.desktop" in install


def test_plymouth_theme_is_complete():
    theme = ROOT / "deploy" / "plymouth" / "burpi"
    conf = (theme / "burpi.plymouth").read_text()
    assert "ModuleName=script" in conf
    assert "ScriptFile=/usr/share/plymouth/themes/burpi/burpi.script" in conf
    # Every image the script loads must exist and be copied by install-splash.sh.
    script = (theme / "burpi.script").read_text()
    images = re.findall(r'Image\("([^"]+)"\)', script)
    assert images
    installer = (ROOT / "deploy" / "install-splash.sh").read_text()
    for name in images + ["burpi.plymouth", "burpi.script"]:
        assert (theme / name).is_file(), name
        assert f"plymouth/burpi/{name}" in installer, f"install-splash.sh does not copy {name}"
    for name in images:
        assert (theme / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", f"{name} is not a PNG"


def test_install_runs_the_splash_installer_without_failing_the_install():
    install = (ROOT / "deploy" / "install.sh").read_text()
    # A splash problem must never stop BurPi itself from being installed.
    assert "elif ./deploy/install-splash.sh; then" in install
    assert 'BURPI_SPLASH:-1' in install


def test_avahi_service_announces_burpi_for_the_android_app():
    xml = (ROOT / "deploy" / "burpi.avahi-service").read_text()
    assert "<type>_burpi._tcp</type>" in xml  # what android/ discovers (BurPiFinder.SERVICE_TYPE)
    assert "<port>@PORT@</port>" in xml
    finder = (ROOT / "android" / "app" / "src" / "main" / "java" / "io" / "github" / "demo081286" / "burpi"
              / "BurPiFinder.kt").read_text()
    assert '"_burpi._tcp"' in finder
    install = (ROOT / "deploy" / "install.sh").read_text()
    assert "/etc/avahi/services/burpi.service" in install
