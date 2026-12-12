"""Checks on the files in deploy/ that are easy to break and only fail on a real Pi."""

from __future__ import annotations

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
