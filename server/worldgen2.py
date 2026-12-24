"""Second overworld generator (23 Dec): one style per plate, and placement rules like the real game's.
Used by plates with "gen": 2 in plates.json; older plates keep worldgen.py, because their saved block changes sit on that terrain.
Order: shape -> rock pockets -> ores in veins -> caves -> top layers -> dungeon / well -> trees -> plants -> snow and ice.
Everything is a pure function of (seed, position), so chunks join up in any order. Legacy ids + 4 bit data, index (x*16+z)*H + y."""
import math, random
H, SEA, LAVA_TOP, SNOWLINE = 96, 14, 3, 37          # heights are counted from the bottom layer of the plate
AIR, STONE, GRASS, DIRT, COBBLE, BEDROCK, WATER, LAVA, SAND, GRAVEL = 0, 1, 2, 3, 4, 7, 9, 11, 12, 13
LOG, LEAVES, SANDSTONE, TALL, DEAD, YELLOW, RED, BROWNM, REDM, MOSSY = 17, 18, 24, 31, 32, 37, 38, 39, 40, 48
CHEST, SNOW, ICE, CACTUS, CLAY, CANE, PUMPKIN, HUGE_B, HUGE_R, MELON, VINE, MYCEL, LILY = 54, 78, 79, 81, 82, 83, 86, 99, 100, 103, 106, 110, 111
TERRA, LEAVES2, LOG2, HARD, DOUBLE, PODZOL = 159, 161, 162, 172, 175, 243
SOFT = {AIR, TALL, DEAD, YELLOW, RED, BROWNM, REDM, SNOW, VINE, DOUBLE}

# style: biome id for the client (grass / leaf colour), ground height, hilliness, top, filler, trees [(kind, chance per block)], river
def B(cid, base, amp, trees=(), top=(GRASS, 0), under=(DIRT, 0), river=True, **k): return dict(cid=cid, base=base, amp=amp, trees=trees, top=top, under=under, river=river, **k)
BIOMES = {
 "plains":    B(1, 18, 5, [("oak", .0025), ("bigoak", .0008)], grass=.16, flowers=.02, pumpkin=True),
 "forest":    B(4, 19, 8, [("oak", .022), ("birch", .010), ("bigoak", .004)], grass=.09, flowers=.015, shrooms=.004, pumpkin=True),
 "birch":     B(27, 19, 8, [("birch", .030)], grass=.09, flowers=.02),
 "flowers":   B(132, 18, 6, [("oak", .008), ("birch", .005)], grass=.08, flowers=.22, tall=.02),
 "darkforest":B(29, 18, 5, [("darkoak", .030), ("oak", .006), ("hugebrown", .003), ("hugered", .003)], grass=.06, shrooms=.02, tall=.004),
 "taiga":     B(5, 20, 9, [("spruce", .026), ("pine", .010)], fern=.12, podzol=True, shrooms=.006, pumpkin=True),
 "snowy":     B(12, 18, 6, [("spruce", .010)], snow=True),
 "mountains": B(3, 24, 26, [("spruce", .008), ("oak", .003)], rocky=True, grass=.04),
 "savanna":   B(35, 19, 5, [("acacia", .009), ("oak", .0015)], grass=.30, coarse=True),
 "jungle":    B(21, 19, 9, [("jungle", .030), ("bush", .035), ("bigoak", .004)], grass=.18, fern=.05, melon=True, tall=.02),
 "swamp":     B(6, 14, 3, [("swampoak", .014)], grass=.08, orchid=.02, shrooms=.012, lily=.09, river=False),
 "desert":    B(2, 18, 6, [("cactus", .010)], top=(SAND, 0), under=(SAND, 0), rock=(SANDSTONE, 0), dead=.015, river=False),
 "mesa":      B(37, 22, 22, [("cactus", .005)], top=(SAND, 1), under=(HARD, 0), bands=True, dead=.02, river=False),
 "mushroom":  B(14, 19, 9, [("hugebrown", .010), ("hugered", .010)], top=(MYCEL, 0), shrooms=.03),
 "island":    B(1, 17, 5, [("oak", .012)], grass=.12, flowers=.02, island=True, river=False),
 "superflat": B(1, 4, 0, river=False),                                     # bedrock, 2 dirt, grass, see chunk()
 "caverns":   B(3, 30, 8, [("oak", .006), ("spruce", .006)], grass=.10, rocky=True, bigcaves=True),
}
MIXED = {(0, 0): "snowy", (0, 1): "taiga", (1, 0): "plains", (1, 1): "forest", (2, 0): "desert", (2, 1): "swamp"}
STYLES = list(BIOMES) + ["mixed"]
BANDS = [(HARD, 0), (TERRA, 1), (TERRA, 1), (HARD, 0), (TERRA, 4), (TERRA, 0), (HARD, 0), (TERRA, 14), (TERRA, 12), (TERRA, 1), (TERRA, 8), (HARD, 0)]
# ore: (id, veins per chunk, blocks per vein, lowest, highest layer). Same order of rarity as vanilla, squeezed into the ~20-40 layers a plate has.
ORES = [(16, 9, 9, 4, 60), (15, 7, 6, 3, 30), (14, 1.3, 6, 2, 14), (73, 2.2, 5, 2, 9), (21, 1.0, 5, 3, 14), (56, 0.9, 4, 2, 8)]
POCKETS = [((DIRT, 0), 1.6, 20), ((GRAVEL, 0), 1.2, 18), ((STONE, 1), 1.6, 24), ((STONE, 3), 1.6, 24), ((STONE, 5), 1.6, 24)]
LOOT = [("bread", 1, 3, 10), ("apple", 1, 3, 8), ("coal", 2, 6, 10), ("iron_ingot", 1, 4, 10), ("gold_ingot", 1, 3, 5), ("redstone", 2, 5, 8), ("string", 1, 5, 8), ("bone", 1, 5, 8),
        ("gunpowder", 1, 4, 8), ("rotten_flesh", 1, 5, 8), ("arrow", 3, 9, 7), ("diamond", 1, 2, 2), ("golden_apple", 1, 1, 1), ("iron_sword", 1, 1, 2), ("bucket", 1, 1, 3), ("melon_seeds", 1, 3, 4), ("pumpkin_seeds", 1, 3, 4)]

