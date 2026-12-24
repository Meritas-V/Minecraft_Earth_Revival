#!/usr/bin/env python3
"""Generates the canned inventory replies from a small starter list (no restart of the server needed; just rerun this and relaunch the game).
   Writes:  responses/genoasvc/GET_api_v1.1_inventory_catalogv3.json   (item catalog)
            responses/genoasvc/GET_api_v1.1_inventory_survival.json   (what the player owns + hotbar)
   Names are the Bedrock ids used by the genoa pack (blocks.json / items_client.json).
   Shapes are a FIRST DRAFT decoded from libgenoa (see notes/RE_NOTES.txt 6 Dec); 'Key not found' lines in the game log tell us what is missing."""
import json, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "responses" / "genoasvc"
NS = uuid.UUID("6d1c0a52-1b7e-4c63-9a41-7f3d0c2e5b10")   # fixed namespace -> item ids stay the same between runs

# (name, type, category)   type: Block | Item
STARTER = [
    ("dirt", "Block", "Construction"), ("stone", "Block", "Construction"), ("cobblestone", "Block", "Construction"),
    ("planks", "Block", "Construction"), ("sand", "Block", "Construction"), ("gravel", "Block", "Construction"),
    ("glass", "Block", "Construction"), ("log", "Block", "Construction"), ("grass", "Block", "Construction"),
    ("apple", "Item", "Nature"), ("bread", "Item", "Equipment"), ("coal", "Item", "Items"),
    ("iron_ingot", "Item", "Items"), ("diamond", "Item", "Items"),
    ("crafting_table", "Block", "Construction"), ("furnace", "Block", "Construction"),
    ("stick", "Item", "Items"),
    ("wooden_pickaxe", "Item", "Equipment"), ("stone_pickaxe", "Item", "Equipment"), ("iron_pickaxe", "Item", "Equipment"), ("diamond_pickaxe", "Item", "Equipment"),
    ("wooden_axe", "Item", "Equipment"), ("stone_axe", "Item", "Equipment"), ("iron_axe", "Item", "Equipment"), ("diamond_axe", "Item", "Equipment"),
]
import blockdefs, itemdefs
FULL = itemdefs.FULL
if FULL: STARTER = [(k, v["type"], v["cat"]) for k, v in itemdefs.ITEMS.items()]      # 13 Dec: the whole 1.14-era item list, see itemdefs.py
else: STARTER += [(n, "Block", "Construction") for n in blockdefs.EXTRA_BLOCK_NAMES] + [(n, "Item", "Items") for n in blockdefs.EXTRA_ITEM_NAMES]
# tools (11 Dec): name -> (tier used as efficiencyType, blockDamage, mobDamage). Bedrock ids; they stack in our simple save (real game: non-stackable with health).
TOOLS = {"wooden_pickaxe": ("pickaxe_wood", 1, 2), "stone_pickaxe": ("pickaxe_stone", 1, 3), "iron_pickaxe": ("pickaxe_iron", 1, 4), "diamond_pickaxe": ("pickaxe_diamond", 1, 5),
         "wooden_axe": ("axe_wood", 1, 3), "stone_axe": ("axe_stone", 1, 4), "iron_axe": ("axe_iron", 1, 5), "diamond_axe": ("axe_diamond", 1, 6)}
# 11 Dec (2): break speed = item blockDamage * efficiencyCategories[<block blockMetadata.efficiencyCategory>].efficiencyMap[<held item itemMetadata.efficiencyType>]
# and the crack time comes from the block's blockMetadata.health (hardness, our unit). Tier multipliers live here, so tools differ by tier and by block kind.
BLOCK_KIND = {b[1]: b[2] for b in blockdefs.BLOCKS}
BLOCK_HARDNESS = {b[1]: blockdefs.hits_by_hand(b[1]) for b in blockdefs.BLOCKS}
if FULL:
    TOOLS = dict(itemdefs.TOOLS)
    _KIND = {"S": "stone", "W": "wood", "D": "dirt", "A": "sand", "G": "glass", "P": "dirt"}
    for _b in itemdefs.BLOCK.values():
        BLOCK_KIND[_b["name"]] = _KIND[_b["kind"]]
        BLOCK_HARDNESS[_b["name"]] = max(2, min(60, round(max(_b["hard"], 0.1) * (5.0 if _b["kind"] == "S" else 1.5) / 0.3 / 2)))
