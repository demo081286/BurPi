"""Turn a Brewfather recipe (from the API, or the recipe inside a batch) into a BurPi recipe.

The step program is the same shape the BeerXML importer makes for a single-vessel brewery:

    heat to mash-in -> mash in (action) -> mash rests -> lift the grain (action)
    -> boil with timed additions -> [whirlpool / hop stand] -> cool

Everything else Brewfather knows about the beer (grain bill, hops, yeast, water, targets,
fermentation plan) is kept in ``info`` so the UI can show it and nothing is lost.
"""

from __future__ import annotations

from collections import OrderedDict

TEXT = {
    "nb": {
        "heat_mashin": "Oppvarming til innmesking",
        "mashin": "Innmesking",
        "mashin_msg": "Sett i maltrøret og rør inn malten.",
        "grain": "Malt",
        "water": "Meskevann",
        "add_mash": "Tilsett i mesken",
        "decoction": "Dekoksjon",
        "decoction_msg": "Ta ut en del av mesken og kok den, og ha den tilbake. Trykk Ferdig når den er tilbake.",
        "lift": "Løft maltrøret",
        "lift_msg": "Løft maltrøret og la det renne av.",
        "sparge": "Skyll med {l} L vann.",
        "add_sparge": "Tilsett i skyllevannet",
        "start_boil": "Trykk Ferdig for å starte koken.",
        "boil": "Kok",
        "flameout": "Flameout",
        "fwh": "Forvørter",
        "whirlpool_cool": "Kjøl til whirlpool",
        "whirlpool": "Whirlpool {t} °C",
        "whirlpool_add": "Whirlpool-tilsetning",
        "whirlpool_msg": "Tilsett: {items}. Trykk Ferdig for å starte hop stand-tiden.",
        "cool": "Kjøling",
        "pitch": "Gjær",
    },
    "en": {
        "heat_mashin": "Heat to mash-in",
        "mashin": "Mash in",
        "mashin_msg": "Insert the grain basket and stir in the grain.",
        "grain": "Grain",
        "water": "Mash water",
        "add_mash": "Add to the mash",
        "decoction": "Decoction",
        "decoction_msg": "Pull part of the mash, boil it and return it. Press Done when it is back in.",
        "lift": "Lift the grain basket",
        "lift_msg": "Lift the grain basket and let it drain.",
        "sparge": "Sparge with {l} L of water.",
        "add_sparge": "Add to the sparge water",
        "start_boil": "Press Done to start the boil.",
        "boil": "Boil",
        "flameout": "Flameout",
        "fwh": "First wort",
        "whirlpool_cool": "Cool to whirlpool",
        "whirlpool": "Whirlpool {t} °C",
        "whirlpool_add": "Whirlpool addition",
        "whirlpool_msg": "Add: {items}. Press Done to start the hop stand.",
        "cool": "Cooling",
        "pitch": "Yeast",
    },
}


def _f(value, default=None):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if v == v else default  # NaN -> default


def _r(value, nd=1):
    v = _f(value)
    return None if v is None else round(v, nd)


def _s(value) -> str:
    return str(value).strip() if value is not None else ""


def _fmt(v: float) -> str:
    return f"{v:.0f}" if abs(v - round(v)) < 0.05 or v >= 100 else f"{v:.1f}".rstrip("0").rstrip(".")


def grams(g) -> str:
    g = _f(g)
    if g is None:
        return ""
    return f"{_fmt(g / 1000)} kg" if g >= 1000 else f"{_fmt(g)} g"


def kilos(kg) -> str:
    kg = _f(kg)
    if kg is None:
        return ""
    return f"{kg:.2f}".rstrip("0").rstrip(".") + " kg" if kg >= 1 else grams(kg * 1000)


def misc_amount(m: dict) -> str:
    a = _f(m.get("amount"))
    if a is None:
        return ""
    unit = _s(m.get("unit")) or "g"
    if unit == "g":
        return grams(a)
    return f"{_fmt(a)} {unit}"


def _use(item: dict) -> str:
    return _s(item.get("use")).lower().replace("_", " ")


def _sum_list(items: list[str]) -> str:
    return ", ".join(i for i in items if i)


