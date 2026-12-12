"""The UI translations stay complete and in step with the server's language list."""

import re
from pathlib import Path

import pytest

from burpi.app import LANGUAGES

WEB = Path(__file__).resolve().parent.parent / "web"
ENTRY = re.compile(r'(\w+): "((?:[^"\\]|\\.)*)"')
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _block(text: str, start: str) -> dict[str, str]:
    i = text.index(start) + len(start)
    depth, j = 1, i
    while depth:  # placeholders like {t} are balanced, so plain counting works
        depth += {"{": 1, "}": -1}.get(text[j], 0)
        j += 1
    return dict(ENTRY.findall(text[i:j - 1]))


def _strings(code: str) -> dict[str, str]:
    if code in ("nb", "en"):
        return _block((WEB / "i18n.js").read_text(encoding="utf-8"), f"\n  {code}: {{")
    return dict(ENTRY.findall((WEB / "lang" / f"{code}.js").read_text(encoding="utf-8")))


def test_language_lists_match():
    js = (WEB / "i18n.js").read_text(encoding="utf-8")
    codes = re.findall(r'\{ code: "(\w+)"', js)
    assert sorted(codes) == sorted(LANGUAGES)


@pytest.mark.parametrize("code", [c for c in LANGUAGES if c != "en"])
def test_translation_is_complete(code):
    en, other = _strings("en"), _strings(code)
    assert sorted(set(en) - set(other)) == [], "missing"
    assert sorted(set(other) - set(en)) == [], "unknown keys"
    for key, text in en.items():
        assert set(PLACEHOLDER.findall(other[key])) == set(PLACEHOLDER.findall(text)), key
