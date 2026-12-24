"""The building files that ship inside the game (assets/structures/**.nbt in the APK), read straight from your own APK: nothing of them is stored in this project.
piece(name, turn) gives the blocks of one file in our numbers (legacy id, 4 bit data); turn = quarter turns clockwise seen from above.
The files use the Java names and properties (oak_planks, facing=east), convert() translates them. A name > id 255 in Bedrock (stripped logs, barrels, lanterns...)
does not fit our chunk format, so the closest older block stands in for it."""
import gzip, os, re, struct, sys, threading, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
APK = os.environ.get("MCE_APK") or os.path.join(HERE, "..", "base", "MinecraftEarth_licensed_base.apk")
ROOT = "assets/structures/"
_zip, _lock, _raw, _pieces, UNKNOWN = None, threading.Lock(), {}, {}, set()

def _open():
    global _zip
    if _zip is None: _zip = zipfile.ZipFile(APK)
    return _zip
def available():
    try: _open(); return True
    except (OSError, zipfile.BadZipFile): return False
def names(prefix=""):
    """file names below a folder, without assets/structures/ and .nbt"""
    return sorted(n[len(ROOT):-4] for n in _open().namelist() if n.startswith(ROOT + prefix) and n.endswith(".nbt"))

def parse(d):
    """big endian NBT -> dicts and lists"""
    p = 0
    def rd(f):
        nonlocal p
        v = struct.unpack_from(">" + f, d, p)[0]; p += struct.calcsize(f); return v
    def st():
        nonlocal p
        n = rd("H"); v = d[p:p + n].decode("utf8", "replace"); p += n; return v
    def val(t):
        nonlocal p
        if t in (1, 2, 3, 4, 5, 6): return rd("bhiqfd"[t - 1])
        if t == 7: n = rd("i"); v = d[p:p + n]; p += n; return v
        if t == 8: return st()
        if t == 9: k = rd("b"); return [val(k) for _ in range(rd("i"))]
        if t == 10:
            o = {}
            while True:
                k = rd("b")
                if k == 0: return o
                n = st(); o[n] = val(k)
        if t == 11: return [rd("i") for _ in range(rd("i"))]
        if t == 12: return [rd("q") for _ in range(rd("i"))]
        raise ValueError(f"NBT tag {t}")
    t = rd("b"); st(); return val(t)
def raw(name):
    with _lock:
        if name not in _raw:
            d = _open().read(ROOT + name + ".nbt"); _raw[name] = parse(gzip.decompress(d) if d[:2] == b"\x1f\x8b" else d)
        return _raw[name]

