"""The journal (book button on the map) and the Activity Log in the profile.
Which page an item belongs to is decided here. The pages themselves are the game's own: their names and ids are read from your own APK, nothing of the text is stored here.
How the client reads it: notes MENUS_NOTES.txt section 15. State: journal.json (what was found when), activity.jsonl (the log)."""
import json, os, re, time, zipfile
import itemdefs, stats
HERE = os.path.dirname(os.path.abspath(__file__)); FILE = os.path.join(HERE, "journal.json"); LOG = os.path.join(HERE, "activity.jsonl")
APK = os.environ.get("MCE_APK") or os.path.join(HERE, "..", "base", "MinecraftEarth_licensed_base.apk"); LANG = "assets/resource_packs/genoa_base/texts/en_US.lang"
KEEP = 120                                                                 # lines the Activity Log shows

# ---------------------------------------------------------------- the pages, in the order they stand in the book. A page sits in the tab of its items, so never mix item categories in one page
MOBS = ["Chicken", "Cow", "Pig", "Sheep", "Rabbit", "Llama", "Parrot", "Ocelot", "Polar Bear", "Wolf", "Squid", "Fish", "Golem", "Slime", "Zombie", "Skeleton", "Spider", "Creeper", "Witch"]
# 25 Dec: the vanilla mobs; the game has a page for each of them already
_van = {"horse": "Horse", "zombie_horse": "Horse", "skeleton_horse": "Horse", "donkey": "Donkey", "mule": "Mule", "bat": "Bat", "cat": "Cat", "panda": "Panda", "dolphin": "Dolphin", "turtle": "Turtle", "villager_v2": "Villager", "mooshroom": "Cow", "wolf": "Wolf",
        "iron_golem": "Golem", "snow_golem": "Golem", "llama": "Llama", "pufferfish": "Fish", "cod": "Fish", "zombie_pigman": "Zombie", "cave_spider": "Spider", "evocation_illager": "Evoker"}
_van.update({n: n.replace("_", " ").title() for n in "enderman silverfish ghast magma_cube blaze zombie_villager stray husk wither_skeleton guardian elder_guardian wither shulker endermite vindicator phantom ravager vex drowned pillager".split()})
MOBS += [t for t in dict.fromkeys(_van.values()) if t not in MOBS]
BLOCKS = ["Natural Blocks", "Plants", "Stone Blocks", "Stone Stairs", "Stone Slabs", "Stone Walls", "Manufactured Blocks", "Mechanisms", "Concrete", "Crafted Glass", "Wool", "Carpets"]
ITEMS = ["Food", "Natural Items", "Mob Drops", "Coal", "Dyes", "Beds", "Manufactured Items", "Wooden Tools", "Stone Tools", "Iron Tools", "Golden Tools", "Diamond Tools", "Equipment"]
SMELTED = ["Cooked Food", "Smelted Materials"]
PAGES = [(t, c) for c, l in (("Mobs", MOBS), ("Blocks", BLOCKS), ("ItemsCrafted", ITEMS), ("ItemsSmelted", SMELTED)) for t in l]
_body = {"chicken": "Chicken", "cow": "Cow", "pig": "Pig", "sheep": "Sheep", "rabbit": "Rabbit", "llama": "Llama", "parrot": "Parrot", "cat": "Ocelot", "bear": "Polar Bear", "wolf": "Wolf", "squid": "Squid", "fish": "Fish", "golem": "Golem",
         "snowman": "Golem", "slime": "Slime", "slime_m": "Slime", "slime_s": "Slime", "zombie": "Zombie", "skeleton": "Skeleton", "spider": "Spider", "creeper": "Creeper", "witch": "Witch"}
