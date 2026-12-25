"""Mobs on the buildplate: table of every mob the game has a model for, spawning, movement, combat, capture and placing.
The server decides where mobs are and what they do; the client only draws and animates them.
aux = the number the client uses for the mob item: item "spawn_egg", aux = this (5000+ read from the client's own table at ghidra 0x10988ac..)."""
import interact, stats, json, math, os, random, struct, time

# aux: (identifier, body, attitude, health, damage, style, width, height)
# attitude: passive (runs away when hit) | neutral (fights back) | hostile (goes for the player) | golem (fights hostile mobs)
# style: walk | hop (slimes) | swim | shoot (keeps its distance) | boom (creeper)
D = {
 10: ("minecraft:chicken", "chicken", "passive", 4, 0, "walk"), 11: ("minecraft:cow", "cow", "passive", 10, 0, "walk"),
 12: ("minecraft:pig", "pig", "passive", 10, 0, "walk"), 13: ("minecraft:sheep", "sheep", "passive", 8, 0, "walk"),
 18: ("minecraft:rabbit", "rabbit", "passive", 3, 0, "walk"), 22: ("minecraft:ocelot", "cat", "passive", 10, 0, "walk"),
 30: ("minecraft:parrot", "parrot", "passive", 6, 0, "walk"), 28: ("minecraft:polar_bear", "bear", "neutral", 30, 4, "walk"),
 17: ("minecraft:squid", "squid", "passive", 10, 0, "swim"), 109: ("minecraft:salmon", "fish", "passive", 3, 0, "swim"),
 111: ("minecraft:tropicalfish", "fish", "passive", 3, 0, "swim"),
 32: ("minecraft:zombie", "zombie", "hostile", 20, 2, "walk"), 33: ("minecraft:creeper", "creeper", "hostile", 20, 8, "boom"),
 34: ("minecraft:skeleton", "skeleton", "hostile", 20, 2, "shoot"), 35: ("minecraft:spider", "spider", "hostile", 16, 2, "walk"),
 45: ("minecraft:witch", "witch", "hostile", 26, 3, "shoot"),
 5000: ("genoa:mud_pig", "pig", "passive", 10, 0, "walk"), 5001: ("genoa:cluck_shroom", "chicken", "passive", 4, 0, "walk"),
 5002: ("genoa:moo_bloom", "cow", "passive", 10, 0, "walk"), 5003: ("genoa:horned_sheep", "sheep", "neutral", 8, 3, "walk"),
 5004: ("genoa:jumbo_rabbit", "rabbit", "passive", 10, 0, "walk"), 5005: ("genoa:wooly_cow", "cow", "passive", 10, 0, "walk"),
 5006: ("genoa:bone_spider", "spider", "hostile", 16, 3, "shoot"), 5007: ("genoa:jolly_llama", "llama", "passive", 15, 0, "walk"),
 5008: ("genoa:glow_squid", "squid", "passive", 10, 0, "swim"), 5009: ("genoa:skeleton_wolf", "wolf", "hostile", 20, 3, "walk"),
 5010: ("genoa:moolip", "cow", "passive", 10, 0, "walk"), 5011: ("genoa:furnace_golem", "golem", "golem", 100, 10, "walk"),
 5012: ("genoa:melon_golem", "snowman", "golem", 4, 3, "shoot"), 5013: ("genoa:tropical_slime", "slime", "passive", 16, 0, "hop"),
 5057: ("genoa:viler_witch", "witch", "hostile", 26, 4, "shoot"), 5058: ("genoa:lobber_zombie", "zombie", "hostile", 20, 2, "shoot"),
 5059: ("genoa:bouldering_zombie", "zombie", "hostile", 20, 2, "walk"), 5063: ("genoa:genoa_slime_quarter", "slime_s", "hostile", 1, 1, "hop"),
 5064: ("genoa:genoa_slime_half", "slime_m", "hostile", 4, 2, "hop"), 5065: ("genoa:genoa_slime", "slime", "hostile", 16, 3, "hop"),
}
for _a, _n in zip(range(5014, 5021), ("albino", "ashen", "cream", "cookie", "dairy", "pinto", "sunset")): D[_a] = (f"genoa:{_n}_cow", "cow", "passive", 10, 0, "walk")
for _a, _n in zip(range(5021, 5027), ("mottled", "pale", "piebald", "pink_footed", "sooty", "spotted")): D[_a] = (f"genoa:{_n}_pig", "pig", "passive", 10, 0, "walk")
for _a, _n in zip(range(5028, 5034), ("amber", "bronzed", "gold_crested", "midnight", "skewbald", "stormy")): D[_a] = (f"genoa:{_n}_chicken", "chicken", "passive", 4, 0, "walk")
D[5055] = ("genoa:fancy_chicken", "chicken", "passive", 4, 0, "walk"); D[5034] = ("genoa:umbra_cow", "cow", "passive", 10, 0, "walk")
D[5027] = ("genoa:rainbow_sheep", "sheep", "passive", 8, 0, "walk")
for _a, _n in zip(range(5040, 5046), ("rocky", "flecked", "inky", "patched", "fuzzy", "long_nosed")): D[_a] = (f"genoa:{_n}_sheep", "sheep", "passive", 8, 0, "walk")
for _a, _n in ((5046, "freckled"), (5047, "muddy_foot"), (5049, "vested"), (5050, "harelequin"), (5051, "bold_striped")): D[_a] = (f"genoa:{_n}_rabbit", "rabbit", "passive", 3, 0, "walk")
# 25 Dec: the vanilla mobs. The game's code still has all of them; their looks come from Mojang's 1.14 pack (patch\\make_pack.py). aux = their number in the game's own table (0649b480).
# style fly = moves through the air, float = like fly but shoots from there. Left out: the ender dragon (its body is many parts the server would have to steer).
VANILLA = {
 14: ("wolf", "wolf", "neutral", 8, 4, "walk"), 16: ("mooshroom", "cow", "passive", 10, 0, "walk"), 19: ("bat", "bat", "passive", 6, 0, "fly"), 20: ("iron_golem", "golem", "golem", 100, 10, "walk"),
 21: ("snow_golem", "snowman", "golem", 4, 1, "shoot"), 23: ("horse", "horse", "passive", 20, 0, "walk"), 24: ("donkey", "horse", "passive", 20, 0, "walk"), 25: ("mule", "horse", "passive", 20, 0, "walk"),
 26: ("skeleton_horse", "bonehorse", "passive", 15, 0, "walk"), 27: ("zombie_horse", "deadhorse", "passive", 15, 0, "walk"), 29: ("llama", "llama", "neutral", 20, 1, "shoot"),
 31: ("dolphin", "dolphin", "passive", 10, 0, "swim"), 74: ("turtle", "turtle", "passive", 30, 0, "walk"), 75: ("cat", "cat", "passive", 10, 0, "walk"), 108: ("pufferfish", "fish", "passive", 3, 0, "swim"),
 112: ("cod", "fish", "passive", 3, 0, "swim"), 113: ("panda", "panda", "neutral", 20, 6, "walk"), 115: ("villager_v2", "villager", "passive", 20, 0, "walk"),
 36: ("zombie_pigman", "pigman", "neutral", 20, 5, "walk"), 38: ("enderman", "enderman", "neutral", 40, 7, "walk"), 39: ("silverfish", "bug", "hostile", 8, 1, "walk"), 40: ("cave_spider", "cavespider", "hostile", 12, 2, "walk"),
 41: ("ghast", "ghast", "hostile", 10, 6, "float"), 42: ("magma_cube", "magma", "hostile", 16, 4, "hop"), 43: ("blaze", "blaze", "hostile", 20, 5, "float"), 44: ("zombie_villager", "zombie", "hostile", 20, 3, "walk"),
 46: ("stray", "skeleton", "hostile", 20, 2, "shoot"), 47: ("husk", "zombie", "hostile", 20, 3, "walk"), 48: ("wither_skeleton", "witherskeleton", "hostile", 20, 6, "walk"),
 49: ("guardian", "guardian", "passive", 30, 0, "swim"), 50: ("elder_guardian", "elder", "passive", 80, 0, "swim"), 52: ("wither", "wither", "hostile", 150, 8, "float"), 54: ("shulker", "shulker", "hostile", 30, 4, "still"),
 55: ("endermite", "bug", "hostile", 8, 2, "walk"), 57: ("vindicator", "vindicator", "hostile", 24, 9, "walk"), 58: ("phantom", "phantom", "hostile", 20, 4, "fly"), 59: ("ravager", "ravager", "hostile", 100, 12, "walk"),
 104: ("evocation_illager", "evoker", "hostile", 24, 4, "walk"), 105: ("vex", "vex", "hostile", 14, 5, "fly"), 110: ("drowned", "zombie", "hostile", 20, 3, "walk"), 114: ("pillager", "pillager", "hostile", 24, 3, "shoot")}
