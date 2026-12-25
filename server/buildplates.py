"""Buildplate list + model (shapes decoded from libgenoa, see notes RE_NOTES 'BUILDPLATES')."""
import base64, json, os, re, uuid
import plates

PLATE_ID = str(uuid.uuid5(uuid.UUID("6d1c0a52-1b7e-4c63-9a41-7f3d0c2e5b10"), "buildplate:flat1"))

def flat_model(size=16):
    # preview only: one grass layer of size x size, in 16x16x16 sub-chunks. idx = x*256 + y*16 + z (layout assumed, verify in game)
    subs = []
    for sx in range((size + 15) // 16):
        for sz in range((size + 15) // 16):
            blocks = [0] * 4096
            for x in range(min(16, size - sx * 16)):
                for z in range(min(16, size - sz * 16)): blocks[x * 256 + z] = 1
            subs.append({"position": {"x": sx, "y": 0, "z": sz},
                         "block_palette": [{"name": "air", "data": 0}, {"name": "grass", "data": 0}], "blocks": blocks})
    model = {"format_version": 1, "sub_chunks": subs, "entities": []}
    return base64.b64encode(json.dumps(model, separators=(",", ":")).encode()).decode()

# Real preview for the plate list (23 Dec). Client reader 03318db8: palette of legacy block name + data, blocks[x*256 + y*16 + z], one entry per 16x16x16 piece;
# one unknown name drops the whole preview. Model = base64 of the JSON, plain or gzip (0293094c). The renderer centres it by its own size. MCE_PREVIEW=flat = old grass square.
PREVIEW = os.environ.get("MCE_PREVIEW", "real")
_NAMES = {0: "air", 8: "flowing_water", 9: "water", 10: "flowing_lava", 11: "lava", 83: "reeds", 54: "planks", 130: "obsidian", 146: "planks", 237: "concrete", 169: "glowstone"}      # chests are drawn as plain blocks here
_cache, _lock = {}, __import__("threading").Lock()
# A name or data value the client does not know kills the game: its error message prints a number as text (crash_plates.dmp, 23 Dec: coal_ore data 1).
# So only values inside the client's own limits (registered at 010e3e6c) go out, everything else becomes 0, which every block has.
_C16 = set(range(16))
_OK = {"stone": range(7), "dirt": range(2), "planks": range(6), "sand": range(2), "log": range(12), "log2": (0, 1, 4, 5, 8, 9), "leaves": range(4), "leaves2": range(2), "sandstone": range(4),
       "tallgrass": range(1, 4), "red_flower": range(11), "double_plant": [*range(6), *range(8, 14)], "brown_mushroom_block": _C16, "red_mushroom_block": _C16, "vine": _C16, "pumpkin": range(4),
       "wool": _C16, "carpet": _C16, "concrete": _C16, "stained_glass": _C16, "stained_glass_pane": _C16, "stained_hardened_clay": _C16, "water": _C16, "lava": _C16, "flowing_water": _C16, "flowing_lava": _C16}
def safe(b, m):
    import itemdefs
    n = _NAMES.get(b) or (itemdefs.BLOCK.get(b) or {"name": "stone"})["name"]
    return n, m if m in _OK.get(n, range(8) if n.endswith("_stairs") else ()) else 0
# Finished previews are kept in previews\\, one file per plate: making them all takes 5 s on a PC and longer on the phone. The name changes with the plate, its saved blocks and the code that makes the land.
KEEP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "previews")
_maker = None
def kept_file(e, path):
    import hashlib
    global _maker
    here = os.path.dirname(KEEP)
    if _maker is None: _maker = [f"{n} {os.path.getsize(os.path.join(here, n))}" for n in ("terrain.py", "worldgen.py", "worldgen2.py", "dimgen.py", "structures.py", "blockdefs.py", "buildplates.py") if os.path.exists(os.path.join(here, n))]
    h = hashlib.sha1(json.dumps([_maker, {k: v for k, v in e.items() if k not in ("name", "got")}], sort_keys=True).encode())
    if os.path.exists(path):
        with open(path, "rb") as f: h.update(f.read())
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(e["key"])) + "." + h.hexdigest()[:20]
def read_kept(name):
    try:
        with open(os.path.join(KEEP, name), encoding="ascii") as f: return f.read()
    except OSError: return None
