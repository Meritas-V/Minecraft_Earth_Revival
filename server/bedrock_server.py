"""Minimal Bedrock-style server for the Genoa buildplate session (built step by step).
Layer 1: RakNet (UDP 19132).  Layer 2: Bedrock packets in 0xFE zlib batches.
Run: python bedrock_server.py   (second window next to run_server.bat)
Everything the game sends is logged; every packet we send is logged."""
import socket, struct, time, binascii, sys, zlib, os, json, threading, math
MAGIC = bytes.fromhex("00ffff00fefefefefdfdfdfd12345678")
GUID = 0x1122334455667788
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 19132
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("0.0.0.0", PORT))
t0 = time.time()
st = {"dseq": 0, "ridx": 0, "oidx": 0, "sid": 0, "client": None, "mtu": 1400}
splits = {}
os.makedirs("logs", exist_ok=True)

def log(*a): print(f"[{time.time()-t0:7.2f}]", *a, flush=True)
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
sent_d = {}      # datagram sequence number -> frame bytes, kept until the client ACKs it, so a NACK (lost UDP packet) can be answered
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
except ImportError:
    print("!! missing package: run  pip install cryptography"); raise
CIPHER = os.environ.get("BEDROCK_CIPHER", "cfb8").lower()      # ctr | cfb8
ENCRYPT = os.environ.get("BEDROCK_ENCRYPT", "1") != "0"
enc = {"on": False, "sendctr": 0, "recvctr": 0}
def b64u(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def b64u_dec(t): return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))

def make_handshake_packet(login_pkt):
    """parse client's public key from its login chain, build 0x03 packet, set up ciphers"""
    i = 5
    _, i = rd_varint(login_pkt, i)
    cl = struct.unpack("<I", login_pkt[i:i+4])[0]
    chain = json.loads(login_pkt[i+4:i+4+cl])["chain"]
    hdr = json.loads(b64u_dec(chain[0].split(".")[0]))
    client_pub = serialization.load_der_public_key(base64.b64decode(hdr["x5u"]))
    priv = ec.generate_private_key(ec.SECP384R1())
    pub_der = priv.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    salt = os.urandom(16)
    h = b64u(json.dumps({"alg": "ES384", "x5u": base64.b64encode(pub_der).decode()}, separators=(",", ":")).encode())
    p = b64u(json.dumps({"salt": base64.b64encode(salt).decode()}, separators=(",", ":")).encode())
    r, sv = decode_dss_signature(priv.sign((h + "." + p).encode(), ec.ECDSA(hashes.SHA384())))
    jwt = h + "." + p + "." + b64u(r.to_bytes(48, "big") + sv.to_bytes(48, "big"))
    shared = priv.exchange(ec.ECDH(), client_pub)
    key = hashlib.sha256(salt + shared).digest()
    iv = key[:12] + b"\x00\x00\x00\x02" if CIPHER == "ctr" else key[:16]
    mode = (lambda: modes.CTR(iv)) if CIPHER == "ctr" else (lambda: modes.CFB8(iv))
    enc["key"] = key
    enc["enc"] = Cipher(algorithms.AES(key), mode()).encryptor()
    enc["dec"] = Cipher(algorithms.AES(key), mode()).decryptor()
    log(f"   encryption prepared (cipher={CIPHER}); client key {hdr['x5u'][:24]}...")
    return b"\x03" + wr_string(jwt)

def checksum(counter, payload):
    return hashlib.sha256(struct.pack("<Q", counter) + payload + enc["key"]).digest()[:8]

# ---------- Bedrock layer ----------
PKT_NAMES = {0x01: "Login", 0x02: "PlayStatus", 0x03: "ServerToClientHandshake", 0x04: "ClientToServerHandshake",
             0x05: "Disconnect", 0x06: "ResourcePacksInfo", 0x07: "ResourcePackStack", 0x08: "ResourcePackClientResponse",
             0x09: "Text", 0x0a: "SetTime", 0x0b: "StartGame"}
try:
    _pj = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "Recompiled", "data", "packets.json")))
    for _k, _v in _pj.items(): PKT_NAMES.setdefault(int(_k), _v["name"].replace("Packet", ""))
