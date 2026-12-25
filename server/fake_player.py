"""A player without a phone, for testing multiplayer: speaks the game's network language (RakNet, encryption, game packets) and remembers what the server shows him.
  python fake_player.py EARTH1.....        (the text of the QR code, it is also in the log of the host's web server)  walks around on the host's plate as a guest until Ctrl+C
  python fake_player.py EARTH1..... break 10                    breaks the blocks the host looks at, ten of them. They are really gone from the plate
Needs the package cryptography. The automatic test is test_multiplayer.py."""
import base64, hashlib, json, math, os, socket, struct, sys, threading, time, zlib
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
MAGIC = bytes.fromhex("00ffff00fefefefefdfdfdfd12345678")
def uv(v):
    o = bytearray()
    while True:
        c = v & 0x7f; v >>= 7; o.append(c | 0x80 if v else c)
        if not v: return bytes(o)
def sv(v): return uv(((v << 1) ^ (v >> 63)) & (1 << 64) - 1)
def rd(b, i):
    v = sh = 0
    while True:
        c = b[i]; i += 1; v |= (c & 0x7f) << sh; sh += 7
        if c < 0x80: return v, i
def zz(v): return (v >> 1) ^ -(v & 1)
def b64u(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def un64(t): return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))

class Fake:
    def __init__(self, name, host, port, source="0.0.0.0", lose=0.0):
        self.name, self.to, self.lose = name, (host, port), lose
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.s.bind((source, 0)); self.s.settimeout(.02)
        self.dseq = self.ridx = self.oidx = 0; self.enc = self.dec = None; self.sc = self.rc = 0; self.splits, self.next, self.early, self.sent = {}, 0, {}, {}
        self.lock = threading.RLock(); self.raw = {}
        self.blocks, self.chunks, self.mobs, self.items, self.players, self.names, self.log = {}, {}, {}, {}, {}, {}, []; self.land = {}
        self.hp = self.inventory = None; self.spawned = self.gone = False; self.bad = 0; self.pos = [0.5, 36.0, 0.5]; self.yaw = 0.0; self.packets = {}; self.stop = False
        threading.Thread(target=self._listen, daemon=True).start()
    # ---- out
    def _raw(self, b):
        import random
        if random.random() >= self.lose: self.s.sendto(b, self.to)
    def _dgram(self, f):
        with self.lock: d = b"\x84" + struct.pack("<I", self.dseq)[:3] + f; self.sent[self.dseq] = (time.time(), f); self.dseq += 1
        self._raw(d)
    def _frame(self, p):
        with self.lock:
            parts = [p[i:i + 1300] for i in range(0, len(p), 1300)]; oi = self.oidx; self.oidx += 1; sid = oi & 0xffff
            for k, q in enumerate(parts):
                f = bytes([0x60 | (0x10 if len(parts) > 1 else 0)]) + struct.pack(">H", len(q) * 8) + struct.pack("<I", self.ridx)[:3] + struct.pack("<I", oi)[:3] + b"\0"
                self.ridx += 1; self._dgram(f + (struct.pack(">IHI", len(parts), sid, k) if len(parts) > 1 else b"") + q)
    def send(self, *packets):
        with self.lock:
            c = zlib.compress(b"".join(uv(len(p)) + p for p in packets))
            if self.enc: c = self.enc.update(c + hashlib.sha256(struct.pack("<Q", self.sc) + c + self.key).digest()[:8]); self.sc += 1
            self._frame(b"\xfe" + c)
    # ---- in
    def _listen(self):
        t = time.time()
        while not self.stop:
            now = time.time()
            with self.lock: old = [q for q, (w, _) in self.sent.items() if now - w > .4]
            for q in old:
                with self.lock: e = self.sent.pop(q, None)
                if e: self._dgram(e[1])
            if now - t > 2 and self.oidx: t = now; self._frame(b"\0" + struct.pack(">Q", int(now * 1000)))
            try: d, a = self.s.recvfrom(4096)
            except (socket.timeout, ConnectionResetError): continue
            except OSError: return
            if d[0] in (0x06, 0x08, 0x1c): self.raw[d[0]] = d
            elif d[0] == 0xc0:
                n, j = struct.unpack(">H", d[1:3])[0], 3
                for _ in range(n):
                    if d[j] == 1: self.sent.pop(int.from_bytes(d[j + 1:j + 4], "little"), None); j += 4
                    else:
                        for q in range(int.from_bytes(d[j + 1:j + 4], "little"), int.from_bytes(d[j + 4:j + 7], "little") + 1): self.sent.pop(q, None)
                        j += 7
            elif 0x80 <= d[0] <= 0x8f: self._raw(b"\xc0\0\1\1" + d[1:4]); self._frames(d)
    def _frames(self, d):
        i = 4
        while i < len(d):
            fl = d[i]; n = (struct.unpack(">H", d[i + 1:i + 3])[0] + 7) // 8; i += 3; rel = fl >> 5; oi = None
            if rel in (2, 3, 4): i += 3
            if rel in (1, 3, 4): oi = int.from_bytes(d[i:i + 3], "little"); i += 4
            if fl & 0x10: cnt, sid, k = struct.unpack(">IHI", d[i:i + 10]); i += 10
            p = d[i:i + n]; i += n
            if fl & 0x10:
                e = self.splits.setdefault(sid, {}); e[k] = p
                if len(e) < cnt: continue
                p = b"".join(e[q] for q in range(cnt)); del self.splits[sid]
            if oi is None: self._payload(p); continue
            if oi >= self.next: self.early[oi] = p
            while self.next in self.early: q = self.early.pop(self.next); self.next += 1; self._payload(q)
    def _payload(self, p):
        if p[0] == 0x10: self.raw[0x10] = p
        if p[0] != 0xfe: return
        b = p[1:]
        if self.dec:
            b = self.dec.update(b); b, c = b[:-8], b[-8:]
            if c != hashlib.sha256(struct.pack("<Q", self.rc) + b + self.key).digest()[:8]: self.bad += 1; return
            self.rc += 1
        b = zlib.decompress(b); i = 0
        while i < len(b): n, i = rd(b, i); self._game(b[i:i + n]); i += n
    def _game(self, p):
        k, i = rd(p, 0); self.packets[k] = self.packets.get(k, 0) + 1; f = lambda i, n: struct.unpack_from(f"<{n}f", p, i)
        if k == 0x03:
            n, i = rd(p, i); h, c, _ = p[i:i + n].decode().split("."); salt = base64.b64decode(json.loads(un64(c))["salt"]); pub = serialization.load_der_public_key(base64.b64decode(json.loads(un64(h))["x5u"]))
            self.key = hashlib.sha256(salt + self.priv.exchange(ec.ECDH(), pub)).digest(); m = lambda: Cipher(algorithms.AES(self.key), modes.CFB8(self.key[:16])); self.dec = m().decryptor(); self.enc = m().encryptor(); self.send(b"\x04")
        elif k == 0x02 and struct.unpack(">i", p[1:5])[0] == 3: self.spawned = True
        elif k == 0x06: self.send(b"\x08\x03\0\0")
        elif k == 0x07 and not self.packets.get("pack"): self.packets["pack"] = 1; self.send(b"\x08\x04\0\0")
        elif k == 0x0b: self.send(b"\x45" + sv(3))
        elif k == 0x3a: x, i = rd(p, i); z, i = rd(p, i); self.chunks[zz(x), zz(z)] = len(p); self._land(zz(x), zz(z), p, i); self.log.append(("chunk", zz(x), zz(z)))
        elif k == 0x15: x, i = rd(p, i); y, i = rd(p, i); z, i = rd(p, i); r, i = rd(p, i); self.blocks[zz(x), y, zz(z)] = r; self.land[zz(x), y, zz(z)] = 0 if r == 176 else self.land.get((zz(x), y, zz(z))) or 1; self.log.append(("block", zz(x), y, zz(z), r))
        elif k == 0x0d: _, i = rd(p, i); e, i = rd(p, i); n, i = rd(p, i); self.mobs[e] = [p[i:i + n].decode(), *f(i + n, 3)]
        elif k == 0x0f: _, i = rd(p, i); e, i = rd(p, i); iid, _ = rd(p, i); self.items[e] = zz(iid)
        elif k == 0x0e: e, i = rd(p, i); e = zz(e); [d.pop(e, None) for d in (self.mobs, self.items, self.players)]
        elif k == 0x12:
            e, i = rd(p, i)
            if e in self.mobs: self.mobs[e][1:] = f(i + 1, 3)
        elif k == 0x3f:
            n, i = rd(p, 2)
            for _ in range(n):
                u = p[i:i + 16]; i += 16
                if p[1]: self.names.pop(u, None); continue
                _, i = rd(p, i); l, i = rd(p, i); self.names[u] = p[i:i + l].decode(); i += l
                for _ in range(4): l, i = rd(p, i); i += l                       # two empty names, skin id, resource patch
                w, h = struct.unpack_from("<II", p, i); l, i = rd(p, i + 8); assert l == w * h * 4, "skin picture"; i += l + 4 + 8
                for _ in range(3): l, i = rd(p, i); i += l                       # cape, geometry, animation
                i += 3
                for _ in range(2): l, i = rd(p, i); i += l
            if i != len(p): self.log.append(("PLAYER LIST LEFT OVER", len(p) - i))
        elif k == 0x0c:
            u = p[1:17]; l, i = rd(p, 17); n = p[i:i + l].decode(); _, i = rd(p, i + l); e, i = rd(p, i); l, i = rd(p, i); i += l; q = f(i, 9); i += 36
            if u not in self.names: self.log.append(("ADD PLAYER BEFORE LIST", n))
            iid, i = rd(p, i); m, i = rd(p, i); v = [0] * 5
            for x in range(5): v[x], i = rd(p, i)
            who = struct.unpack_from("<q", p, i)[0]; li, i = rd(p, i + 8); l, i = rd(p, i); i += l
            if i != len(p) or iid or m or li or who != e: self.log.append(("ADD PLAYER NOT UNDERSTOOD", len(p) - i))
            self.players[e] = {"name": n, "pos": q[:3], "held": 0, "swings": 0}
        elif k == 0x13:
            e, i = rd(p, i)
            if e in self.players: self.players[e]["pos"] = f(i, 3); self.players[e]["look"] = f(i + 12, 2)
            else: self.log.append(("MOVE OF NOBODY", e))
        elif k == 0x1f: e, i = rd(p, i); iid, _ = rd(p, i); self.players.get(e, {})["held"] = zz(iid)
        elif k == 0x2c: _, i = rd(p, i); e, i = rd(p, i); self.players.get(e, {"swings": 0})["swings"] += 1
        elif k == 0x1d: _, i = rd(p, i); _, i = rd(p, i); self.hp = f(i, 4)[2]
        elif k == 0x80: n, i = rd(p, i); self.inventory = json.loads(p[i:i + n])
        elif k == 0x86: self.gone = True
        elif k == 0x90: self.log.append(("hurt",))
    def _land(self, cx, cz, p, i):
        """a whole chunk: length, how many slices of 16, then for each a zero, 4096 block numbers (x, z, y) and 2048 bytes of variants"""
        _, i = rd(p, i); n = p[i]; i += 1
        for s in range(n):
            for k, b in enumerate(p[i + 1:i + 4097]): self.land[(cx << 4) + (k >> 8), s * 16 + (k & 15), (cz << 4) + (k >> 4 & 15)] = b
            i += 6145
    def looks_at(self, e, far=200):
        """the block another player looks at (yaw 0 = +z, pitch down is positive)"""
        h = self.players.get(e)
        if not h or "look" not in h: return None
        pit, yaw = map(math.radians, h["look"]); d = (-math.sin(yaw) * math.cos(pit), -math.sin(pit), math.cos(yaw) * math.cos(pit)); x, y, z = h["pos"]
        for k in range(1, far * 20):
            c = (math.floor(x + d[0] * k * .05), math.floor(y + d[1] * k * .05), math.floor(z + d[2] * k * .05))
            if self.land.get(c, 0) not in (0, 8, 9, 10, 11): return c
        return None
    # ---- what a player does
    def wait(self, what, secs=8, why=""):
        t = time.time()
        while time.time() - t < secs:
            r = what()
            if r: return r
            time.sleep(.02)
        raise AssertionError(f"{self.name}: waited {secs} s for nothing: {why}")
    def join(self, secs=20):
        def ask(b, k): return self.wait(lambda: (self._raw(b), time.sleep(.1), self.raw.get(k))[2], 6, f"answer {k:#x}")
        ask(b"\x05" + MAGIC + b"\x09" + b"\0" * 1300, 0x06); ask(b"\x07" + MAGIC + b"\x04" + b"\0" * 4 + struct.pack(">HH", self.to[1], 1400) + b"\0" * 8, 0x08)
        self._frame(b"\x09" + b"\0" * 8 + struct.pack(">Q", 1) + b"\0"); self.wait(lambda: self.raw.get(0x10), 6, "connection"); self._frame(b"\x13" + b"\0" * 20)
        self.priv = ec.generate_private_key(ec.SECP384R1()); pub = base64.b64encode(self.priv.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        j = lambda h, c: ".".join((b64u(json.dumps(h).encode()), b64u(json.dumps(c).encode()), b64u(b"x" * 96)))
        chain = json.dumps({"chain": [j({"alg": "ES384", "x5u": pub}, {"identityPublicKey": pub, "extraData": {"displayName": self.name}})]}).encode()
        skin = j({"alg": "ES384", "x5u": pub}, {"SkinId": "fake." + self.name, "SkinData": base64.b64encode(bytes([200, 80, 40, 255]) * 4096).decode(), "SkinImageWidth": 64, "SkinImageHeight": 64, "SkinResourcePatch": base64.b64encode(b'{"geometry":{"default":"geometry.humanoid.custom"}}').decode()}).encode()
        t = struct.pack("<I", len(chain)) + chain + struct.pack("<I", len(skin)) + skin; self.send(b"\x01" + struct.pack(">I", 388) + uv(len(t)) + t)
        self.wait(lambda: self.spawned, secs, "the world"); return self
    def move(self, x, y, z, yaw=None, pitch=20.0):
        self.pos = [x, y, z]; self.yaw = self.yaw if yaw is None else yaw; self.send(b"\x13" + uv(1) + struct.pack("<6f", x, y, z, pitch, self.yaw, self.yaw) + b"\0\1\0")
    def equip(self, iid, slot, n=1, aux=0): self.send(b"\x1f" + uv(1) + sv(iid) + (sv(aux << 8 | n) + b"\0\0\0\0" if iid else b"") + bytes([slot, slot, 0]))
    def touch(self, action, x, y, z, face=1, held=0, rid=0, n=1, aux=0):
        self.send(b"\x1e\x02\0" + uv(action) + b"\0" + sv(x) + uv(y) + sv(z) + sv(face) + sv(0) + sv(held) + (sv(aux << 8 | n) + b"\0\0\0\0" if held else b"") + struct.pack("<6f", *self.pos, .5, 1, .5) + uv(rid))
    def swing(self): self.send(b"\x2c" + sv(1) + uv(1))
    def hit_mob(self, eid, item=276, capture=False): self.send(b"\x1e\x03\0" + uv(eid) + uv(0 if capture else 1) + sv(0) + sv(item) + (b"\x02\0\0\0\0" if item else b"") + struct.pack("<6f", *self.pos, 0, 0, 0))
    def leave(self): self.send(uv(0x92)); self.wait(lambda: self.gone, 5, "goodbye"); self._frame(b"\x15"); time.sleep(.1); self.close()
    def close(self): self.stop = True; time.sleep(.05); self.s.close()

def breaking(f, plate, many):
    """hold still over a block for a second and the guest comes and breaks it"""
    import game_state, itemdefs
    d = plate["gameplayMetadata"]["dimension"]; ok = lambda c: -(d["x"] // 2) <= c[0] < d["x"] - d["x"] // 2 and -(d["z"] // 2) <= c[2] < d["z"] - d["z"] // 2 and f.land.get(c) != 7
    def things():
        sv = game_state.load(); o = {k: int(v) for k, v in game_state.owned(sv).items()}; return o
    f.equip(278, 0); aim, since, side = None, 0, 1; print("look at a block and hold still", flush=True)
    while many and not f.gone:
        e = next(iter(f.players), None); c = f.looks_at(e); h = f.players[e]["pos"] if e in f.players else (0, 40, 0)
        if c != aim: aim, since = c, time.time()
        if not c or not ok(c) or time.time() - since < 1: f.move(*f.pos); time.sleep(.1); continue
        x, y, z = c; a = math.atan2(h[2] - z, h[0] - x) + side; at = (x + .5 + 2.5 * math.cos(a), y + 3, z + .5 + 2.5 * math.sin(a)); was, had, t = f.land[c], things(), time.time()
        f.move(*at, math.degrees(math.atan2(at[0] - x - .5, z + .5 - at[2])), 45)                    # next to it, so the host still sees it
        while f.land.get(c) == was and time.time() - t < 25 and not f.gone: f.swing(); f.touch(2, x, y, z, held=278, rid=1); f.move(*f.pos); time.sleep(.25)
        if f.land.get(c) == was: print(f"   {c} does not break", flush=True); aim = None; since = time.time(); continue
        took = time.time() - t; t = time.time()
        while things() == had and time.time() - t < 6: f.move(*f.pos); time.sleep(.2)
        now = things(); got = ", ".join(f"{now[k] - had.get(k, 0):+d} {k}" for k in now if now[k] != had.get(k, 0)) or "nothing"
        many -= 1; aim, side = None, -side; print(f"   broke {itemdefs.ID_NAME.get(was, was)} at {c} in {took:.1f} s, his own save got: {got}   ({many} to go)", flush=True)
        t = time.time()
        while time.time() - t < 1.5: f.move(*f.pos); time.sleep(.1)
    print("done breaking, walking around now. Ctrl+C sends him home", flush=True)

if __name__ == "__main__":
    import guests
    if len(sys.argv) < 2: print(__doc__); sys.exit()
    ips, code = guests.read_text(sys.argv[1]); r = {"ok": False, "why": "no address in this invite"}
    for ip in ips:
        try: r = guests.visit(ip, code, "Fake friend"); break
        except OSError as ex: r = {"ok": False, "why": f"{ip} does not answer: {ex!r}"}
    print("the door says:", "come in" if r["ok"] else r["why"])
    if not r["ok"]: sys.exit(1)
    f = Fake("Fake friend", ip, r["port"]).join(); print("in,", len(f.chunks), "chunks,", {e: p["name"] for e, p in f.players.items()}); t = 0
    try:
        if "break" in sys.argv: breaking(f, r["plate"], int(sys.argv[3]) if len(sys.argv) > 3 else 10)
        f.equip(276, 0)
        while not f.gone:
            t += .05; a = t * .6; h = next((p["pos"] for p in f.players.values()), (0, 40, 0)); f.move(6 * math.cos(a), h[1] + .3 * math.sin(t * 3), 6 * math.sin(a), math.degrees(a) + 180)
            if int(t * 20) % 60 == 0: f.swing()
            time.sleep(.05)
    except KeyboardInterrupt: f.leave()