_home = {"Llama": "Savanna", "Parrot": "Jungle", "Ocelot": "Jungle", "Polar Bear": "IcePlains", "Squid": "Ocean", "Fish": "Ocean", "Wolf": "Taiga", "Witch": "Swampland", "Slime": "Swampland"}
_drops = set("string feather gunpowder bone leather slime_ball blaze_rod ghast_tear ender_pearl rabbit_foot rabbit_hide phantom_membrane nautilus_shell magma_cream dragon_breath netherStar prismarine_shard".split())
_natural = set("diamond emerald redstone glowstone_dust quartz flint clay_ball snowball reeds buttercup prismarine_crystals heart_of_the_sea gold_nugget iron_nugget".split())
_plants = set("sapling yellow_flower red_flower brown_mushroom red_mushroom cactus waterlily leaves leaves2 pumpkin melon_block wheat_seeds pumpkin_seeds melon_seeds beetroot_seeds nether_wart wheat kelp bamboo hay_block flower_pink_daisy coral coral_fan sea_pickle carved_pumpkin".split())
_cooked = set("cooked_porkchop cooked_beef cooked_chicken muttoncooked cooked_rabbit cooked_fish cooked_salmon baked_potato dried_kelp chorus_fruit_popped".split())
_stone = set("stone cobblestone mossy_cobblestone sandstone red_sandstone stonebrick obsidian netherrack soul_sand end_stone magma bone_block prismarine glowstone".split())
_gadget = set("dispenser dropper noteblock golden_rail detector_rail activator_rail rail sticky_piston piston tnt lever redstone_torch redstone_lamp redstone_block tripwire_hook daylight_detector observer trapped_chest".split())
_wood = ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak")
def page(key):
    """item -> title of its page"""
    n, aux = itemdefs.split(key); cat = itemdefs.ITEMS[key]["cat"]
    if cat == "Mobs":
        import mobs; return _van[mobs.VANILLA[aux][0]] if aux in mobs.VANILLA else _body[mobs.D[aux][1]]
    if cat == "Equipment":
        m = re.match(r"(wooden|stone|iron|golden|diamond)_(sword|shovel|pickaxe|axe|hoe)$", n); return f"{m[1].capitalize()} Tools" if m else "Equipment"
    if cat == "Nature":
        if n in _cooked: return "Cooked Food"
        if n in _plants: return "Plants"
        return "Food" if itemdefs.ITEMS[key]["type"] == "Item" else "Natural Blocks"
    if cat == "Construction":
        if n in ("concrete", "concrete_powder"): return "Concrete"
        if n in ("glass", "glass_pane", "stained_glass", "stained_glass_pane"): return "Crafted Glass"
        if n in ("rainbow_wool", "rainbow_carpet"): return {"rainbow_wool": "Wool", "rainbow_carpet": "Carpets"}[n]
        if n in ("wool", "carpet"): return {"wool": "Wool", "carpet": "Carpets"}[n]
        if n == "cobblestone_wall": return "Stone Walls"
        if n.startswith("stone_slab"): return "Stone Slabs"
        if n.endswith("_stairs") and not n.startswith(_wood): return "Stone Stairs"
        if n in _gadget or n.endswith(("_button", "_pressure_plate", "_trapdoor")) and not n == "iron_trapdoor": return "Mechanisms"
        return "Stone Blocks" if n in _stone or n.endswith("_ore") else "Manufactured Blocks"
    if n == "coal": return "Coal"
    if n == "dye": return "Dyes"
    if n == "bed": return "Beds"
    if n in ("iron_ingot", "gold_ingot", "brick", "netherbrick"): return "Smelted Materials"
    return "Mob Drops" if n in _drops else "Natural Items" if n in _natural or n.startswith("adventure_crystal") else "Manufactured Items"
_ids = None
def ids():
    """title of a page -> the game's id for it"""
    global _ids
    if _ids is None:
        t = zipfile.ZipFile(APK).read(LANG).decode("utf-8", "replace"); have = {m[2].strip(): m[1].lower() for m in re.finditer(r"^journalcategory_([0-9a-fA-F-]{36})\.title=(.*)$", t, re.M)}
        _ids = {n: have[n] for n, _ in PAGES if n in have}
    return _ids
def meta(key):
    """journalMetadata of an item in the catalog"""
    p = page(key); i = ids().get(p); n, aux = itemdefs.split(key); mood = biome = None
    if not i: return None
    if itemdefs.ITEMS[key]["cat"] == "Mobs":
        import mobs; mood = {"passive": "Passive", "neutral": "Neutral", "hostile": "Hostile", "golem": "Neutral"}[mobs.D[aux][2]]; biome = _home.get(p, "Plains")
    return {"groupKey": i, "experience": 0, "order": list(itemdefs.ITEMS).index(key), "behavior": mood, "biome": biome}