except Exception as _e:
    pass
def send_game(*packets):
    body = b"".join(wr_varint(len(p)) + p for p in packets)
    for p in packets: log(f"  >> send packet 0x{p[0]:02x} {PKT_NAMES.get(p[0],'?')} len={len(p)} {hx(p, 40)}")
    comp = zlib.compress(body)
    if enc["on"]:
        comp = enc["enc"].update(comp + checksum(enc["sendctr"], comp)); enc["sendctr"] += 1
    send_reliable(b"\xfe" + comp)

def pk_play_status(status): return b"\x02" + struct.pack(">i", status)

# ---------- hotbar for the client (10 Dec): GenoaInventoryData (128) is a two-way packet; the client sends it when the inventory closes,
# and its reader (026eefa4) is what a real game server would use to hand the player's hotbar over. Same JSON shape the client sends. ----------
SEND_INV = os.environ.get("BEDROCK_SEND_INV", "1") != "0"
CAT_LOC = {"Construction": ("inventory.category.construction", 2), "Items": ("inventory.category.items", 5)}
def pk_genoa_inventory():
    here = os.path.dirname(os.path.abspath(__file__))
    sv = json.load(open(os.path.join(here, "player_save.json"), encoding="utf-8"))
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

def send_world(requested):
    r = max(1, min(requested, SERVER_RADIUS))
    log(f"   client asked chunk radius {requested}; answering {r}, sending {(2*r+1)**2} {KIND} chunks + PlayStatus(PlayerSpawn)")
    send_game(pk_chunk_radius_updated(r))
    if GPK_SETTINGS != "0": gpk_send(pk_gpk_settings(), "GameplaySettings 0x94")
    send_game(pk_chunk_publisher(0, 5, 0, r * 16))
    if TERRAIN and FLOOR:
        chunks = [pk_full_chunk(cx, cz, WORLD.payload(cx, cz)) for cz in range(-r, r + 1) for cx in range(-r, r + 1)]
    else:
        payload = floor_chunk_payload() if FLOOR else empty_chunk_payload()
        chunks = [pk_full_chunk(cx, cz, payload) for cz in range(-r, r + 1) for cx in range(-r, r + 1)]
    if SEND_CHUNKS:
        for i in range(0, len(chunks), 2): send_game(*chunks[i:i+2])
    if SEND_SPAWN:
        if SPAWN_DELAY > 0:
            log(f"   PlayStatus(PlayerSpawn) will be sent in {SPAWN_DELAY:.0f}s")
            threading.Timer(SPAWN_DELAY, lambda: (log("   >> sending delayed PlayStatus(PlayerSpawn)"), send_game(pk_play_status(3)))).start()
        else:
            send_game(pk_play_status(3))      # 3 = player spawn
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
try: rid_map = json.load(open(RID_FILE))
except Exception: pass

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
    send_game(pk_full_chunk(x >> 4, z >> 4, WORLD.payload(x >> 4, z >> 4)))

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
    resend_chunk(x, z); return "chunk resend"

RESYNC_INV = [0.0]
def resync_target(ev, why=""):
    """the client places a held block locally the moment you tap; if the server does NOT place it (hold, drag, refused) send the real block back so no ghost block stays on the client"""
    try:
        hb = ev.get("held", 0)
        if not (0 < hb < 256 and hb != 58): return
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
    WORLD.set_block(x, y, z, bid, meta)
    how = send_block(x, y, z, bid, meta)
    log(f"   EDIT set ({x},{y},{z}) = legacy {bid}:{meta} via {how}")
    if physics: phys_schedule(x, y, z)

HELD = {"block": None, "slot": None, "aux": 0}      # legacy block id of the hotbar item the player last selected (None = use BEDROCK_PLACE_ID)

