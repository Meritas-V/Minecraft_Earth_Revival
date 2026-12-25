"""Master item / block table for the offline Minecraft Earth backend (13 Dec 2026).
Era: Bedrock ~1.14 (what the Genoa 0.33 client knows). One table feeds gen_inventory.py (catalog), gen_recipes.py (recipes), game_state.py (names/ids)
and bedrock_server.py (hardness, tool rules, drops, tool ids).

Item KEY = "name" for aux 0, "name:aux" for variants (wool:14 = red wool).  Catalog name = part before ':', catalog aux = part after.
MCE_FULL=0 -> fall back to the old small table (blockdefs.py) everywhere.
"""
import os, json, random
from pathlib import Path

FULL = os.environ.get("MCE_FULL", "1") != "0"
HERE = Path(__file__).resolve().parent

def key(name, aux=0): return name if not aux else f"{name}:{aux}"
def split(k):
    n, _, a = k.partition(":"); return n, (int(a) if a else 0)

# ----------------------------------------------------------------------------------------------------------------------------------------------
# blocks:  name  legacy-id  hardness  kind  drop  min-pickaxe-tier
#   kind: S stone (pickaxe) | W wood (axe) | D dirt (shovel) | A sand/gravel (shovel, falls) | G hand/glass-like | P plant/instant
#   drop: =  the same item (aux = meta & family mask) | -  nothing | name[:aux][*count] fixed item | @name[*count]  that item with aux = meta & mask
#   tier: 0 any / hand, 2 wood, 4 stone, 6 iron, 8 diamond  (only matters for blocks whose drop needs a pickaxe)
# ids are the Bedrock legacy ids (< 256, the chunk format of this server only holds those).
# ----------------------------------------------------------------------------------------------------------------------------------------------
ROWS = """
stone 1 1.5 S cobblestone 2
grass 2 0.6 D dirt 0
dirt 3 0.5 D = 0
cobblestone 4 2 S = 2
planks 5 2 W = 0
sapling 6 0 P = 0
bedrock 7 -1 S - 0
sand 12 0.5 A = 0
gravel 13 0.6 A = 0
gold_ore 14 3 S = 6
iron_ore 15 3 S = 4
coal_ore 16 3 S coal 2
log 17 2 W = 0
leaves 18 0.2 P - 0
sponge 19 0.6 P = 0
glass 20 0.3 G - 0
lapis_ore 21 3 S dye:4*5 4
lapis_block 22 3 S = 4
dispenser 23 3.5 S = 2
sandstone 24 0.8 S = 2
noteblock 25 0.8 W = 0
golden_rail 27 0.7 S = 0
detector_rail 28 0.7 S = 0
sticky_piston 29 0.5 S = 0
web 30 4 G - 0
tallgrass 31 0 P - 0
deadbush 32 0 P - 0
piston 33 0.5 S = 0
wool 35 0.8 G = 0
yellow_flower 37 0 P = 0
red_flower 38 0 P = 0
brown_mushroom 39 0 P = 0
red_mushroom 40 0 P = 0
gold_block 41 3 S = 2
iron_block 42 5 S = 2
double_stone_slab 43 2 S @stone_slab*2 2
stone_slab 44 2 S = 2
brick_block 45 2 S = 2
tnt 46 0 P = 0
bookshelf 47 1.5 W book*3 0
mossy_cobblestone 48 2 S = 2
obsidian 49 50 S = 8
torch 50 0 P = 0
oak_stairs 53 2 W = 0
chest 54 2.5 W = 0
diamond_ore 56 3 S diamond 6
diamond_block 57 5 S = 2
crafting_table 58 2.5 W = 0
furnace 61 3.5 S = 2
lit_furnace 62 3.5 S furnace 2
ladder 65 0.4 W = 0
rail 66 0.7 S = 0
stone_stairs 67 2 S = 2
lever 69 0.5 P = 0
stone_pressure_plate 70 0.5 S = 2
wooden_pressure_plate 72 0.5 W = 0
redstone_ore 73 3 S redstone*4 6
lit_redstone_ore 74 3 S redstone*4 6
unlit_redstone_torch 75 0 P redstone_torch 0
redstone_torch 76 0 P = 0
stone_button 77 0.5 S = 0
snow_layer 78 0.1 D snowball 0
ice 79 0.5 G - 0
snow 80 0.2 D snowball*4 0
cactus 81 0.4 P = 0
clay 82 0.6 D clay_ball*4 0
fence 85 2 W = 0
pumpkin 86 1 W = 0
netherrack 87 0.4 S = 2
soul_sand 88 0.5 D = 0
glowstone 89 0.3 G glowstone_dust*3 0
lit_pumpkin 91 1 W = 0
trapdoor 96 3 W = 0
stonebrick 98 1.5 S = 2
brown_mushroom_block 99 0.2 W - 0
red_mushroom_block 100 0.2 W - 0
iron_bars 101 5 S = 2
glass_pane 102 0.3 G - 0
melon_block 103 1 W melon*5 0
vine 106 0.2 P - 0
fence_gate 107 2 W = 0
brick_stairs 108 2 S = 2
stone_brick_stairs 109 2 S = 2
mycelium 110 0.6 D dirt 0
waterlily 111 0 P = 0
nether_brick 112 2 S = 2
nether_brick_fence 113 2 S = 2
nether_brick_stairs 114 2 S = 2
enchanting_table 116 5 S = 2
end_portal_frame 120 -1 S - 0
end_stone 121 3 S = 2
redstone_lamp 123 0.3 G = 0
lit_redstone_lamp 124 0.3 G redstone_lamp 0
dropper 125 3.5 S = 2
activator_rail 126 0.7 S = 0
emerald_ore 129 3 S emerald 6
ender_chest 130 22.5 S obsidian*8 2
tripwire_hook 131 0 P = 0
emerald_block 133 5 S = 2
spruce_stairs 134 2 W = 0
birch_stairs 135 2 W = 0
jungle_stairs 136 2 W = 0
beacon 138 3 G = 0
cobblestone_wall 139 2 S = 2
wooden_button 143 0.5 W = 0
anvil 145 5 S = 2
trapped_chest 146 2.5 W = 0
light_weighted_pressure_plate 147 0.5 S = 2
heavy_weighted_pressure_plate 148 0.5 S = 2
daylight_detector 151 0.2 W = 0
redstone_block 152 5 S = 2
quartz_ore 153 3 S quartz 2
hopper 154 3 S = 2
quartz_block 155 0.8 S = 2
quartz_stairs 156 0.8 S = 2
double_wooden_slab 157 2 W @wooden_slab*2 0
wooden_slab 158 2 W = 0
stained_hardened_clay 159 1.25 S = 2
stained_glass_pane 160 0.3 G - 0
leaves2 161 0.2 P - 0
log2 162 2 W = 0
acacia_stairs 163 2 W = 0
dark_oak_stairs 164 2 W = 0
slime 165 0 P = 0
iron_trapdoor 167 5 S = 2
prismarine 168 1.5 S = 2
sea_lantern 169 0.3 G prismarine_crystals*3 0
hay_block 170 0.5 P = 0
carpet 171 0.1 P = 0
hardened_clay 172 1.25 S = 2
coal_block 173 5 S = 2
packed_ice 174 0.5 G - 0
double_plant 175 0 P - 0
red_sandstone 179 0.8 S = 2
red_sandstone_stairs 180 0.8 S = 2
double_stone_slab2 181 2 S @stone_slab2*2 2
stone_slab2 182 2 S = 2
spruce_fence_gate 183 2 W = 0
birch_fence_gate 184 2 W = 0
jungle_fence_gate 185 2 W = 0
dark_oak_fence_gate 186 2 W = 0
acacia_fence_gate 187 2 W = 0
grass_path 198 0.65 D dirt 0
chorus_flower 200 0.4 W = 0
purpur_block 201 1.5 S = 2
purpur_stairs 203 1.5 S = 2
end_bricks 206 0.8 S = 2
frosted_ice 207 0.5 G - 0
end_rod 208 0 P = 0
magma 213 0.5 S = 2
nether_wart_block 214 1 P = 0
red_nether_brick 215 2 S = 2
bone_block 216 2 S = 2
purple_glazed_terracotta 219 1.4 S = 2
white_glazed_terracotta 220 1.4 S = 2
orange_glazed_terracotta 221 1.4 S = 2
magenta_glazed_terracotta 222 1.4 S = 2
light_blue_glazed_terracotta 223 1.4 S = 2
yellow_glazed_terracotta 224 1.4 S = 2
lime_glazed_terracotta 225 1.4 S = 2
pink_glazed_terracotta 226 1.4 S = 2
gray_glazed_terracotta 227 1.4 S = 2
silver_glazed_terracotta 228 1.4 S = 2
cyan_glazed_terracotta 229 1.4 S = 2
blue_glazed_terracotta 231 1.4 S = 2
brown_glazed_terracotta 232 1.4 S = 2
green_glazed_terracotta 233 1.4 S = 2
red_glazed_terracotta 234 1.4 S = 2
black_glazed_terracotta 235 1.4 S = 2
concrete 236 1.8 S = 2
concrete_powder 237 0.5 A = 0
stained_glass 241 0.3 G - 0
podzol 243 0.5 D dirt 0
observer 251 3 S = 2
chorus_plant 240 0.4 W - 0
"""

