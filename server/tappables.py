"""Tappables: the trees, mounds, animals and chests on the map that you tap for loot.
Nothing is stored about where they are: every map tile (zoom 16) has a few places, and what stands on a place follows from tile + place + time slot. So the same spot shows the same thing after a restart, no internet needed.
Only what you already collected is remembered (tappables.json, until its time slot is over).
How the client reads it: notes MENUS_NOTES.txt section 11. Try it: python tappables.py [lat lon]"""
import json, math, os, random, re, time, uuid
HERE = os.path.dirname(os.path.abspath(__file__)); FILE = os.path.join(HERE, "tappables.json")
NS = uuid.UUID("0c3f1d7e-52a8-4b0e-9d5b-6a1f7e2c8b44"); N = 1 << 16                 # tiles in one direction at zoom 16
def num(name, default):
    try: return int(os.environ.get(name, default))
    except ValueError: return default
PER_TILE = num("MCE_TAP_COUNT", 3)          # places in one tile (about 350 m wide in Denmark)
NEAR = num("MCE_TAP_NEAR", 3)               # and extra places in every small tile (zoom 18, about 88 m) around you
NEAR_AROUND = 2                             # 2 = 5x5 small tiles
AROUND = num("MCE_TAP_TILES", 2)            # tiles in every direction: 2 = 5x5 tiles = the far ones
RADIUS = num("MCE_TAP_RADIUS", 500)         # metres you can tap
SLOT = num("MCE_TAP_MINUTES", 10) * 60      # how long one stands there
MAP_KINDS = num("MCE_TAP_GROUND", 1)        # 0 = the same mix everywhere
SLOT_NEAR = num("MCE_TAP_NEAR_MINUTES", 4) * 60
TAPS = {"Common": 3, "Rare": 5, "Epic": 7}  # the pack has pictures for 7 taps
CHANCE = {"Common": 80, "Rare": 16, "Epic": 4}

# kind: how often, models, always one or two of these, sometimes one of these (more often when rare), only from epic ones
KINDS = {
    "tree": (26, ["tree_oak_a", "tree_oak_b", "tree_oak_c"], [("log", 2, 6), ("planks", 4, 10), ("stick", 3, 8)], [("sapling", 1, 3), ("apple", 1, 3)], [("golden_apple", 1, 1)]),
    "birch": (8, ["tree_birch_a"], [("log:2", 2, 6), ("planks:2", 4, 10)], [("sapling:2", 1, 3)], [("golden_apple", 1, 1)]),
    "spruce": (8, ["tree_spruce_a"], [("log:1", 2, 6), ("planks:1", 4, 10)], [("sapling:1", 1, 3)], [("golden_apple", 1, 1)]),
    "acacia": (5, ["tree_acacia_a"], [("log2", 2, 6), ("planks:4", 4, 10)], [("sapling:4", 1, 3)], [("golden_apple", 1, 1)]),
    "jungle": (5, ["tree_jungle_a"], [("log:3", 2, 6), ("planks:3", 4, 10)], [("sapling:3", 1, 3), ("melon", 2, 5)], [("golden_apple", 1, 1)]),
    "darkoak": (4, ["tree_darkoak_a"], [("log2:1", 2, 6), ("planks:5", 4, 10)], [("sapling:5", 2, 4), ("brown_mushroom", 1, 3)], [("golden_apple", 1, 1)]),
    "stone": (20, ["stone_mound_a", "stone_mound_b", "stone_mound_c"], [("cobblestone", 6, 16), ("stone:1", 3, 8), ("stone:3", 3, 8), ("stone:5", 3, 8), ("coal", 2, 6)], [("iron_ore", 1, 4), ("redstone", 2, 6), ("dye:4", 2, 5), ("gold_ore", 1, 2)], [("diamond", 1, 2), ("emerald", 1, 2)]),
    "grass": (18, ["grass_mound_a", "grass_mound_b", "grass_mound_c"], [("dirt", 6, 16), ("wheat_seeds", 2, 6), ("gravel", 2, 6)], [("carrot", 1, 4), ("potato", 1, 4), ("red_flower", 1, 3), ("yellow_flower", 1, 3), ("flint", 1, 3)], [("golden_carrot", 1, 3)]),
    "chicken": (6, ["chicken"], [("feather", 1, 4), ("chicken", 1, 2), ("egg", 1, 3)], ["chicken"], []),
    "cow": (6, ["cow"], [("beef", 1, 3), ("leather", 1, 3)], ["cow"], []),
    "pig": (6, ["pig"], [("porkchop", 1, 3)], ["pig"], []),
    "sheep": (6, ["sheep"], [("wool", 1, 4), ("muttonraw", 1, 3)], ["sheep"], []),
    "gift": (2, ["chest_gift"], [("bread", 2, 5), ("torch", 8, 16), ("cookie", 3, 8), ("bookshelf", 1, 3), ("glowstone", 2, 6)], [("gold_ingot", 2, 5), ("emerald", 1, 3), ("dye:4", 4, 10), ("ender_pearl", 1, 3), ("golden_apple", 1, 1)], [("diamond", 2, 4), ("record_cat", 1, 1), ("golden_apple", 1, 2)]),
    "chest": (5, ["chest"], [("bread", 1, 3), ("torch", 4, 12), ("arrow", 4, 12), ("iron_ingot", 1, 4)], [("gold_ingot", 1, 3), ("redstone", 4, 10), ("bookshelf", 1, 2), ("ender_pearl", 1, 2)], [("diamond", 1, 3), ("golden_apple", 1, 1)]),
}
NEW_TREES = ("acacia", "jungle", "darkoak")                                     # only in our own pack (patch\\make_pack.py), without it they would be the dummy model
def _pack():
    try:
        with open(os.path.join(HERE, "responses", "genoasvc", "GET_api_v1.1_resourcepacks_2020.1217.02_default.json"), encoding="utf-8") as fh: return int(json.load(fh)["result"][0]["resourcePackVersion"].split(".")[2])
    except (OSError, ValueError, KeyError, IndexError): return 4