def write_kept(name, model):
    try:
        os.makedirs(KEEP, exist_ok=True); p = os.path.join(KEEP, name)
        with open(p + ".tmp", "w", encoding="ascii") as f: f.write(model)
        os.replace(p + ".tmp", p); all_ = os.listdir(KEEP)
        old = [n for n in all_ if n != name and n.split(".")[0] == name.split(".")[0]]                                         # the same plate before the last change
        if len(all_) > 300: old += sorted((n for n in all_ if n.startswith("offer_")), key=lambda n: os.path.getmtime(os.path.join(KEEP, n)))[:100]
        for n in set(old): os.remove(os.path.join(KEEP, n))
    except OSError: pass
def real_model(e):
    """(model, version): the plate as it is saved right now"""
    path = plates.save_path(e); stamp = int(os.path.getmtime(path)) if os.path.exists(path) else 0
    k = (e["key"], stamp, json.dumps(e, sort_keys=True))
    if k in _cache: return _cache[k], stamp
    kept = kept_file(e, path); model = read_kept(kept)
    if model:
        for old in [q for q in _cache if q[0] == e["key"]]: del _cache[old]
        _cache[k] = model; return model, stamp
    import gzip, terrain
    size = int(e["size"]); lo = -(size // 2); Y0 = 33; H = terrain.H
    w = terrain.World(int(e["seed"]), (lo, lo, size), Y0); w.style = e.get("style", "mixed") if e.get("gen") == 2 and e["type"] == "overworld" else None
    w.load_edits(path); terrain.DIM = e["type"]
    pieces = {}
    for x in range(size):
        for z in range(size):
            bl, da = w.chunk(x + lo >> 4, z + lo >> 4); col = ((x + lo & 15) * 16 + (z + lo & 15)) * H
            for y in range(Y0, H):
                b = bl[col + y]
                if b: pieces.setdefault((x >> 4, y - Y0 >> 4, z >> 4), []).append(((x & 15) * 256 + (y - Y0 & 15) * 16 + (z & 15), b, da[col + y]))
    subs = []
    for (px, py, pz), cells in sorted(pieces.items()):
        pal, blocks = {("air", 0): 0}, [0] * 4096
        for i, b, m in cells:
            blocks[i] = pal.setdefault(safe(b, m), len(pal))
        subs.append({"position": {"x": px, "y": py, "z": pz}, "block_palette": [{"name": n, "data": m} for n, m in pal], "blocks": blocks})
    raw = json.dumps({"format_version": 1, "sub_chunks": subs, "entities": []}, separators=(",", ":")).encode()
    for old in [q for q in _cache if q[0] == e["key"]]: del _cache[old]
    _cache[k] = base64.b64encode(gzip.compress(raw, 6)).decode(); write_kept(kept, _cache[k]); return _cache[k], stamp
def preview(e):
    if PREVIEW != "flat":
        try:
            with _lock: return real_model(e)
        except Exception as ex: print(f"           !! preview of {e['key']} failed, using the flat one: {ex!r}", flush=True)
    return flat_model(int(e["size"])), 0

def _env_vec(name, default):
    try: return [float(v) for v in os.environ.get(name, default).split(",")]
    except Exception: return [float(v) for v in default.split(",")]

def plate(e=None, order=0, full=False):
    e = e or plates.active()
    size, bid = int(e["size"]), plates.pid(e)
    off = _env_vec("MCE_OFFSET", "8,33,8")                    # plate point that sits at the AR anchor (experiment: centre of chunk (0,0) at the table-plane height)
    bpm = float(os.environ.get("MCE_BPM", "1.0"))            # blocksPerMeter
    model, stamp = preview(e) if full else ("", 0)
    return {"id": bid, "type": "Survival", "numberOfBlocks": size * size, "eTag": e["key"] + "-" + str(size) + "-" + ",".join(str(int(v)) for v in off) + "-" + str(bpm) + "-" + PREVIEW + str(stamp) + "|" + plates.name(e),
            "model": model, "offset": {"x": off[0], "y": off[1], "z": off[2]},
            "dimension": {"x": size, "z": size}, "blocksPerMeter": bpm,
            "surfaceOrientation": "Horizontal", "lastUpdated": plates.got(e),
            "locked": False, "requiredLevel": 0, "order": order, "isModified": False,
            "templateId": bid}

HOST_IP = __import__("os").environ.get("MCE_HOST_IP") or "10.0.2.2"   # default = emulator alias of this PC; real phone: set MCE_HOST_IP (run_server.bat <PC_IP>)
HOST_PORT = int(__import__("os").environ.get("MCE_BEDROCK_PORT", "19132"))

GAMEPLAY_META = __import__("os").environ.get("MCE_GAMEPLAY_META", "1") != "0"   # 0 = send null like before (rollback switch)

META_FILE = __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "meta.json")
META_DEFAULT = {"bpm": 16, "offset": [0, 33, 0], "fullsize": False, "mode": "Buildplate",
                "_help": "edit and relaunch only the GAME (read on every request, no backend restart). bpm = blocks per metre (1 = giant, 16 = tabletop); offset = plate point at the AR anchor (plate spans x,z -8..7 so centre is 0,0); mode = Buildplate | BuildplatePlay | SharedBuildplatePlay"}

