"""Writes sailfish/qml/js/alerts.js: the notification texts of the Sailfish app, copied from the
web UI's translations (web/i18n.js and web/lang/). Run it after changing any of KEYS there:

    python3 tools/sailfish_strings.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "sailfish" / "qml" / "js" / "alerts.js"
KEYS = ("hop_now", "action_needed", "ev_boil_started", "session_done_title", "session_done_text",
        "fault_title", "ev_fault")


def render() -> str:
    sources = {"nb": "", "en": ""}
    main = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    for code in sources:
        sources[code] = main[main.index(f"\n  {code}: {{"):]
    for path in sorted((ROOT / "web" / "lang").glob("*.js")):
        sources[path.stem] = path.read_text(encoding="utf-8")

    out = [".pragma library", "", "// Made by tools/sailfish_strings.py from web/i18n.js and web/lang/. Don't edit.",
           "var STRINGS = {"]
    for code, text in sorted(sources.items()):
        out.append(f"    {code}: {{")
        for key in KEYS:
            value = re.search(rf'\b{key}: ("(?:[^"\\]|\\.)*")', text)
            if not value:
                raise SystemExit(f"{key} is missing in {code}")
            out.append(f"        {key}: {json.dumps(json.loads(value[1]), ensure_ascii=False)},")
        out[-1] = out[-1][:-1]
        out.append("    },")
    out[-1] = "    }"
    return "\n".join([*out, "}", ""])


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8")
