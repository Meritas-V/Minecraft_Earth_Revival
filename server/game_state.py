"""Stateful game logic for the mock Genoa backend: inventory counts, crafting/smelting slots, instant crafting.
Called from mock_server.py via handle(method, path, body_text) -> (status, dict) or None.
State lives in player_save.json (shared with the hotbar save)."""
import json, re, time, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAVE = HERE / "player_save.json"
RESP = HERE / "responses" / "genoasvc"
NS = uuid.UUID("6d1c0a52-1b7e-4c63-9a41-7f3d0c2e5b10")
ITEM_NAMES = ["dirt", "stone", "cobblestone", "planks", "sand", "gravel", "glass", "log", "grass",
              "apple", "bread", "coal", "iron_ingot", "diamond", "crafting_table", "furnace",
              "stick", "wooden_pickaxe", "stone_pickaxe", "iron_pickaxe", "diamond_pickaxe", "wooden_axe", "stone_axe", "iron_axe", "diamond_axe"]
# the two utility blocks double as catalog items: item id == first utility block id (long-shot experiment 2026-12-06)
import blockdefs, itemdefs
ITEM_NAMES += blockdefs.EXTRA_BLOCK_NAMES + blockdefs.EXTRA_ITEM_NAMES
if itemdefs.FULL: ITEM_NAMES = list(itemdefs.ALL_KEYS)      # 13 Dec: item KEYS ("name" or "name:aux"), see itemdefs.py
ITEM_ID = {n: str(uuid.uuid5(NS, n)) for n in ITEM_NAMES}
ITEM_ID["crafting_table"] = str(uuid.uuid5(NS, "utility:crafting_table_1"))
ITEM_ID["furnace"] = str(uuid.uuid5(NS, "utility:furnace_1"))
ID_ITEM = {v: k for k, v in ITEM_ID.items()}
for _k, _v in itemdefs.PACK_ID.items():
    if _k in ITEM_ID: ITEM_ID[_k] = _v; ID_ITEM[_v] = _k      # the old made-up id still works too
START_COUNT = 64
CRYSTALS = {"adventure_crystal_common": 5, "adventure_crystal_uncommon": 3, "adventure_crystal_rare": 2, "adventure_crystal_epic": 1, "adventure_crystal_legendary": 1}      # a first handful, once
GIVE_NEW = 64 if __import__("os").environ.get("MCE_GIVE_ALL", "0") == "1" else 0
N_CRAFT, N_SMELT = 4, 4          # slots handed to the client (all unlocked)
INSTANT = True                    # every craft/smelt completes immediately, price 0
TS = "2020-01-01T00:00:00Z"

def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def load():
    try:
        return json.loads(SAVE.read_text(encoding="utf-8"))
    except Exception:
        return {}

def write_whole(path, text):
    """write next to it and swap: the file is always complete, even when the app gets killed in the middle"""
    import os
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh: fh.write(text)
    for n in range(20):
        try: os.replace(tmp, path); return
        except PermissionError: time.sleep(.01)                  # Windows: somebody is reading it right now
    os.replace(tmp, path)
def store(d): write_whole(SAVE, json.dumps(d, indent=1))

def block_ids(kind):
    n = N_CRAFT if kind == "crafting" else N_SMELT
    base = "crafting_table" if kind == "crafting" else "furnace"
    # Client parses these map keys as INTEGERS (FUN_012e6c8c, stringstream >> int) and matches them to its own table ids
    # (FUN_02a7e04c). UUID keys gave garbage ids -> tables never matched -> "Tables Full". Use plain small ints "1".."N".
    return [str(i + 1) for i in range(n)]

def empty_slot(kind):
    d = {"sessionId": None, "recipeId": None, "output": None, "escrow": [], "completed": 0, "available": 0,
         "total": 0, "nextCompletionUtc": None, "totalCompletionUtc": None, "state": "Empty",
         "boostState": None, "unlockPrice": None, "streamVersion": 1}
    if kind == "smelting":
        d.update({"fuel": None, "burning": None, "hasSufficientFuel": True, "heatAppliedToCurrentItem": 0})
    return d

def is_unlocked(sv, kind, bid):
    if bid == block_ids(kind)[0]:
        return True
    return bid in sv.get("unlocked", [])

