"""Natural-looking terrain + editable world store for the Genoa/Bedrock replacement server.
Legacy block ids (client reads 1 byte id + 4-bit data per block). Max height 96 (6 sub-chunks), see bedrock_server.py notes."""
import json, math, struct
import newblocks

import os
NEWGEN = os.environ.get("BEDROCK_GEN", "new") != "classic"      # 13 Dec: worldgen.py (biomes, caves, ores, trees); BEDROCK_GEN=classic = the old height-noise generator
DIM = "overworld"       # 13 Dec: "nether" / "end" use dimgen.py (set by bedrock_server.py, can change at runtime)
H = 96
SEA = 8                 # sea level, RELATIVE to the plate base (y0): water fills below this (rarely reached with BASE=16)
BASE = 20               # average ground height above the plate base

RULER = [41, 22, 133, 152, 173, 57]                 # gold, lapis, emerald, redstone, coal, diamond blocks
AIR, STONE, GRASS, DIRT, BEDROCK, WATER, SAND, GRAVEL = 0, 1, 2, 3, 7, 9, 12, 13
GOLD, IRON, COAL, LOG, LEAVES, SANDSTONE, TALLGRASS, DANDELION, POPPY, DIAMOND = 14, 15, 16, 17, 18, 24, 31, 37, 38, 56

def _h(ix, iz, seed, salt=0):                       # integer hash -> 0..1
    n = (ix * 374761393 + iz * 668265263 + seed * 1442695041 + salt * 1274126177) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n ^= n >> 16
    return n / 4294967295.0

def _smooth(t): return t * t * (3 - 2 * t)

def _vnoise(x, z, seed, salt):
    x0, z0 = math.floor(x), math.floor(z)
    fx, fz = _smooth(x - x0), _smooth(z - z0)
    a, b = _h(x0, z0, seed, salt), _h(x0 + 1, z0, seed, salt)
    c, d = _h(x0, z0 + 1, seed, salt), _h(x0 + 1, z0 + 1, seed, salt)
    return (a + (b - a) * fx) + ((c + (d - c) * fx) - (a + (b - a) * fx)) * fz

def height(wx, wz, seed):
    n = 0.0
    amp, freq, tot = 1.0, 1 / 20.0, 0.0
    for o in range(3):
        n += _vnoise(wx * freq, wz * freq, seed, o) * amp
        tot += amp; amp *= 0.5; freq *= 2.1
    n /= tot                                        # 0..1, centred ~0.5
    return int(round(BASE + (n - 0.5) * 40))        # relative height above the plate base, ~8..24

def _tree_origins(cx, cz, seed):
    """trees whose trunk is within 2 blocks of the chunk (so canopies can cross borders)"""
    for wx in range(cx * 16 - 2, cx * 16 + 18):
        for wz in range(cz * 16 - 2, cz * 16 + 18):
            if _h(wx, wz, seed, 77) < 0.012:
                yield wx, wz, 4 + int(_h(wx, wz, seed, 78) * 3)   # trunk height 4..6

