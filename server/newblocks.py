"""Blocks above number 255 (stripped logs, coral, mud, the rainbow blocks...). The chunk format of this server only holds numbers up to 255, so these go out one by one after the chunk (UpdateBlock),
with the number the game itself uses for them. Those numbers were written down by the game (native\\lists.c) and are kept in client_ids.json: block id -> [data, runtime id, how many in a row].
In a chunk, and in the previews of the plate list, they are shown as the block in LOOKS_LIKE. Items: the game counts them downwards, item number = 255 - block id."""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__)); ON = os.environ.get("MCE_NEW_BLOCKS", "1") != "0"
def rids():
    """'block:data' -> runtime id, all blocks of the game"""
    try:
        with open(os.path.join(HERE, "client_ids.json"), encoding="utf-8") as fh: d = json.load(fh)
    except (OSError, ValueError): return {}
    return {f"{b}:{m + k}": r + k for b, l in d.items() for m, r, n in l for k in range(n)}
def item(bid): return 255 - bid if bid > 255 else bid                 # number the item has in the hand
def block(iid): return 255 - iid if iid < 0 else iid if iid < 256 else 0   # and back; 0 = that item is no block

# name  id  hardness  kind  drop  pickaxe tier (columns as in itemdefs.ROWS)  what it looks like in a chunk (id:data, data * = the same data)
TABLE = """
prismarine_stairs 257 1.5 S = 2 109:*
dark_prismarine_stairs 258 1.5 S = 2 109:*
prismarine_bricks_stairs 259 1.5 S = 2 109:*
stripped_spruce_log 260 2 W = 0 17:1
stripped_birch_log 261 2 W = 0 17:2
stripped_jungle_log 262 2 W = 0 17:3
stripped_acacia_log 263 2 W = 0 162:0
stripped_dark_oak_log 264 2 W = 0 162:1
stripped_oak_log 265 2 W = 0 17:0
blue_ice 266 2.8 S = 2 174:0
coral 386 0 P = 0 0:0
coral_block 387 1.5 S = 2 1:0
coral_fan 388 0 P = 0 0:0
dried_kelp_block 394 0.5 G = 0 170:0
acacia_button 395 0.5 W = 0 143:*
birch_button 396 0.5 W = 0 143:*
dark_oak_button 397 0.5 W = 0 143:*
jungle_button 398 0.5 W = 0 143:*
spruce_button 399 0.5 W = 0 143:*
acacia_trapdoor 400 3 W = 0 96:*
birch_trapdoor 401 3 W = 0 96:*
dark_oak_trapdoor 402 3 W = 0 96:*
jungle_trapdoor 403 3 W = 0 96:*
spruce_trapdoor 404 3 W = 0 96:*
acacia_pressure_plate 405 0.5 W = 0 72:*
birch_pressure_plate 406 0.5 W = 0 72:*
dark_oak_pressure_plate 407 0.5 W = 0 72:*
jungle_pressure_plate 408 0.5 W = 0 72:*
spruce_pressure_plate 409 0.5 W = 0 72:*
carved_pumpkin 410 1 W = 0 86:*
sea_pickle 411 0 P = 0 0:0
turtle_egg 414 0.5 G = 0 0:0
stone_slab3 417 2 S = 2 44:*
scaffolding 420 0 G = 0 0:0
stone_slab4 421 2 S = 2 44:*
granite_stairs 424 1.5 S = 2 67:*
diorite_stairs 425 1.5 S = 2 67:*
andesite_stairs 426 1.5 S = 2 67:*
polished_granite_stairs 427 1.5 S = 2 67:*
polished_diorite_stairs 428 1.5 S = 2 67:*
polished_andesite_stairs 429 1.5 S = 2 67:*
mossy_stone_brick_stairs 430 1.5 S = 2 109:*
smooth_red_sandstone_stairs 431 1.5 S = 2 180:*
smooth_sandstone_stairs 432 1.5 S = 2 128:*
end_brick_stairs 433 1.5 S = 2 109:*
mossy_cobblestone_stairs 434 2 S = 2 67:*
normal_stone_stairs 435 1.5 S = 2 67:*
smooth_stone 438 1.5 S = 2 1:0
red_nether_brick_stairs 439 2 S = 2 114:*
smooth_quartz_stairs 440 1.5 S = 2 156:*
grindstone 450 2 S = 2 1:0
blast_furnace 451 3.5 S = 2 61:*
stonecutter_block 452 3.5 S = 2 1:0
smoker 453 3.5 S = 2 61:*
cartography_table 455 2.5 W = 0 58:0
fletching_table 456 2.5 W = 0 58:0
smithing_table 457 2.5 W = 0 58:0
barrel 458 2.5 W = 0 5:1
loom 459 2.5 W = 0 5:0
lantern 463 1 S = 2 0:0
wood 467 2 W = 0 17:0
composter 468 0.6 W = 0 5:0
mud 471 0.6 D = 0 3:0
rainbow_wool 1028 0.8 G = 0 35:0
rainbow_carpet 1029 0.1 G = 0 171:0
flower_pink_daisy 1031 0 P = 0 38:0
"""
ROWS, LOOKS_LIKE = [], {}
for _l in TABLE.strip().splitlines() if ON else []:
    *_r, _s = _l.split(); ROWS.append(" ".join(_r)); _a, _m = _s.split(":"); LOOKS_LIKE[int(_r[1])] = (int(_a), None if _m == "*" else int(_m))