def _h(x, z, s, salt=0):
    n = (x * 374761393 + z * 668265263 + s * 1442695041 + salt * 1274126177) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return (n ^ (n >> 16)) / 4294967295.0

class Gen:
    def __init__(self, world):
        self.s, self.y0, self.style = world.seed, world.y0, getattr(world, "style", None) or "mixed"
        self.plate = world.plate or (-24, -24, 48); self.c3, self.col, self.bio, self.vein, self.tree = {}, {}, {}, {}, {}
        self.room = self._room(); self.well = self._well()
    def inside(self, x, z, m=0): px, pz, n = self.plate; return px + m <= x < px + n - m and pz + m <= z < pz + n - m
    # ---- noise ----
    def n2(self, x, z, salt):
        x0, z0 = math.floor(x), math.floor(z); fx, fz = x - x0, z - z0; fx, fz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz); s = self.s
        a, b, c, d = _h(x0, z0, s, salt), _h(x0 + 1, z0, s, salt), _h(x0, z0 + 1, s, salt), _h(x0 + 1, z0 + 1, s, salt)
        t = a + (b - a) * fx; return t + (c + (d - c) * fx - t) * fz
    def fbm(self, x, z, salt, o=3):
        t = n = 0.0; a = f = 1.0
        for i in range(o): n += self.n2(x * f, z * f, salt + i * 7) * a; t += a; a *= .5; f *= 2.07
        return n / t
    def n3(self, x, y, z, salt):
        x0, y0, z0 = math.floor(x), math.floor(y), math.floor(z); k = (x0, y0, z0, salt); q = self.c3.get(k)
        if q is None: s = self.s; q = self.c3[k] = [_h(x0 + i, z0 + j, s, salt * 1009 + (y0 + l) * 31) for l in (0, 1) for j in (0, 1) for i in (0, 1)]
        fx, fy, fz = x - x0, y - y0, z - z0; fx, fy, fz = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy), fz * fz * (3 - 2 * fz)
        a = q[0] + (q[1] - q[0]) * fx; a += (q[2] + (q[3] - q[2]) * fx - a) * fz; b = q[4] + (q[5] - q[4]) * fx; b += (q[6] + (q[7] - q[6]) * fx - b) * fz
        return a + (b - a) * fy
    # ---- shape ----
    def biome(self, x, z):
        if self.style != "mixed": return self.style
        k = (x, z); b = self.bio.get(k)
        if b is None:
            t, m = self.fbm(x / 22, z / 22, 11, 2), self.fbm(x / 20, z / 20, 17, 2); b = self.bio[k] = MIXED[(0 if t < .43 else (2 if t > .58 else 1), int(m > .5))]
        return b
    def height(self, x, z):
        """ground height above the bottom layer; the first free cell is y0 + this"""
        if self.style == "superflat": return 4
        k = (x, z); h = self.col.get(k)
        if h is not None: return h
        near = [BIOMES[self.biome(x + dx, z + dz)] for dx, dz in ((0, 0), (4, 0), (-4, 0), (0, 4), (0, -4), (7, 7), (-7, -7))] if self.style == "mixed" else [BIOMES[self.style]]      # no cliffs between biomes
        base, amp = (sum(b[n] for b in near) / len(near) for n in ("base", "amp")); b = near[0]
        n = (self.fbm(x / 26, z / 26, 3) - .5) * 2; hills = (self.n2(x / 9, z / 9, 5) - .5) * 2
        if b.get("rocky") and not b.get("bigcaves"): h = base - 6 + amp * max(0.0, 1 - abs(n) * 2.2) ** 1.3 + hills * 3          # ridges
        elif b.get("bands"): q = (n + .5) * 3; h = base - 6 + amp * .3 * (math.floor(q) + min(1.0, (q % 1) * 4)) + hills          # terraces with steep walls
        else: h = base + n * amp + hills * amp * .25
        px, pz, size = self.plate
        if b.get("island"): d = math.hypot(x - px - size / 2 + .5, z - pz - size / 2 + .5) / (size / 2); h = SEA + 5 + n * 5 + hills - 13 * max(0.0, d - .28) ** 1.2
        if b["river"] and size >= 16:
            r = abs(self.fbm(x / 30, z / 30, 29, 2) - .5)
            if r < .055: h = min(h, SEA - 3 + (r / .055) ** 2 * (max(h, SEA) - SEA + 3))
        h = self.col[k] = max(5, min(int(round(h)), H - self.y0 - 16)); return h
    def cave(self, x, y, z):
        """y counted from the bottom layer"""
        g = self.height(x, z)
        if y < 2 or y >= g - (2 if g > SEA + 1 else 6): return False           # rule: never under a lake bed, the water would hang in the air
        if y <= SEA and any(self.height(x + i, z + j) <= SEA and y >= self.height(x + i, z + j) - 4 for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1), (2, 0), (-2, 0), (0, 2), (0, -2))): return False
        big = BIOMES[self.biome(x, z)].get("bigcaves"); w = .075 if big else .05
        a = self.n3(x / 9, y / 6, z / 9, 31)
        if abs(a - .5) < w and abs(self.n3(x / 9, y / 6, z / 9, 32) - .5) < w: return True
        return self.n3(x / 13, y / 8, z / 13, 33) > (.68 if big else .78)
    # ---- one-off things ----
    def _room(self):
        """dungeon: 5x5 inside, cobble walls, a chest. Rule: enough rock above it, and if possible next to a cave so that you can find it"""
        px, pz, n = self.plate; r = random.Random(self.s * 7 + 1)
        if self.style == "superflat" or n < 16 or r.random() > (1 if self.style == "caverns" else .55): return None
        best = None
        for _ in range(40):
            x, z, y = r.randint(px + 4, px + n - 5), r.randint(pz + 4, pz + n - 5), r.randint(4, 9)
            if min(self.height(x + i, z + j) for i in (-3, 0, 3) for j in (-3, 0, 3)) < y + 8: continue
            open_ = sum(self.cave(x + i, y + 1, z + j) for i, j in ((4, 0), (-4, 0), (0, 4), (0, -4), (4, 3), (-4, -3)))
            if best is None or open_ > best[0]: best = (open_, x, y, z, r.randrange(4))
            if open_ >= 2: break
        return best
    def _well(self):
        px, pz, n = self.plate; r = random.Random(self.s * 7 + 2)
        if self.style != "desert" or n < 16 or r.random() > .6: return None
        for _ in range(30):
            x, z = r.randint(px + 4, px + n - 5), r.randint(pz + 4, pz + n - 5); hs = {self.height(x + i, z + j) for i in (-2, 0, 2) for j in (-2, 0, 2)}
            if max(hs) - min(hs) <= 1: return x, min(hs), z
    def veins(self, cx, cz):
        """{cell: (id, meta)} of every pocket and vein that starts in this chunk"""
        v = self.vein.get((cx, cz))
        if v is not None: return v
        v = self.vein[(cx, cz)] = {}; r = random.Random(self.s * 1000003 + cx * 7919 + cz * 104729); bi = self.biome(cx * 16 + 8, cz * 16 + 8)
        ores = ORES + ([(129, 2.5, 1, 5, 40)] if BIOMES[bi].get("rocky") else []) + ([(14, 4, 6, 6, 45)] if bi == "mesa" else [])      # emeralds only in mountains, extra gold in the mesa
        for what, per, size, lo, hi in [(p, c, n, 3, 60) for p, c, n in POCKETS] + [((i, 0), c, n, lo, hi) for i, c, n, lo, hi in ores]:
            for _ in range(int(per) + (r.random() < per % 1)):
                x, z, y = cx * 16 + r.randrange(16), cz * 16 + r.randrange(16), r.randint(lo, min(hi, 44)); n = max(1, int(size * r.uniform(.6, 1.3)))
                blob = [(x, y, z)]; seen = {(x, y, z)}
                while len(blob) < n:
                    a = blob[r.randrange(max(0, len(blob) - 6), len(blob))]; d = r.choice(((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))); b = (a[0] + d[0], a[1] + d[1], a[2] + d[2])
                    if b in seen: n -= .2; continue
                    seen.add(b); blob.append(b)
                for c in blob:
                    if lo <= c[1] <= hi: v[c] = what
        return v
    def trees(self, cx, cz):
        """[(kind, x, z)] rooted in this chunk. Rules: on soil, above water, not on the plate's rim, and never two trunks next to each other"""
        t = self.tree.get((cx, cz))
        if t is not None: return t
        t = self.tree[(cx, cz)] = []
        for x in range(cx * 16, cx * 16 + 16):
            for z in range(cz * 16, cz * 16 + 16):
                k = self.wants_tree(x, z)
                if not k: continue
                gap = {"darkoak": 3, "hugebrown": 4, "hugered": 4, "acacia": 4, "bush": 1, "cactus": 2}.get(k, 2); me = _h(x, z, self.s, 77)
                if any((i or j) and self.wants_tree(x + i, z + j) and _h(x + i, z + j, self.s, 77) < me for i in range(-gap, gap + 1) for j in range(-gap, gap + 1)): continue
                t.append((k, x, z))
        return t
    def wants_tree(self, x, z):
        r = _h(x, z, self.s, 77)
        if r > .12 or not self.inside(x, z, 1): return None
        b = BIOMES[self.biome(x, z)]
        for kind, p in b["trees"]:
            if r < p:
                h = self.height(x, z)
                if h <= SEA or h > SNOWLINE - 2 or (b.get("rocky") and self.rock(x, z, h)): return None
                if self.well and max(abs(x - self.well[0]), abs(z - self.well[2])) < 5: return None
                if kind == "cactus" and any(self.height(x + i, z + j) > h for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))): return None       # a cactus needs its four sides free
                return kind
            r -= p
        return None
    def rock(self, x, z, h):
        """bare rock instead of soil: high up, or on a steep slope"""
        return h >= 33 or max(abs(self.height(x + i, z + j) - h) for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))) >= 3

    # ---- a chunk ----
    def chunk(self, cx, cz):
        blocks, data = bytearray(256 * H), bytearray(256 * H); y0, s, X, Z = self.y0, self.s, cx * 16, cz * 16; px, pz, n = self.plate
        if X + 15 < px or X >= px + n or Z + 15 < pz or Z >= pz + n: return blocks, data
        def get(x, y, z): return blocks[((x - X) * 16 + z - Z) * H + y0 + y] if X <= x < X + 16 and Z <= z < Z + 16 and 0 <= y0 + y < H else None
        def put(x, y, z, b, m=0, soft=False):
            if not (X <= x < X + 16 and Z <= z < Z + 16 and 0 <= y < H - y0 and self.inside(x, z)): return
            i = ((x - X) * 16 + z - Z) * H + y0 + y
            if not soft or blocks[i] in SOFT: blocks[i] = b; data[i] = m
        cols = [(x, z) for x in range(X, X + 16) for z in range(Z, Z + 16) if self.inside(x, z)]
        if self.style == "superflat":
            for x, z in cols: [put(x, y, z, b) for y, b in enumerate((BEDROCK, DIRT, DIRT, GRASS))]
            return blocks, data
        for x, z in cols:
            b = BIOMES[self.biome(x, z)]; g = self.height(x, z); rocky = b.get("rocky") and self.rock(x, z, g); wet = g <= SEA; shore = g <= SEA + 1 and self.style != "swamp"
            deep = 3 + int(_h(x, z, s, 8) * 2); tilt = int(self.n2(x / 12, z / 12, 44) * 3)
            for y in range(max(g, SEA)):
                d = g - 1 - y; m = 0
                if y >= g: t = WATER
                elif y == 0 or (y < 3 and _h(x + y * 57, z, s, 6) < .45 - y * .15): t = BEDROCK
                elif b.get("bands") and y > 9: t, m = b["top"] if d == 0 and _h(x, z, s, 12) < .75 else BANDS[(y + tilt) % len(BANDS)]
                elif rocky: t = GRAVEL if d < 2 and self.n2(x / 4, z / 4, 41) > .72 else STONE
                elif d < deep:
                    if wet and d < 2: q = self.n2(x / 4, z / 4, 43); t = CLAY if q > .68 else (GRAVEL if q < .3 else (DIRT if self.style == "swamp" else SAND))
                    elif shore: t = SAND if d < 3 else DIRT
                    elif d == 0:
                        t, m = b["top"]; q = self.n2(x / 5, z / 5, 45)
                        if b.get("podzol") and q > .62: t = PODZOL
                        elif b.get("coarse") and q > .66: t, m = DIRT, 1
                    else: t, m = b["under"]
                elif b.get("rock") and d < deep + 5: t, m = b["rock"]
                else: t = STONE
                i = ((x - X) * 16 + z - Z) * H + y0 + y; blocks[i] = t; data[i] = m
        for ax in (-1, 0, 1):                                    # veins may start next door
            for az in (-1, 0, 1):
                for (x, y, z), (t, m) in self.veins(cx + ax, cz + az).items():
                    if get(x, y, z) == STONE: put(x, y, z, t, m)
        for x, z in cols:
            g = self.height(x, z)
            for y in range(2, g - 1):
                if get(x, y, z) not in (BEDROCK, WATER, None) and self.cave(x, y, z):
                    put(x, y, z, LAVA if y <= LAVA_TOP else AIR)
                    if y > LAVA_TOP + 1 and get(x, y - 1, z) in (STONE, DIRT, GRAVEL) and not self.cave(x, y - 1, z) and _h(x + y * 91, z, s, 13) < .02: put(x, y, z, REDM if _h(x, z, s, 14) < .4 else BROWNM)      # mushrooms in the dark
        for x, z in cols:                                        # loose sand / gravel over a hole would fall the moment you touch it
            for y in range(3, self.height(x, z)):
                if get(x, y, z) in (SAND, GRAVEL) and get(x, y - 1, z) == AIR: put(x, y, z, SANDSTONE if get(x, y, z) == SAND else STONE)
        if self.room: self.dungeon(put, get)
        if self.well: self.desert_well(put)
        for ax in (-1, 0, 1):
            for az in (-1, 0, 1):
                for kind, x, z in self.trees(cx + ax, cz + az): self.grow(kind, x, z, put, get)
        for x, z in cols: self.plants(x, z, put, get)
        for x, z in cols:
            b = BIOMES[self.biome(x, z)]
            if not b.get("snow") and self.height(x, z) < SNOWLINE: continue
            for y in range(H - y0 - 2, 3, -1):                    # snow lies on whatever is on top, ice closes open water
                t = get(x, y, z)
                if t in (AIR, SNOW): continue
                if t == WATER: put(x, y, z, ICE)
                elif t not in SOFT and t not in (CACTUS, LAVA, CANE, ICE): put(x, y + 1, z, SNOW)
                break
        return blocks, data
    def dungeon(self, put, get):
        _, x, y, z, side = self.room
        for i in range(-3, 4):
            for j in range(-3, 4):
                for k in range(-1, 4):
                    wall = max(abs(i), abs(j)) == 3 or k in (-1, 3)
                    if not wall: put(x + i, y + k, z + j, AIR)
                    elif k == -1 or get(x + i, y + k, z + j) not in (AIR, None): put(x + i, y + k, z + j, MOSSY if _h(x + i + k * 7, z + j, self.s, 15) < .5 else COBBLE)
        i, j, face = self.CHEST_AT[side]; put(x + i, y, z + j, CHEST, face)
    def loot_cells(self):
        if not self.room: return []
        _, x, y, z, side = self.room; i, j, _f = self.CHEST_AT[side]; return [(x + i, self.y0 + y, z + j)]
    CHEST_AT = ((2, 0, 4), (-2, 0, 5), (0, 2, 2), (0, -2, 3))
    def desert_well(self, put):
        x, y, z = self.well
        for i in range(-2, 3):
            for j in range(-2, 3):
                rim = max(abs(i), abs(j))
                for k in range(-3, 0): put(x + i, y + k, z + j, SANDSTONE)
                for k in range(0, 5): put(x + i, y + k, z + j, AIR)
                if rim == 2: put(x + i, y, z + j, 44 if i == 0 or j == 0 else SANDSTONE, 1 if i == 0 or j == 0 else 0)
                if rim == 1 and i and j: [put(x + i, y + k, z + j, SANDSTONE) for k in range(0, 3)]
                if rim <= 1: put(x + i, y + 3, z + j, SANDSTONE if rim == 0 else 44, 0 if rim == 0 else 1)
        for i, j in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)): put(x + i, y - 1, z + j, WATER)

    # ---- trees ----
    def grow(self, kind, x, z, put, get):
        g, s = self.height(x, z), self.s; r = random.Random(int(_h(x, z, s, 78) * 1e9)); soil = lambda i=0, j=0: put(x + i, g - 1, z + j, DIRT)
        def disc(y, rad, lid, lm, cut=.5, ox=0, oz=0):
            for i in range(-rad, rad + 1):
                for j in range(-rad, rad + 1):
                    if abs(i) == rad and abs(j) == rad and rad and _h(x + i + y * 13, z + j, s, 79) < cut: continue
                    put(x + ox + i, y, z + oz + j, lid, lm, True)
        def stem(h, b, m, soft=False): [put(x, g + k, z, b, m, soft) for k in range(h)]
        if kind == "cactus": stem(1 + r.randrange(3), CACTUS, 0, True); return
        if kind in ("hugebrown", "hugered"):
            h = r.randint(4, 6)
            if kind == "hugebrown": disc(g + h, 3, HUGE_B, 14, 1)
            else:
                for k in range(3):
                    for i in range(-2, 3):
                        for j in range(-2, 3):
                            if max(abs(i), abs(j)) == 2 and not (abs(i) == 2 and abs(j) == 2): put(x + i, g + h - 1 - k, z + j, HUGE_R, 14, True)
                disc(g + h, 1, HUGE_R, 14, 0)
            stem(h, HUGE_B, 15); return
        soil()
        if kind in ("oak", "birch", "swampoak"):
            b = 2 if kind == "birch" else 0; h = r.randint(5, 7) if kind == "birch" else r.randint(4, 6); w = 3 if kind == "swampoak" else 2
            for k in range(-2, 2): disc(g + h + k, w if k < 0 else w - 1, LEAVES, b, .5 if k < 1 else 1)
            stem(h + 1, LOG, b)
            if kind == "swampoak": self.vines(x, z, g + h - 2, w + 1, r, put, get, .22)
        elif kind == "bush": disc(g, 2, LEAVES, 3, .8); disc(g + 1, 1, LEAVES, 3); stem(1, LOG, 3)
        elif kind in ("spruce", "pine"):
            h = r.randint(6, 9) if kind == "spruce" else r.randint(8, 12); low = 2 if kind == "spruce" else h - 4; rad = 0; grow = 1
            for k in range(h + 1, low - 1, -1):
                disc(g + k, rad, LEAVES, 1, 1)
                if rad >= grow: rad = 0 if grow == 1 else 1; grow = min(grow + 1, 3 if h > 7 else 2)
                else: rad += 1
            stem(h, LOG, 1)
        elif kind == "bigoak":
            h = r.randint(7, 9)
            for _ in range(4):
                a, d, k = r.uniform(0, 6.28), r.uniform(1.5, 3), r.randint(4, h - 1); ox, oz = round(math.cos(a) * d), round(math.sin(a) * d)
                for q in (-1, 0, 1): disc(g + k + 1 + q, 2 if q == 0 else 1, LEAVES, 0, 1, ox, oz)
                for t in range(1, 4): put(x + round(ox * t / 3), g + k - 1 + t // 2, z + round(oz * t / 3), LOG, 4 if abs(ox) >= abs(oz) else 8)
            for q in (-1, 0, 1, 2): disc(g + h + q, 2 if q in (0, 1) else 1, LEAVES, 0, 1)
            stem(h + 1, LOG, 0)
        elif kind == "acacia":
            h = r.randint(4, 6); dx, dz = r.choice(((1, 0), (-1, 0), (0, 1), (0, -1))); stem(h - 1, LOG2, 0)
            for k in range(3): put(x + dx * k, g + h - 1 + min(k, 1), z + dz * k, LOG2, 0)
            tx, tz = dx * 2, dz * 2; put(x + tx, g + h + 1, z + tz, LOG2, 0); disc(g + h + 1, 3, LEAVES2, 0, 1, tx, tz); disc(g + h + 2, 1, LEAVES2, 0, 1, tx, tz)
            if r.random() < .6: put(x - dx, g + h - 2, z - dz, LOG2, 0); put(x - dx, g + h - 1, z - dz, LOG2, 0); disc(g + h - 1, 2, LEAVES2, 0, 1, -dx * 2, -dz * 2)
        elif kind == "darkoak":
            h = r.randint(5, 7); disc(g + h - 1, 3, LEAVES2, 1, .7); disc(g + h - 1, 3, LEAVES2, 1, .7, 1, 1); disc(g + h, 2, LEAVES2, 1, .5); disc(g + h, 2, LEAVES2, 1, .5, 1, 1); disc(g + h + 1, 1, LEAVES2, 1)
            for i, j in ((0, 0), (1, 0), (0, 1), (1, 1)):
                low = min(g, self.height(x + i, z + j)); put(x + i, low - 1, z + j, DIRT); [put(x + i, k, z + j, LOG2, 1) for k in range(low, g + h)]      # 2x2 trunk that reaches the ground everywhere
        elif kind == "jungle":
            h = r.randint(7, 12)
            for k in range(-2, 2): disc(g + h + k, 2 if k < 0 else 1, LEAVES, 3, .5)
            stem(h + 1, LOG, 3); self.vines(x, z, g + h - 2, 3, r, put, get, .2)
            for k in range(2, h - 2):
                for i, j, m in ((1, 0, 2), (-1, 0, 8), (0, 1, 4), (0, -1, 1)):
                    if _h(x + i * 5 + k, z + j * 5, s, 81) < .25: put(x + i, g + k, z + j, VINE, m, True)
    def vines(self, x, z, y, w, r, put, get, chance):
        """hanging from the outside of the crown; bits: 1 south, 2 west, 4 north, 8 east = the side they hold on to"""
        for i in range(-w, w + 1):
            for i2, j2, m in ((i, w, 4), (i, -w, 1), (w, i, 2), (-w, i, 8)):
                n = r.randint(1, 4) if r.random() < chance else 0
                for k in range(n): put(x + i2, y - k, z + j2, VINE, m, True)

    # ---- small plants ----
    def plants(self, x, z, put, get):
        b = BIOMES[self.biome(x, z)]; g, s = self.height(x, z), self.s; r = _h(x, z, s, 9)
        if g < SEA:
            if b.get("lily") and r < b["lily"] and get(x, SEA - 1, z) == WATER: put(x, SEA, z, LILY, 0, True)
            return
        ground = get(x, g - 1, z)
        if get(x, g, z) != AIR: return
        if g == SEA and ground in (SAND, GRASS, DIRT, PODZOL) and any(self.height(x + i, z + j) < SEA and self.inside(x + i, z + j) for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))):      # sugar cane: only with water right next to its ground
            if self.n2(x / 5, z / 5, 47) > .5 and r < .6 and not b.get("snow"): [put(x, g + k, z, CANE, 0, True) for k in range(1 + int(_h(x, z, s, 16) * 3))]
            return
        if ground == SAND:
            if r < b.get("dead", 0): put(x, g, z, DEAD)
            return
        if ground in (HARD, TERRA) or (ground == DIRT and b.get("bands")):
            if r < b.get("dead", 0): put(x, g, z, DEAD)
            return
        if ground not in (GRASS, PODZOL, MYCEL): return
        patch = self.n2(x / 5, z / 5, 46)                       # things grow in patches, not evenly
        def two(m): put(x, g, z, DOUBLE, m); put(x, g + 1, z, DOUBLE, 8 | m)
        for name, p in (("flowers", 2 * patch if patch > .5 else .2), ("tall", 1), ("orchid", 1), ("shrooms", 1), ("fern", 1.6 * patch), ("grass", 1.6 * patch)):
            p *= b.get(name, 0)
            if r < p:
                q = _h(x, z, s, 17); kind = self.n2(x / 6, z / 6, 48)         # neighbours share the kind
                if name == "flowers": m = int(kind * 9.99); put(x, g, z, *((YELLOW, 0) if self.style != "flowers" and q < .5 else (RED, (m if self.style == "flowers" else (0, 3, 8, 0)[int(kind * 3.99)]) if m != 1 and m < 9 else 0)))
                elif name == "tall": two({"jungle": 3, "darkforest": 4}.get(self.style) or (0, 1, 4, 5)[int(kind * 3.99)])
                elif name == "orchid": put(x, g, z, RED, 1)
                elif name == "shrooms": put(x, g, z, BROWNM if q < .6 else REDM)
                elif name == "fern": put(x, g, z, TALL, 2)
                else: two(2) if q < .05 else put(x, g, z, TALL, 1)
                return
            r -= p
        for name, t, chance in (("pumpkin", PUMPKIN, .35), ("melon", MELON, .8)):          # one patch per plate at most, a handful of blocks
            if b.get(name) and _h(1, 2, s, 18) < chance:
                px, pz, n = self.plate; mx, mz = px + 3 + _h(3, 4, s, 19) * (n - 6), pz + 3 + _h(5, 6, s, 20) * (n - 6)
                if math.hypot(x - mx, z - mz) < 3.5 and _h(x, z, s, 21) < .25: put(x, g, z, t, int(_h(x, z, s, 22) * 4) if t == PUMPKIN else 0)

def of(world):
    g = world.__dict__.get("_g2")
    if g is None and getattr(world, "adv", None): import advgen; return advgen.of(world)
    if g is None: g = world.__dict__["_g2"] = Gen(world)
    return g
def gen(world, cx, cz): return of(world).chunk(cx, cz)
def biomes(world, cx, cz):
    g = of(world); return bytes(BIOMES[g.biome(cx * 16 + x, cz * 16 + z)]["cid"] for z in range(16) for x in range(16))
def loot(seed, cell):
    """what a dungeon chest holds: 4 to 8 draws from the table"""
    r = random.Random(seed * 31 + hash(cell)); out = {}
    for _ in range(r.randint(4, 8)):
        n, lo, hi, _w = r.choices(LOOT, [q[3] for q in LOOT])[0]; out[n] = out.get(n, 0) + r.randint(lo, hi)
    return out
