"""Adventure worlds: worldgen2 makes the land, this puts a place on it (from the game's own building files, see structures.py), fills chests and sets the guards.
A world is a pure function of (kind, seed): of(world) builds it once. y in here counts from the bottom layer of the plate, like in worldgen2.
KINDS: which places a crystal can open. Add one = write a method build_<name> and list it here: (name, plate size, land styles)."""
import math, random
import structures as S, worldgen2 as g2
from worldgen2 import H, SEA
AIR, DIRT, PLANKS, CHEST, ENDSTONE, BEDROCK = 0, 3, 5, 54, 121, 7
g2.BIOMES.setdefault("endisle", g2.B(9, 17, 4, (), top=(ENDSTONE, 0), under=(ENDSTONE, 0), river=False, island=False))
KINDS = {
 "common":    [("igloo", 32, ("snowy", "taiga")), ("shipwreck", 32, ("island",)), ("hut", 32, ("plains", "desert", "savanna", "taiga", "snowy")), ("fossil", 32, ("desert", "swamp", "mesa"))],
 "uncommon":  [("village", 48, ("plains", "desert", "savanna", "taiga", "snowy")), ("ruins", 40, ("jungle", "forest", "swamp", "flowers"))],
 "rare":      [("outpost", 48, ("plains", "savanna", "forest", "snowy", "desert")), ("deadvillage", 48, ("plains", "desert", "savanna", "taiga", "snowy"))],
 "epic":      [("mansion", 48, ("darkforest", "birch"))],
 "legendary": [("endcity", 48, ("endisle",))],
}
TITLE = {"igloo": "Igloo", "shipwreck": "Shipwreck", "hut": "Lonely house", "fossil": "Fossil dig", "village": "Village", "ruins": "Ruins", "outpost": "Outpost", "deadvillage": "Abandoned village", "mansion": "Mansion", "endcity": "End city"}
SOLID_SKIP = {0, 8, 9, 10, 11, 31, 32, 37, 38, 39, 40, 50, 55, 59, 65, 66, 69, 77, 78, 83, 85, 101, 102, 104, 105, 106, 111, 113, 139, 141, 142, 143, 160, 171, 175, 208, 244}      # nothing is built under these
ZOMBIE, CREEPER, SKELETON, SPIDER, WITCH, BONESPIDER, WOLF, GOLEM, MELON, VWITCH, LOBBER, BOULDER = 32, 33, 34, 35, 45, 5006, 5009, 5011, 5012, 5057, 5058, 5059
ANIMALS = {"cow": 11, "pig": 12, "sheep": 13, "chicken": 10, "horse": 5007, "cat": 22}

# chests: (item, least, most, weight), draws, and the chance of a crystal in the best chest of the place
COMMON = [("bread", 1, 4, 10), ("apple", 1, 4, 8), ("coal", 2, 8, 10), ("iron_ingot", 1, 4, 9), ("arrow", 4, 12, 8), ("string", 1, 5, 5), ("stick", 2, 6, 4), ("torch", 3, 9, 8), ("cooked_beef", 1, 3, 6), ("iron_nugget", 3, 9, 5)]
GOOD = COMMON + [("gold_ingot", 1, 5, 7), ("emerald", 1, 3, 5), ("redstone", 3, 8, 4), ("diamond", 1, 1, 2), ("iron_sword", 1, 1, 3), ("iron_pickaxe", 1, 1, 3), ("bow", 1, 1, 3), ("ender_pearl", 1, 2, 2), ("golden_apple", 1, 1, 2)]
GREAT = GOOD[4:] + [("diamond", 1, 3, 6), ("iron_block", 1, 2, 3), ("gold_block", 1, 2, 2), ("diamond_sword", 1, 1, 1), ("diamond_pickaxe", 1, 1, 1), ("iron_chestplate", 1, 1, 2), ("experience_bottle", 2, 6, 4), ("golden_apple", 1, 2, 4), ("obsidian", 2, 5, 3)]
TOP = GREAT[6:] + [("diamond", 2, 6, 8), ("diamond_block", 1, 1, 1), ("diamond_sword", 1, 1, 4), ("diamond_pickaxe", 1, 1, 4), ("diamond_chestplate", 1, 1, 2), ("emerald_block", 1, 2, 2), ("elytra", 1, 1, 1), ("ender_pearl", 2, 6, 5), ("end_crystal", 1, 1, 2)]
LOOT = {"common": (COMMON, 4, 6), "uncommon": (GOOD, 4, 7), "rare": (GOOD, 6, 9), "epic": (GREAT, 6, 9), "legendary": (TOP, 7, 10)}
CRYSTAL = "adventure_crystal_"
BONUS = {"common": [("common", .35), ("uncommon", .30)], "uncommon": [("common", .6), ("rare", .25)], "rare": [("uncommon", .7), ("epic", .22)], "epic": [("rare", .7), ("legendary", .25)], "legendary": [("epic", .8), ("legendary", .2)]}
def loot(rarity, seed, i, best):
    """chest number i of the place; best = the one chest that may hold crystals"""
    r = random.Random(seed * 977 + i * 31); table, lo, hi = LOOT[rarity]; out = {}
    for _ in range(r.randint(lo, hi) + (2 if best else 0)):
        n, a, b, _w = r.choices(table, [q[3] for q in table])[0]; out[n] = out.get(n, 0) + r.randint(a, b)
    if best:
        for tier, p in BONUS[rarity]:
            if r.random() < p: out[CRYSTAL + tier] = 1
    return out