HEALTH_SCALE = float(__import__("os").environ.get("MCE_HEALTH_SCALE", "1"))
TIER_MULT = {"wood": 2.0, "stone": 4.0, "iron": 6.0, "gold": 2.0, "diamond": 8.0}
HAND_KEYS = ["none", "instant", "other", "hand"]
def eff_for(kind, tier):
    """multiplier of tool-tier `tier` (hand keys / pickaxe_x / axe_x) on block kind `kind`"""
    right = {"stone": "pickaxe", "wood": "axe", "dirt": "shovel", "sand": "shovel"}.get(kind)
    if tier in HAND_KEYS: return 1.0          # hand and wrong tool = 1 (the slowness is in the block health, see BLOCK_HARDNESS)
    tool, mat = tier.split("_", 1)
    if tool == right: return TIER_MULT[mat]
    return 1.0
STACK = 64
# 11 Dec: the client decides what a TAP does from the held item's catalog useType (strings seen in libgenoa: InteractAndBuild, BuildAttack, InteractDestroy
# plus Build / Destroy / Attack / Interact / Consume / None). With "None" a held block never produces a tap. MCE_USETYPES=0 -> everything "None" (old behaviour).
BLOCK_ITEMMETA = __import__("os").environ.get("MCE_BLOCK_ITEMMETA", "1") != "0"   # 0 = blocks keep itemMetadata null
USE_TYPES_ON = _os_env = __import__("os").environ.get("MCE_USETYPES", "1") != "0"
USE_BY_NAME_OLD = dict({n: "Destroy" for n in ("wooden_pickaxe", "stone_pickaxe", "iron_pickaxe", "diamond_pickaxe", "wooden_axe", "stone_axe", "iron_axe", "diamond_axe")}, **{"apple": "Consume", "bread": "Consume", "crafting_table": "InteractAndBuild", "furnace": "InteractAndBuild"})
USE_BY_NAME = dict(USE_BY_NAME_OLD)
if FULL:
    USE_BY_NAME.update({n: "Destroy" for n in itemdefs.TOOLS}); USE_BY_NAME.update({n: "Destroy" for n in itemdefs.TOOLS if n.endswith("_sword")}); USE_BY_NAME["shears"] = "Destroy"; USE_BY_NAME["spawn_egg"] = "InteractAndBuild"; import interact as _ia; USE_BY_NAME.update({n: "InteractAndBuild" for n in [*_ia.DOOR_ITEM, "redstone"]})
    USE_BY_NAME.update({n: "Consume" for n in itemdefs.FOOD if n != "cake"})
BLOCK_USE = __import__("os").environ.get("MCE_BLOCK_USE", "InteractAndBuild")   # ItemUseType enum decoded 11 Dec: Use=1 Destroy=2 Interact=3 Build=4 InteractAndBuild=5 BuildAttack=6 Consume=7 None=8 InteractDestroy=9
def use_type(name, typ, default):
    if not USE_TYPES_ON: return default
    return USE_BY_NAME.get(name) or (BLOCK_USE if typ == "Block" else default)