# blocks that are never given out as items (liquids, fire, portals, tech blocks, crops/attached blocks that need their own item)
UNPLACEABLE = {7, 8, 9, 10, 11, 31, 32, 62, 74, 75, 106, 120, 124, 175, 207, 240, 43, 157, 181}

import newblocks
BLOCK_ID = {}          # name -> legacy id
BLOCK = {}             # legacy id -> dict(name, hard, kind, drop, tier)
for _ln in ROWS.strip().splitlines() + newblocks.ROWS:      # 25 Dec: also the ones above 255
    _n, _i, _h, _k, _d, _t = _ln.split()
    BLOCK_ID[_n] = int(_i)
    BLOCK[int(_i)] = {"name": _n, "hard": float(_h), "kind": _k, "drop": _d, "tier": int(_t)}
# a few more names the client knows that share an id with a block above (used for recipes / item lookups)
ID_NAME = {i: b["name"] for i, b in BLOCK.items()}

# aux values (variants) that exist as separate catalog items
_r = lambda n: list(range(n))
VARIANTS = {
    "stone": _r(7), "dirt": [0, 1], "sand": [0, 1], "planks": _r(6), "sapling": _r(6), "log": _r(4), "log2": _r(2), "leaves": _r(4), "leaves2": _r(2),
    "sponge": [0, 1], "sandstone": _r(4), "wool": _r(16), "red_flower": _r(11), "stone_slab": _r(8), "wooden_slab": _r(6), "stone_slab2": [0],
    "stonebrick": _r(4), "quartz_block": _r(4), "stained_hardened_clay": _r(16), "carpet": _r(16), "stained_glass": _r(16), "stained_glass_pane": _r(16),
    "concrete": _r(16), "concrete_powder": _r(16), "red_sandstone": _r(4), "prismarine": _r(3), "cobblestone_wall": _r(14), "double_plant": _r(6),
    "tallgrass": [1, 2], "coal": [0, 1], "dye": _r(20), "fish": _r(4), "golden_apple": [0, 1], "boat": _r(6), "anvil": [0], "fence": _r(6),
}
# meta bits that are NOT part of the item (orientation / top-half / age): drop aux = meta & mask
MASK = {"log": 3, "log2": 3, "leaves": 3, "leaves2": 1, "stone_slab": 7, "wooden_slab": 7, "stone_slab2": 7, "double_plant": 7, "anvil": 0, "quartz_block": 3,
        "sapling": 7, "stone": 7, "planks": 7, "dirt": 1}
