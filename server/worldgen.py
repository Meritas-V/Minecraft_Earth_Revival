"""worldgen.py - 'normal' Minecraft-style chunk generation for the Genoa/Bedrock replacement server (13 Dec).
Biomes (plains, forest, desert, snowy, mountains), rivers/lakes below sea level, 3D caves, clustered ores, stone variants, per-biome trees.
Everything is a pure function of (seed, world x/y/z), so chunks join up seamlessly and can be generated in any order.
Block ids are legacy ids (1 byte) + 4-bit data, same as terrain.py. BEDROCK_GEN=classic switches back to the old generator.
Only columns inside the plate are generated (everything else is air anyway), so it stays fast."""
import math, os

AIR, STONE, GRASS, DIRT, BEDROCK, WATER, LAVA, SAND, GRAVEL = 0, 1, 2, 3, 7, 9, 11, 12, 13
GOLD_ORE, IRON_ORE, COAL_ORE, LOG, LEAVES, LAPIS_ORE, SANDSTONE = 14, 15, 16, 17, 18, 21, 24
TALLGRASS, DEADBUSH, DANDELION, POPPY = 31, 32, 37, 38
DIAMOND_ORE, REDSTONE_ORE, SNOW_LAYER, ICE, CACTUS, CLAY, EMERALD_ORE = 56, 73, 78, 79, 81, 82, 129
PLANTS = (AIR, TALLGRASS, DEADBUSH, DANDELION, POPPY, SNOW_LAYER)
LAVA_ON = os.environ.get("BEDROCK_LAVA", "1") != "0"
CAVES_ON = os.environ.get("BEDROCK_CAVES", "1") != "0"
SEA = int(os.environ.get("BEDROCK_SEA", "11"))           # sea level relative to the plate base
PLAIN, FOREST, DESERT, SNOWY, MOUNTAIN = range(5)
BIOME_NAMES = ["plains", "forest", "desert", "snowy", "mountains"]

def _h(ix, iz, seed, salt=0):
    n = (ix * 374761393 + iz * 668265263 + seed * 1442695041 + salt * 1274126177) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n ^= n >> 16
    return n / 4294967295.0

def _h3(ix, iy, iz, seed, salt):
    n = (ix * 374761393 + iy * 1103515245 + iz * 668265263 + seed * 1442695041 + salt * 1274126177) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n ^= n >> 16
    return n / 4294967295.0

def _sm(t): return t * t * (3 - 2 * t)

def n2(x, z, seed, salt):
    x0, z0 = math.floor(x), math.floor(z)
    fx, fz = _sm(x - x0), _sm(z - z0)
    a, b = _h(x0, z0, seed, salt), _h(x0 + 1, z0, seed, salt)
    c, d = _h(x0, z0 + 1, seed, salt), _h(x0 + 1, z0 + 1, seed, salt)
    top = a + (b - a) * fx
    return top + ((c + (d - c) * fx) - top) * fz

def n3(x, y, z, seed, salt):
    x0, y0, z0 = math.floor(x), math.floor(y), math.floor(z)
    fx, fy, fz = _sm(x - x0), _sm(y - y0), _sm(z - z0)
    def corner(dy):
        a, b = _h3(x0, y0 + dy, z0, seed, salt), _h3(x0 + 1, y0 + dy, z0, seed, salt)
        c, d = _h3(x0, y0 + dy, z0 + 1, seed, salt), _h3(x0 + 1, y0 + dy, z0 + 1, seed, salt)
        top = a + (b - a) * fx
        return top + ((c + (d - c) * fx) - top) * fz
    lo = corner(0)
    return lo + (corner(1) - lo) * fy

def fbm(x, z, seed, salt, octaves=3):
    tot, amp, f, n = 0.0, 1.0, 1.0, 0.0
    for o in range(octaves):
        n += n2(x * f, z * f, seed, salt + o * 7) * amp
        tot += amp; amp *= 0.5; f *= 2.07
    return n / tot

def stretch(v, lo=0.3, hi=0.7):                     # value noise hugs 0.5, spread it to 0..1
    return min(1.0, max(0.0, (v - lo) / (hi - lo)))

class Cols:
    """per-column info cache: ground height (relative), biome, mountain factor"""
    def __init__(self, seed, hmax):
        self.seed, self.hmax, self.c = seed, hmax, {}
    def info(self, wx, wz):
        k = (wx, wz)
        r = self.c.get(k)
        if r is None:
            s = self.seed
            t = stretch(fbm(wx / 26.0, wz / 26.0, s, 11, 2))
            m = stretch(fbm(wx / 22.0, wz / 22.0, s, 17, 2))
            mt = stretch(fbm(wx / 34.0, wz / 34.0, s, 23, 2), 0.50, 0.78)         # mountain-ness
            cont = fbm(wx / 40.0, wz / 40.0, s, 3, 3)
            hills = fbm(wx / 13.0, wz / 13.0, s, 5, 2)
            h = 13 + (cont - 0.5) * 22 + (hills - 0.5) * 7
            if t > 0.62 and m < 0.5: biome = DESERT; h = 12 + (h - 12) * 0.45
            elif t < 0.30: biome = SNOWY
            elif m > 0.58: biome = FOREST
            else: biome = PLAIN
            if mt > 0.30:
                h += (mt - 0.30) * 40
                if mt > 0.62: biome = MOUNTAIN
            h = int(round(h))
            h = max(4, min(h, self.hmax))
            r = self.c[k] = (h, biome, mt)
        return r

