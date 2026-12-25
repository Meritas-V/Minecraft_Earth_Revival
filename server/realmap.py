"""The ground on the map. Draws the /tile/16 pictures from OpenStreetMap data (c) OpenStreetMap contributors, ODbL.
The game reads one number out of every pixel: red & 15 = kind of ground (table KIND). notes RE_NOTES.txt "24 Dec MAP TILES CRACKED".
Data is fetched once per block (8x8 tiles, about 2.8 km) and kept in mapdata\\, after that no internet is needed. Without data and without internet: made-up land.
Save an area before you go somewhere:  python realmap.py <lat> <lon> [km]"""
import gzip, json, math, os, random, struct, sys, threading, time, urllib.error, urllib.parse, urllib.request, zlib
HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, "mapdata")
URLS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
S = 256 if os.environ.get("MCE_MAP_FINE") == "1" else 128        # pixels per tile side, 128 = about 2.7 m each in Denmark
BZ, PER = 13, 8         # a block is a zoom 13 tile = 8x8 of the game's zoom 16 tiles
# Ours (native\\map_look.c changes the colours and heights in the game): 14 house, 15 big building, 0 church or tower. So plain ground is 11 now, which is also what the game shows while a tile loads.
KIND = {"tall": 0, "big": 15, "house": 14, "restricted": 11, "major": 1, "minor": 2, "service": 3, "walkway": 4, "mountain": 5, "beach": 6, "pier": 7, "footpath": 8, "water": 9, "sport": 10, "private": 11, "public": 12, "forest": 13, "base": 11}
TALL = {"church", "cathedral", "castle", "tower", "water_tower", "silo", "chimney", "bell_tower", "lighthouse", "windmill"}
BIG = {"apartments", "dormitory", "hospital", "hotel", "office", "commercial", "industrial", "retail", "school", "university", "college", "warehouse", "public", "civic", "government", "train_station", "supermarket", "sports_hall", "sports_centre", "stadium", "parking", "palace", "monastery"}
ROAD = {"motorway": ("major", 16), "trunk": ("major", 14), "primary": ("major", 12), "secondary": ("major", 10), "tertiary": ("major", 9), "motorway_link": ("major", 8), "trunk_link": ("major", 8), "primary_link": ("major", 8), "secondary_link": ("major", 8), "tertiary_link": ("major", 8),
        "residential": ("minor", 7), "unclassified": ("minor", 7), "living_street": ("minor", 7), "road": ("minor", 7), "service": ("service", 4), "pedestrian": ("walkway", 6), "footway": ("footpath", 3), "path": ("footpath", 3), "cycleway": ("footpath", 3), "steps": ("footpath", 3), "bridleway": ("footpath", 3), "track": ("footpath", 3)}
AREA = {"landuse": {"forest": "forest", "residential": "private", "farmyard": "private", "industrial": "private", "commercial": "private", "retail": "private", "grass": "public", "meadow": "public", "recreation_ground": "public", "village_green": "public", "cemetery": "public", "orchard": "forest", "vineyard": "forest", "allotments": "public",
                    "basin": "water", "reservoir": "water", "quarry": "mountain", "military": "restricted", "railway": "mountain"},
        "natural": {"wood": "forest", "scrub": "forest", "heath": "public", "grassland": "public", "water": "water", "bay": "water", "beach": "beach", "sand": "beach", "bare_rock": "mountain", "scree": "mountain", "shingle": "mountain", "cliff": None, "wetland": "public"},
        "leisure": {"park": "public", "garden": "public", "pitch": "sport", "track": "sport", "stadium": "sport", "sports_centre": "sport", "golf_course": "sport", "playground": "beach", "nature_reserve": None, "swimming_pool": "water", "marina": None},
        "amenity": {"parking": "service", "school": "public", "university": "public", "hospital": "public", "kindergarten": "public"}, "waterway": {"riverbank": "water", "dock": "water"}, "man_made": {"pier": "pier", "breakwater": "mountain", "groyne": "mountain"}}
STREAM = {"river": 12, "canal": 8, "stream": 3, "ditch": 0, "drain": 0}
ORDER = ["footpath", "walkway", "service", "minor", "major"]
_lock, _locks, _mem, _failed, _tiles, _areas = threading.Lock(), {}, {}, {}, {}, {}