if _pack() < 6:
    for _k in NEW_TREES: del KINDS[_k]
# 25 Dec: what makes the blue ones (Rare) and the purple ones (Epic) worth it: one of these is always in, epic ones have two and more of it. Animals always bring a special animal
TREAT = {"tree": [("golden_apple", 1, 1), ("bookshelf", 2, 4), ("emerald", 1, 2)], "stone": [("diamond", 1, 2), ("emerald", 1, 3), ("gold_ore", 3, 6), ("iron_ore", 5, 10), ("obsidian", 2, 4), ("blue_ice", 2, 5)],
         "grass": [("golden_carrot", 1, 3), ("flower_pink_daisy", 2, 5), ("mud", 4, 8), ("cake", 1, 1), ("hay_block", 2, 4), ("emerald", 1, 1)],
         "chest": [("diamond", 1, 2), ("golden_apple", 1, 1), ("ender_pearl", 2, 4), ("rainbow_wool", 2, 5), ("lantern", 2, 4), ("coral_block:?5", 2, 5), ("sea_pickle", 2, 4)]}
TREAT.update({k: TREAT["tree"] for k in ("birch", "spruce", *NEW_TREES)}); TREAT["gift"] = TREAT["chest"] + [("record_cat", 1, 1), ("rainbow_carpet", 4, 8)]
# what the map shows at the spot decides what is likely there (times the number above, not named = 1), so everything can still turn up everywhere
GROUND = {"forest": {"tree": 1.6, "birch": 2.2, "spruce": 2.6, "darkoak": 3, "jungle": 1.6, "stone": .5, "grass": .5, "cow": .3, "pig": .6, "sheep": .3, "chest": .7},
          "public": {"grass": 1.5, "chicken": 1.7, "cow": 1.7, "pig": 1.7, "sheep": 1.7, "stone": .4, "spruce": .5, "acacia": 1.4},
          "sport": {"grass": 2, "sheep": 2, "stone": .3, "chest": 1.6}, "beach": {"stone": 2, "grass": 1.5, "tree": .3, "birch": .2, "spruce": .2, "darkoak": .2, "jungle": .8, "chest": 2.5},
          "mountain": {"stone": 3, "tree": .4, "birch": .4, "grass": .5, "chest": 1.5}, "restricted": {"stone": 1.5, "chest": 2}, "pier": {"chest": 4, "stone": 2},
          "private": {"chest": 1.8, "chicken": 1.3, "spruce": .6}}
def climate(kind, lat):
    """spruce grows in the north (and far south), oak and birch give way there; jungle and acacia trees like it warm but turn up everywhere"""
    a = abs(lat); return {"spruce": .3 if a < 38 else 1 if a < 52 else 1.5 if a < 60 else 3, "birch": .4 if a < 38 else 1 if a < 66 else 1.5, "tree": 1 if a < 60 else .5,
            "jungle": 4 if a < 24 else 1.5 if a < 38 else .8, "acacia": 4 if a < 38 else 1.3 if a < 46 else .8}.get(kind, 1)
CRYSTAL = {"Common": .003, "Rare": .05, "Epic": .20}                                 # chance of an adventure crystal on top, three times that in a chest
CRYSTAL_KIND = {"common": 70, "uncommon": 20, "rare": 7, "epic": 2.5, "legendary": .5}
RUBY = {"Common": (.05, 1, 1), "Rare": (.6, 1, 4), "Epic": (1, 4, 10)}              # chance, least, most

def tile_of(lat, lon):
    lat = max(-85.0, min(85.0, lat)); return int((lon + 180) / 360 * N) % N, min(N - 1, max(0, int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * N)))