# ---------------------------------------------------------------- names
COLORS = ["white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray", "light_gray", "cyan", "purple", "blue", "brown", "green", "red", "black"]
WOOD = ["oak", "spruce", "birch", "jungle", "acacia", "dark_oak"]
GLAZED = dict(purple=219, white=220, orange=221, magenta=222, light_blue=223, yellow=224, lime=225, pink=226, gray=227, light_gray=228, cyan=229, blue=231, brown=232, green=233, red=234, black=235)
PLAIN = {
 "air": (0, 0), "cave_air": (0, 0), "void_air": (0, 0), "stone": (1, 0), "granite": (1, 1), "polished_granite": (1, 2), "diorite": (1, 3), "polished_diorite": (1, 4), "andesite": (1, 5),
 "polished_andesite": (1, 6), "grass_block": (2, 0), "dirt": (3, 0), "coarse_dirt": (3, 1), "podzol": (243, 0), "mycelium": (110, 0), "grass_path": (198, 0), "farmland": (60, 7), "cobblestone": (4, 0),
 "mossy_cobblestone": (48, 0), "bedrock": (7, 0), "sand": (12, 0), "red_sand": (12, 1), "gravel": (13, 0), "clay": (82, 0), "sandstone": (24, 0), "chiseled_sandstone": (24, 1), "cut_sandstone": (24, 2),
 "smooth_sandstone": (24, 3), "red_sandstone": (179, 0), "chiseled_red_sandstone": (179, 1), "cut_red_sandstone": (179, 2), "smooth_red_sandstone": (179, 3), "stone_bricks": (98, 0), "mossy_stone_bricks": (98, 1),
 "cracked_stone_bricks": (98, 2), "chiseled_stone_bricks": (98, 3), "smooth_stone": (43, 0), "bricks": (45, 0), "nether_bricks": (112, 0), "red_nether_bricks": (215, 0), "end_stone": (121, 0),
 "end_stone_bricks": (206, 0), "purpur_block": (201, 0), "prismarine": (168, 0), "dark_prismarine": (168, 1), "prismarine_bricks": (168, 2), "quartz_block": (155, 0), "chiseled_quartz_block": (155, 1),
 "smooth_quartz": (155, 3), "obsidian": (49, 0), "magma_block": (213, 0), "netherrack": (87, 0), "soul_sand": (88, 0), "glowstone": (89, 0), "sea_lantern": (169, 0), "glass": (20, 0), "glass_pane": (102, 0),
 "iron_bars": (101, 0), "bookshelf": (47, 0), "cobweb": (30, 0), "snow_block": (80, 0), "ice": (79, 0), "packed_ice": (174, 0), "blue_ice": (174, 0), "coal_block": (173, 0), "iron_block": (42, 0),
 "gold_block": (41, 0), "diamond_block": (57, 0), "emerald_block": (133, 0), "lapis_block": (22, 0), "redstone_block": (152, 0), "coal_ore": (16, 0), "iron_ore": (15, 0), "gold_ore": (14, 0),
 "diamond_ore": (56, 0), "lapis_ore": (21, 0), "redstone_ore": (73, 0), "emerald_ore": (129, 0), "sponge": (19, 0), "wet_sponge": (19, 1), "terracotta": (172, 0), "melon": (103, 0), "cactus": (81, 0),
 "sugar_cane": (83, 0), "lily_pad": (111, 0), "dead_bush": (32, 0), "grass": (31, 1), "fern": (31, 2), "dandelion": (37, 0), "poppy": (38, 0), "blue_orchid": (38, 1), "allium": (38, 2), "azure_bluet": (38, 3),
 "red_tulip": (38, 4), "orange_tulip": (38, 5), "white_tulip": (38, 6), "pink_tulip": (38, 7), "oxeye_daisy": (38, 8), "cornflower": (38, 9), "lily_of_the_valley": (38, 10), "brown_mushroom": (39, 0),
 "red_mushroom": (40, 0), "torch": (50, 5), "tnt": (46, 0), "cauldron": (0, 0), "oak_fence": (85, 0), "nether_brick_fence": (113, 0), "crafting_table": (5, 1), "sweet_berry_bush": (31, 2),
 "note_block": (25, 0), "slime_block": (165, 0), "redstone_lamp": (123, 0), "chorus_plant": (240, 0), "chorus_flower": (200, 0), "nether_wart_block": (214, 0), "dried_kelp_block": (173, 0),
 "water": (9, 0), "lava": (11, 0), "seagrass": (9, 0), "tall_seagrass": (9, 0), "kelp": (9, 0), "kelp_plant": (9, 0), "bubble_column": (9, 0), "sea_pickle": (9, 0), "scaffolding": (0, 0),
 # newer than our number range: the closest block that does fit
 "fletching_table": (5, 2), "smithing_table": (5, 5), "cartography_table": (5, 5), "loom": (5, 0), "composter": (5, 1), "barrel": (17, 1), "lectern": (47, 0), "stonecutter": (44, 0), "grindstone": (44, 5),
 "bell": (0, 0), "campfire": (0, 0), "conduit": (0, 0), "spawner": (0, 0), "structure_void": None, "dragon_wall_head": (0, 0), "brewing_stand": (0, 0),
 "bamboo": (83, 0), "attached_melon_stem": (105, 7), "attached_pumpkin_stem": (104, 7), "light_weighted_pressure_plate": (147, 0), "heavy_weighted_pressure_plate": (148, 0), "stone_pressure_plate": (70, 0),
}
for _i, _w in enumerate(WOOD):
    PLAIN[_w + "_planks"], PLAIN[_w + "_fence"], PLAIN[_w + "_sapling"], PLAIN[_w + "_pressure_plate"] = (5, _i), (85, _i), (6, _i), (72, 0); PLAIN[_w + "_leaves"] = (18, _i) if _i < 4 else (161, _i - 4)
for _i, _c in enumerate(COLORS):
    PLAIN[_c + "_wool"], PLAIN[_c + "_carpet"], PLAIN[_c + "_concrete"], PLAIN[_c + "_concrete_powder"] = (35, _i), (171, _i), (236, _i), (237, _i)
    PLAIN[_c + "_terracotta"], PLAIN[_c + "_stained_glass"], PLAIN[_c + "_stained_glass_pane"] = (159, _i), (241, _i), (160, _i)
    PLAIN[_c + "_bed"] = (35, _i); PLAIN[_c + "_banner"] = PLAIN[_c + "_wall_banner"] = PLAIN[_c + "_shulker_box"] = (0, 0)      # beds and banners need extra data the client crashes on or hides without: a bed is wool