def _pack():
    """without the bigger pack these mobs have no looks and could take the game down with them"""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "responses", "genoasvc", "GET_api_v1.1_resourcepacks_2020.1217.02_default.json"), encoding="utf-8") as fh: return json.load(fh)["result"][0]["resourcePackVersion"] != "2020.1214.4"
    except (OSError, ValueError, KeyError, IndexError): return False
if os.environ.get("MCE_VANILLA_MOBS", "1") != "0" and _pack(): D.update({a: ("minecraft:" + v[0], *v[1:]) for a, v in VANILLA.items()})
BY_ID = {v[0]: a for a, v in D.items()}
def item_key(aux): return f"spawn_egg:{aux}"

# body -> (width, height, drops [(item, min, max)])
BODY = {
 "chicken": (0.6, 0.8, [("chicken", 1, 1), ("feather", 0, 2)]), "cow": (0.9, 1.3, [("beef", 1, 3), ("leather", 0, 2)]), "pig": (0.9, 0.9, [("porkchop", 1, 3)]),
 "sheep": (0.9, 1.3, [("muttonraw", 1, 2), ("wool", 1, 1)]), "rabbit": (0.67, 0.67, [("rabbit", 0, 1), ("rabbit_hide", 0, 1)]), "cat": (0.6, 0.7, []),
 "parrot": (0.5, 1.0, [("feather", 1, 2)]), "bear": (1.3, 1.4, [("fish", 0, 2)]), "squid": (0.95, 0.95, [("dye", 1, 3)]), "fish": (0.5, 0.4, [("salmon", 1, 1)]),
 "llama": (0.9, 1.87, [("leather", 0, 2)]), "zombie": (0.6, 1.9, [("rotten_flesh", 0, 2)]), "creeper": (0.6, 1.8, [("gunpowder", 0, 2)]),
 "skeleton": (0.6, 1.9, [("bone", 0, 2), ("arrow", 0, 2)]), "spider": (1.4, 0.9, [("string", 0, 2), ("spider_eye", 0, 1)]),
 "witch": (0.6, 1.9, [("redstone", 0, 2), ("sugar", 0, 2), ("stick", 0, 2)]), "wolf": (0.6, 0.8, [("bone", 0, 2)]),
 "golem": (1.4, 2.9, [("iron_ingot", 3, 5)]), "snowman": (0.4, 1.8, [("snowball", 0, 8), ("melon", 0, 2)]),
 "slime": (2.0, 2.0, []), "slime_m": (1.0, 1.0, []), "slime_s": (0.5, 0.5, [("slime_ball", 0, 2)]),
 "bat": (0.5, 0.9, []), "horse": (1.4, 1.6, [("leather", 0, 2)]), "bonehorse": (1.4, 1.6, [("bone", 0, 2)]), "deadhorse": (1.4, 1.6, [("rotten_flesh", 0, 2)]), "dolphin": (0.9, 0.6, [("fish", 0, 1)]),
 "turtle": (1.2, 0.4, []), "panda": (1.7, 1.5, [("bamboo", 1, 1)]), "villager": (0.6, 1.9, []), "pigman": (0.6, 1.9, [("rotten_flesh", 0, 1), ("gold_nugget", 0, 1)]), "enderman": (0.6, 2.9, [("ender_pearl", 0, 1)]),
 "bug": (0.4, 0.3, []), "cavespider": (0.7, 0.5, [("string", 0, 2), ("spider_eye", 0, 1)]), "ghast": (4.0, 4.0, [("ghast_tear", 0, 1), ("gunpowder", 0, 2)]), "magma": (1.0, 1.0, [("magma_cream", 0, 1)]),
 "blaze": (0.5, 1.8, [("blaze_rod", 0, 1)]), "witherskeleton": (0.72, 2.0, [("coal", 0, 1), ("bone", 0, 2)]), "guardian": (0.85, 0.85, [("prismarine_shard", 0, 2), ("fish", 0, 1)]),
 "elder": (1.99, 1.99, [("prismarine_shard", 0, 2), ("sponge:1", 1, 1)]), "wither": (1.0, 3.0, [("netherStar", 1, 1)]), "shulker": (1.0, 1.0, []), "vindicator": (0.6, 1.9, [("emerald", 0, 1)]),
 "phantom": (0.9, 0.5, [("phantom_membrane", 0, 1)]), "ravager": (1.9, 1.2, [("saddle", 1, 1)]), "evoker": (0.6, 1.9, [("emerald", 1, 2)]), "vex": (0.4, 0.8, []), "pillager": (0.6, 1.9, [("arrow", 0, 2)]),
}
SPLIT = {5065: 5064, 5064: 5063}                 # a big slime splits into two smaller ones
SHOTS = {5006: "genoa:bone_shard", 5012: "genoa:melon_seed_projectile", 5058: "genoa:rotten_flesh_projectile", 34: "minecraft:arrow",
         45: "minecraft:splash_potion", 5057: "minecraft:splash_potion", 21: "minecraft:snowball", 29: "minecraft:llama_spit", 41: "minecraft:fireball", 43: "minecraft:small_fireball",
         46: "minecraft:arrow", 52: "minecraft:wither_skull", 54: "minecraft:shulker_bullet", 114: "minecraft:arrow"}
# full type numbers the game uses for the vanilla ones (sent in the player-hurt packet)
FULL_TYPE = {32: 199456, 33: 2849, 34: 1116962, 35: 264995, 45: 2861, 28: 4892,
             14: 0x530e, 20: 0x314, 21: 0x315, 29: 0x131d, 36: 0x10b24, 38: 0xb26, 39: 0x40b27, 40: 0x40b28, 41: 0xb29, 42: 0xb2a, 43: 0xb2b, 44: 0x30b2c, 46: 0x110b2e, 47: 0x30b2f, 48: 0x110b30, 52: 0x10b34,
             54: 0xb36, 55: 0x40b37, 57: 0xb39, 58: 0x10b3a, 59: 0xb3b, 104: 0xb68, 105: 0xb69, 110: 0x30b6e, 113: 0x1371, 114: 0xb72}

