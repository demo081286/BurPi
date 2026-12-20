"""USB sticks: find them, mount them, copy files to them and make them safe to pull out.

The BurPi service runs as its own system user without a desktop session, so it can't use the
sticks the desktop mounts under /media/<user>. It asks udisks2 instead (``udisksctl``), which mounts
the stick for the burpi user under /media/burpi/<label>. deploy/burpi-usb.rules is the polkit rule
that allows exactly that (mount, unmount, power off), and deploy/install.sh installs udisks2.

In the simulator a folder in the data directory stands in for the stick.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

# Filesystems a stick formatted on Windows, macOS or Linux usually has.
FILESYSTEMS = {"vfat", "exfat", "ntfs", "ext4", "ext3", "ext2", "btrfs", "f2fs", "hfsplus"}
_DEVICE = re.compile(r"^/dev/[a-z0-9]+$")


class UsbError(Exception):
    """Something went wrong with the USB stick; the message is shown in the UI."""


def _size_label(n: int | None) -> str:
    if not n:
        return ""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000
    return ""


def parse_lsblk(text: str) -> list[dict]:
    """USB partitions (or whole sticks without a partition table) from ``lsblk -J -b -o ...``."""
    try:
        data = json.loads(text or "{}")
    except json.JSONDecodeError:
        return []
    out = []

    def walk(dev: dict, usb: bool) -> None:
        usb = usb or dev.get("tran") == "usb"
        if usb and dev.get("fstype") in FILESYSTEMS and dev.get("type") in ("part", "disk"):
            path = dev.get("path") or f"/dev/{dev.get('name', '')}"
            if _DEVICE.match(path):
                size = int(dev["size"]) if str(dev.get("size") or "").isdigit() else None
                mounts = [m for m in (dev.get("mountpoints") or [dev.get("mountpoint")]) if m]
                out.append({"device": path, "label": dev.get("label") or dev.get("model") or path.rsplit("/", 1)[-1],
                            "fstype": dev.get("fstype"), "size": size, "size_label": _size_label(size),
                            "mountpoint": mounts[0] if mounts else None})
        for child in dev.get("children") or []:
            walk(child, usb)

    for dev in data.get("blockdevices") or []:
        walk(dev, False)
    return out


class UsbDrives:
    """Real sticks through lsblk and udisksctl."""

    def __init__(self, lsblk: str = "lsblk", udisksctl: str = "udisksctl"):
        self.lsblk = lsblk
        self.udisksctl = udisksctl

    def _run(self, *args: str, timeout: float = 30) -> str:
        try:
            p = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout,
                               env={**os.environ, "LC_ALL": "C"})
        except FileNotFoundError:
            raise UsbError(f"{args[0]} is missing. Install it with: sudo apt install udisks2") from None
        except subprocess.TimeoutExpired:
            raise UsbError("The USB stick did not answer") from None
        if p.returncode != 0:
            msg = (p.stderr or p.stdout).strip().splitlines()
            raise UsbError(msg[-1] if msg else f"{args[0]} failed")
        return p.stdout

    def list(self) -> list[dict]:
        try:
            out = self._run(self.lsblk, "-J", "-b", "-o",
                            "NAME,PATH,TRAN,TYPE,FSTYPE,LABEL,MODEL,SIZE,MOUNTPOINTS", timeout=10)
        except UsbError as exc:
            log.debug("lsblk: %s", exc)
            return []
        return parse_lsblk(out)

    def _find(self, device: str) -> dict:
        drive = next((d for d in self.list() if d["device"] == device), None)
        if drive is None:
            raise UsbError("The USB stick is gone. Plug it in and try again.")
        return drive

    def mount(self, device: str) -> tuple[Path, bool]:
        """Mount point of the stick, and whether we mounted it (and should unmount it again)."""
        drive = self._find(device)
        if drive["mountpoint"]:
            return Path(drive["mountpoint"]), False
        out = self._run(self.udisksctl, "mount", "--no-user-interaction", "-b", device)
        m = re.search(r" at (/\S.*?)\.?\s*$", out.strip())
        if m:
            return Path(m.group(1)), True
        drive = self._find(device)
        if not drive["mountpoint"]:
            raise UsbError("Could not open the USB stick")
        return Path(drive["mountpoint"]), True

    def finish(self, device: str, mounted_by_us: bool) -> bool:
        """Flush and, if we mounted it, unmount and power off. True if it is safe to remove."""
        os.sync()
        if not mounted_by_us:
            return False
        try:
            self._run(self.udisksctl, "unmount", "--no-user-interaction", "-b", device)
        except UsbError as exc:
            log.warning("USB: could not unmount %s: %s", device, exc)
            return False
        try:
            disk = re.sub(r"(?<=[a-z])p?\d+$", "", device) if re.search(r"[a-z]\d+$", device) else device
            self._run(self.udisksctl, "power-off", "--no-user-interaction", "-b", disk)
        except UsbError as exc:
            log.info("USB: could not power off %s (it is unmounted, so safe anyway): %s", device, exc)
        return True


class SimulatedUsb:
    """A folder that plays the USB stick in the simulator and in tests."""

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)

    def list(self) -> list[dict]:
        return [{"device": "/dev/sim1", "label": "SIMULATED", "fstype": "vfat", "size": 8_000_000_000,
                 "size_label": "8.0 GB", "mountpoint": str(self.folder)}]

    def mount(self, device: str) -> tuple[Path, bool]:
        if device != "/dev/sim1":
            raise UsbError("The USB stick is gone. Plug it in and try again.")
        self.folder.mkdir(parents=True, exist_ok=True)
        return self.folder, True

    def finish(self, device: str, mounted_by_us: bool) -> bool:
        return mounted_by_us


def free_bytes(path: Path) -> int | None:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None