STAIRS = {"oak": 53, "cobblestone": 67, "stone": 67, "mossy_cobblestone": 67, "brick": 108, "granite": 108, "polished_granite": 108, "stone_brick": 109, "mossy_stone_brick": 109, "andesite": 109, "polished_andesite": 109,
          "nether_brick": 114, "red_nether_brick": 114, "sandstone": 128, "smooth_sandstone": 128, "spruce": 134, "birch": 135, "jungle": 136, "quartz": 156, "smooth_quartz": 156, "diorite": 156, "polished_diorite": 156,
          "acacia": 163, "dark_oak": 164, "red_sandstone": 180, "smooth_red_sandstone": 180, "purpur": 203, "end_stone_brick": 128, "prismarine": 109, "prismarine_brick": 109, "dark_prismarine": 109}
SLABS = {"smooth_stone": (44, 0), "stone": (44, 0), "sandstone": (44, 1), "smooth_sandstone": (44, 1), "cut_sandstone": (44, 1), "petrified_oak": (44, 2), "cobblestone": (44, 3), "mossy_cobblestone": (44, 3), "brick": (44, 4),
         "stone_brick": (44, 5), "mossy_stone_brick": (44, 5), "andesite": (44, 5), "polished_andesite": (44, 5), "quartz": (44, 6), "smooth_quartz": (44, 6), "diorite": (44, 6), "polished_diorite": (44, 6), "nether_brick": (44, 7),
         "granite": (44, 4), "polished_granite": (44, 4), "red_sandstone": (182, 0), "purpur": (182, 1), "prismarine": (182, 2), "dark_prismarine": (182, 3), "prismarine_brick": (182, 4), "end_stone_brick": (44, 1),
         **{w: (158, i) for i, w in enumerate(WOOD)}}
WALLS = {"cobblestone": 0, "mossy_cobblestone": 1, "granite": 2, "diorite": 3, "andesite": 4, "sandstone": 5, "brick": 6, "stone_brick": 7, "mossy_stone_brick": 8, "end_stone_brick": 9, "nether_brick": 10, "prismarine": 11,
         "red_sandstone": 12, "red_nether_brick": 13}
DOORS = {"oak": 64, "iron": 71, "spruce": 193, "birch": 194, "jungle": 195, "acacia": 196, "dark_oak": 197}
GATES = {"oak": 107, "spruce": 183, "birch": 184, "jungle": 185, "dark_oak": 186, "acacia": 187}
TALL = {"sunflower": 0, "lilac": 1, "tall_grass": 2, "large_fern": 3, "rose_bush": 4, "peony": 5}
DIR = ["north", "east", "south", "west"]                      # clockwise from above
SIDE = {"down": 0, "up": 1, "north": 2, "south": 3, "west": 4, "east": 5}
AXIS = {"y": 0, "x": 4, "z": 8}
def modern(n, p):
    """some files (mansion, shipwreck, igloo, end city) still use the names from before Java 1.13: stone + variant=smooth_andesite"""
    v = p.get("variant") or p.get("type") or ""; c = p.get("color", "").replace("silver", "light_gray")
    if n in ("log", "log2", "leaves", "leaves2", "planks", "sapling") and v: return f"{v}_{n.rstrip('2')}", p
    if n in ("wool", "carpet", "stained_glass", "stained_glass_pane", "concrete", "concrete_powder", "shulker_box") and c: return f"{c}_{n}", p
    if n == "stained_hardened_clay" and c: return c + "_terracotta", p
    if n == "stone" and v: return v.replace("smooth_", "polished_"), p
    if n in ("stonebrick", "monster_egg"): return {"stonebrick": "stone_bricks", "stone_brick": "stone_bricks", "cobblestone": "cobblestone", "stone": "stone"}.get(v) or next((k + "_stone_bricks" for k in ("mossy", "cracked", "chiseled") if v.startswith(k)), "stone_bricks"), p
    if n == "dirt" and v: return v, p
    if n in ("wooden_slab", "stone_slab") and v and "half" in p: return {"wood_old": "petrified_oak"}.get(v, v) + "_slab", {"type": p["half"]}
    if n in ("double_wooden_slab", "double_stone_slab") and v: return v + "_slab", {"type": "double"}
    if n == "torch" and p.get("facing", "up") != "up": return "wall_torch", p
    return {"grass": "grass_block" if "snowy" in p else "grass", "fence": "oak_fence", "fence_gate": "oak_fence_gate", "trapdoor": "oak_trapdoor", "wooden_door": "oak_door", "wooden_button": "oak_button", "wooden_pressure_plate": "oak_pressure_plate",
            "web": "cobweb", "waterlily": "lily_pad", "melon_block": "melon", "end_bricks": "end_stone_bricks", "mob_spawner": "spawner", "skull": "player_head", "wall_banner": "white_wall_banner", "standing_banner": "white_banner",
            "illager_captain_wall_banner": "white_wall_banner", "grass_": "grass_block", "bed": "red_bed", "hardened_clay": "terracotta", "lit_pumpkin": "jack_o_lantern", "stone_stairs": "cobblestone_stairs" if "variant" in p else "stone_stairs"}.get(n, n), p