def place(x, y):
    """tile numbers with a fraction -> latitude, longitude"""
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / N)))), x / N * 360 - 180
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def mob_item(kind, r, special=False):
    import challenges, game_state
    pool = [k for k in challenges.eggs(kind) if k in game_state.ITEM_ID]; plain = [k for k in pool if int(k.split(":")[1]) < 256]
    fancy = [k for k in pool if k not in plain]
    if special and fancy: return (r.choice(fancy), 1, 1)
    if plain and r.random() < .6: pool = plain                 # the normal one more often than the coloured ones
    return (r.choice(pool), 1, 1) if pool else None

_shown = {}
def ground(lat, lon):
    if not MAP_KINDS: return None
    try: import realmap; return realmap.ground(lat, lon)
    except Exception as ex: print(f"           [tappable] ground: {ex!r}", flush=True); return None
def one(x, y, k, now):
    """what stands on place k of the tile now. k below 0 = the extra places of the small tiles, they come and go faster"""
    SLOT = SLOT_NEAR if k < 0 else globals()["SLOT"]
    phase = random.Random(f"{x}:{y}:{k}").randrange(SLOT); n = int(now + phase) // SLOT; start = n * SLOT - phase; r = random.Random(f"{x}:{y}:{k}:{n}")
    tid = str(uuid.uuid5(NS, f"{x}:{y}:{k}:{n}"))
    if tid in _shown: return _shown[tid]                        # what you see is what you get, also when the map data came in later
    fx, fy = r.uniform(.03, .97), r.uniform(.03, .97); kind_dice = r.random(); rarity = r.choices(list(CHANCE), list(CHANCE.values()))[0]
    if k < 0: q = (-1 - k) // NEAR; fx, fy = (q % 4 + fx) / 4, (q // 4 + fy) / 4
    lat, lon = place(x + fx, y + fy); g = ground(lat, lon); w = [v[0] * GROUND.get(g, {}).get(kd, 1) * climate(kd, lat) for kd, v in KINDS.items()]; kind_dice *= sum(w)
    for kind, v in zip(KINDS, w):
        kind_dice -= v
        if kind_dice < 0: break
    if kind == "gift" and rarity == "Common": rarity = "Rare"  # a present is never common
    model = r.choice(KINDS[kind][1])
    if len(_shown) > 6000: _shown.clear()
    _shown[tid] = t = {"ground": g, "id": tid, "tile": f"{x}_{y}", "lat": lat, "lon": lon, "start": start, "end": start + SLOT, "kind": kind, "icon": f"genoa:{model}_tappable_map", "rarity": rarity, "seed": r.random()}
    return t
def loot(t):
    """-> [[item, amount]], rubies"""
    import game_state
    r = random.Random(t["seed"]); _, _, base, extra, best = KINDS[t["kind"]]; more = {"Common": 1, "Rare": 1.6, "Epic": 2.5}[t["rarity"]]
    got = r.sample(base, min(len(base), 1 if t["rarity"] == "Common" and r.random() < .5 else 2))
    if extra and r.random() < {"Common": .25, "Rare": .8, "Epic": 1}[t["rarity"]]: got.append(r.choice(extra))
    if best and t["rarity"] == "Epic": got.append(r.choice(best))
    if t["rarity"] != "Common":                                   # the treat of a blue or purple one
        pool = [(n.replace("?5", str(r.randrange(5))), a, b) for n, a, b in TREAT.get(t["kind"], ()) if a and n.split(":")[0] in {k.split(":")[0] for k in game_state.ITEM_ID}]
        if pool: got += [(n, a * m, b * m) for n, a, b in r.sample(pool, 2 if t["rarity"] == "Epic" else 1) for m in [2 if t["rarity"] == "Epic" else 1]]; best = [*best, *got[-2:]]
        else: got = [g for g in got if not isinstance(g, str)] + [mob_item(t["kind"], r, True)] * (2 if t["rarity"] == "Epic" else 1)
    out = {}
    for g in got:
        if isinstance(g, str): g = mob_item(g, r)
        if g and g[0] in game_state.ITEM_ID: out[g[0]] = out.get(g[0], 0) + (r.randint(g[1], g[2]) if g[2] == 1 or g in best else max(1, round(r.randint(g[1], g[2]) * more)))
    q = random.Random(f"crystal {t['seed']}")                     # dice of its own, so the rest of the loot stays as it was
    if q.random() < CRYSTAL[t["rarity"]] * (3 if t["kind"] in ("chest", "gift") else 1): out["adventure_crystal_" + q.choices(list(CRYSTAL_KIND), list(CRYSTAL_KIND.values()))[0]] = 1
    c, a, b = RUBY[t["rarity"]]; return [[k, v] for k, v in out.items()], r.randint(a, b) if r.random() < c else 0