STATS = {"animate": 0}
HUD_RESELECT = os.environ.get("BEDROCK_HUD_RESELECT", "0") == "1"      # after the interact button deselects the hotbar, send the client a MobEquipment for the held block slot so the highlight returns
HUD_RESELECT_DELAY = float(os.environ.get("BEDROCK_HUD_RESELECT_DELAY", "0.15"))
def hud_reselect():
    try:
        s, bid = HELD.get("slot"), HELD.get("block")
        if s is None or not bid: return
        sv = json.load(open(SAVE_PATH, encoding="utf-8")); hb = sv.get("hotbar", [])
        cnt = hb[s]["count"] if s < len(hb) and hb[s] else 1
        pkt = b"\x1f" + wr_varint(1) + wr_varint(zz32(bid)) + wr_varint(zz32(cnt & 0xff)) + b"\x00\x00\x00\x00" + bytes([s, s, 0])
        send_game(pkt); log(f"   HUD: re-selected hotbar slot {s} (block {bid}) so it stays highlighted in interact mode")
    except Exception as e: log(f"   hud_reselect failed: {e!r}")
def handle_equip(pkt):
    """MobEquipment: window 0 = a hotbar slot was selected, window 125 (0x7d) = the client's own pickup/interact/punch tool item (2258/2259/2261)"""
    try:
        _, i = rd_varint(pkt, 1); iid, i = rd_varint(pkt, i); iid = zz_dec(iid)
        win = pkt[-1]
        if win == 0x7d:
            log(f"   HUD tool item {iid} equipped ({ {2258: 'pickup', 2259: 'interact', 2261: 'punch'}.get(iid, '?') } mode)")
            if iid == 2259 and HUD_RESELECT and HELD["block"] and HELD["slot"] is not None:
                threading.Timer(HUD_RESELECT_DELAY, hud_reselect).start()      # 13 Dec: put the highlight back on the held block slot
            return
        if 0 < iid < 256 and iid != 58: HELD["block"] = iid; HELD["slot"] = pkt[-2]; log(f"   hotbar: selected block item {iid} -> will place legacy block {iid}")
        else:
            HELD["block"] = None; HELD["slot"] = pkt[-2]      # 11 Dec: a tool/food/empty slot is selected -> interact taps place nothing
            if iid: log(f"   hotbar: selected item {iid} (not a block) -> nothing to place")
    except Exception as e: log(f"   cannot decode MobEquipment: {e!r}")

def handle_tap(pkt):
    try:
        i = 1
        t, i = rd_varint(pkt, i)                    # transaction type (2 = UseItem)
        n, i = rd_varint(pkt, i)                    # inventory action count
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
            if 0 < held < 256 and held != 58: HELD["block"] = held        # a block item in the hotbar: remember it for placing (58 = crafting table crashes the client)
        if True:
            fl = struct.unpack("<6f", pkt[i:i+24]); i += 24
            rid, i = rd_varint(pkt, i)
            cur = WORLD.get_block(x, y, z)
            key = f"{cur}:{get_meta(x, y, z)}"
            if not LAYERTEST: rid_map.setdefault(key, [])
            if not (RIDTEST or LAYERTEST) and a == 0 and rid > 0 and rid not in rid_map[key]: rid_map[key].append(rid); json.dump(rid_map, open(RID_FILE, "w"))
            log(f"   TAP type={t} n={n} action={a} extra={extra} block=({x},{y},{z}) face={face} slot={slot} held={held} player=({fl[0]:.2f},{fl[1]:.2f},{fl[2]:.2f}) click=({fl[3]:.2f},{fl[4]:.2f},{fl[5]:.2f}) runtimeId={rid} (legacy block there: {cur})")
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
NEEDS_TOOL = {1, 4, 14, 15, 16, 21, 22, 24, 41, 42, 45, 49, 56, 57, 73, 87, 133, 152, 173}     # stone-like: much slower without a pickaxe
DEFAULT_HARD = 1.5
BREAK_SCALE = float(os.environ.get("BEDROCK_BREAK_SCALE", "1.0"))   # 1.0 = vanilla by-hand times; lower = faster
BREAK_MAX = float(os.environ.get("BEDROCK_BREAK_MAX", "12.0"))       # cap in seconds until tools exist
PLANTS = {6, 31, 32, 37, 38, 39, 40}
FALLING = {12, 13}