VARIANTS.update({n: list(v) for n, v in newblocks.VARIANTS.items()}); MASK.update(newblocks.MASK)

# ---------------------------------------------------------------- non-block items (Bedrock 1.14 names; items_client.json + recipes of the APK)
_TIERS = [("wooden", "wood", 2), ("stone", "stone", 4), ("iron", "iron", 6), ("golden", "gold", 2), ("diamond", "diamond", 8)]
TOOL_IDS = {}                    # item legacy id -> (tool, tier-number)
TOOLS = {}                       # item name -> (efficiencyType, blockDamage, mobDamage)
_ids = {"sword": (268, 272, 267, 283, 276), "shovel": (269, 273, 256, 284, 277), "pickaxe": (270, 274, 257, 285, 278),
        "axe": (271, 275, 258, 286, 279), "hoe": (290, 291, 292, 294, 293)}
_dmg = {"sword": (5, 6, 7, 5, 8), "shovel": (2, 3, 4, 2, 5), "pickaxe": (3, 4, 5, 3, 6), "axe": (4, 5, 6, 4, 7), "hoe": (1, 1, 1, 1, 1)}
ITEMS_EQUIP = []
for _kind, _list in _ids.items():
    for (_pre, _mat, _tier), _iid, _d in zip(_TIERS, _list, _dmg[_kind]):
        _name = f"{_pre}_{_kind}"; ITEMS_EQUIP.append(_name)
        TOOLS[_name] = (f"{_kind}_{_mat}", 1, _d)
        if _kind in ("pickaxe", "axe", "shovel"): TOOL_IDS[_iid] = (_kind, _tier)