def taken():
    try:
        with open(FILE, encoding="utf-8") as fh: d = json.load(fh)
    except (OSError, ValueError): return {}
    return {k: v for k, v in d.items() if v > time.time()}
def store(d):
    with open(FILE + ".tmp", "w", encoding="utf-8") as fh: json.dump(d, fh)
    os.replace(FILE + ".tmp", FILE)
def near(lat, lon, now=None):
    now = now or time.time(); cx, cy = tile_of(lat, lon); gone = taken(); out = []
    for dy in range(-AROUND, AROUND + 1):
        for dx in range(-AROUND, AROUND + 1):
            y = cy + dy
            if 0 <= y < N: out += [t for t in (one((cx + dx) % N, y, k, now) for k in range(PER_TILE)) if t["id"] not in gone]
    px, py = (lon + 180) / 360 * N * 4, (1 - math.asinh(math.tan(math.radians(max(-85.0, min(85.0, lat))))) / math.pi) / 2 * N * 4
    for sy in range(int(py) - NEAR_AROUND, int(py) + NEAR_AROUND + 1):
        for sx in range(int(px) - NEAR_AROUND, int(px) + NEAR_AROUND + 1):
            if 0 <= sy < N * 4: out += [t for t in (one(sx % (N * 4) // 4, sy // 4, -1 - (sy % 4 * 4 + sx % 4) * NEAR - i, now) for i in range(NEAR)) if t["id"] not in gone]
    return out
def view(t):
    return {"id": t["id"], "tileId": t["tile"], "coordinate": {"latitude": t["lat"], "longitude": t["lon"]}, "spawnTime": iso(t["start"]), "expirationTime": iso(t["end"]), "type": "Tappable", "icon": t["icon"],
            "metadata": {"rarity": t["rarity"], "rewardId": t["id"]}, "encounterMetadata": None, "tappableMetadata": {"rarity": t["rarity"]}}
def settings():
    """GET /settings. Names in small letters; without the three tap counts the client does not know how often to tap. Everything left out keeps the client's own value"""
    return {"tappableinteractionradius": RADIUS, "tappablecullingradius": 900, "commontapcount": TAPS["Common"], "raretapcount": TAPS["Rare"], "epictapcount": TAPS["Epic"]}

BASE = r"^/api/v1\.1"
def handle(method, path, body_text):
    import challenges, game_state, stats
    if method == "GET" and path == "/api/v1.1/settings": return 200, challenges.env(settings())
    m = re.match(BASE + r"/tappables/(\d+)_(\d+)$", path)
    if not m or method != "POST": return None
    try: tid = str(json.loads(body_text or "{}").get("id", "")).lower()
    except (ValueError, AttributeError): tid = ""
    x, y, now = int(m[1]), int(m[2]), time.time()
    t = next((t for w in (now, now - 120) for t in (one(x, y, k, w) for k in range(-16 * NEAR, PER_TILE)) if t["id"] == tid), None)      # two minutes late is fine, the taps take a moment
    with challenges._lock:
        gone = taken()
        if not t or tid in gone: print(f"           [tappable] {tid or 'no id'} in {m[1]}_{m[2]}: {'already collected' if t else 'not there (any more)'}", flush=True); return 404, challenges.env(None)
        items, rubies = loot(t); sv = game_state.load(); o = game_state.owned(sv)
        for n, k in items: o[n] = o.get(n, 0) + k
        sv["owned"] = o; sv["rubies"] = sv.get("rubies", 0) + rubies; game_state.store(sv); gone[tid] = t["end"] + 300; store(gone)
        stats.add("tap", t["kind"])
        for n, k in items: stats.add("get", n, k)
        d = challenges.refresh()
    import journal; journal.log("TappableCollected", items, rubies)
    print(f"           [tappable] {t['rarity']} {t['kind']}: {', '.join(f'{k} {n}' for n, k in items)}{f', {rubies} rubies' if rubies else ''}", flush=True)
    tok = {"lifetime": "Transient", "clientType": "redeemtappable", "clientProperties": {}, "validAtTime": None, "expirationTime": None, "rewards": challenges.reward_set({"items": items, "rubies": rubies}), "reason": None}
    up = {"inventory": int(now), "challenges": d["v"]}; return 200, challenges.env({"token": tok, "updates": up}, **up)

if __name__ == "__main__":
    import sys, collections
    a = [float(v) for v in sys.argv[1:3]] or [55.6761, 12.5683]; l = near(*a); print(len(l), "around", a, dict(collections.Counter(t["kind"] for t in l)), dict(collections.Counter(t["rarity"] for t in l)))
    for t in l[:12]: print(f"  {t['rarity']:7}{t['kind']:8} {t['lat']:.5f} {t['lon']:.5f} until {time.strftime('%H:%M', time.localtime(t['end']))}  {loot(t)}")