# 25 Dec: what only these drop, on top of what their kind drops
ALSO = {5000: [("mud", 1, 3)], 5027: [("rainbow_wool", 1, 2)], 5010: [("flower_pink_daisy", 0, 2)], 5008: [("sea_pickle", 0, 1)], 74: [("turtle_egg", 0, 1)], 108: [("coral:4", 0, 1)], 31: [("coral", 0, 1)], 112: [("coral:2", 0, 1)], 49: [("coral_block:1", 0, 2)], 50: [("coral_block:3", 1, 3)]}
COMMON = [10, 11, 12, 13, 18] * 3 + list(range(5014, 5035)) + [5040, 5041, 5042, 5043, 5044, 5045, 5046, 5047, 5049, 5050, 5051, 5055]
HOMES = {"snowy": [21], "taiga": [14, 14], "jungle": [113, 30], "swamp": [], "desert": [29], "mesa": [24], "savanna": [23, 24, 29], "mushroom": [16, 16], "flowers": [23], "island": [31, 74, 112], "mountains": [29, 25], "caverns": [19, 19, 19]}
RARE = [5000, 5001, 5002, 5003, 5004, 5005, 5007, 5010, 30, 22]
# which animals belong where (plate style of worldgen2.py -> mob numbers); every third one still comes from the general list
AT_HOME = {"snowy": [28, 5005, 5047, 18, 5042], "taiga": [18, 5051, 5004, 5005], "jungle": [30, 30, 22, 5026, 10], "swamp": [5000, 5013, 5013, 5034], "desert": [18, 5046, 5003, 5007],
           "mesa": [5007, 5003, 5040, 18], "savanna": [5007, 5020, 11, 13], "mushroom": [5001, 5001, 5002, 5010], "flowers": [5002, 5010, 5027, 5004], "island": [5008, 17, 30, 10],
           "mountains": [5003, 5040, 5007, 13], "darkforest": [5001, 5033, 5031, 12], "caverns": [5040, 5025, 5031]}
HOSTILE_AT = {"swamp": [5065, 45, 5057, 32], "caverns": [35, 5006, 5059, 33, 34], "darkforest": [5009, 35, 32, 34], "snowy": [34, 34, 5009], "mushroom": []}
HOSTILE = {"overworld": [32, 32, 32, 34, 34, 35, 35, 33, 5058, 5059, 5006, 5009, 5065], "nether": [34, 5006, 5009, 5058, 5065], "end": [5006, 5009]}

if 14 in D:
    for _s, _l in HOMES.items(): AT_HOME.setdefault(_s, []).extend(_l)
    RARE += [23, 24, 75, 14, 115, 20]
    for _s, _l in {"swamp": [110], "caverns": [40, 39, 19], "darkforest": [57, 114, 58], "snowy": [46, 46], "desert": [47, 47, 32, 34], "mesa": [47, 35, 34]}.items(): HOSTILE_AT.setdefault(_s, []).extend(_l)
    HOSTILE["overworld"] += [44, 38, 114, 58]; HOSTILE["nether"] += [43, 43, 42, 42, 36, 36, 48, 48, 41]; HOSTILE["end"] += [38, 38, 38, 38, 55, 54]
SOFT = {0, 6, 27, 28, 31, 32, 37, 38, 39, 40, 50, 55, 59, 66, 69, 75, 76, 77, 78, 83, 106, 143, 171, 175}   # a mob can stand inside these
import newblocks; SOFT |= newblocks.PLANTS | newblocks.PLATES | newblocks.BUTTONS | {newblocks.IDS.get("rainbow_carpet", 171)}
WATER = {8, 9}
BAD = {8, 9, 10, 11, 17, 18, 51, 81, 161, 162}   # never step onto these
DAMAGE = {}                                      # Bedrock attack damage by legacy item id (wood, stone, iron, gold, diamond); anything else = 1
for _ids, _dmg in (((268, 272, 267, 283, 276), (5, 6, 7, 5, 8)), ((269, 273, 256, 284, 277), (2, 3, 4, 2, 5)),
                   ((270, 274, 257, 285, 278), (3, 4, 5, 3, 6)), ((271, 275, 258, 286, 279), (4, 5, 6, 4, 7))): DAMAGE.update(zip(_ids, _dmg))
HAND_TOOLS = {2258, 2259, 2261}                  # the game's own pickup / interact / punch tools
HIT_COOLDOWN, HURT, DEATH = 0.5, 2, 3            # seconds between hits (vanilla 10 ticks); ActorEvent ids
META = True
HOSTILES = os.environ.get("BEDROCK_HOSTILES", "1") != "0"
# what a look, a hit or an arrow passes besides SOFT and water: lava, webs, fire, signs, ladders, rails, plates, crops, pots, repeaters
THIN = {10, 11, 30, 51, 63, 65, 68, 70, 72, 93, 94, 104, 105, 115, 126, 131, 132, 140, 141, 142, 147, 148, 149, 150, 244}
SLABS = {44, 158, 182}                           # only half of the cell is solid
REACH = float(os.environ.get("BEDROCK_MOB_REACH", "4"))        # blocks: melee mobs hit you from this close
SIGHT = float(os.environ.get("BEDROCK_MOB_SIGHT", "16"))       # blocks: hostile mobs notice you from this far
LEASH = float(os.environ.get("BEDROCK_MOB_LEASH", "3"))        # blocks: step further than this outside the plate and mobs lose you
WALK, CHASE = 0.7, 1.8
# Projectiles, in the game's own units: blocks per tick (20 ticks a second), gravity per tick, speed kept per tick.
# Arrow and potion = vanilla numbers. For the three Minecraft Earth ones we do not have the original server file, so they use the defaults the game's projectile
# component falls back to (0375d4c8: power 1.3, gravity 0.05, inertia 0.99); the lobber is slower on purpose so that it really lobs.
# spread = how badly it aims (vanilla: 0.0075 x this, skeleton on normal = 6). wind = seconds between the start of the mob's shooting animation and the shot
# (read from the animation files: that is when the head snaps forward / the arm comes down). var = what the real game sets on the mob for it (0408a4a0, 0408a238).
SHOT = {"minecraft:arrow":               dict(power=1.6,  grav=0.05, keep=0.99, spread=6, every=(2.0, 3.0)),
        "minecraft:splash_potion":       dict(power=0.75, grav=0.05, keep=0.99, spread=4, every=(3.0, 4.0)),
        "genoa:bone_shard":              dict(power=1.3,  grav=0.05, keep=0.99, spread=4, every=(3.0, 4.5)),
        "genoa:melon_seed_projectile":   dict(power=1.3,  grav=0.05, keep=0.99, spread=4, every=(1.5, 2.5)),
        "genoa:rotten_flesh_projectile": dict(power=0.8,  grav=0.05, keep=0.99, spread=4, every=(3.0, 4.0)),
        "minecraft:snowball":            dict(power=1.5,  grav=0.03, keep=0.99, spread=6, every=(1.0, 1.5)),
        "minecraft:llama_spit":          dict(power=1.5,  grav=0.06, keep=0.99, spread=6, every=(2.0, 3.0)),
        "minecraft:small_fireball":      dict(power=0.9,  grav=0.0,  keep=1.0,  spread=5, every=(1.5, 4.0)),        # these four fly straight
        "minecraft:fireball":            dict(power=0.7,  grav=0.0,  keep=1.0,  spread=3, every=(3.0, 5.0)),
        "minecraft:wither_skull":        dict(power=0.9,  grav=0.0,  keep=1.0,  spread=3, every=(2.0, 3.0)),
        "minecraft:shulker_bullet":      dict(power=0.4,  grav=0.0,  keep=1.0,  spread=1, every=(3.0, 5.0))}
