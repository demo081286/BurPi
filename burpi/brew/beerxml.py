"""Import BeerXML (exported by Brewfather, BeerSmith, Brewer's Friend, Grainfather, ...).

Turns the mash schedule, boil time and hops into a BurPi step program for a
single-vessel (BIAB / malt pipe) brewery.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

TEXT = {
    "nb": {
        "heat_mashin": "Oppvarming til innmesking",
        "mashin": "Innmesking",
        "mashin_msg": "Sett i maltrøret og rør inn malten. Trykk Ferdig når alt er på plass.",
        "lift": "Løft maltrøret",
        "lift_msg": "Løft maltrøret og la det renne av. Skyll om ønskelig. Trykk Ferdig for å starte koken.",
        "boil": "Kok",
        "cool": "Kjøling",
        "flameout": "Flameout",
    },
    "en": {
        "heat_mashin": "Heat to mash-in",
        "mashin": "Mash in",
        "mashin_msg": "Insert the grain basket and stir in the grain. Press Done when everything is in place.",
        "lift": "Lift the grain basket",
        "lift_msg": "Lift the grain basket and let it drain. Sparge if you like. Press Done to start the boil.",
        "boil": "Boil",
        "cool": "Cooling",
        "flameout": "Flameout",
    },
}


def _f(el, tag: str, default=None):
    node = el.find(tag)
    if node is None or node.text is None or not node.text.strip():
        return default
    try:
        return float(node.text.strip())
    except ValueError:
        return default


def _s(el, tag: str, default: str = "") -> str:
    node = el.find(tag)
    return node.text.strip() if node is not None and node.text else default


def _amount(kg: float | None) -> str:
    if kg is None:
        return ""
    g = kg * 1000
    return f"{g:.0f} g" if g >= 10 else f"{g:.1f} g"


def parse_beerxml(xml_text: str, lang: str = "en", boil_power: float = 85, cool_to: float = 20) -> list[dict]:
    txt = TEXT.get(lang, TEXT["en"])
    try:
        root = ET.fromstring(xml_text.strip().encode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError(f"Not valid BeerXML: {exc}") from None
    recipes_el = [root] if root.tag.upper() == "RECIPE" else root.findall(".//RECIPE")
    if not recipes_el:
        raise ValueError("No <RECIPE> found in the file")

    recipes = []
    for r in recipes_el:
        name = _s(r, "NAME", "Imported recipe")
        style = _s(r.find("STYLE"), "NAME") if r.find("STYLE") is not None else ""
        mash_steps = r.findall("./MASH/MASH_STEPS/MASH_STEP")
        steps: list[dict] = []
        rests = []
        for ms in mash_steps:
            temp = _f(ms, "STEP_TEMP")
            if temp is None:
                continue
            rests.append({"type": "rest", "name": _s(ms, "NAME", f"{temp:g} °C"),
                          "target": round(temp, 1), "minutes": _f(ms, "STEP_TIME", 0) or 0,
                          "pumps": True})
        if rests:
            mash_in = rests[0]["target"]
            steps.append({"type": "heat", "name": txt["heat_mashin"], "target": mash_in, "pumps": True})
            steps.append({"type": "action", "name": txt["mashin"], "message": txt["mashin_msg"],
                          "target": mash_in, "pumps": False})
            steps.extend(rests)
            steps.append({"type": "action", "name": txt["lift"], "message": txt["lift_msg"],
                          "target": rests[-1]["target"], "pumps": False})

        boil_min = _f(r, "BOIL_TIME", 60) or 60
        hops = []
        for h in r.findall("./HOPS/HOP"):
            use = _s(h, "USE", "Boil").lower()
            if use in ("dry hop", "mash"):
                continue
            t = _f(h, "TIME", 0) or 0
            if use == "first wort":
                t = boil_min
            elif use == "aroma":
                t = min(t, boil_min)
            hops.append({"name": _s(h, "NAME", "Hop") + (f" ({txt['flameout']})" if t == 0 else ""),
                         "amount": _amount(_f(h, "AMOUNT")), "minutes": min(t, boil_min)})
        steps.append({"type": "boil", "name": txt["boil"], "minutes": boil_min,
                      "power": boil_power, "pumps": False, "hops": hops})
        steps.append({"type": "cool", "name": txt["cool"], "target": cool_to, "pumps": False})

        batch = _f(r, "BATCH_SIZE")
        recipes.append({"name": name, "style": style,
                        "batch_l": round(batch, 1) if batch else None,
                        "notes": _s(r, "NOTES"), "steps": steps})
    return recipes