def gen(world, cx, cz):
    H = 96
    s, y0 = world.seed, world.y0
    cols = world.__dict__.setdefault("_cols", Cols(s, H - y0 - 14))
    blocks = bytearray(16 * 16 * H); data = bytearray(16 * 16 * H)
    plate = world.plate
    def inside(wx, wz):
        if not plate: return True
        px, pz, ps = plate
        return px <= wx < px + ps and pz <= wz < pz + ps
    if plate and not any(inside(cx * 16 + x, cz * 16 + z) for x in (0, 15) for z in (0, 15)):
        px, pz, ps = plate                         # chunk may still overlap the plate without a corner inside
        if cx * 16 + 15 < px or cx * 16 >= px + ps or cz * 16 + 15 < pz or cz * 16 >= pz + ps:
            return blocks, data
    for x in range(16):
        for z in range(16):
            wx, wz = cx * 16 + x, cz * 16 + z
            if not inside(wx, wz): continue
            gh, biome, mt = cols.info(wx, wz)
            col = (x * 16 + z) * H
            top = y0 + gh                                     # world y of the first air/water cell above ground
            sea = y0 + SEA
            beach = gh <= SEA + 1
            snowline = gh >= 36
            for y in range(y0, max(top, sea)):
                ry = y - y0
                if y >= top: blocks[col + y] = WATER; continue
                if ry == 0: blocks[col + y] = BEDROCK; continue
                depth = top - 1 - y                             # 0 = surface block
                if depth == 0:
                    if beach or biome == DESERT: b = SAND
                    elif biome == MOUNTAIN or snowline: b = GRAVEL if n2(wx / 3.0, wz / 3.0, s, 41) > 0.74 else STONE
                    else: b = GRASS
                elif depth < 4:
                    if beach or biome == DESERT: b = SAND if depth < 2 else (SANDSTONE if biome == DESERT else DIRT)
                    elif biome == MOUNTAIN or snowline: b = STONE
                    else: b = DIRT
                else:
                    b = STONE
                if gh <= SEA - 1 and depth == 0 and not (biome == DESERT):          # sea bed: sand / gravel / clay patches
                    q = n2(wx / 4.0, wz / 4.0, s, 43)
                    b = CLAY if q > 0.72 else (GRAVEL if q < 0.28 else SAND)
                if b == STONE and ry >= 3:
                    # --- stone variants and dirt / gravel blobs
                    v = n3(wx / 6.0, y / 6.0, wz / 6.0, s, 51)
                    if v > 0.70: b, data[col + y] = STONE, 1                        # granite
                    elif v < 0.28: b, data[col + y] = STONE, 3                      # diorite
                    elif n3(wx / 5.0, y / 5.0, wz / 5.0, s, 52) > 0.80: b = GRAVEL
                    elif n3(wx / 5.0, y / 5.0, wz / 5.0, s, 53) < 0.22: b = DIRT
                if b == STONE and depth >= 4:
                    # --- ore clusters (blobby 3D noise above a threshold)
                    if ry <= 10 and n3(wx / 2.1, y / 2.1, wz / 2.1, s, 61) > 0.89: b = DIAMOND_ORE
                    elif ry <= 14 and n3(wx / 2.2, y / 2.2, wz / 2.2, s, 62) > 0.875: b = GOLD_ORE
                    elif ry <= 12 and n3(wx / 2.2, y / 2.2, wz / 2.2, s, 63) > 0.87: b = REDSTONE_ORE
                    elif ry <= 16 and n3(wx / 2.2, y / 2.2, wz / 2.2, s, 64) > 0.88: b = LAPIS_ORE
                    elif biome == MOUNTAIN and ry >= 6 and n3(wx / 2.0, y / 2.0, wz / 2.0, s, 65) > 0.91: b = EMERALD_ORE
                    elif ry <= 34 and n3(wx / 2.4, y / 2.4, wz / 2.4, s, 66) > 0.83: b = IRON_ORE
                    elif n3(wx / 2.6, y / 2.6, wz / 2.6, s, 67) > 0.81: b = COAL_ORE
                    if b != STONE: data[col + y] = 0                        # an ore inside granite kept the granite number
                # --- caves: twisty tunnels where two noise fields are both near 0.5 + occasional big caverns
                if CAVES_ON and b not in (BEDROCK, WATER, SAND, CLAY) and ry >= 2 and y < top - 2:
                    a = n3(wx / 9.0, y / 6.0, wz / 9.0, s, 31)
                    c2 = n3(wx / 9.0, y / 6.0, wz / 9.0, s, 32)
                    big = n3(wx / 15.0, y / 10.0, wz / 15.0, s, 33)
                    if (abs(a - 0.5) < 0.05 and abs(c2 - 0.5) < 0.05) or big > 0.77:
                        b = LAVA if (LAVA_ON and ry <= 3) else AIR
                        data[col + y] = 0
                blocks[col + y] = b
            # --- surface cover
            if top > sea - 1 and blocks[col + top - 1] != AIR:
                ground = blocks[col + top - 1]
                if gh <= SEA - 1: pass
                elif ground == GRASS and biome == SNOWY: blocks[col + top] = SNOW_LAYER
                elif ground in (STONE, GRAVEL) and snowline and top + 1 < H: blocks[col + top] = SNOW_LAYER
                elif ground == GRASS:
                    r = _h(wx, wz, s, 9)
                    dens = 0.16 if biome == FOREST else 0.12
                    if r < dens: blocks[col + top] = TALLGRASS; data[col + top] = 1
                    elif r < dens + 0.006: blocks[col + top] = DANDELION
                    elif r < dens + 0.012: blocks[col + top] = POPPY
                elif ground == SAND and biome == DESERT and _h(wx, wz, s, 10) < 0.02: blocks[col + top] = DEADBUSH
            if gh <= SEA - 1 and biome == SNOWY and 0 < sea - 1 < H:               # frozen sea surface
                blocks[col + sea - 1] = ICE
    # --- trees / cacti: origins from a margin around the chunk so canopies cross chunk borders
    def put(wx, y, wz, b, d=0, only_air=True):
        x, z = wx - cx * 16, wz - cz * 16
        if 0 <= x < 16 and 0 <= z < 16 and 0 <= y < H and inside(wx, wz):
            i = (x * 16 + z) * H + y
            if not only_air or blocks[i] in PLANTS:
                blocks[i] = b; data[i] = d
    for wx0 in range(cx * 16 - 3, cx * 16 + 19):
        for wz0 in range(cz * 16 - 3, cz * 16 + 19):
            r = _h(wx0, wz0, s, 77)
            if r > 0.045: continue
            gh, biome, mt = cols.info(wx0, wz0)
            top = y0 + gh
            if gh <= SEA or gh >= 36 or top + 12 >= H: continue
            dens = {PLAIN: 0.004, FOREST: 0.035, DESERT: 0.006, SNOWY: 0.02, MOUNTAIN: 0.006}[biome]
            if r > dens: continue
            rr = _h(wx0, wz0, s, 78)
            if biome == DESERT:
                for k in range(1 + int(rr * 3)): put(wx0, top + k, wz0, CACTUS)
                continue
            kind = "spruce" if biome in (SNOWY, MOUNTAIN) else ("birch" if (biome == FOREST and _h(wx0, wz0, s, 79) < 0.4) else "oak")
            th = (4 + int(rr * 3)) if kind != "birch" else (5 + int(rr * 3))
            ld = {"oak": 0, "spruce": 1, "birch": 2}[kind]
            if kind == "spruce":
                th = 5 + int(rr * 4)
                tp = top + th
                for ly in range(top + 2, tp + 2):
                    k = tp + 1 - ly                               # distance below the tip
                    rad = 0 if k <= 0 else (1 if k <= 1 else (2 if (k % 2 == 0) else 1))
                    if ly == tp + 1: rad = 0
                    for dx in range(-rad, rad + 1):
                        for dz in range(-rad, rad + 1):
                            if abs(dx) == rad and abs(dz) == rad and rad > 1: continue
                            put(wx0 + dx, ly, wz0 + dz, LEAVES, ld)
                for ty in range(top, tp + 1): put(wx0, ty, wz0, LOG, ld, False)
            else:
                tp = top + th
                for ly in range(tp - 2, tp + 2):
                    rad = 2 if ly < tp else 1
                    for dx in range(-rad, rad + 1):
                        for dz in range(-rad, rad + 1):
                            if rad == 2 and abs(dx) == 2 and abs(dz) == 2 and _h(wx0 + dx, wz0 + dz, s, ly) < 0.5: continue
                            put(wx0 + dx, ly, wz0 + dz, LEAVES, ld)
                for ty in range(top, tp + 1): put(wx0, ty, wz0, LOG, ld, False)
    # --- optional calibration ruler: only when BEDROCK_RULER=1 is set explicitly
    if plate and os.environ.get("BEDROCK_RULER") == "1":
        RULER = [41, 22, 133, 152, 173, 57]
        px, pz, ps = plate
        for x in range(16):
            for z in range(16):
                wx, wz = cx * 16 + x, cz * 16 + z
                if px <= wx < px + ps and pz <= wz < pz + ps and (wx in (px, px + ps - 1) or wz in (pz, pz + ps - 1)):
                    col = (x * 16 + z) * H
                    for y in range(y0, H):
                        if blocks[col + y] and (y - y0) % 4 == 3: blocks[col + y] = RULER[((y - y0) // 4) % len(RULER)]
    return blocks, data