def meta_cfg():
    """live settings: meta.json next to this file (created with defaults if missing). Env vars MCE_* are no longer used for these."""
    import json as _j
    try:
        cfg = dict(META_DEFAULT); cfg.update(_j.load(open(META_FILE, encoding="utf-8")))
    except FileNotFoundError:
        cfg = dict(META_DEFAULT); open(META_FILE, "w", encoding="utf-8").write(_j.dumps(cfg, indent=1))
    except Exception as e:
        print("           !! meta.json unreadable, using defaults:", e, flush=True); cfg = dict(META_DEFAULT)
    return cfg

def gameplay_metadata():
    """GameplayMetadata object the client parses from the server record (decompile 10 Dec, see notes SERVER_NOTES 31).
    Required keys: worldId gameplayMode offset dimension blocksPerMeter surfaceOrientation isFullSize breakableItemToItemLootMap snapshotOptions.
    gameplayMode: Buildplate | Encounter | BuildplatePlay | SharedBuildplatePlay (unknown string -> 0).
    snapshotOptions: only snapshotTriggerConditions is required (None | PlayerExits | Interval); snapshotWorldStorage None | Buildplate | PlayerAdventure."""
    if not GAMEPLAY_META: return None
    p = plate(); c = meta_cfg()
    o = [float(v) for v in c["offset"]]
    print(f"           [meta] mode={c['mode']} bpm={c['bpm']} offset={o} fullsize={c['fullsize']}", flush=True)
    return {"worldId": p["id"], "gameplayMode": c["mode"],
            "offset": {"x": o[0], "y": o[1], "z": o[2]}, "dimension": p["dimension"], "blocksPerMeter": float(c["bpm"]),
            "surfaceOrientation": p["surfaceOrientation"], "isFullSize": bool(c["fullsize"]),
            "templateId": p["id"], "rarity": "Common", "playerJoinCode": __import__("guests").invite_text(),         # the text of the QR code on the invite screen
            "breakableItemToItemLootMap": {},
            "snapshotOptions": {"snapshotWorldStorage": "None", "snapshotTriggerConditions": "None"}}

def instance(p): return instance_of(p.split("/")[5])
def instance_of(bid):
    return {"partitionId": str(uuid.uuid5(uuid.NAMESPACE_URL, "partition")),
            "instanceId": str(uuid.uuid5(uuid.NAMESPACE_URL, "instance:" + bid)),
            "ipV4Address": HOST_IP, "fqdn": HOST_IP, "port": HOST_PORT,
            "serverStatus": "Active", "applicationStatus": "Ready", "serverReady": True,
            "hostCoordinate": {"latitude": 37.4219983, "longitude": -122.084},
            "metadata": "", "roleInstance": "local", "gameplayMetadata": gameplay_metadata()}

def server_record(partition, inst):
    r = instance("/a/b/c/d/" + plates.pid(plates.active()) + "/instances")
    r["partitionId"], r["instanceId"] = partition, inst
    return r

def handle(method, path):
    p = path.split("?")[0]
    m = re.match(r"^/api/v1\.1/multiplayer/partitions/([0-9a-fA-F-]+)/instances/([0-9a-fA-F-]+)$", p)
    if method == "GET" and m:
        return 200, {"result": server_record(m.group(1), m.group(2)), "expiration": None, "continuationToken": None, "updates": {}}
    if method == "GET" and p == "/api/v1.1/buildplates":
        return 200, {"result": [plate(e, n, True) for n, e in enumerate(plates.load())], "expiration": None, "continuationToken": None, "updates": {}}
    if method == "POST" and re.match(r"^/api/v1\.1/multiplayer/buildplate/[0-9a-fA-F-]+(/play)?/instances$", p):
        e = plates.set_active(p.split("/")[5]); __import__("guests").new_invite()
        print(f"           [plate] opening {e['key']} {e['size']}x{e['size']} {e['type']}", flush=True)
        return 200, {"result": instance(p), "expiration": None, "continuationToken": None, "updates": {}}
    return None