# Break speed (10 Dec, decompile of damageBlock/getDamageAndEfficiencyForItem): speed = item blockDamage * multiplier * efficiency; with blockDamage null/0 the client
# sends GenoaBlockHitNoDamage and shows no cracks. Efficiency lookup = efficiencyCategories[<category>][<tier>] (number); default tier string is "instant".
import os as _os
BLOCK_DAMAGE = (int(_os.environ.get("MCE_BLOCK_DAMAGE", "1")) or None)   # 0 -> null (old behaviour)
EFF_TIERS = ["none", "instant", "other", "hand", "wood", "stone", "iron", "gold", "diamond", "pickaxe", "axe", "shovel", "shears", "sword"]
def efficiency_categories():
    import os
    if os.environ.get("MCE_EFF_TABLE", "1") != "1": return {}   # MCE_EFF_TABLE=0 -> empty table (known good, all blocks equal)
    # shape decoded 10 Dec: efficiencyCategories = { <block efficiencyCategory>: { "efficiencyMap": { <tool efficiencyType>: number } } }
    tiers = HAND_KEYS + [f"{t}_{m}" for t in ("pickaxe", "axe", "shovel", "hoe", "sword") for m in TIER_MULT]
    kinds = sorted(set(BLOCK_KIND.values()) | {"none"})
    return {k: {"efficiencyMap": {t: eff_for(k, t) for t in tiers}} for k in kinds}
HOTBAR_NAMES = ["dirt", "stone", "planks"]
XP_KEYS = ["unknown", "tappable", "buildplate", "encounter", "level", "challenge", "crafting", "smelting", "boost", "scroll", "journal", "ftue", "oobe"]


def item_id(name):
    if name in ("crafting_table", "furnace"):   # == first utility block id used by game_state.py
        return str(uuid.uuid5(NS, "utility:" + name + "_1"))
    return itemdefs.PACK_ID.get(name) or str(uuid.uuid5(NS, name))


def envelope(result):
    return {"result": result, "expiration": None, "continuationToken": None, "updates": {}}


CLIENT_NAME = {"concrete_powder": "concretePowder", "sea_lantern": "seaLantern"}     # 13 Dec: names the client's own lang/blocks.json use (ids stay keyed by our key)
# Food heals through boostMetadata: the client (ProcessConsumeItemEvents 02e13298) wants attribute Healing (7), type InventoryItem (5) and sums the effects
# with type Health (4) and target Player (1). Field names from the parsers 01bf6b98 / 01bf909c, words from the enum tables 01c0f1f0, 01c109e8, 01c00ff8, 01c03dc0.
FOOD_BOOST = __import__("os").environ.get("MCE_FOOD_BOOST", "1") != "0"
def food_boost(name):
    if not (FULL and FOOD_BOOST and name in itemdefs.FOOD and name != "cake"): return None
    return {"name": name, "attribute": "Healing", "type": "InventoryItem", "canBeDeactivated": False, "canBeRemoved": False, "activeDuration": None, "additive": False,
            "level": None, "effects": [{"type": "Health", "duration": None, "value": float(itemdefs.FOOD_HEAL.get(name, 1)), "unit": "Increment", "targets": "Player",
                                        "items": [], "itemScenarios": [], "activation": "Instant", "modifiesType": None}], "scenario": None, "cooldown": None}
