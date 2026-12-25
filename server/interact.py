"""Things that react when you tap them, and redstone: doors, trapdoors, gates, levers, buttons, pressure plates, dust, torches, lamps.
Pure logic. The Bedrock server hands in get(x,y,z) -> (id, meta), apply({cell: (id, meta)}) and pop(cell, id).
Bit meanings are Bedrock's classic block data."""
import heapq, math, time
import newblocks
DOOR_ITEM = {"wooden_door": 64, "iron_door": 71, "spruce_door": 193, "birch_door": 194, "jungle_door": 195, "acacia_door": 196, "dark_oak_door": 197}
DOORS = set(DOOR_ITEM.values())
TRAPS, GATES, BUTTONS, PLATES = {96, 167}, {107, 183, 184, 185, 186, 187}, {77: 1.0, 143: 1.5}, {70, 72, 147, 148}
TRAPS |= newblocks.TRAPS; PLATES |= newblocks.PLATES; BUTTONS.update({b: 1.5 for b in newblocks.BUTTONS})
LEVER, WIRE, TORCH_ON, TORCH_OFF, LAMP_OFF, LAMP_ON, RS_BLOCK = 69, 55, 76, 75, 123, 124, 152
IRON = {71, 167}                                              # only redstone opens these
DROPS = {**{b: n for n, b in DOOR_ITEM.items()}, WIRE: "redstone", TORCH_OFF: "redstone_torch", LAMP_ON: "redstone_lamp", 83: "reeds"}
PARTS = DOORS | TRAPS | GATES | set(BUTTONS) | PLATES | {LEVER, WIRE, TORCH_ON, TORCH_OFF, LAMP_OFF, LAMP_ON, RS_BLOCK}
FACE = {0: (0, -1, 0), 1: (0, 1, 0), 2: (0, 0, -1), 3: (0, 0, 1), 4: (-1, 0, 0), 5: (1, 0, 0)}
THIN = {0, 6, 8, 9, 10, 11, 20, 27, 28, 31, 32, 37, 38, 39, 40, 50, 51, 59, 63, 65, 66, 68, 78, 83, 106, 171, 175} | newblocks.THIN | (PARTS - {RS_BLOCK, LAMP_OFF, LAMP_ON})   # carry no power, nothing sticks to them
def add(p, d): return (p[0] + d[0], p[1] + d[1], p[2] + d[2])
def around(p): return [add(p, d) for d in FACE.values()]
def heading(yaw):
    """0 south, 1 west, 2 north, 3 east: where the player looks"""
    return math.floor(yaw / 90.0 + 0.5) & 3
HEAD_FACE = {0: 3, 1: 4, 2: 2, 3: 5}
def attached(bid, m):
    """offset from a lever / button / torch / plate / dust to the block that carries it"""
    if bid in BUTTONS: d = FACE.get(m & 7, FACE[1]); return (-d[0], -d[1], -d[2])
    if bid == LEVER: return {1: (-1, 0, 0), 2: (1, 0, 0), 3: (0, 0, -1), 4: (0, 0, 1), 0: (0, 1, 0), 7: (0, 1, 0)}.get(m & 7, (0, -1, 0))
    if bid in (TORCH_ON, TORCH_OFF): return {1: (-1, 0, 0), 2: (1, 0, 0), 3: (0, 0, -1), 4: (0, 0, 1)}.get(m, (0, -1, 0))
    return (0, -1, 0)

STEEP = 45.0                                                  # looking down/up more than this many degrees = pistons and dispensers stand upright
def place_meta(bid, aux, face, yaw, high, pitch=0.0):
    """meta for blocks that turn with the player or the clicked face; None = not one of those. high = clicked the upper half"""
    h = heading(yaw); top = face == 0 or (face != 1 and high)
    if bid in STAIRS: return {3: 0, 1: 1, 0: 2, 2: 3}[h] | (4 if top else 0)
    if bid in TRAPS: f = face if face >= 2 else HEAD_FACE[(h + 2) & 3]; return (5 - f) | (4 if top else 0)
    if bid in GATES: return h
    if bid == LEVER: return {0: 7 if h & 1 == 0 else 0, 1: 5 if h & 1 == 0 else 6, 2: 4, 3: 3, 4: 2, 5: 1}[face]
    if bid in BUTTONS: return face
    if bid in (33, 29, 23, 125, 251) and abs(pitch) >= STEEP: return int(pitch > 0) ^ (bid == 251)     # upright: the front looks back at the player (observer: away)
    if bid in (33, 29): return HEAD_FACE[h]                                     # pistons count the sides the other way round (PistonBlockActorRenderer 01700b68: 2 = +z, 3 = -z, 4 = +x, 5 = -x)
    if bid == 251: return {0: 3, 1: 4, 2: 2, 3: 5}[h]
    if bid in (54, 146, 130, 61, 23, 125): return HEAD_FACE[(h + 2) & 3]        # chests, furnace, dispenser, dropper: front towards the player
    if bid in (86, 91): return (h + 2) & 3
    if bid == 145: return (h + 1) & 3 | (aux & 12)                              # anvil: its long side across your view
    if bid in SLABS: return (aux & 7) | (8 if top else 0)
    return newblocks.meta(bid, aux, face, h, top, pitch) if bid > 255 else None
STAIRS = {53, 67, 108, 109, 114, 128, 134, 135, 136, 156, 163, 164, 180, 203} | newblocks.STAIRS
SLABS = {44, 158, 182} | newblocks.SLABS