def lonlat(x, y, z): n = 1 << z; return x / n * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
def world(lat, lon):
    """-> tile numbers (zoom 16) with a fraction"""
    n = 1 << 16; return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n

# ---------------------------------------------------------------- getting the data
def fetch(bx, by):
    m = .02; w, n = lonlat(bx - m, by - m, BZ); e, s = lonlat(bx + 1 + m, by + 1 + m, BZ)
    keys = ["highway", "building", "natural", "landuse", "leisure", "waterway", "man_made", "railway"]
    q = f"[out:json][timeout:90][bbox:{s:.6f},{w:.6f},{n:.6f},{e:.6f}];(" + "".join(f'way["{k}"];' for k in keys) + 'way["amenity"~"^(parking|school|university|hospital|kindergarten)$"];);out tags geom;(' + "".join(f'relation["type"="multipolygon"]["{k}"];' for k in ("building", "natural", "landuse", "leisure", "waterway")) + ");out geom;"
    c = lonlat(bx + .5, by + .5, BZ); q += f"is_in({c[1]:.6f},{c[0]:.6f})->.a;(" + "".join(f'way(pivot.a)["{k}"];rel(pivot.a)["type"="multipolygon"]["{k}"];' for k in ("natural", "landuse", "leisure")) + ");out geom;"        # and whatever is so big that the block lies completely inside
    err = None
    for u in URLS:
        try:
            rq = urllib.request.Request(u, urllib.parse.urlencode({"data": q}).encode(), {"User-Agent": "MinecraftEarthOffline/1.0 (hobby project, one small area)", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(rq, timeout=100) as r: b = r.read(); b = gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b
            d = json.loads(b)
            if "remark" in d and "error" in d["remark"].lower(): raise ValueError(d["remark"][:120])
            return simplify(d["elements"])
        except (OSError, ValueError) as ex: err = ex
    raise err
def simplify(elements):
    """OSM things -> [what, width in metres (0 = filled), [lines]], positions in tile numbers"""
    out, seen = [], set()
    def line(g): return [[round(c, 5) for c in world(p["lat"], p["lon"])] for p in g if p]
    for o in elements:
        if (o["type"], o["id"]) in seen: continue
        seen.add((o["type"], o["id"])); t = o.get("tags") or {}
        if o["type"] == "way": lines = [line(o.get("geometry") or [])]
        else: lines = [line(m.get("geometry") or []) for m in o.get("members", []) if m.get("type") == "way"]
        lines = [l for l in lines if len(l) > 1]
        if not lines: continue
        closed = o["type"] == "relation" or lines[0][0] == lines[0][-1]
        if t.get("natural") == "coastline": out.append(["coast", 0, lines]); continue
        if t.get("location") == "underground" or t.get("tunnel") in ("yes", "culvert") : continue
        if t.get("building", "no") != "no":
            k = closed and house(t, lines, o)
            if k: out.append([k, 0, lines])
            continue
        h = ROAD.get(t.get("highway", ""))
        if h: out.append([h[0], 0 if closed and t.get("area") == "yes" else h[1], lines]); continue
        if t.get("railway") in ("rail", "light_rail", "narrow_gauge"): out.append(["mountain", 4, lines]); continue
        if STREAM.get(t.get("waterway")): out.append(["water", STREAM[t["waterway"]], lines]); continue
        k = next((AREA[a][t[a]] for a in ("leisure", "natural", "amenity", "landuse", "waterway", "man_made") if t.get(a) in AREA[a] and AREA[a][t[a]]), None)
        if k and closed: out.append([k, 0, lines])
        elif k in ("pier", "mountain") and t.get("man_made"): out.append([k, 5, lines])
    return out
def house(t, lines, o):
    """house, big or tall, from what OSM says about floors, height and use, else from the ground area. None = a roof on posts or something tiny"""
    b = t["building"]; x0, y0 = lines[0][0]; lat = math.atan(math.sinh(math.pi * (1 - 2 * y0 / 65536))); m2 = sum(abs(sum((a[0] - x0) * (c[1] - y0) - (c[0] - x0) * (a[1] - y0) for a, c in zip(l, l[1:]))) for l in lines) / 2 * (40075017 * math.cos(lat) / 65536) ** 2
    def num(k):
        try: return float(str(t.get(k, "")).replace(",", ".").split()[0])
        except (ValueError, IndexError): return 0
    floors = num("building:levels") or num("height") / 3
    if b in ("roof", "carport", "canopy") or m2 < 15: return None
    if floors >= 7 or b in TALL or t.get("man_made") in ("tower", "silo", "chimney", "water_tower", "lighthouse") or t.get("historic") in ("castle", "church"): return "tall"
    return "big" if floors >= 3 or (not floors and b in BIG) or m2 > 700 else "house"
def path(bx, by): return os.path.join(DATA, f"{bx}_{by}.v2.json.gz")
def block(bx, by, wait=True):
    """the data of a block, or None"""
    k = (bx, by)
    with _lock:
        if k in _mem: return _mem[k]
        l = _locks.setdefault(k, threading.Lock())
    with l:
        if k in _mem: return _mem[k]
        d = None
        if os.path.isfile(path(bx, by)):
            try:
                with gzip.open(path(bx, by), "rt", encoding="utf-8") as fh: d = json.load(fh)
            except (OSError, ValueError, EOFError): d = None
        if d is None:
            if time.time() < _failed.get(k, 0): return None
            t = time.time(); print(f"           [map] fetching block {bx}_{by} from OpenStreetMap...", flush=True)
            try: d = fetch(bx, by)
            except (OSError, ValueError) as ex:
                _failed[k] = time.time() + 120; print(f"           [map] block {bx}_{by}: {type(ex).__name__}: {ex}", flush=True)
                if isinstance(ex, (urllib.error.HTTPError, TimeoutError, ValueError)): raise Busy() from ex
                return None
            os.makedirs(DATA, exist_ok=True)
            with gzip.open(path(bx, by) + ".tmp", "wt", encoding="utf-8") as fh: json.dump(d, fh, separators=(",", ":"))
            os.replace(path(bx, by) + ".tmp", path(bx, by)); print(f"           [map] block {bx}_{by}: {len(d)} things, {time.time() - t:.0f} s, saved", flush=True)
        things = [prepare(x) for x in d]
        with _lock:
            while len(_mem) >= 12: _mem.pop(next(iter(_mem)))
            _mem[k] = things
        return things
class Busy(Exception): "the map server is there but has no time for us: the game should ask again, not keep a made-up tile"
def prepare(x):
    xs, ys = [p[0] for l in x[2] for p in l], [p[1] for l in x[2] for p in l]
    size = sum(abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip([[p[0] - xs[0], p[1] - ys[0]] for p in l], [[p[0] - xs[0], p[1] - ys[0]] for p in l[1:]]))) for l in x[2])
    return x[0], x[1], x[2], (min(xs), min(ys), max(xs), max(ys)), size

