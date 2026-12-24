"""The store: a plate shop. What you see turning on the shelf is the plate you get; as soon as you buy it a new seed takes its place. No limit.
The game asks for catalog documents (port 8084, /x/v2/catalog/...), then for the 3D model (POST /commerce/storeItemInfo), then buys (POST /commerce/purchase or purchaseV2).
How the client reads all this: notes MENUS_NOTES.txt section 9. State: store.json (seeds), plates.json (what you bought), "rubies" in player_save.json.
Look at the shelves: python store.py     more rubies: python store.py rubies 500     new seeds everywhere: python store.py reroll"""
import base64, gzip, hashlib, json, os, random, re, threading, time, uuid
import plates, worldgen2
HERE = os.path.dirname(os.path.abspath(__file__)); FILE = os.path.join(HERE, "store.json")
PURSE = 250                                                               # rubies you start with, once
SIZES = {16: 10, 24: 20, 32: 35, 48: 60}                                  # size -> price
NAMES = {"darkforest": "Dark forest", "birch": "Birch forest", "flowers": "Flower field", "mixed": "Mixed lands", "superflat": "Superflat", "mystery": "Mystery", "nether": "Nether", "end": "The End"}
ITEM = {"plains": "wheat_seeds", "forest": "sapling", "birch": "sapling:2", "flowers": "red_flower", "darkforest": "sapling:5", "taiga": "sapling:1", "snowy": "snowball", "mountains": "emerald", "savanna": "sapling:4", "jungle": "sapling:3", "swamp": "slime_ball",
        "desert": "cactus", "mesa": "gold_ingot", "mushroom": "red_mushroom", "island": "fish", "caverns": "coal", "mixed": "grass", "superflat": "grass", "mystery": "diamond", "nether": "netherrack", "end": "ender_pearl"}
RARITY = {16: "common", 24: "uncommon", 32: "rare", 48: "epic"}
WONKY = ("superflat", "mystery", "nether", "end", "mixed")
LANDS = [s for s in worldgen2.STYLES if s not in WONKY]
ICONS = "textures/ui/icons/pixel_icons/"
# The screen opens on the tab whose tabId is "buildplate" (or "boosts" from the boosts screen) and keeps loading for ever if that id is missing (0300aaa0). "ruby" is reserved: that one opens a real-money window.
TAB_ID = {"lands": "buildplate", "small": "boosts"}
TABS = [("lands", "Lands", ICONS + "tree", [(k, 24) for k in LANDS]),     # id, title, picture, shelf. A new offer = one more (land, size)
        ("wonky", "Superflat and wonky", ICONS + "creeper_head", [("superflat", n) for n in SIZES] + [("mystery", n) for n in SIZES] + [("nether", 24), ("nether", 32), ("end", 24), ("end", 32), ("mixed", 32), ("mixed", 48)]),
        ("small", "Small ones", ICONS + "buildplate", [(k, 16) for k in LANDS]),
        ("big", "Big ones", ICONS + "all", [(k, 32) for k in LANDS]),
        ("huge", "Huge ones", ICONS + "construction", [(k, 48) for k in LANDS])]
_lock = threading.RLock()

def oid(kind, size): return str(uuid.uuid5(plates.NS, f"offer:{kind}:{size}"))
OFFERS = {oid(k, n): (k, n) for *_x, shelf in TABS for k, n in shelf}
def price(kind, size): return round(SIZES[size] * {"superflat": .5, "mystery": .6, "nether": 1.5, "end": 1.5}.get(kind, 1))
def title(kind, size): return f"{NAMES.get(kind) or kind.capitalize()} {size}x{size}"

def write(path, d):
    with open(path + ".tmp", "w", encoding="utf-8") as f: json.dump(d, f, indent=1)
    os.replace(path + ".tmp", path)
def load():
    try: d = json.load(open(FILE, encoding="utf-8"))
    except FileNotFoundError: d = {}
    d.setdefault("offers", {})
    new = [i for i in OFFERS if i not in d["offers"]]
    for i in new: d["offers"][i] = {"seed": random.randrange(1, 2 ** 31), "v": 1}
    if new: write(FILE, d)
    return d
WORDS = "Quiet Sunny Windy Hidden Lost Golden Misty Lucky Sleepy Old Wild Little Secret Silent Cozy Crooked Forgotten Humble Mossy Dusty Lonely Merry Stormy Ancient".split()
def new_name(e):
    """a random word in front of the land, not used by another plate if possible"""
    used = {plates.name(p) for p in plates.load()}; free = [w for w in WORDS if f"{w} {plates.land(e)}" not in used] or WORDS
    return f"{random.choice(free)} {plates.land(e).removeprefix('The ')}"