def locked_slot(kind):
    d = empty_slot(kind)
    d["state"] = "Locked"
    d["unlockPrice"] = {"cost": 0, "discount": 0}       # free: "buy" everything for 0
    return d

def get_slot(sv, kind, bid):
    if not is_unlocked(sv, kind, bid):
        return locked_slot(kind)
    return sv.get("slots", {}).get(bid) or empty_slot(kind)

def put_slot(sv, bid, slot):
    sv.setdefault("slots", {})[bid] = slot

def owned(sv):
    o = sv.get("owned")
    if o is None:
        o = {n: START_COUNT for n in ITEM_NAMES}
    for n in ITEM_NAMES:          # items added later (13 Dec: the full item list) start at GIVE_NEW (0 normally, 64 with MCE_GIVE_ALL=1)
        if n not in o: o[n] = max(GIVE_NEW, CRYSTALS.get(n, 0))
    return o

def recipes():
    return json.loads((RESP / "GET_api_v1.1_recipes.json").read_text(encoding="utf-8"))["result"]

def env(result):
    return {"result": result, "expiration": None, "continuationToken": None, "updates": {}}

# ---------- GET builders ----------
def utility_blocks(sv):
    crafting = {b: get_slot(sv, "crafting", b) for b in block_ids("crafting")}
    smelting = {b: get_slot(sv, "smelting", b) for b in block_ids("smelting")}
    r = env({"crafting": crafting, "smelting": smelting})
    # EXPERIMENT (2026-12-06): non-zero stream versions, also announced in the envelope "updates"
    r["updates"] = {"crafting": max(x.get("streamVersion", 1) for x in crafting.values()),
                    "smelting": max(x.get("streamVersion", 1) for x in smelting.values())}
    return r

def fit_hotbar(sv):
    """13 Dec: hotbar counts can never exceed what is owned (crafting/smelting/placing used items up but slots kept their old count);
    several slots of one item share the owned total; empty stacks are dropped."""
    o = owned(sv)
    idn = {ITEM_ID[n]: n for n in ITEM_NAMES}
    left = dict(o)
    out = []
    for sl in sv.get("hotbar", []):
        if sl and sl.get("id") in idn:
            n = idn[sl["id"]]
            have = left.get(n, 0)
            c = min(sl.get("count", 0), have)
            if c <= 0: sl = None
            else: sl = dict(sl, count=c); left[n] = have - c
        out.append(sl)
    return out

def survival(sv):
    base = json.loads((RESP / "GET_api_v1.1_inventory_survival.json").read_text(encoding="utf-8"))
    o = owned(sv)
    hb = fit_hotbar(sv) if "hotbar" in sv else None
    hbsum = {}                        # 13 Dec: the client lists the hotbar stacks ON TOP of the inventory list, so the list must only hold what is NOT in the hotbar
    for sl in (hb or []):
        if sl: hbsum[sl["id"]] = hbsum.get(sl["id"], 0) + sl.get("count", 0)
    st = base["result"]["stackableItems"]
    tmpl = st[0]
    items = []
    for n in ITEM_NAMES:
        e = dict(tmpl); e["id"] = ITEM_ID[n]; e["owned"] = max(0, o.get(n, 0) - hbsum.get(ITEM_ID[n], 0))
        items.append(e)
    base["result"]["stackableItems"] = items
    if hb is not None:
        base["result"]["hotbar"] = hb
    return base

# ---------- crafting / smelting ----------
def _recipe(kind, rid):
    for r in recipes()[kind]:
        if r["id"] == rid:
            return r
    return None

def _pick(body, *names, default=None):
    for n in names:
        if isinstance(body, dict) and n in body and body[n] is not None:
            return body[n]
    return default