def recipe_info(r: dict) -> dict:
    """Everything worth showing about the beer, in plain metric values."""
    data = r.get("data") or {}
    style = r.get("style") or {}
    info = {
        "author": _s(r.get("author")),
        "type": _s(r.get("type")),
        "og": _r(r.get("og"), 3), "fg": _r(r.get("fg"), 3),
        "abv": _r(r.get("abv"), 1), "ibu": _r(r.get("ibu"), 0), "color_ebc": _r(r.get("color"), 0),
        "batch_l": _r(r.get("batchSize")), "boil_l": _r(r.get("boilSize")),
        "boil_min": _r(r.get("boilTime"), 0), "efficiency": _r(r.get("efficiency"), 0),
        "carbonation": _r(r.get("carbonation"), 1),
        "style": _s(style.get("name")) if isinstance(style, dict) else _s(style),
        "mash_ph": _r((r.get("mash") or {}).get("ph"), 2),
        "equipment": _s((r.get("equipment") or {}).get("name")),
        "water": {k: v for k, v in {
            "mash_l": _r(data.get("mashWaterAmount")),
            "sparge_l": _r(data.get("spargeWaterAmount")),
            "total_l": _r(data.get("totalWaterAmount")),
            "top_up_l": _r(data.get("topUpWater")),
        }.items() if v},
        "fermentables": [{
            "name": _s(f.get("name")), "amount": kilos(f.get("amount")),
            "kg": _r(f.get("amount"), 3), "type": _s(f.get("type")),
            "color_ebc": _r(f.get("color"), 0), "use": _s(f.get("use")),
            "id": _s(f.get("_id")),
        } for f in r.get("fermentables") or []],
        "hops": [{
            "name": _s(h.get("name")), "amount": grams(h.get("amount")), "g": _r(h.get("amount"), 1),
            "alpha": _r(h.get("alpha"), 1), "use": _s(h.get("use")), "time": _r(h.get("time"), 0),
            "temp": _r(h.get("temp"), 0), "day": _r(h.get("day"), 0), "id": _s(h.get("_id")),
        } for h in r.get("hops") or []],
        "miscs": [{
            "name": _s(m.get("name")), "amount": misc_amount(m), "value": _r(m.get("amount"), 3),
            "unit": _s(m.get("unit")), "use": _s(m.get("use")), "time": _r(m.get("time"), 0),
            "time_is_days": bool(m.get("timeIsDays")), "id": _s(m.get("_id")),
        } for m in r.get("miscs") or []],
        "yeasts": [{
            "name": _s(y.get("name")), "lab": _s(y.get("laboratory")),
            "product": _s(y.get("productId")), "amount": _r(y.get("amount"), 2),
            "unit": _s(y.get("unit")), "attenuation": _r(y.get("attenuation"), 0),
            "id": _s(y.get("_id")),
        } for y in r.get("yeasts") or []],
        "fermentation": [{
            "type": _s(s.get("type")), "temp": _r(s.get("stepTemp")), "days": _r(s.get("stepTime"), 0),
        } for s in (r.get("fermentation") or {}).get("steps") or []],
    }
    return {k: v for k, v in info.items() if v not in (None, "", [], {})}


