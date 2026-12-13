"""Buildplate list + model (shapes decoded from libgenoa, see notes RE_NOTES 'BUILDPLATES')."""
import base64, json, os, re, uuid

PLATE_ID = str(uuid.uuid5(uuid.UUID("6d1c0a52-1b7e-4c63-9a41-7f3d0c2e5b10"), "buildplate:flat1"))

def flat_model(size=16):
    # one sub-chunk (16x16x16): layer y=0 grass, rest air. idx = x*256 + y*16 + z (layout assumed, verify in game)
    blocks = [0] * 4096
    for x in range(16):
        for z in range(16):
            blocks[x * 256 + 0 * 16 + z] = 1
    model = {"format_version": 1,
             "sub_chunks": [{"position": {"x": 0, "y": 0, "z": 0},
                             "block_palette": [{"name": "air", "data": 0}, {"name": "grass", "data": 0}],
                             "blocks": blocks}],
             "entities": []}
    return base64.b64encode(json.dumps(model, separators=(",", ":")).encode()).decode()

def _env_vec(name, default):
    try: return [float(v) for v in os.environ.get(name, default).split(",")]
    except Exception: return [float(v) for v in default.split(",")]

def plate():
    off = _env_vec("MCE_OFFSET", "8,33,8")                    # plate point that sits at the AR anchor (experiment: centre of chunk (0,0) at the table-plane height)
    bpm = float(os.environ.get("MCE_BPM", "1.0"))            # blocksPerMeter
    return {"id": PLATE_ID, "type": "Survival", "numberOfBlocks": 256, "eTag": "flat1-" + ",".join(str(int(v)) for v in off) + "-" + str(bpm),
            "model": flat_model(), "offset": {"x": off[0], "y": off[1], "z": off[2]},
            "dimension": {"x": 16, "z": 16}, "blocksPerMeter": bpm,
            "surfaceOrientation": "Horizontal", "lastUpdated": "2026-12-06T12:00:00Z",
            "locked": False, "requiredLevel": 0, "order": 0, "isModified": False,
            "templateId": PLATE_ID}

HOST_IP = __import__("os").environ.get("MCE_HOST_IP") or "10.0.2.2"   # default = emulator alias of this PC; real phone: set MCE_HOST_IP (run_server.bat <PC_IP>)
HOST_PORT = 19132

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
    return {"worldId": PLATE_ID, "gameplayMode": c["mode"],
            "offset": {"x": o[0], "y": o[1], "z": o[2]}, "dimension": p["dimension"], "blocksPerMeter": float(c["bpm"]),
            "surfaceOrientation": p["surfaceOrientation"], "isFullSize": bool(c["fullsize"]),
            "templateId": PLATE_ID, "rarity": "Common",
            "breakableItemToItemLootMap": {},
            "snapshotOptions": {"snapshotWorldStorage": "None", "snapshotTriggerConditions": "None"}}

def instance(p):
    bid = p.split("/")[5]
    return {"partitionId": str(uuid.uuid5(uuid.NAMESPACE_URL, "partition")),
            "instanceId": str(uuid.uuid5(uuid.NAMESPACE_URL, "instance:" + bid)),
            "ipV4Address": HOST_IP, "fqdn": HOST_IP, "port": HOST_PORT,
            "serverStatus": "Active", "applicationStatus": "Ready", "serverReady": True,
            "hostCoordinate": {"latitude": 37.4219983, "longitude": -122.084},
            "metadata": "", "roleInstance": "local", "gameplayMetadata": gameplay_metadata()}

def server_record(partition, inst):
    r = instance("/a/b/c/d/" + PLATE_ID + "/instances")
    r["partitionId"], r["instanceId"] = partition, inst
    return r

def handle(method, path):
    p = path.split("?")[0]
    m = re.match(r"^/api/v1\.1/multiplayer/partitions/([0-9a-fA-F-]+)/instances/([0-9a-fA-F-]+)$", p)
    if method == "GET" and m:
        return 200, {"result": server_record(m.group(1), m.group(2)), "expiration": None, "continuationToken": None, "updates": {}}
    if method == "GET" and p == "/api/v1.1/buildplates":
        return 200, {"result": [plate()], "expiration": None, "continuationToken": None, "updates": {}}
    if method == "POST" and re.match(r"^/api/v1\.1/multiplayer/buildplate/[0-9a-fA-F-]+(/play)?/instances$", p):
        return 200, {"result": instance(p), "expiration": None, "continuationToken": None, "updates": {}}
    return None
