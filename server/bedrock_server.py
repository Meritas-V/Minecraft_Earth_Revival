"""Minimal Bedrock-style server for the Genoa buildplate session (built step by step).
Layer 1: RakNet (UDP 19132).  Layer 2: Bedrock packets in 0xFE zlib batches.
Run: python bedrock_server.py   (second window next to run_server.bat)
Everything the game sends is logged; every packet we send is logged."""
import socket, struct, time, binascii, sys, zlib, os, json, threading, math
MAGIC = bytes.fromhex("00ffff00fefefefefdfdfdfd12345678")
GUID = 0x1122334455667788
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("MCE_BEDROCK_PORT", "19132"))
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
BIND = "0.0.0.0" if os.environ.get("EARTH_PHONE") == "1" else os.environ.get("MCE_BIND", "0.0.0.0")      # in the app: open for friends, but only with a ticket (ONLY_HERE)
s.bind((BIND, PORT))
t0 = time.time()

# ---------- players (25 Dec: several at once) ----------
# Everything that exists once per player (connection, position, health, hand, ...) is a Mine: it looks like the dict it was before, but always means the
# player CUR points at. CUR is set before a packet is handled and before each player's part of a tick, so the code below does not have to know about others.
_START = {}
class Player:
    def __init__(self, n):
        import copy
        self.n, self.d = n, {k: copy.deepcopy(v) for k, v in _START.items()}
        self.guest, self.name, self.uuid, self.skin, self.save, self.state, self.seen, self.equip, self.counts, self.ip = None, "Player", None, None, None, None, time.time(), None, [], None
    @property
    def rid(self): return 1000 + self.n                             # what the others call this player (everybody is number 1 for himself)
    @property
    def on(self): return self.d["LIFE"]["on"]
class Mine:
    def __init__(self, name, start): self.name = name; _START[name] = start; CUR.d[name] = __import__("copy").deepcopy(start)
    @property
    def _d(self): return CUR.d[self.name]
    def __getitem__(self, k): return self._d[k]
    def __setitem__(self, k, v): self._d[k] = v
    def __delitem__(self, k): del self._d[k]
    def __contains__(self, k): return k in self._d
    def __iter__(self): return iter(self._d)
    def __len__(self): return len(self._d)
    def __getattr__(self, k): return getattr(self._d, k)              # get, update, pop, clear, setdefault, items ...
HOST = CUR = Player(0); PLAYERS = [HOST]                            # HOST = the owner of the plate, always there, also before he connects
def as_player(p, f, *a):
    """do something in the name of player p"""
    global CUR
    old = CUR; CUR = p; _own_files()
    try: return f(*a)
    finally: CUR = old; _own_files()
def _own_files():
    if CUR.save: sys.modules["game_state"].SAVE = __import__("pathlib").Path(CUR.save)          # its load() and store() are about the same player
LATER = []
def later(secs, f):
    """like threading.Timer, but in the main loop and for the same player: two threads writing to one connection would break its encryption"""
    LATER.append((time.time() + secs, CUR, f))
def run_later():
    now = time.time()
    for e in [e for e in LATER if e[0] <= now]:
        LATER.remove(e)
        if e[1] in PLAYERS: as_player(e[1], e[2])

st = Mine("st", {"dseq": 0, "ridx": 0, "oidx": 0, "sid": 0, "client": None, "mtu": 1400})
splits = Mine("splits", {})
os.makedirs("logs", exist_ok=True)

def _logfile():
    """everything this window shows also goes to logs\\bedrock_last.txt; the run before it is kept as bedrock_before.txt"""
    try:
        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs"); os.makedirs(d, exist_ok=True); p = os.path.join(d, "bedrock_last.txt")
        if os.path.exists(p): os.replace(p, os.path.join(d, "bedrock_before.txt"))
        f = open(p, "w", encoding="utf-8", buffering=1); f.write(time.strftime("started %Y-%m-%d %H:%M:%S\n")); return f
    except OSError: return None
LOGFILE = _logfile()
def log(*a):
    line = " ".join([f"[{time.time()-t0:7.2f}]", *map(str, a)]); print(line, flush=True)
    if LOGFILE:
        try: LOGFILE.write(line + "\n")
        except (OSError, ValueError): pass
def hx(b, n=64): return binascii.hexlify(b[:n]).decode() + ("..." if len(b) > n else "")
def addr_bytes(ip, port): return b"\x04" + bytes((~int(x)) & 0xFF for x in ip.split(".")) + struct.pack(">H", port)

# ---------- varints ----------
def rd_varint(b, i):
    v = 0; sh = 0
    while True:
        c = b[i]; i += 1; v |= (c & 0x7f) << sh; sh += 7
        if not c & 0x80: return v, i
def wr_varint(v):
    o = bytearray()
    while True:
        c = v & 0x7f; v >>= 7
        if v: o.append(c | 0x80)
        else: o.append(c); return bytes(o)
def wr_string(t): b = t.encode(); return wr_varint(len(b)) + b


# ---------- more wire helpers (Bedrock: VarInt = zigzag, "unsigned" = plain LEB128) ----------
def zz32(v): return ((v << 1) ^ (v >> 31)) & 0xffffffff
def zz64(v): return ((v << 1) ^ (v >> 63)) & 0xffffffffffffffff
def wr_varint_s(v): return wr_varint(zz32(v))          # signed VarInt
def wr_varint64_s(v): return wr_varint(zz64(v))        # signed VarInt64
def f32(v): return struct.pack("<f", v)
def i32(v): return struct.pack("<i", v)
def u64(v): return struct.pack("<Q", v)
def boolb(v): return b"\x01" if v else b"\x00"

# ---------- RakNet send ----------
sent_d = Mine("sent_d", {})      # datagram sequence number -> frame bytes, kept until the client ACKs it, so a NACK (lost UDP packet) can be answered
def send_dgram(frames_bytes):
    d = bytes([0x84]) + struct.pack("<I", st["dseq"])[:3] + frames_bytes
    sent_d[st["dseq"]] = frames_bytes
    if len(sent_d) > 4000: sent_d.pop(next(iter(sent_d)), None)
    st["dseq"] += 1
    s.sendto(d, st["client"])

def send_reliable(payload):
    """send payload as reliable (unordered) frame(s), splitting when needed"""
    maxp = 1400
    if len(payload) <= maxp:
        f = bytes([0x60]) + struct.pack(">H", len(payload) * 8) + struct.pack("<I", st["ridx"])[:3] + struct.pack("<I", st["oidx"])[:3] + b"\x00" + payload
        st["ridx"] += 1; st["oidx"] += 1; send_dgram(f); return
    parts = [payload[i:i+maxp] for i in range(0, len(payload), maxp)]
    sid = st["sid"] & 0xffff; st["sid"] += 1
    oi = st["oidx"]; st["oidx"] += 1
    for k, p in enumerate(parts):
        f = bytes([0x70]) + struct.pack(">H", len(p) * 8) + struct.pack("<I", st["ridx"])[:3] + struct.pack("<I", oi)[:3] + b"\x00" + struct.pack(">IHI", len(parts), sid, k) + p
        st["ridx"] += 1; send_dgram(f)

# ---------- Bedrock encryption (ServerToClientHandshake) ----------
import base64, hashlib, hmac
try:
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    PACKAGE = os.environ.get("BEDROCK_OWN_CRYPT", "0") != "1"
except ImportError: PACKAGE = False                               # the phone: phonecrypt.py does the same with what is there
if not PACKAGE: import phonecrypt
CIPHER = os.environ.get("BEDROCK_CIPHER", "cfb8").lower()      # ctr | cfb8
ENCRYPT = os.environ.get("BEDROCK_ENCRYPT", "1") != "0"
enc = Mine("enc", {"on": False, "sendctr": 0, "recvctr": 0})
def b64u(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def b64u_dec(t): return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))

def make_handshake_packet(login_pkt):
    """parse client's public key from its login chain, build 0x03 packet, set up ciphers"""
    i = 5
    _, i = rd_varint(login_pkt, i)
    cl = struct.unpack("<I", login_pkt[i:i+4])[0]
    chain = json.loads(login_pkt[i+4:i+4+cl])["chain"]
    hdr = json.loads(b64u_dec(chain[0].split(".")[0]))
    if PACKAGE: client_pub = serialization.load_der_public_key(base64.b64decode(hdr["x5u"]))
    priv = ec.generate_private_key(ec.SECP384R1()) if PACKAGE else phonecrypt.Key()
    pub_der = priv.public() if not PACKAGE else priv.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    salt = os.urandom(16)
    h = b64u(json.dumps({"alg": "ES384", "x5u": base64.b64encode(pub_der).decode()}, separators=(",", ":")).encode())
    p = b64u(json.dumps({"salt": base64.b64encode(salt).decode()}, separators=(",", ":")).encode())
    if PACKAGE:
        r, sv = decode_dss_signature(priv.sign((h + "." + p).encode(), ec.ECDSA(hashes.SHA384())))
        sig = r.to_bytes(48, "big") + sv.to_bytes(48, "big"); shared = priv.exchange(ec.ECDH(), client_pub)
    else: sig = priv.sign((h + "." + p).encode()); shared = priv.shared(base64.b64decode(hdr["x5u"]))
    jwt = h + "." + p + "." + b64u(sig)
    key = hashlib.sha256(salt + shared).digest()
    iv = key[:12] + b"\x00\x00\x00\x02" if CIPHER == "ctr" else key[:16]
    mode = (lambda: modes.CTR(iv)) if CIPHER == "ctr" else (lambda: modes.CFB8(iv))      # only used with the package
    enc["key"] = key
    enc["enc"] = Cipher(algorithms.AES(key), mode()).encryptor() if PACKAGE else phonecrypt.Aes(key, iv, True, CIPHER == "ctr")
    enc["dec"] = Cipher(algorithms.AES(key), mode()).decryptor() if PACKAGE else phonecrypt.Aes(key, iv, False, CIPHER == "ctr")
    log(f"   encryption prepared (cipher={CIPHER}); client key {hdr['x5u'][:24]}...")
    return b"\x03" + wr_string(jwt)

def checksum(counter, payload):
    return hashlib.sha256(struct.pack("<Q", counter) + payload + enc["key"]).digest()[:8]

# ---------- Bedrock layer ----------
PKT_NAMES = {0x01: "Login", 0x02: "PlayStatus", 0x03: "ServerToClientHandshake", 0x04: "ClientToServerHandshake",
             0x86: "GenoaDisconnect", 0x92: "GenoaDisconnectRequest", 0x93: "GenoaDisconnectStart", 0x0f: "AddItemActor", 0x1b: "ActorEvent",
            0x05: "Disconnect", 0x06: "ResourcePacksInfo", 0x07: "ResourcePackStack", 0x08: "ResourcePackClientResponse",
             0x09: "Text", 0x0a: "SetTime", 0x0b: "StartGame"}
try:
    _pj = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "Recompiled", "data", "packets.json")))
    for _k, _v in _pj.items(): PKT_NAMES.setdefault(int(_k), _v["name"].replace("Packet", ""))
except Exception as _e:
    pass
# Packets about the world go to everybody in it, the rest only to CUR. 1b, 1f, 27, 91 name somebody: number 1 = CUR himself, that is private.
SHARED = {0x0d, 0x0e, 0x0f, 0x12, 0x15, 0x19, 0x1a, 0x1b, 0x1f, 0x27, 0x28, 0x3a, 0x7b, 0x91}
def is_shared(p):
    return p[0] in SHARED and not (p[0] in (0x1b, 0x1f, 0x27, 0x91) and rd_varint(p, 2 if p[0] >= 0x80 else 1)[0] == 1)
def others(): return [p for p in PLAYERS if p is not CUR and p.on]
def send_game(*packets):
    out = [q for q in packets if is_shared(q)] if len(PLAYERS) > 1 else []
    if out:
        for p in others(): as_player(p, send_me, *out)
    send_me(*packets)
def send_others(*packets):
    for p in others(): as_player(p, send_me, *packets)
def send_me(*packets):
    if not st["client"]: return
    body = b"".join(wr_varint(len(p)) + p for p in packets)
    for p in (q for q in packets if q[0] != 0x12): log(f"  >> {who()}send packet 0x{p[0]:02x} {PKT_NAMES.get(p[0],'?')} len={len(p)} {hx(p, 40)}")
    comp = zlib.compress(body)
    if enc["on"]:
        comp = enc["enc"].update(comp + checksum(enc["sendctr"], comp)); enc["sendctr"] += 1
    send_reliable(b"\xfe" + comp)

def who(): return f"[{CUR.name}] " if len(PLAYERS) > 1 else ""
def pk_play_status(status): return b"\x02" + struct.pack(">i", status)

import game_state
HOST.save, HOST.state = (os.path.join(os.path.dirname(os.path.abspath(__file__)), n) for n in ("player_save.json", "player_state.json"))
# ---------- hotbar for the client (10 Dec): GenoaInventoryData (128) is a two-way packet; the client sends it when the inventory closes,
# and its reader (026eefa4) is what a real game server would use to hand the player's hotbar over. Same JSON shape the client sends. ----------
SEND_INV = os.environ.get("BEDROCK_SEND_INV", "1") != "0"
CAT_LOC = {c: ("inventory.category." + c.lower(), n) for c, n in (("Mobs", 1), ("Construction", 2), ("Nature", 3), ("Equipment", 4), ("Items", 5))}   # order of the client's own list (ghidra 0x10973f8..): All 0, Mobs, ..., Invalid 6
def pk_genoa_inventory():
    here = os.path.dirname(os.path.abspath(__file__))
    sv = json.load(open(CUR.save, encoding="utf-8"))
    import game_state
    sv["hotbar"] = game_state.fit_hotbar(sv)       # 13 Dec: never show more in the hotbar than is owned
    cat = json.load(open(os.path.join(here, "responses", "genoasvc", "GET_api_v1.1_inventory_catalogv3.json"), encoding="utf-8"))["result"]["items"]
    cat = {i["id"]: i for i in cat}
    empty = {"category": {"loc": "", "value": 6}, "count": 0, "guid": "00000000-0000-0000-0000-000000000000", "owned": False, "rarity": {"loc": "", "value": 6}}
    hb = []
    for h in sv.get("hotbar", []):
        c = cat.get(h["id"]) if h else None
        if not c: hb.append(dict(empty)); continue
        loc, val = CAT_LOC.get(c.get("category"), ("inventory.category." + str(c.get("category")).lower(), 5))
        hb.append({"category": {"loc": loc, "value": val}, "count": h["count"], "guid": h["id"], "owned": True, "rarity": {"loc": "inventory.rarity.common", "value": 0}})
    inv = None
    if os.environ.get("BEDROCK_SEND_INV_LIST", "1") != "0":     # guess: "inventory" takes the same entry shape as the hotbar (the client sends null there)
        import game_state
        inv = []
        hbsum = {}
        for h in sv.get("hotbar", []):
            if h: hbsum[h["id"]] = hbsum.get(h["id"], 0) + h["count"]
        for s in game_state.survival(game_state.load())["result"]["stackableItems"]:
            c = cat.get(s["id"])
            s = dict(s); s["owned"] = s.get("owned", 0) - hbsum.get(s["id"], 0)     # 11 Dec: player_save "owned" = TOTAL (hotbar included); the backpack list shows what is NOT in the hotbar
            if not c or s["owned"] <= 0: continue
            loc, val = CAT_LOC.get(c.get("category"), ("inventory.category." + str(c.get("category")).lower(), 5))
            inv.append({"category": {"loc": loc, "value": val}, "count": s["owned"], "guid": s["id"], "owned": True, "rarity": {"loc": "inventory.rarity.common", "value": 0}})
    js = json.dumps({"hotbar": hb, "inventory": inv}).encode()
    return wr_varint(0x80) + wr_varint(len(js)) + js
def pk_resource_packs_info(): return b"\x06" + b"\x00" + b"\x00" + struct.pack("<HH", 0, 0)
def pk_resource_pack_stack():
    # layout read by the client (ResourcePackStackPacket::read @033495f4): bool mustAccept, varint behaviorCount, varint resourceCount, bool
    return b"\x07" + b"\x00" + wr_varint(0) + wr_varint(0) + b"\x00"

EARLY_STACK = os.environ.get("BEDROCK_EARLY_STACK", "1") != "0"   # send the stack right after PacksInfo without waiting for 0x08


def _meta_mode():
    try: return json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "meta.json"), encoding="utf-8")).get("mode", "Buildplate")
    except Exception: return "Buildplate"
PLAYER_GAMEMODE = int(os.environ.get("BEDROCK_GAMEMODE", "1" if _meta_mode() == "Buildplate" else "0"))
DIMS = {"overworld": 0, "nether": 1, "end": 2}
START_DIM = os.environ.get("BEDROCK_DIM", "overworld").lower()          # terrain of the buildplate: overworld | nether | end
CHANGE_DIM = os.environ.get("BEDROCK_CHANGEDIM", "").lower()            # "" = off; nether | end = send ChangeDimension (0x3d) after join
CHANGE_DELAY = float(os.environ.get("BEDROCK_CHANGEDIM_DELAY", "10"))
SG_DIM = int(os.environ.get("BEDROCK_SG_DIM", str(DIMS.get(START_DIM, 0))))   # dimension number put in StartGame
def pk_start_game():
    """StartGamePacket (id 11) laid out exactly as this client's StartGamePacket::read (0334ab40) + level settings reader (0334b798).
    Types are certain (from the decompile); the meaning of a few bools is a best guess, see SERVER_NOTES section 11."""
    b = b"\x0b"
    b += wr_varint64_s(1)            # entity unique id
    b += wr_varint(1)                # entity runtime id (unsigned varint64)
    b += wr_varint_s(PLAYER_GAMEMODE)  # player game mode (1 = creative, 0 = survival; follows meta.json "mode" unless BEDROCK_GAMEMODE is set)
    b += f32(0.5) + f32(5.0) + f32(0.5)      # position
    b += f32(0.0) + f32(0.0)                 # rotation (pitch, yaw)
    # ---- level settings (0334b798) ----
    b += wr_varint_s(0)              # seed
    b += wr_varint_s(SG_DIM)         # dimension (client may discard it)
    b += wr_varint_s(2)              # generator (2 = flat)
    b += wr_varint_s(1)              # world game mode
    b += wr_varint_s(1)              # difficulty
    b += wr_varint_s(0) + wr_varint(4) + wr_varint_s(0)   # spawn x, y(unsigned), z
    b += boolb(1)                    # achievements disabled
    b += wr_varint_s(int(os.environ.get("BEDROCK_TIME", "6000")))   # day cycle stop time (world time; 0 = sunrise/dim, 6000 = noon)
    b += boolb(0)                    # (edu mode?)
    b += boolb(0)                    # (second bool, unknown; client stores it through a setter)
    b += f32(0.0) + f32(0.0)         # rain level, lightning level
    b += boolb(0) + boolb(1) + boolb(0)      # confirmed platform locked content, multiplayer game, LAN broadcast
    b += wr_varint_s(0) + wr_varint_s(0)     # xbl broadcast mode, platform broadcast mode
    b += boolb(1) + boolb(0)         # commands enabled, texture packs required
    b += wr_varint(0)                # game rules: count 0
    b += boolb(0) + boolb(0)         # bonus chest, start with map
    b += wr_varint_s(1)              # default player permission
    b += i32(4)                      # server chunk tick range
    b += boolb(0) * 6                # locked behavior pack, locked resource pack, from locked template, msa only, from template, template option locked
    # ---- rest of the packet ----
    b += wr_string("genoa-local")    # level id (client needs it non-empty)
    b += wr_string("Buildplate")     # level name
    b += wr_string("")               # premium world template id (ContentIdentity)
    b += boolb(0)                    # is trial
    b += u64(0)                      # current tick
    b += wr_varint_s(0)              # enchantment seed
    b += wr_string("00000000-0000-0000-0000-000000000000")   # multiplayer correlation id
    return b

SEND_STARTGAME = os.environ.get("BEDROCK_STARTGAME", "1") != "0"


# ---------- world loading (layouts from the client's read functions) ----------
def wr_bytes(b): return wr_varint(len(b)) + b
def pk_chunk_radius_updated(r): return b"\x46" + wr_varint_s(r)                       # ChunkRadiusUpdated: varint radius
def pk_chunk_publisher(x, y, z, r_blocks):                                          # NetworkChunkPublisherUpdate: varint x,y,z + uvarint radius
    return b"\x79" + wr_varint_s(x) + wr_varint_s(y) + wr_varint_s(z) + wr_varint(r_blocks)
def empty_chunk_payload():
    # client deserializer (lambda_06453e50): byte subChunkCount, subchunks, 512 B heightmap, 256 B biomes, byte borderBlocks (+that many bytes), block-entity NBT (none)
    return b"\x00" + b"\x00" * 512 + b"\x00" * 256 + b"\x00"