def catalog_entry(key, typ, cat, v):
    """v = variant knobs: use ('None'|'none'), audio (None|dict), block_meta/item_meta on|off.  key = 'name' or 'name:aux' (see itemdefs.key)"""
    name, aux = itemdefs.split(key)
    block_meta = {"health": float(max(1, round(BLOCK_HARDNESS.get(name, 3) * HEALTH_SCALE))), "efficiencyCategory": BLOCK_KIND.get(name, v["eff"])} if (typ == "Block" and v["meta"]) else None
    item_meta = None
    if typ in ("Item", "AdventureScroll") and v["meta"]:
        tier, bdmg, mdmg = TOOLS.get(name, (None, 0.0, 0.0))
        item_meta = {"useType": use_type(name, typ, v["use"]), "alternativeUseType": "None" if USE_TYPES_ON else v["use"], "mobDamage": float(mdmg),
                     "blockDamage": float(bdmg), "weakDamage": 0.0, "nutrition": 0.0, "heal": 0.0, "efficiencyType": tier or v["eff"], "maxHealth": 0.0}
    if typ == "Block" and v["meta"] and BLOCK_ITEMMETA:      # 13 Dec: the client's getCurrentUseType reads itemMetadata.useType; blocks had itemMetadata null -> 0xb (invalid) -> no taps
        item_meta = {"useType": use_type(name, typ, v["use"]), "alternativeUseType": "None", "mobDamage": 0.0, "blockDamage": 0.0, "weakDamage": 0.0,
                     "nutrition": 0.0, "heal": 0.0, "efficiencyType": v["eff"], "maxHealth": 0.0}
    return {
        "id": item_id(key),
        "item": {"name": CLIENT_NAME.get(name, name), "aux": aux, "type": typ, "useType": use_type(name, typ, v["use"]), "tapSpeed": None, "heal": None, "nutrition": None,
                 "mobDamage": None, "blockDamage": (TOOLS[name][1] if name in TOOLS else BLOCK_DAMAGE), "health": None, "blockMetadata": block_meta, "itemMetadata": item_meta,
                 "boostMetadata": food_boost(name), "journalMetadata": None, "audioMetadata": v["audio"], "clientProperties": {}},
        "rarity": name[18:].capitalize() if typ == "AdventureScroll" else "Common", "category": cat, "burnRate": ({"burnTime": itemdefs.FUEL[name][0], "heatPerSecond": itemdefs.FUEL[name][1]} if FULL and name in itemdefs.FUEL and (name != "coal" or aux in (0, 1)) else (None if FULL else {"coal": {"burnTime": 80, "heatPerSecond": 10}, "log": {"burnTime": 15, "heatPerSecond": 5}, "planks": {"burnTime": 15, "heatPerSecond": 5}}.get(name))), "fuelReturnItems": [], "consumeReturnItems": [],
        "deprecated": False, "stacks": True, "fragmentsRequired": 0,
        "experience": 0, "experiencePoints": {k: 0 for k in XP_KEYS},
    }


# Variants tried in rotation (one per catalog request; the game crashes/fails on a bad one, then you relaunch -> next).
#  Known: "experience" must be a number (map/{} gave 'not a number'; 0 parses). Crash (std::bad_alloc) came after parsing with all metadata null.
VARIANTS = {   # 6 Dec 14:15: variant A ACCEPTED by the game (inventory screen shows the items). B/C/D untested/obsolete.
    "A": {"meta": True, "use": "None", "eff": "none", "audio": None},
}

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    vdir = OUT / "variants"
    vdir.mkdir(exist_ok=True)
    for tag, v in VARIANTS.items():
        cat = envelope({"efficiencyCategories": efficiency_categories(), "items": [catalog_entry(n, t, c, v) for n, t, c in STARTER]})
        (vdir / f"catalogv3_{tag}.json").write_text(json.dumps(cat, indent=1))
        if tag == "A":
            txt = json.dumps(cat, indent=1)
            (OUT / "GET_api_v1.1_inventory_catalogv3.json").write_text(txt)
            # the server still rotates through variants/catalogv3_*.json: make every file the good one (old B/C/D files can't be deleted from here)
            for tg in "ABCD":
                (vdir / f"catalogv3_{tg}.json").write_text(txt)
    stack = [{"id": item_id(n), "owned": STACK, "fragments": 0, "unlocked": {"on": "2020-01-01T00:00:00Z"}, "seen": {"on": "2020-01-01T00:00:00Z"}}
             for n, _, _ in STARTER]
    hotbar = [{"id": item_id(n), "count": STACK, "instanceId": None} for n in HOTBAR_NAMES]
    inv = envelope({"hotbar": hotbar, "stackableItems": stack, "nonStackableItems": []})
    (OUT / "GET_api_v1.1_inventory_survival.json").write_text(json.dumps(inv, indent=1))
    print(f"wrote catalog ({len(STARTER)} items) and survival inventory ({len(hotbar)} hotbar slots)")


if __name__ == "__main__":
    main()