def start(kind, bid, body):
    sv = load()
    rid = _pick(body, "recipeId", "recipe_id", "recipe")
    mult = int(_pick(body, "multiplier", "count", "quantity", default=1) or 1)
    r = _recipe(kind, rid)
    slot = get_slot(sv, kind, bid)
    if r is None:
        print(f"           !! {kind} start: unknown recipe {rid!r}", flush=True)
        return 200, env(slot)
    o = owned(sv)
    if kind == "crafting":
        need = []
        for i in r["ingredients"]:      # an ingredient may accept several items (any planks...): use the first one the player has enough of
            alts = [ID_ITEM.get(x) for x in i["items"] if ID_ITEM.get(x)]
            q = i["quantity"] * mult
            need.append((next((a for a in alts if o.get(a, 0) >= q), alts[0] if alts else None), q))
    else:
        need = [(ID_ITEM.get(r["inputItemId"]), mult)]
    for n, q in need:                         # take ingredients (free if the item is not tracked)
        if n:
            o[n] = max(0, o.get(n, 0) - q)
    sv["owned"] = o
    out_n = ID_ITEM.get(r["output"]["itemId"])
    out_q = r["output"]["quantity"] * mult          # total that will be credited on collect
    import stats
    if kind == "crafting": stats.add("craft", out_n, out_q)
    else: stats.add("smelt", f"in:{need[0][0]}", mult); stats.add("smelt_out", out_n, out_q)
    slot.update({"sessionId": _pick(body, "sessionId", default=str(uuid.uuid4())), "recipeId": rid,
                 "output": {"itemId": r["output"]["itemId"], "quantity": r["output"]["quantity"]}, "escrow": [],   # 13 Dec: PER-UNIT quantity; the client multiplies it by "available" (5 sand showed 25 when this held the total)
                 "completed": mult, "available": mult, "total": mult,
                 "nextCompletionUtc": None, "totalCompletionUtc": now(),
                 "state": "Completed", "streamVersion": slot.get("streamVersion", 0) + 1})
    put_slot(sv, bid, slot); store(sv)
    print(f"           -> {kind} {bid[:8]} started: {rid[:8]} x{mult} -> {out_n} x{out_q} (instant)", flush=True)
    return 200, env(slot)

def collect(kind, bid, body):
    sv = load()
    slot = get_slot(sv, kind, bid)
    out = slot.get("output")
    inv = []
    if out:
        n = ID_ITEM.get(out["itemId"])
        o = owned(sv)
        amt = out["quantity"] * max(1, int(slot.get("available") or 1))     # quantity is per unit, "available" = how many are done
        if n:
            o[n] = o.get(n, 0) + amt
        sv["owned"] = o
        inv.append({"id": out["itemId"], "amount": amt})
    ns = empty_slot(kind); ns["streamVersion"] = slot.get("streamVersion", 0) + 1
    put_slot(sv, bid, ns); store(sv)
    if out and n: import journal; journal.log("CraftingJobCompleted" if kind == "crafting" else "SmeltingJobCompleted", [[n, amt]])
    print(f"           -> {kind} {bid[:8]} collected {inv}", flush=True)
    # Rewards parser (FUN_01bc67a8): experiencePoints, rubies, level are INTS (optional keys; null/{} => "not a number"),
    # inventory = [GrantedItem {id: uuid, amount: int}]. Omit level.
    return 200, env({"rewards": {"inventory": inv, "rubies": 0, "experiencePoints": 0,
                                 "buildplates": [], "challenges": [], "personaItems": [], "utilityBlocks": []}})

def stop(kind, bid, body):
    sv = load()
    slot = get_slot(sv, kind, bid)
    ns = empty_slot(kind); ns["streamVersion"] = slot.get("streamVersion", 0) + 1
    put_slot(sv, bid, ns); store(sv)
    return 200, env(ns)

def unlock(kind, bid, body):
    sv = load()
    ul = sv.setdefault("unlocked", [])
    if bid not in ul:
        ul.append(bid)
    store(sv)
    print(f"           -> {kind} {bid[:8]} UNLOCKED (free)", flush=True)
    return 200, env(get_slot(sv, kind, bid))

def simple(kind, bid, body):
    sv = load()
    return 200, env(get_slot(sv, kind, bid))

ROUTE = re.compile(r"^/api/v1\.1/(crafting|smelting)/([^/]+)(?:/(\w+))?$")

# Player level. Shape from CharacterProfile parser (FUN_01ca8324): totalExperience, level,
# currentLevelExperience, experienceRemaining = required ints; health, healthPercentage,
# levelDistribution = optional. XP numbers are made up (real level curve unknown).
PLAYER_LEVEL = 50
PROFILE_RE = re.compile(r"^/api/v1\.1/player/profile/[0-9A-Fa-f]{8,}$")

