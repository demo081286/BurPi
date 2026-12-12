"""Software updates from GitHub Releases, with a stable and a beta channel.

* **stable** - the newest release that is not marked as a pre-release.
* **beta**   - the newest release of all, pre-releases included.

Releases are tagged ``vMAJOR.MINOR.PATCH`` (stable) or
``vMAJOR.MINOR.PATCH-beta.N`` / ``-rc.N`` (beta). This module only *checks*
and *asks* for an update. BurPi runs as an unprivileged user, so the install
itself is done by ``burpi.update_apply``, started as root by the
``burpi-update.path`` systemd unit when the request file appears.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.request
from pathlib import Path

from . import __version__

log = logging.getLogger(__name__)

CHANNELS = ("stable", "beta")
TAG_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
DEFAULT_REPO = "demo081286/BurPi"
INSTALL_ROOT = Path("/opt/burpi")
CACHE_S = 3600  # GitHub allows 60 unauthenticated API calls per hour
VERSION_LINE = re.compile(r'^__version__\s*=\s*"([^"]+)"', re.M)


def parse_version(tag: str) -> tuple | None:
    """Sortable key for a version tag; a pre-release sorts before its release."""
    m = TAG_RE.match(tag.strip())
    if not m:
        return None
    major, minor, patch, pre = m.groups()
    if pre is None:
        pre_key: tuple = (1,)
    else:
        pre_key = (0, *[(0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")])
    return (int(major), int(minor), int(patch), pre_key)


def is_valid_tag(tag: str) -> bool:
    return isinstance(tag, str) and parse_version(tag) is not None and len(tag) <= 64


def _fetch_json(url: str, timeout: float = 10.0):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": f"BurPi/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(2_000_000))


def pick_latest(releases: list[dict], channel: str) -> dict | None:
    best, best_key = None, None
    for r in releases:
        tag = r.get("tag_name") or ""
        key = parse_version(tag)
        if r.get("draft") or key is None:
            continue
        if channel == "stable" and (r.get("prerelease") or key[3] != (1,)):
            continue
        if best_key is None or key > best_key:
            best, best_key = r, key
    return best


def release_version(release: Path) -> str | None:
    """The ``__version__`` of an installed release folder, or None if it isn't readable."""
    try:
        text = (release / "burpi" / "__init__.py").read_text(encoding="utf-8")[:10_000]
    except OSError:
        return None
    m = VERSION_LINE.search(text)
    return m.group(1) if m and parse_version(m.group(1)) is not None else None


def find_previous(root: Path, current: str) -> tuple[Path, str] | None:
    """The installed release to roll back to: the newest version below ``current`` that is still
    kept under ``root/releases`` (the updater keeps the last few). Returns (folder, version)."""
    cur = parse_version(current)
    releases = root / "releases"
    if cur is None or not releases.is_dir():
        return None
    link = root / "current"
    running = link.resolve() if link.is_symlink() else None
    best = None
    for d in releases.iterdir():
        if d.name.startswith(".") or d.is_symlink() or not d.is_dir() or d.resolve() == running:
            continue
        if not (d / "burpi" / "__main__.py").is_file():
            continue
        version = release_version(d)
        key = parse_version(version) if version else None
        if key is None or key >= cur:
            continue
        if best is None or key > best[0] or (key == best[0] and d.stat().st_mtime > best[1].stat().st_mtime):
            best = (key, d, version)
    return (best[1], best[2]) if best else None