# Flat floor chunk. Layout read by the client (lambda_06453e50): byte subChunkCount; per subchunk: byte version, then for the legacy
# versions (0, 2..7) 4096 block ids + 2048 nibbles of data; then 512 B heightmap (256 x uint16), 256 B biomes, byte borderCount, (block entities).
# Legacy block index = (x << 8) | (z << 4) | y  (y fastest). Layers: y0 bedrock(7), y1-2 dirt(3), y3 grass(2) -> walkable surface at y=4.
FLOOR = os.environ.get("BEDROCK_FLOOR", "1") != "0"
FLOOR_LAYERS = [7, 3, 3, 2]
KIND = "terrain" if (FLOOR and os.environ.get("BEDROCK_TERRAIN", "1") != "0") else ("floor" if FLOOR else "empty")
# TEST column ("ruler"): stone everywhere from y=0 up to COLUMN_H-1; every 10th block (y=9,19,29,...) is a marker block, a different one per
# 10-block step, so whatever the client draws tells us which heights it loads. Markers (legacy ids): y9 gold(41), y19 iron(42), y29 diamond(57),
# y39 lapis(22), y49 emerald(133), y59 redstone blk(152), y69 coal blk(173), y79 brick(45), y89 obsidian(49), y99 ice(79), y109 clay(82), y119 netherrack(87)
# Client reader (FUN_03b1bef4): after a subchunk's blocks, if > 0x7fff bytes are still unread in the stream it swallows an extra 0x8000-byte blob.
# To avoid that without knowing the blob format, keep (later subchunks + tail) <= 0x7fff  ->  at most 6 subchunks (96 blocks) per chunk.
COLUMN_H = min(96, int(os.environ.get("BEDROCK_HEIGHT", "96")))
MARKERS = [41, 42, 57, 22, 133, 152, 173, 45, 49, 79, 82, 87]
GROUND_Y = int(os.environ.get("BEDROCK_GROUND", "32"))      # camera eye in the AR log starts at y~34 => ground ~32
def block_at(x, z, y):
    if y < GROUND_Y:
        if y == GROUND_Y - 1: return 2          # grass top
        if y >= GROUND_Y - 3: return 3          # dirt
        if y % 10 == 9: return MARKERS[(y // 10) % len(MARKERS)]
        return 1
    if x in (7, 8) and z in (7, 8):              # 2x2 tower in the middle of every chunk, ruler markers every 10th block
        if y % 10 == 9: return MARKERS[(y // 10) % len(MARKERS)]
        return 1
    return 0
def floor_chunk_payload():
    nsub = (COLUMN_H + 15) // 16
    out = bytearray([nsub])
    for sy in range(nsub):
        ids = bytearray(4096)
        for x in range(16):
            for z in range(16):
                for yl in range(16):
                    y = sy * 16 + yl
                    ids[(x << 8) | (z << 4) | yl] = block_at(x, z, y) if y < COLUMN_H else 0
        out += b"\x00" + bytes(ids) + b"\x00" * 2048
    out += struct.pack("<H", COLUMN_H) * 256 + b"\x01" * 256 + b"\x00"
    return bytes(out)
def pk_full_chunk(cx, cz, payload):                                                 # FullChunkData (id 58): varint x, varint z, bytes
    return b"\x3a" + wr_varint_s(cx) + wr_varint_s(cz) + wr_bytes(payload)
SERVER_RADIUS = int(os.environ.get("BEDROCK_RADIUS", "3"))
SEND_WORLD = os.environ.get("BEDROCK_WORLD", "1") != "0"
SEND_SPAWN = os.environ.get("BEDROCK_SPAWN", "1") != "0"      # PlayStatus 3 (player spawn)
SEND_CHUNKS = os.environ.get("BEDROCK_CHUNKS", "1") != "0"    # the FullChunkData packets
SPAWN_DELAY = float(os.environ.get("BEDROCK_SPAWN_DELAY", "0"))  # seconds to wait before PlayStatus 3 (0 = right after the chunks)

import terrain
TERRAIN = os.environ.get("BEDROCK_TERRAIN", "1") != "0"       # natural terrain (terrain.py); 0 = old flat/ruler test column
PLATE_SIZE = int(os.environ.get("BEDROCK_PLATE", "16"))                 # 0 = no plate cut, endless terrain
_pm = os.environ.get("BEDROCK_PLATE_MIN", "-8,-8").split(",")           # min corner (x,z) of the plate; -8,-8 = centred on the origin, 0,0 = exactly chunk (0,0)
PLATE_Y = int(os.environ.get("BEDROCK_PLATE_Y", "33"))                # world y of the plate's bottom layer = where we think the AR table plane is
RULER = os.environ.get("BEDROCK_RULER", "1") != "0"                     # marker stripes on the plate sides every 4 layers
HM_FULL = os.environ.get("BEDROCK_HEIGHTMAP", "full") == "full"       # heightmap 96 everywhere (the config that rendered bright)
terrain.DIM = START_DIM
WORLD = terrain.World(int(os.environ.get("BEDROCK_SEED", "1337")), (int(_pm[0]), int(_pm[1]), PLATE_SIZE) if PLATE_SIZE else None, PLATE_Y, RULER, HM_FULL, int(os.environ.get("BEDROCK_FLAT", "0")), os.environ.get("BEDROCK_CHUNKTEST", "0") == "1")

# ---------- LAYER TEST (BEDROCK_LAYERTEST=1) ----------
# World = ONE layer of bedrock (the plate floor) + one diamond block in the middle of it. No terrain at all.
# Every TAP swaps the diamond cell for the next candidate, a HOLD goes one back. The tap that follows also tells us what the previous candidate was:
#   the client puts the runtime id of the block it hit into the transaction -> HIT (visible block, rid logged) or PASS (ray fell through to the bedrock = air-like).
#   BEDROCK_LAYERMODE=legacy : candidate = legacy block id 0..255 (meta BEDROCK_LAYERMETA) written into the chunk + chunk resend
#   BEDROCK_LAYERMODE=rid    : candidate = client runtime id 0..8191 sent as a tiny UpdateBlock
#   BEDROCK_LAYERSTART=n first candidate (use it to resume after a crash), BEDROCK_LAYERSTEP=k jump k candidates per tap.
LAYERTEST = os.environ.get("BEDROCK_LAYERTEST", "0") == "1"
LT_MODE = os.environ.get("BEDROCK_LAYERMODE", "legacy").lower()
LT_START = int(os.environ.get("BEDROCK_LAYERSTART", "0"))
LT_STEP = max(1, int(os.environ.get("BEDROCK_LAYERSTEP", "1")))
LT_META = int(os.environ.get("BEDROCK_LAYERMETA", "0")) & 15
LT_FILE = "logs/layertest_results.json"
LT_CELL = (0, 0)

class LayerWorld(terrain.World):
    def _gen(self, cx, cz):
        H = terrain.H
        blocks = bytearray(16 * 16 * H); data = bytearray(16 * 16 * H)
        px, pz, ps = self.plate
        for x in range(16):
            for z in range(16):
                if px <= cx * 16 + x < px + ps and pz <= cz * 16 + z < pz + ps:
                    blocks[(x * 16 + z) * H + self.y0] = terrain.BEDROCK
        qx, qz = LT_CELL
        if (qx >> 4, qz >> 4) == (cx, cz):
            blocks[((qx & 15) * 16 + (qz & 15)) * H + self.y0 + 1] = 57          # diamond block, so you can find the test cell
        return blocks, data

lt = {"i": -LT_STEP, "shown": "start: diamond block (legacy 57)", "rec": ("legacy", "57:0"), "res": {"legacy": {}, "rid": {}}}
if LAYERTEST:
    _ps = PLATE_SIZE or 16
    LT_CELL = (int(_pm[0]) + _ps // 2, int(_pm[1]) + _ps // 2)
    WORLD = LayerWorld(int(os.environ.get("BEDROCK_SEED", "1337")), (int(_pm[0]), int(_pm[1]), _ps), PLATE_Y, False, HM_FULL, 0, False)
    try: lt["res"] = json.load(open(LT_FILE)).get("res", lt["res"])
    except Exception: pass
    print(f"LAYERTEST on: mode={LT_MODE} start={LT_START} step={LT_STEP} meta={LT_META}; test cell {LT_CELL}, bedrock layer y={PLATE_Y}, diamond at y={PLATE_Y + 1}", flush=True)

def lt_save(extra=None):
    try: json.dump({"res": lt["res"], "last_shown": lt["shown"], "mode": LT_MODE, "i": lt["i"]}, open(LT_FILE, "w"), indent=1)
    except Exception as e: log(f"   LAYERTEST cannot save results: {e!r}")

LT_SKIP = {int(t) for t in os.environ.get("BEDROCK_LAYERSKIP", "58").replace(" ", "").split(",") if t}   # ids that crash the client when they arrive in a chunk (58 crafting table, seen 9 Dec)
LT_PATCH = max(1, int(os.environ.get("BEDROCK_LAYERPATCH", "3")))      # candidates are shown as a PATCH x PATCH square so a tap NEAR the middle already gives a verdict
lt["r"] = 0                                                              # radius of what is shown right now (start diamond = single block)

def lt_cells(r): return [(LT_CELL[0] + dx, LT_CELL[1] + dz) for dx in range(-r, r + 1) for dz in range(-r, r + 1)]

LT_SETTLE = float(os.environ.get("BEDROCK_LAYERSETTLE", "0.7"))     # a tap sooner than this after a switch still saw the PREVIOUS block -> ignored (it skewed verdicts: two taps in one burst)
lt["t"] = 0.0
def layertest_act(kind, ev):
    if time.time() - lt["t"] < LT_SETTLE:
        log(f"   LAYERTEST tap ignored: only {time.time() - lt['t']:.2f}s after the last switch (client may not have drawn it yet)"); return
    ty = WORLD.y0 + 1
    x, y, z, rid = ev["x"], ev["y"], ev["z"], ev.get("rid")
    # 1) verdict on what is shown right now
    v = None
    if (x, z) in lt_cells(lt["r"]):
        if y == ty: v = "HIT"
        elif y == WORLD.y0: v = "PASS"
    if v == "HIT": log(f"   LAYERTEST [{lt['shown']}] -> HIT, client runtimeId {rid}")
    elif v == "PASS": log(f"   LAYERTEST [{lt['shown']}] -> PASSED THROUGH (tap reached the bedrock below, rid there {rid}) = invisible / air-like candidate")
    else: log(f"   LAYERTEST [{lt['shown']}] -> no verdict (tap hit ({x},{y},{z}), outside the test patch)")
    if v:
        k, key = lt["rec"]; lt["res"][k][key] = {"verdict": v, "rid": rid if v == "HIT" else None}
        if v == "HIT" and k == "legacy" and key.endswith(":0") and rid is not None:      # feed the legacy -> runtime id table the FAST UpdateBlock path uses
            lst = rid_map.setdefault(key, [])
            if rid not in lst:
                lst.append(rid)
                try: json.dump(rid_map, open(RID_FILE, "w"))
                except Exception: pass
    # 2) next / previous candidate
    lt["i"] = max(0, lt["i"] - LT_STEP) if kind == "hold" else lt["i"] + LT_STEP
    c = LT_START + lt["i"]; top = 8191 if LT_MODE == "rid" else 255
    while c in LT_SKIP and 0 <= c <= top:                               # known crashers: jump over them
        lt["i"] += -LT_STEP if kind == "hold" else LT_STEP; c = LT_START + lt["i"]
        if lt["i"] < 0: lt["i"] = 0; c = LT_START; break
    if c > top:
        lt["i"] -= LT_STEP; log(f"   LAYERTEST end of the list ({top}). Hold = go back."); lt_save(); return
    r = LT_PATCH // 2; lt["t"] = time.time()
    if LT_MODE == "rid":
        lt["shown"] = f"rid {c}"; lt["rec"] = ("rid", str(c)); lt["r"] = r; lt_save()
        log(f"   LAYERTEST >> showing runtime id {c} as a {2*r+1}x{2*r+1} patch at y={ty}   (tap = next, hold = previous)")
        for (cx, cz) in lt_cells(r): send_game(pk_update_block(cx, ty, cz, c))
    else:
        lt["shown"] = f"legacy {c}:{LT_META}"; lt["rec"] = ("legacy", f"{c}:{LT_META}"); lt["r"] = r; lt_save()
        log(f"   LAYERTEST >> showing legacy block {c}:{LT_META} as a {2*r+1}x{2*r+1} patch at y={ty}   (tap = next, hold = previous)")
        chunks = set()
        for (cx, cz) in lt_cells(r): WORLD.set_block(cx, ty, cz, c, LT_META); chunks.add((cx, cz))
        for (cx, cz) in {(a >> 4, b >> 4) for a, b in chunks}: send_game(pk_full_chunk(cx, cz, WORLD.payload(cx, cz)))

# ---------- SHEET SCAN (BEDROCK_LAYERMODE=sheet): runtime ids in bulk ----------
# The whole 16x16 plate top shows 256 CONSECUTIVE runtime ids at once: cell k (x = plate_x + k%16, z = plate_z + k//16) = rid a+k.
# You only look for BLANK cells (bedrock showing through) and tap them -> the tap position tells us the rid ("BLANK").
# Tapping a drawn block checks the client's own rid against ours ("OK"). HOLD (long press) = next batch.
# A batch that crashes the game is found automatically: next start re-shows the unfinished batch in quarters, down to single ids.
SHEET_SCALE = max(1, int(os.environ.get("BEDROCK_SHEETSCALE", "2")))        # each candidate fills SCALE x SCALE cells so an empty one is easy to hit
SHEET_N = max(1, min(256, int(os.environ.get("BEDROCK_SHEETSIZE", "256")), (16 // SHEET_SCALE) ** 2))
SHEET_END = int(os.environ.get("BEDROCK_SHEETEND", "4096"))
SHEET_FILE = "logs/layertest_sheet.json"
sh = {"cur": None, "next": 0, "queue": [], "inflight": None, "suspect": [], "blank": {}, "ok": {}, "bad": {}}
if LAYERTEST and LT_MODE == "sheet":
    if os.environ.get("BEDROCK_SHEETRESET", "0") != "1":
        try: sh.update(json.load(open(SHEET_FILE)))
        except Exception: pass
    sh["cur"] = None
    if os.environ.get("BEDROCK_SHEETFROM", ""):
        sh["next"] = int(os.environ["BEDROCK_SHEETFROM"]); sh["queue"] = []; sh["inflight"] = None
        print(f"SHEET: jumping to rid {sh['next']} (BEDROCK_SHEETFROM)", flush=True)
    if sh.get("inflight"):
        a, b = sh["inflight"]; sh["inflight"] = None
        if a == b: sh["suspect"].append(a); print(f"SHEET: rid {a} was on screen when the last run ended -> suspect (crash or just quit)", flush=True)
        else:
            q = max(1, (b - a + 1 + 3) // 4); parts = [[x, min(x + q, b + 1) - 1] for x in range(a, b + 1, q)]
            sh["queue"] = parts + sh["queue"]; print(f"SHEET: batch {a}..{b} was unfinished -> re-showing it in {len(parts)} smaller pieces first", flush=True)
    print(f"SHEET scan: next fresh batch starts at rid {sh['next']}, ends {SHEET_END}; queued pieces {len(sh['queue'])}; blanks known {len(sh['blank'])}", flush=True)

def sheet_save():
    try: json.dump(sh | {"cur": None}, open(SHEET_FILE, "w"), indent=0)
    except Exception as e: log(f"   SHEET cannot save: {e!r}")

def sheet_show():
    if sh["queue"]: a, b = sh["queue"].pop(0)
    else:
        a = sh["next"]
        if a >= SHEET_END: log(f"   SHEET end reached ({SHEET_END}). Blank rids: {sorted(map(int, sh['blank']))}"); return
        b = min(a + SHEET_N, SHEET_END) - 1; sh["next"] = b + 1
    sh["cur"] = (a, b); sh["inflight"] = [a, b]; sheet_save()
    px, pz, ps = WORLD.plate; ty = WORLD.y0 + 1
    WORLD.set_block(LT_CELL[0], ty, LT_CELL[1], 0)                      # remove the start diamond
    log(f"   SHEET >> batch rids {a}..{b} ({b - a + 1} candidates, each {SHEET_SCALE}x{SHEET_SCALE}) on the plate. Tap EMPTY cells (nothing drawn), hold = next batch.")
    for (qx, qz) in sorted({(x >> 4, z >> 4) for x in (px, px + ps - 1) for z in (pz, pz + ps - 1)}):
        send_game(pk_full_chunk(qx, qz, WORLD.payload(qx, qz)))         # wipes the previous batch (chunk data replaces UpdateBlock edits)
    per = ps // SHEET_SCALE
    pk = [pk_update_block(px + (k % per) * SHEET_SCALE + dx, ty, pz + (k // per) * SHEET_SCALE + dz, a + k)
          for k in range(b - a + 1) for dx in range(SHEET_SCALE) for dz in range(SHEET_SCALE)]
    for i in range(0, len(pk), 32): send_game(*pk[i:i + 32])

def sheet_act(kind, ev):
    if time.time() - lt["t"] < LT_SETTLE:
        log("   SHEET tap ignored (too soon after the batch was sent)"); return
    if sh["cur"] is None or kind == "hold":
        lt["t"] = time.time(); sheet_show(); return
    a, b = sh["cur"]; px, pz, ps = WORLD.plate; ty = WORLD.y0 + 1
    x, y, z, rid = ev["x"], ev["y"], ev["z"], ev.get("rid")
    kx, kz = x - px, z - pz
    if not (0 <= kx < ps and 0 <= kz < ps): log(f"   SHEET tap outside the plate ({x},{y},{z})"); return
    k = (kx // SHEET_SCALE) + (ps // SHEET_SCALE) * (kz // SHEET_SCALE)
    if k > b - a: log(f"   SHEET cell {k} is beyond this batch (empty), ignored"); return
    cand = a + k
    if y == ty:
        if rid == cand: sh["ok"][str(cand)] = 1; log(f"   SHEET OK    rid {cand} is a drawn, hittable block")
        else: sh["bad"][str(cand)] = rid; log(f"   SHEET MISMATCH cell of rid {cand}: client reports {rid} (stale/odd) -> noted")
    elif y == WORLD.y0:
        sh["blank"][str(cand)] = 1; log(f"   SHEET BLANK rid {cand}  (tap went through to the bedrock)   blanks so far: {len(sh['blank'])}")
    else: log(f"   SHEET tap at ({x},{y},{z}) not on the sheet layer")
    sheet_save()


# ---------- Genoa packets we never sent before (13 Dec experiment; semantics guessed from the wire layouts, see notes\PACKET_AUDIT.txt) ----------
GPK_ALL = os.environ.get("BEDROCK_GPK", "0") == "1"             # 0 = none of the Genoa packets below (sound A/B test)
GPK_SETTINGS = os.environ.get("BEDROCK_GPK_SETTINGS", "1" if GPK_ALL else "0")      # 0x94 GameplaySettings at join: "0" = off, "1" = bool true, "2" = bool true + uint64 0
GPK_HIT = GPK_ALL and os.environ.get("BEDROCK_GPK_HIT", "1") != "0"          # 0x95 BlockHitNoDamage on every break hit (varint x, uvarint y, varint z)
GPK_DESTROY = GPK_ALL and os.environ.get("BEDROCK_GPK_DESTROY", "1") != "0"  # 0x8d BlockDestroy when a block breaks (uvarint64 0, u64 packed pos, u64 block id)
GPK_UPDATE = os.environ.get("BEDROCK_GPK_UPDATE", "0") == "1"    # 0x8a GenoaUpdateBlock next to every UpdateBlock (opt-in, layout uncertain)
def pk_gpk_settings():
    return wr_varint(0x94) + (b"\x01" if GPK_SETTINGS == "1" else b"\x01" + struct.pack("<Q", 0))
def pk_gpk_hit(x, y, z): return wr_varint(0x95) + wr_varint_s(x) + wr_varint(y) + wr_varint_s(z)
def pk_gpk_destroy(x, y, z, bid):
    return wr_varint(0x8d) + wr_varint(0) + struct.pack("<QQ", ((x & 0xffffffff) << 32) | (z & 0xffffffff), (y << 32) | bid)
def gpk_send(p, what):
    try:
        comp = p
        body = wr_varint(len(comp)) + comp
        log(f"  >> send GENOA {what} len={len(p)} {hx(p, 24)}")
        c = zlib.compress(body)
        if enc["on"]:
            c = enc["enc"].update(c + checksum(enc["sendctr"], c)); enc["sendctr"] += 1
        send_reliable(b"\xfe" + c)
    except Exception as e: log(f"   gpk send failed: {e!r}")

# ---------- 13 Dec EXPERIMENT: item animation particles (the item swinging in the screenshots of the real game) ----------
# client packets found in libgenoa: 0x87 GenoaItemParticlePacket = int32 itemId, int32 aux, float x,y,z, uvarint64 actorId
#                                   0x88 GenoaThirdPersonItemParticlePacket = int32 itemId, int32 aux, float x6 (two vec3), uvarint64 actorId
# BEDROCK_ITEMFX = 87 | 88 | both | (empty = off). Sent on every swing (Animate 0x2c). Opt-in, nothing changes when unset.
ITEMFX = os.environ.get("BEDROCK_ITEMFX", "")
ITEMFX_ITEM = int(os.environ.get("BEDROCK_ITEMFX_ITEM", "0"))       # 0 = use the last hotbar item the client selected
ITEMFX_A = [float(v) for v in os.environ.get("BEDROCK_ITEMFX_A", "0.5,5.5,0.5").split(",")]
ITEMFX_B = [float(v) for v in os.environ.get("BEDROCK_ITEMFX_B", "0,0,0").split(",")]
ITEMFX_AUTO = os.environ.get("BEDROCK_ITEMFX_AUTO", "1") != "0"     # A = player position (from the last tap), B = the tapped block; 0 = use the fixed _A/_B triples
ITEMFX_SWAP = os.environ.get("BEDROCK_ITEMFX_SWAP", "0") == "1"     # 1 = fly from the block to the player instead (if the swing plays backwards)
ITEMFX_DROP = float(os.environ.get("BEDROCK_ITEMFX_DROP", "0.3"))   # start this far below the player's eye position
ITEMFX_ARC_A = [float(v) for v in os.environ.get("BEDROCK_ITEMFX_ARC_A", "0.6,0.5,-0.15").split(",")]   # forward, right, up from the camera: where the swing starts (low left)
ITEMFX_ARC_B = [float(v) for v in os.environ.get("BEDROCK_ITEMFX_ARC_B", "1.2,0.5,-0.15").split(",")]     # where it ends (forward, near the centre)
ITEMFX_TARGET = os.environ.get("BEDROCK_ITEMFX_TARGET", "0") == "1"                                       # 1 = the old long flight to the tapped block
ITEMFX_ACTOR = int(os.environ.get("BEDROCK_ITEMFX_ACTOR", "1"))
PLAYER = Mine("PLAYER", {"pos": None, "pitch": 0.0, "yaw": 0.0})
def note_where():
    """every 3 s: where the phone is, seen from the middle of the plate (16 blocks = 1 m). For the log a friend can send, see report.py"""
    now = time.time()
    if now - PLAYER.get("noted", 0) < 3: return
    PLAYER["noted"] = now; x, y, z = PLAYER["pos"]; ps = WORLD.plate[2] if WORLD.plate else 0
    log(f"   WHERE phone at ({x:.1f},{y:.1f},{z:.1f}) blocks, {math.hypot(x, z) / 16:.2f} m from the middle of the {ps}x{ps} plate, {(y - PLATE_Y) / 16:+.2f} m above its bottom, pitch {PLAYER['pitch']:.0f}")
def track_move(pkt):
    try:
        _, i = rd_varint(pkt, 1)
        x, y, z, pitch, yaw, _h = struct.unpack_from("<6f", pkt, i)
        if abs(x) < 5000 and abs(y) < 5000 and abs(z) < 5000: PLAYER["pos"] = (x, y, z); PLAYER["t"] = time.time(); PLAYER["pitch"] = pitch; PLAYER["yaw"] = yaw
        spin_note_move()
        note_where()
    except Exception: pass
def cam_basis():
    """forward / right / up unit vectors from the last MovePlayer (Bedrock convention: yaw 0 looks +z, pitch positive looks down)"""
    yaw = math.radians(PLAYER["yaw"]); pit = math.radians(PLAYER["pitch"])
    fwd = (-math.sin(yaw) * math.cos(pit), -math.sin(pit), math.cos(yaw) * math.cos(pit))
    right = (-math.cos(yaw), 0.0, -math.sin(yaw))
    up = (right[1] * fwd[2] - right[2] * fwd[1], right[2] * fwd[0] - right[0] * fwd[2], right[0] * fwd[1] - right[1] * fwd[0])
    return fwd, right, up
def cam_point(f, r, u):
    p = PLAYER["pos"]; fwd, right, up = cam_basis()
    return [p[k] + fwd[k] * f + right[k] * r + up[k] * u for k in range(3)]
ITEMFX_HAND = [float(v) for v in os.environ.get("BEDROCK_ITEMFX_HAND", "0.6,-0.25,-0.25").split(",")]   # forward, right, up from the camera for the first-person item (0x87)
ITEMFX_FLY = [float(v) for v in os.environ.get("BEDROCK_ITEMFX_FLY", "0.5,-0.2,-0.3").split(",")]       # same for the start of the 0x88 flight
ITEMFX_VARIANTS = [("87", False, "1: 0x87 only"), ("88", False, "2: 0x88 only, A -> B (near/high -> far/low)"), ("88", True, "3: 0x88 only, SWAPPED (far/low -> near/high)"), ("both", True, "4: both, 0x88 swapped")]
fx = {"n": 0, "last": 0.0, "var": None}
# ---- calibration sweep (BEDROCK_ITEMFX=calib): every tap = one step, numbered in the console ----
# cycle of 7 taps: taps 1-6 slide the swing sideways (right offset -0.2 .. +0.8, step 0.2), tap 7 rotates the swing direction by 30 degrees (yaw), then the next cycle slides again.
# when the yaw has gone round once (12 rotations) the pitch goes +30 and it starts over. The swing is a short line (A -> B, length ITEMFX_CALIB_LEN) through the centre point
# camera + (ITEMFX_CALIB_F forward, r right, ITEMFX_CALIB_U up), pointing in direction d = camera forward rotated by yaw/pitch (yaw turns it towards the camera's right).
calib = {"n": 0, "yaw": 0, "pitch": 0}
ITEMFX_CALIB_F = float(os.environ.get("BEDROCK_CALIB_F", "0.9"))
ITEMFX_CALIB_U = float(os.environ.get("BEDROCK_CALIB_U", "-0.15"))
ITEMFX_CALIB_LEN = float(os.environ.get("BEDROCK_CALIB_LEN", "0.6"))
def itemfx_calib(iid):
    if not PLAYER["pos"]: log("   CALIB: no MovePlayer received yet"); return
    n = calib["n"]; k = n % 7; calib["n"] += 1
    if k < 6: r = -0.2 + 0.2 * k; kind = "SLIDE"
    else:
        calib["yaw"] = (calib["yaw"] + 30) % 360; r = 0.4; kind = "ROTATE"
        if calib["yaw"] == 0: calib["pitch"] = (calib["pitch"] + 30) % 120
    y = math.radians(calib["yaw"]); pt = math.radians(calib["pitch"])
    d = (math.cos(pt) * math.cos(y), math.cos(pt) * math.sin(y), math.sin(pt))        # (forward, right, up) components
    C = (ITEMFX_CALIB_F, r, ITEMFX_CALIB_U); h = ITEMFX_CALIB_LEN / 2
    A = cam_point(C[0] - d[0] * h, C[1] - d[1] * h, C[2] - d[2] * h); B = cam_point(C[0] + d[0] * h, C[1] + d[1] * h, C[2] + d[2] * h)
    if ITEMFX_SWAP: A, B = B, A
    log(f"   ######## CALIB TAP #{n + 1}  [{kind}]  right={r:+.1f}  yaw={calib['yaw']}  pitch={calib['pitch']}  swap={ITEMFX_SWAP}  (cycle step {k + 1}/7) ########")
    pkt = os.environ.get("BEDROCK_CALIB_PKT", "88")       # 88 = swing arc, 87 = single point (the centre of the sweep), both
    try:
        if pkt in ("88", "both"): gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(ITEMFX_ACTOR), f"CALIB #{n + 1} 0x88 item {iid}")
        if pkt in ("87", "both"): gpk_send(wr_varint(0x87) + struct.pack("<ii", iid, 0) + struct.pack("<fff", *cam_point(*C)) + wr_varint(ITEMFX_ACTOR), f"CALIB #{n + 1} 0x87 item {iid}")
    except Exception as e: log(f"   CALIB failed: {e!r}")
# ---- matrix sweep (BEDROCK_ITEMFX=matrix): every tap = the next combination, listed once at the first tap and numbered in the console ----
# axes: packet (0x87 | 0x88 | 0x88 swapped | both | both with 0x88 swapped)  x  position (P1 right/centre, P2 left/low)  x  actor id (1 = this player, 0 = none, 2 = another player)
MX_PKTS = [("87", False), ("88", False), ("88", True), ("both", False), ("both", True)]
MX_POS = {"P1 right (0.5)": ((0.6, 0.5, -0.15), (1.2, 0.5, -0.15)), "P2 left-low (-0.3)": ((0.6, -0.3, -0.3), (1.2, -0.3, -0.3))}
MX_ACTORS = [1, 0, 2]
MX_ALL = [(pk, sw, pn, ac) for pk, sw in MX_PKTS for pn in MX_POS for ac in MX_ACTORS]
mx = {"n": 0}
def itemfx_matrix(iid):
    if not PLAYER["pos"]: log("   MATRIX: no MovePlayer received yet"); return
    if mx["n"] == 0:
        log("   ======== MATRIX COMBOS (one per tap, repeats after the last) ========")
        for i, (pk, sw, pn, ac) in enumerate(MX_ALL): log(f"     #{i + 1:2d}: packet {pk}{' (0x88 swapped)' if sw else ''}  position {pn}  actor {ac}")
    i = mx["n"] % len(MX_ALL); mx["n"] += 1
    pk, sw, pn, ac = MX_ALL[i]; (a0, b0) = MX_POS[pn]
    A = cam_point(*a0); B = cam_point(*b0); Cc = cam_point((a0[0] + b0[0]) / 2, (a0[1] + b0[1]) / 2, (a0[2] + b0[2]) / 2)
    if sw: A, B = B, A
    log(f"   ######## MATRIX TAP #{mx['n']} -> combo #{i + 1}/{len(MX_ALL)}: packet {pk}{' (0x88 swapped)' if sw else ''}, position {pn}, actor {ac} ########")
    try:
        if pk in ("87", "both"): gpk_send(wr_varint(0x87) + struct.pack("<ii", iid, 0) + struct.pack("<fff", *Cc) + wr_varint(ac), f"MATRIX #{i + 1} 0x87")
        if pk in ("88", "both"): gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(ac), f"MATRIX #{i + 1} 0x88")
    except Exception as e: log(f"   MATRIX failed: {e!r}")
# ---- matrix2 (BEDROCK_ITEMFX=matrix2): isolates the particle's OWN animation. 0x88 with start == end (no movement from us) shows what the effect does by itself;
# 0x87 alone at several points shows how that packet reacts to position. Points are (forward, right, up) from the camera. Actor id 1 everywhere.
M2 = [
 ("88 static point right (0.9,0.5,-0.15)  [start==end]", None, ((0.9, 0.5, -0.15), (0.9, 0.5, -0.15), False)),
 ("88 static point left-low (0.9,-0.3,-0.3)", None, ((0.9, -0.3, -0.3), (0.9, -0.3, -0.3), False)),
 ("88 static point far (1.5,0.5,-0.15)", None, ((1.5, 0.5, -0.15), (1.5, 0.5, -0.15), False)),
 ("88 long forward arc 0.6->1.8 right 0.5", None, ((0.6, 0.5, -0.15), (1.8, 0.5, -0.15), False)),
 ("88 long forward arc SWAPPED 1.8->0.6", None, ((0.6, 0.5, -0.15), (1.8, 0.5, -0.15), True)),
 ("87 alone near (0.6,0.5,-0.15)", (0.6, 0.5, -0.15), None),
 ("87 alone (0.9,0.5,-0.15)", (0.9, 0.5, -0.15), None),
 ("87 alone far (1.5,0.5,-0.15)", (1.5, 0.5, -0.15), None),
 ("87 alone low (0.9,0.5,-0.5)", (0.9, 0.5, -0.5), None),
 ("87 alone high (0.9,0.5,0.3)", (0.9, 0.5, 0.3), None),
 ("87 alone centre (0.9,0.0,-0.15)", (0.9, 0.0, -0.15), None),
 ("87 (0.9,0.5,-0.15) + 88 static same point", (0.9, 0.5, -0.15), ((0.9, 0.5, -0.15), (0.9, 0.5, -0.15), False)),
 ("87 (0.9,0.5,-0.15) + 88 swapped forward arc (the good one)", (0.9, 0.5, -0.15), ((0.6, 0.5, -0.15), (1.2, 0.5, -0.15), True)),
 ("87 (0.9,0.5,-0.15) + 88 static left-low (0.9,-0.3,-0.3)", (0.9, 0.5, -0.15), ((0.9, -0.3, -0.3), (0.9, -0.3, -0.3), False)),
]
m2 = {"n": 0}
def itemfx_matrix2(iid):
    if not PLAYER["pos"]: log("   MATRIX2: no MovePlayer received yet"); return
    if m2["n"] == 0:
        log("   ======== MATRIX2 COMBOS (one per tap, repeats after the last) ========")
        for i, (lab, _a, _b) in enumerate(M2): log(f"     #{i + 1:2d}: {lab}")
    i = m2["n"] % len(M2); m2["n"] += 1
    lab, p87, p88 = M2[i]
    log(f"   ######## MATRIX2 TAP #{m2['n']} -> combo #{i + 1}/{len(M2)}: {lab} ########")
    try:
        if p87: gpk_send(wr_varint(0x87) + struct.pack("<ii", iid, 0) + struct.pack("<fff", *cam_point(*p87)) + wr_varint(1), f"MATRIX2 #{i + 1} 0x87")
        if p88:
            A = cam_point(*p88[0]); B = cam_point(*p88[1])
            if p88[2]: A, B = B, A
            gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(1), f"MATRIX2 #{i + 1} 0x88")
    except Exception as e: log(f"   MATRIX2 failed: {e!r}")
# ---- dur (BEDROCK_ITEMFX=dur): the 0x87 "aux" field is the particle's DURATION in ticks (client: isDone = elapsed >= [+0x24], and ctor stores aux there).
# We always sent aux 0 = the particle was born finished. Each swing sequence (0.8 s pause) tries the next combo: (duration ticks, start point). 0x87 only.
DUR_COMBOS = [(d, st) for st in ("block", "hand", "low") for d in (8, 14, 20, 30, 45)]
dur_fx = {"n": 0, "last": 0.0, "i": 0}
def itemfx_dur(iid):
    now = time.time()
    if now - dur_fx["last"] > 0.8:
        dur_fx["i"] = dur_fx["n"] % len(DUR_COMBOS); dur_fx["n"] += 1
        log(f"   ######## DUR SEQUENCE #{dur_fx['n']} -> combo #{dur_fx['i'] + 1}/{len(DUR_COMBOS)}: aux(duration)={DUR_COMBOS[dur_fx['i']][0]} ticks, start={DUR_COMBOS[dur_fx['i']][1]} ########")
        if dur_fx["n"] == 1:
            for k, (d, st) in enumerate(DUR_COMBOS): log(f"     #{k + 1:2d}: duration {d} ticks, start {st}")
    dur_fx["last"] = now
    d, st = DUR_COMBOS[dur_fx["i"]]
    if not PLAYER["pos"]: log("   DUR: no player position yet"); return
    if st == "block" and HELD.get("tgt"): P = list(HELD["tgt"])
    elif st == "low": P = cam_point(1.5, 0.0, -1.2)
    else: P = cam_point(*ITEMFX_HAND)
    try: gpk_send(wr_varint(0x87) + struct.pack("<ii", iid, d) + struct.pack("<fff", *P) + wr_varint(ITEMFX_ACTOR), f"DUR 0x87 item {iid} aux {d} start {st}")
    except Exception as e: log(f"   DUR failed: {e!r}")

# ---- side (BEDROCK_ITEMFX=side): 0x87 start point sweep along the camera's RIGHT axis, one effect per 1.6 s no matter how fast you tap (fixes the dur test sticking on one combo).
# Each effect: forward 1.0, up 0.0, right = SIDE_LIST[n], duration 16 ticks. Log line + banner tell which number you are watching. The end point is fixed by the client (screen point 0.52,0.10).
SIDE_LIST = [1.2, 0.9, 0.6, 0.3, 0.0, -0.3, -0.6, -0.9, -1.2]
SIDE_TICKS = int(os.environ.get("BEDROCK_SIDE_TICKS", "16"))
side_fx = {"n": 0, "last": 0.0}
def itemfx_side(iid):
    now = time.time()
    if now - side_fx["last"] < 1.6 or not PLAYER["pos"]: return
    side_fx["last"] = now
    r = SIDE_LIST[side_fx["n"] % len(SIDE_LIST)]; side_fx["n"] += 1
    P = cam_point(1.0, r, 0.0)
    log(f"   ######## SIDE EFFECT #{side_fx['n']}: start {r:+.1f} to the camera's right (negative = left), forward 1.0, up 0, {SIDE_TICKS} ticks ########")
    try: gpk_send(wr_varint(0x87) + struct.pack("<ii", iid, SIDE_TICKS) + struct.pack("<fff", *P) + wr_varint(ITEMFX_ACTOR), f"SIDE 0x87 item {iid} right {r:+.1f}")
    except Exception as e: log(f"   SIDE failed: {e!r}")

# ---- dir (BEDROCK_ITEMFX=dir): 0x88 flights along 12 directions in MY camera frame, one per 1.6 s. Finds which server-side direction looks like the real downward tool swing.
DIR_LIST = [("AWAY from me (forward)", (1, 0, 0)), ("TOWARD me (back)", (-1, 0, 0)), ("to my RIGHT", (0, 1, 0)), ("to my LEFT", (0, -1, 0)), ("UP", (0, 0, 1)), ("DOWN", (0, 0, -1)),
            ("right + down", (0, 1, -1)), ("left + down", (0, -1, -1)), ("forward + down", (1, 0, -1)), ("toward me + down", (-1, 0, -1)), ("right + forward", (1, 1, 0)), ("left + forward", (1, -1, 0))]
DIR_C = [float(v) for v in os.environ.get("BEDROCK_DIR_C", "1.0,0.5,-0.1").split(",")]
DIR_HALF = float(os.environ.get("BEDROCK_DIR_HALF", "0.5"))
dir_fx = {"n": 0, "last": 0.0}
def itemfx_dir(iid):
    now = time.time()
    if now - dir_fx["last"] < 1.6 or not PLAYER["pos"]: return
    dir_fx["last"] = now
    name, d = DIR_LIST[dir_fx["n"] % len(DIR_LIST)]; dir_fx["n"] += 1
    L = (d[0] ** 2 + d[1] ** 2 + d[2] ** 2) ** 0.5
    A = cam_point(*[DIR_C[k] - DIR_HALF * d[k] / L for k in range(3)]); B = cam_point(*[DIR_C[k] + DIR_HALF * d[k] / L for k in range(3)])
    log(f"   ######## DIR #{dir_fx['n']}: 0x88 moves {name}  (camera frame fwd/right/up = {d}) ########")
    try: gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(ITEMFX_ACTOR), f"DIR 0x88 item {iid} {name}")
    except Exception as e: log(f"   DIR failed: {e!r}")

# ---- blk (BEDROCK_ITEMFX=blk): build the 0x88 flight from the TAPPED BLOCK's coordinates and flip/rotate them (the "minus someplace" idea).
# rel = block centre - camera (world axes x,y,z). Transform T(rel): id, -x, -z, -x-z (180 deg), rot +90 (x,z)->(-z,x), rot -90 (x,z)->(z,-x), also -y.
# Two shapes per transform: LONG = hand -> block centre moved by T(rel); SHORT = hand -> 0.9 along T(rel). One effect per 1.6 s.
def _blk_tf(k, r):
    x, y, z = r
    return [(x, y, z), (-x, y, z), (x, y, -z), (-x, y, -z), (-z, y, x), (z, y, -x), (x, -y, z)][k]
BLK_NAMES = ["as is", "x negated (mirror left/right in world)", "z negated", "x and z negated (180 deg)", "rotated +90 deg", "rotated -90 deg", "y negated (up<->down)"]
blk_fx = {"n": 0, "last": 0.0}
def itemfx_blk(iid):
    now = time.time()
    if now - blk_fx["last"] < 1.6 or not PLAYER["pos"] or not HELD.get("tgt"): return
    blk_fx["last"] = now
    n = blk_fx["n"]; blk_fx["n"] += 1
    k = (n // 2) % len(BLK_NAMES); short = n % 2 == 1
    cam = cam_point(0.0, 0.0, 0.0); T = HELD["tgt"]; rel = [T[i] - cam[i] for i in range(3)]
    tr = _blk_tf(k, rel); A = cam_point(0.6, 0.4, -0.15)
    if short:
        L = max(1e-6, (tr[0] ** 2 + tr[1] ** 2 + tr[2] ** 2) ** 0.5); B = [A[i] + 0.9 * tr[i] / L for i in range(3)]
    else: B = [cam[i] + tr[i] for i in range(3)]
    log(f"   ######## BLK #{n + 1}: block rel to camera=({rel[0]:.1f},{rel[1]:.1f},{rel[2]:.1f}) transform: {BLK_NAMES[k]}, {'SHORT 0.9' if short else 'LONG to block'} ########")
    log(f"      A=({A[0]:.2f},{A[1]:.2f},{A[2]:.2f}) -> B=({B[0]:.2f},{B[1]:.2f},{B[2]:.2f})")
    try: gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(ITEMFX_ACTOR), f"BLK 0x88 item {iid} {BLK_NAMES[k]} {'short' if short else 'long'}")
    except Exception as e: log(f"   BLK failed: {e!r}")

# ---- spin (BEDROCK_ITEMFX=spin): NO tapping needed. SPIN_DELAY seconds (default 20) after the first MovePlayer a thread sends one 0x88 swing every 0.6 s
# whose direction rotates SPIN_DPS degrees per second (default 1), starting at 0. Plane (BEDROCK_SPIN_PLANE), in the camera frame (fwd, right, up):
#   yaw  : d = (cos, sin, 0)  0=away from me, 90=to my right, 180=toward me       vert : d = (cos, 0, sin)  0=away, 90=UP, 180=toward me, 270=DOWN
#   side : d = (0, cos, sin)  0=to my right, 90=UP, 180=to my left, 270=DOWN
# The swing is a short line through SPIN_C (fwd,right,up), half length SPIN_HALF. The log prints the angle every second, say the time/angle when it looks right.
SPIN_DELAY = float(os.environ.get("BEDROCK_SPIN_DELAY", "20")); SPIN_DPS = float(os.environ.get("BEDROCK_SPIN_DPS", "1"))
SPIN_PLANE = os.environ.get("BEDROCK_SPIN_PLANE", "yaw"); SPIN_START = float(os.environ.get("BEDROCK_SPIN_START", "0"))
SPIN_C = [float(v) for v in os.environ.get("BEDROCK_SPIN_C", "1.0,0.5,-0.1").split(",")]; SPIN_HALF = float(os.environ.get("BEDROCK_SPIN_HALF", "0.5"))
spin_st = {"armed": False, "last_move": 0.0}
def spin_note_move():
    spin_st["last_move"] = time.time()
    if ITEMFX == "spin" and not spin_st["armed"] and PLAYER["pos"]:
        spin_st["armed"] = True
        log(f"   SPIN armed: the rotating swing starts in {SPIN_DELAY:.0f}s (plane {SPIN_PLANE}, {SPIN_DPS} deg/s from {SPIN_START} deg). Put the plate down now.")
        threading.Timer(SPIN_DELAY, lambda: threading.Thread(target=spin_loop, daemon=True).start()).start()
def spin_loop():
    iid = ITEMFX_ITEM or HELD.get("iid") or 278
    t0 = time.time(); fails = 0; last_print = -1
    log(f"   ######## SPIN START item {iid} ########")
    while True:
        time.sleep(0.6)
        if time.time() - spin_st["last_move"] > 5: log("   SPIN stopped: no MovePlayer for 5 s (client gone?)"); spin_st["armed"] = False; return
        t = time.time() - t0; ang = (SPIN_START + t * SPIN_DPS) % 360.0; a = math.radians(ang); c, sn = math.cos(a), math.sin(a)
        d = {"yaw": (c, sn, 0.0), "vert": (c, 0.0, sn), "side": (0.0, c, sn)}.get(SPIN_PLANE, (c, sn, 0.0))
        A = cam_point(*[SPIN_C[k] - SPIN_HALF * d[k] for k in range(3)]); B = cam_point(*[SPIN_C[k] + SPIN_HALF * d[k] for k in range(3)])
        if int(t) != last_print: last_print = int(t); log(f"   SPIN t={t:6.1f}s  angle={ang:6.1f} deg  plane={SPIN_PLANE}  dir(fwd,right,up)=({d[0]:+.2f},{d[1]:+.2f},{d[2]:+.2f})")
        try: gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(ITEMFX_ACTOR), f"SPIN 0x88 item {iid} angle {ang:.0f}"); fails = 0
        except Exception as e:
            fails += 1; log(f"   SPIN send failed: {e!r}")
            if fails >= 5: spin_st["armed"] = False; return

# ---- pkts (BEDROCK_ITEMFX=pkts): every OTHER packet that could drive a visible swing, one candidate per tap (min 1.6 s apart), numbered in the log. Player runtime id = 1.
#  1 Animate(swing)        2 ActorEvent ARM_SWING(4)   3 both   4 Molang attack_time ramp 0->1 (0.5 s)   5 Molang is_attacking + attack_time ramp
#  6 Molang isholdingitem + is_holding_right + raise_arms (static)   7 Animate(swing) on runtime id 2 (a made-up other player)   8 ActorEvent 4 on id 2
def pk_animate(action, rid): return wr_varint(0x2c) + wr_varint_s(action) + wr_varint(rid)
def pk_actor_event(rid, ev, data=0): return wr_varint(0x1b) + wr_varint(rid) + bytes([ev]) + wr_varint_s(data)
def pk_molang(rid, pairs): return wr_varint(145) + wr_varint(rid) + wr_varint(len(pairs)) + b"".join(wr_string(k) + struct.pack("<f", v) for k, v in pairs)
PKTS_NAMES = ["Animate(swing) runtime 1", "ActorEvent ARM_SWING runtime 1", "Animate + ActorEvent together", "Molang variable.attack_time ramp 0->1", "Molang is_attacking + attack_time ramp",
              "Molang isholdingitem/is_holding_right/raise_arms = 1", "Animate(swing) runtime 2", "ActorEvent ARM_SWING runtime 2"]
pk_fx = {"n": 0, "last": 0.0}
def _molang_ramp(extra=None):
    def go(i=1):
        if i > 8: return
        pairs = [("variable.attack_time", i / 8.0)] + (extra or [])
        try: gpk_send(pk_molang(1, pairs), f"PKTS Molang attack_time={i / 8.0:.2f}")
        except Exception as e: log(f"   PKTS molang failed: {e!r}")
        threading.Timer(0.06, lambda: go(i + 1)).start()
    go()
def itemfx_pkts(iid):
    now = time.time()
    if now - pk_fx["last"] < 1.6: return
    pk_fx["last"] = now
    k = pk_fx["n"] % len(PKTS_NAMES); pk_fx["n"] += 1
    log(f"   ######## PKTS #{pk_fx['n']} (candidate {k + 1}/{len(PKTS_NAMES)}): {PKTS_NAMES[k]} ########")
    try:
        if k == 0: send_game(pk_animate(1, 1))
        elif k == 1: send_game(pk_actor_event(1, 4))
        elif k == 2: send_game(pk_animate(1, 1), pk_actor_event(1, 4))
        elif k == 3: _molang_ramp()
        elif k == 4: gpk_send(pk_molang(1, [("variable.is_attacking", 1.0)]), "PKTS Molang is_attacking=1"); _molang_ramp([("variable.is_attacking", 1.0)])
        elif k == 5: gpk_send(pk_molang(1, [("variable.isholdingitem", 1.0), ("variable.is_holding_right", 1.0), ("variable.raise_arms", 1.0)]), "PKTS Molang holding flags")
        elif k == 6: send_game(pk_animate(1, 2))
        elif k == 7: send_game(pk_actor_event(2, 4))
    except Exception as e: log(f"   PKTS failed: {e!r}")

# ---- mock (BEDROCK_ITEMFX=mock): two families, taps alternate between them (min 1.6 s apart).
# Family 1 (the diagram): MOCK start point at the player's own depth + hand height, L blocks to one side -> flies to the REAL tapped block centre.
# Family 2: start = player/hand pos -> a MOCK block = the real block shifted L blocks sideways (camera-right axis).
# 12 combos = L {2,5,10} x side {left,right} x family {1,2}, interleaved 1,2,1,2...
MOCK_COMBOS = [(fam, L, sd) for L in (2.0, 5.0, 10.0) for sd in (-1, 1) for fam in (1, 2)]
mock_fx = {"n": 0, "last": 0.0}
def itemfx_mock(iid):
    now = time.time()
    if now - mock_fx["last"] < 1.6 or not PLAYER["pos"] or not HELD.get("tgt"): return
    mock_fx["last"] = now
    fam, L, sd = MOCK_COMBOS[mock_fx["n"] % len(MOCK_COMBOS)]; mock_fx["n"] += 1
    yaw = math.radians(PLAYER["yaw"]); rh = (-math.cos(yaw), 0.0, -math.sin(yaw))          # horizontal camera-right
    cam = PLAYER["pos"]; T = HELD["tgt"]
    hand = [cam[0], cam[1] - 0.15, cam[2]]
    if fam == 1:
        A = [hand[0] + sd * L * rh[0], hand[1], hand[2] + sd * L * rh[2]]; B = list(T)
        what = f"FAM1 mock point {L:.0f} to my {'RIGHT' if sd > 0 else 'LEFT'} -> real block"
    else:
        A = hand; B = [T[0] + sd * L * rh[0], T[1], T[2] + sd * L * rh[2]]
        what = f"FAM2 player pos -> mock block {L:.0f} to the {'RIGHT' if sd > 0 else 'LEFT'} of the real one"
    log(f"   ######## MOCK #{mock_fx['n']}: {what} ########")
    log(f"      A=({A[0]:.2f},{A[1]:.2f},{A[2]:.2f}) -> B=({B[0]:.2f},{B[1]:.2f},{B[2]:.2f})")
    try: gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(ITEMFX_ACTOR), f"MOCK 0x88 item {iid} #{mock_fx['n']}")
    except Exception as e: log(f"   MOCK failed: {e!r}")

# ---- close (BEDROCK_ITEMFX=close): BOTH packets at close range, no block coordinates, all in MY camera frame (f=forward, r=right, u=up, in blocks).
# 0x87: start point only (flies to its own fixed screen point, 16 ticks). 0x88: straight line A->B in 9 ticks. Interleaved 87,88,87,88... one per tap, min 1.6 s apart.
CLOSE_87 = [("0x87 hand low-right", (0.6, 0.5, -0.3)), ("0x87 right", (1.0, 0.9, -0.2)), ("0x87 right high", (1.0, 0.6, 0.4)), ("0x87 far right", (2.0, 1.2, 0.0))]
CLOSE_88 = [("0x88 straight DOWN on right", (1.0, 0.5, 0.3), (1.0, 0.5, -0.4)), ("0x88 straight UP on right", (1.0, 0.5, -0.4), (1.0, 0.5, 0.3)),
            ("0x88 toward me + down", (1.4, 0.6, 0.2), (0.6, 0.4, -0.4)), ("0x88 far-right high -> centre low", (1.0, 0.9, 0.4), (1.0, 0.2, -0.3)),
            ("0x88 away + down", (0.6, 0.5, 0.2), (1.4, 0.5, -0.3)), ("0x88 far-right straight down", (1.0, 0.9, 0.3), (1.0, 0.9, -0.4))]
CLOSE_COMBOS = []
for _i in range(max(len(CLOSE_87), len(CLOSE_88))):
    if _i < len(CLOSE_87): CLOSE_COMBOS.append(CLOSE_87[_i])
    if _i < len(CLOSE_88): CLOSE_COMBOS.append(CLOSE_88[_i])
close_fx = {"n": 0, "last": 0.0}
def itemfx_close(iid):
    now = time.time()
    if now - close_fx["last"] < 1.6 or not PLAYER["pos"]: return
    close_fx["last"] = now
    c = CLOSE_COMBOS[close_fx["n"] % len(CLOSE_COMBOS)]; close_fx["n"] += 1
    if c[0].startswith("0x87"):
        P = cam_point(*c[1])
        log(f"   ######## CLOSE #{close_fx['n']}: {c[0]} start f/r/u={c[1]} ({SIDE_TICKS} ticks) ########")
        body = wr_varint(0x87) + struct.pack("<ii", iid, SIDE_TICKS) + struct.pack("<fff", *P) + wr_varint(ITEMFX_ACTOR)
    else:
        A = cam_point(*c[1]); B = cam_point(*c[2])
        log(f"   ######## CLOSE #{close_fx['n']}: {c[0]} A f/r/u={c[1]} -> B={c[2]} ########")
        body = wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(ITEMFX_ACTOR)
    try: gpk_send(body, f"CLOSE #{close_fx['n']} {c[0]}")
    except Exception as e: log(f"   CLOSE failed: {e!r}")

# ---- diag (BEDROCK_ITEMFX=diag): small diagonal 0x88 swings around the player, camera frame (f=forward, r=right, u=up), BOTH sides.
# Start is a bit below shoulder height and out to the side, end is a little in front of the player and nearer the middle. Same shape is sent right side then left side (mirror) so they can be compared.
DIAG_SHAPES = [("A low-back -> front-high", (0.3, 0.7, -0.7), (1.1, 0.3, -0.1)), ("B flatter", (0.4, 0.7, -0.5), (1.2, 0.2, -0.3)),
               ("C steeper rise", (0.3, 0.8, -0.8), (0.9, 0.3, 0.2)), ("D reversed (front-high -> low-back)", (1.1, 0.3, -0.1), (0.3, 0.7, -0.7)),
               ("E down-inward", (1.0, 0.9, 0.2), (1.0, 0.2, -0.5)), ("F compact", (0.6, 0.6, -0.5), (1.0, 0.3, -0.2))]
DIAG_COMBOS = [(n, a, b, sd) for (n, a, b) in DIAG_SHAPES for sd in (1, -1)]
diag_fx = {"n": 0, "last": 0.0}
def itemfx_diag(iid):
    now = time.time()
    if now - diag_fx["last"] < 1.6 or not PLAYER["pos"]: return
    diag_fx["last"] = now
    n, a, b, sd = DIAG_COMBOS[diag_fx["n"] % len(DIAG_COMBOS)]; diag_fx["n"] += 1
    fa = (a[0], a[1] * sd, a[2]); fb = (b[0], b[1] * sd, b[2])
    A = cam_point(*fa); B = cam_point(*fb)
    side = "RIGHT" if sd > 0 else "LEFT"
    log(f"   ######## DIAG #{diag_fx['n']}: {n} on the {side}: A f/r/u={fa} -> B={fb} ########")
    try: gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(ITEMFX_ACTOR), f"DIAG #{diag_fx['n']} {n} {side}")
    except Exception as e: log(f"   DIAG failed: {e!r}")

# ---- hand (BEDROCK_ITEMFX=hand): HELD-ITEM test. Hypothesis: the client draws the first-person item + swing only if the server told it what is in hand.
# 1) when the client selects a hotbar slot (MobEquipment, window 0) we send the SAME MobEquipment back (server->client, format as in hud_reselect), once per 2 s.
# 2) on every tap (min 1.6 s apart) we re-send MobEquipment, then 0.12 s later one swing variant: Animate / ActorEvent ARM_SWING / both / both + Molang attack_time ramp.
HAND_NAMES = ["Animate(swing) rid 1", "ActorEvent ARM_SWING rid 1", "Animate + ActorEvent", "Animate + ActorEvent + Molang attack_time ramp"]
hand_fx = {"n": 0, "last": 0.0, "echo": 0.0}
def pk_mobequip(iid, slot, cnt=1): return b"\x1f" + wr_varint(1) + wr_varint(zz32(iid)) + wr_varint(zz32(cnt)) + b"\x00\x00\x00\x00" + bytes([slot, slot, 0])
def hand_echo(iid, slot):
    now = time.time()
    if now - hand_fx["echo"] < 2.0: return
    hand_fx["echo"] = now
    log(f"   ######## HAND: echoing MobEquipment item {iid} slot {slot} back to the client ########")
    try: send_game(pk_mobequip(iid, slot))
    except Exception as e: log(f"   HAND echo failed: {e!r}")
def itemfx_hand(iid):
    now = time.time()
    if now - hand_fx["last"] < 1.6: return
    hand_fx["last"] = now
    k = hand_fx["n"] % len(HAND_NAMES); hand_fx["n"] += 1
    slot = HELD.get("slot") or 0
    log(f"   ######## HAND #{hand_fx['n']}: MobEquipment({iid}) then {HAND_NAMES[k]} ########")
    try: send_game(pk_mobequip(iid, slot))
    except Exception as e: log(f"   HAND equip failed: {e!r}")
    def go():
        try:
            if k == 0: send_game(pk_animate(1, 1))
            elif k == 1: send_game(pk_actor_event(1, 4))
            else: send_game(pk_animate(1, 1), pk_actor_event(1, 4))
            if k == 3: _molang_ramp()
        except Exception as e: log(f"   HAND swing failed: {e!r}")
    threading.Timer(0.12, go).start()

def itemfx_swing():
    if not ITEMFX: return
    iid = ITEMFX_ITEM or HELD.get("iid") or 0
    if not iid: log("   ITEMFX: no held item id known yet (select a hotbar slot first)"); return
    if ITEMFX == "calib": itemfx_calib(iid); return
    if ITEMFX == "matrix": itemfx_matrix(iid); return
    if ITEMFX == "matrix2": itemfx_matrix2(iid); return
    if ITEMFX == "dur": itemfx_dur(iid); return
    if ITEMFX == "side": itemfx_side(iid); return
    if ITEMFX == "dir": itemfx_dir(iid); return
    if ITEMFX == "blk": itemfx_blk(iid); return
    if ITEMFX == "spin": return
    if ITEMFX == "pkts": itemfx_pkts(iid); return
    if ITEMFX == "close": itemfx_close(iid); return
    if ITEMFX == "diag": itemfx_diag(iid); return
    if ITEMFX == "hand": itemfx_hand(iid); return
    if ITEMFX == "mock": itemfx_mock(iid); return
    now = time.time()
    if ITEMFX == "cycle":
        if now - fx["last"] > 0.8:                     # a new swing sequence (pause of 0.8 s) -> next variant; a burst of hits keeps the same one
            fx["var"] = ITEMFX_VARIANTS[fx["n"] % len(ITEMFX_VARIANTS)]; fx["n"] += 1
            log(f"   ################ ITEMFX VARIANT {fx['var'][2]}  (sequence #{fx['n']}) ################")
        mode, swap, _ = fx["var"]
    else: mode, swap = ITEMFX, ITEMFX_SWAP
    fx["last"] = now
    A, B, H = list(ITEMFX_A), list(ITEMFX_B), list(ITEMFX_A)
    if ITEMFX_AUTO and PLAYER["pos"]:
        H = cam_point(*ITEMFX_HAND)
        if ITEMFX_TARGET: A = cam_point(*ITEMFX_FLY); B = list(HELD["tgt"]) if HELD.get("tgt") else cam_point(3.0, 0.0, 0.0)     # old long flight to the block
        else: A = cam_point(*ITEMFX_ARC_A); B = cam_point(*ITEMFX_ARC_B)                                                          # short swing arc right in front of the camera
    if swap: A, B = B, A
    log(f"   ITEMFX hand H=({H[0]:.2f},{H[1]:.2f},{H[2]:.2f}) flight A=({A[0]:.2f},{A[1]:.2f},{A[2]:.2f}) -> B=({B[0]:.2f},{B[1]:.2f},{B[2]:.2f}) swap={swap} mode={mode}")
    try:
        if mode in ("87", "both"):
            gpk_send(wr_varint(0x87) + struct.pack("<ii", iid, 0) + struct.pack("<fff", *H) + wr_varint(ITEMFX_ACTOR), f"ItemParticle 0x87 item {iid}")
        if mode in ("88", "both"):
            gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, 0) + struct.pack("<ffffff", *A, *B) + wr_varint(ITEMFX_ACTOR), f"ThirdPersonItemParticle 0x88 item {iid}")
    except Exception as e: log(f"   ITEMFX failed: {e!r}")

TRIM = os.environ.get("BEDROCK_TRIM", "1") != "0"      # chunks that lie completely outside the plate are sent empty
def send_world(requested):
    r = max(1, min(requested, SERVER_RADIUS))
    log(f"   client asked chunk radius {requested}; answering {r}, sending {(2*r+1)**2} {KIND} chunks + PlayStatus(PlayerSpawn)")
    send_game(pk_chunk_radius_updated(r))
    if GPK_SETTINGS != "0": gpk_send(pk_gpk_settings(), "GameplaySettings 0x94")
    send_game(pk_chunk_publisher(0, 5, 0, r * 16))
    if TERRAIN and FLOOR:
        px, pz, ps = WORLD.plate or (-9999, -9999, 99999)
        used = lambda cx, cz: not TRIM or (cx << 4) < px + ps and (cx << 4) + 16 > px and (cz << 4) < pz + ps and (cz << 4) + 16 > pz
        chunks = [pk_full_chunk(cx, cz, WORLD.payload(cx, cz) if used(cx, cz) else empty_chunk_payload()) for cz in range(-r, r + 1) for cx in range(-r, r + 1)]
        log(f"   {sum(used(cx, cz) for cz in range(-r, r + 1) for cx in range(-r, r + 1))} of {len(chunks)} chunks hold blocks, {sum(map(len, chunks)) // 1024} KB")
    else:
        payload = floor_chunk_payload() if FLOOR else empty_chunk_payload()
        chunks = [pk_full_chunk(cx, cz, payload) for cz in range(-r, r + 1) for cx in range(-r, r + 1)]
    if SEND_CHUNKS:
        for i in range(0, len(chunks), 2): send_me(*chunks[i:i+2])
        if TERRAIN and FLOOR: send_extra(send_me, again=(1, 4, 10))
    if SEND_SPAWN:
        if SPAWN_DELAY > 0:
            log(f"   PlayStatus(PlayerSpawn) will be sent in {SPAWN_DELAY:.0f}s")
            later(SPAWN_DELAY, lambda: (log("   >> sending delayed PlayStatus(PlayerSpawn)"), send_game(pk_play_status(3))))
        else:
            send_game(pk_play_status(3))      # 3 = player spawn
            if HURT_ON: LIFE["on"] = True; send_game(pk_health())
            if others(): show_world()
            elif MOBS_ON and TERRAIN and WORLD.plate: MOBS.schedule()
            mods_join()
            if CHANGE_DIM in DIMS and CHANGE_DIM != "overworld":
                threading.Timer(CHANGE_DELAY, lambda: change_dimension(CHANGE_DIM)).start()
            if SEND_INV:
                try: send_game(pk_genoa_inventory())
                except Exception as e: log(f"   (inventory packet not sent: {e!r})")


# ---------- interaction: taps (InventoryTransaction 0x1e), block edit, chunk resend ----------
TAPMODE = os.environ.get("BEDROCK_TAPMODE", "place")            # what a tap does: place | break | none
PLACE_DEFAULT = os.environ.get("BEDROCK_PLACE_DEFAULT", "0") == "1"      # 1 = old behaviour: with nothing selected an interact tap places BEDROCK_PLACE_ID
PLACE_ID = int(os.environ.get("BEDROCK_PLACE_ID", "12"))         # legacy block id to place (4 = cobblestone, 1 stone, 2 grass, 3 dirt, 5 planks, 17 log, 20 glass, 57 diamond block)
PLACE_META = int(os.environ.get("BEDROCK_PLACE_META", "0"))
FACE_OFF = {0: (0, -1, 0), 1: (0, 1, 0), 2: (0, 0, -1), 3: (0, 0, 1), 4: (-1, 0, 0), 5: (1, 0, 0)}
def zz_dec(v): return (v >> 1) ^ -(v & 1)
RID_FILE = "logs/rid_map.json"
rid_map = {}
import itemdefs
def rids_in_order(m):
    """The game numbers its blocks in alphabetical order of their names, so a learned number that does not fit that order is wrong (23 Dec: 72 entries from the old layer test
    held the number of the block tested BEFORE them; the anvil had the skull's and turned invisible). Keeps the longest run in order, the rest is learned again;
    until then those blocks go out as a chunk."""
    names = {55: "redstone_wire", 83: "reeds"}; e = []
    for k, v in m.items():
        b, a = map(int, k.split(":")); n = names.get(b) or itemdefs.BLOCK.get(b, {}).get("name")
        if b and v and n: e.append((n, a, v[0], k))
    e.sort(); n = len(e); best, prev = [1] * n, [-1] * n
    for i in range(n):
        for j in range(i):
            if e[j][2] < e[i][2] and best[j] + 1 > best[i]: best[i], prev[i] = best[j] + 1, j
    i, keep = max(range(n), key=best.__getitem__, default=-1), set()
    while i >= 0: keep.add(e[i][3]); i = prev[i]
    return {k: v for k, v in m.items() if k.startswith("0:") or k in keep}
try: rid_map = rids_in_order(json.load(open(RID_FILE)))
except Exception: pass
# 25 Dec: the game wrote down all its numbers (newblocks.py). Blocks with data of their own (beds, signs, skulls...) are only drawn when that data follows their chunk, so those keep going out as a chunk.
import newblocks
WITH_DATA = {25, 26, 29, 33, 36, 52, 54, 63, 68, 84, 116, 117, 118, 119, 130, 137, 138, 140, 144, 146, 149, 150, 176, 177, 188, 189, 199, 205, 209, 218, 219, 250, 252}
NUMBERS = newblocks.rids() if os.environ.get("BEDROCK_CLIENT_IDS", "1") != "0" else {}
rid_map.update({k: [r] for k, r in NUMBERS.items() if int(k.split(":")[0]) not in WITH_DATA | {0}})

# ---- buildplates (plates.py): the backend writes which plate was opened, it is loaded when the game logs in ----
import plates
import mobs, mods, stats as _stats, journal as _journal
class stats:
    """what a guest collects is counted on his own phone: we only write it down for him (guests.py)"""
    def add(*a): CUR.counts.append(["count", *a]) if CUR.guest else _stats.add(*a)
    flush = _stats.flush
class journal:
    def log(what, *a, **k): CUR.counts.append(["log", what]) if CUR.guest else _journal.log(what, *a, **k)
mobs.stats = stats
MODS = mods.Loader(log)                                          # 24 Dec: mods (mods.py, folder ..\mods)
MOBS_ON = os.environ.get("BEDROCK_MOBS", "1") != "0"
mobs.META = os.environ.get("BEDROCK_MOB_META", "1") != "0"
def nearest(at=None):
    """-> the player closest to a place and where he is; without a place: CUR"""
    now = time.time(); l = [(p, p.d["PLAYER"]["pos"]) for p in ([CUR] if at is None else PLAYERS) if (p.on or at is None) and p.d["PLAYER"]["pos"] and now - p.d["PLAYER"].get("t", 0) < 1.5]
    return min(l, key=lambda q: math.dist(q[1], at or q[1]), default=(None, None))
MOBS = mobs.Mobs(lambda *p: send_game(*p), log, lambda: WORLD, terrain.H,
                 event=lambda eid, ev: pk_actor_event(eid, ev), drop=lambda name, n, pos: drop_item(name, n, pos),
                 player=lambda at=None: nearest(at)[1],      # phone went quiet (paused, closed): nobody to attack
                 hurt_player=lambda *a: as_player(nearest(MOBS.victim)[0] or CUR, hurt_player, *a), hold=lambda eid, iid: b"\x1f" + wr_varint(eid) + pk_item(iid, 0, 1) + b"\x00\x00\x00",      # MobEquipment: item in the mob's hand
                 give=lambda key: give_item(key, 1), effect=lambda ev, x, y, z, data: pk_level_event(ev, x, y, z, data), mods=MODS)
# ---- doors, levers, redstone (interact.py) ----
import interact
def rs_apply(cells):
    """several block changes at once: UpdateBlock where the runtime id is known, otherwise one chunk resend per chunk"""
    chunks = set()
    for (x, y, z), (bid, meta) in cells.items():
        if not in_plate(x, y, z): continue
        WORLD.set_block(x, y, z, bid, meta); rid = (rid_map.get(f"{bid}:{meta}") or [None])[0]
        if FAST and rid: send_game(pk_update_block(x, y, z, rid))
        else: chunks.add((x >> 4, z >> 4))
    for cx, cz in chunks: resend_chunk(cx << 4, cz << 4)
    log("   REDSTONE/USE " + ", ".join(f"{p}={b}:{m}" for p, (b, m) in list(cells.items())[:6]) + (f" and {len(cells) - 6} more" if len(cells) > 6 else ""))
def rs_pop(p, bid): edit_block(*p, 0); give_item(interact.DROPS.get(bid) or itemdefs.BLOCK[bid]["name"], 1)
RS = interact.Redstone(lambda x, y, z: (WORLD.get_block(x, y, z), get_meta(x, y, z)), rs_apply, rs_pop, log)

# ---- chests (containers.py) ----
import containers
def chest_item(eid, name, n, x, y, z):
    key, aux = itemdefs.split(name); iid = item_number(key)
    return pk_add_item(eid, iid, aux, n, x, y, z) if iid is not None else None
CHESTS = containers.Chests(lambda *p: send_game(*p), log, chest_item, mobs.pk_remove, lambda eid, x, y, z: mobs.pk_move(eid, x, y, z, 0.0),
                           lambda name, n, cell: drop_item(name, n, cell), lambda n, x, y, z: send_game(mobs.pk_sound(n, x, y, z)))
def store_stack(cell, bid):
    """the whole stack in the selected hotbar slot goes into the chest"""
    s = HELD.get("slot")
    try:
        import game_state
        sv = json.load(open(CUR.save, encoding="utf-8")); hb = sv.get("hotbar", []); h = hb[s] if s is not None and s < len(hb) else None
        name = game_state.ID_ITEM.get(h["id"]) if h else None
        if not name or h["count"] <= 0: return False
        n = h["count"]
        if not CHESTS.room(cell, bid, name, n): log("   chest is full -> nothing stored"); return True
        o = game_state.owned(sv); o[name] = max(0, o.get(name, 0) - n); sv["owned"] = o; hb[s] = None; sv["hotbar"] = hb
        CHESTS.put(cell, bid, name, n)      # into the chest first: a crash in between may double it, never lose it
        tmp = str(CUR.save) + ".tmp"; json.dump(sv, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, CUR.save); send_game(pk_genoa_inventory()); return True
    except Exception as e: log(f"   storing failed: {e!r}"); return True

# ---- player health (22 Dec). Lives in the ordinary attribute minecraft:health (UpdateAttributes 0x1d, read 0337af4c: uvarint64 id | uvarint count |
# each: f32 min, max, current, default, string name). GenoaPlayerHurt 0x90 (read 032c18e0, filled in by the game's own server code at 032bce8c):
# varint attacker type | varint damage cause | f32 damage | f32 x y z of the attacker.
HURT_ON = os.environ.get("BEDROCK_HURT", "1") != "0"
MAX_HP = 20.0
STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "player_state.json")
LIFE = Mine("LIFE", {"hp": MAX_HP, "hit": 0.0, "regen": 0.0, "out": None, "on": False, "eaten": 0.0, "poll": 0.0})      # on = the player is in the world
def read_state():
    """player_state.json: health, and eaten = total healing from food so far (the web backend adds to it when you eat)"""
    try: d = json.load(open(CUR.state)); return float(d["health"]), float(d.get("eaten", 0))
    except (OSError, ValueError, KeyError): return None
def adopt_state():
    d = read_state()
    if d: LIFE["hp"] = min(MAX_HP, d[0]) if d[0] > 1 else MAX_HP; LIFE["eaten"] = d[1]
adopt_state()
def pk_health(): return b"\x1d" + wr_varint(1) + wr_varint(1) + struct.pack("<4f", 0.0, MAX_HP, LIFE["hp"], MAX_HP) + wr_string("minecraft:health")
def set_health(hp):
    LIFE["hp"] = max(1.0, min(MAX_HP, hp)); send_game(pk_health()); save_health()      # never 0: 0 health is not handled yet
def save_health():
    try:
        with open(str(CUR.state) + ".tmp", "w") as fh: json.dump({"health": LIFE["hp"], "eaten": LIFE["eaten"]}, fh)
        os.replace(str(CUR.state) + ".tmp", CUR.state)
    except OSError as e: log(f"   health not saved: {e!r}")
def end_knockout():
    """left the plate while knocked out: the 4 s never finish, so save full health instead of the 1 health of the knockout"""
    if LIFE["out"]: LIFE["out"] = None; LIFE["hp"] = MAX_HP; save_health(); log("   left while knocked out: saved with full health")
DEATH_SCREEN = os.environ.get("BEDROCK_DEATH", "1") != "0"      # 0 health ends the visit with the game's own death screen (0x93 reason 2); BEDROCK_DEATH=0 = old 4 s knockout
HEALTH_TEST = os.environ.get("BEDROCK_HEALTH_TEST") == "1"      # bar test: 20, 15, 10, 5 health, 4 s each, over and over; mobs cannot hurt you
HTEST = Mine("HTEST", {"next": 0.0, "i": 0})
def health_test(now):
    if now < HTEST["next"]: return
    hp = (20, 15, 10, 5)[HTEST["i"] % 4]; HTEST["i"] += 1; HTEST["next"] = now + 4
    log(f"   HEALTH TEST: bar should now show {hp} of 20"); LIFE["hp"] = float(hp); send_game(pk_health())      # not saved
def hurt_player(kind, dmg, pos, cause):
    now = time.time()
    if HEALTH_TEST or not HURT_ON or LIFE["out"] or now - LIFE["hit"] < 0.5: return
    e = MODS.fire("player_hurt", player=MODS.player(), damage=dmg, by=kind, pos=pos)
    if e.cancelled or e.damage <= 0: return
    dmg = e.damage; LIFE["hit"] = now; left = LIFE["hp"] - dmg
    log(f"   PLAYER hit for {dmg} by mob type {kind}, {max(left, 0):.0f} health left")
    send_game(wr_varint(0x90) + wr_varint_s(kind) + wr_varint_s(cause) + struct.pack("<4f", dmg, *pos)); set_health(left)
    if left <= 0: MODS.fire("player_death", player=MODS.player(), by=kind)
    if left <= 0 and DEATH_SCREEN: LIFE["out"] = now + 4; log("   PLAYER died -> death screen, back to the map"); journal.log("PlayerDied"); adventure_over(); start_leaving(2); return
    if left <= 0: LIFE["out"] = now + 4; MOBS.calm = now + 20; log("   PLAYER knocked out: health comes back in 4 s, hostile mobs leave you alone for 20 s")
def adventure_over():
    """died in an adventure: nothing is lost, but the place is gone"""
    if CUR.guest or not getattr(WORLD, "adv", None): return
    try: import adventures; adventures.end("died"); log("   ADVENTURE over, it leaves the map")
    except Exception as ex: log(f"   adventure not ended: {ex!r}")
def life_tick():
    now = time.time()
    if not LIFE["on"]: return
    if HEALTH_TEST: return health_test(now)
    if now - LIFE["poll"] > 0.5:
        LIFE["poll"] = now; d = read_state()
        if d and d[1] != LIFE["eaten"]:
            heal = d[1] - LIFE["eaten"]; LIFE["eaten"] = d[1]; log(f"   PLAYER ate something: +{heal:.0f} health"); set_health(LIFE["hp"] + heal)
            try: send_game(pk_genoa_inventory())
            except Exception as e: log(f"   inventory not sent: {e!r}")
    if LIFE["out"]:
        if now >= LIFE["out"]: LIFE["out"] = None; set_health(MAX_HP)
    elif LIFE["hp"] < MAX_HP and now - LIFE["hit"] > 10 and now >= LIFE["regen"]: LIFE["regen"] = now + 15; set_health(LIFE["hp"] + 1)   # slow; food is the real way to heal

def load_plate():
    global WORLD
    if CUR.guest: LIFE["on"] = False; LIFE["out"] = None; LEAVE["at"] = None; adopt_state(); return                       # a guest comes into the world that is there
    for p in [p for p in PLAYERS if p.guest]: as_player(p, drop_guest, "the host opened a plate anew")
    LIFE["on"] = False; LIFE["out"] = None; LEAVE["at"] = None; adopt_state(); drops_flush()
    if LAYERTEST or not TERRAIN: return
    if WORLD.save_file: WORLD.flush_edits()
    e = plates.active(); size = int(e["size"]); terrain.DIM = e["type"]
    w = terrain.World(int(e["seed"]), (-(size // 2), -(size // 2), size), PLATE_Y, RULER, HM_FULL)
    w.style = e.get("style", "mixed") if e.get("gen") == 2 and e["type"] == "overworld" else None
    w.adv = e.get("adv"); w.load_edits(plates.save_path(e)); WORLD = w
    if w.adv and not os.path.exists(os.path.splitext(plates.save_path(e))[0] + ".mobs.json"):                  # first visit: the guards go into the mob file, the mob code takes them from there
        import advgen; g = advgen.of(w).guards(w.get_block); json.dump(g, open(os.path.splitext(plates.save_path(e))[0] + ".mobs.json", "w")); log(f"   ADVENTURE {w.adv['rarity']} {w.adv['kind']}: {len(g)} mobs")
    phys.clear(); falling.clear(); liq_q.clear(); liq_dirty.clear(); MOBS.open(e["type"], os.path.splitext(plates.save_path(e))[0] + ".mobs.json"); RS.load([(c, v[0]) for c, v in w.edits.items()])
    CHESTS.load(os.path.splitext(plates.save_path(e))[0] + ".chests.json"); w.actors = containers.BLOCK_ACTOR
    if w.style:                                                          # dungeon chests are filled once, the first time the plate is opened
        import worldgen2
        filled = worldgen2.of(w).fill() if w.adv else None
        for cell in worldgen2.of(w).loot_cells():
            if cell not in CHESTS.data and cell not in w.edits: CHESTS.data[cell] = filled[cell] if filled else worldgen2.loot(w.seed, cell); CHESTS.save(); log(f"   DUNGEON chest filled at {cell}")
    MODS.fire("plate_open")
    log(f"   PLATE {e['key']}: {size}x{size} {e['type']} seed {e['seed']}, {len(w.edits)} saved block changes")

def _autosave():
    while True:
        time.sleep(1)
        try: WORLD.flush_edits(); stats.flush()
        except Exception as ex: log(f"   plate save failed: {ex!r}")
threading.Thread(target=_autosave, daemon=True).start()

def in_plate(x, y, z):
    pl = WORLD.plate
    if y < WORLD.y0 or y >= terrain.H: return False
    if not pl: return True
    px, pz, ps = pl
    return px <= x < px + ps and pz <= z < pz + ps

def change_dimension(name):
    """ChangeDimension (0x3d): varint dimension, vec3 position, bool respawn; then the chunks of the new terrain."""
    log(f"   >> DIMENSION TEST: switching to {name} (dimension {DIMS[name]})")
    terrain.DIM = name
    WORLD.chunks.clear()
    send_game(b"\x3d" + wr_varint_s(DIMS[name]) + f32(0.5) + f32(5.0) + f32(0.5) + boolb(0))
    r = max(1, min(SERVER_RADIUS, 3))
    send_game(pk_chunk_publisher(0, 5, 0, r * 16))
    chunks = [pk_full_chunk(cx, cz, WORLD.payload(cx, cz)) for cz in range(-r, r + 1) for cx in range(-r, r + 1)]
    for i in range(0, len(chunks), 2): send_game(*chunks[i:i+2])
    send_game(pk_play_status(3))

def resend_chunk(x, z):
    send_game(pk_full_chunk(x >> 4, z >> 4, WORLD.payload(x >> 4, z >> 4))); send_extra(send_game, (x >> 4, z >> 4))
def send_extra(send, chunk=None, again=(0.6, 2.5)):
    """the blocks a chunk cannot hold, right after it and once more a little later (the game may still be busy unpacking the chunk)"""
    def go():
        l = [pk_update_block(*p, rid_map[k][0]) for p, v in list(WORLD.extra.items()) if (chunk is None or (p[0] >> 4, p[2] >> 4) == chunk) and (k := f"{v[0]}:{v[1]}") in rid_map]
        for i in range(0, len(l), 100): send(*l[i:i + 100])
    if not WORLD.extra: return
    go()
    for t in again: later(t, go)

BUILD_OUTSIDE = os.environ.get("BEDROCK_BUILD_OUTSIDE", "0") == "1"   # 1 = allow placing blocks outside the plate box (floating, in the loaded area)
FAST = os.environ.get("BEDROCK_FAST", "1") != "0"               # place = tiny UpdateBlock packet (needs the client's runtime id, learnt from taps) instead of resending the whole chunk
def pk_update_block(x, y, z, rid, flags=3, layer=0):
    return b"\x15" + wr_varint_s(x) + wr_varint(y) + wr_varint_s(z) + wr_varint(rid) + wr_varint(flags) + wr_varint(layer)

AIR_CANDS = [int(t) for t in os.environ.get("BEDROCK_AIR_CANDS", "").replace(" ", "").split(",") if t]   # e.g. 18,100,204: cycled per removal
air_n = [0]
AIR_RID = int(os.environ.get("BEDROCK_AIR_RID", "176")) or None       # CONFIRMED 9 Dec 2026: runtime id 176 = air (empty, taps go through, blocks can be placed into it). BEDROCK_AIR_RID=0 -> old chunk-resend removal     # client runtime id of air (unknown yet; guess for testing: 134). Without it, removals resend the chunk.

def send_block(x, y, z, bid, meta=0):
    """tell the client about one block change, as cheaply as we can (a variant block whose runtime id we have not learnt yet -> whole chunk)"""
    rid = AIR_RID if bid == 0 else ((rid_map.get(f"{bid}:{meta}") or ([] if meta else rid_map.get(f"{bid}:0")) or [None])[0])
    if bid == 0 and AIR_CANDS:                                           # AIR TEST: every removed block uses the next candidate id, logged so you can tell which hole is which
        rid = AIR_CANDS[air_n[0] % len(AIR_CANDS)]; air_n[0] += 1
        log(f"   AIRTEST removal #{air_n[0]} at ({x},{y},{z}) uses air candidate rid {rid}")
    if FAST and rid:
        send_game(pk_update_block(x, y, z, rid)); return "UpdateBlock"
    if bid > 255: log(f"   block {bid}:{meta} has no number (client_ids.json), only a stand-in is shown")
    resend_chunk(x, z); return "chunk resend"

RESYNC_INV = Mine("RESYNC_INV", [0.0])
def resync_target(ev, why=""):
    """the client places a held block locally the moment you tap; if the server does NOT place it (hold, drag, refused) send the real block back so no ghost block stays on the client"""
    try:
        hb = ev.get("held", 0)
        hb = newblocks.block(hb)
        if not hb or hb == 58: return
        dx, dy, dz = FACE_OFF.get(ev["face"], (0, 1, 0)); tx, ty, tz = ev["x"] + dx, ev["y"] + dy, ev["z"] + dz
        if not (WORLD.y0 <= ty < terrain.H): return
        send_block(tx, ty, tz, WORLD.get_block(tx, ty, tz))
        now = time.time()
        if now - RESYNC_INV[0] > 0.25: RESYNC_INV[0] = now; send_game(pk_genoa_inventory())     # the client also takes a block out of its own hotbar when it predicts a placement: hand it the real count back
        log(f"   RESYNC ({tx},{ty},{tz}) -> server block {WORLD.get_block(tx, ty, tz)} {why}")
    except Exception as e: log(f"   resync failed: {e!r}")

def can_edit(x, y, z):
    return in_plate(x, y, z) or (BUILD_OUTSIDE and WORLD.y0 <= y < terrain.H and abs(x >> 4) <= SERVER_RADIUS and abs(z >> 4) <= SERVER_RADIUS)

LAST_META = [0]
def edit_block(x, y, z, bid, meta=0, physics=True, particles=True):
    inside = in_plate(x, y, z)
    if not inside and not (BUILD_OUTSIDE and WORLD.y0 <= y < terrain.H and abs(x >> 4) <= SERVER_RADIUS and abs(z >> 4) <= SERVER_RADIUS):
        log(f"   edit ({x},{y},{z}) outside the plate -> ignored (BEDROCK_BUILD_OUTSIDE=1 allows it)"); return
    old = WORLD.get_block(x, y, z)
    if bid == 0: LAST_META[0] = get_meta(x, y, z)                              # give_drop() needs the meta of the block that was just removed (wool colour, log type...)
    if PARTICLES and particles and bid == 0 and old != 0:                      # any removal (break, plant losing its ground) shows the destroy particles
        orid = (rid_map.get(f"{old}:0") or [None])[0]
        if orid: send_game(pk_level_event(2001, x + 0.5, y + 0.5, z + 0.5, orid))              # PARTICLES_DESTROY_BLOCK
    old_meta = get_meta(x, y, z)
    WORLD.set_block(x, y, z, bid, meta)
    how = send_block(x, y, z, bid, meta); RS.changed((x, y, z), bid)
    if old in containers.ALL and bid != old: CHESTS.broken((x, y, z), old)
    if old in interact.DOORS and bid == 0:                                     # the other half goes too
        oy = y - 1 if old_meta & 8 else y + 1
        if WORLD.get_block(x, oy, z) == old: WORLD.set_block(x, oy, z, 0, 0); send_block(x, oy, z, 0); RS.changed((x, oy, z), 0)
    log(f"   EDIT set ({x},{y},{z}) = legacy {bid}:{meta} via {how}")
    if physics: phys_schedule(x, y, z)

HELD = Mine("HELD", {"block": None, "slot": None, "aux": 0})      # legacy block id of the hotbar item the player last selected (None = use BEDROCK_PLACE_ID)

STATS = Mine("STATS", {"animate": 0})
HUD_RESELECT = os.environ.get("BEDROCK_HUD_RESELECT", "0") == "1"      # after the interact button deselects the hotbar, send the client a MobEquipment for the held block slot so the highlight returns
HUD_RESELECT_DELAY = float(os.environ.get("BEDROCK_HUD_RESELECT_DELAY", "0.15"))
def hud_reselect():
    try:
        s, bid = HELD.get("slot"), HELD.get("block")
        if s is None or not bid: return
        sv = json.load(open(CUR.save, encoding="utf-8")); hb = sv.get("hotbar", [])
        cnt = hb[s]["count"] if s < len(hb) and hb[s] else 1
        pkt = b"\x1f" + wr_varint(1) + wr_varint(zz32(newblocks.item(bid))) + wr_varint(zz32(cnt & 0xff)) + b"\x00\x00\x00\x00" + bytes([s, s, 0])
        send_game(pkt); log(f"   HUD: re-selected hotbar slot {s} (block {bid}) so it stays highlighted in interact mode")
    except Exception as e: log(f"   hud_reselect failed: {e!r}")
def handle_equip(pkt):
    """MobEquipment: window 0 = a hotbar slot was selected, window 125 (0x7d) = the client's own pickup/interact/punch tool item (2258/2259/2261)"""
    try:
        _, i = rd_varint(pkt, 1); iid, i = rd_varint(pkt, i); iid = zz_dec(iid)
        win = pkt[-1]; cnt = zz_dec(rd_varint(pkt, i)[0]) & 255 if iid else 0
        if win == 0x7d:
            log(f"   HUD tool item {iid} equipped ({ {2258: 'pickup', 2259: 'interact', 2261: 'punch'}.get(iid, '?') } mode)")
            if iid == 2259 and HUD_RESELECT and HELD["block"] and HELD["slot"] is not None:
                later(HUD_RESELECT_DELAY, hud_reselect)      # 13 Dec: put the highlight back on the held block slot
            return
        if win == 0: HELD["iid"] = iid
        eaten = (iid, cnt, pkt[-2]) if win == 0 else None        # iid 0, count 0 = that was the last one
        if ITEMFX == "hand" and win == 0 and iid: hand_echo(iid, pkt[-2])
        if newblocks.block(iid) not in (0, 58): iid = HELD["block"] = newblocks.block(iid); HELD["slot"] = pkt[-2]; log(f"   hotbar: selected block item {iid} -> will place legacy block {iid}")
        else:
            HELD["block"] = None; HELD["slot"] = pkt[-2]      # 11 Dec: a tool/food/empty slot is selected -> interact taps place nothing
            if iid: log(f"   hotbar: selected item {iid} (not a block) -> nothing to place")
        if eaten: check_eaten(*eaten)
    except Exception as e: log(f"   cannot decode MobEquipment: {e!r}")

def handle_tap(pkt):
    try:
        i = 1
        t, i = rd_varint(pkt, i)                    # transaction type (2 = UseItem)
        n, i = rd_varint(pkt, i)                    # inventory action count
        if t == 3: MOBS.actor_tap(pkt, i); return
        if t == 4: return                            # item released (stopped chewing, let go of a bow)
        if t == 1: return                            # empty "normal" transaction, nothing to do
        if t == 0: log(f"   inventory sync from client ({n} actions) - not a tap"); return    # type 0 = the client reporting its own hotbar changes
        for _k in range(n if t == 2 else 0):        # 13 Dec: a held BLOCK tap carries the client's own inventory change first: sourceType, windowId, slot, old item, new item
            _st, i = rd_varint(pkt, i); _w, i = rd_varint(pkt, i); _sl, i = rd_varint(pkt, i)
            for _it in (0, 1):
                _id, i = rd_varint(pkt, i); _id = zz_dec(_id)
                if _id != 0: _c, i = rd_varint(pkt, i); i += 4
            log(f"   (client inventory action: source {_st} window {_w} slot {_sl})")
        a, i = rd_varint(pkt, i)                    # use-item action type (0 click block, 1 click air, 2 break block)
        extra, i = rd_varint(pkt, i)                # one more varint in this build (always 0 so far)
        x, i = rd_varint(pkt, i); x = zz_dec(x)
        y, i = rd_varint(pkt, i)
        z, i = rd_varint(pkt, i); z = zz_dec(z)
        face, i = rd_varint(pkt, i); face = zz_dec(face)
        slot, i = rd_varint(pkt, i); slot = zz_dec(slot)
        held, i = rd_varint(pkt, i); held = zz_dec(held)
        held_rest = ""; held_aux = 0
        if held != 0:
            try: _v, _ = rd_varint(pkt, i); held_aux = (zz_dec(_v) >> 8) & 0xffff      # item stack after its id: zigzag(aux << 8 | count)
            except Exception: held_aux = 0
            # item stack after its id = count (zigzag varint, 2 bytes from 64 up) + 4 more bytes (seen: 02 00 00 00 00 / 58 00 00 00 00).
            # Instead of trusting that, find where the 6 floats start: after them only the runtime-id varint (1-3 bytes) is left and the floats must look sane.
            for k in range(2, 16):
                j = i + k; rest = len(pkt) - j - 24
                if rest < 1 or rest > 3: continue
                try: f = struct.unpack("<6f", pkt[j:j+24])
                except Exception: continue
                if all(abs(v) < 2000 for v in f) and 0 <= f[1] < 400 and (pkt[-1] & 0x80) == 0: i = j; break
            else: raise ValueError("held item stack not understood: " + hx(pkt[i:], 40))
            if newblocks.block(held) not in (0, 58): HELD["block"] = newblocks.block(held)        # a block item in the hotbar: remember it for placing (58 = crafting table crashes the client)
        if True:
            fl = struct.unpack("<6f", pkt[i:i+24]); i += 24; HELD["high"] = fl[4] - math.floor(fl[4]) > 0.5
            rid, i = rd_varint(pkt, i)
            cur = WORLD.get_block(x, y, z)
            key = f"{cur}:{get_meta(x, y, z)}"
            if not LAYERTEST: rid_map.setdefault(key, [])
            if not (RIDTEST or LAYERTEST) and a == 0 and rid > 0 and rid not in rid_map[key]: rid_map[key].append(rid); json.dump(rid_map, open(RID_FILE, "w"))
            log(f"   TAP type={t} n={n} action={a} extra={extra} block=({x},{y},{z}) face={face} slot={slot} held={held} player=({fl[0]:.2f},{fl[1]:.2f},{fl[2]:.2f}) click=({fl[3]:.2f},{fl[4]:.2f},{fl[5]:.2f}) runtimeId={rid} (legacy block there: {cur})")
            HELD["tgt"] = (x + 0.5, y + 0.5, z + 0.5)
            if t == 2 and a == 0: input_event({"t": time.time(), "x": x, "y": y, "z": z, "face": face, "cur": cur, "rid": rid, "held": held, "aux": held_aux})
            elif t == 2 and a == 2 and not LAYERTEST: do_break(x, y, z, held)
            return
        log(f"   TAP type={t} n={n} action={a} extra={extra} block=({x},{y},{z}) face={face} slot={slot} held={held}{held_rest}")
    except Exception as e:
        log(f"   cannot decode InventoryTransaction: {e!r} {hx(pkt, 64)}")



# ---------- block rules: hardness, break timer with crack animation, gravity ----------
# vanilla hardness (seconds-ish, multiplied below). Unknown ids use DEFAULT_HARD.
HARD = {1: 1.5, 2: 0.6, 3: 0.5, 4: 2.0, 5: 2.0, 7: -1, 9: -1, 12: 0.5, 13: 0.6, 14: 3.0, 15: 3.0, 16: 3.0, 17: 2.0, 18: 0.2, 20: 0.3, 21: 3.0, 24: 0.8,
        31: 0.0, 37: 0.0, 38: 0.0, 41: 3.0, 42: 5.0, 45: 2.0, 49: 50.0, 56: 3.0, 57: 5.0, 73: 3.0, 79: 0.5, 82: 0.6, 87: 0.4, 133: 5.0, 152: 5.0, 173: 5.0, 22: 3.0}
HARD.update({83: 0.0, 106: 0.2, 111: 0.0, 175: 0.0})
NEEDS_TOOL = {1, 4, 14, 15, 16, 21, 22, 24, 41, 42, 45, 49, 56, 57, 73, 87, 133, 152, 173}     # stone-like: much slower without a pickaxe
DEFAULT_HARD = 1.5
BREAK_SCALE = float(os.environ.get("BEDROCK_BREAK_SCALE", "1.0"))   # 1.0 = vanilla by-hand times; lower = faster
BREAK_MAX = float(os.environ.get("BEDROCK_BREAK_MAX", "12.0"))       # cap in seconds until tools exist
PLANTS = {6, 31, 32, 37, 38, 39, 40, 83, 175} | newblocks.PLANTS
FALLING = {12, 13}

def break_seconds(bid, tool=None):
    h = HARD.get(bid, DEFAULT_HARD)
    if h < 0: return None                                           # unbreakable
    t = h * (5.0 if bid in NEEDS_TOOL else 1.5) * BREAK_SCALE
    return min(t, BREAK_MAX)

def pk_level_event(ev, x, y, z, data):
    return b"\x19" + wr_varint_s(ev) + struct.pack("<3f", x, y, z) + wr_varint_s(data)
brk = Mine("brk", {"cur": None})

CRACKS = os.environ.get("BEDROCK_CRACKS", "1") != "0"        # 0 = send no LevelEvent 3600/3601/3602 (sound A/B test)
PARTICLES = os.environ.get("BEDROCK_PARTICLES", "1") != "0"  # 0 = send no LevelEvent 2001 destroy particles (sound A/B test)
CRACK_MODE = os.environ.get("BEDROCK_CRACK_MODE", "staged")   # update = old behaviour (3602 sent with progress, the client reads it as a SPEED) | start_only = one 3600 with rate 65535/ticks, no 3602 (client animates itself)
def crack_start(x, y, z, dur):
    if not CRACKS: return
    ticks = max(1, int(dur * 20))
    log(f"   CRACK 3600 start ({x},{y},{z}) {dur:.2f}s = {ticks} ticks, rate data {65535 // ticks} mode={CRACK_MODE}")
    send_game(pk_level_event(3600, x + 0.5, y + 0.5, z + 0.5, 65535 // ticks))          # START_BLOCK_CRACKING
def crack_progress(x, y, z, frac):
    if not CRACKS or CRACK_MODE in ("start_only", "staged"): return
    send_game(pk_level_event(3602, x + 0.5, y + 0.5, z + 0.5, int(max(0.0, min(1.0, frac)) * 65535)))   # UPDATE_BLOCK_CRACKING: client only draws cracks from this
def crack_stop(x, y, z):
    if not CRACKS: return
    send_game(pk_level_event(3601, x + 0.5, y + 0.5, z + 0.5, 0))                       # STOP_BLOCK_CRACKING

def crack_rate(delta, secs):
    """client crack speed data: progress per second = 20 * data / 65535 -> data that advances the crack by `delta` (0..1) over `secs`"""
    return int(max(0, min(65535, 65535.0 * delta / (20.0 * max(0.05, secs)))))
def crack_stage(pos, delta, secs, stamp):
    """staged crack: advance one stage per hit, then freeze (rate 0) when no newer hit arrived after the expected gap"""
    if not CRACKS: return
    x, y, z = pos
    if delta is not None: send_game(pk_level_event(3602, x + 0.5, y + 0.5, z + 0.5, crack_rate(delta, secs)))
    def freeze():
        if hit["pos"] == pos and hit["last"] == stamp:
            send_game(pk_level_event(3602, x + 0.5, y + 0.5, z + 0.5, 0))
    later(secs, freeze)

def start_break(ev):
    x, y, z = ev["x"], ev["y"], ev["z"]
    bid = WORLD.get_block(x, y, z)
    if bid == 0: log("   nothing to break (air)"); return
    dur = break_seconds(bid)
    if dur is None or y == WORLD.y0 or not in_plate(x, y, z): log(f"   block {bid} at ({x},{y},{z}) cannot be broken"); return
    dur = max(0.25, dur - 0.4)                                  # the hold was already recognised ~0.4 s after the finger went down
    brk["cur"] = {"pos": (x, y, z), "id": bid, "start": time.time(), "dur": dur, "last": time.time(), "prog": time.time()}
    log(f"   BREAK start ({x},{y},{z}) block {bid}: {dur:.2f}s")
    crack_start(x, y, z, dur)
    crack_progress(x, y, z, 0.02)

def break_stop(reason):
    c = brk["cur"]
    if c: brk["cur"] = None; crack_stop(*c["pos"]); log(f"   BREAK stopped ({reason}) at {c['pos']}")

def break_finish():
    c = brk["cur"]; brk["cur"] = None
    x, y, z = c["pos"]
    if not mods_break(x, y, z, c["id"], 0): crack_stop(x, y, z); return
    log(f"   BREAK done ({x},{y},{z}) block {c['id']}")
    edit_block(x, y, z, 0)                                       # particles + UpdateBlock first, then the cracks are cleared
    crack_stop(x, y, z)
    give_drop(c["id"], 0)

phys = []            # (due time, x, y, z): re-check this cell
PHYS_DELAY = 0.10    # real game: sand/gravel schedule a tick 2 game ticks (0.1 s) after a neighbour update
def phys_schedule(x, y, z):
    t = time.time() + PHYS_DELAY
    for dx, dy, dz in ((0, 0, 0), (0, 1, 0), (0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
        phys.append((t, x + dx, y + dy, z + dz))

# Falling blocks are entities like in the real game (FallingBlockEntity): the block leaves its cell at once, then
# every game tick (0.05 s)  v = (v - 0.04) * 0.98 ; y += v.  It lands on the first solid block, replacing plants on the way.
FALL_VISUAL = os.environ.get("BEDROCK_FALL_VISUAL", "0") == "1"   # 1 = also draw the block in every cell it passes (leaves stale blocks on the client, off by default)
falling = []         # {"x","z","y"(float, bottom),"v","b","cell","next"}
def passable(b): return b == 0 or b in PLANTS
# ---------- falling block as a real entity (BEDROCK_FALL_ENTITY=1, default) ----------
# Packet layouts read from the client (libgenoa 0.33.0):
#   AddActor (0x0d, read 0334ceb8): varint64 uniqueId | uvarint64 runtimeId | string identifier | f32 x y z | f32 motion x y z | f32 pitch yaw headYaw
#                                   | uvarint attributeCount (0) | metadata: uvarint count, each uvarint key, uvarint type (0 byte,1 short,2 varint,3 float,4 string), value | uvarint linkCount (0)
#   MoveActorAbsolute (0x12): uvarint64 runtimeId | byte flags (1 = on ground, 2 = teleport) | f32 x y z | byte pitch, yaw, headYaw
#   RemoveActor (0x0e): varint64 uniqueId
# The falling block's block is metadata key 2 (VARIANT, int) = block runtime id. FallingBlockRenderer exists in the client.
FALL_ENTITY = os.environ.get("BEDROCK_FALL_ENTITY", "1") != "0"
ent_next = [5000]
def pk_add_falling_block(eid, x, y, z, rid):
    b = b"\x0d" + wr_varint64_s(eid) + wr_varint(eid) + wr_string("minecraft:falling_block")
    b += f32(x) + f32(y) + f32(z) + f32(0) + f32(0) + f32(0) + f32(0) + f32(0) + f32(0)
    b += wr_varint(0)                                                    # attributes
    b += wr_varint(1) + wr_varint(2) + wr_varint(2) + wr_varint_s(rid)   # metadata: VARIANT (key 2), type int (2) = block runtime id
    b += wr_varint(0)                                                    # links
    return b
def pk_move_actor(eid, x, y, z, ground=False):
    return b"\x12" + wr_varint(eid) + bytes([1 if ground else 0]) + f32(x) + f32(y) + f32(z) + b"\x00\x00\x00"
def pk_remove_actor(eid): return b"\x0e" + wr_varint64_s(eid)

def spawn_fall(x, y, z, b):
    _m = get_meta(x, y, z)
    edit_block(x, y, z, 0, physics=False, particles=False)
    falling.append({"x": x, "z": z, "y": float(y), "v": 0.0, "b": b, "m": _m, "cell": y, "next": time.time() + 0.05})
    rid_b = (rid_map.get(f"{b}:0") or [None])[0]
    if FALL_ENTITY and rid_b:
        eid = ent_next[0]; ent_next[0] += 1; falling[-1]["ent"] = eid
        send_game(pk_add_falling_block(eid, x + 0.5, float(y), z + 0.5, rid_b))
        log(f"   PHYSICS entity {eid} (minecraft:falling_block, block rid {rid_b}) added at ({x},{y},{z})")
    elif FALL_ENTITY: log(f"   PHYSICS no runtime id known for block {b} -> falls without animation")
    if FALL_VISUAL: send_block(x, y, z, b)                   # visual: the moving block starts where it was
    log(f"   PHYSICS block {b} starts falling at ({x},{y},{z})")
    phys_schedule(x, y, z)                                   # whatever was on top of it follows

def is_falling_cell(x, y, z):
    return any(e["x"] == x and e["z"] == z and e["cell"] == y for e in falling)

def fall_run():
    if not falling: return
    now = time.time()
    for e in list(falling):
        n = 0
        while e in falling and now >= e["next"] and n < 6:
            n += 1; e["next"] += 0.05
            e["v"] = (e["v"] - 0.04) * 0.98
            ny = e["y"] + e["v"]; c = int(math.floor(ny + 1e-6)); x, z, old = e["x"], e["z"], e["cell"]
            land = None; k = old
            while k > c:
                below = k - 1
                if below < WORLD.y0 or not passable(WORLD.get_block(x, below, z)): land = k; break
                k -= 1
            if land is None and c < WORLD.y0: land = WORLD.y0 + 1
            if land is None:
                e["y"] = ny
                if c != old:
                    if FALL_VISUAL: send_block(x, old, z, WORLD.get_block(x, old, z))      # restore the real block in the cell it left
                    e["cell"] = c
                    if FALL_VISUAL: send_block(x, c, z, e["b"])
                    if passable(WORLD.get_block(x, c, z)) and WORLD.get_block(x, c, z) != 0:
                        WORLD.set_block(x, c, z, 0)                       # crushed a plant on the way
            else:
                if FALL_VISUAL: send_block(x, old, z, WORLD.get_block(x, old, z))
                falling.remove(e)
                if e.get("ent"): send_game(pk_move_actor(e["ent"], x + 0.5, float(land), z + 0.5, True), pk_remove_actor(e["ent"]))
                log(f"   PHYSICS block {e['b']} landed at ({x},{land},{z})")
                edit_block(x, land, z, e["b"], e.get("m", 0))
        if n and e in falling and e.get("ent"):
            send_game(pk_move_actor(e["ent"], e["x"] + 0.5, e["y"], e["z"] + 0.5))

# ---------- liquids (water 8/9, lava 10/11) ----------
# legacy ids: 9 / 11 = source (level 0), 8 / 10 = flowing, data 1..7 = how far from a source, data +8 = falling column.
# Rules (simplified vanilla): flowing liquid needs a feeder (a source / lower level next to it, or liquid above) or it drains away;
# a liquid falls straight down into open space, spreads sideways only when it is resting on something (water up to 7 cells, lava 3);
# water touching lava turns lava source -> obsidian, flowing lava -> cobblestone; lava flowing next to water becomes cobblestone.
LIQUIDS = os.environ.get("BEDROCK_LIQUIDS", "1") != "0"
WATER_DELAY = float(os.environ.get("BEDROCK_WATER_DELAY", "0.25"))   # vanilla: 5 game ticks
LAVA_DELAY = float(os.environ.get("BEDROCK_LAVA_DELAY", "1.5"))      # vanilla overworld: 30 game ticks
LIQ_MAX = {"w": 7, "l": 3}
liq_q = {}           # (x,y,z) -> due time
liq_dirty = set()    # chunks to resend after this tick
def liq_kind(b): return "w" if b in (8, 9) else ("l" if b in (10, 11) else None)
def get_meta(x, y, z):
    if not 0 <= y < terrain.H: return 0
    return WORLD.get_meta(x, y, z)
def liq_sched(x, y, z, kind=None):
    k = kind or liq_kind(WORLD.get_block(x, y, z))
    if k is None: return
    t = time.time() + (WATER_DELAY if k == "w" else LAVA_DELAY)
    liq_q.setdefault((x, y, z), t)
def liq_set(x, y, z, bid, meta=0):
    if not in_plate(x, y, z) and bid != 0: return                    # liquids (and the stone they turn into) stay inside the plate
    WORLD.set_block(x, y, z, bid, meta); liq_dirty.add((x >> 4, z >> 4))
    for dx, dy, dz in ((0, 0, 0), (0, 1, 0), (0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
        liq_sched(x + dx, y + dy, z + dz)
def liq_open(b): return b == 0 or b in PLANTS
def liq_ok(x, y, z): return in_plate(x, y, z) and liq_open(WORLD.get_block(x, y, z))
def liq_touch(x, y, z, k):
    """a liquid of kind k is about to occupy (x,y,z): lava/water contact turns things into stone. Returns False if the cell turned to stone instead."""
    for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, 1, 0), (0, -1, 0)):
        nb = WORLD.get_block(x + dx, y + dy, z + dz)
        if k == "w" and liq_kind(nb) == "l":
            liq_set(x + dx, y + dy, z + dz, 49 if nb == 11 else 4); log(f"   LIQUID water meets lava at ({x+dx},{y+dy},{z+dz}) -> {'obsidian' if nb == 11 else 'cobblestone'}")
        elif k == "l" and liq_kind(nb) == "w" and dy != 1:
            liq_set(x, y, z, 4); log(f"   LIQUID lava meets water at ({x},{y},{z}) -> cobblestone"); return False
    return True
def liq_tick(x, y, z):
    b = WORLD.get_block(x, y, z); k = liq_kind(b)
    if k is None or not in_plate(x, y, z): return
    src = b in (9, 11); m = get_meta(x, y, z); lvl = 0 if src else (m & 7); mx = LIQ_MAX[k]
    ident = 9 if k == "w" else 11; flow = 8 if k == "w" else 10
    below = WORLD.get_block(x, y - 1, z) if y - 1 >= WORLD.y0 else 7
    if not src:
        above = liq_kind(WORLD.get_block(x, y + 1, z)) == k
        best = None
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = x + dx, z + dz; nb = WORLD.get_block(nx, y, nz)
            if liq_kind(nb) != k: continue
            if nb == ident: l = 0
            else:
                nm = get_meta(nx, y, nz); l = nm & 7
                if nm & 8 and liq_open(WORLD.get_block(nx, y - 1, nz)): continue      # a falling column that has no floor yet feeds nobody
            if l < mx and (best is None or l < best): best = l
        if above: want = 8
        elif best is not None: want = best + 1
        else:
            liq_set(x, y, z, 0); return
        if want != m: liq_set(x, y, z, flow, want); m = want; lvl = want & 7
    if y - 1 >= WORLD.y0 and liq_open(below) and in_plate(x, y - 1, z):
        if liq_touch(x, y - 1, z, k): liq_set(x, y - 1, z, flow, 8)
        return
    if lvl >= mx and not (m & 8): return
    nl = lvl + 1
    if nl > mx: return
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, nz = x + dx, z + dz; nb = WORLD.get_block(nx, y, nz)
        if liq_open(nb) and in_plate(nx, y, nz):
            if liq_touch(nx, y, nz, k): liq_set(nx, y, nz, flow, nl)
        elif nb == flow and (get_meta(nx, y, nz) & 7) > nl and not get_meta(nx, y, nz) & 8: liq_set(nx, y, nz, flow, nl)
def liq_run():
    if not liq_q: return
    now = time.time(); due = [c for c, t in liq_q.items() if t <= now][:120]
    for c in due: liq_q.pop(c, None); liq_tick(*c)
    if liq_dirty:
        for cx, cz in list(liq_dirty): resend_chunk(cx * 16, cz * 16)
        liq_dirty.clear()

def phys_run():
    if LIQUIDS: liq_run()
    fall_run()
    now = time.time(); due = [p for p in phys if p[0] <= now]
    if not due: return
    phys[:] = [p for p in phys if p[0] > now]; seen = set()
    for _, x, y, z in due:
        if (x, y, z) in seen or not in_plate(x, y, z): continue
        seen.add((x, y, z)); b = WORLD.get_block(x, y, z)
        if LIQUIDS and liq_kind(b): liq_sched(x, y, z)
        if b in FALLING and y - 1 >= WORLD.y0 and passable(WORLD.get_block(x, y - 1, z)) and not is_falling_cell(x, y - 1, z):
            spawn_fall(x, y, z, b)
        elif b in PLANTS and WORLD.get_block(x, y - 1, z) == 0:
            log(f"   PHYSICS plant at ({x},{y},{z}) loses its ground"); edit_block(x, y, z, 0)

# ---------- input classification: tap / hold / spin ----------
# Observed (logs 9 Dec): the client sends an InventoryTransaction for EVERY touch contact, also while the finger drags to spin the plate or rests on it
# (auto-repeat every ~0.26 s while the finger is down). Spin = a burst of GenoaNetworkTransform (0x89) whose yaw changes. So: a transaction is only an action if
#   - no spin (yaw change) happened within SPIN_WINDOW before it / after it,
#   - it is isolated (a TAP -> BEDROCK_TAPMODE, default place), or it starts a HOLD of >= HOLD_N repeats on (about) the same block (-> BEDROCK_HOLDMODE, default break).
HOLDMODE = os.environ.get("BEDROCK_HOLDMODE", "break")
SPIN_WINDOW = float(os.environ.get("BEDROCK_SPIN_WINDOW", "0.35"))
CHAIN_GAP = float(os.environ.get("BEDROCK_CHAIN_GAP", "0.30"))     # transactions closer than this belong to the same touch
HOLD_N = int(os.environ.get("BEDROCK_HOLD_N", "3"))
HOLD_RADIUS = int(os.environ.get("BEDROCK_HOLD_RADIUS", "2"))      # blocks (per axis) the repeats may wander and still count as 'same spot'
inp = Mine("inp", {"burst": [], "spin_t": -99.0, "yaw": None, "held": False})

def note_transform(pkt):
    try:
        f = struct.unpack("<16f", pkt[3:67]); yaw = math.degrees(math.atan2(f[2], f[0]))
        if inp["yaw"] is not None:
            d = abs((yaw - inp["yaw"] + 180) % 360 - 180)
            if d > 0.3: inp["spin_t"] = time.time()
        inp["yaw"] = yaw
    except Exception: pass

# 11 Dec: in play mode the client sends ONE action=2 per hit and expects the SERVER to count the damage (it never runs its own crack timer).
# Held legacy ids -> (tool, tier). Hand / punch tool (2261) = no tool. Tier multiplier as in the efficiency table of the catalog.
TOOL_OF = {270: ("pickaxe", 2), 274: ("pickaxe", 4), 257: ("pickaxe", 6), 278: ("pickaxe", 8), 271: ("axe", 2), 275: ("axe", 4), 258: ("axe", 6), 279: ("axe", 8)}
AXE_BLOCKS = {5, 17, 47, 53, 54, 58, 64, 72, 85, 96, 107, 134, 135, 136, 162, 163, 164, 183, 184, 185, 186, 187}
SHOVEL_BLOCKS = {2, 3, 12, 13, 78, 80, 82, 88, 110, 198, 243}
import itemdefs
HIT_CAP = float(os.environ.get("BEDROCK_HIT_CAP", "1.0"))   # one hit never counts for more than this many seconds of progress; the block reset below is at 1.0 s, so 1.0 = progress follows real time (was 0.6, which made blocks break slower than the crack animation)
hit = Mine("hit", {"pos": None, "prog": 0.0, "last": 0.0, "gap": 0.55})      # gap = running average of the seconds between two hits (swing cadence), used to time the crack animation
FIRST_HIT_CREDIT = 0.35
def hit_seconds(bid, held):
    h = HARD.get(bid, DEFAULT_HARD)
    if h < 0: return None
    base = h * (5.0 if bid in NEEDS_TOOL else 1.5) * BREAK_SCALE
    tool, mult = TOOL_OF.get(held, (None, 1))
    if (tool == "pickaxe" and bid in NEEDS_TOOL) or (tool == "axe" and bid in AXE_BLOCKS) or (tool == "shovel" and bid in SHOVEL_BLOCKS): base /= mult
    return max(0.2, min(base, BREAK_MAX))
# ---------- block drops (11 Dec): a broken block adds its item to the player's total (player_save.json "owned"); the backpack list is owned - hotbar ----------
# legacy block id -> (catalog item name, needs a pickaxe). Blocks that are not in our catalog drop nothing.
DROPS = {1: ("cobblestone", True), 4: ("cobblestone", True), 2: ("dirt", False), 3: ("dirt", False), 5: ("planks", False), 12: ("sand", False), 13: ("gravel", False),
         17: ("log", False), 162: ("log", False), 58: ("crafting_table", False), 61: ("furnace", True), 62: ("furnace", True)}
import blockdefs
for _ids, _name, _kind, _h, _drop, _pick, _axe in blockdefs.BLOCKS:      # 13 Dec: one table for hardness / tool rules / drops (blockdefs.py)
    for _i in _ids:
        HARD[_i] = _h
        if _pick: NEEDS_TOOL.add(_i)
        if _axe: AXE_BLOCKS.add(_i)
        if _drop and (blockdefs.EXTRA_ON or _drop in blockdefs.ORIGINAL or _drop in ("coal", "diamond")): DROPS[_i] = (_drop, _pick)
DROPS_ON = os.environ.get("BEDROCK_DROPS", "1") != "0"
if itemdefs.FULL:           # 13 Dec: hardness, tool rules, tool ids and drops of every block come from itemdefs.py
    HARD.clear(); HARD.update(itemdefs.HARD)
    NEEDS_TOOL.clear(); NEEDS_TOOL.update(itemdefs.NEEDS_TOOL)
    AXE_BLOCKS.clear(); AXE_BLOCKS.update(itemdefs.AXE_BLOCKS)
    SHOVEL_BLOCKS.clear(); SHOVEL_BLOCKS.update(itemdefs.SHOVEL_BLOCKS)
    TOOL_OF.update(itemdefs.TOOL_IDS)
    FALLING.clear(); FALLING.update(itemdefs.FALLING)
# ---- DROPFX (22 Dec): the dropped item flies from the broken block to the player. Uses 0x88 (int32 itemId, int32 aux, vec3 from, vec3 to, actor id;
# fixed 9-tick straight flight). The old 0x87 version crashed the client with a block id. BEDROCK_DROPFX=0 turns it off.
DROPFX = os.environ.get("BEDROCK_DROPFX", "1") == "1"
DROP_ITEM_IDS = {**{"adventure_crystal_" + n: 2263 + i for i, n in enumerate(("common", "uncommon", "rare", "epic", "legendary"))}, "reeds": 338, "muttonraw": 423, "rabbit": 411, "rabbit_hide": 415, "rotten_flesh": 367, "bone": 352, "arrow": 262, "gunpowder": 289, "string": 287, "spider_eye": 375,
                 "slime_ball": 341, "salmon": 460, "fish": 349, "iron_ingot": 265, "sugar": 353, "porkchop": 319, "beef": 363, "chicken": 365, "feather": 288, "leather": 334, "apple": 260, "coal": 263, "diamond": 264, "stick": 280, "wheat_seeds": 295, "flint": 318, "redstone": 331, "snowball": 332,
                 "clay_ball": 337, "book": 340, "glowstone_dust": 348, "dye": 351, "melon": 360, "emerald": 388, "quartz": 406, "prismarine_crystals": 422}
DROPFX_DOWN = float(os.environ.get("BEDROCK_DROPFX_DOWN", "6"))   # blocks below the camera where the flight ends
def dropfx(x, y, z, key):
    if not DROPFX or not PLAYER["pos"]: return
    name, aux = itemdefs.split(key)
    iid = item_number(name)
    if iid is None: log(f"   dropfx: no item id for {key}, no animation"); return
    px, py, pz = PLAYER["pos"]
    try: gpk_send(wr_varint(0x88) + struct.pack("<ii", iid, aux) + struct.pack("<ffffff", x + 0.5, y + 0.5, z + 0.5, px, py - DROPFX_DOWN, pz) + wr_varint(ITEMFX_ACTOR), f"DROPFX 0x88 {key} (id {iid}:{aux}) from ({x},{y},{z}) to ({px:.1f},{py - DROPFX_DOWN:.1f},{pz:.1f})")
    except Exception as e: log(f"   dropfx failed: {e!r}")

def give_drop(bid, held, pos=None):
    if not DROPS_ON: return
    r = drop_rule(bid, held); e = MODS.fire("block_drops", player=MODS.player(), block=bid, variant=LAST_META[0], tool=held, pos=pos, drops=[r] if r else [])
    for name, cnt in e.drops:
        if itemdefs_known(name): drop_item(name, int(cnt), pos)
        else: log(f"   MODS: no item called {name!r}, not dropped")
def itemdefs_known(name):
    import game_state; return name in game_state.ITEM_ID or name in {v for v in interact.DROPS.values()}
def drop_rule(bid, held):
    if bid in interact.DROPS: r = (interact.DROPS[bid], 1); name, cnt = r
    elif itemdefs.FULL:
        tool, tier = TOOL_OF.get(held, (None, 0))
        r = itemdefs.drop_for(bid, LAST_META[0], tool, tier)
        if not r:
            b = itemdefs.BLOCK.get(bid)
            if b and b["tier"] and b["drop"] != "-": log(f"   block {bid} needs a pickaxe of tier {b['tier']} or better -> no drop")
            return
        name, cnt = r
    else:
        if bid not in DROPS: return
        name, needs_pick = DROPS[bid]; cnt = 1
        tool, mult = TOOL_OF.get(held, (None, 0))
        if needs_pick and (tool != "pickaxe" or mult < needs_pick): log(f"   block {bid} needs a pickaxe of tier {needs_pick} or better -> no drop"); return
    return name, cnt

# ---- item drops you can see (22 Dec): a real item entity (AddItemActor 0x0f, read 0334e90c: varint64 id | uvarint64 id | item | vec3 pos | vec3 motion |
# metadata | bool). It falls, waits, then flies to the player; it goes into the inventory when it arrives. BEDROCK_DROPMODE=fly = the old quick flight.
DROPMODE = os.environ.get("BEDROCK_DROPMODE", "item")
DROP_WAIT = float(os.environ.get("BEDROCK_DROP_WAIT", "0.8"))    # seconds it lies there
DROP_FLY = float(os.environ.get("BEDROCK_DROP_FLY", "0.9"))      # seconds the flight takes
drops, drop_id = {}, [900000]
def item_number(name): b = itemdefs.BLOCK_ID.get(name); return DROP_ITEM_IDS.get(name, b if b is None else newblocks.item(b))
def pk_item(iid, aux, n): return wr_varint_s(iid) + wr_varint_s((aux << 8) | n) + b"\x00\x00" + wr_varint_s(0) + wr_varint_s(0)      # same layout the client sends in MobEquipment
def pk_add_item(eid, iid, aux, n, x, y, z): return b"\x0f" + wr_varint64_s(eid) + wr_varint(eid) + pk_item(iid, aux, n) + struct.pack("<6f", x, y, z, 0, 0, 0) + wr_varint(0) + b"\x00"
def drop_item(name, cnt, pos):
    key, aux = itemdefs.split(name); iid = item_number(key)
    if pos is None or iid is None or DROPMODE != "item" or not DROPFX or not PLAYER["pos"]:
        if pos is not None: dropfx(*pos, name)
        give_item(name, cnt); return
    drop_id[0] += 1; eid = drop_id[0]; p = [pos[0] + 0.5, pos[1] + 0.3, pos[2] + 0.5]
    drops[eid] = {"p": p, "vy": 0.0, "t": time.time(), "last": time.time(), "from": None, "item": (name, cnt), "who": CUR}
    send_game(pk_add_item(eid, iid, aux, min(cnt, 64), *p))
def drops_tick():
    now = time.time(); out = []; done = []
    for eid, d in list(drops.items()):
        dt = now - d["last"]
        if dt < 0.045: continue
        d["last"] = now; p = d["p"]; age = now - d["t"]
        if age < DROP_WAIT:
            by = math.floor(p[1] - 0.02); below = WORLD.get_block(math.floor(p[0]), by, math.floor(p[2])) if WORLD.y0 <= by < terrain.H else 1
            if below in mobs.SOFT | mobs.WATER:
                d["vy"] = min(d["vy"] + 16 * dt, 12); p[1] -= d["vy"] * dt
                by = math.floor(p[1] - 0.02)
                if by < WORLD.y0 or WORLD.get_block(math.floor(p[0]), by, math.floor(p[2])) not in mobs.SOFT | mobs.WATER: p[1] = float(by + 1); d["vy"] = 0.0
        else:
            if d["from"] is None: d["from"] = tuple(p)
            k = min(1.0, (age - DROP_WAIT) / DROP_FLY); k2 = k * k * (3 - 2 * k)          # slow start, slow end
            if d["who"] not in PLAYERS or not d["who"].on: d["who"] = next((p for p in PLAYERS if p.on), CUR)
            to = d["who"].d["PLAYER"]["pos"] or p; to = (to[0], to[1] - DROPFX_DOWN, to[2])
            d["p"] = p = [a + (b - a) * k2 for a, b in zip(d["from"], to)]
            if k >= 1: del drops[eid]; out.append(mobs.pk_remove(eid)); done.append((d["who"], d["item"])); continue
        out.append(mobs.pk_move(eid, *p, 0.0))
    if out: send_game(*out)
    for who_, it in done: as_player(who_, give_item, *it)
def drops_flush():
    """the player left: whatever was still lying around goes straight into the save"""
    mine = [e for e, d in drops.items() if d["who"] is CUR]; left = [drops.pop(e)["item"] for e in mine]
    for it in left: give_item(*it, tell=False)
    if mine and others(): send_others(*(mobs.pk_remove(e) for e in mine))

# ---- eating on a plate (22 Dec): the client sends ActorEvent 57 while it chews, then MobEquipment for the same slot with one item less. No web call.
EAT = Mine("EAT", {"t": 0.0, "slot": None, "n": 0})
def note_eating(pkt):
    try:
        _, i = rd_varint(pkt, 1)
        if pkt[i] == 57: EAT["t"] = time.time()
    except IndexError: pass
def check_eaten(iid, count, slot):
    was, EAT["slot"], EAT["n"] = (EAT["slot"], EAT["n"]), slot, count
    if was[0] != slot or count != was[1] - 1 or time.time() - EAT["t"] > 1.5: return
    try:
        import game_state
        h = json.load(open(CUR.save, encoding="utf-8")).get("hotbar", [])[slot]; key = game_state.ID_ITEM.get(h["id"], "") if h else ""
    except (OSError, ValueError, IndexError): return
    name = itemdefs.split(key)[0]
    if name not in itemdefs.FOOD: return
    heal = itemdefs.FOOD_HEAL.get(name, 1); log(f"   PLAYER ate {name}: +{heal} health"); consume_held(); stats.add("eat", name, 1, bool(getattr(WORLD, "adv", None)))
    if HURT_ON and not LIFE["out"]: set_health(LIFE["hp"] + heal)
    MODS.fire("player_eat", player=MODS.player(), item=name, healed=heal)

HB_SLOTS, HB_STACK = 7, 64
def to_hotbar(sv, name, cnt):
    """23 Dec: what you pick up goes to a hotbar stack of the same item with room, then to an empty slot, the rest to the backpack. Mobs never take an empty slot.
    Only the hotbar list changes: "owned" already counts the hotbar too."""
    import game_state
    iid = game_state.ITEM_ID.get(name)
    if not iid or "hotbar" not in sv: return 0
    hb = game_state.fit_hotbar(sv); hb += [None] * (HB_SLOTS - len(hb)); left = cnt
    top = 1 if name.endswith(("_sword", "_pickaxe", "_axe", "_shovel", "_hoe", "_helmet", "_chestplate", "_leggings", "_boots", "bow", "shears", "bucket", "flint_and_steel")) else HB_STACK
    for h in hb:
        if h and h["id"] == iid and left > 0: k = min(left, max(0, top - h["count"])); h["count"] += k; left -= k
    for s in range(HB_SLOTS):
        if left > 0 and not hb[s] and not name.startswith(("spawn_egg", "adventure_crystal")): k = min(left, top); hb[s] = {"count": k, "id": iid, "instanceId": None}; left -= k
    sv["hotbar"] = hb; return cnt - left
def give_item(name, cnt, tell=True, count=True):
    try:
        import game_state
        sv = game_state.load(); o = game_state.owned(sv); o[name] = o.get(name, 0) + cnt; sv["owned"] = o; n_hb = to_hotbar(sv, name, cnt)
        tmp = str(CUR.save) + ".tmp"; json.dump(sv, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, CUR.save)
        if tell: send_game(pk_genoa_inventory())
        log(f"   DROP +{cnt} {name} (now {o[name]} in total, {n_hb} into the hotbar)")
        if count: stats.add("get", name, cnt, bool(getattr(WORLD, "adv", None)))
        return True
    except Exception as e: log(f"   drop failed: {e!r}"); return False

BREAK_MODE = os.environ.get("BEDROCK_BREAK_MODE", "server")   # client = the client counted the damage itself (catalog health/blockDamage) -> break on the first action=2; server = our own HIT timer
taps_on = Mine("taps_on", {"pos": None, "n": 0})
def do_break(x, y, z, held=0):
    if BREAK_MODE == "client":
        cur = WORLD.get_block(x, y, z)
        if is_falling_cell(x, y, z): log("   falling block cannot be broken"); return
        if cur == 0 or y == WORLD.y0 or not in_plate(x, y, z): log("   nothing to break (air / floor / outside)"); return
        if HARD.get(cur, DEFAULT_HARD) < 0: log(f"   block {cur} cannot be broken"); return
        taps_on["n"] = taps_on["n"] + 1 if taps_on["pos"] == (x, y, z) else 1; taps_on["pos"] = (x, y, z)
        if not mods_break(x, y, z, cur, held): taps_on["pos"] = None; resend_block(x, y, z); return
        log(f"   CLIENT BREAK ({x},{y},{z}) block {cur} held={held}: break message #{taps_on['n']} for this block, swings so far {STATS['animate']}")
        edit_block(x, y, z, 0); taps_on["pos"] = None; give_drop(cur, held, (x, y, z)); return
    return do_break_server(x, y, z, held)
CRACK_IDLE = float(os.environ.get("BEDROCK_CRACK_IDLE", "1.0"))   # 13 Dec: no new hit for this long -> send 3601 so a single tap does not leave the crack running
def arm_crack_idle(pos, stamp):
    def fire():
        if hit["pos"] == pos and hit["last"] == stamp:
            log(f"   CRACK idle {CRACK_IDLE:.1f}s with no hit -> stop {pos}")
            hit.update(pos=None, prog=0.0); crack_stop(*pos)
    later(CRACK_IDLE, fire)
def do_break_server(x, y, z, held=0):
    cur = WORLD.get_block(x, y, z)
    if is_falling_cell(x, y, z): log("   falling block cannot be broken"); return
    if cur == 0 or y == WORLD.y0: log("   nothing to break (air or bedrock floor)"); return
    T = hit_seconds(cur, held)
    if T is None or not in_plate(x, y, z): log(f"   block {cur} at ({x},{y},{z}) cannot be broken"); return
    now = time.time(); pos = (x, y, z); first_hit = False
    if hit["pos"] != pos or now - hit["last"] > 1.0:
        first_hit = True
        if hit["pos"] and hit["pos"] != pos: crack_stop(*hit["pos"])
        hit.update(pos=pos, prog=0.0, last=now); dt = FIRST_HIT_CREDIT
        # the block can only break ON a hit, so time the crack to end on the hit that will break it: remaining seconds rounded up to whole swings
        g = max(0.2, hit["gap"]); rem = max(0.0, T - FIRST_HIT_CREDIT); D = max(g, -(-rem // g) * g if rem > 0 else g)
        log(f"   CRACK TIMING T={T:.2f}s remaining={rem:.2f}s swing gap~{g:.2f}s -> crack {D:.2f}s")
        if CRACK_MODE == "staged":
            g = max(0.15, hit["gap"]); send_game(pk_level_event(3600, x + 0.5, y + 0.5, z + 0.5, crack_rate(FIRST_HIT_CREDIT / T, g)))
            log(f"   CRACK staged start: stage 1 = {FIRST_HIT_CREDIT / T * 100:.0f}% over {g:.2f}s")
        else: crack_start(x, y, z, D)
    else:
        gap = now - hit["last"]; dt = min(gap, HIT_CAP); hit["gap"] = 0.7 * hit["gap"] + 0.3 * min(gap, 1.0)
    hit["last"] = now; hit["prog"] += dt / T
    arm_crack_idle(pos, now)
    if CRACK_MODE == "staged" and hit["prog"] < 1.0:
        g = max(0.15, min(hit["gap"], 0.6))
        if first_hit: crack_stage(pos, None, g, now)           # stage 1 was sent with the 3600 start, only schedule the freeze
        else: crack_stage(pos, dt / T, g, now)
    if GPK_HIT: gpk_send(pk_gpk_hit(x, y, z), f"BlockHitNoDamage 0x95 ({x},{y},{z})")
    log(f"   HIT ({x},{y},{z}) block {cur} held={held} needs {T:.2f}s -> {min(hit['prog'], 1.0) * 100:.0f}%")
    if hit["prog"] >= 1.0:
        hit.update(pos=None, prog=0.0)
        if not mods_break(x, y, z, cur, held): crack_stop(x, y, z); return
        edit_block(x, y, z, 0); crack_stop(x, y, z); give_drop(cur, held, (x, y, z))
        if GPK_DESTROY: gpk_send(pk_gpk_destroy(x, y, z, cur), f"BlockDestroy 0x8d ({x},{y},{z})")
    else: crack_progress(x, y, z, hit["prog"])

# ---------- hotbar state shared with the REST backend through player_save.json (11 Dec) ----------
SAVE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "player_save.json")
CONSUME = os.environ.get("BEDROCK_CONSUME", "1") != "0"
def save_hotbar(hb):
    try:
        sv = json.load(open(CUR.save, encoding="utf-8")); sv["hotbar"] = hb
        tmp = str(CUR.save) + ".tmp"; json.dump(sv, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, CUR.save)
    except Exception as e: log(f"   could not save hotbar: {e!r}")
ECHO_INV = os.environ.get("BEDROCK_ECHO_INV", "1") == "1"
def handle_inventory_data(pkt):
    """client sent GenoaInventoryData (inventory screen closed): keep its hotbar so the next open shows the same thing"""
    try:
        i = 2        # packet id 0x80 is the 2-byte varint 80 01
        n, i = rd_varint(pkt, i); d = json.loads(pkt[i:i+n].decode("utf-8"))
        hb = []
        for h in d.get("hotbar", []):
            g = h.get("guid", "")
            hb.append(None if (not h.get("owned") or g.startswith("00000000") or not h.get("count")) else {"count": h["count"], "id": g, "instanceId": None})
        try: prev = json.load(open(CUR.save, encoding="utf-8")).get("hotbar")
        except Exception: prev = None
        save_hotbar(hb); log("   hotbar saved from client: " + ", ".join((x["id"][:8] + "x" + str(x["count"])) if x else "-" for x in hb))
        if prev != hb and ECHO_INV:      # 11 Dec: the HUD hotbar only refreshed on the NEXT open -> push the saved state back once per change
            send_game(pk_genoa_inventory()); log("   echoed the inventory back (HUD refresh)")
    except Exception as e: log(f"   cannot read GenoaInventoryData: {e!r}")
def consume_held():
    """one placed block leaves the selected hotbar slot; returns False when that slot is empty"""
    s = HELD.get("slot")
    if not CONSUME or s is None: return True
    try:
        sv = json.load(open(CUR.save, encoding="utf-8")); hb = sv.get("hotbar", [])
        if s >= len(hb) or not hb[s] or hb[s]["count"] <= 0: log(f"   hotbar slot {s} is empty -> no placement"); return False
        hb[s]["count"] -= 1
        try:
            import game_state
            nm = game_state.ID_ITEM.get(hb[s]["id"])
            if nm:
                o = game_state.owned(sv); o[nm] = max(0, o.get(nm, 0) - 1); sv["owned"] = o
        except Exception as e: log(f"   total not reduced: {e!r}")
        if hb[s]["count"] <= 0: hb[s] = None
        sv["hotbar"] = hb; tmp = str(CUR.save) + ".tmp"; json.dump(sv, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, CUR.save); send_game(pk_genoa_inventory()); log(f"   hotbar slot {s}: {hb[s]['count'] if hb[s] else 0} left")
    except Exception as e: log(f"   consume failed: {e!r}")
    return True

def held_mob(ev):
    """mob number when the selected hotbar slot holds a mob, else None (looked up by slot, so it does not depend on the item id the client reports)"""
    if ev.get("held") in mobs.HAND_TOOLS or HELD.get("slot") is None: return None
    try:
        import game_state
        h = json.load(open(CUR.save, encoding="utf-8")).get("hotbar", [])[HELD["slot"]]
        name, aux = itemdefs.split(game_state.ID_ITEM.get(h["id"], "")) if h else ("", 0)
        return aux if name == "spawn_egg" else None
    except (OSError, ValueError, IndexError): return None
def place_mob(aux, x, y, z, face):
    dx, dy, dz = FACE_OFF.get(face, (0, 1, 0)); tx, ty, tz = x + dx, y + dy, z + dz
    if not in_plate(tx, ty, tz): log("   outside the plate -> mob not placed"); return
    if WORLD.get_block(tx, ty, tz) not in mobs.SOFT | mobs.WATER: log("   no room there -> mob not placed"); return
    if consume_held() and not MOBS.place(aux, tx, ty, tz): give_item(mobs.item_key(aux), 1, count=False)      # did not appear (a mod said no): the item comes back

PLACE_ITEM = dict(interact.DOOR_ITEM, redstone=interact.WIRE)      # items that turn into another block
def held_name(ev):
    if ev.get("held") in mobs.HAND_TOOLS or HELD.get("slot") is None: return ""
    try:
        import game_state
        h = json.load(open(CUR.save, encoding="utf-8")).get("hotbar", [])[HELD["slot"]]
        return game_state.ID_ITEM.get(h["id"], "") if h else ""
    except (OSError, ValueError, IndexError): return ""
def place_special(name, x, y, z, face):
    """doors (two blocks) and redstone dust"""
    dx, dy, dz = FACE_OFF.get(face, (0, 1, 0)); t = (x + dx, y + dy, z + dz); bid = PLACE_ITEM[name]; up = (t[0], t[1] + 1, t[2])
    if not in_plate(*t) or WORLD.get_block(*t) not in REPLACEABLE or not RS.solid((t[0], t[1] - 1, t[2])): log(f"   no room or no ground for {name}"); return
    if not mods_place(*t, bid, 0): return
    if bid not in interact.DOORS:
        if consume_held(): edit_block(*t, bid); stats.add("place", name)
        return
    if not in_plate(*up) or WORLD.get_block(*up) not in REPLACEABLE: log("   no room for a door"); return
    if consume_held(): d = (interact.heading(PLAYER.get("yaw") or 0.0) + 1) & 3; edit_block(*t, bid, d); edit_block(*up, bid, 8); stats.add("place", name)

def held_key():
    n = (itemdefs.BLOCK.get(HELD["block"]) or {"name": "?"})["name"]; k = itemdefs.key(n, HELD.get("aux", 0) or 0); return k if k in itemdefs.ITEMS else n
def place_meta(bid, aux, face):
    """meta the placed block gets: the item's aux (wool colour, planks type...) plus the bits that depend on the clicked face"""
    m = interact.place_meta(bid, aux, face, PLAYER.get("yaw") or 0.0, HELD.get("high", False), PLAYER.get("pitch") or 0.0)
    if m is not None: return m
    if bid in (17, 162): return (aux & 3) | (0 if face in (0, 1) else (4 if face in (4, 5) else 8))        # logs: axis
    if bid in (44, 158, 182): return (aux & 7) | (8 if face == 0 else 0)                                   # slabs: top half when clicked from below
    if bid in (50, 75, 76): return {1: 5, 2: 4, 3: 3, 4: 2, 5: 1}.get(face, 5)                             # torches: 5 = on the floor, 1..4 = on a wall
    if bid == 65: return face if face >= 2 else 2                                                           # ladder: the wall it hangs on
    return aux

REPLACEABLE = {0, 8, 9, 10, 11, 31, 32, 78, 106}      # 13 Dec: a block can be placed INTO air, water, lava, tall grass, dead bush and snow layers (as in vanilla)
def do_place(x, y, z, face):
    dx, dy, dz = FACE_OFF.get(face, (0, 1, 0)); tx, ty, tz = x + dx, y + dy, z + dz
    if is_falling_cell(x, y, z): log("   clicked a falling block -> no placement"); return
    if WORLD.get_block(x, y, z) == 0:
        log(f"   clicked an empty cell ({x},{y},{z}) -> no placement"); return
    if is_falling_cell(tx, ty, tz): log("   a block is falling through that cell -> no placement"); return
    if WORLD.get_block(tx, ty, tz) in REPLACEABLE:
        if not HELD["block"] and not PLACE_DEFAULT: log("   no block selected in the hotbar -> nothing placed"); return
        if not can_edit(tx, ty, tz): log(f"   ({tx},{ty},{tz}) is outside the plate -> nothing placed, nothing consumed"); return
        if not mods_place(tx, ty, tz, HELD["block"] or PLACE_ID, HELD.get("aux", 0)): return
        if HELD["block"] and not consume_held(): return
        if HELD["block"]: stats.add("place", held_key())
        edit_block(tx, ty, tz, HELD["block"] or PLACE_ID, place_meta(HELD["block"], HELD.get("aux", 0), face) if HELD["block"] else PLACE_META)
    else: log(f"   target ({tx},{ty},{tz}) is not air -> no placement")

# ---------- runtime-id test lattice (BEDROCK_RIDTEST=1) ----------
# Every TAP shows the next batch: a hollow lattice of 8x8x4 blocks (every second cell, so you can look between them), cell = one runtime id:
#   rid = base + xi + 8*zi + 64*layer      (xi, zi: 0..7 along +x / +z;  layer 0..3 bottom to top;  base grows by 256 per tap)
# Tap any odd-looking block: the log prints its runtimeId. A GAP in the lattice (a cell with nothing) is a candidate for AIR.
RIDTEST = os.environ.get("BEDROCK_RIDTEST", "0") == "1"
RT_Y0 = int(os.environ.get("BEDROCK_RIDTEST_Y", "62"))
rt = {"base": int(os.environ.get("BEDROCK_RIDTEST_BASE", "0")), "shown": False, "cur": 0, "n": 64, "plat": False}
LX0, LZ0, LW = -4, -4, 8                      # inner test block: cells x -4..3, z -4..3, packed with NO gaps, y = RT_Y0
KNOWN_RING = [2811, 1046, 2457, 624]          # stone, dirt, sand, cobblestone: markers around the block
def rt_ring_cells():
    cells = []
    for x in range(LX0 - 1, LX0 + LW + 1):
        for z in range(LZ0 - 1, LZ0 + LW + 1):
            if not (LX0 <= x < LX0 + LW and LZ0 <= z < LZ0 + LW): cells.append((x, z))
    return cells
def ridtest_show():
    base = rt["base"]; n = LW * LW
    log(f"   RIDTEST batch: rids {base}..{base + n - 1}, packed 8x8 at y={RT_Y0}, cell (x,z) -> rid = {base} + (x+4) + 8*(z+4). x -4..3 left to right, z -4..3 near to far.")
    log("   RIDTEST ring around it (known blocks): stone, dirt, sand, cobblestone repeating along the edge, diamond block on the 4 corners")
    for k, (x, z) in enumerate(rt_ring_cells()):
        corner = x in (LX0 - 1, LX0 + LW) and z in (LZ0 - 1, LZ0 + LW)
        send_game(pk_update_block(x, RT_Y0, z, 1036 if corner else KNOWN_RING[k % 4]))
    for k in range(n):
        send_game(pk_update_block(LX0 + k % LW, RT_Y0, LZ0 + k // LW, base + k))
    rt["shown"] = True; rt["cur"] = base; rt["n"] = n; rt["base"] = base + n

def rt_rid(x, z): return rt["cur"] + (x - LX0) + LW * (z - LZ0)
def rt_inner(x, z): return LX0 <= x < LX0 + LW and LZ0 <= z < LZ0 + LW

def act(kind, ev):
    if LAYERTEST: return (sheet_act if LT_MODE == "sheet" else layertest_act)(kind, ev)
    if RIDTEST:
        # HOLD = show next batch (first touch of any kind shows the first one); TAP only logs what the client hit
        if kind == "hold" or not rt["shown"]: ridtest_show()
        else:
            x, y, z, f = ev["x"], ev["y"], ev["z"], ev["face"]
            d = {0: (0, -1, 0), 1: (0, 1, 0), 2: (0, 0, -1), 3: (0, 0, 1), 4: (-1, 0, 0), 5: (1, 0, 0)}[f]
            tx, ty, tz = x + d[0], y + d[1], z + d[2]
            if y == RT_Y0 and rt_inner(x, z): log(f"   RIDTEST RESULT: tapped cell ({x},{z}) rid {rt_rid(x, z)}: this block was HIT, so it is hittable (not air)")
            elif y == RT_Y0: log(f"   RIDTEST tap on known ring block ({x},{z}) face {f}")
            else: log(f"   RIDTEST tap hit ({x},{y},{z}) face {f} (below/outside the test block)")
            if y < RT_Y0 and rt_inner(x, z): log(f"   RIDTEST RESULT: ray went down through column ({x},{z}): rid {rt_rid(x, z)} is NOT hittable here (AIR-LIKE candidate)")
            if y == RT_Y0 and ty == RT_Y0 and rt_inner(tx, tz):
                log(f"   RIDTEST RESULT: the ray reached the face of ({x},{z}) that looks into cell ({tx},{tz}), so rid {rt_rid(tx, tz)} was PASSED THROUGH (AIR-LIKE candidate). Placing sand there so you see which cell it was.")
                send_game(pk_update_block(tx, RT_Y0, tz, 2457))
        return
    mode = TAPMODE if kind == "tap" else HOLDMODE
    log(f"   INPUT {kind} on ({ev['x']},{ev['y']},{ev['z']}) face {ev['face']} -> {mode}")
    if mode == "place":
        hb = ev.get("held", 0)
        mob = held_mob(ev); nm = held_name(ev); cell = (ev["x"], ev["y"], ev["z"])
        cb = WORLD.get_block(*cell)
        if cb in containers.ALL:
            tool = not nm or nm.split(":")[0] in itemdefs.TOOLS                      # tools and weapons open it, like the hand
            if tool or not store_stack(cell, cb): CHESTS.tap(cell, cb)
            resync_target(ev, "(chest used instead of placing)")
        elif RS.use(cell): resync_target(ev, "(used the block instead of placing)")
        elif nm in PLACE_ITEM: place_special(nm, *cell, ev["face"])
        elif mob: place_mob(mob, ev["x"], ev["y"], ev["z"], ev["face"])
        elif newblocks.block(hb) not in (0, 58):
            hb = HELD["block"] = newblocks.block(hb); HELD["aux"] = ev.get("aux", 0); do_place(ev["x"], ev["y"], ev["z"], ev["face"])
            _dx, _dy, _dz = FACE_OFF.get(ev["face"], (0, 1, 0))
            if WORLD.get_block(ev["x"] + _dx, ev["y"] + _dy, ev["z"] + _dz) != hb: resync_target(ev, "(placement refused)")
        elif PLACE_DEFAULT: do_place(ev["x"], ev["y"], ev["z"], ev["face"])
        else: log(f"   tap with item {hb}: not a block -> no placement (interact tool only interacts)")
    elif mode == "break": (start_break(ev) if kind == "hold" else do_break(ev["x"], ev["y"], ev["z"]))

def input_event(ev):
    b = inp["burst"]
    if b and ev["t"] - b[-1]["t"] > CHAIN_GAP: tick_input(force=True)       # previous touch is over: decide it first
    b = inp["burst"]
    if not b: inp["held"] = False
    b.append(ev)
    if inp["held"]: resync_target(ev, "(hold = break, not place)")
    c = brk["cur"]
    if c and inp["held"] and max(abs(ev["x"] - c["pos"][0]), abs(ev["y"] - c["pos"][1]), abs(ev["z"] - c["pos"][2])) <= HOLD_RADIUS: c["last"] = time.time()
    if len(b) >= HOLD_N and not inp["held"] and inp["spin_t"] < b[0]["t"] - SPIN_WINDOW:
        f = b[0]
        if all(abs(e["x"] - f["x"]) <= HOLD_RADIUS and abs(e["y"] - f["y"]) <= HOLD_RADIUS and abs(e["z"] - f["z"]) <= HOLD_RADIUS for e in b):
            inp["held"] = True
            for _e in b: resync_target(_e, "(became a hold)")
            act("hold", f)                                 # long press: fire once, as soon as it is recognised

def tick_input(force=False):
    """the part of a tick that is about one player: his finger, his health"""
    leave_tick()
    c = brk["cur"]
    if c:
        if time.time() - c["last"] > CHAIN_GAP + 0.2: break_stop("finger lifted")
        elif time.time() - c["start"] >= c["dur"]: break_finish()
        elif time.time() - c["prog"] >= 0.08:
            c["prog"] = time.time(); crack_progress(*c["pos"], (time.time() - c["start"]) / c["dur"])
    life_tick()
    b = inp["burst"]
    if not b: return
    if not force and time.time() - b[-1]["t"] < CHAIN_GAP + 0.02: return       # touch may still continue
    inp["burst"] = []
    spun = inp["spin_t"] >= b[0]["t"] - SPIN_WINDOW
    if spun:
        for _e in b: resync_target(_e, "(spin)")
        log(f"   INPUT ignored: {len(b)} touch event(s) during a spin"); return
    if inp["held"]: inp["held"] = False; return                                 # was a hold, already handled
    if len(b) <= 2:
        for e in b: act("tap", e)                                               # one or two separate taps
    else:
        for _e in b: resync_target(_e, "(drag)")
        log(f"   INPUT ignored: {len(b)} touch events that wander across blocks (drag), not a tap or hold")

def world_tick():
    """the part that belongs to nobody: falling blocks, water, mobs, items, chests, redstone. Runs in the name of the first player who is there"""
    phys_run()
    MOBS.tick()
    if LIFE["on"]: MODS.tick()
    if drops: drops_tick()
    if CHESTS.open_now: CHESTS.tick()
    if LIFE["on"]: RS.tick({(math.floor(m["x"]), math.floor(m["y"] + 0.01), math.floor(m["z"])) for m in MOBS.live.values()})
_cut = [0.0]
def tick_all():
    run_later()
    for p in list(PLAYERS):
        if not p.d["st"]["client"]: continue
        if p.guest and time.time() - p.seen > GUEST_QUIET: log(f"   {p.name} went quiet"); as_player(p, drop_guest, "nothing heard any more"); continue
        try: as_player(p, tick_input)
        except Exception as e: log(f"   input tick error ({p.name}) {e!r}")
    try: as_player(next((p for p in PLAYERS if p.on), HOST), world_tick)
    except PermissionError:                                             # the app is not on the screen: Android cuts it off from the network, also from itself. Said once per 60 s
        if time.time() - _cut[0] > 60: log("   the game is in the background, Android lets nothing through")
        _cut[0] = time.time()
    except Exception as e: log(f"   world tick error {e!r}")

# ---------- the other players (25 Dec) ----------
# PlayerList 3f (write 03356d50, entry 03357194, skin 037d80ec) must come first, AddPlayer 0c (write 0334ef6c) looks the id up in it. Then MovePlayer 13 (write 015c73ac), MobEquipment 1f, Animate 2c.
GUEST_QUIET = float(os.environ.get("BEDROCK_GUEST_QUIET", "30"))
def wr_uuid(u): return struct.pack("<QQ", u.int >> 64, u.int & (1 << 64) - 1)
def plain_skin():
    px = b"".join(bytes([60 + x * 2, 120, 200 - y * 2, 255]) for y in range(64) for x in range(64))
    return {"id": "earth.plain", "patch": '{"geometry":{"default":"geometry.humanoid.custom"}}', "w": 64, "h": 64, "data": px, "geometry": "", "anim": ""}
def wr_skin(k):
    u = lambda v: struct.pack("<I", v); t = lambda v: wr_bytes(v if isinstance(v, bytes) else v.encode())
    return t(k["id"]) + t(k["patch"]) + u(k["w"]) + u(k["h"]) + t(k["data"]) + u(0) + u(0) + u(0) + t("") + t(k["geometry"]) + t(k["anim"]) + b"\0\0\0" + t("") + t(k["id"])
def pk_player_list(p): return b"\x3f\x00" + wr_varint(1) + wr_uuid(p.uuid) + wr_varint64_s(p.rid) + wr_string(p.name) + wr_string("") + wr_string("") + wr_skin(p.skin or plain_skin())
def pk_player_gone(p): return b"\x3f\x01" + wr_varint(1) + wr_uuid(p.uuid)
def pk_add_player(p):
    d = p.d["PLAYER"]; x, y, z = d["pos"] or (0.5, 5.0, 0.5)
    return (b"\x0c" + wr_uuid(p.uuid) + wr_string(p.name) + wr_varint64_s(p.rid) + wr_varint(p.rid) + wr_string("") + struct.pack("<9f", x, y - EYES, z, 0, 0, 0, d["pitch"], d["yaw"], d["yaw"])
            + wr_varint_s(0) + wr_varint(0) + wr_varint(0) * 5 + struct.pack("<q", p.rid) + wr_varint(0) + wr_string(""))      # empty hand, no extra data, adventure settings (5 numbers + whose), nobody rides, device
EYES = 1.62                                                       # MovePlayer speaks of the eyes, AddPlayer of the feet
def show_move(pkt):
    if not LIFE["on"] or not others(): return
    try: _, i = rd_varint(pkt, 1); f = pkt[i:i + 24]; struct.unpack("<6f", f)
    except (IndexError, struct.error): return
    send_others(b"\x13" + wr_varint(CUR.rid) + f + b"\x00\x01" + wr_varint(0))
def show_hand(pkt):
    try: _, i = rd_varint(pkt, 1)
    except IndexError: return
    CUR.equip = b"\x1f" + wr_varint(CUR.rid) + pkt[i:]
    if LIFE["on"]: send_others(CUR.equip)
def meet(p):
    """CUR gets to see player p"""
    send_me(pk_player_list(p)); send_me(pk_add_player(p))
    if p.equip: send_me(p.equip)
def show_world():
    """somebody comes in while the world is already running: everything that is not in the chunks"""
    me = CUR; log(f"   {me.name} joins, {len(others())} already there")
    MOBS.show(send_me)
    for eid, d in drops.items():
        key, aux = itemdefs.split(d["item"][0]); iid = item_number(key)
        if iid is not None: send_me(pk_add_item(eid, iid, aux, min(d["item"][1], 64), *d["p"]))
    for p in others(): meet(p); as_player(p, meet, me)
def read_login(pkt):
    """name and looks out of the login: a chain of signed pieces with the name, then one with the skin. Without them: a plain skin"""
    import uuid
    CUR.uuid = uuid.uuid4()
    try:
        _, i = rd_varint(pkt, 5); n = struct.unpack_from("<I", pkt, i)[0]; chain = json.loads(pkt[i + 4:i + 4 + n])["chain"]; i += 4 + n
        for c in chain: CUR.name = json.loads(b64u_dec(c.split(".")[1])).get("extraData", {}).get("displayName") or CUR.name
    except Exception as e: log(f"   no name in the login: {e!r}"); return
    try:
        n = struct.unpack_from("<I", pkt, i)[0]; k = json.loads(b64u_dec(pkt[i + 4:i + 4 + n].decode().split(".")[1])); b64 = lambda v: base64.b64decode(k.get(v) or "")
        w, h, px = int(k.get("SkinImageWidth") or 0), int(k.get("SkinImageHeight") or 0), b64("SkinData")
        if w * h * 4 != len(px) or not px: w, h = {8192: (64, 32), 16384: (64, 64), 65536: (128, 128)}.get(len(px), (0, 0))
        if w: CUR.skin = {"id": k.get("SkinId") or "earth.own", "patch": b64("SkinResourcePatch").decode() or plain_skin()["patch"], "w": w, "h": h, "data": px, "geometry": (b64("SkinGeometryData") or b64("SkinGeometry")).decode(), "anim": b64("SkinAnimationData").decode()}
        log(f"   {CUR.name}, skin {w}x{h}, login says: {', '.join(sorted(k))[:300]}")
    except Exception as e: log(f"   no skin in the login: {e!r}")

# ---------- guests ----------
TICKETS = {}                                                      # ip -> ticket, made by the door (guests.py) after the right invite code
def player_for(dst):
    """who sent this? A connection keeps its player. A new one from an address with a ticket is a guest, everything else is the host. None = not let in"""
    for p in PLAYERS:
        if p.d["st"]["client"] == dst: return p
    t = TICKETS.get(dst[0])
    if t:
        old = next((p for p in PLAYERS if p.guest is t), None)
        if old: PLAYERS.remove(old)                              # he starts over from another port
        p = Player(max(q.n for q in PLAYERS) + 1); p.guest, p.save, p.state, p.name, p.ip = t, t["save"], t["state"], t.get("name") or "Guest", dst[0]
        PLAYERS.append(p); t["player"] = p; log(f"   a guest connects: {p.name} from {dst[0]}"); return p
    return HOST
ONLY_HERE = os.environ.get("MCE_GUESTS_ONLY", os.environ.get("EARTH_PHONE", "0")) == "1"          # the server lives on the host's own phone: whoever comes from outside needs a ticket
def forget_guest():
    if CUR.guest and CUR in PLAYERS: PLAYERS.remove(CUR); CUR.guest["gone"] = True
def drop_guest(why):
    log(f"   {CUR.name} is sent home: {why}")
    if LIFE["on"]: start_leaving(); LEAVE["at"] = 1; leave_tick()
    forget_guest()

def handle_player_action(pkt):
    try:
        i = 1
        eid, i = rd_varint(pkt, i); act, i = rd_varint(pkt, i); act = zz_dec(act)
        x, i = rd_varint(pkt, i); x = zz_dec(x); y, i = rd_varint(pkt, i); z, i = rd_varint(pkt, i); z = zz_dec(z)
        face, i = rd_varint(pkt, i); face = zz_dec(face)
        log(f"   PLAYER ACTION entity={eid} action={act} block=({x},{y},{z}) face={face}")
    except Exception as e:
        log(f"   cannot decode PlayerAction: {e!r} {hx(pkt, 48)}")

# ---- leaving a plate (22 Dec). The client asks with GenoaDisconnectRequest 0x92 and shows "Cleaning up blocks..." until it is let go:
# 0x93 GenoaDisconnectStart (byte reason) puts the player in the "disconnecting" state, then 0x86 GenoaDisconnect (read 03294198) finishes it
# (view<DisconnectPacket, PlayerDisconnectingState> 02972140 needs both, in that order) and the client closes the connection itself.
LEAVE = Mine("LEAVE", {"at": None})
LEAVE_DELAY = float(os.environ.get("BEDROCK_LEAVE_DELAY", "0.7"))
def pk_disconnect_start(reason=1): return wr_varint(0x93) + bytes([reason])          # 1 = the player chose to leave, 2 = died
def pk_genoa_disconnect():
    """session result, all empty: 7 optional stream versions (writer 03294830) | u32 rewards | map | u32 | list | list | u32 | list | i32 (client default 6) | bool"""
    return wr_varint(0x86) + b"\0" * 7 + struct.pack("<I", 0) + b"\0" + struct.pack("<I", 0) + b"\0\0" + struct.pack("<I", 0) + b"\0" + struct.pack("<i", 6) + b"\0"
def start_leaving(reason=1):
    if LEAVE["at"]: return
    if reason == 1 and getattr(WORLD, "adv", None) and not CUR.guest:
        try: import adventures; adventures.played()
        except Exception as ex: log(f"   adventure not written down: {ex!r}")
    log("   player wants to leave the plate -> saving and letting go" if reason == 1 else "   ending the visit: player died")
    mods_left(); LEAVE["at"] = time.time() + LEAVE_DELAY; out_of_world()
    send_me(pk_disconnect_start(reason))
def out_of_world():
    """CUR is no longer in the world: left, died or gone. With the host the visit is over for everybody"""
    was = LIFE["on"]; LIFE["on"] = False; end_knockout()
    try: drops_flush()
    except Exception as e: log(f"   drops not saved: {e!r}")
    if CUR.guest:
        if was: send_others(pk_remove_actor(CUR.rid), pk_player_gone(CUR)); log(f"   {CUR.name} left the plate")
        return
    try: MOBS.reset(); WORLD.flush_edits() if WORLD.save_file else None
    except Exception as e: log(f"   save on leave failed: {e!r}")
    for p in others(): as_player(p, start_leaving)
def leave_tick():
    if LEAVE["at"] and time.time() >= LEAVE["at"]: LEAVE["at"] = None; send_me(pk_genoa_disconnect())

def on_game_packet(pkt):
    pid = pkt[0]
    log(f"<< game packet 0x{pid:02x} {PKT_NAMES.get(pid,'?')} len={len(pkt)} {hx(pkt, 48)}")
    open(f"logs/bs_in_{int(time.time()*1000)}_{pid:02x}.bin", "wb").write(pkt)
    if pid == 0x01:
        proto = struct.unpack(">I", pkt[1:5])[0]; log(f"   LOGIN protocol={proto}"); read_login(pkt)
        load_plate()
        if ENCRYPT:
            hs = make_handshake_packet(pkt)
            send_game(hs)            # sent unencrypted; everything after is encrypted
            enc["on"] = True
        else:
            send_game(pk_play_status(0), pk_resource_packs_info(), *([pk_resource_pack_stack()] if EARLY_STACK else []))
    elif pid == 0x04:
        log("   ClientToServerHandshake received -> encryption works! sending PlayStatus + ResourcePacksInfo")
        send_game(pk_play_status(0), pk_resource_packs_info(), *([pk_resource_pack_stack()] if EARLY_STACK else []))
    elif pid == 0x1e: handle_tap(pkt)
    elif pid == 0x1f: handle_equip(pkt); show_hand(pkt)
    elif pid == 0x13: track_move(pkt); show_move(pkt)
    elif pid == 0x1b: note_eating(pkt)
    elif pid == 0x2c:
        STATS["animate"] += 1; itemfx_swing()
        if LIFE["on"]: send_others(pk_animate(1, CUR.rid))
    elif pid == 0x80: handle_inventory_data(pkt)
    elif pid == 0x81:      # GenoaOpenInventory (129): the client sends it when the inventory screen opens -> answer with the full inventory (GenoaInventoryData)
        log("   client opened the inventory -> sending GenoaInventoryData")
        try: send_game(pk_genoa_inventory())
        except Exception as e: log(f"   inventory reply failed: {e!r}")
    elif pid in (0x83, 0x84, 0x89):                               # where the plate stands in the room: the real server also just passed these on to the others (032a15ac, 032a15c4, 032a1d30)
        if pid == 0x89: note_transform(pkt)
        if LIFE["on"]: send_others(pkt)
    elif pid == 0x92: start_leaving()
    elif pid == 0x24: handle_player_action(pkt)
    elif pid == 0x45:
        req, _ = rd_varint(pkt, 1); req = (req >> 1) ^ -(req & 1)
        log(f"   RequestChunkRadius {req}")
        if SEND_WORLD: send_world(req)
    elif pid == 0x08:
        status = pkt[1]; log(f"   resource pack response status={status} (1 refused,2 send packs,3 have all,4 completed)")
        if status == 3:
            send_game(pk_resource_pack_stack())
        elif status == 4:
            log("   client says resource packs COMPLETED -> sending StartGame")
            if SEND_STARTGAME: send_game(pk_start_game())
            else: log("   (BEDROCK_STARTGAME=0, not sending)")

def on_game_frame(full):
    if full[0] != 0xfe:
        log(f"   non-game payload id=0x{full[0]:02x}"); return
    body = full[1:]
    if enc["on"]:
        pl = enc["dec"].update(body); body, cs = pl[:-8], pl[-8:]
        ok = cs == checksum(enc["recvctr"], body); enc["recvctr"] += 1
        log(f"   decrypted game batch, checksum {'OK' if ok else 'MISMATCH'}")
    for wb in (15, -15):
        try: data = zlib.decompress(body, wb); break
        except Exception: data = None
    if data is None:
        log("   cannot decompress batch", hx(body)); return
    i = 0
    while i < len(data):
        n, i = rd_varint(data, i); on_game_packet(data[i:i+n]); i += n

# ---------- RakNet receive ----------
def handle_payload(p, dst):
    pid = p[0]
    if pid == 0x09:
        pay = b"\x10" + addr_bytes(*dst) + b"\x00\x00" + addr_bytes("127.0.0.1", 0) * 10 + p[9:17] + struct.pack(">Q", int((time.time() - t0) * 1000))
        send_reliable(pay); log("RakNet: connection accepted")
    elif pid == 0x00:
        send_reliable(b"\x03" + p[1:9] + struct.pack(">Q", int((time.time() - t0) * 1000)))
    elif pid == 0x13: log("RakNet: client new incoming connection")
    elif pid == 0x15: (log("RakNet: client DISCONNECT"), mods_left(), out_of_world(), forget_guest())
    elif pid == 0xfe: on_game_frame(p)
    else: log(f"   frame id=0x{pid:02x} {hx(p)}")

# Reliable-ordered frames from the client must be handled strictly in order and only once: the game stream is a CFB8 cipher with a
# running checksum counter, so one late retransmit processed out of order (or twice) desyncs everything after it.
rx = Mine("rx", {"next": {}, "held": {}})      # per ordering channel: next expected order index, frames waiting for their turn

def deliver_ordered(chan, oi, payload, dst):
    nxt = rx["next"].get(chan)
    if nxt is None: nxt = oi                       # first ordered frame of this connection sets the start
    if oi < nxt and nxt - oi < 0x800000:           # already handled (the client resent it)
        log(f"   (duplicate ordered frame {oi}, ignored)"); return
    held = rx["held"].setdefault(chan, {})
    held[oi] = payload
    if oi != nxt: log(f"   (ordered frame {oi} arrived early, waiting for {nxt})")
    while nxt in held:
        handle_payload(held.pop(nxt), dst); nxt += 1
    rx["next"][chan] = nxt

def parse_frames(d, dst):
    i = 4
    while i < len(d):
        flags = d[i]; rel = flags >> 5; split = flags & 0x10
        n = (struct.unpack(">H", d[i+1:i+3])[0] + 7) // 8; i += 3
        if rel in (2, 3, 4, 6, 7): i += 3
        if rel in (1, 4): i += 3
        oi = chan = None
        if rel in (1, 3, 4, 7):
            oi = int.from_bytes(d[i:i+3], "little"); chan = d[i+3]; i += 4
        if split:
            cnt, sid, sidx = struct.unpack(">IHI", d[i:i+10]); i += 10
        p = d[i:i+n]; i += n
        full = None
        if split:
            e = splits.setdefault(sid, {"cnt": cnt, "parts": {}}); e["parts"][sidx] = p
            if len(e["parts"]) == e["cnt"]:
                full = b"".join(e["parts"][k] for k in range(e["cnt"])); del splits[sid]
        elif p: full = p
        if full is None: continue
        if rel in (3, 7) and oi is not None: deliver_ordered(chan, oi, full, dst)
        else: handle_payload(full, dst)

# ---------- mods: everything they can reach goes through this list ----------
JOINED = Mine("JOINED", {"on": False})
def mods_join():
    if not JOINED["on"]: JOINED["on"] = True; MODS.fire("player_join", player=MODS.player())
def mods_left():
    if JOINED["on"]: JOINED["on"] = False; MODS.fire("player_leave", player=MODS.player()); MODS.save()
def mods_break(x, y, z, bid, held):
    ok = not MODS.fire("block_break", player=MODS.player(), pos=(x, y, z), block=bid, variant=get_meta(x, y, z), tool=held).cancelled
    if not ok: log("   a mod said no: the block stays")
    return ok
def mods_place(x, y, z, bid, aux):
    ok = not MODS.fire("block_place", player=MODS.player(), pos=(x, y, z), block=bid, variant=aux).cancelled
    if not ok: log("   a mod said no: nothing placed, nothing used up"); send_block(x, y, z, WORLD.get_block(x, y, z), get_meta(x, y, z))
    return ok
def resend_block(x, y, z): send_block(x, y, z, WORLD.get_block(x, y, z), get_meta(x, y, z))
def _mods_item(name):
    if not itemdefs_known(name): raise ValueError(f"no item called {name!r} (all names: mods\\ITEMS.txt)")
def _mods_set(x, y, z, bid, meta):
    if LIFE["on"]: edit_block(x, y, z, bid, meta, particles=False)
    else: WORLD.set_block(x, y, z, bid, meta)                     # nobody in there yet: the change is in the chunks that get sent
def _mods_spawn(what, x, y, z):
    aux = what if isinstance(what, int) else mobs.BY_ID.get(what if ":" in what else "minecraft:" + what, mobs.BY_ID.get("genoa:" + what))
    if aux not in mobs.D: raise ValueError(f"no mob called {what!r} (all names: mods\\ITEMS.txt)")
    return MOBS.spawn(aux, x, y, z)
def _mods_remove(eid):
    if MOBS.live.pop(eid, None): send_game(mobs.pk_remove(eid))
def _mods_info():
    e = plates.active(); a = getattr(WORLD, "adv", None)
    return {"key": e["key"], "kind": e["type"], "style": getattr(WORLD, "style", None), "size": int(e["size"]), "seed": int(e["seed"]), "adventure": a["kind"] if a else None}
MODS.start(players=lambda: [1] if JOINED["on"] else [], player_pos=lambda i: PLAYER["pos"], player_health=lambda i: LIFE["hp"], check_item=_mods_item,
           give=lambda i, name, n: give_item(name, n, count=False), set_health=lambda i, hp: set_health(hp), hurt=lambda i, n: hurt_player(0, n, PLAYER["pos"] or (0, 0, 0), 0),
           mobs=lambda: list(MOBS.live.items()), mob_name=lambda aux: mobs.D[aux][0], mob_lives=lambda i, m: MOBS.live.get(i) is m, mob_hurt=lambda i, m, n: MOBS.hurt(i, m, n, None, loot=True),
           mob_remove=_mods_remove, spawn=_mods_spawn, inside=in_plate, get=lambda x, y, z: (WORLD.get_block(x, y, z), get_meta(x, y, z)), set=_mods_set,
           drop=lambda name, n, pos: drop_item(name, n, pos), world_info=_mods_info)

log(f"bedrock_server listening on UDP {PORT}")
AUTOSAVE = {"at": 0.0, "wait": 1.0}
def autosave():
    """every change to a plate is on the disk about a second later (it used to be written only on leaving)"""
    t = time.time()
    if t < AUTOSAVE["at"] or not (WORLD.dirty and WORLD.save_file): return
    try: WORLD.flush_edits()
    except OSError as e: WORLD.dirty = True; log(f"   autosave failed: {e!r}")
    n = time.time(); AUTOSAVE["at"] = n + max(1.0, (n - t) * 20)      # a plate with very many changes takes longer to write: then a bit less often
s.settimeout(0.04)
def answer_ping(data, dst):
    motd = f"MCPE;Genoa Local;1;1.0;0;10;{GUID};Buildplate;Creative;1;{PORT};{PORT};".encode()
    s.sendto(b"\x1c" + data[1:9] + struct.pack(">Q", GUID) + MAGIC + struct.pack(">H", len(motd)) + motd, dst)
def handle_datagram(data, dst):
    pid = data[0]; st["client"] = dst; CUR.seen = time.time()
    if pid == 0x05:
        s.sendto(b"\x06" + MAGIC + struct.pack(">Q", GUID) + b"\x00" + struct.pack(">H", len(data) + 28), dst)
    elif pid == 0x07:
        mtu = struct.unpack(">H", data[24:26])[0]
        s.sendto(b"\x08" + MAGIC + struct.pack(">Q", GUID) + addr_bytes(*dst) + struct.pack(">H", mtu) + b"\x00", dst)
        log(f"RakNet: open connection, mtu {mtu}")
        # new connection attempt: forget everything about the previous one
        st.update({"dseq": 0, "ridx": 0, "oidx": 0, "sid": 0, "mtu": 1400}); splits.clear(); sent_d.clear()
        enc.update({"on": False, "sendctr": 0, "recvctr": 0}); enc.pop("key", None)
        rx["next"].clear(); rx["held"].clear()
    elif pid in (0xc0, 0xa0):
        cnt = struct.unpack(">H", data[1:3])[0]
        recs = []; j = 3
        for _ in range(cnt):
            if data[j] == 1: recs.append(int.from_bytes(data[j+1:j+4], "little")); j += 4
            else: recs.append((int.from_bytes(data[j+1:j+4], "little"), int.from_bytes(data[j+4:j+7], "little"))); j += 7
        log(("NACK! from client for our datagrams:" if pid == 0xa0 else "ACK from client for our datagrams:"), recs)
        for r in recs:
            for q in (range(r[0], r[1] + 1) if isinstance(r, tuple) else [r]):
                if pid == 0xc0: sent_d.pop(q, None)
                elif q in sent_d: log(f"   resending lost datagram {q}"); send_dgram(sent_d[q])
    elif 0x80 <= pid <= 0x8f:
        s.sendto(b"\xc0" + struct.pack(">H", 1) + b"\x01" + data[1:4], dst)
        parse_frames(data, dst)

def _plate_for_guests():
    """what the guest's game asks its own server about the place it goes to"""
    import buildplates; return buildplates.instance_of(plates.pid(plates.active()))
def _main():
    if os.environ.get("MCE_DOOR", "1") != "0":
        import guests; guests.open_door(TICKETS, log, lambda: HOST.on, PORT, _plate_for_guests, BIND)
    while True:
        autosave()
        wait = min([0.04] + [e[0] - time.time() for e in LATER]); s.settimeout(max(0.001, wait))
        try: data, dst = s.recvfrom(8192)
        except socket.timeout: tick_all(); continue
        except ConnectionResetError: continue                     # Windows: a phone that is gone answered "nobody here"
        if not data: continue
        if ONLY_HERE and dst[0] not in TICKETS and not dst[0].startswith("127."): continue
        if data[0] in (0x01, 0x02): answer_ping(data, dst); continue
        p = player_for(dst)
        if p is None: continue
        tick_all()
        if p in PLAYERS: as_player(p, handle_datagram, data, dst)
if __name__ == "__main__": _main()
