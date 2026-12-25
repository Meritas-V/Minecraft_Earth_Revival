"""Challenges: five a day (countdown to midnight) and three that never end, each replaced by a new one as soon as you collect or throw it away.
The game ships its own sentences ("Collect %d cobblestone") and picks one by its id, we only choose the sentence and the number. The ids are read from your own APK, nothing of the text is stored here.
How the client reads it: notes MENUS_NOTES.txt section 8. State: challenges.json. More sentences = more lines in GOALS."""
import datetime, json, os, random, re, threading, time, uuid, zipfile
import itemdefs, stats
HERE = os.path.dirname(os.path.abspath(__file__)); FILE = os.path.join(HERE, "challenges.json")
APK = os.environ.get("MCE_APK") or os.path.join(HERE, "..", "base", "MinecraftEarth_licensed_base.apk"); LANG = "assets/resource_packs/genoa_base/texts/en_US.lang"
DAILY, SLOTS = 5, 3
TIERS = ["common", "uncommon", "rare", "epic", "legendary"]; CHANCE = [50, 26, 15, 7, 2]
_lock = threading.RLock()

def fam(*names): return [k for k in itemdefs.ALL_KEYS if itemdefs.split(k)[0] in names]
def ends(*s): return [k for k in itemdefs.ALL_KEYS if itemdefs.split(k)[0].endswith(s)]
def eggs(body):
    import mobs; return [f"spawn_egg:{a}" for a, v in mobs.D.items() if v[1] == body]
