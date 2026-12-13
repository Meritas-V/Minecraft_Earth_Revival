# Writes responses/genoasvc/GET_api_v1.1_recipes.json (RecipeBook: crafting + smelting).
# 13 Dec: built from the vanilla recipe files of the APK (recipes_src.json, made by gen_recipes_src.py). Only recipes whose items all exist in our catalog (itemdefs.py)
# are written. A recipe ingredient without an aux value accepts every variant of that item (any planks, any wool, ...).
# MCE_FULL=0 -> the old hand-written list (gen_recipes_old.py).
import json, uuid, os, runpy
from pathlib import Path
HERE = Path(__file__).resolve().parent
import itemdefs
if not itemdefs.FULL:
    runpy.run_path(str(HERE / "gen_recipes_old.py")); raise SystemExit

NS = uuid.UUID("6d1c0a52-1b7e-4c63-9a41-7f3d0c2e5b10")   # same namespace as gen_inventory.py
def iid(k):
    if k in ("crafting_table", "furnace"): return str(uuid.uuid5(NS, "utility:" + k + "_1"))
    return str(uuid.uuid5(NS, k))

ITEMS = itemdefs.ITEMS
CANON = {}
for k, v in ITEMS.items(): CANON.setdefault(v["name"].lower(), v["name"])
ALIAS = {"sealantern": ("sea_lantern", None), "appleenchanted": ("golden_apple", 1), "emptymap": ("emptyMap", None)}
BY_NAME = {}
for k, v in ITEMS.items(): BY_NAME.setdefault(v["name"], []).append(k)

def resolve(name, aux):
    """-> list of item keys this ingredient/result may be (empty if we do not have it)"""
    low = name.lower()
    if low in ALIAS:
        n, a = ALIAS[low]; aux = a if a is not None else aux; name = n
    else: name = CANON.get(low, name)
    if aux is None: return list(BY_NAME.get(name, []))
    k = itemdefs.key(name, aux)
    return [k] if k in ITEMS else []

def one(name, aux):
    r = resolve(name, aux if aux is not None else 0)
    return r[0] if r else None

CAT = lambda k: ITEMS[k]["cat"]

def crafting(r):
    res = one(r["result"][0], r["result"][1])
    if not res: return None
    ing = []
    for n, a, q in r["ingredients"]:
        alts = resolve(n, a)
        if not alts: return None
        ing.append({"quantity": q, "retain": False, "items": [iid(k) for k in alts]})
    return {"id": str(uuid.uuid5(NS, "recipe:" + r["id"])), "category": CAT(res), "ingredients": ing, "duration": "00:00:00",
            "output": {"itemId": iid(res), "quantity": r["result"][2]}, "deprecated": False, "returnItems": []}

def smelting(r):
    src = resolve(*r["input"]); dst = one(*r["output"])
    if not src or not dst: return None
    return [{"id": str(uuid.uuid5(NS, "recipe:smelt:" + r["id"] + ":" + s)), "inputItemId": iid(s), "heatRequired": 0,
             "output": {"itemId": iid(dst), "quantity": 1}, "deprecated": False, "returnItems": []} for s in src]

CRAFTING, SMELTING, skipped = [], [], 0
seen = set()
import recipes_extra
RECS = itemdefs.load_recipes()
_made = {one(r["result"][0], r["result"][1]) for r in RECS if r["kind"] != "furnace" and "crafting_table" in r["tags"]}
_extra = [r for r in recipes_extra.load_extra() if one(r["result"][0], r["result"][1]) not in _made]       # the APK only ships part of the vanilla recipes: fill in the classic ones
RECS = RECS + _extra
for r in RECS:
    if r["kind"] == "furnace":
        if "furnace" not in r["tags"]: continue
        s = smelting(r)
        if s:
            for e in s:
                if e["id"] not in seen: seen.add(e["id"]); SMELTING.append(e)
        else: skipped += 1
    elif "crafting_table" in r["tags"]:
        c = crafting(r)
        if c: CRAFTING.append(c)
        else: skipped += 1
env = {"result": {"crafting": CRAFTING, "smelting": SMELTING}, "expiration": None, "continuationToken": None, "updates": {}}
out = HERE / "responses" / "genoasvc" / "GET_api_v1.1_recipes.json"
out.write_text(json.dumps(env, indent=1), encoding="utf-8")
print("wrote", out, len(CRAFTING), "crafting recipes (", len(_extra), "of them from recipes_extra.py ),", len(SMELTING), "smelting recipes,", skipped, "skipped (items we do not have)")