def catalog():
    n = {}; out = {}
    for k, (t, c) in enumerate(PAGES):
        if t in ids(): n[c] = n.get(c, 0) + 1; out[ids()[t]] = {"parentCollection": c, "overallOrder": k + 1, "collectionOrder": n[c], "toolsVersion": "1", "deprecated": False, "referenceId": ids()[t], "defaultSound": None}
    return {"items": out}

# ---------------------------------------------------------------- what was found
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def found():
    """item -> [how many so far, first time, last time]. Collected, crafted, smelted and beaten (mobs) come from the counters; what you simply own counts too, and stays in the book when it is used up"""
    import game_state, mobs
    try:
        with open(FILE, encoding="utf-8") as fh: old = json.load(fh)
    except (OSError, ValueError): old = {}
    new, t, o = dict(old), stats.all(), game_state.owned(game_state.load()); now = int(time.time())
    for k in itemdefs.ITEMS:
        c = ["get:" + k, "craft:" + k, "smelt_out:" + k]
        if k.startswith("spawn_egg:"): c.append("kill:" + mobs.D[int(k[10:])][0].split(":")[1])
        e = [t[x] for x in c if x in t]; h = o.get(k, 0); was = old.get(k)
        if not e and h <= 0: continue
        n = max(sum(x[0] for x in e), h, was[0] if was else 0); a = min([x[1] for x in e] + ([was[1]] if was else []) or [now]); z = max([x[2] for x in e] + ([was[2]] if was else []) or [now])
        if was != [n, a, z]: new[k] = [n, a, z]
    if new != old: game_state.write_whole(FILE, json.dumps(new))
    return new

# ---------------------------------------------------------------- the log. Both server programs add lines, only the web one shortens the file
def log(what, items=(), rubies=0, **props):
    """what = one of the game's words: TappableCollected, CraftingJobCompleted, SmeltingJobCompleted, AdventurePlayed, PlayerDied, ChallengeCompleted, BuildplateShared"""
    try:
        with open(LOG, "a", encoding="utf-8") as fh: fh.write(json.dumps({"t": int(time.time()), "what": what, "items": [list(i) for i in items], "rubies": rubies, "props": props}) + "\n")
    except OSError as ex: print(f"           [journal] log: {ex}", flush=True)
def activity():
    import challenges, game_state
    try:
        with open(LOG, encoding="utf-8") as fh: lines = fh.readlines()
    except OSError: return []
    if len(lines) > KEEP * 4: lines = lines[-KEEP:]; game_state.write_whole(LOG, "".join(lines))
    out = []
    for l in lines[-KEEP:]:
        try: e = json.loads(l)
        except ValueError: continue
        w = {"items": [i for i in e["items"] if i[0] in game_state.ITEM_ID], "rubies": e["rubies"]}
        out.append({"scenario": e["what"], "eventTime": iso(e["t"]), "rewards": challenges.reward_set(w), "properties": {k: str(v) for k, v in e["props"].items()}})
    return out

def handle(method, path, body_text):
    import challenges, game_state
    if method != "GET": return None
    if path == "/api/v1.1/journal/catalog": return 200, challenges.env(catalog())
    if path == "/api/v1.1/player/journal":
        f, a = found(), activity(); print(f"           [journal] {len(f)} of {len(itemdefs.ITEMS)} things found, {len(a)} lines in the log", flush=True)
        return 200, challenges.env({"inventoryJournal": {game_state.ITEM_ID[k]: {"firstSeen": iso(a1), "lastSeen": iso(z), "amountCollected": n} for k, (n, a1, z) in f.items() if k in game_state.ITEM_ID}, "activityLog": a})
    return None

if __name__ == "__main__":
    pages = {}
    for k in itemdefs.ITEMS: pages.setdefault(page(k), []).append(k)
    for t, c in PAGES: print(f"{t:20}{c:13}{len(pages.get(t, [])):4}  {' '.join(pages.get(t, []))[:150]}")
    print("pages the game does not know:", [t for t, _ in PAGES if t not in ids()], "- pages with mixed tabs:", [t for t, l in pages.items() if len({itemdefs.ITEMS[k]["cat"] for k in l}) > 1])