def purse(sv):
    """the starting rubies, given once. True = something changed, save it"""
    if sv.get("purse"): return False
    sv["purse"] = PURSE; sv["rubies"] = int(sv.get("rubies", 0)) + PURSE; return True
def entry(kind, size, seed, key):
    if kind == "mystery": r = random.Random(seed); kind = r.choice([*LANDS, "mixed", "nether", "end", "superflat"])
    return {"key": key, "size": size, "type": kind, "seed": seed} if kind in ("nether", "end") else {"key": key, "size": size, "type": "overworld", "seed": seed, "gen": 2, "style": kind}

# ---------------------------------------------------------------- shelves (catalog documents)
def day(n): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(1767225600 - n * 60))      # the shelf order: newest first
def doc(i, kind, name, text, order, props, tags=()):
    return {"id": i, "contentType": kind, "title": {"neutral": name}, "description": {"neutral": text}, "startDate": day(order), "creationDate": day(order), "lastModifiedDate": day(order), "tags": list(tags), "contents": [], "images": [], "displayProperties": props}
def offer(i, order):
    kind, size = OFFERS[i]; tags = [t[0] for t in TABS if (kind, size) in t[3]]
    text = {"mystery": "Could be anything, even the Nether. You find out when you open it.", "superflat": "Bedrock, two layers of dirt, grass. Room for your own ideas."}.get(kind, "Exactly the land you see here. Once it is yours, a new one takes its place.")
    return doc(i, "BuildplateOffer", title(kind, size), text, order, {"price": price(kind, size), "buildPlateId": i, "buildPlateUnlockLevel": "0", "rarity": RARITY[size], "purchasable": True, "requiresRedeem": False, "creatorName": "Minecraft Earth"}, ["mce_" + t for t in tags])
# The page is only "ready" once the file in contents[0].url is downloaded (0231a550): extra texts, {language: {key: text}}. Without it: loading for ever.
TEXTS = {"en_US": {"store.mce.shop": "Plate shop"}}
def manifest(host):
    rows = lambda t: [{"telemetryId": t, "column_grid": {}, "queries": [{"queryContentTypes": ["BuildplateOffer"], "andTags": ["mce_" + t], "topCount": 50, "itemLimit": 50}]}]
    page = {"tabs": [{"tabId": TAB_ID.get(i, i), "tabTitle": name, "tabIcon": icon, "screenLayoutQueries": rows(i)} for i, name, icon, _s in TABS]}
    mark = hashlib.sha1(json.dumps([page, TEXTS]).encode()).hexdigest()[:12]        # the phone stores the page under its id: another page = another id
    d = doc(str(uuid.uuid5(plates.NS, "store manifest " + mark)), "GenoaQueryManifest_V0.0.3", "Plate shop", "", 0, page)
    d["contents"] = [{"id": str(uuid.uuid5(plates.NS, "store texts " + mark)), "url": f"http://{host}/x/v2/shop/texts-{mark}.json", "type": "Localization", "minClientVersion": "0.0.0", "maxClientVersion": "", "tags": []}]; return d
def search(q, host):
    f = q.get("filter") or ""; types = re.findall(r"contentType eq '([^']+)'", f); out = []
    if "GenoaQueryManifest_V0.0.3" in types: out.append(manifest(host))
    if "BuildplateOffer" in types:
        yes = re.sub(r"not\s*\(?\s*tags/any\([^)]*\)", "", f); tags = re.findall(r"\bt eq '(mce_[a-z]+)'", yes); ids = {x for x in re.findall(r"[0-9a-f]{8}-[0-9a-f-]{27}", f.lower()) if x in OFFERS}
        want = [i for i in OFFERS if (not ids or i in ids) and all(any(t[0] == g[4:] and OFFERS[i] in t[3] for t in TABS) for g in tags)]
        out += [offer(i, n) for n, i in enumerate(want)]
    a = int(q.get("skip") or 0); n = int(q.get("top") or 50); return {"count": len(out), "results": out[a:a + n]}
WARM = []
def warm():
    """make all the 3D pictures in the background, so that a shelf does not have to wait for them"""
    with _lock: d = load()
    for i in OFFERS:
        try: info(d, {"id": i})
        except Exception as e: print(f"           !! store picture of {title(*OFFERS[i])}: {e!r}", flush=True)
