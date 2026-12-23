"""The Android app's release, Obtainium setup and store listing fit together."""

import json
import re
import urllib.parse
from pathlib import Path

import pytest

from burpi import DONATE_URL

ROOT = Path(__file__).resolve().parent.parent
LISTINGS = sorted((ROOT / "fastlane" / "metadata" / "android").iterdir())


def obtainium_apps():
    doc = (ROOT / "docs" / "android.md").read_text(encoding="utf-8")
    links = re.findall(r"\(https://apps\.obtainium\.imranr\.dev/redirect\?r=obtainium://app/([^)]+)\)", doc)
    return [json.loads(urllib.parse.unquote(link)) for link in links]


def test_obtainium_links_point_to_this_app():
    gradle = (ROOT / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    app_id = re.search(r'applicationId = "([^"]+)"', gradle).group(1)
    apps = obtainium_apps()
    assert [json.loads(a["additionalSettings"])["includePrereleases"] for a in apps] == [True, False]
    assert all(a["id"] == app_id for a in apps)


def test_obtainium_takes_signed_apks_only():
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    names = re.findall(r'APK="(BurPi-\$TAG[^"]*\.apk)"', release)
    assert names == ["BurPi-$TAG.apk", "BurPi-$TAG-testkey.apk"]
    for app in obtainium_apps():
        pattern = re.compile(json.loads(app["additionalSettings"])["apkFilterRegEx"])
        for tag in ("v0.4.0", "v0.4.0-beta.9", "v1.0.0-rc.1"):
            assert pattern.search(names[0].replace("$TAG", tag))
            assert not pattern.search(names[1].replace("$TAG", tag))


@pytest.mark.parametrize("listing", LISTINGS, ids=lambda p: p.name)
def test_store_listing_fits_google_play(listing):
    for name, limit in (("title", 30), ("short_description", 80), ("full_description", 4000)):
        text = (listing / f"{name}.txt").read_text(encoding="utf-8").strip()
        assert 0 < len(text) <= limit, name
        assert DONATE_URL not in text  # Google Play: no links to payments outside Play
    assert len(list((listing / "images" / "phoneScreenshots").glob("*.png"))) >= 2
    assert (listing / "images" / "icon.png").exists()
    assert (listing / "images" / "featureGraphic.png").exists()