def break_seconds(bid, tool=None):
    h = HARD.get(bid, DEFAULT_HARD)
    if h < 0: return None                                           # unbreakable
    t = h * (5.0 if bid in NEEDS_TOOL else 1.5) * BREAK_SCALE
    return min(t, BREAK_MAX)

def pk_level_event(ev, x, y, z, data):
    return b"\x19" + wr_varint_s(ev) + struct.pack("<3f", x, y, z) + wr_varint_s(data)
brk = {"cur": None}

CRACKS = os.environ.get("BEDROCK_CRACKS", "1") != "0"        # 0 = send no LevelEvent 3600/3601/3602 (sound A/B test)
PARTICLES = os.environ.get("BEDROCK_PARTICLES", "1") != "0"  # 0 = send no LevelEvent 2001 destroy particles (sound A/B test)
def crack_start(x, y, z, dur):
    if not CRACKS: return
    ticks = max(1, int(dur * 20))
    send_game(pk_level_event(3600, x + 0.5, y + 0.5, z + 0.5, 65535 // ticks))          # START_BLOCK_CRACKING
def crack_progress(x, y, z, frac):
    if not CRACKS: return
    send_game(pk_level_event(3602, x + 0.5, y + 0.5, z + 0.5, int(max(0.0, min(1.0, frac)) * 65535)))   # UPDATE_BLOCK_CRACKING: client only draws cracks from this
def crack_stop(x, y, z):
    if not CRACKS: return
    send_game(pk_level_event(3601, x + 0.5, y + 0.5, z + 0.5, 0))                       # STOP_BLOCK_CRACKING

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
    _, d = WORLD.chunk(x >> 4, z >> 4); return d[((x & 15) * 16 + (z & 15)) * terrain.H + y]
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
inp = {"burst": [], "spin_t": -99.0, "yaw": None, "held": False}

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
HIT_CAP = 0.6          # one hit never counts for more than this many seconds of progress (taps and held repeats both work)
hit = {"pos": None, "prog": 0.0, "last": 0.0}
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
def give_drop(bid, held):
    if not DROPS_ON: return
    if itemdefs.FULL:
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
    try:
        import game_state
        sv = game_state.load(); o = game_state.owned(sv); o[name] = o.get(name, 0) + cnt; sv["owned"] = o
        tmp = SAVE_PATH + ".tmp"; json.dump(sv, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, SAVE_PATH)
        send_game(pk_genoa_inventory()); log(f"   DROP +{cnt} {name} (now {o[name]} in total)")
    except Exception as e: log(f"   drop failed: {e!r}")

BREAK_MODE = os.environ.get("BEDROCK_BREAK_MODE", "server")   # client = the client counted the damage itself (catalog health/blockDamage) -> break on the first action=2; server = our own HIT timer
taps_on = {"pos": None, "n": 0}
def do_break(x, y, z, held=0):
    if BREAK_MODE == "client":
        cur = WORLD.get_block(x, y, z)
        if is_falling_cell(x, y, z): log("   falling block cannot be broken"); return
        if cur == 0 or y == WORLD.y0 or not in_plate(x, y, z): log("   nothing to break (air / floor / outside)"); return
        if HARD.get(cur, DEFAULT_HARD) < 0: log(f"   block {cur} cannot be broken"); return
        taps_on["n"] = taps_on["n"] + 1 if taps_on["pos"] == (x, y, z) else 1; taps_on["pos"] = (x, y, z)
        log(f"   CLIENT BREAK ({x},{y},{z}) block {cur} held={held}: break message #{taps_on['n']} for this block, swings so far {STATS['animate']}")
        edit_block(x, y, z, 0); taps_on["pos"] = None; give_drop(cur, held); return
    return do_break_server(x, y, z, held)
def do_break_server(x, y, z, held=0):
    cur = WORLD.get_block(x, y, z)
    if is_falling_cell(x, y, z): log("   falling block cannot be broken"); return
    if cur == 0 or y == WORLD.y0: log("   nothing to break (air or bedrock floor)"); return
    T = hit_seconds(cur, held)
    if T is None or not in_plate(x, y, z): log(f"   block {cur} at ({x},{y},{z}) cannot be broken"); return
    now = time.time(); pos = (x, y, z)
    if hit["pos"] != pos or now - hit["last"] > 1.0:
        if hit["pos"] and hit["pos"] != pos: crack_stop(*hit["pos"])
        hit.update(pos=pos, prog=0.0, last=now); dt = 0.35; crack_start(x, y, z, T)
    else: dt = min(now - hit["last"], HIT_CAP)
    hit["last"] = now; hit["prog"] += dt / T
    if GPK_HIT: gpk_send(pk_gpk_hit(x, y, z), f"BlockHitNoDamage 0x95 ({x},{y},{z})")
    log(f"   HIT ({x},{y},{z}) block {cur} held={held} needs {T:.2f}s -> {min(hit['prog'], 1.0) * 100:.0f}%")
    if hit["prog"] >= 1.0:
        hit.update(pos=None, prog=0.0); edit_block(x, y, z, 0); crack_stop(x, y, z); give_drop(cur, held)
        if GPK_DESTROY: gpk_send(pk_gpk_destroy(x, y, z, cur), f"BlockDestroy 0x8d ({x},{y},{z})")
    else: crack_progress(x, y, z, hit["prog"])

# ---------- hotbar state shared with the REST backend through player_save.json (11 Dec) ----------
SAVE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "player_save.json")
CONSUME = os.environ.get("BEDROCK_CONSUME", "1") != "0"
def save_hotbar(hb):
    try:
        sv = json.load(open(SAVE_PATH, encoding="utf-8")); sv["hotbar"] = hb
        tmp = SAVE_PATH + ".tmp"; json.dump(sv, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, SAVE_PATH)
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
        try: prev = json.load(open(SAVE_PATH, encoding="utf-8")).get("hotbar")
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
        sv = json.load(open(SAVE_PATH, encoding="utf-8")); hb = sv.get("hotbar", [])
        if s >= len(hb) or not hb[s] or hb[s]["count"] <= 0: log(f"   hotbar slot {s} is empty -> no placement"); return False
        hb[s]["count"] -= 1
        try:
            import game_state
            nm = game_state.ID_ITEM.get(hb[s]["id"])
            if nm:
                o = game_state.owned(sv); o[nm] = max(0, o.get(nm, 0) - 1); sv["owned"] = o
        except Exception as e: log(f"   total not reduced: {e!r}")
        if hb[s]["count"] <= 0: hb[s] = None
        sv["hotbar"] = hb; tmp = SAVE_PATH + ".tmp"; json.dump(sv, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, SAVE_PATH); send_game(pk_genoa_inventory()); log(f"   hotbar slot {s}: {hb[s]['count'] if hb[s] else 0} left")
    except Exception as e: log(f"   consume failed: {e!r}")
    return True

def place_meta(bid, aux, face):
    """meta the placed block gets: the item's aux (wool colour, planks type...) plus the bits that depend on the clicked face"""
    if bid in (17, 162): return (aux & 3) | (0 if face in (0, 1) else (4 if face in (4, 5) else 8))        # logs: axis
    if bid in (44, 158, 182): return (aux & 7) | (8 if face == 0 else 0)                                   # slabs: top half when clicked from below
    if bid in (50, 75, 76): return {1: 5, 2: 4, 3: 3, 4: 2, 5: 1}.get(face, 5)                             # torches: 5 = on the floor, 1..4 = on a wall
    if bid == 65: return face if face >= 2 else 2                                                           # ladder: the wall it hangs on
    return aux

REPLACEABLE = {0, 8, 9, 10, 11, 31, 32, 78}      # 13 Dec: a block can be placed INTO air, water, lava, tall grass, dead bush and snow layers (as in vanilla)
def do_place(x, y, z, face):
    dx, dy, dz = FACE_OFF.get(face, (0, 1, 0)); tx, ty, tz = x + dx, y + dy, z + dz
    if is_falling_cell(x, y, z): log("   clicked a falling block -> no placement"); return
    if WORLD.get_block(x, y, z) == 0:
        log(f"   clicked an empty cell ({x},{y},{z}) -> no placement"); return
    if is_falling_cell(tx, ty, tz): log("   a block is falling through that cell -> no placement"); return
    if WORLD.get_block(tx, ty, tz) in REPLACEABLE:
        if not HELD["block"] and not PLACE_DEFAULT: log("   no block selected in the hotbar -> nothing placed"); return
        if not can_edit(tx, ty, tz): log(f"   ({tx},{ty},{tz}) is outside the plate -> nothing placed, nothing consumed"); return
        if HELD["block"] and not consume_held(): return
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
        if 0 < hb < 256 and hb != 58:
            HELD["block"] = hb; HELD["aux"] = ev.get("aux", 0); do_place(ev["x"], ev["y"], ev["z"], ev["face"])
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
    c = brk["cur"]
    if c:
        if time.time() - c["last"] > CHAIN_GAP + 0.2: break_stop("finger lifted")
        elif time.time() - c["start"] >= c["dur"]: break_finish()
        elif time.time() - c["prog"] >= 0.08:
            c["prog"] = time.time(); crack_progress(*c["pos"], (time.time() - c["start"]) / c["dur"])
    phys_run()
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

def handle_player_action(pkt):
    try:
        i = 1
        eid, i = rd_varint(pkt, i); act, i = rd_varint(pkt, i); act = zz_dec(act)
        x, i = rd_varint(pkt, i); x = zz_dec(x); y, i = rd_varint(pkt, i); z, i = rd_varint(pkt, i); z = zz_dec(z)
        face, i = rd_varint(pkt, i); face = zz_dec(face)
        log(f"   PLAYER ACTION entity={eid} action={act} block=({x},{y},{z}) face={face}")
    except Exception as e:
        log(f"   cannot decode PlayerAction: {e!r} {hx(pkt, 48)}")

def on_game_packet(pkt):
    pid = pkt[0]
    log(f"<< game packet 0x{pid:02x} {PKT_NAMES.get(pid,'?')} len={len(pkt)} {hx(pkt, 48)}")
    open(f"logs/bs_in_{int(time.time()*1000)}_{pid:02x}.bin", "wb").write(pkt)
    if pid == 0x01:
        proto = struct.unpack(">I", pkt[1:5])[0]; log(f"   LOGIN protocol={proto}")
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
    elif pid == 0x1f: handle_equip(pkt)
    elif pid == 0x2c: STATS["animate"] += 1
    elif pid == 0x80: handle_inventory_data(pkt)
    elif pid == 0x81:      # GenoaOpenInventory (129): the client sends it when the inventory screen opens -> answer with the full inventory (GenoaInventoryData)
        log("   client opened the inventory -> sending GenoaInventoryData")
        try: send_game(pk_genoa_inventory())
        except Exception as e: log(f"   inventory reply failed: {e!r}")
    elif pid == 0x89: note_transform(pkt)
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
    elif pid == 0x15: log("RakNet: client DISCONNECT")
    elif pid == 0xfe: on_game_frame(p)
    else: log(f"   frame id=0x{pid:02x} {hx(p)}")

# Reliable-ordered frames from the client must be handled strictly in order and only once: the game stream is a CFB8 cipher with a
# running checksum counter, so one late retransmit processed out of order (or twice) desyncs everything after it.
rx = {"next": {}, "held": {}}      # per ordering channel: next expected order index, frames waiting for their turn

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

log(f"bedrock_server listening on UDP {PORT}")
s.settimeout(0.04)
while True:
    try: data, dst = s.recvfrom(8192)
    except socket.timeout:
        if st.get("client"):
            try: tick_input()
            except Exception as e: log(f'   input tick error {e!r}')
        continue
    pid = data[0]; st["client"] = dst
    try: tick_input()
    except Exception as e: log(f'   input tick error {e!r}')
    if pid in (0x01, 0x02):
        motd = f"MCPE;Genoa Local;1;1.0;0;10;{GUID};Buildplate;Creative;1;{PORT};{PORT};".encode()
        s.sendto(b"\x1c" + data[1:9] + struct.pack(">Q", GUID) + MAGIC + struct.pack(">H", len(motd)) + motd, dst)
    elif pid == 0x05:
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
