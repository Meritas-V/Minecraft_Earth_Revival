"""Friends on your plate. The host's phone runs the plate, the guest's phone keeps his own things.
The guest's app knocks at the door of the host's app (TCP, one line of JSON per message) with the code from the invite and hands over what he carries.
From then on his game talks straight to the host's plate server (bedrock_server.py), and the door sends every change of his things home at once, so nothing is lost when somebody walks away.
  guest -> host   {"code", "name", "save": {hotbar, owned}, "state": {health}}
  host -> guest   {"ok": true, "port", "plate"}   or   {"ok": false, "why"}
  host -> guest   {"save", "state", "did": [...]}   again and again          {"bye": true}   at the end
The code is made new for every visit to a plate (invite.json). notes MULTIPLAYER.txt"""
import hmac, json, os, secrets, socket, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); INVITE = os.path.join(HERE, "invite.json"); ROOM = os.path.join(HERE, "guests")
DOOR = int(os.environ.get("MCE_DOOR_PORT", "19533")); MOST = 1 << 20; MANY = int(os.environ.get("MCE_GUESTS", "3"))

def new_invite():
    """for the QR code. Called when the host opens a plate"""
    c = secrets.token_hex(8)
    with open(INVITE + ".tmp", "w") as fh: json.dump({"code": c, "t": int(time.time())}, fh)
    os.replace(INVITE + ".tmp", INVITE); print(f"           [invite] the QR code says {invite_text()}", flush=True); return c
def invite_text():
    """what the QR code says: EARTH1.<my addresses>.<code>. The game shows the server record's playerJoinCode as the code and hands a scanned one back as "id" (0327a064, 02e5e988)"""
    c = invite(); a = addresses(); return ".".join(["EARTH1", *("%02X%02X%02X%02X" % tuple(map(int, i.split("."))) for i in a[:3]), c]) if c and a else None