def convert(name, p):
    """Java block -> (id, data); None = leave whatever is there"""
    n, p = modern(name.split(":")[-1], p); f = p.get("facing", "north"); on = p.get("powered") == "true"
    if n.startswith("infested_"): n = n[9:]
    if n == "wall_torch": return 50, {"east": 1, "west": 2, "south": 3, "north": 4}[f]
    if n in ("redstone_torch", "redstone_wall_torch"): return 76, 5 if n == "redstone_torch" else {"east": 1, "west": 2, "south": 3, "north": 4}[f]
    if n == "lantern": return (0, 0) if p.get("hanging") == "true" else (50, 5)
    if n in ("wheat", "carrots", "potatoes", "beetroots"): a = int(p.get("age", 7)); return (59, a) if n == "wheat" else ((141, a) if n == "carrots" else ((142, a) if n == "potatoes" else (244, min(7, a * 2))))
    if n in ("melon_stem", "pumpkin_stem"): return (105 if n[0] == "m" else 104), int(p.get("age", 7))
    if n == "snow": return 78, int(p.get("layers", 1)) - 1
    if n in ("chest", "trapped_chest", "ender_chest"): return {"chest": 54, "trapped_chest": 146, "ender_chest": 130}[n], SIDE[f]
    if n in ("furnace", "smoker", "blast_furnace"): return 4, 0                  # a furnace that comes with a chunk instead of being placed is untested (23 Dec), so cobblestone
    if n == "ladder": return 65, SIDE[f]
    if n in ("dispenser", "dropper", "hopper", "observer"): return {"dispenser": 23, "dropper": 125, "hopper": 154, "observer": 251}[n], SIDE[f]
    if n == "end_rod": return 208, SIDE[p.get("facing", "up")]
    if n in ("carved_pumpkin", "pumpkin", "jack_o_lantern"): return (91 if n[0] == "j" else 86), {"south": 0, "west": 1, "north": 2, "east": 3}[f]
    if n in TALL: return 175, 8 | TALL[n] if p.get("half") == "upper" else TALL[n]
    if n == "vine": return 106, sum(b for s, b in (("south", 1), ("west", 2), ("north", 4), ("east", 8)) if p.get(s) == "true") or 1
    if n == "lever": return 69, {"wall": {"east": 1, "west": 2, "south": 3, "north": 4}[f], "floor": 5 if f in ("north", "south") else 6, "ceiling": 7 if f in ("north", "south") else 0}[p.get("face", "wall")] | (8 if on else 0)
    if n.endswith("_button"): return (77 if n[:5] == "stone" else 143), {"wall": SIDE[f], "floor": 1, "ceiling": 0}[p.get("face", "wall")]
    if n in ("brown_mushroom_block", "red_mushroom_block", "mushroom_stem"): return (100 if n[0] == "r" else 99), 15 if n == "mushroom_stem" else 14
    if n in ("bone_block", "hay_block", "purpur_pillar", "quartz_pillar"): return {"bone_block": (216, 0), "hay_block": (170, 0), "purpur_pillar": (201, 2), "quartz_pillar": (155, 2)}[n][0], {"p": 2, "q": 2}.get(n[0], 0) | AXIS[p.get("axis", "y")]
    if n == "rail": return 66, 0
    if n == "redstone_wire": return 55, 0
    if n in ("repeater", "comparator", "tripwire", "tripwire_hook", "fire") or n.startswith("potted_") or n.endswith(("_sign", "_head", "_skull")) or n == "flower_pot": return 0, 0
    m = re.fullmatch(r"(?:stripped_)?(\w+?)_(log|wood)", n)
    if m and m[1] in WOOD: i = WOOD.index(m[1]); return 17 if i < 4 else 162, (i if i < 4 else i - 4) | AXIS.get(p.get("axis", "y"), 0)
    if n.endswith("_glazed_terracotta"): return GLAZED[n[:-18]], SIDE[f]
    if n.endswith("_trapdoor"): return (167 if n[:4] == "iron" else 96), {"east": 0, "west": 1, "south": 2, "north": 3}[f] | (4 if p.get("half") == "top" else 0) | (8 if p.get("open") == "true" else 0)
    if n.endswith("_door"): return DOORS[n[:-5]], (8 | (p.get("hinge") == "right")) if p.get("half") == "upper" else {"east": 0, "south": 1, "west": 2, "north": 3}[f] | (4 if p.get("open") == "true" else 0)
    if n.endswith("_fence_gate"): return GATES[n[:-11]], {"south": 0, "west": 1, "north": 2, "east": 3}[f] | (4 if p.get("open") == "true" else 0)
    if n.endswith("_stairs"): return STAIRS.get(n[:-7], 109), {"east": 0, "west": 1, "south": 2, "north": 3}[f] | (4 if p.get("half") == "top" else 0)
    if n.endswith("_slab"):
        b, a = SLABS.get(n[:-5], (44, 0)); t = p.get("type", "bottom")
        return ({44: 43, 158: 157, 182: 181}[b], a) if t == "double" else (b, a | (8 if t == "top" else 0))
    if n.endswith("anvil"): return 145, {"south": 0, "west": 1, "north": 2, "east": 3}[f]
    if n.endswith("_wall"): return 139, WALLS.get(n[:-5], 0)
    if n.endswith(("_coral_block", "_coral", "_coral_fan", "_coral_wall_fan")) or n == "coral_block": return (159, 6) if n.endswith("block") else (0, 0)
    if n in PLAIN: return PLAIN[n]
    UNKNOWN.add(n); return 1, 0