def convert_recipe(r: dict, lang: str = "en", boil_power: float = 85, cool_to: float = 20,
                   batch: dict | None = None) -> dict:
    """Brewfather recipe -> BurPi recipe dict (validate with ``validate_recipe`` before saving)."""
    if not isinstance(r, dict) or not _s(r.get("name")):
        raise ValueError("Not a Brewfather recipe")
    txt = TEXT.get(lang, TEXT["en"])
    info = recipe_info(r)
    boil_min = _f(r.get("boilTime"), 60) or 60
    hops = r.get("hops") or []
    miscs = r.get("miscs") or []
    water = info.get("water", {})

    steps: list[dict] = []

    # --- mash ---------------------------------------------------------------
    mash_steps = [s for s in (r.get("mash") or {}).get("steps") or [] if _f(s.get("stepTemp")) is not None]
    mash_adds = [f"{_s(h.get('name'))} {grams(h.get('amount'))}".strip() for h in hops if _use(h) == "mash"]
    mash_adds += [f"{_s(m.get('name'))} {misc_amount(m)}".strip() for m in miscs if _use(m) == "mash"]
    mash_adds += [f"{_s(f.get('name'))} {kilos(f.get('amount'))}".strip()
                  for f in r.get("fermentables") or [] if _use(f) not in ("", "mash")
                  and "boil" not in _use(f) and "ferment" not in _use(f) and "bottl" not in _use(f)]
    grain_total = sum(_f(f.get("amount"), 0) or 0 for f in r.get("fermentables") or []
                      if _use(f) in ("", "mash"))
    sparge_adds = [f"{_s(m.get('name'))} {misc_amount(m)}".strip() for m in miscs if _use(m) == "sparge"]

    if mash_steps:
        first = round(_f(mash_steps[0]["stepTemp"]), 1)
        msg = [txt["mashin_msg"]]
        if grain_total:
            msg.append(f"{txt['grain']}: {kilos(grain_total)}.")
        if water.get("mash_l"):
            msg.append(f"{txt['water']}: {_fmt(water['mash_l'])} L.")
        if mash_adds:
            msg.append(f"{txt['add_mash']}: {_sum_list(mash_adds)}.")
        steps.append({"type": "heat", "name": txt["heat_mashin"], "target": first, "pumps": True})
        steps.append({"type": "action", "name": txt["mashin"], "message": " ".join(msg),
                      "target": first, "pumps": False})
        for ms in mash_steps:
            temp = round(_f(ms["stepTemp"]), 1)
            if _s(ms.get("type")).lower() == "decoction":
                steps.append({"type": "action", "name": _s(ms.get("name")) or txt["decoction"],
                              "message": txt["decoction_msg"], "target": temp, "pumps": False})
            steps.append({"type": "rest", "name": _s(ms.get("name")) or f"{_fmt(temp)} °C",
                          "target": temp, "minutes": max(0.0, _f(ms.get("stepTime"), 0) or 0),
                          "pumps": True})
        lift = [txt["lift_msg"]]
        if water.get("sparge_l"):
            lift.append(txt["sparge"].format(l=_fmt(water["sparge_l"])))
        if sparge_adds:
            lift.append(f"{txt['add_sparge']}: {_sum_list(sparge_adds)}.")
        lift.append(txt["start_boil"])
        steps.append({"type": "action", "name": txt["lift"], "message": " ".join(lift),
                      "target": steps[-1]["target"], "pumps": False})

    # --- boil ---------------------------------------------------------------
    additions: list[dict] = []
    whirlpools: "OrderedDict[float, list]" = OrderedDict()
    for h in hops:
        use = _use(h)
        name, amount = _s(h.get("name")) or "Hop", grams(h.get("amount"))
        t = _f(h.get("time"), 0) or 0
        if use in ("dry hop", "mash"):
            continue
        if use == "first wort":
            additions.append({"name": f"{name} ({txt['fwh']})", "amount": amount, "minutes": boil_min})
        elif use in ("aroma", "whirlpool", "hopstand", "hop stand"):
            temp = _f(h.get("temp"))
            if temp is not None and cool_to < temp < 99:
                whirlpools.setdefault(round(temp), []).append((name, amount, t))
            else:
                additions.append({"name": f"{name} ({txt['flameout']})", "amount": amount, "minutes": 0})
        else:
            additions.append({"name": name, "amount": amount, "minutes": min(max(t, 0), boil_min)})
    for m in miscs:
        if _use(m) != "boil" or m.get("timeIsDays"):
            continue
        t = min(max(_f(m.get("time"), 0) or 0, 0), boil_min)
        additions.append({"name": _s(m.get("name")) or "Misc", "amount": misc_amount(m), "minutes": t})
    for f in r.get("fermentables") or []:
        if "boil" in _use(f):
            t = _f(f.get("time"))
            t = boil_min if t is None else min(max(t, 0), boil_min)
            if "late" in _use(f) and _f(f.get("time")) is None:
                t = 15
            additions.append({"name": _s(f.get("name")), "amount": kilos(f.get("amount")), "minutes": t})
    additions.sort(key=lambda a: -a["minutes"])
    steps.append({"type": "boil", "name": txt["boil"], "minutes": boil_min, "power": boil_power,
                  "pumps": False, "hops": additions})

    # --- whirlpool / hop stand ---------------------------------------------
    for temp, items in sorted(whirlpools.items(), key=lambda kv: -kv[0]):
        listing = _sum_list(f"{n} {a}".strip() for n, a, _ in items)
        steps.append({"type": "cool", "name": txt["whirlpool_cool"], "target": float(temp), "pumps": True})
        steps.append({"type": "action", "name": txt["whirlpool_add"],
                      "message": txt["whirlpool_msg"].format(items=listing), "pumps": False})
        steps.append({"type": "rest", "name": txt["whirlpool"].format(t=temp), "target": float(temp),
                      "minutes": max(_f(t, 0) or 0 for _, _, t in items) or 15, "pumps": True})

    first_ferm = (info.get("fermentation") or [{}])[0].get("temp")
    target = cool_to
    if first_ferm is not None and 4 <= first_ferm <= 30:
        target = first_ferm
    steps.append({"type": "cool", "name": txt["cool"], "target": target, "pumps": False})

    notes = _s(r.get("notes"))
    source = {"type": "brewfather", "recipe_id": _s(r.get("_id")),
              "version": r.get("_version") or r.get("_versionNumber")}
    name = _s(r.get("name"))
    if batch:
        source.update({"batch_id": _s(batch.get("_id")), "batch_no": batch.get("batchNo"),
                       "batch_name": _s(batch.get("name")), "batch_status": _s(batch.get("status"))})
        if batch.get("batchNo") is not None:
            name = f"#{batch['batchNo']} {name}"
    return {
        "name": name,
        "style": info.get("style", ""),
        "batch_l": info.get("batch_l"),
        "notes": notes,
        "steps": steps,
        "source": {k: v for k, v in source.items() if v not in (None, "")},
        "info": info,
    }