# ---------------------------------------------------------------- drawing, everything in pixels of the tile
def fill(px, lines, v):
    """even-odd, so holes and rings made of several pieces come out right"""
    rows = [[] for _ in range(S)]
    for l in lines:
        for (x0, y0), (x1, y1) in zip(l, l[1:]):
            if y0 == y1: continue
            if y0 > y1: x0, y0, x1, y1 = x1, y1, x0, y0
            a, b = max(0, math.ceil(y0 - .5)), min(S - 1, math.ceil(y1 - .5) - 1); k = (x1 - x0) / (y1 - y0)
            for y in range(a, b + 1): rows[y].append(x0 + (y + .5 - y0) * k)
    for y, r in enumerate(rows):
        r.sort()
        for a, b in zip(r[::2], r[1::2]):
            i, j = max(0, math.ceil(a - .5)), min(S, math.ceil(b - .5))
            if j > i: px[y * S + i:y * S + j] = bytes([v]) * (j - i)
def stroke(px, lines, w, v):
    r = max(w / 2, .72)
    for l in lines:
        for (x0, y0), (x1, y1) in zip(l, l[1:]):
            if max(x0, x1) < -r or min(x0, x1) > S + r or max(y0, y1) < -r or min(y0, y1) > S + r: continue
            dx, dy = x1 - x0, y1 - y0; q = dx * dx + dy * dy
            for y in range(max(0, int(min(y0, y1) - r)), min(S, int(max(y0, y1) + r) + 1)):
                cy = y + .5; lo, hi = min(x0, x1) - r, max(x0, x1) + r
                if abs(dy) > 1e-9:                                         # only the stretch near the line, long slanted ones would cost a lot otherwise
                    e = r * math.sqrt(q) / abs(dy) + abs(dx / dy); c = x0 + (cy - y0) * dx / dy; lo, hi = max(lo, c - e), min(hi, c + e)
                for x in range(max(0, int(lo)), min(S, int(hi) + 1)):
                    cx = x + .5; t = ((cx - x0) * dx + (cy - y0) * dy) / q if q else 0; t = 0 if t < 0 else 1 if t > 1 else t
                    if (cx - x0 - t * dx) ** 2 + (cy - y0 - t * dy) ** 2 <= r * r: px[y * S + x] = v