def catalog(method, path, body_text, host):
    """/x/v2/catalog/items/search and /x/v2/catalog/items/<id>"""
    p = path.split("?")[0]; tail = p.rsplit("/", 1)[1].lower()
    if not WARM: WARM.append(threading.Thread(target=warm, daemon=True)); WARM[0].start()
    if tail == "search":
        r = search(json.loads(body_text or "{}"), host); kinds = ", ".join(re.findall(r"contentType eq '([^']+)'", body_text)) or "?"
        print(f"           [store] {kinds}: {len(r['results'])} of {r['count']}", flush=True); return r
    if tail in OFFERS: return offer(tail, list(OFFERS).index(tail))
    if tail == manifest(host)["id"]: return manifest(host)
    if "/v2/shop/texts-" in p: print("           [store] the page is ready on the phone (texts fetched)", flush=True); return TEXTS
    if tail: print(f"           [store] nothing known about {p}", flush=True)
    return {}

# ---------------------------------------------------------------- the 3D picture
def question(size):
    """mystery plate: a gold question mark on a dark square"""
    art = ["01110", "10001", "00001", "00110", "00100", "00000", "00100"]; k = max(1, size // 8); subs = {}
    cells = [(x, 0, z, 1) for x in range(size) for z in range(size)]; x0, z0 = (size - 5 * k) // 2, (size - k) // 2
    for r, line in enumerate(art):
        for c, on in enumerate(line):
            if on == "1": cells += [(x0 + c * k + a, 1 + (6 - r) * k + b, z0 + e, 2) for a in range(k) for b in range(k) for e in range(k)]
    for x, y, z, b in cells: subs.setdefault((x >> 4, y >> 4, z >> 4), [0] * 4096)[(x & 15) * 256 + (y & 15) * 16 + (z & 15)] = b
    pal = [{"name": n, "data": 0} for n in ("air", "obsidian", "gold_block")]
    m = {"format_version": 1, "sub_chunks": [{"position": {"x": a, "y": b, "z": c}, "block_palette": pal, "blocks": v} for (a, b, c), v in sorted(subs.items())], "entities": []}
    return base64.b64encode(gzip.compress(json.dumps(m, separators=(",", ":")).encode(), 6)).decode()
def light(model):
    """the same land for the shelf, but less work for the phone: caves nobody can see are filled, the deep underground is cut off. Only the picture, the plate you buy is complete"""
    m = json.loads(gzip.decompress(base64.b64decode(model))); C = {}
    for s in m["sub_chunks"]:
        p, pal = s["position"], [(b["name"], b["data"]) for b in s["block_palette"]]
        for i, v in enumerate(s["blocks"]):
            if v and pal[v][0] != "air": C[p["x"] * 16 + (i >> 8), p["y"] * 16 + (i >> 4 & 15), p["z"] * 16 + (i & 15)] = pal[v]
    if not C: return model
    X, Y, Z = (max(k[a] for k in C) + 3 for a in range(3)); W = Y * Z; air = bytearray(b"\1" * (X * W)); top = {}       # one empty layer all around
    for x, y, z in C:
        air[(x + 1) * W + (y + 1) * Z + z + 1] = 0
        if y > top.get((x, z), -1): top[x, z] = y
    todo = [0]; air[0] = 0; n = X * W                    # everything the outside air reaches
    while todo:
        c = todo.pop()
        for q in (c + 1, c - 1, c + Z, c - Z, c + W, c - W):
            if 0 <= q < n and air[q]: air[q] = 0; todo.append(q)
    for c, a in enumerate(air):
        if a: C[c // W - 1, c % W // Z - 1, c % Z - 1] = ("stone", 0)
    cut = max(0, min(top.values()) - 3); subs = {}
    for (x, y, z), b in C.items():
        if y >= cut: pal, bl = subs.setdefault((x >> 4, y - cut >> 4, z >> 4), ({("air", 0): 0}, [0] * 4096)); bl[(x & 15) * 256 + (y - cut & 15) * 16 + (z & 15)] = pal.setdefault(b, len(pal))
    m["sub_chunks"] = [{"position": {"x": a, "y": b, "z": c}, "block_palette": [{"name": k, "data": v} for k, v in pal], "blocks": bl} for (a, b, c), (pal, bl) in sorted(subs.items())]
    return base64.b64encode(gzip.compress(json.dumps(m, separators=(",", ":")).encode(), 6)).decode()
LIGHT = {}
def info(d, ask):
    import buildplates, game_state
    i = str(ask.get("id", "")).lower(); o = d["offers"].get(i); r = {"id": ask.get("id"), "storeItemType": ask.get("storeItemType", "Buildplates"), "status": "NotFound", "streamVersion": 0, "inventoryCounts": {}}
    if i not in OFFERS: return r
    kind, size = OFFERS[i]; r["streamVersion"] = o["v"]
    if ask.get("streamVersion") == o["v"]: r["status"] = "NotModified"; return r
    model = LIGHT.get((i, o["seed"]))
    if not model:
        with buildplates._lock: model = question(size) if kind == "mystery" else buildplates.real_model(entry(kind, size, o["seed"], "offer_" + i[:8]))[0]
        if kind != "mystery": model = light(model)
        LIGHT[i, o["seed"]] = model
    r.update(status="Found", model=model, buildplateWorldOffset={"x": 0, "y": 33, "z": 0}, buildplateWorldDimension={"x": size, "z": size}, featuredItem=game_state.ITEM_ID.get(ITEM.get(kind)) or game_state.ITEM_ID["grass"]); return r

# ---------------------------------------------------------------- buying
def buy(i, expected):
    """-> (ok, player save)"""
    import game_state
    with _lock:
        sv = game_state.load(); purse(sv)
        if i not in OFFERS: print(f"           [store] unknown offer {i}", flush=True); return False, sv
        kind, size = OFFERS[i]; cost = price(kind, size)
        if expected is not None and int(expected) != cost: print(f"           [store] the game expected {expected} rubies, it costs {cost}: not sold", flush=True); return False, sv
        if sv["rubies"] < cost: print(f"           [store] {title(kind, size)} costs {cost}, you have {sv['rubies']}", flush=True); return False, sv
        d = load(); o = d["offers"][i]; ps = plates.load(); used = {p["key"] for p in ps}; n = 1
        while f"shop{n}" in used or os.path.exists(os.path.join(plates.SAVE_DIR, f"shop{n}.json")): n += 1
        e = entry(kind, size, o["seed"], f"shop{n}"); e.update(name=new_name(e), got=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())); write(plates.LIST_FILE, ps + [e])       # first the plate, then the money
        sv["rubies"] -= cost; game_state.store(sv); o["seed"], o["v"] = random.randrange(1, 2 ** 31), o["v"] + 1; write(FILE, d)
        print(f"           [store] sold {title(kind, size)} for {cost} rubies -> plate {e['key']} '{e['name']}' ({e.get('style') or e['type']}, seed {e['seed']}), {sv['rubies']} left", flush=True); return True, sv
def handle(method, path, body_text):
    if not path.startswith("/api/v1.1/commerce/"):
        if path in ("/api/v1.1/player/rubies", "/api/v1.1/player/splitRubies"):
            import game_state
            with _lock:
                sv = game_state.load()
                if purse(sv): game_state.store(sv)
        return None
    from challenges import env, rubies
    body = json.loads(body_text) if body_text else {}; what = path.rsplit("/", 1)[1]
    if what == "storeItemInfo":
        asks = body if isinstance(body, list) else body.get("items") or body.get("storeItems") or []
        with _lock: d = load()
        r = [info(d, a) for a in asks]; print(f"           [store] models: {len(r)} asked, {sum(1 for x in r if x['status'] == 'Found')} sent", flush=True); return 200, env(r)
    if what in ("purchase", "purchaseV2"):
        ok, sv = buy(str(body.get("itemId", "")).lower(), body.get("expectedPurchasePrice")); up = {"buildplates": int(time.time()), "inventory": int(time.time())} if ok else {}
        return (200 if ok else 400), env(rubies(sv) if what == "purchaseV2" else int(sv["rubies"]), **up)
    return None

if __name__ == "__main__":
    import sys, game_state
    a = sys.argv[1:]
    if a[:1] == ["rubies"]: sv = game_state.load(); purse(sv); sv["rubies"] += int(a[1]); game_state.store(sv)
    if a == ["reroll"]:
        d = load()
        for o in d["offers"].values(): o.update(seed=random.randrange(1, 2 ** 31), v=o["v"] + 1)
        write(FILE, d)
    d = load(); sv = game_state.load(); print("rubies:", sv.get("rubies", 0) if sv.get("purse") else f"{PURSE} once you open the game")
    for i, name, _c, shelf in TABS: print(f"\n{name}"); [print(f"  {title(k, n):24} {price(k, n):3} rubies   seed {d['offers'][oid(k, n)]['seed']}") for k, n in shelf]