def _goals():
    """sentence after the verb -> what counts, least, most (a rare one asks for more). {A} = the sentences with and without "in adventures"."""
    flowers, planks, logs = fam("red_flower", "yellow_flower", "buttercup"), fam("planks"), fam("log", "log2"); wool, dyes, glass = fam("wool"), fam("dye"), fam("glass", "stained_glass")
    sapl, slabs, stairs, doors = fam("sapling"), fam("stone_slab", "wooden_slab", "stone_slab2"), ends("_stairs"), ends("_door"); wstairs = [f"{w}_stairs" for w in ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak")]
    wood = [f"wooden_{t}" for t in ("sword", "shovel", "pickaxe", "axe", "hoe")]; stone, dia = [w.replace("wooden", "stone") for w in wood], [w.replace("wooden", "diamond") for w in wood]; tools = ends("_sword", "_shovel", "_pickaxe", "_axe", "_hoe")
    get = {"cobblestone": (["cobblestone"], 16, 128), "dirt": (["dirt"], 16, 128), "sand": (["sand"], 8, 64), "oak logs": (["log"], 6, 48), "birch logs": (["log:2"], 6, 32), "spruce logs": (["log:1"], 6, 32),
           "granite": (["stone:1"], 6, 40), "diorite": (["stone:3"], 6, 40), "andesite": (["stone:5"], 6, 40), "flowers": (flowers, 3, 16), "mushrooms": (["brown_mushroom", "red_mushroom"], 2, 10), "seeds": (["wheat_seeds"], 3, 16),
           "wool": (wool, 2, 12), "strings": (["string"], 2, 10), "feathers": (["feather"], 2, 12), "bones": (["bone"], 2, 12), "leather": (["leather"], 2, 10), "gunpowder": (["gunpowder"], 1, 6), "rotten flesh": (["rotten_flesh"], 2, 12),
           "redstone": (["redstone"], 8, 40), "chickens": (eggs("chicken"), 1, 6), "cows": (eggs("cow"), 1, 6), "pigs": (eggs("pig"), 1, 6), "sheep": (eggs("sheep"), 1, 6), "rabbits": (eggs("rabbit"), 1, 5), "mobs": ([k for k in itemdefs.ALL_KEYS if k.startswith("spawn_egg")], 2, 12),
           "chickens or pigs": (eggs("chicken") + eggs("pig"), 2, 10), "cows or sheep": (eggs("cow") + eggs("sheep"), 2, 10), "sandstone": (["sandstone"], 6, 32), "gold ore": (["gold_ore"], 2, 10), "iron ore": (["iron_ore"], 4, 20), "diamonds": (["diamond"], 1, 6),
           "coal": (["coal"], 4, 32), "raw beef": (["beef"], 2, 10), "raw porkchops": (["porkchop"], 2, 10), "raw chicken": (["chicken"], 2, 8), "snowballs": (["snowball"], 8, 40), "raw meat from mobs": (["beef", "porkchop", "chicken", "muttonraw", "rabbit"], 3, 16), "saplings": (sapl, 2, 8)}
    craft = {"torches": (["torch"], 8, 64), "ladders": (["ladder"], 3, 24), "fences": (fam("fence"), 3, 24), "wooden fences": (fam("fence"), 3, 24), "slabs": (slabs, 6, 36), "stairs": (stairs, 4, 32), "wooden stairs": (wstairs, 4, 32), "doors": (doors, 1, 9), "oak doors": (["wooden_door"], 1, 9), "spruce doors": (["spruce_door"], 1, 9),
             "birch doors": (["birch_door"], 1, 9), "glass panes": (["glass_pane"], 16, 64), "bookshelves": (["bookshelf"], 1, 6), "bread": (["bread"], 1, 8), "buckets": (["bucket"], 1, 4), "carpets": (fam("carpet"), 3, 18), "coal blocks": (["coal_block"], 1, 6), "cookies": (["cookie"], 8, 32), "diamond blocks": (["diamond_block"], 1, 3),
             "diamond pickaxes": (["diamond_pickaxe"], 1, 2), "diamond swords": (["diamond_sword"], 1, 2), "diamond tools": (dia, 1, 5), "iron blocks": (["iron_block"], 1, 4), "iron bars": (["iron_bars"], 16, 48), "iron pickaxes": (["iron_pickaxe"], 1, 3), "iron swords": (["iron_sword"], 1, 3), "stone tools": (stone, 2, 8), "wooden tools": (wood, 2, 8), "tools": (tools, 2, 10),
             "stone pickaxes": (["stone_pickaxe"], 1, 5), "stone swords": (["stone_sword"], 1, 5), "wooden pickaxes": (["wooden_pickaxe"], 1, 5), "wooden swords": (["wooden_sword"], 1, 5), "levers": (["lever"], 1, 8), "rails": (["rail"], 16, 48), "powered rails": (["golden_rail"], 6, 18), "minecarts": (["minecart"], 1, 4), "redstone lamps": (["redstone_lamp"], 1, 6),
             "redstone torches": (["redstone_torch"], 2, 16), "redstone repeaters": (["repeater"], 1, 6), "redstone blocks": (["redstone_block"], 1, 6), "sandstone blocks": (["sandstone"], 4, 32), "stone bricks": (["stonebrick"], 8, 48), "noteblocks": (["noteblock"], 1, 6), "arrows": (["arrow"], 8, 48), "dyes": (dyes, 2, 12), "dyed wool": (wool, 2, 12), "TNT": (["tnt"], 1, 4),
             "wooden planks": (planks, 16, 96), "wooden bowls": (["bowl"], 4, 16), "trapdoors": (["trapdoor", "iron_trapdoor"], 2, 12), "pressure plates": (ends("_pressure_plate"), 1, 8), "mushroom stews": (["mushroom_stew"], 1, 4), "polished blocks": (["stone:2", "stone:4", "stone:6"], 4, 32), "cobblestone walls": (["cobblestone_wall"], 6, 36), "paper": (["paper"], 3, 18), "beds": (["bed"], 1, 4), "snow blocks": (["snow"], 2, 16), "wool": (wool, 2, 12)}
    smelt = {"cobblestone": (["in:cobblestone"], 8, 64), "glass": (["out:glass"], 4, 48), "iron ore": (["in:iron_ore"], 3, 24), "iron ore into ingots": (["in:iron_ore"], 3, 24), "gold ore": (["in:gold_ore"], 2, 12), "gold ore into ingots": (["in:gold_ore"], 2, 12), "charcoal": (["out:coal:1"], 2, 16), "bricks": (["out:brick"], 4, 24), "clay into bricks": (["out:brick"], 4, 24), "stone": (["out:stone"], 8, 64),
             "smooth sandstone": (["out:sandstone:3"], 4, 32), "terracotta": (["out:hardened_clay"], 2, 12), "items": (["*"], 8, 64), "objects": (["*"], 8, 64), "ore": ([f"in:{o}_ore" for o in ("iron", "gold", "coal", "lapis", "redstone", "diamond", "emerald", "quartz")], 4, 32), "potatoes": (["in:potato"], 2, 12), "raw chicken": (["in:chicken"], 1, 8), "raw mutton": (["in:muttonraw"], 1, 8), "raw salmon": (["in:salmon"], 1, 6)}
    cook = {"beef": (["in:beef"], 1, 10), "chicken": (["in:chicken"], 1, 10), "mutton": (["in:muttonraw"], 1, 10), "porkchops": (["in:porkchop"], 1, 10), "salmon": (["in:salmon"], 1, 6), "food in the furnace": ([f"in:{f}" for f in ("beef", "chicken", "muttonraw", "porkchop", "salmon", "potato", "rabbit", "fish", "kelp")], 3, 20)}
    place = {"dirt": (["dirt"], 8, 64), "cobblestone": (["cobblestone"], 8, 64), "glass": (glass, 6, 48), "sand": (["sand"], 6, 48), "blocks": (["*"], 24, 200), "torches": (["torch"], 4, 24), "saplings": (sapl, 2, 10), "flowers": (flowers, 3, 16), "oak logs": (["log"], 4, 32), "doors": (doors, 1, 6), "wooden planks": (planks, 12, 96), "wooden stairs": (wstairs, 4, 32), "wooden fences": (fam("fence"), 4, 32),
             "granite": (["stone:1"], 6, 40), "gold blocks": (["gold_block"], 1, 4), "coal blocks": (["coal_block"], 1, 8), "snow blocks": (["snow"], 4, 24), "rails": (["rail"], 6, 32), "redstone torches": (["redstone_torch"], 2, 12), "mobs": (["mob:*"], 2, 10), "chickens": ([f"mob:{k}" for k in eggs("chicken")], 1, 5), "cows": ([f"mob:{k}" for k in eggs("cow")], 1, 5), "sheep": ([f"mob:{k}" for k in eggs("sheep")], 1, 5), "rabbits": ([f"mob:{k}" for k in eggs("rabbit")], 1, 5)}
    kill = {"skeletons": (["skeleton"], 1, 10), "zombies": (["zombie"], 1, 10), "spiders": (["spider"], 1, 8), "creepers": (["creeper"], 1, 6), "witches": (["witch"], 1, 4), "bone spiders": (["bone_spider"], 1, 5), "hostile mobs": (["hostile"], 3, 25)}
    eat = {"apples": (["apple"], 1, 6), "carrots": (["carrot"], 1, 6), "cooked beef": (["cooked_beef"], 1, 5), "cooked chicken": (["cooked_chicken"], 1, 5), "cookies": (["cookie"], 2, 10), "golden carrots": (["golden_carrot"], 1, 3)}
    out = {}
    def add(kind, verb, table, tails, adv=(), icon="collection"):
        for noun, (keys, lo, hi) in table.items():
            for tail in tails + adv: out[f"{verb} %d {noun}{tail}"] = ([("adv_" if tail in adv else "") + (f"smelt_out:{k[4:]}" if k.startswith("out:") else f"place_mob:{k[4:]}" if k.startswith("mob:") else f"{kind}:{k}") for k in keys], lo, hi if tail not in adv else max(lo, hi * 2 // 3), kind, icon)
    A = (" from adventures", " in adventures", " from an adventure", " in an adventure")
    add("get", "Collect", get, ("",), A); add("craft", "Craft", craft, ("",), icon="building"); add("smelt", "Smelt", smelt, ("",), icon="progression"); add("smelt", "Cook", cook, ("",), icon="progression")
    add("place", "Place", place, (" on a buildplate", " on buildplates"), icon="building"); add("kill", "Defeat", kill, ("",), A, "completion"); add("eat", "Eat", eat, (), A, "completion")
    for v in ("Activate %d adventure crystals", "Use %d adventure crystals", "Play %d adventure crystals"): out[v] = (["crystal:*"], 1, 3, "crystal", "completion")
    return out
_ready = None
def goals():
    """[(id of the sentence, sentence, counters, least, most, kind, icon)]: ours, as far as the game has the sentence"""
    global _ready
    if _ready is None:
        ours, have = _goals(), {}
        for line in zipfile.ZipFile(APK).read(LANG).decode("utf-8", "replace").split("\n"):
            m = re.match(r"challenge_([0-9a-f-]{36})\.(title|desc\.multiple|desc\.single)=(.*)", line)
            if m: have.setdefault(m[1], {})[m[2]] = " ".join(m[3].split())
        _ready = [(i, t["desc.multiple"], *ours[t["desc.multiple"]]) for i, t in have.items() if len(t) == 3 and t["title"] and t["desc.multiple"] in ours]
    return _ready

# ---------------------------------------------------------------- rewards
ITEMS = [[("planks", 16, 32), ("cobblestone", 32, 64), ("bread", 2, 5), ("coal", 4, 10), ("torch", 8, 16), ("glass", 8, 16), ("arrow", 8, 16), ("apple", 3, 6)],
         [("iron_ingot", 3, 8), ("cooked_beef", 3, 6), ("redstone", 8, 20), ("stonebrick", 32, 64), ("gold_ingot", 2, 5), ("wool", 8, 16), ("bookshelf", 2, 4), ("dye:4", 4, 10)],
         [("diamond", 1, 3), ("emerald", 2, 5), ("golden_apple", 1, 2), ("quartz_block", 16, 32), ("glowstone", 8, 16), ("redstone_lamp", 4, 8), ("ender_pearl", 2, 4)],
         [("diamond", 3, 6), ("gold_block", 2, 4), ("diamond_pickaxe", 1, 1), ("diamond_sword", 1, 1), ("golden_apple", 3, 5), ("sea_lantern", 12, 24)],
         [("diamond_block", 2, 4), ("emerald_block", 3, 6), ("elytra", 1, 1), ("beacon", 1, 1)]]
RUBIES = [(3, 6), (6, 12), (12, 25), (25, 50), (75, 120)]
CRYSTAL = [None, ("common", .15), ("uncommon", .3), ("rare", .5), ("legendary", 1)]
def reward(r, tier):
    name, lo, hi = r.choice(ITEMS[tier]); inv = [[name, r.randint(lo, hi)]]; c = CRYSTAL[tier]
    if c and r.random() < c[1]: inv.append(["adventure_crystal_" + c[0], 1])
    a, b = RUBIES[tier]; return {"items": inv, "rubies": r.randint(a, b)}
def reward_set(w):
    import game_state
    return {"inventory": [{"id": game_state.ITEM_ID[n], "amount": k} for n, k in w["items"]], "rubies": w["rubies"], "buildplates": [], "challenges": [], "personaItems": [], "utilityBlocks": []}

# ---------------------------------------------------------------- state
def load():
    try:
        with open(FILE, encoding="utf-8") as fh: d = json.load(fh)
    except (OSError, ValueError): d = {}
    for k, v in (("daily", []), ("slots", []), ("tokens", {}), ("recent", []), ("done", 0), ("until", 0), ("v", 0)): d.setdefault(k, v)
    return d
def store(d):
    with open(FILE + ".tmp", "w", encoding="utf-8") as fh: json.dump(d, fh, indent=1)
    os.replace(FILE + ".tmp", FILE)
def new(d, table, r=random):
    tier = r.choices(range(5), CHANCE)[0]; now = d["daily"] + d["slots"]; used = {c["ref"] for c in now} | set(d["recent"])
    kinds = {}
    for g in goals():
        if g[0] not in used and not any(set(c["count"]) & set(g[2]) for c in now): kinds.setdefault(g[5], []).append(g)      # nothing twice, and no two that count the same thing
    fresh = [k for k in kinds if sum(c["kind"] == k for c in now) < (3 if k == "get" else 2)] or list(kinds)
    w = {"get": 5, "craft": 4, "place": 3, "kill": 3, "smelt": 3, "eat": 1, "crystal": 1}; pool = kinds[r.choices(fresh, [w.get(k, 1) for k in fresh])[0]]
    g = r.choices(pool, [.35 if x[2][0].startswith("adv_") or x[5] == "crystal" else 1 for x in pool])[0]      # crystals are limited, so the adventure ones come up less
    lo, hi = g[3], g[4]; a, b = [(0, .18), (.15, .35), (.3, .55), (.5, .8), (.8, 1)][tier]; n = lo + (hi - lo) * r.uniform(a, b); n = max(lo, int(round(n / 4) * 4) if n > 12 else round(n))
    c = {"id": str(uuid.uuid4()), "ref": g[0], "text": g[1], "count": g[2], "kind": g[5], "icon": g[6], "need": n, "tier": tier, "base": stats.total(g[2], table), "reward": reward(r, tier), "got": 0, "state": "Active"}
    d["recent"] = (d["recent"] + [g[0]])[-40:]; return c
def midnight():
    t = datetime.datetime.now(); return int((t.replace(hour=0, minute=0, second=0, microsecond=0) + datetime.timedelta(days=1)).timestamp())
def refresh():
    """bring everything up to date: new day, empty slots, progress, finished ones get their reward token"""
    d = load(); t = stats.all(); changed = False
    if time.time() >= d["until"]:                                          # a new day; a finished one that was not collected keeps its token, the reward is not lost
        d["daily"], d["until"], changed = [], midnight(), True
        for _ in range(DAILY): d["daily"].append(new(d, t))
    while len(d["slots"]) < SLOTS: d["slots"].append(new(d, t)); changed = True
    for c in d["daily"] + d["slots"]:
        if c["state"] != "Active": continue
        got = min(c["need"], stats.total(c["count"], t) - c["base"])
        if got != c["got"]: c["got"], changed = got, True
        if got >= c["need"]:
            c["state"], changed = "Completed", True; d["done"] += 1; tok = str(uuid.uuid5(uuid.UUID(c["id"]), "reward")); d["tokens"][tok] = {"id": c["id"], "ref": c["ref"], "icon": c["icon"], "need": c["need"], "reward": c["reward"]}
            print(f"           [challenge] done: {c['text'] % c['need']}", flush=True)
    if changed: d["v"] = max(int(time.time()), d["v"] + 1); store(d)
    return d

# ---------------------------------------------------------------- what the client gets
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def view(c, duration, order, until=None):
    return {"referenceId": c["ref"], "duration": duration, "type": "Regular", "endTimeUtc": iso(until) if until else None, "rewards": reward_set(c["reward"]), "percentComplete": c["got"] * 100 // c["need"], "isComplete": c["state"] == "Completed",
            "state": c["state"], "category": c["icon"], "currentCount": c["got"], "totalThreshold": c["need"], "parentId": None, "order": order, "rarity": TIERS[c["tier"]], "prerequisiteLogicalCondition": None, "prerequisiteIds": [], "groupId": None, "clientProperties": {}}
def token(tk):
    return {"lifetime": "Persistent", "clientType": "challenge.completed", "clientProperties": {"challengeid": tk["id"], "challengereferenceid": tk["ref"], "category": tk["icon"], "percentcomplete": 100, "currentcount": tk["need"], "previouscount": tk["need"] - 1, "totalthreshold": tk["need"]},
            "validAtTime": None, "expirationTime": None, "rewards": reward_set(tk["reward"]), "reason": None}
def env(result, **updates): return {"result": result, "expiration": None, "continuationToken": None, "updates": updates}
def rubies(sv): return {"purchased": 0, "earned": int(sv.get("rubies", 0))}

BASE = r"^/api/v1\.1"
def handle(method, path, body_text):
    import game_state
    if method == "GET" and path == "/api/v1.1/player/challenges":
        with _lock: d = refresh()
        out = {c["id"]: view(c, "PersonalTimed", i, d["until"]) for i, c in enumerate(d["daily"])}; out.update({c["id"]: view(c, "PersonalContinuous", i) for i, c in enumerate(d["slots"])})
        return 200, env({"challenges": out, "activeSeasonChallenge": None}, challenges=d["v"])
    if method == "GET" and path == "/api/v1.1/player/tokens":
        with _lock: d = refresh()
        return 200, env({"tokens": {i: token(k) for i, k in d["tokens"].items()}}, challenges=d["v"])
    if method == "GET" and path in ("/api/v1.1/player/rubies", "/api/v1.1/player/splitRubies"): return 200, env(rubies(game_state.load()))
    m = re.match(BASE + r"/player/tokens/([0-9a-fA-F-]{36})/redeem$", path)
    if m:
        with _lock:
            d = load(); tk = d["tokens"].pop(m[1].lower(), None)
            if not tk: print(f"           [challenge] token {m[1]} is not there (already collected?)", flush=True); return 404, env(None)
            sv = game_state.load(); o = game_state.owned(sv)
            for n, k in tk["reward"]["items"]: o[n] = o.get(n, 0) + k
            sv["owned"] = o; sv["rubies"] = sv.get("rubies", 0) + tk["reward"]["rubies"]; game_state.store(sv)
            for c in d["daily"]:
                if c["id"] == tk["id"]: c["state"] = "Completed"
            d["slots"] = [c for c in d["slots"] if c["id"] != tk["id"]]; d["v"] = max(int(time.time()), d["v"] + 1); store(d); d = refresh()
        print(f"           [challenge] collected: {', '.join(f'{k} {n}' for n, k in tk['reward']['items'])}, {tk['reward']['rubies']} rubies (now {sv['rubies']})", flush=True)
        import journal; journal.log("ChallengeCompleted", tk["reward"]["items"], tk["reward"]["rubies"], duration="PersonalTimed", referenceId=tk["ref"])
        up = {"challenges": d["v"], "inventory": d["v"]}; return 200, env({"token": token(tk), "updates": up}, **up)
    m = re.match(BASE + r"/challenges/continuous/([0-9a-fA-F-]{36})/remove$", path)
    if m:
        with _lock:
            d = load(); d["slots"] = [c for c in d["slots"] if c["id"] != m[1].lower() or c["state"] == "Completed"]; d["v"] = max(int(time.time()), d["v"] + 1); store(d); d = refresh()
        return 200, env({}, challenges=d["v"])
    if re.match(BASE + r"/challenges/(timed/generate|reset)$", path):
        with _lock: d = refresh()
        return 200, env({}, challenges=d["v"])
    return None

if __name__ == "__main__":                                                 # python challenges.py = look at them, python challenges.py new = throw all away and roll new ones
    import sys
    if sys.argv[1:] == ["new"]: d = load(); d.update(daily=[], slots=[], until=0); store(d)
    d = refresh(); print(f"{len(goals())} sentences in use")
    for h, l in (("today", d["daily"]), ("endless", d["slots"])):
        for c in l: print(f"  {h:8} {TIERS[c['tier']]:10} {c['text'] % c['need']:55} {c['got']}/{c['need']}  -> {c['reward']['items']} + {c['reward']['rubies']} rubies  {c['state']}")