# health is shared with the Bedrock server through player_state.json: {"health": 0-20, "eaten": total healing from food}
STATE = HERE / "player_state.json"
MAX_HP = 20.0
CONSUME_RE = re.compile(r"^/api/v1\.1/inventory/survival/([0-9A-Fa-f-]{36})/consume$")
def player_state():
    try: d = json.loads(STATE.read_text()); return {"health": float(d["health"]), "eaten": float(d.get("eaten", 0))}
    except (OSError, ValueError, KeyError): return {"health": MAX_HP, "eaten": 0.0}
def consume(item):
    """eat one: takes it out of the inventory and adds its healing. Answer = the player profile, the client reads healthPercentage from it (02e13f0c)"""
    sv = load(); name = ID_ITEM.get(item); o = owned(sv)
    heal = itemdefs.FOOD_HEAL.get(itemdefs.split(name)[0], 1) if name and itemdefs.split(name)[0] in itemdefs.FOOD else 0
    if not heal or o.get(name, 0) <= 0:
        print(f"           [eat] {name or item}: not food or none left", flush=True); return 200, character_profile()
    o[name] -= 1; sv["owned"] = o; sv["hotbar"] = fit_hotbar(sv); store(sv)
    import stats; stats.add("eat", itemdefs.split(name)[0])
    st = player_state(); st["eaten"] += heal; st["health"] = min(MAX_HP, st["health"] + heal)
    tmp = STATE.with_suffix(".tmp2"); tmp.write_text(json.dumps(st)); tmp.replace(STATE)
    print(f"           [eat] {name} +{heal} -> health {st['health']:.0f}, {o[name]} left", flush=True)
    return 200, character_profile()

def character_profile():
    hp = player_state()["health"]
    return env({"health": int(round(hp)), "healthPercentage": hp / MAX_HP,      # a 0-1 fraction: the bar code multiplies it by the maximum health (02e12c60)
                "totalExperience": 125000, "level": PLAYER_LEVEL,
                "currentLevelExperience": 1250, "experienceRemaining": 2500})

def handle(method, path, body_text):
    sv = None
    import buildplates, adventures, challenges, tappables, journal, guests, store as shop
    if method == "POST" and path == "/api/v1.1/mod/plate-name":              # our own code in the app: "<plate>|<new name>"
        import plates; tag, _, new = (body_text or "").partition("|"); p = plates.rename(tag, new)
        print(f"           [name] {tag.split('-')[0]}: " + (f"now called '{p['name']}'" if p else "not saved, unknown plate or empty name"), flush=True); return (200 if p else 400), env(bool(p))
    r = shop.handle(method, path, body_text) or adventures.handle(method, path, body_text) or challenges.handle(method, path, body_text) or tappables.handle(method, path, body_text) or journal.handle(method, path, body_text) or guests.handle(method, path, body_text)
    if r: return r
    r = buildplates.handle(method, path)
    if r:
        print(f"           [buildplates] {method} {path}", flush=True)
        return r
    m = CONSUME_RE.match(path)
    if m and method == "POST":
        print(f"           [eat] body={(body_text or '')[:200]}", flush=True)
        return consume(m.group(1))
    if method == "GET" and PROFILE_RE.match(path):
        return 200, character_profile()
    if method == "GET" and path == "/api/v1.1/player/utilityBlocks":
        return 200, utility_blocks(load())
    if method == "GET" and path == "/api/v1.1/inventory/survival":
        return 200, survival(load())
    m = ROUTE.match(path)
    if not m:
        return None
    kind, bid, act = m.group(1), m.group(2), m.group(3)
    try:
        body = json.loads(body_text) if body_text else {}
    except Exception:
        body = {}
    print(f"           [{kind}] {method} {act or 'get'} body={body_text[:300]}", flush=True)
    if bid == "finish" and act == "price":
        return 200, env({"cost": 0, "discount": 0})
    if act == "start":
        return start(kind, bid, body)
    if act == "collectItems":
        return collect(kind, bid, body)
    if act == "stop":
        return stop(kind, bid, body)
    if act == "unlock":
        return unlock(kind, bid, body)
    if act in ("finish", "addFuel", None):
        return simple(kind, bid, body)
    return None