class Updater:
    def __init__(self, cfg: dict | None, data_dir: Path, fetch=_fetch_json,
                 install_root: Path = INSTALL_ROOT):
        cfg = cfg or {}
        self.repo = cfg.get("repo", DEFAULT_REPO)
        if not REPO_RE.match(self.repo):
            raise ValueError(f"[update] repo must look like 'owner/name', got '{self.repo}'")
        self.enabled = bool(cfg.get("enabled", True))
        self.data_dir = Path(data_dir)
        self.request_path = self.data_dir / "update-request.json"
        self.status_path = self.data_dir / "update-status.json"
        self.install_root = Path(install_root)
        self._fetch = fetch
        self._cache: tuple[float, list[dict]] | None = None

    # --- state ------------------------------------------------------------
    def installed(self) -> bool:
        """True when BurPi runs from the release layout that the updater manages."""
        return (self.install_root / "current").is_symlink()

    def status(self) -> dict | None:
        try:
            return json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def pending(self) -> bool:
        return self.request_path.exists()

    # --- checking ---------------------------------------------------------
    def releases(self, force: bool = False) -> list[dict]:
        now = time.monotonic()
        if not force and self._cache and now - self._cache[0] < CACHE_S:
            return self._cache[1]
        data = self._fetch(f"https://api.github.com/repos/{self.repo}/releases?per_page=50")
        if not isinstance(data, list):
            raise ValueError("Unexpected answer from GitHub")
        slim = [{"tag_name": r.get("tag_name") or "", "name": r.get("name") or "",
                 "prerelease": bool(r.get("prerelease")), "draft": bool(r.get("draft")),
                 "published_at": r.get("published_at"), "body": (r.get("body") or "")[:4000],
                 "html_url": r.get("html_url") or ""} for r in data if isinstance(r, dict)]
        self._cache = (now, slim)
        return slim

    def check(self, channel: str, force: bool = False) -> dict:
        if channel not in CHANNELS:
            raise ValueError(f"Channel must be one of {', '.join(CHANNELS)}")
        out = {"current": __version__, "channel": channel, "repo": self.repo,
               "can_install": self.enabled and self.installed(), "latest": None,
               "previous": self.previous_version(),
               "available": False, "pending": self.pending(), "status": self.status(), "error": None}
        try:
            latest = pick_latest(self.releases(force), channel)
        except Exception as exc:  # network down, rate limited, GitHub changed ...
            log.warning("Update check failed: %s", exc)
            out["error"] = "Could not reach GitHub"
            return out
        if latest:
            out["latest"] = {k: latest[k] for k in ("tag_name", "name", "prerelease", "published_at",
                                                    "body", "html_url")}
            cur = parse_version(__version__)
            out["available"] = cur is None or parse_version(latest["tag_name"]) > cur
        return out

    def notes_since(self, seen: str | None, current: str = __version__) -> dict:
        """Release notes for what's new in ``current`` since ``seen`` (the version the brewer saw
        last), newest first. A stable version only lists stable releases; a beta lists them all."""
        cur = parse_version(current)
        low = parse_version(seen) if seen else None
        out = {"current": current, "releases": [], "error": None}
        if cur is None:
            return out
        try:
            releases = self.releases()
        except Exception as exc:
            log.warning("Could not fetch release notes: %s", exc)
            out["error"] = "Could not reach GitHub"
            return out
        picked = []
        for r in releases:
            key = parse_version(r["tag_name"])
            if r["draft"] or key is None or key > cur:
                continue
            if low is None and key != cur:  # first time: only the version that runs now
                continue
            if low is not None and key <= low:
                continue
            if cur[3] == (1,) and key[3] != (1,) and key != cur:
                continue
            picked.append((key, r))
        picked.sort(key=lambda kr: kr[0], reverse=True)
        out["releases"] = [{k: r[k] for k in ("tag_name", "name", "prerelease", "published_at", "body")}
                           for _, r in picked]
        return out

    def previous_version(self) -> str | None:
        """The version that "Go back" would return to, or None if there is none on this Pi."""
        if not self.installed():
            return None
        prev = find_previous(self.install_root, __version__)
        return prev[1] if prev else None

    # --- installing -------------------------------------------------------
    def request_install(self, tag: str) -> None:
        """Ask the root updater to install ``tag``. The caller checks that nothing is heating."""
        if not self.enabled:
            raise ValueError("Updates are turned off in the profile ([update] enabled = false)")
        if not self.installed():
            raise ValueError("Updates only work on a Pi installed with deploy/install.sh")
        if not is_valid_tag(tag):
            raise ValueError("Not a valid version")
        if tag not in {r["tag_name"] for r in self.releases() if not r["draft"]}:
            raise ValueError(f"No release '{tag}' on GitHub")
        if self.pending():
            raise ValueError("An update is already in progress")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.request_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"tag": tag, "requested_at": time.time()}), encoding="utf-8")
        tmp.replace(self.request_path)
        log.info("Update to %s requested", tag)

    def request_rollback(self, version: str) -> None:
        """Ask the root updater to go back to the previous installed ``version``. Nothing is
        downloaded. The caller checks that nothing is heating."""
        if not self.enabled:
            raise ValueError("Updates are turned off in the profile ([update] enabled = false)")
        if not self.installed():
            raise ValueError("Going back only works on a Pi installed with deploy/install.sh")
        prev = self.previous_version()
        if prev is None:
            raise ValueError("There is no previous version on this BurPi")
        if version != prev:
            raise ValueError(f"The previous version is {prev}, not {version}")
        if self.pending():
            raise ValueError("An update is already in progress")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.request_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"action": "rollback", "version": version,
                                   "requested_at": time.time()}), encoding="utf-8")
        tmp.replace(self.request_path)
        log.info("Rollback to %s requested", version)