WIND = {5006: 1.17, 5058: 0.42, 5057: 1.15}
TICK, AHEAD = 0.05, 3                            # the client spreads every position packet over 3 ticks (033a1128 -> steps = 3, 037b6f20 moves 1/3, 1/2, 1/1 of the rest)
ARROW_STAYS = 8.0                                # seconds an arrow sticks in a block
def aim(dist, dy, sh):
    """angle (radians) that makes the shot come down on something dist away and dy higher; same low arc as the game (037e0bb8), 45 degrees when it is out of reach"""
    def height(a):
        x = y = 0.0; vx, vy = math.cos(a) * sh["power"], math.sin(a) * sh["power"]
        for _ in range(200):
            if vx <= 1e-6: break
            if x + vx >= dist: return y + vy * (dist - x) / vx
            x, y = x + vx, y + vy; vx, vy = vx * sh["keep"], vy * sh["keep"] - sh["grav"]
        return -1e9
    a0 = math.atan2(dy, max(dist, 0.01)); prev = a0 - 0.02
    if height(prev) > dy: return prev
    for i in range(1, 200):
        a = a0 - 0.02 + i * 0.01
        if a > math.pi / 4 and a > a0 + 0.3: break
        if height(a) >= dy:
            lo, hi = a - 0.01, a
            for _ in range(12):
                mid = (lo + hi) / 2
                if height(mid) >= dy: hi = mid
                else: lo = mid
            return hi
    return None
def lob(dist, dy, sh):
    """(angle, numbers) for a shot that really gets there: a target out of reach (you stand well above the plate) is thrown at harder, up to arrow strength"""
    while True:
        a = aim(dist, dy, sh)
        if a is not None: return a, sh
        if sh["power"] >= 1.6: return max(math.pi / 4, math.atan2(dy, max(dist, 0.01))), sh
        sh = dict(sh, power=round(sh["power"] + 0.1, 2))
HELD = {34: 261, 46: 261, 48: 272, 36: 283, 57: 258} if os.environ.get("BEDROCK_MOB_HELD", "1") != "0" else {}      # mob number -> item in its hand (skeleton: bow)

def uv(v):
    out = bytearray()
    while True:
        b = v & 0x7f; v >>= 7
        out.append(b | (0x80 if v else 0))
        if not v: return bytes(out)
def sv(v): return uv((v << 1) ^ (v >> 63))
def f(*a): return struct.pack("<%df" % len(a), *a)
def pk_add(eid, ident, x, y, z, yaw, w, h, pitch=0.0):
    b = b"\x0d" + sv(eid) + uv(eid) + uv(len(ident)) + ident.encode() + f(x, y, z) + f(0, 0, 0) + f(pitch, yaw, yaw) + uv(0)
    if META: b += uv(3) + uv(38) + uv(3) + f(1.0) + uv(53) + uv(3) + f(w) + uv(54) + uv(3) + f(h)
    else: b += uv(0)
    return b + uv(0)
# AvailableActorIdentifiers 0x77. The client makes a mob only if its name is in its own table (035b04f0: unknown name -> nothing, no error). The vanilla names are
# built in; every genoa: name has to be added with this packet (030dc7fc -> 035b1f7c). bid = the vanilla mob whose class it uses, the looks come from the pack.
# Read by 0335e2ec / 035ba580: NBT {idlist: [{rid int, id, bid, hasspawnegg, summonable, experimental}]}, strings with varint length, ints zigzag.
BASE = {"golem": "iron_golem", "snowman": "snow_golem", "slime_m": "slime", "slime_s": "slime"}
ACTOR_LIST = os.environ.get("BEDROCK_ACTOR_LIST", "1") != "0"
def pk_actor_list():
    st = lambda t: uv(len(t)) + t.encode(); tag = lambda k, n: bytes([k]) + st(n)
    names = {v[0]: ("" if v[0].startswith("minecraft:") else "minecraft:" + BASE.get(v[1], v[1]), 1) for v in D.values()}
    for shot in SHOTS.values(): names.setdefault(shot, ("" if shot.startswith("minecraft:") else "minecraft:snowball", 0))
    items = sorted(names.items(), key=lambda q: not q[0].startswith("minecraft:"))
    b = b"\x77" + tag(10, "") + tag(9, "idlist") + b"\x0a" + sv(len(items))
    for i, (ident, (base, egg)) in enumerate(items, 1):
        b += tag(3, "rid") + sv(i) + tag(8, "id") + st(ident) + tag(8, "bid") + st(base) + tag(1, "hasspawnegg") + bytes([egg]) + tag(1, "summonable") + b"\x01" + tag(1, "experimental") + b"\x00\x00"
    return b + b"\x00", len(items)
def pk_move(eid, x, y, z, yaw, pitch=0.0):
    a = int(yaw % 360 * 256 / 360) & 0xff
    return b"\x12" + uv(eid) + b"\x01" + f(x, y, z) + bytes([int(pitch % 360 * 256 / 360) & 0xff, a, a])
def pk_molang(eid, **kv): return uv(145) + uv(eid) + uv(len(kv)) + b"".join(uv(len(k) + 9) + b"variable." + k.encode() + f(v) for k, v in kv.items())
def pk_target(eid, target): return b"\x27" + uv(eid) + uv(1) + uv(6) + uv(7) + sv(target)      # actor data 6 = who it is after; query.has_target reads it (034d2b04) and raises the bow / the zombie arms
def pk_sound(n, x, y, z, ident=""): return b"\x7b" + uv(n) + f(x, y, z) + sv(-1) + uv(len(ident)) + ident.encode() + b"\x00\x00"      # read 015cacf0
S_BOW, S_THROW, S_BOWHIT, S_GLASS_FX = 21, 40, 63, 2002
def pk_shot(eid, ident, p, v, yaw, pitch):
    """like pk_add but with a speed; a projectile's angles are atan2(vx, vz) and atan2(vy, flat) (041160d8, 037e2f18), NOT the mob convention"""
    return b"\x0d" + sv(eid) + uv(eid) + uv(len(ident)) + ident.encode() + f(*p) + f(*v) + f(pitch, yaw, yaw) + uv(0) + (uv(3) + uv(38) + uv(3) + f(1.0) + uv(53) + uv(3) + f(0.25) + uv(54) + uv(3) + f(0.25) if META else uv(0)) + uv(0)
def pk_fly(eid, p, yaw, pitch, landed=False):
    b = lambda d: int(round(d % 360 * 256 / 360)) & 0xff
    return b"\x12" + uv(eid) + (b"\x01" if landed else b"\x00") + f(*p) + bytes([b(pitch), b(yaw), b(yaw)])
def pk_remove(eid): return b"\x0e" + sv(eid)
def yaw_to(dx, dz): return math.degrees(math.atan2(-dx, dz))

