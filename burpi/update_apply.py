"""Install a BurPi release from GitHub. Runs as root, started by burpi-update.path.

BurPi (unprivileged) writes ``update-request.json`` in its data folder; this
script then:

1. checks with BurPi that no brew is running and no element is on,
2. downloads the release tarball from GitHub over HTTPS and unpacks it to
   ``/opt/burpi/releases/<tag>``,
3. checks that the new code imports and accepts the machine profile,
4. points ``/opt/burpi/current`` at it and restarts BurPi,
5. waits for the new version to answer, and rolls back to the previous one
   if it doesn't within 60 s.

The repository comes from the root-owned profile (/etc/burpi/config.toml),
never from the request file, and the tag must be a plain version number.

"Go back" (``{"action": "rollback", "version": ...}``) switches to the previous
release that is still kept under ``/opt/burpi/releases`` instead: nothing is
downloaded, and the folder is picked here, never taken from the request. It
gets the same idle check, start check and health check, and if the old version
doesn't answer, BurPi stays on the version it ran before.

    python3 -m burpi.update_apply --config /etc/burpi/config.toml --data-dir /var/lib/burpi
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path, PurePosixPath

from .config import load_config
from .updater import DEFAULT_REPO, INSTALL_ROOT, REPO_RE, find_previous, is_valid_tag, release_version

log = logging.getLogger("burpi.update")

MAX_DOWNLOAD = 50 * 1024 * 1024
HEALTH_TIMEOUT_S = 60
KEEP_RELEASES = 3
UNITS = ("burpi.service", "burpi-update.service", "burpi-update.path")
SYSTEMD_DIR = Path("/etc/systemd/system")
# Lets the service manage WiFi through NetworkManager (Settings > Network).
POLKIT_RULE = ("burpi-network.rules", Path("/etc/polkit-1/rules.d/50-burpi-network.rules"))
# Brew log > Copy to USB (mount through udisks2).
USB_POLKIT_RULE = ("burpi-usb.rules", Path("/etc/polkit-1/rules.d/50-burpi-usb.rules"))
# mDNS announcement for the Android app; only installed where avahi-daemon is present.
AVAHI_SERVICE = ("burpi.avahi-service", Path("/etc/avahi/services/burpi.service"))


class UpdateError(Exception):
    pass


class Status:
    def __init__(self, path: Path, tag: str):
        self.path = path
        self.data = {"tag": tag, "started_at": time.time()}

    def set(self, state: str, message: str = "", **extra) -> None:
        self.data.update(state=state, message=message, time=time.time(), **extra)
        log.info("%s %s", state, message)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data), encoding="utf-8")
        os.chmod(tmp, 0o644)
        tmp.replace(self.path)


def _get(url: str, timeout: float = 30.0, limit: int = MAX_DOWNLOAD) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "BurPi-updater"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise UpdateError("Download too large")
    return data


def local_state(port: int) -> dict | None:
    try:
        return json.loads(_get(f"http://127.0.0.1:{port}/api/state", timeout=3, limit=5_000_000))
    except Exception:
        return None


def check_idle(state: dict | None) -> None:
    if state is None:
        return  # BurPi isn't answering: nothing it controls can be on
    s = state.get("session")
    if s and s.get("state") in ("running", "paused"):
        raise UpdateError("A brew is in progress")
    if any((k.get("output") or 0) > 0 for k in state.get("kettles", [])):
        raise UpdateError("A heating element is on")


def safe_extract(blob: bytes, dest: Path) -> None:
    """Unpack a GitHub source tarball into ``dest``, dropping its top folder.

    Only regular files and folders are written, and nothing may land outside
    ``dest`` (no absolute paths, no '..', no links or device files).
    """
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        for m in tar.getmembers():
            parts = PurePosixPath(m.name).parts[1:]  # drop "BurPi-0.2.0/"
            if not parts:
                continue
            if PurePosixPath(m.name).is_absolute() or ".." in parts:
                raise UpdateError(f"Unsafe path in archive: {m.name}")
            target = dest.joinpath(*parts)
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif m.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tar.extractfile(m)
                with open(target, "wb") as f:
                    shutil.copyfileobj(src, f)
                os.chmod(target, 0o755 if m.mode & 0o111 else 0o644)
            # symlinks, hard links and devices are skipped on purpose
    if not (dest / "burpi" / "__main__.py").is_file():
        raise UpdateError("The archive doesn't contain BurPi")


def smoke_test(release: Path, config_path: str) -> None:
    code = ("import sys, burpi.app, burpi.server, burpi.safeoff, burpi.update_apply;"
            "from burpi.config import load_config; load_config(sys.argv[1])")
    r = subprocess.run([sys.executable, "-c", code, config_path], cwd=release,
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise UpdateError("The new version failed its start check: " + (r.stderr.strip().splitlines() or ["?"])[-1])


def install_units(release: Path) -> None:
    changed = False
    for name in UNITS:
        src = release / "deploy" / name
        dst = SYSTEMD_DIR / name
        if src.is_file() and (not dst.exists() or src.read_bytes() != dst.read_bytes()):
            shutil.copyfile(src, dst)
            changed = True
    for rule in (POLKIT_RULE, USB_POLKIT_RULE):
        rule_src, rule_dst = release / "deploy" / rule[0], rule[1]
        if rule_src.is_file() and rule_dst.parent.is_dir():
            if not rule_dst.exists() or rule_src.read_bytes() != rule_dst.read_bytes():
                shutil.copyfile(rule_src, rule_dst)
    kiosk = release / "deploy" / "kiosk.sh"
    if kiosk.is_file():
        shutil.copyfile(kiosk, release.parent.parent / "kiosk.sh")
        os.chmod(release.parent.parent / "kiosk.sh", 0o755)
    if changed:
        subprocess.run(["systemctl", "daemon-reload"], check=False)


def install_avahi(release: Path, port: int) -> None:
    """Announce BurPi over mDNS (``_burpi._tcp``) so the Android app can find it."""
    src, dst = release / "deploy" / AVAHI_SERVICE[0], AVAHI_SERVICE[1]
    if not src.is_file() or not dst.parent.is_dir():
        return
    text = src.read_text(encoding="utf-8").replace("@PORT@", str(int(port)))
    if not dst.exists() or dst.read_text(encoding="utf-8") != text:
        dst.write_text(text, encoding="utf-8")  # avahi-daemon picks up changes by itself


def point_current(root: Path, release: Path) -> None:
    tmp = root / "current.new"
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    os.symlink(release, tmp)
    os.replace(tmp, root / "current")


def wait_healthy(port: int, version: str) -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT_S
    while time.monotonic() < deadline:
        s = local_state(port)
        if s and s.get("version") == version:
            return True
        time.sleep(2)
    return False


def prune(releases: Path, keep: set[Path]) -> None:
    dirs = sorted((d for d in releases.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
    for d in dirs[KEEP_RELEASES:]:
        if d.resolve() not in keep:
            shutil.rmtree(d, ignore_errors=True)


def run(config_path: str, data_dir: Path, root: Path = INSTALL_ROOT) -> int:
    request = data_dir / "update-request.json"
    try:
        req = json.loads(request.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        req = {}
    finally:
        request.unlink(missing_ok=True)  # always consume, so the .path unit doesn't loop
    if req.get("action") == "rollback":
        return rollback(req, config_path, data_dir, root)
    tag = req.get("tag")
    status = Status(data_dir / "update-status.json", str(tag))
    if not is_valid_tag(tag):
        status.set("failed", "Invalid update request")
        return 1

    cfg = load_config(config_path)
    repo = cfg.get("update", {}).get("repo", DEFAULT_REPO)
    port = int(cfg["burpi"].get("port", 8080))
    if not REPO_RE.match(repo):
        status.set("failed", "Invalid [update] repo in the profile")
        return 1

    releases = root / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    current = root / "current"
    previous = current.resolve() if current.is_symlink() else None
    version = tag[1:] if tag.startswith("v") else tag
    new = releases / tag
    if previous is not None and new.resolve() == previous:
        new = releases / f"{tag}-{int(time.time())}"
    status.data["previous"] = previous.name if previous else None

    try:
        check_idle(local_state(port))
        status.set("downloading", f"Downloading {tag} from github.com/{repo}")
        blob = _get(f"https://github.com/{repo}/archive/refs/tags/{tag}.tar.gz")
        status.set("installing", "Unpacking and checking the new version")
        tmp = releases / f".tmp-{tag}"
        shutil.rmtree(tmp, ignore_errors=True)
        safe_extract(blob, tmp)
        smoke_test(tmp, config_path)
        shutil.rmtree(new, ignore_errors=True)
        os.replace(tmp, new)
        check_idle(local_state(port))  # again: the download may have taken a while
    except Exception as exc:
        shutil.rmtree(releases / f".tmp-{tag}", ignore_errors=True)
        status.set("failed", str(exc) if isinstance(exc, UpdateError) else f"Update failed: {exc}")
        log.exception("Update failed before switching")
        return 1

    status.set("restarting", f"Starting {tag}")
    install_units(new)
    install_avahi(new, port)
    point_current(root, new)
    subprocess.run(["systemctl", "restart", "burpi.service"], check=False)
    if wait_healthy(port, version):
        prune(releases, {new.resolve()} | ({previous} if previous else set()))
        status.set("done", f"BurPi {tag} is running")
        return 0

    if previous is None:
        status.set("failed", f"{tag} did not start, and there is no previous version to go back to")
        return 1
    log.error("%s did not answer within %d s; rolling back to %s", tag, HEALTH_TIMEOUT_S, previous.name)
    install_units(previous)
    point_current(root, previous)
    subprocess.run(["systemctl", "restart", "burpi.service"], check=False)
    status.set("rolled_back", f"{tag} did not start. Went back to {previous.name}")
    return 1


def rollback(req: dict, config_path: str, data_dir: Path, root: Path = INSTALL_ROOT) -> int:
    """Go back to the previous installed release (see the module docstring)."""
    wanted = req.get("version")
    status = Status(data_dir / "update-status.json", f"v{wanted}")
    status.data["action"] = "rollback"
    current = root / "current"
    running = current.resolve() if current.is_symlink() else None
    running_version = release_version(running) if running else None
    if not isinstance(wanted, str) or not is_valid_tag(wanted) or running is None or running_version is None:
        status.set("failed", "Invalid rollback request")
        return 1
    prev = find_previous(root, running_version)
    if prev is None or prev[1] != wanted:
        status.set("failed", f"Version {wanted} is no longer on this BurPi")
        return 1
    target = prev[0]
    status.data["previous"] = running.name
    port = int(load_config(config_path)["burpi"].get("port", 8080))

    try:
        check_idle(local_state(port))
        status.set("installing", f"Checking {wanted}")
        smoke_test(target, config_path)
        check_idle(local_state(port))
    except Exception as exc:
        status.set("failed", str(exc) if isinstance(exc, UpdateError) else f"Going back failed: {exc}")
        log.exception("Rollback failed before switching")
        return 1

    status.set("restarting", f"Starting {wanted}")
    install_units(target)
    point_current(root, target)
    subprocess.run(["systemctl", "restart", "burpi.service"], check=False)
    if wait_healthy(port, wanted):
        status.set("done", f"BurPi {wanted} is running")
        return 0

    log.error("%s did not answer within %d s; staying on %s", wanted, HEALTH_TIMEOUT_S, running_version)
    install_units(running)
    point_current(root, running)
    subprocess.run(["systemctl", "restart", "burpi.service"], check=False)
    status.set("failed", f"{wanted} did not start. Stayed on {running_version}")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="burpi.update_apply")
    ap.add_argument("-c", "--config", required=True)
    ap.add_argument("--data-dir", required=True)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return run(args.config, Path(args.data_dir))


if __name__ == "__main__":
    raise SystemExit(main())