IDS = {r.split()[0]: int(r.split()[1]) for r in ROWS}; NUMBERS = set(IDS.values())
def looks(bid, meta):
    b, m = LOOKS_LIKE.get(bid, (1, 0)); return b, (meta if m is None else m) & 15
def named(*ends): return {i for n, i in IDS.items() if n.endswith(ends)}
STAIRS, TRAPS, BUTTONS, PLATES, SLABS = named("_stairs"), named("_trapdoor"), named("_button"), named("_pressure_plate"), named("stone_slab3", "stone_slab4")
LOGS = {i for n, i in IDS.items() if n.startswith("stripped_")}
PLANTS = {IDS[n] for n in ("coral", "coral_fan", "sea_pickle", "flower_pink_daisy") if n in IDS}      # you walk through these, and they need ground
THIN = PLANTS | {IDS[n] for n in ("turtle_egg", "lantern", "rainbow_carpet", "scaffolding", "grindstone") if n in IDS}                      # do not carry anything
VARIANTS = {"coral": range(5), "coral_block": [*range(5), *range(8, 13)], "coral_fan": range(5), "stone_slab3": range(8), "stone_slab4": range(5), "wood": [*range(6), *range(8, 14)]}
MASK = {"stone_slab3": 7, "stone_slab4": 7, "stripped_oak_log": 0, **{n: 0 for n, i in IDS.items() if i in STAIRS | TRAPS | BUTTONS | PLATES | LOGS or n in ("carved_pumpkin", "grindstone", "blast_furnace",
        "stonecutter_block", "smoker", "barrel", "loom", "lantern", "sea_pickle", "composter", "mud", "turtle_egg", "scaffolding", "rainbow_wool", "rainbow_carpet")}}
NATURE = {"coral", "coral_block", "coral_fan", "blue_ice", "sea_pickle", "mud", "flower_pink_daisy", "turtle_egg", "carved_pumpkin"} | {n for n, i in IDS.items() if i in LOGS}
def meta(bid, aux, face, h, top, pitch):
    """data of a freshly placed one; h = where the player looks (0 south, 1 west, 2 north, 3 east). None = nothing special"""
    n = next((k for k, v in IDS.items() if v == bid), None)
    if bid in LOGS: return {0: 0, 1: 0, 4: 1, 5: 1}.get(face, 2)
    if n in ("carved_pumpkin", "loom"): return (h + 2) & 3
    if n in ("blast_furnace", "smoker", "stonecutter_block"): return {0: 2, 1: 5, 2: 3, 3: 4}[h]
    if n == "barrel": return (1 if pitch > 45 else 0) if abs(pitch) > 45 else {0: 2, 1: 5, 2: 3, 3: 4}[h]
    if n == "grindstone": return h
    if n == "lantern": return int(face == 0)
    return None