TOOL_IDS[359] = ("shears", 2)
for _pre in ("leather", "chainmail", "iron", "golden", "diamond"):
    for _p in ("helmet", "chestplate", "leggings", "boots"): ITEMS_EQUIP.append(f"{_pre}_{_p}")
ITEMS_EQUIP += ["turtle_helmet", "bow", "arrow", "shears", "flint_and_steel", "fishing_rod", "carrotOnAStick", "compass", "clock", "bucket", "shield", "trident", "elytra",
                "horsearmorleather", "horsearmoriron", "horsearmorgold", "horsearmordiamond", "lead", "saddle", "name_tag"]
FOOD = ["apple", "golden_apple", "bread", "porkchop", "cooked_porkchop", "beef", "cooked_beef", "chicken", "cooked_chicken", "muttonraw", "muttoncooked",
        "rabbit", "cooked_rabbit", "fish", "cooked_fish", "salmon", "cooked_salmon", "clownfish", "pufferfish", "carrot", "potato", "baked_potato",
        "poisonous_potato", "golden_carrot", "beetroot", "beetroot_soup", "mushroom_stew", "rabbit_stew", "cookie", "pumpkin_pie", "melon", "speckled_melon",
        "rotten_flesh", "dried_kelp", "sweet_berries", "spider_eye", "chorus_fruit", "cake"]
# health a food gives (vanilla food points; Earth has one bar for health and hunger). Not listed = 1
FOOD_HEAL = {"apple": 4, "golden_apple": 20, "bread": 5, "porkchop": 3, "cooked_porkchop": 8, "beef": 3, "cooked_beef": 8, "chicken": 2, "cooked_chicken": 6, "muttonraw": 2,
             "muttoncooked": 6, "rabbit": 3, "cooked_rabbit": 5, "fish": 2, "cooked_fish": 5, "salmon": 2, "cooked_salmon": 6, "carrot": 3, "baked_potato": 5, "poisonous_potato": 2,
             "golden_carrot": 6, "beetroot_soup": 6, "mushroom_stew": 6, "rabbit_stew": 10, "cookie": 2, "pumpkin_pie": 8, "melon": 2, "rotten_flesh": 4, "sweet_berries": 2,
             "spider_eye": 2, "chorus_fruit": 4, "cake": 2}