def wet(coast, x, y):
    """is this point in the sea? OSM draws the coast with the land on the left. Looks at the nearest piece; at a corner both pieces count"""
    best = (1e30,)
    for l in coast:
        for i in range(len(l) - 1):
            x0, y0 = l[i]; x1, y1 = l[i + 1]; dx, dy = x1 - x0, y1 - y0; q = dx * dx + dy * dy
            if not q: continue
            t = ((x - x0) * dx + (y - y0) * dy) / q; t = 0 if t < 0 else 1 if t > 1 else t; d = (x - x0 - t * dx) ** 2 + (y - y0 - t * dy) ** 2
            if d < best[0]: best = (d, l, i, t)
    if len(best) < 4: return False
    _, l, i, t = best; j = i if 0 < t < 1 else i - 1 if t == 0 else i + 1
    if j < 0 or j >= len(l) - 1: j = (len(l) - 2 if j < 0 else 0) if l[0] == l[-1] else i
    n = [0, 0]
    for k in (i, j):
        dx, dy = l[k + 1][0] - l[k][0], l[k + 1][1] - l[k][1]; q = math.hypot(dx, dy) or 1; n[0] += -dy / q; n[1] += dx / q      # to the right of the direction, y goes down
    px, py = (l[i][0] + t * (l[i + 1][0] - l[i][0]), l[i][1] + t * (l[i + 1][1] - l[i][1])); return (x - px) * n[0] + (y - py) * n[1] > 0
def join(lines):
    """coast pieces that continue each other -> one line"""
    lines = [list(l) for l in lines]; start = {tuple(l[0]): l for l in lines}; out, used = [], set()
    ends = {tuple(l[-1]) for l in lines}
    for l in [l for l in lines if tuple(l[0]) not in ends] + lines:
        if id(l) in used: continue
        used.add(id(l)); whole = list(l)
        while (n := start.get(tuple(whole[-1]))) is not None and id(n) not in used: used.add(id(n)); whole += n[1:]
        out.append(whole)
    return out
