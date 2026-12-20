"""The donation link points to one address everywhere it shows up."""

import re
from pathlib import Path

from burpi import DONATE_URL

ROOT = Path(__file__).resolve().parent.parent


def test_qr_code_encodes_donate_url():
    svg = (ROOT / "web" / "donate-qr.svg").read_text(encoding="utf-8")
    assert re.search(r"<!-- (\S+) -->", svg).group(1) == DONATE_URL


def test_funding_file_matches_donate_url():
    funding = (ROOT / ".github" / "FUNDING.yml").read_text(encoding="utf-8")
    name = re.search(r"^ko_fi:\s*(\S+)", funding, re.M).group(1)
    assert DONATE_URL == f"https://ko-fi.com/{name}"


def test_readme_links_donate_url():
    assert DONATE_URL in (ROOT / "README.md").read_text(encoding="utf-8")