class Redstone:
    def __init__(self, get, apply, pop, log): self.get, self.apply, self.pop, self.log = get, apply, pop, log; self.reset()
    def reset(self): self.parts, self.due, self.powered, self.dirty, self.last = set(), {}, {}, False, 0.0
    def load(self, cells): self.reset(); self.parts = {c for c, bid in cells if bid in PARTS}; self.dirty = bool(self.parts)
    def changed(self, p, bid):
        """a block was set at p"""
        if bid in PARTS: self.parts.add(p)
        elif p in self.parts: self.parts.discard(p); self.powered.pop(p, None); self.due.pop(p, None)
        if self.parts: self.dirty = True

    def use(self, p):
        """tapped: True when something happened"""
        bid, m = self.get(*p)
        if bid in IRON: return False
        if bid in DOORS:
            low = add(p, (0, -1, 0)) if m & 8 else p
            b, lm = self.get(*low)
            if b != bid: return False
            self.apply({low: (bid, lm ^ 4)}); return True
        if bid in TRAPS: self.apply({p: (bid, m ^ 8)}); return True
        if bid in GATES: self.apply({p: (bid, m ^ 4)}); return True
        if bid == LEVER: self.apply({p: (bid, m ^ 8)}); self.dirty = True; return True
        if bid in BUTTONS:
            if not m & 8: self.apply({p: (bid, m | 8)}); self.due[p] = time.time() + BUTTONS[bid]; self.dirty = True
            return True
        return False

    def solid(self, p): return self.get(*p)[0] not in THIN
    def tick(self, feet):
        """feet = cells mobs stand in"""
        now = time.time()
        if not self.parts or now - self.last < 0.1: return
        self.last = now; out = {}
        for p in list(self.due):
            if now < self.due[p]: continue
            del self.due[p]; bid, m = self.get(*p)
            if bid in BUTTONS and m & 8: out[p] = (bid, m & 7)
            elif bid in (TORCH_ON, TORCH_OFF): out[p] = (TORCH_OFF if bid == TORCH_ON else TORCH_ON, m)
        for p in self.parts:
            bid, m = self.get(*p)
            if bid in PLATES and bool(m) != (p in feet): out[p] = (bid, 1 if p in feet else 0)
        if out: self.apply(out); self.dirty = True
        if self.dirty: self.dirty = False; self.solve(now)

    def solve(self, now):
        # 1. parts that lost the block they sit on fall off
        for p in list(self.parts):
            bid, m = self.get(*p)
            if bid in (LEVER, WIRE, TORCH_ON, TORCH_OFF) or bid in BUTTONS or bid in PLATES or (bid in DOORS and not m & 8):
                if not self.solid(add(p, attached(bid, m))): self.pop(p, bid); self.parts.discard(p); self.dirty = True
        st = {p: self.get(*p) for p in self.parts}; wires = {p for p, (b, _) in st.items() if b == WIRE}
        # 2. sources and the blocks they charge
        src, strong = set(), set()
        for p, (b, m) in st.items():
            if (b == LEVER or b in BUTTONS) and m & 8 or b in PLATES and m: src.add(p); strong.add(add(p, attached(b, m)))
            elif b == TORCH_ON: src.add(p); strong.add(add(p, (0, 1, 0)))
            elif b == RS_BLOCK: src.add(p)
        strong = {p for p in strong if self.solid(p)}
        # 3. dust: 15 next to a source, one less per step, also one block up or down
        level, heap = {}, []
        for w in wires:
            if any(n in src or n in strong for n in around(w)): heap.append((-15, w))
        heapq.heapify(heap)
        while heap:
            l, w = heapq.heappop(heap)
            if w in level: continue
            level[w] = -l
            if -l <= 1: continue
            for d in (2, 3, 4, 5):
                n = add(w, FACE[d]); steps = [n]
                if not self.solid(add(w, (0, 1, 0))): steps.append(add(n, (0, 1, 0)))
                if not self.solid(n): steps.append(add(n, (0, -1, 0)))
                for s in steps:
                    if s in wires and s not in level: heapq.heappush(heap, (l + 1, s))
        weak = {add(w, d) for w in level for d in ((0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1))}
        charged = strong | {p for p in weak if self.solid(p)}
        def power(p): return any(n in src or level.get(n) or n in charged for n in around(p))
        # 4. what changes
        out = {w: (WIRE, level.get(w, 0)) for w in wires if st[w][1] != level.get(w, 0)}
        for p, (b, m) in st.items():
            if b in (TORCH_ON, TORCH_OFF):
                want_on = add(p, attached(b, m)) not in charged
                if want_on != (b == TORCH_ON): self.due.setdefault(p, now + 0.1)
                else: self.due.pop(p, None)
            elif b in (LAMP_OFF, LAMP_ON):
                on = power(p) or p in strong
                if on != (b == LAMP_ON): out[p] = (LAMP_ON if on else LAMP_OFF, m)
            elif b in TRAPS or b in GATES or b in DOORS and not m & 8:
                on = power(p) or (b in DOORS and power(add(p, (0, 1, 0)))); was = self.powered.get(p, False); self.powered[p] = on
                bit = 8 if b in TRAPS else 4
                if on != was and bool(m & bit) != on: out[p] = (b, m ^ bit)       # only when the power changes, so opening by hand still works
        if out: self.apply(out)
