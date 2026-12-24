"""Buildplate registry shared by mock_server.py (list/instances) and bedrock_server.py (world).
plates.json = the list, active_plate.json = the last plate the game asked to open, saves/<key>.json = blocks changed on that plate.
Add one:  python plates.py add <key> <size> [style|nether|end] [seed]      styles: plains forest birch flowers darkforest taiga snowy mountains savanna
  jungle swamp desert mesa mushroom island superflat caverns mixed (worldgen2.py). "gen": 2 = made by worldgen2.py; plates without it keep the first generator.
         List:  python plates.py          Rename:  python plates.py name <key> "My castle"   (then restart the game)"""
import json, os, re, sys, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
LIST_FILE, ACTIVE_FILE, SAVE_DIR = os.path.join(HERE, "plates.json"), os.path.join(HERE, "active_plate.json"), os.path.join(HERE, "saves")
NS = uuid.UUID("6d1c0a52-1b7e-4c63-9a41-7f3d0c2e5b10")
DEFAULT = [{"key": "flat1", "size": 16, "type": "overworld", "seed": 1337},
           {"key": "medium", "size": 24, "type": "nether", "seed": 5},
           {"key": "large", "size": 32, "type": "overworld", "seed": 99},
           {"key": "huge", "size": 48, "type": "overworld", "seed": 2024}]

def load():
    try: return json.load(open(LIST_FILE, encoding="utf-8"))
    except FileNotFoundError:
        json.dump(DEFAULT, open(LIST_FILE, "w", encoding="utf-8"), indent=1); return list(DEFAULT)

LANDS = {"darkforest": "Dark Forest", "birch": "Birch Forest", "flowers": "Flower Field", "mixed": "Mixed Lands", "nether": "Nether", "end": "The End", "overworld": "Overworld"}
def land(p): k = p.get("style") or p["type"]; return LANDS.get(k) or k.capitalize()
def name(p):
    """shown on the size label (native/plate_names.c). '|' separates it from the rest of the eTag, so it cannot be in a name"""
    return (p.get("name") or land(p)).replace("|", " ").strip()
def rename(tag, new):
    """new name from the game (native/plate_names.c). tag = the plate's eTag without the name, it starts with <key>-<size>-   Returns the plate, or None"""
    new = " ".join("".join(c for c in new if c >= " " and c != "|").split())[:28].strip(); ps = load()
    p = next((q for q in sorted(ps, key=lambda q: -len(q["key"])) if tag.startswith(f"{q['key']}-{q['size']}-")), None)
    if not p or not new: return None
    p["name"] = new; t = LIST_FILE + ".tmp"
    with open(t, "w", encoding="utf-8") as f: json.dump(ps, f, indent=1)
    os.replace(t, LIST_FILE); return p
def got(p): return p.get("got") or "2026-12-22T12:00:00Z"            # when you got it; the game shows it as "2 days ago", or as a date after a week
def pid(p): return str(uuid.uuid5(NS, "buildplate:" + p["key"]))

def by_id(i): return next((p for p in load() if pid(p) == str(i).lower()), None)

def set_active(i):
    p = by_id(i) or load()[0]
    json.dump({"key": p["key"]}, open(ACTIVE_FILE, "w", encoding="utf-8")); return p

def set_adventure(): json.dump({"key": "adventure"}, open(ACTIVE_FILE, "w", encoding="utf-8"))

def active():
    try: k = json.load(open(ACTIVE_FILE, encoding="utf-8"))["key"]
    except Exception: k = None
    if k == "adventure":                                        # a crystal's world (adventures.py), not in the plate list
        import adventures; e = adventures.entry()
        if e: return e
    ps = load()
    return next((p for p in ps if p["key"] == k), ps[0])

def save_path(p):
    os.makedirs(SAVE_DIR, exist_ok=True); return os.path.join(SAVE_DIR, p["key"] + ".json")

if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "add":
        ps = load(); key, size = a[1], int(a[2]); kind = a[3] if len(a) > 3 else "mixed"
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key) or any(p["key"] == key for p in ps): sys.exit("key must be new, letters/digits/_/- only")
        import worldgen2; dim = kind if kind in ("nether", "end") else "overworld"
        if not 4 <= size <= 96 or (dim == "overworld" and kind not in worldgen2.STYLES): sys.exit("size 4..96, and one of: " + " ".join(worldgen2.STYLES) + " nether end")
        ps.append({"key": key, "size": size, "type": dim, "seed": int(a[4]) if len(a) > 4 else len(ps) * 101 + 11, **({"gen": 2, "style": kind} if dim == "overworld" else {}), "got": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        json.dump(ps, open(LIST_FILE, "w", encoding="utf-8"), indent=1)
    if a and a[0] == "name":
        ps = load(); p = next((q for q in ps if q["key"] == a[1]), None); new = " ".join(a[2:]).strip()
        if not p: sys.exit(f"no plate called {a[1]}")
        if not 1 <= len(new) <= 28 or "|" in new: sys.exit("1 to 28 characters, no |")
        p["name"] = new; json.dump(ps, open(LIST_FILE, "w", encoding="utf-8"), indent=1)
    for p in load(): print(f"{p['key']:10} {name(p):28} {got(p)[:10]} {p['size']:3}x{p['size']:<3} {p.get('style') or p['type']:10} seed {p['seed']}")