class Mobs:
    def __init__(self, send, log, world, height, event=None, drop=None, player=None, hurt_player=None, give=None, hold=None, effect=None, mods=None):
        """event(eid, id) -> packet; drop(name, count, cell); player() -> (x,y,z) or None; hurt_player(type, damage, pos, cause); give(item key) -> bool"""
        self.send, self.log, self.world, self.H = send, log, world, height
        self.event, self.drop, self.player, self.hurt_player, self.give, self.hold = event, drop, player, hurt_player, give, hold
        self.effect, self.mods, self.victim = effect, mods, None          # victim = where the last hit on a player landed: the player closest to it was meant
        self.live, self.shots, self.next = {}, {}, 6000
        self.kind, self.path, self.start_at, self.last, self.calm = "overworld", None, None, 0.0, 0.0
        self.next_spawn = {"passive": 0.0, "hostile": 0.0}; self.saved = 0.0

    # ---- session ----
    def open(self, kind, path): self.reset(); self.kind, self.path = kind, path
    def reset(self):
        if self.live: self.save()
        self.live, self.shots, self.start_at, self.last = {}, {}, None, 0.0        # last = 0: nothing runs until the next schedule()
    def schedule(self, delay=3.0): self.live, self.shots, self.start_at, self.last = {}, {}, time.time() + delay, 0.0
    def save(self):
        if not self.path: return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            d = [[m["aux"], round(m["x"], 2), round(m["y"], 2), round(m["z"], 2), m["hp"], m["own"]] for m in self.live.values() if not m["dead"]]
            with open(self.path + ".tmp", "w") as fh: json.dump(d, fh)
            os.replace(self.path + ".tmp", self.path)
        except OSError as e: self.log(f"   mobs not saved: {e!r}")

    # ---- world queries ----
    def inside(self, x, z):
        px, pz, size = self.world().plate
        return px + 0.3 <= x < px + size - 0.3 and pz + 0.3 <= z < pz + size - 0.3
    def block(self, x, y, z):
        w = self.world(); y = math.floor(y)
        return w.get_block(math.floor(x), y, math.floor(z)) if w.y0 <= y < self.H else 0
    def stands(self, x, y, z):
        y = math.floor(y); b = self.block(x, y - 1, z)
        return y - 1 >= self.world().y0 and y + 1 < self.H and b not in SOFT and b not in BAD and self.block(x, y, z) in SOFT and self.block(x, y + 1, z) in SOFT
    def step_y(self, x, y, z):
        """height a walking mob at height y gets when it steps to x,z: one block up at most, three down; None = cannot go there"""
        if not self.inside(x, z): return None
        y = math.floor(y + 0.01)
        for c in (y, y + 1, y - 1, y - 2, y - 3):
            if self.stands(x, c, z): return c
        return None
    def random_spot(self):
        w = self.world(); px, pz, size = w.plate
        for _ in range(80):
            x, z = px + random.uniform(0.5, size - 0.5), pz + random.uniform(0.5, size - 0.5)
            ys = [y for y in range(w.y0 + 1, self.H - 1) if self.stands(x, y, z)]
            if ys: return x, (ys[-1] if self.kind != "nether" and random.random() < 0.9 else random.choice(ys)), z      # mostly on the surface, sometimes in a cave
        return None

    def water_spot(self):
        """swimmers only appear in water that is at least two blocks deep"""
        w = self.world(); px, pz, size = w.plate
        for _ in range(80):
            x, z = px + random.uniform(1, size - 1), pz + random.uniform(1, size - 1)
            ys = [y for y in range(w.y0 + 1, self.H - 1) if self.block(x, y, z) in WATER and self.block(x, y + 1, z) in WATER]
            if ys: return x, random.choice(ys), z
        return None

    # ---- adding ----
    def spawn(self, aux, x, y, z, hp=None, own=False):
        ident, body, _, maxhp, _, _ = D[aux]; w, h, _ = BODY[body]; now = time.time()
        if self.mods and self.mods.fire("mob_spawn", type=ident, pos=(x, y, z), placed=own, returning=hp is not None).cancelled: return None
        eid = self.next; self.next += 1
        self.live[eid] = {"aux": aux, "x": x, "y": float(y), "z": z, "yaw": random.uniform(0, 360), "goal": None, "wait": now + random.uniform(1, 4), "hp": hp or maxhp,
                          "hit": 0.0, "panic": 0.0, "dead": None, "queued": None, "angry": 0.0, "atk": now + 3.0, "fuse": None, "own": own}
        self.send(pk_add(eid, ident, x, y, z, self.live[eid]["yaw"], w, h))
        if aux in HELD and self.hold: self.send(self.hold(eid, HELD[aux]))
        self.log(f"   MOB {eid} {ident} at ({x:.1f},{y},{z:.1f})")
        return eid
    def show(self, send):
        """for somebody who comes in later: the names and every mob that is there"""
        if ACTOR_LIST: send(pk_actor_list()[0])
        for eid, m in self.live.items():
            ident, body = D[m["aux"]][:2]; w, h, _ = BODY[body]; send(pk_add(eid, ident, m["x"], m["y"], m["z"], m["yaw"], w, h))
            if m["aux"] in HELD and self.hold: send(self.hold(eid, HELD[m["aux"]]))
    def place(self, aux, x, y, z):
        """from the inventory, into the cell x,y,z"""
        if aux not in D or self.block(x, y, z) not in SOFT | WATER: return False
        if self.spawn(aux, x + 0.5, y, z + 0.5, own=True) is None: return False
        stats.add("place_mob", item_key(aux)); self.save(); return True
    def pick(self, what):
        st = getattr(self.world(), "style", None)
        if what == "hostile": return random.choice(HOSTILE_AT.get(st) or HOSTILE[self.kind])
        if st in AT_HOME and random.random() < 0.67: return random.choice(AT_HOME[st])
        return random.choice(RARE if random.random() < 0.2 else COMMON)
    def populate(self):
        """natural spawning: keeps the plate at a number of animals and hostile mobs that fits its size"""
        now, size = time.time(), self.world().plate[2]
        if getattr(self.world(), "adv", None): return                # an adventure has its own guards (advgen.py) and no new ones: once it is cleared it is yours to look around in
        cap = {"passive": max(1, min(12, size * size // 64)) if self.kind == "overworld" else 0, "hostile": min(4, size * size // 256) if HOSTILES and getattr(self.world(), "style", None) != "mushroom" else 0}      # no monsters on mushroom islands, as in the real game
        have = {"passive": 0, "hostile": 0}
        for m in self.live.values(): have["hostile" if D[m["aux"]][2] == "hostile" else "passive"] += 1
        for what, wait in (("passive", 90), ("hostile", 45)):
            if have[what] >= cap[what] or now < self.next_spawn[what]: continue
            self.next_spawn[what] = now + wait
            for _ in range(cap[what] - have[what] if have[what] == 0 and what == "passive" else 1):
                aux = self.pick(what); spot = self.water_spot() if D[aux][5] == "swim" else self.random_spot()
                if spot: self.spawn(aux, *spot)

    # ---- every tick ----
    def tick(self):
        now = time.time()
        if self.start_at and now >= self.start_at:
            self.start_at, self.last, self.saved = None, now, now
            self.next_spawn = {"passive": now, "hostile": now + 5}
            if ACTOR_LIST: b, n = pk_actor_list(); self.send(b); self.log(f"   MOB LIST sent: {n} names, so the game can make the Minecraft Earth mobs")
            try:
                with open(self.path) as fh: old = json.load(fh)
            except (OSError, TypeError, ValueError): old = []
            for aux, x, y, z, hp, own in old:
                if aux in D and (HOSTILES or own or D[aux][2] != "hostile"): self.spawn(aux, x, y, z, hp, own)
            self.log(f"   MOBS {len(self.live)} from the last visit")
        if self.start_at or not self.path or not self.last: return
        if self.shots:
            out = []; self.fly(now, out)
            if out: self.send(*out)
        if now - self.last < 0.1: return
        dt, self.last = min(now - self.last, 0.3), now
        self.populate()
        if now - self.saved > 5: self.saved = now; self.save()
        out = []
        for eid, m in list(self.live.items()):
            if m["dead"]:
                if now >= m["dead"]: del self.live[eid]; out.append(pk_remove(eid))
                continue
            if m["queued"] and now - m["hit"] >= HIT_COOLDOWN:          # a tap that came too soon after the last hit counts now
                q, m["queued"] = m["queued"], None; self.hurt(eid, m, *q)
                if m["dead"]: continue
            style = D[m["aux"]][5]
            if style == "swim": self.swim(eid, m, now, dt, out); continue
            if style in ("fly", "float"): self.air(eid, m, now, dt, out); continue
            if self.fall(eid, m, dt, out): continue
            tgt = self.target(eid, m, now); after = 0 if not tgt else (1 if tgt[0] == "player" else tgt[0])
            if after != m.get("after", 0): m["after"] = after; out.append(pk_target(eid, after))
            if not tgt and m.get("wind"): m["wind"] = None; out.append(pk_molang(eid, shots_preparing=0.0, start_shooting_animation=0.0, cast_preparing=0.0))
            if tgt: self.fight(eid, m, tgt, now, dt, out)
            else:
                m["fuse"] = None
                if style != "still": self.wander(eid, m, now, dt, out)
        if out: self.send(*out)

    def fall(self, eid, m, dt, out):
        y = math.floor(m["y"] + 0.01)
        if self.block(m["x"], y - 1, m["z"]) not in SOFT or y - 1 < self.world().y0: return False
        m["y"] -= 8 * dt
        lo = math.floor(m["y"])
        if self.block(m["x"], lo, m["z"]) not in SOFT: m["y"] = float(lo + 1)
        if m["y"] <= self.world().y0: m["y"] = float(self.world().y0)
        out.append(pk_move(eid, m["x"], m["y"], m["z"], m["yaw"])); return True
    def walk(self, eid, m, gx, gz, speed, dt, out):
        """one step towards gx,gz; True while it is still moving"""
        dx, dz = gx - m["x"], gz - m["z"]; d = math.hypot(dx, dz); step = speed * dt
        if d <= step: return False
        for turn in (0, 40, -40, 80, -80):                      # blocked: try to go around
            c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
            ux, uz = (dx * c - dz * s) / d, (dx * s + dz * c) / d
            ny = self.step_y(m["x"] + ux * step, m["y"], m["z"] + uz * step)
            if ny is None: continue
            m["x"], m["y"], m["z"], m["yaw"] = m["x"] + ux * step, float(ny), m["z"] + uz * step, yaw_to(ux, uz)
            hop = 0.7 * abs(math.sin(time.time() * 5)) if D[m["aux"]][5] == "hop" else 0.0
            out.append(pk_move(eid, m["x"], m["y"] + hop, m["z"], m["yaw"])); return True
        return False
    def wander(self, eid, m, now, dt, out):
        panic = now < m["panic"]
        if m["goal"] is None:
            if now < m["wait"] and not panic: return
            m["goal"] = (m["x"] + random.uniform(-5, 5), m["z"] + random.uniform(-5, 5), now + 6)
        if now > m["goal"][2] or not self.walk(eid, m, m["goal"][0], m["goal"][1], WALK * (2.5 if panic else 1), dt, out):
            m["goal"], m["wait"] = None, now + (0 if panic else random.uniform(1, 6))
    def swim(self, eid, m, now, dt, out):
        if self.block(m["x"], m["y"], m["z"]) not in WATER: self.fall(eid, m, dt, out); return
        if m["goal"] is None or now > m["goal"][3]: m["goal"] = (random.uniform(-1, 1), random.uniform(-0.3, 0.3), random.uniform(-1, 1), now + random.uniform(1, 4))
        gx, gy, gz, _ = m["goal"]; nx, ny, nz = m["x"] + gx * dt, m["y"] + gy * dt, m["z"] + gz * dt
        if not self.inside(nx, nz) or self.block(nx, ny, nz) not in WATER: m["goal"] = None; return
        m["x"], m["y"], m["z"], m["yaw"] = nx, ny, nz, yaw_to(gx, gz); out.append(pk_move(eid, nx, ny, nz, m["yaw"]))

    def air(self, eid, m, now, dt, out):
        """flying mobs: drift around a few blocks above the ground; the ones that hit come down to you, the ones that shoot stay up"""
        aux = m["aux"]; _, body, _, _, dmg, style = D[aux]; w, h, _ = BODY[body]; tgt = self.target(eid, m, now); after = 0 if not tgt else (1 if tgt[0] == "player" else tgt[0])
        if after != m.get("after", 0): m["after"] = after; out.append(pk_target(eid, after))
        mid = (m["x"], m["y"] + h * 0.6, m["z"]); speed = 1.6
        if tgt and style == "float":
            if now >= m["atk"]:
                m["atk"] = now + (random.uniform(*SHOT[SHOTS[aux]]["every"]) if self.sees(mid, tgt[1]) else 0.5)
                if self.sees(mid, tgt[1]): self.log(f"   MOB {eid} {D[aux][0]} shoots"); self.shoot(now, eid, aux, dmg, tgt[0], mid, (tgt[1][0], tgt[1][1] - (0.35 if tgt[0] == "player" else 0), tgt[1][2]), out)
        elif tgt:
            d = math.dist(tgt[1], mid); speed = 3.5
            if d <= min(REACH, 2.5) and now >= m["atk"] and self.sees(mid, tgt[1]): m["atk"], m["goal"] = now + 2.0, None; out.append(self.event(eid, 4)); self.strike(tgt[0], aux, dmg, (m["x"], m["y"], m["z"]), 2)
            elif now >= m["atk"] - 0.8: m["goal"] = (tgt[1][0], tgt[1][1] - h * 0.6, tgt[1][2], now + 0.5)
        if m["goal"] is None or now > m["goal"][3] or math.dist(m["goal"][:3], (m["x"], m["y"], m["z"])) < 0.3:
            wd = self.world(); px, pz, size = wd.plate; r = min(1.0 + w / 2, size / 2); gx, gz = px + random.uniform(r, size - r), pz + random.uniform(r, size - r)
            top = next((y + 1 for y in range(self.H - 1, wd.y0 - 1, -1) if self.block(gx, y, gz) not in SOFT), wd.y0 + 1); m["goal"] = (gx, min(self.H - h - 1, top + random.uniform(1.5, 5)), gz, now + random.uniform(3, 7))
        d = [m["goal"][k] - m[c] for k, c in enumerate("xyz")]; n = max(math.hypot(*d), 0.01); step = min(speed * dt, n); q = [m[c] + d[k] / n * step for k, c in enumerate("xyz")]
        if not all(self.clear(q[0], q[1] + k, q[2]) for k in (0.1, h * 0.9)): m["goal"] = None; q = [m["x"], m["y"] + (0.6 * dt if self.clear(m["x"], m["y"] + h + 0.3, m["z"]) else 0), m["z"]]
        yaw = yaw_to(tgt[1][0] - m["x"], tgt[1][2] - m["z"]) if tgt else yaw_to(d[0], d[2]) if math.hypot(d[0], d[2]) > 0.2 else m["yaw"]
        m["x"], m["y"], m["z"] = q; m["yaw"] = yaw; out.append(pk_move(eid, *q, yaw))

    # ---- fighting ----
    def target(self, eid, m, now):
        """who this mob is after: ("player", position) | (mob id, position) | None"""
        mood = D[m["aux"]][2]
        if mood == "golem":
            near = [(math.dist((m["x"], m["y"], m["z"]), (o["x"], o["y"], o["z"])), k) for k, o in self.live.items() if D[o["aux"]][2] == "hostile" and not o["dead"]]
            if near and min(near)[0] < 14: o = self.live[min(near)[1]]; return min(near)[1], (o["x"], o["y"] + 1, o["z"])
        if mood == "passive" or (mood == "hostile" and now < self.calm) or (mood in ("neutral", "golem") and now > m["angry"]): return None
        p = self.player((m["x"], m["y"], m["z"])) if self.player else None
        if not p or not self.near_plate(p) or math.dist(p, (m["x"], m["y"], m["z"])) >= SIGHT: return None
        return ("player", p)
    def near_plate(self, p):
        px, pz, size = self.world().plate
        return px - LEASH <= p[0] <= px + size + LEASH and pz - LEASH <= p[2] <= pz + size + LEASH
    def meta(self, x, y, z):
        return self.world().get_meta(x, y, z)
    def clear(self, x, y, z):
        """can a look, a hit or an arrow pass this point"""
        b = self.block(x, y, z)
        if b in SOFT or b in WATER or b in THIN: return True
        cx, cy, cz = math.floor(x), math.floor(y), math.floor(z)
        if b in SLABS: return (y - cy >= 0.5) != bool(self.meta(cx, cy, cz) & 8)
        if b in interact.DOORS:                                                      # the lower half of a door knows if it is open
            if self.meta(cx, cy, cz) & 8: cy -= 1
            return cy >= self.world().y0 and self.block(cx, cy, cz) == b and bool(self.meta(cx, cy, cz) & 4)
        if b in interact.GATES or b in interact.TRAPS: return bool(self.meta(cx, cy, cz) & (4 if b in interact.GATES else 8))
        return False
    def sees(self, a, b):
        """nothing solid on the straight line between two points"""
        n = max(1, math.ceil(math.dist(a, b) * 8))
        return all(self.clear(*(a[k] + (b[k] - a[k]) * i / n for k in range(3))) for i in range(1, n + 1))
    def reaches(self, m, t):
        """a hit needs a free line to the target, from the head or from the middle of the body"""
        h = BODY[D[m["aux"]][1]][1]; return any(self.sees((m["x"], m["y"] + h * k, m["z"]), t) for k in (0.85, 0.5))
    def fight(self, eid, m, tgt, now, dt, out):
        who, (tx, ty, tz) = tgt; aux = m["aux"]; ident, body, _, _, dmg, style = D[aux]
        head = m["y"] + BODY[body][1] * 0.85; still = style == "still"; style = "shoot" if still else style; dist = math.dist((tx, ty, tz), (m["x"], head, m["z"])); flat = math.hypot(tx - m["x"], tz - m["z"])
        near = 10.0 if style == "shoot" and self.sees((m["x"], head, m["z"]), (tx, ty, tz)) else 1.0      # no clear shot: walk closer
        moving = not still and not m.get("wind") and flat > near and self.walk(eid, m, tx, tz, CHASE, dt, out)
        if not moving:                                          # stand and look at the target
            yaw = yaw_to(tx - m["x"], tz - m["z"])
            if abs((yaw - m["yaw"] + 180) % 360 - 180) > 4: m["yaw"] = yaw; out.append(pk_move(eid, m["x"], m["y"], m["z"], yaw))
        if style == "boom":
            if dist > REACH + 1 or not self.reaches(m, (tx, ty, tz)): m["fuse"] = None       # a wall in between: no fuse, no damage
            elif m["fuse"] is None: m["fuse"] = now + 1.5; self.log(f"   MOB {eid} creeper is about to blow")
            elif now >= m["fuse"]:
                self.strike(who, aux, max(1, round(dmg * (1 - dist / (REACH + 3)))), (m["x"], m["y"], m["z"]), 11); m["dead"] = now; self.log(f"   MOB {eid} creeper exploded")
            return
        if style == "shoot" and m.get("spat") and now >= m["spat"]: m["spat"] = None; out.append(pk_molang(eid, start_shooting_animation=0.0, shots_preparing=0.0))
        if now < m["atk"]: return
        if style == "shoot":
            if not self.sees((m["x"], head, m["z"]), (tx, ty, tz)): m["atk"] = now + 0.5; return
            if aux in WIND and not m.get("wind"):                # the animation first, the shot when it gets there
                m["wind"], m["atk"] = now, now + WIND[aux]; out.append(pk_molang(eid, shots_preparing=1.0, start_shooting_animation=1.0, cast_preparing=1.0)); return
            m["wind"] = None; sh = SHOT[SHOTS[aux]]; m["atk"] = now + random.uniform(*sh["every"]); m["spat"] = now + 0.9
            out.append(pk_molang(eid, shots_fired=1.0)); self.log(f"   MOB {eid} {ident} shoots from {dist:.0f} blocks")
            self.shoot(now, eid, aux, dmg, who, (m["x"], head, m["z"]), (tx, ty - (0.35 if who == "player" else 0.0), tz), out)
        elif dist <= REACH and self.reaches(m, (tx, ty, tz)):
            m["atk"] = now + 1.0; out.append(self.event(eid, 4)); self.strike(who, aux, dmg, (m["x"], m["y"], m["z"]), 2)      # 4 = attack animation
    def strike(self, who, aux, dmg, pos, cause):
        if who == "player": self.victim = pos; self.hurt_player(FULL_TYPE.get(aux, aux), dmg, pos, cause)
        elif who in self.live and not self.live[who]["dead"]: self.hurt(who, self.live[who], dmg, pos, loot=False)
    def shoot(self, now, eid, aux, dmg, who, a, b, out):
        """works out the whole flight at once: the path, tick by tick, until it hits a block or leaves the area"""
        ident = SHOTS[aux]; sh = SHOT[ident]; dx, dz = b[0] - a[0], b[2] - a[2]; flat = max(math.hypot(dx, dz), 0.05); up, sh = lob(flat, b[1] - a[1], sh)
        n = [dx / flat * math.cos(up), math.sin(up), dz / flat * math.cos(up)]; n = [k + random.gauss(0, 0.0075 * sh["spread"]) for k in n]
        v = [k * sh["power"] for k in n]; p = list(a); path = [tuple(p)]; ang = []; stuck = False; y0 = self.world().y0
        while len(path) < 120 and p[1] > y0 - 8 and not stuck:
            ang.append((math.degrees(math.atan2(v[0], v[2])), math.degrees(math.atan2(v[1], math.hypot(v[0], v[2])))))
            steps = max(1, math.ceil(math.dist((0, 0, 0), v) / 0.2)); q = p
            for i in range(1, steps + 1):
                c = [p[k] + v[k] * i / steps for k in range(3)]
                if not self.clear(*c): stuck = True; break
                q = c
            p = list(q); path.append(tuple(p)); v = [v[0] * sh["keep"], v[1] * sh["keep"] - sh["grav"], v[2] * sh["keep"]]
        ang.append(ang[-1]); sid = self.next; self.next += 1
        self.shots[sid] = {"path": path, "ang": ang, "i": 0, "t": now, "stuck": stuck, "end": None, "who": who, "aux": aux, "dmg": dmg, "from": eid, "ident": ident}
        out.append(pk_shot(sid, ident, a, [(path[1][k] - path[0][k]) for k in range(3)], *ang[0])); self.ahead(sid, self.shots[sid], out)
        out.append(pk_sound(S_BOW if ident == "minecraft:arrow" else S_THROW, *a, D[aux][0]))
    def ahead(self, sid, s, out):
        """tell the client where the shot will be 3 ticks from now: it covers exactly one tick's worth of that per tick, so the flight looks even"""
        k = min(s["i"] + AHEAD, len(s["path"]) - 1)
        if s.get("sent") != k: s["sent"] = k; out.append(pk_fly(sid, s["path"][k], *s["ang"][k]))
    def touches(self, s, a, b):
        """does the piece of flight a -> b go through whoever it was shot at (player: from the phone 1.5 blocks down, about as wide as a person)"""
        if s["who"] == "player": t = self.player(a) if self.player else None; lo, hi, r = -1.5, 0.2, 0.65
        else:
            o = self.live.get(s["who"]); t = o and (o["x"], o["y"], o["z"]); w, h, _ = BODY[D[o["aux"]][1]] if o else (0, 0, 0); lo, hi, r = 0.0, h, w / 2 + 0.3
        if not t: return False
        n = max(1, math.ceil(math.dist(a, b) / 0.2))
        for i in range(n + 1):
            x, y, z = (a[k] + (b[k] - a[k]) * i / n for k in range(3))
            if math.hypot(x - t[0], z - t[2]) < r and t[1] + lo - 0.2 < y < t[1] + hi + 0.2 and (s["who"] != "player" or self.sees((x, y, z), t)): return True
        return False
    def fly(self, now, out):
        for sid, s in list(self.shots.items()):
            if s["end"]:                                          # landed
                if now >= s["end"]: del self.shots[sid]; out.append(pk_remove(sid))
                continue
            last = len(s["path"]) - 1
            while now - s["t"] >= TICK and sid in self.shots and not s["end"]:
                s["t"] += TICK; i = s["i"]; s["i"] = i + 1
                if self.touches(s, s["path"][i], s["path"][min(i + 1, last)]):
                    self.land(sid, s, s["path"][min(i + 1, last)], out); self.strike(s["who"], s["aux"], s["dmg"], s["path"][i], 3)
                    del self.shots[sid]; out.append(pk_remove(sid)); break
                if s["i"] >= last:
                    s["end"] = now + (ARROW_STAYS if s["stuck"] and s["ident"] == "minecraft:arrow" else 0.1); self.land(sid, s, s["path"][last], out)
                    if s["ident"] == "minecraft:splash_potion" and s["stuck"]:         # the splash still reaches you when it breaks close by
                        t = self.player(s["path"][last]) if s["who"] == "player" and self.player else None
                        if t and math.dist((t[0], t[1] - 1.0, t[2]), s["path"][last]) < 3 and self.sees(s["path"][last], t): self.strike("player", s["aux"], max(1, s["dmg"] // 2), s["path"][last], 3)
            if sid in self.shots and not s["end"]: self.ahead(sid, s, out)
    def land(self, sid, s, p, out):
        if s["ident"] == "minecraft:arrow": out.append(pk_sound(S_BOWHIT, *p))
        if s["ident"] == "minecraft:splash_potion" and self.effect: out.append(self.effect(S_GLASS_FX, *p, 0x7f1e1e))      # splash particles

    # ---- the player touches a mob ----
    def actor_tap(self, pkt, i):
        """Transaction type 3 (use item on entity), layout seen on the phone 22 Dec: uvarint mob id, uvarint action
        (1 attack, 0 interact), zigzag hotbar slot, zigzag item id, ... (i points at the mob id)"""
        def rd():
            nonlocal i
            v = sh = 0
            while True:
                b = pkt[i]; i += 1; v |= (b & 0x7f) << sh; sh += 7
                if b < 0x80: return v
        try: eid, action = rd(), rd(); rd(); v = rd(); item = (v >> 1) ^ -(v & 1)
        except IndexError: self.log("   ACTOR TAP not understood " + pkt.hex()); return
        m = self.live.get(eid)
        if not m or m["dead"]: return
        self.log(f"   ACTOR TAP mob {eid} action {action} item {item}")
        if action == 1: self.hurt(eid, m, DAMAGE.get(item, 1), self.player() if self.player else None)
        elif action == 0 and item in HAND_TOOLS:
            if self.give and not self.give(item_key(m["aux"])): self.log("   not captured: the inventory did not take it"); return
            del self.live[eid]; self.send(pk_remove(eid)); self.save()
            self.log(f"   MOB {eid} {D[m['aux']][0]} captured -> inventory item {item_key(m['aux'])}")
    def hurt(self, eid, m, dmg, pos, loot=True):
        now = time.time()
        if now - m["hit"] < HIT_COOLDOWN:
            if loot: m["queued"] = (dmg, pos)
            return
        if self.mods:
            e = self.mods.fire("mob_hurt", mob=self.mods.mob(eid, m), damage=dmg, by_player=loot)
            if e.cancelled or m["dead"] or eid not in self.live: return
            dmg = e.damage
        m["hit"], m["hp"], m["fuse"] = now, m["hp"] - dmg, None; ident, body, mood = D[m["aux"]][:3]
        self.log(f"   MOB {eid} {ident} hit for {dmg}, {max(m['hp'], 0)} health left")
        if m["hp"] <= 0:
            m["dead"] = now + 1.0; self.send(self.event(eid, DEATH))
            if loot:
                adv = bool(getattr(self.world(), "adv", None)); stats.add("kill", ident.split(":")[1], 1, adv)
                if mood == "hostile": stats.add("kill", "hostile", 1, adv)
            if m["aux"] in SPLIT:
                for s in (-0.4, 0.4): self.spawn(SPLIT[m["aux"]], m["x"] + s, m["y"], m["z"])
            drops = [(name, n) for name, lo, hi in ([*BODY[body][2], *ALSO.get(m["aux"], ())] if loot else ()) for n in [random.randint(lo, hi)] if n]
            if self.mods: drops = self.mods.fire("mob_death", mob=self.mods.mob(eid, m), by_player=loot, drops=drops).drops
            for name, n in drops: self.drop(name, n, (math.floor(m["x"]), math.floor(m["y"]), math.floor(m["z"])))
            return
        dx, dz = (m["x"] - pos[0], m["z"] - pos[2]) if pos else (random.uniform(-1, 1), random.uniform(-1, 1))
        d = math.hypot(dx, dz) or 1.0; dx, dz = dx / d, dz / d
        out = [self.event(eid, HURT)]; ky = self.step_y(m["x"] + dx * 0.6, m["y"], m["z"] + dz * 0.6)
        if ky is not None: m["x"], m["y"], m["z"] = m["x"] + dx * 0.6, float(ky), m["z"] + dz * 0.6; out.append(pk_move(eid, m["x"], m["y"], m["z"], m["yaw"]))
        if mood == "passive": m["panic"], m["goal"] = now + 4.0, (m["x"] + dx * 5 + random.uniform(-2, 2), m["z"] + dz * 5 + random.uniform(-2, 2), now + 4)
        elif loot: m["angry"] = now + 20.0
        self.send(*out)