def sea(px, coast):
    v, wall = KIND["water"], bytearray(S * S); near = [l for l in coast if any(-S < x < 2 * S and -S < y < 2 * S for x, y in l)]
    if near: stroke(wall, near, 0, 1)
    seen = bytearray(wall)
    for s in range(S * S):
        if seen[s]: continue
        seen[s] = 1; todo = [s]; part = []
        while todo:
            i = todo.pop(); part.append(i); x = i % S
            for j in ((i - 1) if x else -1, (i + 1) if x < S - 1 else -1, i - S, i + S):
                if 0 <= j < S * S and not seen[j]: seen[j] = 1; todo.append(j)
        pick = part[::max(1, len(part) // 5)][:5]
        if sum(wet(coast, i % S + .5, i // S + .5) for i in pick) * 2 > len(pick):
            for i in part: px[i] = v
def draw(tx, ty, things):
    px = bytearray([KIND["base"]]) * (S * S); m = .06; near = [t for t in things if t[3][0] < tx + 1 + m and t[3][2] > tx - m and t[3][1] < ty + 1 + m and t[3][3] > ty - m]
    met = 2 * math.pi * 6378137 * math.cos(math.radians(lonlat(tx, ty + .5, 16)[1])) / 65536 / S            # metres per pixel
    def here(lines): return [[((x - tx) * S, (y - ty) * S) for x, y in l] for l in lines]
    coast = [l for t in things if t[0] == "coast" for l in t[2]]
    if coast: sea(px, join(here(coast)))
    for t in sorted((t for t in near if not t[1] and t[0] not in ("coast", "house", "big", "tall")), key=lambda t: -t[4]): fill(px, here(t[2]), KIND[t[0]])
    for t in near:
        if t[1] and t[0] not in ORDER: stroke(px, here(t[2]), t[1] / met, KIND[t[0]])
    for k in ORDER:
        for t in near:
            if t[0] == k and t[1]: stroke(px, here(t[2]), t[1] / met, KIND[k])
    for k in ("house", "big", "tall"):
        for t in near:
            if t[0] == k: fill(px, here(t[2]), KIND[k])
    return px

def ground(lat, lon):
    """what the map shows at a place: forest, public, water, mountain, beach... None = nothing special, "" = no data here (yet). Never goes online"""
    x, y = world(lat, lon); b = (int(x) // PER, int(y) // PER)
    if b not in _mem and not os.path.isfile(path(*b)): return ""
    try: things = block(*b)
    except Busy: return ""
    if things is None: return ""
    if b not in _areas:
        if len(_areas) > 12: _areas.clear()
        _areas[b] = sorted((t for t in things if not t[1] and t[0] not in ("coast", "house", "big", "tall")), key=lambda t: t[4])
    for t in _areas[b]:                                                   # smallest first, that is the one drawn on top
        if t[3][0] <= x <= t[3][2] and t[3][1] <= y <= t[3][3]:
            n = 0
            for l in t[2]:
                for (x0, y0), (x1, y1) in zip(l, l[1:]):
                    if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0): n += 1
            if n & 1: return t[0]
    return None

# ---------------------------------------------------------------- made-up land
def noise(x, y, seed):
    def at(i, j): h = (i * 374761393 + j * 668265263 + seed * 1442695041) & 0xffffffff; h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff; return ((h ^ (h >> 16)) & 0xffff) / 65535
    i, j = math.floor(x), math.floor(y); u, v = x - i, y - j; u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
    return (at(i, j) * (1 - u) + at(i + 1, j) * u) * (1 - v) + (at(i, j + 1) * (1 - u) + at(i + 1, j + 1) * u) * v
def made_up(tx, ty):
    px = bytearray(S * S); f = lambda x, y, s, sc: noise(x / sc, y / sc, s) * .6 + noise(x / sc * 2.1, y / sc * 2.1, s + 1) * .28 + noise(x / sc * 4.3, y / sc * 4.3, s + 2) * .12
    for j in range(0, S, 2):
        for i in range(0, S, 2):
            x, y = tx * S + i, ty * S + j; h, w, p = f(x, y, 1, 420), f(x, y, 11, 150), f(x, y, 21, 330)
            k = "water" if h < .34 else "beach" if h < .365 else "mountain" if h > .72 else "footpath" if abs(p - .5) < .006 else "forest" if w > .56 else "public" if w > .44 else "base"
            for q in (0, 1, S, S + 1): px[j * S + i + q] = KIND[k]
    return px

def png(px):
    raw = b"".join(b"\0" + bytes(c for v in px[y * S:y * S + S] for c in (v * 17, 0, 0)) for y in range(S))          # v*17: the same number in both halves of the byte, so every reader in the game gets the same row
    def chunk(t, d): c = struct.pack(">I", len(d)) + t + d; return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", S, S, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
def tile(x, y):
    """-> PNG, what it is. Raises Busy when the game should ask again later"""
    k = (x, y)
    if k in _tiles: return _tiles[k], "map (ready)"
    things = block(x // PER, y // PER)
    if things is None: return png(made_up(x, y)), "made-up land"
    b = png(draw(x, y, things))
    if len(_tiles) > 600: _tiles.clear()
    _tiles[k] = b; return b, "map"

if __name__ == "__main__":
    a = [float(v) for v in sys.argv[1:4]]
    if len(a) < 2: print(__doc__); sys.exit()
    km = a[2] if len(a) > 2 else 3; x, y = world(a[0], a[1]); r = km * 1000 / (40075017 * math.cos(math.radians(a[0])) / 65536)
    todo = [(bx, by) for by in range(int(y - r) // PER, int(y + r) // PER + 1) for bx in range(int(x - r) // PER, int(x + r) // PER + 1)]; print(f"{len(todo)} blocks for {km:g} km around {a[0]}, {a[1]}")
    for i, k in enumerate(todo):
        have = os.path.isfile(path(*k)); ok = False
        for n in range(3):
            _failed.clear()
            try: ok = block(*k) is not None
            except Busy: ok = False
            if ok: break
            time.sleep(10)
        print(f"  {i + 1}/{len(todo)}  {k[0]}_{k[1]}  {'was there' if have else 'saved' if ok else 'FAILED, run it again later'}")
        if not have: time.sleep(2)
