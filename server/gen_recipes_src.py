#!/usr/bin/env python3
"""Reads the vanilla recipe files shipped in the APK (assets/definitions/recipe/*.json, ~608 files) and writes a compact snapshot recipes_src.json next to this script.
Run once (or again if the APK folder moves); gen_recipes.py reads the snapshot, so the APK folder is not needed afterwards."""
import json, glob, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = Path(os.environ.get("MCE_RECIPE_DIR", HERE.parent.parent / "Minecraft+Earth_0.33.0_APKPure" / "assets" / "definitions" / "recipe"))

def strip(n): return n.split(":", 1)[1] if n.startswith("minecraft:") else n

def spec(d):
    if isinstance(d, list): d = d[0]          # a few recipes (cake, tables) list several results: the first is the real one
    """{"item": "minecraft:planks", "data": 4, "count": 2} -> [name, aux or None (any), count]"""
    aux = d.get("data"); aux = None if aux is None or aux < 0 else int(aux)
    return [strip(d["item"]), aux, int(d.get("count", 1))]

def parse_io(s):
    """furnace strings: 'minecraft:dye:2' -> ['dye', 2]; 'minecraft:cactus' -> ['cactus', None]"""
    s = strip(s); n, _, a = s.rpartition(":") if s.rpartition(":")[2].isdigit() else (s, "", "")
    return [n, int(a) if a != "" else None]

out = []
for f in sorted(SRC.glob("*.json")):
    d = json.loads(f.read_text(encoding="utf-8")); t = d.get("type"); r = {"id": f.stem, "tags": d.get("tags", [])}
    if t == "crafting_shaped":
        cnt = {}
        for row in d["pattern"]:
            for ch in row:
                if ch != " ": cnt[ch] = cnt.get(ch, 0) + 1
        ing = {}
        for ch, c in cnt.items():
            k = d["key"][ch]; n, aux, _ = spec(k)
            ing[(n, aux)] = ing.get((n, aux), 0) + c
        r.update({"kind": "shaped", "ingredients": [[n, a, c] for (n, a), c in ing.items()], "result": spec(d["result"]), "w": max(len(x) for x in d["pattern"]), "h": len(d["pattern"])})
    elif t == "crafting_shapeless":
        ing = {}
        for k in d["ingredients"]:
            n, aux, c = spec(k); ing[(n, aux)] = ing.get((n, aux), 0) + c
        r.update({"kind": "shapeless", "ingredients": [[n, a, c] for (n, a), c in ing.items()], "result": spec(d["result"])})
    elif t == "furnace_recipe":
        r.update({"kind": "furnace", "input": parse_io(d["input"]), "output": parse_io(d["output"])})
    else: continue
    out.append(r)
(HERE / "recipes_src.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
print("wrote recipes_src.json:", len(out), "recipes from", SRC)