NATURE_ITEMS = ["wheat_seeds", "pumpkin_seeds", "melon_seeds", "beetroot_seeds", "nether_wart", "wheat", "kelp", "bamboo", "chorus_fruit_popped", "egg"]
MATERIALS = ["stick", "coal", "diamond", "iron_ingot", "gold_ingot", "emerald", "string", "feather", "gunpowder", "flint", "bone", "clay_ball", "brick", "netherbrick",
             "quartz", "paper", "book", "leather", "slime_ball", "sugar", "glowstone_dust", "redstone", "blaze_rod", "blaze_powder", "ghast_tear", "magma_cream",
             "ender_pearl", "ender_eye", "gold_nugget", "iron_nugget", "prismarine_shard", "prismarine_crystals", "rabbit_foot", "rabbit_hide", "phantom_membrane",
             "nautilus_shell", "heart_of_the_sea", "fermented_spider_eye", "snowball", "bowl", "glass_bottle", "dye", "emptyMap", "experience_bottle", "fireball",
             "end_crystal", "dragon_breath", "netherStar", "boat", "minecart", "chest_minecart", "hopper_minecart", "tnt_minecart", "minecartFurnace", "sign", "painting",
             "frame", "flower_pot", "cauldron", "brewing_stand", "repeater", "comparator", "hopper", "reeds", "wooden_door", "iron_door", "spruce_door", "birch_door",
             "jungle_door", "acacia_door", "dark_oak_door", "bed", "record_13", "record_cat", "record_blocks", "record_chirp", "record_far", "record_mall",
             "record_mellohi", "record_stal", "record_strad", "record_ward", "record_11", "record_wait", "buttercup", "campfire", "banner_pattern"]

# ---------------------------------------------------------------- build the item list
ITEMS = {}      # key -> {"name","aux","type","cat","id"(legacy or None)}

def _add(name, aux, typ, cat, legacy=None):
    ITEMS[key(name, aux)] = {"name": name, "aux": aux, "type": typ, "cat": cat, "id": legacy}

NATURE_BLOCKS = {"sapling", "leaves", "leaves2", "red_flower", "yellow_flower", "tallgrass", "double_plant", "cactus", "vine", "waterlily", "brown_mushroom",
                 "red_mushroom", "sponge", "hay_block", "grass", "dirt", "podzol", "mycelium", "snow", "snow_layer", "ice", "packed_ice", "clay", "sand", "gravel",
                 "log", "log2", "pumpkin", "melon_block", "web", "deadbush", "grass_path"} | newblocks.NATURE
if FULL:
    for _i, _b in sorted(BLOCK.items()):
        if _i in UNPLACEABLE: continue
        _n = _b["name"]
        for _aux in VARIANTS.get(_n, [0]):
            _add(_n, _aux, "Block", "Nature" if _n in NATURE_BLOCKS else "Construction", _i)
    for _n in ITEMS_EQUIP: _add(_n, 0, "Item", "Equipment")
    for _n in FOOD:
        for _aux in VARIANTS.get(_n, [0]): _add(_n, _aux, "Item", "Nature")
    for _n in NATURE_ITEMS: _add(_n, 0, "Item", "Nature")
    for _n in MATERIALS:
        for _aux in VARIANTS.get(_n, [0]): _add(_n, _aux, "Item", "Items")
    for _i, _n in enumerate(("common", "uncommon", "rare", "epic", "legendary")): _add("adventure_crystal_" + _n, 0, "AdventureScroll", "Items", 2263 + _i)      # item numbers from the client (038e8f18); the menu lists items of this type, one per rarity (02a4f270)
    import mobs as _mobs                                        # 22 Dec: mobs are items too: "spawn_egg" with aux = mob number (icons textures/ui/items/spawn_egg_<aux>.png)
    for _aux in _mobs.D: _add("spawn_egg", _aux, "Item", "Mobs", 383)
# furnace and crafting table keep their special "utility" uuids (see gen_inventory.item_id / game_state)
ALL_KEYS = list(ITEMS)

def display_order():
    return ALL_KEYS

# ---------------------------------------------------------------- derived tables for the Bedrock server
HARD = {i: b["hard"] for i, b in BLOCK.items()}
NEEDS_TOOL = {i for i, b in BLOCK.items() if b["kind"] == "S"}
AXE_BLOCKS = {i for i, b in BLOCK.items() if b["kind"] == "W"}
SHOVEL_BLOCKS = {i for i, b in BLOCK.items() if b["kind"] in ("D", "A")}
FALLING = {12, 13, 237}
PLANTS = {i for i, b in BLOCK.items() if b["kind"] == "P" and b["hard"] == 0}