class Adventure(g2.Gen):
    def __init__(self, world):
        self.adv = world.adv; self.kind, self.rarity = self.adv["kind"], self.adv["rarity"]
        self.pads, self.cells, self.spawns, self.chests, self.boxes, self.found = [], {}, [], [], [], {}
        super().__init__(world); self.r = random.Random(self.s * 13 + 5)
        self.px, self.pz, self.n = self.plate; self.mx, self.mz = self.px + self.n // 2, self.pz + self.n // 2
        getattr(self, "build_" + self.kind)()
        self.col.clear(); self.tree.clear(); self.foundations()
        if not any(self.cells.get(c, (0,))[0] in (54, 146) for c in self.chests):          # nothing to find? then there is a chest outside
            for d in range(2, self.n // 2 - 2):
                x, z = self.mx + d, self.mz + self.r.randint(-3, 3); h = self.height(x, z)
                if h > SEA and not any((x, h + k, z) in self.cells for k in range(-1, 3)): self.chest(x, h, z); break
        self.by_chunk = {}
        for (x, y, z), v in self.cells.items():
            if self.inside(x, z) and 0 < y < H - self.y0: self.by_chunk.setdefault((x >> 4, z >> 4), []).append((((x & 15) * 16 + (z & 15)) * H + self.y0 + y, v))
        self.chests = [c for c in dict.fromkeys(self.chests) if self.cells.get(c, (0,))[0] in (54, 146) and self.inside(c[0], c[2])]
    def _room(self): return None
    def _well(self): return None
    # ---- land ----
    def height(self, x, z):
        """flat under a building, a slope of a few blocks around it"""
        k = (x, z); h = self.col.get(k)
        if h is not None: return h
        h = super().height(x, z); near = None
        for x0, z0, x1, z1, lev, soft in self.pads:
            d = max(x0 - x, x - x1, z0 - z, z - z1, 0)
            if d <= soft and (near is None or d < near[0]): near = (d, lev, soft)
        if near: d, lev, soft = near; t = d / (soft + 1); t = t * t * (3 - 2 * t); h = self.col[k] = int(round(lev + (h - lev) * t))
        return h
    def pad(self, x0, z0, x1, z1, lev, soft=5): self.pads.append((x0, z0, x1, z1, lev, soft)); self.col.clear()
    def level(self, x0, z0, x1, z1):
        """a good ground height for a building on these columns: the middle one, and dry"""
        hs = sorted(self.height(x, z) for x in range(x0, x1 + 1, 2) for z in range(z0, z1 + 1, 2)); return max(SEA + 2, min(hs[len(hs) // 2], 26))
    def wants_tree(self, x, z):
        if any(x0 - 3 <= x <= x1 + 3 and z0 - 3 <= z <= z1 + 3 for x0, z0, x1, z1, _l, _s in self.pads): return None
        return super().wants_tree(x, z)
    def cave(self, x, y, z): return False if self.style == "endisle" or any(x0 - 1 <= x <= x1 + 1 and z0 - 1 <= z <= z1 + 1 for x0, z0, x1, z1, _l, _s in self.pads) else super().cave(x, y, z)
    # ---- building ----
    def put(self, p, x, y, z, air=True, only=None, swap=None):
        """piece p with its corner at x, y, z. air: True = its empty cells clear the land, "in" = only the ones with something above and below (hulls, broken walls), False = never"""
        roof, floor = {}, {}
        if air == "in":
            for (a, b, c), v in p.blocks.items():
                if v[0]: roof[a, c] = max(roof.get((a, c), -1), b); floor[a, c] = min(floor.get((a, c), 99), b)
        for (a, b, c), v in p.blocks.items():
            if only and not only(a, b, c): continue
            if v[0] in (8, 9) and air != True: continue
            if not v[0] and (not air or air == "in" and not floor.get((a, c), 99) < b < roof.get((a, c), -1)): continue
            if swap: v = swap(v, x + a, y + b, z + c)
            if v is not None: self.cells[x + a, y + b, z + c] = v
        self.chests += [(x + a, y + b, z + c) for a, b, c in p.chests]
        return [(t, x + a, y + b, z + c) for t, a, b, c in p.marks]
    def chest(self, x, y, z, face=2): self.cells[x, y, z] = (CHEST, face); self.chests.append((x, y, z))
    def mob(self, aux, x, y, z): self.spawns.append((aux, x, y, z))
    def foundations(self):
        """what stands over a dip gets a base down to the ground"""
        low = {}
        for (x, y, z), v in self.cells.items():
            if v[0] not in SOLID_SKIP and y < low.get((x, z), (99,))[0]: low[x, z] = (y, v)
        for (x, z), (y, v) in low.items():
            if not self.inside(x, z) or (x, z) in self.found: continue
            g = self.height(x, z)
            if 0 < y - g <= 6 and any(x0 <= x <= x1 and z0 <= z <= z1 for x0, z0, x1, z1, _l, _s in self.pads):
                for k in range(g, y): self.cells.setdefault((x, k, z), (DIRT, 0) if v[0] in (2, 3, 198, 60) else ((4, 0) if v[0] in (17, 162, 5) else v))
    def middle(self, sx, sz, away=0): return self.mx - sx // 2 + self.r.randint(-away, away), self.mz - sz // 2 + self.r.randint(-away, away)
    def ring(self, count, near, far, aux):
        """mobs standing around the middle"""
        for i in range(count):
            for _ in range(20):
                a, d = self.r.uniform(0, 6.283), self.r.uniform(near, far); x, z = int(self.mx + math.cos(a) * d), int(self.mz + math.sin(a) * d); h = self.height(x, z)
                if self.inside(x, z, 2) and h > SEA and (x, h, z) not in self.cells: self.mob(self.r.choice(aux), x, h, z); break

    # ---- common ----
    def build_igloo(self):
        t = self.r.randrange(4); top = S.piece("igloo/igloo_top_trapdoor", 0); x, z = self.middle(7, 8, 3); g = self.level(x, z, x + 6, z + 7); self.pad(x - 1, z - 1, x + 7, z + 8, g, 4)
        y = g - 1; self.put(top, x, y, z, "in"); n = max(1, min(4, (y - 5) // 3))
        for i in range(n): self.put(S.piece("igloo/igloo_middle"), x + 2, y - 3 - 3 * i, z + 4)
        by = y - 3 - 3 * n; m = self.put(S.piece("igloo/igloo_bottom"), x, by, z - 2)
        for what, a, b, c in m:
            if what == "chest": self.chests.append((a, b - 1, c)) if self.cells.get((a, b - 1, c), (0,))[0] == CHEST else self.chest(a, b, c)
            elif "illager" in what: self.mob(ZOMBIE, a, b, c)
        self.ring(2, 9, 13, [SKELETON, WOLF])
    def build_shipwreck(self):
        ship = S.piece("shipwreck/" + self.r.choice(["swwithmast", "swrightsideupfull", "swrightsideupfulldegraded", "swwithmastdegraded", "swsidewaysfull"]), self.r.randrange(4)); sx, _, sz = ship.size
        x, z = self.middle(sx, sz); g = self.level(x, z, x + sx - 1, z + sz - 1); y = max(3, min(g, SEA + 3) - 3)
        for what, a, b, c in self.put(ship, x, y, z, "in"):
            if "Chest" in what: self.at_mark(a, b, c)
        for cell, v in list(self.cells.items()):                                    # sand blew into the lowest deck
            if not v[0] and cell[1] < y + 2 and self.r.random() < .6: self.cells[cell] = (12, 0)
        self.ring(3, 6, 14, [ZOMBIE, LOBBER, SKELETON])
    def at_mark(self, a, b, c, face=2):
        """a marker sits on top of (or next to) the chest it means; no chest there = put one"""
        for q in ((a, b - 1, c), (a, b, c), (a, b + 1, c)):
            if self.cells.get(q, (0,))[0] in (54, 146): self.chests.append(q); return
        self.chest(a, b, c, face)
    def build_hut(self):
        st = self.style; hs = [h for h in S.names(f"village/{st}/houses/") if any(k in h for k in ("small_house", "medium_house", "temple", "tannery", "shepherd", "library", "weaponsmith", "tool_smith", "mason"))]
        p = S.piece(self.r.choice(hs), self.r.randrange(4)); sx, _, sz = p.size; x, z = self.middle(sx, sz, 2); g = self.level(x, z, x + sx - 1, z + sz - 1); self.pad(x, z, x + sx - 1, z + sz - 1, g)
        self.put(p, x, g - 1, z); self.house_loot(p, x, g - 1, z, True); self.ring(3, 9, 13, [ZOMBIE, SPIDER, SKELETON, ZOMBIE])
    def house_loot(self, p, x, y, z, must=False):
        """houses without a chest get one on a free bit of floor"""
        if p.chests or not must: return
        spots = [(a, b, c) for (a, b, c), v in p.blocks.items() if v[0] == 0 and 0 < b < 4 and p.blocks.get((a, b - 1, c), (0,))[0] in (5, 4, 24, 98, 159, 172, 1, 43, 45, 44) and any(p.blocks.get((a + i, b, c + j), (0,))[0] in (5, 4, 24, 17, 162, 159, 172, 98, 80) for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                 and any(p.blocks.get((a, k, c), (0,))[0] for k in range(b + 2, p.size[1]))]
        if spots: a, b, c = self.r.choice(sorted(spots)); self.chest(x + a, y + b, z + c, next((f for f, i, j in ((3, 0, 1), (2, 0, -1), (5, 1, 0), (4, -1, 0)) if not p.blocks.get((a + i, b, c + j), (0,))[0]), 2))
    def build_fossil(self):
        for i in range(2):
            p = S.piece("fossils/" + self.r.choice(["fossil_skull_0%d", "fossil_spine_0%d"]) % self.r.randint(1, 4) if i else "fossils/fossil_skull_0%d" % self.r.randint(1, 4), self.r.randrange(4)); sx, sy, sz = p.size
            x, z = self.mx - sx // 2 + (-7 if i else 5), self.mz - sz // 2 + (6 if i else -5); g = self.level(x, z, x + sx - 1, z + sz - 1); self.pad(x, z, x + sx - 1, z + sz - 1, g, 4); self.put(p, x, g - sy // 2, z, False)
            cx, cz = x + sx // 2, z + sz // 2; self.chest(cx, g - sy // 2 - (1 if i else 0) + 1, cz)
        for _ in range(26):                                                         # loose bones and an old camp
            a, d = self.r.uniform(0, 6.283), self.r.uniform(3, 13); x, z = int(self.mx + math.cos(a) * d), int(self.mz + math.sin(a) * d)
            if self.inside(x, z, 1) and self.height(x, z) > SEA: self.cells.setdefault((x, self.height(x, z) - 1, z), (216, self.r.choice((0, 4, 8))) if self.r.random() < .4 else (13, 0))
        self.ring(4, 5, 14, [SKELETON, SKELETON, BONESPIDER, SPIDER])

    # ---- uncommon ----
    def build_village(self, dead=False):
        """a layout can run into the rim or a lake early, so a few are tried and the one with the most houses stays"""
        best = None; keep = ("pads", "cells", "spawns", "chests")
        for _ in range(8):
            self.pads, self.cells, self.spawns, self.chests = [], {}, [], []; self.col.clear(); self.lay_village(dead)
            if best is None or self.homes > best[0]: best = (self.homes, [getattr(self, k) for k in keep])
            if self.homes >= 7: break
        for k, v in zip(keep, best[1]): setattr(self, k, v)
        self.homes = best[0]; self.col.clear()
    def lay_village(self, dead):
        """1.14's own way: start in the middle, every jigsaw block asks for a piece whose jigsaw block looks back at it and has the same type"""
        st, r = self.style, self.r; base = f"village/{st}/"; age = lambda v, x, y, z: v
        start = S.piece(r.choice(S.names(base + "town_centers/")), r.randrange(4)); sx, _, sz = start.size; x, z = self.middle(sx, sz)
        street = [q for q in (S.names(base + "streets/") + S.names(base + "terminators/"))]; ends = S.names(base + "terminators/") or S.names("village/plains/terminators/"); houses = S.names(base + "houses/")
        g = max(SEA + 2, self.level(self.px + 10, self.pz + 10, self.px + self.n - 11, self.pz + self.n - 11)); low = min((j[1] for j in start.joints if j[5] == "street"), default=1)
        if dead: age = self.rot
        todo, placed, homes, mobs_at, tries, taken = [], [], 0, [], 0, set()
        def ground(name, p, x, z):
            """columns a piece needs: a house its whole box, a street only where it really has blocks (its box is mostly empty and the houses stand in there)"""
            return {(x + a, z + c) for a in range(p.size[0]) for c in range(p.size[2])} if "/houses/" in name else {(x + a, z + c) for (a, b, c), v in p.blocks.items() if v[0]}
        def fits(name, p, x, z): q = ground(name, p, x, z); return all(self.inside(a, b, 1) for a, b in q) and not q & taken
        def add(name, p, x, y, z, skip=None):
            nonlocal homes
            home = "/houses/" in name; q = ground(name, p, x, z); taken.update(q); placed.append((min(a for a, _ in q), min(b for _, b in q), max(a for a, _ in q), max(b for _, b in q))); self.pad(*placed[-1], g, 5)
            self.put(p, x, y, z, True, swap=age); homes += home
            if home: self.house_loot(p, x, y, z, homes in (2, 4))
            for j in p.joints:
                if j != skip: todo.append((x + j[0], y + j[1], z + j[2], *j[3:]))
        y0 = g - 1 - max(0, low - 1) if low else g - 1; add("start", start, x, y0, z)
        while todo and tries < 300:
            tries += 1; q = min(range(len(todo)), key=lambda k: (0 if todo[k][4].endswith("streets") and len(placed) < 6 else 1, k)); jx, jy, jz, d, pool, typ = todo.pop(q)
            if pool in ("", "empty"): continue
            if d in ("up", "down"):
                if any(k in pool for k in ("villagers", "cats", "animals", "sheep", "iron_golem")): mobs_at.append((pool, jx, jy + 1, jz)); continue
                if "decor" in pool:
                    lamps = [n for n in S.names(base) if n.count("/") == 2 and "lamp" in n]
                    if lamps: p = S.piece(r.choice(lamps), r.randrange(4)); self.put(p, jx - p.size[0] // 2, jy + 1, jz - p.size[2] // 2, False, swap=age)
                continue
            dx, dz = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}[d]; back = {"north": "south", "south": "north", "west": "east", "east": "west"}[d]
            names = list(houses if pool.endswith("houses") else street); r.shuffle(names)
            if pool.endswith("streets"): names = names[:14] + list(ends)
            done = False
            for name in names:
                for t in r.sample(range(4), 4):
                    p = S.piece(name, t)
                    for j in p.joints:
                        if j[3] != back or j[5] != typ: continue
                        x, y, z = jx + dx - j[0], jy - j[1], jz + dz - j[2]
                        if fits(name, p, x, z): add(name, p, x, y, z, j); done = True; break
                    if done: break
                if done: break
        self.homes = homes; self.g = g
        if dead:
            for x0, z0, x1, z1 in placed[1:10]: self.mob(r.choice([ZOMBIE, ZOMBIE, LOBBER, BOULDER]), (x0 + x1) // 2, g, (z0 + z1) // 2)
            self.ring(3, 10, 21, [ZOMBIE, SPIDER, WITCH]); return
        self.mob(GOLEM, self.mx + 2, g, self.mz + 2); self.ring(2, 17, 22, [ZOMBIE, SKELETON])
        for pool, x, y, z in mobs_at[:14]:
            k = next((v for n, v in ANIMALS.items() if n in pool), None) or (r.choice([11, 12, 13]) if "animals" in pool else None)
            if k: self.mob(k, x, y, z)
    def build_deadvillage(self): self.build_village(True)
    def rot(self, v, x, y, z):
        """years without anyone: lights out, doors gone, moss, webs"""
        q = g2._h(x + y * 57, z, self.s, 91)
        if v[0] in (50, 64, 193, 194, 195, 196, 197, 71): return (0, 0)
        if v[0] == 4 and q < .5: return (48, 0)
        if v[0] in (20, 102, 160, 241) and q < .6: return (30, 0) if q < .3 else (0, 0)
        if v[0] in (59, 141, 142, 244): return (32, 0) if q < .3 else (0, 0)
        if v[0] in (5, 159, 24, 17) and q < .07: return (0, 0)
        return v
    def build_ruins(self):
        r = self.r; warm = self.style in ("jungle", "swamp") and r.random() < .5; big = r.choice([1, 2, 3, 8]); t = r.randrange(4); x, z = self.middle(16, 16); g = self.level(x + 2, z + 2, x + 13, z + 13); self.pad(x + 1, z + 1, x + 14, z + 14, g)
        def one(num, x, z, g, pre, t):
            if warm: layers = [(f"ruin/{pre}ruin_warm{r.choice([4, 5, 6, 7]) if pre else num}", 1.0)]
            else: layers = [(f"ruin/{pre}ruin{num}_brick", .95), (f"ruin/{pre}ruin{num}_cracked", .5), (f"ruin/{pre}ruin{num}_mossy", .4)]
            for name, whole in layers:
                p = S.piece(name, t); m = self.put(p, x, g - 1, z, False, only=lambda a, b, c: g2._h(x + a + b * 31, z + c, self.s, len(name)) < whole)
                for what, a, b, c in m:
                    if what == "chest" and (a, b, c) not in self.chests and (pre or r.random() < .5): self.chest(a, b, c, r.randint(2, 5))
        one(big, x, z, g, "big_", t)
        for i in range(6):
            a = i * 1.047 + r.uniform(-.2, .2); d = self.n / 2 - 6; sx, sz = int(self.mx + math.cos(a) * d) - 3, int(self.mz + math.sin(a) * d) - 3
            if not (self.inside(sx, sz, 1) and self.inside(sx + 6, sz + 6, 1)): continue
            h = self.level(sx, sz, sx + 6, sz + 6); self.pad(sx, sz, sx + 6, sz + 6, h, 3); one(r.randint(1, 8), sx, sz, h, "", r.randrange(4))
        if not self.chests: self.chest(self.mx, g, self.mz)
        for (x, y, z), v in list(self.cells.items()):                                # plants took over
            if v[0] in (98, 24) and (x, y + 1, z) not in self.cells and g2._h(x, z + y * 7, self.s, 92) < .1: self.cells[x, y + 1, z] = (31, r.choice((1, 2)))
        self.ring(5, 8, 18, [ZOMBIE, SKELETON, SPIDER, WITCH, BOULDER])

    # ---- rare ----
    def build_outpost(self):
        r = self.r; t = r.randrange(4); p = S.piece("pillageroutpost/watchtower", t); x, z = self.middle(15, 15, 2); g = self.level(x, z, x + 14, z + 14); self.pad(x, z, x + 14, z + 14, g, 6)
        marks = self.put(p, x, g - 1, z, "in"); self.put(S.piece("pillageroutpost/watchtower_overgrown", t), x, g - 1, z, False, only=lambda a, b, c: g2._h(x + a + b * 31, z + c, self.s, 93) < .12)
        for what, a, b, c in marks:
            if "hest" in what: self.at_mark(a, b, c)
            elif "aptain" in what: self.mob(VWITCH, a, b, c)
            else: self.mob(r.choice([SKELETON, BONESPIDER]), a, b, c)
        feats = ["feature_cage1", "feature_cage2", "feature_tent1", "feature_tent2", "feature_logs", "feature_targets"]; r.shuffle(feats); feats = ["feature_cage1"] + [f for f in feats if f != "feature_cage1"]
        for i, f in enumerate(feats[:5]):
            q = S.piece("pillageroutpost/" + f, r.randrange(4)); a = i * 1.2566 + .4; d = 16; sx, sz = int(self.mx + math.cos(a) * d) - q.size[0] // 2, int(self.mz + math.sin(a) * d) - q.size[2] // 2
            if not (self.inside(sx, sz, 1) and self.inside(sx + q.size[0], sz + q.size[2], 1)): continue
            h = self.level(sx, sz, sx + q.size[0], sz + q.size[2]); self.pad(sx, sz, sx + q.size[0] - 1, sz + q.size[2] - 1, h, 3)
            for what, a, b, c in self.put(q, sx, h - (0 if "tent" in f or "logs" in f or "targets" in f else 1), sz, False):
                if "age" in what: self.mob(GOLEM, a, b, c)                               # the prisoner: let it out and it fights for you
            if "tent" in f: self.chest(sx + q.size[0] // 2, h, sz + q.size[2] // 2)
        self.ring(6, 9, 21, [SKELETON, LOBBER, BOULDER, WOLF, ZOMBIE])

    # ---- epic ----
    def build_mansion(self):
        """a small one from the mansion's own rooms: 3 x 3 cells of 8, two floors, the corridor runs from the door to the stairs. A room file is 7 wide and opens to the east (turn 0) in rows 2..4"""
        r = self.r; W = 24; x0, z0 = self.mx - W // 2, self.mz - W // 2; g = self.level(x0, z0, x0 + W, z0 + W); self.pad(x0 - 2, z0 - 2, x0 + W + 3, z0 + W + 6, g, 6); y1, y2 = g - 1, g + 7
        P = lambda n, t=0: S.piece("mansion/" + n, t); a1 = [f"1x1_a{i}" for i in range(1, 6)] + ["1x1_as1", "1x1_as2"]; b1 = [f"1x1_b{i}" for i in range(1, 6)]; r.shuffle(a1); r.shuffle(b1)
        for x in range(x0, x0 + W + 1):                                               # frame: floor slab, wall posts
            for z in range(z0, z0 + W + 1):
                self.cells[x, y1, z] = (PLANKS, 5)
                if (x - x0) % 8 == 0 and (z - z0) % 8 == 0:
                    for y in range(y1, y2 + 11): self.cells[x, y, z] = (162, 1)
        def wall(kind, x, z, y, ns):                                                 # ns: the wall runs north-south
            if ns: self.put(P(kind), x, y, z)
            else: self.put(P(kind, 1), x - 1, y, z)
        for f, y in ((0, y1), (1, y2)):
            tag = "_2" if f else ""
            for i in range(3):
                for j in range(3):
                    cx, cz = x0 + 8 * i + 1, z0 + 8 * j + 1
                    if i == 1: self.put(P("corridor_floor" + tag, 1), cx, y, cz); continue
                    room = (b1 if f else a1)[(i // 2) * 3 + j - (1 if f and i == 2 and j else 0)] if not (f and i == 2 and j == 2) else r.choice(b1)
                    for what, a, b, c in self.put(P(room, 0 if i == 0 else 2), cx, y, cz):
                        if "hest" in what: self.at_mark(a, b, c)
                    self.mob(r.choice([SKELETON, VWITCH, WITCH, BOULDER, SPIDER]), cx + (5 if i == 0 else 1), y + 1, cz + 3)
            for i in range(4):
                for j in range(3):
                    cx, cz = x0 + 8 * i, z0 + 8 * j
                    if i in (1, 2): wall("indoors_door" + tag, cx, cz, y, True)
                    if j in (1, 2) and i != 3 and i != 1: wall("indoors_wall" + tag, x0 + 8 * i, cz, y, False)
            for j in range(3):
                self.put(P("wall_window" if f or j != 1 else "wall_flat"), x0 + W, y, z0 + 8 * j); self.put(P("wall_window" if f or j != 1 else "wall_flat", 2), x0 - 1, y, z0 + 8 * j)
                self.put(P("wall_window" if f or j != 1 else "wall_flat", 1), x0 + 8 * j, y, z0 + W); self.put(P("wall_window" if j != 1 else "wall_flat", 3), x0 + 8 * j, y, z0 - 1)
        for x in range(x0, x0 + W + 1):                                               # second wall row up to the roof
            for z in range(z0, z0 + W + 1):
                if x in (x0, x0 + W) or z in (z0, z0 + W):
                    for y in range(y2 + 8, y2 + 11): self.cells[x, y, z] = (PLANKS, 5)
        dx = x0 + 11                                                                  # the front door, in the south wall
        for x in range(dx, dx + 3):
            for y in range(y1 + 1, y1 + 4):
                for z in (z0 + W, z0 + W + 1): self.cells[x, y, z] = (0, 0)
            self.cells[x, y1, z0 + W + 1] = self.cells[x, y1, z0 + W + 2] = (4, 0); self.cells[x, y1, z0 + W + 3] = (67, 3)
        for x in (dx - 1, dx + 3): self.cells[x, y1 + 3, z0 + W + 2] = (50, 3)
        for k in range(8):                                                            # stairs at the far end of the corridor, climbing north
            for x in (x0 + 9, x0 + 10):
                self.cells[x, y1 + 1 + k, z0 + 9 - k] = (164, 3)
                for y in range(y1 + 1, y1 + 1 + k): self.cells[x, y, z0 + 9 - k] = (PLANKS, 5)
                for y in range(y1 + 2 + k, y1 + 6 + k): self.cells[x, y, z0 + 9 - k] = (0, 0)
        top = y2 + 8                                                                 # roof: cobble rim on the walls, slopes outwards, flat in the middle
        for x in range(x0 - 1, x0 + W + 2):
            for z in range(z0 - 1, z0 + W + 2): self.cells[x, top + 3, z] = (PLANKS, 5)
        for j in range(3): self.put(P("roof_front"), x0 + W - 1, top, z0 + 8 * j, False); self.put(P("roof_front", 2), x0 - 2, top, z0 + 8 * j + 1, False); self.put(P("roof_front", 1), x0 + 8 * j + 1, top, z0 + W - 1, False); self.put(P("roof_front", 3), x0 + 8 * j, top, z0 - 2, False)
        self.put(P("roof_corner"), x0 + W - 1, top, z0 + W - 1, False); self.put(P("roof_corner", 1), x0 - 2, top, z0 + W - 1, False); self.put(P("roof_corner", 2), x0 - 2, top, z0 - 2, False); self.put(P("roof_corner", 3), x0 + W - 1, top, z0 - 2, False)
        self.chest(x0 + 12, y2 + 1, z0 + 21); self.chest(x0 + 14, y1 + 1, z0 + 2); self.mob(VWITCH, x0 + 12, y2 + 1, z0 + 19); self.mob(SKELETON, x0 + 12, y1 + 1, z0 + 14); self.ring(3, 17, 22, [ZOMBIE, LOBBER, WOLF])

    # ---- legendary ----
    def build_endcity(self):
        """house, tower and ship the way the game stacks them (each step is relative to the piece before)"""
        r = self.r; P = lambda n, t=0: S.piece("endcity/" + n, t); x, z = self.mx - 14, self.mz - 12; g = self.level(x - 3, z - 3, x + 13, z + 13); self.pad(x - 3, z - 3, x + 13, z + 13, g, 7); y = g - 1; marks = []
        def step(p, dx, dy, dz, air=False):
            nonlocal x, y, z
            x, y, z = x + dx, y + dy, z + dz; marks.extend(self.put(p, x, y, z, air))
        step(P("base_floor"), 0, 0, 0, True); step(P(r.choice(["second_floor", "second_floor_2"])), -1, 0, -1); step(P(r.choice(["third_floor", "third_floor_b", "third_floor_c"])), -1, 4, -1); step(P("third_roof"), -1, 8, -1, True)
        step(P("tower_base"), 4, -3, 4, True); step(P("tower_piece"), 0, 7, 0, True)
        for _ in range(r.randint(1, 3)): step(P("tower_piece"), 0, 4, 0, True)
        step(P("tower_top"), -1, 4, -1, True); ty = y
        ship = P("ship", r.choice((0, 2))); sx, sz = self.px + self.n - ship.size[0] - 3, self.mz - ship.size[2] // 2; marks += self.put(ship, sx, min(H - self.y0 - 26, max(g + 9, ty - 12)), sz, False)
        for what, a, b, c in marks:
            if "Chest" in what: self.at_mark(a, b, c)
            elif "Elytra" in what: self.chest(a, b, c)
            elif "Sentry" in what: self.mob(r.choice([BONESPIDER, WOLF, VWITCH, SKELETON]), a, b, c)
        for _ in range(9):                                                            # chorus plants
            a, d = r.uniform(0, 6.283), r.uniform(9, 21); cx, cz = int(self.mx + math.cos(a) * d), int(self.mz + math.sin(a) * d); h = self.height(cx, cz)
            if self.inside(cx, cz, 2) and not any((cx, h + k, cz) in self.cells for k in range(6)):
                k = r.randint(2, 5)
                for i in range(k): self.cells[cx, h + i, cz] = (240, 0)
                self.cells[cx, h + k, cz] = (200, 5)
        self.ring(4, 8, 20, [BONESPIDER, WOLF])

    # ---- a chunk ----
    def chunk(self, cx, cz):
        blocks, data = super().chunk(cx, cz)
        if self.style == "endisle":
            y0 = self.y0
            for i, b in enumerate(blocks):
                if b and b != BEDROCK: blocks[i], data[i] = ENDSTONE, 0
            for x in range(16):                                                       # an island: thinner towards the rim, ragged below
                for z in range(16):
                    wx, wz = cx * 16 + x, cz * 16 + z
                    if not self.inside(wx, wz): continue
                    d = math.hypot(wx - self.mx + .5, wz - self.mz + .5) / (self.n / 2); g = self.height(wx, wz); c = (x * 16 + z) * H + y0
                    bottom = g if d > 1.02 + (self.n2(wx / 5, wz / 5, 95) - .5) * .25 and not any(x0 <= wx <= x1 and z0 <= wz <= z1 for x0, z0, x1, z1, _l, _s in self.pads) else max(1, int(g - 3 - (1 - min(1, d)) * 11 - self.n2(wx / 4, wz / 4, 96) * 4))
                    for y in range(0, min(bottom, H - y0)): blocks[c + y] = data[c + y] = 0
        for i, v in self.by_chunk.get((cx, cz), ()): blocks[i], data[i] = v
        return blocks, data
    def loot_cells(self): return [(x, self.y0 + y, z) for x, y, z in self.chests]
    def fill(self):
        """{cell: contents}: the chest furthest from the middle holds the crystals"""
        best = max(range(len(self.chests)), key=lambda i: (abs(self.chests[i][1] - self.height(self.mx, self.mz)), i), default=None)
        return {c: loot(self.rarity, self.s, i, i == best) for i, c in enumerate(self.loot_cells())}
    def guards(self, get):
        """for the mob file: [number, x, y, z, health, placed by the player]. get(x, y, z) -> block id of the finished world; everyone is moved to the nearest cell they can stand in"""
        import mobs
        out = []; near = sorted(((a, b, c) for a in range(-3, 4) for b in range(-4, 5) for c in range(-3, 4)), key=lambda q: q[0] ** 2 + q[2] ** 2 + abs(q[1]) * 1.5)
        for aux, x, y, z in self.spawns:
            if aux not in mobs.D: continue
            for a, b, c in near:
                X, Y, Z = x + a, self.y0 + y + b, z + c; low = get(X, Y - 1, Z)
                if self.inside(X, Z, 1) and Y < H - 3 and low not in mobs.SOFT and low not in mobs.BAD and all(get(X, Y + k, Z) in mobs.SOFT for k in range(3 if mobs.D[aux][1] == "golem" else 2)): out.append([aux, X + .5, Y, Z + .5, mobs.D[aux][3], False]); break
        return out

def of(world):
    g = world.__dict__.get("_g2")
    if g is None: g = world.__dict__["_g2"] = Adventure(world)
    return g
def pick(rarity, seed):
    """what a crystal of this rarity opens"""
    r = random.Random(seed); kind, size, styles = r.choice(KINDS[rarity]); return kind, size, r.choice(styles)
