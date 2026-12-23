"""Chests. The game has no chest window (the pack only has the crafting screens), so a chest works by tapping:
  tap it with an item or block selected  -> the whole stack of that hotbar slot goes in
  tap it with the hand / interact tool   -> the lid opens and what is inside floats above it for a few seconds
  tap it again while it is open          -> everything flies to you and the lid closes (empty: it just closes)
  break it                               -> everything drops
Contents: saves/<plate>.chests.json {"x,y,z": {"item:aux": count}}. An ender chest shares one content over all plates (saves/ender.chests.json)."""
import json, math, os, time
CHESTS, ENDER = {54, 146}, 130
ALL = CHESTS | {ENDER}
SLOTS, STACK, SHOW, SHOW_MAX = 27, 64, 3.0, 9                   # SHOW = seconds the lid stays open when you do nothing
# blocks that the client only draws when it also gets their block data with the chunk: legacy id -> NBT id (loadStatic 039ae014)
BLOCK_ACTOR = {54: "Chest", 146: "Chest", 130: "EnderChest", 116: "EnchantTable", 33: "PistonArm", 29: "PistonArm"}         # a piston without it has no head

def uv(v):
    out = bytearray()
    while True:
        b = v & 0x7f; v >>= 7; out.append(b | (0x80 if v else 0))
        if not v: return bytes(out)
def sv(v): return uv(((v << 1) ^ (v >> 31)) & 0xffffffff)
def block_actor_nbt(bid, x, y, z):
    """network NBT {id, x, y, z}, read by deserializeBlockEntities 03b13134 at the end of a chunk"""
    st = lambda t: uv(len(t)) + t.encode(); n = BLOCK_ACTOR[bid]
    return b"\x0a\x00" + b"\x08" + st("id") + st(n) + b"".join(b"\x03" + st(k) + sv(v) for k, v in (("x", x), ("y", y), ("z", z))) + (b"\x01" + st("Sticky") + b"\x01" if bid == 29 else b"") + b"\x00"
def pk_lid(x, y, z, is_open): return b"\x1a" + sv(x) + uv(y) + sv(z) + sv(1) + sv(1 if is_open else 0)      # BlockEvent, read 030e9260
def stacks(d): return sum(math.ceil(n / STACK) for n in d.values())

class Chests:
    def __init__(self, send, log, item, remove, move, fly, sound):
        """item(eid, name, count, x, y, z) -> packet or None; remove(eid), move(eid, x, y, z) -> packets; fly(name, count, cell) = drop that flies to the player"""
        self.send, self.log, self.item, self.remove, self.move, self.fly, self.sound = send, log, item, remove, move, fly, sound
        self.path = None; self.data, self.ender, self.open_now, self.eid = {}, {}, {}, 950000
    def _read(self, p):
        try:
            with open(p, encoding="utf-8") as fh: return json.load(fh)
        except (OSError, ValueError): return {}
    def load(self, path):
        self.path, self.epath = path, os.path.join(os.path.dirname(path), "ender.chests.json")
        self.data = {tuple(map(int, k.split(","))): v for k, v in self._read(path).items()}; self.ender = self._read(self.epath); self.open_now = {}
    def save(self):
        if not self.path: return
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        for p, d in ((self.path, {",".join(map(str, k)): v for k, v in self.data.items()}), (self.epath, self.ender)):
            with open(p + ".tmp", "w", encoding="utf-8") as fh: json.dump(d, fh, indent=1)
            os.replace(p + ".tmp", p)
    def inside(self, c, bid): return self.ender if bid == ENDER else self.data.setdefault(c, {})
    def room(self, c, bid, name, n):
        d = dict(self.inside(c, bid)); d[name] = d.get(name, 0) + n; return stacks(d) <= SLOTS
    def put(self, c, bid, name, n):
        d = self.inside(c, bid); d[name] = d.get(name, 0) + n; self.save(); self.lid(c, bid, True); self.log(f"   CHEST {c}: {n} {name} put in, now {stacks(d)} of {SLOTS} stacks: {d}")
        self.show(c, bid); self.open_now[c]["until"] = time.time() + 1.5
    def lid(self, c, bid, up): self.send(pk_lid(*c, up)); self.sound((71 if bid == ENDER else 67) + (0 if up else 1), *(k + 0.5 for k in c))
    def hide(self, o):
        if o["show"]: self.send(*(self.remove(e) for e, _ in o["show"])); o["show"] = []
    def show(self, c, bid):
        o = self.open_now.setdefault(c, {"show": [], "bid": bid}); self.hide(o); o["until"], o["sent"] = time.time() + SHOW, 0.0
        its = list(self.inside(c, bid).items())[:SHOW_MAX]
        for i, (name, n) in enumerate(its):
            row = min(len(its) - i // 3 * 3, 3); p = (c[0] + 0.5 + (i % 3 - (row - 1) / 2) * 0.5, c[1] + 1.25 + i // 3 * 0.5, c[2] + 0.5); self.eid += 1
            pk = self.item(self.eid, name, min(n, STACK), *p)
            if pk: self.send(pk); o["show"].append((self.eid, p))
    def tap(self, c, bid):
        """hand on the chest: the first tap looks, the second one takes"""
        d = self.inside(c, bid)
        if c in self.open_now and d:
            self.hide(self.open_now[c]); its = list(d.items()); d.clear(); self.save(); self.open_now[c]["until"] = time.time() + 0.3
            for name, n in its: self.fly(name, n, (c[0], c[1] + 1, c[2]))
            self.log(f"   CHEST {c}: everything taken out: {its}"); return
        if c in self.open_now: self.open_now[c]["until"] = 0.0; self.log(f"   CHEST {c} closed (empty)"); return
        self.lid(c, bid, True)
        self.show(c, bid); self.log(f"   CHEST {c} open, inside: {d or 'nothing'}")
    def broken(self, c, bid):
        o = self.open_now.pop(c, None)
        if o: self.hide(o)
        its = list(self.data.pop(c, {}).items()) if bid != ENDER else []
        if its: self.save(); self.log(f"   CHEST {c} broken, dropped: {its}")
        for name, n in its: self.fly(name, n, c)
    def tick(self):
        now = time.time()
        for c, o in list(self.open_now.items()):
            if now >= o["until"]: self.hide(o); self.lid(c, o["bid"], False); del self.open_now[c]
            elif o["show"] and now - o["sent"] > 0.1: o["sent"] = now; self.send(*(self.move(e, *p) for e, p in o["show"]))      # keeps them in the air