def turned(p, t):
    """the properties after t quarter turns clockwise"""
    if not t or not p: return p
    q = dict(p)
    if p.get("facing") in DIR: q["facing"] = DIR[(DIR.index(p["facing"]) + t) & 3]
    if p.get("axis") in ("x", "z") and t & 1: q["axis"] = "z" if p["axis"] == "x" else "x"
    if any(d in p for d in DIR):
        for i, d in enumerate(DIR): q[DIR[(i + t) & 3]] = p.get(d, "false")
    return q
def spot(x, z, sx, sz, t): return ((x, z), (sz - 1 - z, x), (sx - 1 - x, sz - 1 - z), (z, sx - 1 - x))[t & 3]
def _state(s):
    """'minecraft:oak_stairs[facing=east,half=bottom]' -> name, properties"""
    m = re.fullmatch(r"([\w:]+)(?:\[(.*)\])?", (s or "minecraft:air").strip()); return (m[1], dict(q.split("=") for q in m[2].split(",")) if m[2] else {}) if m else ("minecraft:air", {})

class Piece:
    """size (x, y, z) | blocks {(x, y, z): (id, data)} | marks [(text, x, y, z)] | joints [(x, y, z, direction it looks, pool, type)] | chests [(x, y, z)]"""
    def __init__(self, name, t):
        o = raw(name); sx, sy, sz = o["size"]; self.name, self.turn = name, t; self.size = (sz, sy, sx) if t & 1 else (sx, sy, sz)
        self.blocks, self.marks, self.joints, self.chests = {}, [], [], []
        pal = o.get("palette") or (o.get("palettes") or [[]])[0]; conv = [None if q["Name"].endswith(("jigsaw", "structure_block")) else convert(q["Name"], turned(q.get("Properties") or {}, t)) for q in pal]
        for b in o["blocks"]:
            x, y, z = b["pos"]; x, z = spot(x, z, sx, sz, t); q = pal[b["state"]]; n = q["Name"].split(":")[-1]; c = conv[b["state"]]; nbt = b.get("nbt") or {}
            if n == "structure_block": self.marks.append((nbt.get("metadata") or "", x, y, z)); c = (0, 0)
            elif n == "jigsaw":
                f = turned(q.get("Properties") or {}, t).get("facing", "up"); self.joints.append((x, y, z, f, (nbt.get("target_pool") or "").split(":")[-1], (nbt.get("attachement_type") or "").split(":")[-1].replace("buidling", "building")))
                fn, fp = _state(nbt.get("final_state")); c = convert(fn, turned(fp, t))
            if c is None: continue
            self.blocks[(x, y, z)] = c
            if c[0] in (54, 146): self.chests.append((x, y, z))
def piece(name, turn=0):
    k = (name, turn & 3)
    if k not in _pieces: _pieces[k] = Piece(*k)
    return _pieces[k]

if __name__ == "__main__":
    ns = names(); bad = 0
    for n in ns:
        try: [piece(n, t) for t in range(4)]
        except Exception as e: bad += 1; print("cannot read", n, repr(e))
    print(len(ns), "files,", bad, "unreadable, names without a translation:", sorted(UNKNOWN) or "none")