class World:
    def __init__(self, seed=1337, plate=None, y0=0, ruler=False, hm_full=False, flat=0, chunktest=False):
        self.seed = seed
        self.chunktest = chunktest                  # every chunk's top layer gets its own block, to see which chunks the AR view draws
        self.flat = flat                            # >0: plain slab of this height (stone, grass top, no decoration) for calibration
        self.y0 = y0                                # world y of the plate's bottom layer (bedrock); the AR table plane is believed to be near here
        self.ruler = ruler                          # marker stripes on the plate's outer shell every 4 layers (calibration)
        self.hm_full = hm_full                      # send heightmap 96 everywhere (the config that rendered bright)
        self.plate = plate                          # (minx, minz, size) -> everything outside this square is air (exposes the cross-section); None = infinite world
        self.chunks = {}                            # (cx,cz) -> (blocks, data)   index (x*16+z)*H + y
        self.extra = {}                             # (x,y,z) -> (id, meta) of blocks above 255 (newblocks.py); the chunk only holds something that looks like them
        self.edits, self.save_file, self.dirty = {}, None, False      # player changes: (x,y,z) -> (id, meta), see load_edits()

    def load_edits(self, path):
        self.save_file = path
        try:
            for k, v in json.load(open(path, encoding="utf-8")).items(): self.edits[tuple(int(n) for n in k.split(","))] = (v[0], v[1])
        except FileNotFoundError: pass
        self.extra = {p: v for p, v in self.edits.items() if v[0] > 255}
        self.chunks.clear()

    def flush_edits(self):
        if not (self.dirty and self.save_file): return
        self.dirty = False
        tmp = self.save_file + ".tmp"
        json.dump({f"{x},{y},{z}": list(v) for (x, y, z), v in list(self.edits.items())}, open(tmp, "w", encoding="utf-8"))
        os.replace(tmp, self.save_file)

    def _gen(self, cx, cz):
        if DIM != "overworld":
            import dimgen
            return dimgen.gen(DIM, self, cx, cz)
        if getattr(self, "style", None) and not self.flat and not self.chunktest:      # plates with "gen": 2
            import worldgen2
            return worldgen2.gen(self, cx, cz)
        if NEWGEN and not self.flat and not self.chunktest:
            import worldgen
            return worldgen.gen(self, cx, cz)
        return self._gen_classic(cx, cz)

    def _gen_classic(self, cx, cz):
        s = self.seed
        blocks = bytearray(16 * 16 * H); data = bytearray(16 * 16 * H)
        tops = {}
        for x in range(16):
            for z in range(16):
                wx, wz = cx * 16 + x, cz * 16 + z
                gh = self.y0 + (self.flat if self.flat else height(wx, wz, s))
                tops[(x, z)] = gh
                beach = gh <= self.y0 + SEA
                col = (x * 16 + z) * H
                for y in range(self.y0, max(gh, self.y0 + SEA)):
                    if y == self.y0: b = BEDROCK
                    elif y < gh - 4: b = STONE
                    elif y < gh - 1: b = SAND if beach else DIRT
                    elif y == gh - 1: b = SAND if beach else (GRASS if gh >= self.y0 + SEA else DIRT)
                    else: b = WATER                 # y>=gh and y<SEA
                    if b == STONE and not self.flat:
                        r = _h(wx * 31 + y, wz, s, 5)
                        ry = y - self.y0
                        if ry < 8 and r < 0.004: b = DIAMOND
                        elif ry < 12 and r < 0.010: b = GOLD
                        elif r < 0.025: b = IRON if ry < 16 else STONE
                        elif r < 0.04: b = COAL
                    blocks[col + y] = b
                if not self.flat and gh >= self.y0 + SEA + 1 and gh < H - 1:        # surface decoration on grass
                    r = _h(wx, wz, s, 9)
                    if r < 0.12: blocks[col + gh] = TALLGRASS; data[col + gh] = 1
                    elif r < 0.125: blocks[col + gh] = DANDELION
                    elif r < 0.13: blocks[col + gh] = POPPY
        for wx0, wz0, th in ([] if self.flat else _tree_origins(cx, cz, s)):
            gh = self.y0 + height(wx0, wz0, s)
            if gh < self.y0 + SEA + 2 or gh + th + 3 >= H: continue
            def put(wx, y, wz, b, only_air=True):
                x, z = wx - cx * 16, wz - cz * 16
                if 0 <= x < 16 and 0 <= z < 16:
                    i = (x * 16 + z) * H + y
                    if not only_air or blocks[i] in (AIR, TALLGRASS, DANDELION, POPPY):
                        blocks[i] = b; data[i] = 0
            top = gh + th
            for dy in range(-1, 2):                      # leaves, two wide layers then two narrow
                pass
            for ly in range(top - 2, top + 2):
                rad = 2 if ly < top else 1
                for dx in range(-rad, rad + 1):
                    for dz in range(-rad, rad + 1):
                        if rad == 2 and abs(dx) == 2 and abs(dz) == 2 and _h(wx0 + dx, wz0 + dz, s, ly) < 0.5: continue
                        put(wx0 + dx, ly, wz0 + dz, LEAVES)
            for ty in range(gh, top + 1): put(wx0, ty, wz0, LOG, False)
        if self.plate:
            px, pz, ps = self.plate
            for x in range(16):
                for z in range(16):
                    wx, wz = cx * 16 + x, cz * 16 + z
                    if not (px <= wx < px + ps and pz <= wz < pz + ps):
                        col = (x * 16 + z) * H
                        blocks[col:col + H] = bytes(H); data[col:col + H] = bytes(H)
        if self.ruler and self.plate:
            px, pz, ps = self.plate
            for x in range(16):
                for z in range(16):
                    wx, wz = cx * 16 + x, cz * 16 + z
                    if px <= wx < px + ps and pz <= wz < pz + ps and (wx in (px, px + ps - 1) or wz in (pz, pz + ps - 1)):
                        col = (x * 16 + z) * H
                        for y in range(self.y0, H):
                            if blocks[col + y] and (y - self.y0) % 4 == 3:
                                blocks[col + y] = RULER[((y - self.y0) // 4) % len(RULER)]
        if self.chunktest:
            CT = {(-1, -1): 41, (0, -1): 42, (1, -1): 57, (-1, 0): 22, (0, 0): 2, (1, 0): 133, (-1, 1): 152, (0, 1): 173, (1, 1): 45}
            tb = CT.get((cx, cz))
            if tb:
                for x in range(16):
                    for z in range(16):
                        blocks[(x * 16 + z) * H + self.y0 + self.flat - 1] = tb
        if self.flat and self.plate:                    # coloured corner columns so the plate's orientation can be read from a screenshot
            px, pz, ps = self.plate
            corners = {(px, pz): 41, (px + ps - 1, pz): 22, (px, pz + ps - 1): 133, (px + ps - 1, pz + ps - 1): 152}   # gold, lapis, emerald, redstone
            for (qx, qz), cb in corners.items():
                if cx * 16 <= qx < cx * 16 + 16 and cz * 16 <= qz < cz * 16 + 16:
                    col = ((qx - cx * 16) * 16 + (qz - cz * 16)) * H
                    for y in range(self.y0, self.y0 + self.flat): blocks[col + y] = cb
        return blocks, data

    def chunk(self, cx, cz):
        c = self.chunks.get((cx, cz))
        if c is None:
            c = self.chunks[(cx, cz)] = self._gen(cx, cz)
            for (x, y, z), (bid, meta) in list(self.edits.items()):
                if (x >> 4, z >> 4) == (cx, cz):
                    i = ((x & 15) * 16 + (z & 15)) * H + y
                    if bid > 255: bid, meta = newblocks.looks(bid, meta)
                    c[0][i] = bid; c[1][i] = meta
        return c

    def get_block(self, x, y, z):
        if not 0 <= y < H: return AIR
        if self.extra and (x, y, z) in self.extra: return self.extra[x, y, z][0]
        b, _ = self.chunk(x >> 4, z >> 4)
        return b[((x & 15) * 16 + (z & 15)) * H + y]

    def get_meta(self, x, y, z):
        if not 0 <= y < H: return 0
        if self.extra and (x, y, z) in self.extra: return self.extra[x, y, z][1]
        _, d = self.chunk(x >> 4, z >> 4); return d[((x & 15) * 16 + (z & 15)) * H + y]

    def set_block(self, x, y, z, bid, meta=0):
        if not 0 <= y < H: return False
        b, d = self.chunk(x >> 4, z >> 4)
        i = ((x & 15) * 16 + (z & 15)) * H + y
        self.edits[(x, y, z)] = (bid, meta & 15); self.dirty = True
        if bid > 255: self.extra[(x, y, z)] = (bid, meta & 15); bid, meta = newblocks.looks(bid, meta)
        elif self.extra: self.extra.pop((x, y, z), None)
        b[i] = bid; d[i] = meta & 15
        return True

    def payload(self, cx, cz):
        """FullChunkData body: 6 legacy sub-chunks, heightmap (uint16 x256), biomes (256), border-blocks byte"""
        blocks, data = self.chunk(cx, cz)
        out = bytearray([H // 16])
        hm = bytearray()
        for sy in range(H // 16):
            ids = bytearray(4096); nib = bytearray(2048)
            for x in range(16):
                for z in range(16):
                    col = (x * 16 + z) * H + sy * 16
                    base = (x << 8) | (z << 4)
                    ids[base:base + 16] = blocks[col:col + 16]
                    for yl in range(16):
                        v = data[col + yl]
                        if v: i = base + yl; nib[i >> 1] |= v << (4 if i & 1 else 0)
            out += b"\x00" + bytes(ids) + bytes(nib)
        for z in range(16):                           # heightmap order unknown; uniform per-column anyway
            for x in range(16):
                col = (x * 16 + z) * H
                t = H if self.hm_full else 0
                for y in range(H - 1, -1, -1):
                    if self.hm_full: break
                    if blocks[col + y] not in (AIR, TALLGRASS, DANDELION, POPPY): t = y + 1; break
                hm += struct.pack("<H", t)
        bio = b"\x01" * 256                           # biome per column (z*16+x), colours grass, leaves and water; 1 = plains
        if getattr(self, "style", None) and DIM == "overworld" and os.environ.get("BEDROCK_BIOMES", "1") != "0":
            import worldgen2; bio = worldgen2.biomes(self, cx, cz)
        out += bytes(hm) + bio + b"\x00"
        for bid in getattr(self, "actors", ()):              # chests etc. are only drawn when their block data follows the chunk
            i = blocks.find(bid)
            while i >= 0:
                import containers
                x, z, y = i // H >> 4, i // H & 15, i % H; out += containers.block_actor_nbt(bid, (cx << 4) + x, y, (cz << 4) + z); i = blocks.find(bid, i + 1)
        return bytes(out)