def addresses():
    """my addresses in a home network or hotspot, no internet needed"""
    if os.environ.get("MCE_INVITE_IP"): return [os.environ["MCE_INVITE_IP"]]
    l = []
    try:                                                          # Linux and Android: ask every network card (SIOCGIFADDR)
        import fcntl, struct; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try: names = [n for _, n in socket.if_nameindex()]
        except OSError: names = []                                # newer Androids do not tell an app: try the usual names
        for n in names or ["wlan0", "wlan1", "wlan2", "swlan0", "ap0", "ap_br_wlan0", "ap_br_swlan0", "softap0", "eth0", "bt-pan"]:
            try: l.append((n, socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", n[:15].encode()))[20:24])))
            except OSError: pass
        s.close()
    except (ImportError, OSError):
        try: l = [("", i) for i in socket.gethostbyname_ex(socket.gethostname())[2]]
        except OSError: pass
    home = lambda i: i.startswith(("192.168.", "10.")) or i.startswith("172.") and 16 <= int(i.split(".")[1]) < 32
    l = [(n, i) for n, i in l if home(i) and not n.startswith(("rmnet", "ccmni", "dummy"))]          # not the mobile network, nobody can reach us there
    return [i for _, i in sorted(l, key=lambda q: (not q[1].startswith("192.168."), not q[0].startswith(("wlan", "ap", "swlan"))))]
def read_text(t):
    """-> addresses, code"""
    p = str(t).strip().split("."); return [".".join(str(int(h[k:k + 2], 16)) for k in (0, 2, 4, 6)) for h in p[1:-1] if len(h) == 8], p[-1]
def invite():
    try:
        with open(INVITE) as fh: return json.load(fh)["code"]
    except (OSError, ValueError, KeyError): return None
class Line:
    """a connection that speaks in lines of JSON"""
    def __init__(self, c): self.c, self.rest = c, b""
    def send(self, d): self.c.sendall(json.dumps(d).encode() + b"\n")
    def read(self, wait):
        self.c.settimeout(wait)
        while b"\n" not in self.rest:
            b = self.c.recv(65536)
            if not b: raise ConnectionError("the other side hung up")
            self.rest += b
            if len(self.rest) > MOST: raise ValueError("far too long")
        l, self.rest = self.rest.split(b"\n", 1); return json.loads(l)
def _clean(save):
    """only what a save may hold: known items, whole numbers"""
    import game_state
    own = {k: max(0, min(int(v), 10 ** 6)) for k, v in (save.get("owned") or {}).items() if k in game_state.ITEM_ID and isinstance(v, (int, float))}; hb = []
    for h in (save.get("hotbar") or [])[:7]: hb.append({"count": max(1, min(int(h["count"]), 64)), "id": h["id"], "instanceId": None} if h and h.get("id") in game_state.ID_ITEM else None)
    return {"hotbar": hb + [None] * (7 - len(hb)), "owned": own}
def _read(p):
    try:
        with open(p, encoding="utf-8") as fh: return json.load(fh)
    except (OSError, ValueError): return {}

# ---------------------------------------------------------------- the host's side, runs inside bedrock_server.py
def open_door(tickets, log, host_is_in, port, plate, bind="0.0.0.0"):
    """tickets: address -> ticket, bedrock_server lets exactly these addresses in"""
    def one(c, ip):
        l, t = Line(c), None
        try:
            h = l.read(10); code = invite()
            if not code or not hmac.compare_digest(str(h.get("code", "")), code): time.sleep(1); l.send({"ok": False, "why": "wrong code"}); log(f"   DOOR: {ip} has a wrong code"); return
            if not host_is_in(): l.send({"ok": False, "why": "the host is not on a plate"}); return
            if ip not in tickets and len(tickets) >= MANY: l.send({"ok": False, "why": "full"}); return
            os.makedirs(ROOM, exist_ok=True); base = os.path.join(ROOM, secrets.token_hex(4)); t = {"save": base + ".save.json", "state": base + ".state.json", "name": "".join(q for q in str(h.get("name") or "Guest") if q.isprintable())[:24]}
            save, hp = _clean(h.get("save") or {}), (h.get("state") or {}).get("health", 20)
            for p, d in ((t["save"], save), (t["state"], {"health": max(1.0, min(20.0, float(hp))), "eaten": 0})):
                with open(p, "w", encoding="utf-8") as fh: json.dump(d, fh)
            old = tickets.get(ip)
            if old: old["gone"] = True
            tickets[ip] = t; l.send({"ok": True, "port": port, "plate": plate()}); log(f"   DOOR: {t['name']} may come in from {ip}")
            seen, since, state, said = os.stat(t["save"]).st_mtime_ns, time.time(), _read(t["state"]), time.time()
            while True:
                time.sleep(.15); p, over = t.get("player"), t.get("gone") or (not t.get("player") and time.time() - since > 90) or not host_is_in(); m = {}
                now = os.stat(t["save"]).st_mtime_ns
                if now != seen or over:
                    d = _read(t["save"])
                    if d: seen = now; m["save"] = {"hotbar": d.get("hotbar"), "owned": d.get("owned")}
                s = _read(t["state"])
                if s and s != state: state = s; m["state"] = s
                if p and p.counts: did, p.counts = p.counts, []; m["did"] = did
                if over: m["bye"] = True
                if m or time.time() - said > 5: l.send(m); said = time.time()
                if over: return
        except (ConnectionError, socket.timeout): log(f"   DOOR: {t['name'] if t else ip} is gone, connection closed")
        except (OSError, ValueError, KeyError, TypeError) as ex: log(f"   DOOR: {ip}: {ex!r}")
        finally:
            if t:
                t["gone"] = True
                if tickets.get(ip) is t: del tickets[ip]
                for p in (t["save"], t["state"]):
                    try: os.remove(p)
                    except OSError: pass
            c.close()
    def run():
        d = socket.socket(); d.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try: d.bind((bind, DOOR)); d.listen(4)
        except OSError as ex: log(f"   DOOR: no guests possible, port {DOOR}: {ex!r}"); return
        log(f"   DOOR: friends can knock on TCP {DOOR}")
        while True:
            c, a = d.accept(); threading.Thread(target=one, args=(c, a[0]), daemon=True).start()
    threading.Thread(target=run, daemon=True).start()

# ---------------------------------------------------------------- the guest's side, runs inside mock_server.py
VISIT = {}
def visit(ip, code, name="Guest", port=DOOR, on_bye=None, source=None):
    """knock, hand over a copy of my things -> the host's answer. A thread brings home every change until the visit is over. Only differences are booked, so what
    my own menus do in the meantime (crafting...) stays right"""
    import game_state
    c = socket.create_connection((ip, port), 6, source_address=source); l = Line(c); sv = game_state.load(); mine = {"hotbar": game_state.fit_hotbar(sv), "owned": dict(game_state.owned(sv))}
    l.send({"code": code, "name": name, "save": mine, "state": _read(os.path.join(HERE, "player_state.json"))}); r = l.read(10)
    if not r.get("ok"): c.close(); return r
    last = {k: int(v) for k, v in mine["owned"].items()}
    def book(m):
        nonlocal last
        import journal, stats
        if m.get("save"):
            new = m["save"].get("owned") or {}; sv = game_state.load(); o = game_state.owned(sv)
            for k in set(new) | set(last):
                if k in game_state.ITEM_ID and new.get(k, 0) != last.get(k, 0): o[k] = max(0, o.get(k, 0) + new.get(k, 0) - last.get(k, 0))
            sv["owned"], sv["hotbar"], last = o, m["save"].get("hotbar") or [], dict(new); game_state.store(sv)
        if m.get("state"): game_state.write_whole(os.path.join(HERE, "player_state.json"), json.dumps({"health": m["state"]["health"], "eaten": _read(os.path.join(HERE, "player_state.json")).get("eaten", 0)}))
        for d in m.get("did") or []:
            if d[0] == "count" and 3 <= len(d) <= 5 and str(d[1]) in ("get", "place", "kill", "eat", "place_mob"): stats.add(str(d[1]), str(d[2])[:60], *(int(v) for v in d[3:]))
            elif d[0] == "log" and d[1] == "PlayerDied": journal.log("PlayerDied")
    def listen():
        try:
            while True:
                m = l.read(20); book(m)
                if m.get("bye"): break
        except (OSError, ValueError, KeyError, TypeError) as ex: print(f"           [visit] over: {ex!r}", flush=True)
        c.close(); VISIT.clear(); print("           [visit] everything is home again", flush=True)
        if on_bye: on_bye()
    VISIT.update(ip=ip, port=r["port"], plate=r["plate"], server={**(r["plate"] or {}), "ipV4Address": ip, "fqdn": ip, "port": r["port"]}); threading.Thread(target=listen, daemon=True).start(); return r

def handle(method, path, body_text):
    import challenges
    if method == "POST" and path == "/api/v1.1/multiplayer/join/instances":
        try: t = json.loads(body_text or "{}").get("id", ""); ips, code = read_text(t)
        except (ValueError, AttributeError): t, ips, code = "", [], ""
        if VISIT: print("           [visit] already on somebody's plate", flush=True); return 409, challenges.env(None)
        src = os.environ.get("MCE_DOOR_SOURCE"); r = {"ok": False, "why": "this is not one of our invites"}
        for ip in ips:
            try: r = visit(ip, code, os.environ.get("MCE_NAME") or "Friend", source=(src, 0) if src else None); break
            except (OSError, ValueError) as ex: r = {"ok": False, "why": f"{ip} does not answer ({ex!r}). Same Wi-Fi or hotspot?"}
        print(f"           [visit] scanned {t[:9]}...: " + (f"in, the plate is at {VISIT['ip']}:{r['port']}" if r["ok"] else "no: " + r["why"]), flush=True)
        return (200, challenges.env(VISIT["server"])) if r["ok"] else (404, challenges.env(None))
    if method == "GET" and VISIT and path == "/api/v1.1/multiplayer/partitions/{partitionId}/instances/{instanceId}".format(**VISIT["server"]): return 200, challenges.env(VISIT["server"])
    return None