def _item_ok(k): return k in ITEMS

# vanilla random amounts: legacy id -> (min, max)
RANDOM_COUNT = {21: (4, 8), 73: (4, 5), 74: (4, 5), 89: (2, 4), 103: (3, 7), 169: (2, 3)}

def _plant_drop(bid, meta, tool):
    """leaves / tall grass / dead bush: chance drops, shears keep the block. -> (item key, count) or None"""
    name = BLOCK[bid]["name"]
    if tool == "shears":
        k = key(name, meta & MASK.get(name, 15))
        if k in ITEMS: return (k, 1)
    r = random.random()
    if bid in (18, 161):
        wood = (meta & MASK[name]) + (4 if bid == 161 else 0)          # 0 oak 1 spruce 2 birch 3 jungle 4 acacia 5 dark oak
        apple = 0.005 if wood in (0, 5) else 0.0
        sapling = 0.025 if wood == 3 else 0.05
        if r < apple: return ("apple", 1)
        if r < apple + sapling: return (key("sapling", wood), 1)
        if r < apple + sapling + 0.02: return ("stick", random.randint(1, 2))
        return None
    if bid == 31: return ("wheat_seeds", 1) if r < 0.125 else None
    n = random.randint(0, 2)                                            # dead bush
    return ("stick", n) if n else None

# blocks that only come with adventure worlds: farms and a few parts. id -> what it gives when ripe
FARM = {59: (7, "wheat"), 141: (7, "carrot"), 142: (7, "potato"), 244: (7, "beetroot"), 104: (0, "pumpkin_seeds"), 105: (0, "melon_seeds"), 60: (0, "dirt"), 128: (0, "sandstone")}
HARD.update({59: 0, 141: 0, 142: 0, 244: 0, 104: 0, 105: 0, 60: 0.6, 128: 0.8}); SHOVEL_BLOCKS.add(60); NEEDS_TOOL.add(128)
def drop_for(bid, meta, tool, tier):
    """-> (item key, count) or None.  tool = 'pickaxe'|'axe'|'shovel'|'shears'|None, tier = harvest tier number of the held tool."""
    if bid in FARM:
        ripe, what = FARM[bid]
        if ripe and (meta & 7) < ripe: return ("wheat_seeds", 1) if bid == 59 else (what, 1) if bid != 244 else ("beetroot_seeds", 1)
        return (what, random.randint(1, 3) if ripe else 1)
    b = BLOCK.get(bid)
    if bid in (18, 161, 31, 32): return _plant_drop(bid, meta, tool)
    if not b or b["drop"] == "-": return None
    if b["tier"] and (tool != "pickaxe" or tier < b["tier"]): return None          # stone-like blocks that need a pickaxe of at least that tier to drop anything
    d = b["drop"]; cnt = 1
    if "*" in d: d, c = d.split("*"); cnt = int(c)
    if bid in RANDOM_COUNT: cnt = random.randint(*RANDOM_COUNT[bid])
    if bid == 1 and meta & 7: d = "="                                   # only plain stone turns into cobblestone; granite, diorite, andesite drop themselves
    if d == "=": nm = b["name"]; aux = meta & MASK.get(nm, 15)
    elif d.startswith("@"): nm = d[1:]; aux = meta & MASK.get(nm, 15)
    else: nm, aux = split(d)
    k = key(nm, aux)
    if k not in ITEMS: k = key(nm, 0)
    if k not in ITEMS: return None
    if bid == 13 and random.random() < 0.1: return ("flint", 1) if "flint" in ITEMS else (k, cnt)
    return (k, cnt)

# ---------------------------------------------------------------- smelting fuel (catalog burnRate): name -> (burnTime, heatPerSecond)
FUEL = {"coal": (80, 10), "log": (15, 5), "log2": (15, 5), "planks": (15, 5), "stick": (5, 5), "coal_block": (800, 10), "blaze_rod": (120, 10),
        "wooden_slab": (8, 5), "fence": (15, 5), "crafting_table": (15, 5), "chest": (15, 5), "bookshelf": (15, 5), "sapling": (5, 5)}

