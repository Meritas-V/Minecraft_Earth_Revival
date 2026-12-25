"""Adventure crystals: the one running adventure and the web calls around it. The world itself is made by advgen.py.
A crystal is an item (adventure_crystal_common ... _legendary). Activating it uses it up and puts a private adventure on the map; opening that starts the world like a plate.
Our rules: no timer, nothing is lost when you die, but dying throws you out and the place is gone. Leaving by yourself keeps it, you can come back until you die or start another crystal.
adventure.json = the running one. What the client reads: notes MENUS_NOTES.txt section 2 and 7."""
import json, os, random, re, time, uuid
HERE = os.path.dirname(os.path.abspath(__file__)); FILE = os.path.join(HERE, "adventure.json")
NS = uuid.UUID("6d1c0a52-1b7e-4c63-9a41-7f3d0c2e5b10"); PRE = "adventure_crystal_"
TIERS = ["common", "uncommon", "rare", "epic", "legendary"]
FOREVER = "2099-01-01T00:00:00Z"                                # the client removes an adventure when this has passed (0284b5f0); nothing else looks at it
SIZE_NAME = {"common": "Short8X8", "uncommon": "Short16X16", "rare": "Tall16X16", "epic": "Tall16X16", "legendary": "Tall16X16"}      # EncounterType table 0281d4ac
GPS = {"lat": None, "lon": None}

def load():
    try: return json.load(open(FILE, encoding="utf-8"))
    except (OSError, ValueError): return {}
def store(d):
    with open(FILE + ".tmp", "w", encoding="utf-8") as fh: json.dump(d, fh, indent=1)
    os.replace(FILE + ".tmp", FILE)
def key(d): return f"adv_{d['n']}"
def aid(d): return str(uuid.uuid5(NS, f"adventure:{d['n']}:{d['seed']}"))
def running():
    d = load(); return d if d.get("kind") and not d.get("ended") else None
def entry():
    """the running adventure in the shape of a line of plates.json"""
    d = load()
    if not d.get("kind"): return None
    return {"key": key(d), "size": d["size"], "type": "overworld", "seed": d["seed"], "gen": 2, "style": d["style"], "adv": {"kind": d["kind"], "rarity": d["rarity"]}}
def begin(rarity, lat=None, lon=None, seed=None, kind=None, style=None):
    import advgen
    old = load(); n = old.get("n", 0) + 1; seed = seed if seed is not None else random.randrange(1, 2 ** 31)
    k, size, st = advgen.pick(rarity, seed)
    if kind: k, size, sts = next(q for v in advgen.KINDS.values() for q in v if q[0] == kind); st = style or random.Random(seed).choice(sts)
    if old.get("kind"): clean(old)
    clean({"n": n})                                             # nothing left over under the new number either
    d = {"n": n, "rarity": rarity, "kind": k, "size": size, "style": st, "seed": seed, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60)), "lat": lat, "lon": lon, "ended": None}
    store(d); return d
def end(why):
    d = load()
    if d.get("kind") and not d.get("ended"): d["ended"] = why; store(d); return True
    return False
def played():
    """left alive: one line in the Activity Log, only the first time"""
    d = load()
    if d.get("kind") and not d.get("ended") and not d.get("logged"): import journal; d["logged"] = True; store(d); journal.log("AdventurePlayed", gameplayMode="PlayerAdventure")
def clean(d):
    """the saves of an adventure that is over"""
    for e in (".json", ".mobs.json", ".chests.json"):
        try: os.remove(os.path.join(HERE, "saves", key(d) + e))
        except OSError: pass

def location(d):
    """ActiveLocation (reader 02818318). It follows you: always where the phone last said you are, so it is never out of reach"""
    lat, lon = GPS["lat"] or d.get("lat") or 0.0, GPS["lon"] or d.get("lon") or 0.0; i = aid(d)
    import math
    x = int((lon + 180) / 360 * 65536); y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * 65536)
    r = d["rarity"].capitalize(); mood = "Peaceful" if d["kind"] in ("hut", "village", "igloo", "shipwreck") else "Hostile"
    return {"id": i, "tileId": f"{x}_{y}", "coordinate": {"latitude": lat, "longitude": lon}, "spawnTime": d["started"], "expirationTime": FOREVER, "type": "PlayerAdventure", "icon": "genoa:adventure_generic_map",
            "metadata": {"rarity": r, "rewardId": i}, "encounterMetadata": {"locationId": i, "worldId": i, "augmentedImageSetId": "", "encounterType": SIZE_NAME[d["rarity"]] + mood, "anchorState": "Off", "anchorId": None},
            "tappableMetadata": None}
def env(result): return {"result": result, "expiration": None, "continuationToken": None, "updates": {}}

BASE = r"^/api/v1\.1"
def handle(method, path, body_text):
    m = re.match(BASE + r"/locations/(-?[\d.]+)/(-?[\d.]+)$", path)
    if m and method == "GET":
        GPS["lat"], GPS["lon"] = float(m[1]), float(m[2]); import tappables; return 200, env({"killSwitchedTileIds": [], "activeLocations": [tappables.view(t) for t in tappables.near(GPS["lat"], GPS["lon"])]})
    if method == "GET" and re.match(BASE + r"/adventures/scrolls$", path):
        d = running(); return 200, env([location(d)] if d else [])
    m = re.match(BASE + r"/adventures/scrolls/([0-9a-fA-F-]{36})$", path)
    if m and method == "POST":
        import game_state
        try: body = json.loads(body_text or "{}")
        except ValueError: body = {}
        sv = game_state.load(); o = game_state.owned(sv); name = game_state.ID_ITEM.get(m[1].lower(), "")
        if not name.startswith(PRE) or o.get(name, 0) <= 0: print(f"           [crystal] {name or m[1]}: not a crystal or none left", flush=True); return 400, env(None)
        c = body.get("coordinate") or {}
        if c.get("latitude") is not None: GPS["lat"], GPS["lon"] = c["latitude"], c["longitude"]
        import stats; stats.add("crystal", name[len(PRE):])
        d = begin(name[len(PRE):], GPS["lat"], GPS["lon"]); o[name] -= 1; sv["owned"] = o; game_state.store(sv)
        print(f"           [crystal] {name}: {d['kind']} ({d['style']} {d['size']}x{d['size']}, seed {d['seed']}), {o[name]} left", flush=True); return 200, env(location(d))
    m = re.match(BASE + r"/multiplayer/(?:player/adventures|encounters)/([0-9a-fA-F-]{36})/instances$", path)
    if m and method == "POST":
        import buildplates, plates
        d = running()
        if not d: print("           [adventure] nothing is running", flush=True); return 404, env(None)
        plates.set_adventure(); import guests; guests.new_invite(); print(f"           [adventure] opening {d['rarity']} {d['kind']} {d['size']}x{d['size']}", flush=True)
        return 200, env(buildplates.instance_of(m[1]))
    return None

if __name__ == "__main__":
    import sys
    a = sys.argv[1:]; import advgen
    if a and a[0] in [q[0] for v in advgen.KINDS.values() for q in v]:                      # start a certain place without a crystal
        r = next(k for k, v in advgen.KINDS.items() if any(q[0] == a[0] for q in v)); o = load(); d = begin(r, o.get("lat"), o.get("lon"), int(a[2]) if len(a) > 2 else None, a[0], a[1] if len(a) > 1 else None); print("on the map now:", d)
    else: print("running:", running() or "none", "\nstart one: python adventures.py <place> [land] [seed]   places:", ", ".join(f"{q[0]} ({k})" for k, v in advgen.KINDS.items() for q in v))