# ---------------------------------------------------------------- recipes (from the APK's definitions/recipe, snapshot in recipes_src.json)
def load_recipes():
    p = HERE / "recipes_src.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []

if __name__ == "__main__":
    print(len(BLOCK), "blocks,", len(ITEMS), "items (", sum(1 for v in ITEMS.values() if v["type"] == "Block"), "blocks )")

# Crystals: the crystal screen has no names, it draws textures/ui/items/<item id>.png (0278127c, 02616f24). So these need Mojang's own ids, found by comparing the pictures in the pack.
# The common one has the same picture as the tutorial crystal, only one id with it exists.
PACK_ID = {"adventure_crystal_common": "4f16a053-4929-263a-c91a-29663e29df76", "adventure_crystal_uncommon": "81a84b7e-928f-7157-254c-6543e90dbc59",
           "adventure_crystal_rare": "123dd088-ba76-71ce-b40c-2f05b948f303", "adventure_crystal_epic": "1d549957-68d0-730a-56f3-d33996738d84",
           "adventure_crystal_legendary": "d4a33ef6-baf2-3e1c-eeb4-d382f61868bb"}

# ---------------------------------------------------------------- rarity
# The word and the colour the game shows for an item (loot screen 030aa5cc reads it from the catalog). Not in a list = Common.
RARE = {
    "Uncommon": """iron_ore gold_ore lapis_ore redstone_ore quartz_ore iron_ingot gold_ingot dye:4 quartz iron_block lapis_block redstone_block coal_block slime_ball slime leather saddle name_tag lead book bookshelf painting frame compass clock
        bucket shears bow shield fishing_rod flint_and_steel boat boat:1 boat:2 boat:3 boat:4 boat:5 minecart chest_minecart hopper_minecart tnt_minecart minecartFurnace rail golden_rail detector_rail activator_rail hopper dispenser dropper observer
        piston sticky_piston repeater comparator daylight_detector redstone_lamp noteblock tnt anvil cauldron campfire iron_door iron_trapdoor iron_bars obsidian mossy_cobblestone packed_ice magma glowstone glowstone_dust soul_sand nether_wart
        nether_wart_block nether_brick nether_brick_fence nether_brick_stairs red_nether_brick end_stone end_bricks purpur_block purpur_stairs prismarine prismarine:1 prismarine:2 prismarine_shard prismarine_crystals sponge sponge:1 mycelium podzol
        buttercup gunpowder spider_eye fermented_spider_eye magma_cream blaze_powder rabbit_foot rabbit_hide speckled_melon cake pumpkin_pie rabbit_stew mushroom_stew beetroot_soup clownfish pufferfish fish:2 fish:3 turtle_helmet lit_pumpkin
        chorus_fruit chorus_fruit_popped chorus_flower horsearmorleather horsearmoriron bone_block hay_block bed heavy_weighted_pressure_plate light_weighted_pressure_plate trapped_chest fireball banner_pattern""",
    "Rare": """golden_carrot diamond_ore emerald emerald_ore gold_block ender_pearl ender_eye blaze_rod ghast_tear phantom_membrane nautilus_shell sea_lantern end_rod enchanting_table brewing_stand ender_chest experience_bottle horsearmorgold""",
    "Epic": """diamond golden_apple emerald_block horsearmordiamond end_crystal dragon_breath heart_of_the_sea trident""",
    "Legendary": """diamond_block golden_apple:1 netherStar beacon elytra""",
}
_RARITY = {k: r for r, t in RARE.items() for k in t.split()}
_BY_WORD = [("iron_", "Uncommon"), ("golden_", "Uncommon"), ("chainmail_", "Rare"), ("diamond_", "Epic"), ("record_", "Rare")]
def rarity(key):
    name = split(key)[0]
    if name.startswith("adventure_crystal_"): return name[18:].capitalize()
    if key in _RARITY: return _RARITY[key]
    if name == "spawn_egg":
        n = int(split(key)[1])
        return "Uncommon" if n < 256 else "Rare" if n >= 5000 else "Uncommon"
    return next((r for w, r in _BY_WORD if name.startswith(w)), "Common")
