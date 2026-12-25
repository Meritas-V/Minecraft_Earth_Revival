#!/usr/bin/env python3
"""
Logging mock backend for the Minecraft Earth recon.

It does NOT try to be a real server yet. It answers every request with
200 + {} and writes down everything the game sends, so we can see which
endpoints it asks for and in what order.

  python mock_server.py

Ports (each one stands in for one hostname that patch_apk.py redirects):
  8081 -> locator.mceserv.net
  8082 -> genoasvcdev.azureedge.net
  8083 -> meeservices-staging.azurewebsites.net
  8084 -> <titleId>.playfabapi.com  (the game calls  /pf/<titleId>.playfabapi.com/Client/...  - see playfab_payload)

Log: logs/requests.jsonl (one JSON object per request) + console summary.

Canned replies (optional): drop a file at
  responses/<label>/<METHOD>_<path with / replaced by _>.json
or responses/<label>/default.json and it is served instead of {}.
"""
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGDIR = HERE / "logs"
RESP = HERE / "responses"
LOGDIR.mkdir(exist_ok=True)
RESP.mkdir(exist_ok=True)
LOGFILE = LOGDIR / "requests.jsonl"
if __import__("os").environ.get("EARTH_PHONE") and LOGFILE.exists() and LOGFILE.stat().st_size > 4_000_000: LOGFILE.replace(LOGDIR / "requests_old.jsonl")      # room is short on the phone

PORTS = {8081: "locator", 8082: "genoasvc", 8083: "staging", 8084: "playfab"}
NICKNAME = "Meritas"   # the player name the fake PlayFab account reports
lock = threading.Lock()
BISECT_N = 0
CAT_N = 0


def static_file(path, in_app):
    """-> (file, where it starts, how long). On the phone the big pack stays inside the app's own .apk (stored there without compression), no second copy"""
    import os, struct, zipfile
    if path.is_file(): return str(path), 0, path.stat().st_size
    apk = os.environ.get("EARTH_PHONE") and os.environ.get("MCE_APK")
    if not apk: return None
    try:
        with zipfile.ZipFile(apk) as z: i = z.getinfo(in_app)
    except KeyError: return None
    if i.compress_type != zipfile.ZIP_STORED: return None
    with open(apk, "rb") as fh: fh.seek(i.header_offset); n, x = struct.unpack("<HH", fh.read(30)[26:30])
    return apk, i.header_offset + 30 + n + x, i.file_size


def safe(s):
    return "".join(c if c.isalnum() or c in "-._" else "_" for c in s).strip("_") or "root"


def read_body(h):
    if "chunked" in (h.headers.get("Transfer-Encoding") or "").lower():
        out = b""
        while True:
            size = int(h.rfile.readline().split(b";")[0].strip() or b"0", 16)
            if size == 0:
                h.rfile.readline()
                return out
            out += h.rfile.read(size)
            h.rfile.readline()
    n = int(h.headers.get("Content-Length") or 0)
    return h.rfile.read(n) if n else b""


# ---------------------------------------------------------------- fake PlayFab ----
import datetime
import hashlib


def _iso(delta_hours=0):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=delta_hours)
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def playfab_payload(path, body_txt):
    """Answer PlayFab calls. Real PlayFab format: {"code":200,"status":"OK","data":{...}}"""
    p = path.split("?")[0]
    api = p.split(".playfabapi.com", 1)[-1] or p          # '/Client/LoginWithCustomID'
    try:
        req = json.loads(body_txt) if body_txt else {}
    except Exception:
        req = {}
    ident = req.get("CustomId") or req.get("AndroidDeviceId") or req.get("XboxToken") or "meritas"
    pid = hashlib.sha1(("pf:" + str(ident)).encode()).hexdigest()[:16].upper()
    eid = hashlib.sha1(("ent:" + str(ident)).encode()).hexdigest()[:16].upper()
    title = req.get("TitleId") or "11509"
    ticket = f"{pid}--{eid}--{hashlib.sha1(b'tk' + pid.encode()).hexdigest().upper()}--{hashlib.sha1(b'tk2' + pid.encode()).hexdigest().upper()[:16]}"
    entity = {"Id": eid, "Type": "title_player_account", "TypeString": "title_player_account"}
    entity_token = {"EntityToken": "NHxMeritasLocalEntityToken" + eid, "TokenExpiration": _iso(24), "Entity": entity}
    if "/Login" in api:        # LoginWithCustomID, LoginWithXbox, LoginWithAndroidDeviceID, ...
        data = {
            "SessionTicket": ticket,
            "PlayFabId": pid,
            "NewlyCreated": False,
            "SettingsForUser": {"NeedsAttribution": False, "GatherDeviceInfo": True, "GatherFocusInfo": True},
            "LastLoginTime": _iso(),
            "InfoResultPayload": {
                "AccountInfo": {
                    "PlayFabId": pid, "Created": _iso(-24 * 30),
                    "TitleInfo": {"DisplayName": NICKNAME, "Origination": "CustomId", "Created": _iso(-24 * 30),
                                  "LastLogin": _iso(), "FirstLogin": _iso(-24 * 30), "isBanned": False,
                                  "TitlePlayerAccount": entity},
                    "PrivateInfo": {}, "CustomIdInfo": {"CustomId": str(ident)},
                },
                "PlayerProfile": {"PublisherId": "0000000000000000", "TitleId": str(title), "PlayerId": pid,
                                  "DisplayName": NICKNAME},
                "UserData": {}, "UserReadOnlyData": {}, "UserInventory": [], "UserVirtualCurrency": {},
                "UserVirtualCurrencyRechargeTimes": {}, "CharacterList": [], "PlayerStatistics": [],
                "TitleData": {},
            },
            "EntityToken": entity_token,
            "TreatmentAssignment": {"Variants": [], "Variables": []},
        }
    elif api.endswith("/GetEntityToken"):
        data = entity_token
    elif api.endswith("/GetPlayerProfile"):
        data = {"PlayerProfile": {"PublisherId": "0000000000000000", "TitleId": str(title), "PlayerId": pid, "DisplayName": NICKNAME}}
    elif api.endswith("/GetAccountInfo"):
        data = {"AccountInfo": {"PlayFabId": pid, "Created": _iso(-24 * 30), "TitleInfo": {"DisplayName": NICKNAME}}}
    elif api.endswith("/GetPlayerCombinedInfo"):
        data = {"PlayFabId": pid, "InfoResultPayload": {"AccountInfo": {"PlayFabId": pid, "TitleInfo": {"DisplayName": NICKNAME}},
                                                       "PlayerProfile": {"PlayerId": pid, "DisplayName": NICKNAME}}}
    elif "/Catalog/" in api:        # the store (APK switch --store). First round: valid but empty answers, the questions are in logs/requests.jsonl
        print(f"           [store] {api}  {body_txt[:600]}", flush=True)
        data = {"Count": 0, "Items": [], "Stores": []}
    elif api.endswith("/UpdateUserTitleDisplayName"):
        data = {"DisplayName": req.get("DisplayName") or NICKNAME}
    else:
        data = {}              # unknown PlayFab call: succeed with an empty result (and it is logged)
    return json.dumps({"code": 200, "status": "OK", "data": data}).encode()



# ---------------------------------------------------------------- test map tiles ----
import re
import struct
import zlib

TILE_RE = re.compile(r"/tile/(\d+)/(\d+)/(\d+)_(\d+)_(\d+)\.png$")
TILE_SIZE = 256
TILE_MODE_FILE = HERE / "tiles_mode.txt"      # edit this file while the server runs - no restart needed
TILE_CUSTOM = HERE / "static" / "tiles"        # optional: drop custom.png here to serve your own PNG for every tile
COLORS = {
    "green": (90, 160, 60), "blue": (50, 110, 200), "sand": (220, 200, 140), "road": (120, 120, 120),
    "red": (200, 50, 50), "white": (255, 255, 255), "black": (0, 0, 0), "grey": (187, 187, 187),
}
_tile_cache = {}


def make_png(rgb, size=TILE_SIZE, checker=False):
    """Minimal PNG writer (no PIL needed). Solid colour, or with a 1px darker border so tile edges are visible."""
    key = (rgb, size, checker)
    if key in _tile_cache:
        return _tile_cache[key]
    row_edge = bytes([0]) + bytes(rgb) * size
    dark = tuple(max(0, c - 60) for c in rgb)
    row_border = bytes([0]) + bytes(dark) * size
    row_mid = bytes([0]) + bytes(dark) + bytes(rgb) * (size - 2) + bytes(dark)
    raw = row_border + row_mid * (size - 2) + row_border if checker else row_edge * size

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    _tile_cache[key] = png
    return png



def _png_from_rows(raw_rows, size=TILE_SIZE):
    """raw_rows = one bytes object per pixel row (RGB, no filter byte)."""
    raw = b"".join(b"\x00" + r for r in raw_rows)

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def make_gradient(period=64, size=TILE_SIZE, vertical=False):
    """Red ramps 0..255 across `period` pixels (repeating), green=blue=0. Shows how the shader maps red -> palette."""
    key = ("grad", period, size, vertical)
    if key in _tile_cache:
        return _tile_cache[key]
    step = 256.0 / period
    if vertical:
        rows = [bytes([int((y % period) * step) & 255, 0, 0]) * size for y in range(size)]
    else:
        row = b"".join(bytes([int((x % period) * step) & 255, 0, 0]) for x in range(size))
        rows = [row] * size
    png = _png_from_rows(rows, size)
    _tile_cache[key] = png
    return png


def tile_png(x, y, z):
    """Pick the test tile. Mode comes from tiles_mode.txt:
         map        the real ground from OpenStreetMap, made-up land without internet (realmap.py)
         mix        green/blue/sand/road by (x+y)%4  (shows whether colour changes the look, and tile edges)
         solid:<c>  every tile one colour, c = green|blue|sand|road|red|white|black|grey
         edge:<c>   same, but with a darker 1px border so you can see tile boundaries
         gradient[:period[:v]]  red ramps 0..255 repeating every <period> px (default 64), g=b=0
         index:<n>  every pixel red=n (0-255), g=b=0
         rgb:r,g,b  every pixel exactly this colour
         custom     serve static/tiles/custom.png for every tile
    """
    try:
        mode = TILE_MODE_FILE.read_text().strip().lower() or "mix"
    except Exception:
        mode = "mix"
    if mode == "map":
        import realmap
        return realmap.tile(x, y)
    if mode == "custom" and (TILE_CUSTOM / "custom.png").is_file():
        return (TILE_CUSTOM / "custom.png").read_bytes(), "custom.png"
    if mode.startswith("gradient"):          # gradient | gradient:<period px> | gradient:<period>:v (vertical ramp)
        parts = mode.split(":")
        try:
            per = max(2, min(256, int(parts[1]))) if len(parts) > 1 else 64
        except ValueError:
            per = 64
        return make_gradient(per, vertical=("v" in parts[2:])), f"gradient period={per}px red 0..255"
    if mode.startswith("index:"):             # index:<0-255>  -> every pixel red=N, green=blue=0
        try:
            n = max(0, min(255, int(mode.split(":")[1])))
        except ValueError:
            n = 0
        return make_png((n, 0, 0)), f"index red={n}"
    if mode.startswith("rgb:"):               # rgb:r,g,b
        try:
            r, g, b = [max(0, min(255, int(v))) for v in mode[4:].split(",")]
        except ValueError:
            r, g, b = 0, 0, 0
        return make_png((r, g, b)), f"rgb {r},{g},{b}"
    if mode.startswith("solid:") or mode.startswith("edge:"):
        kind, _, name = mode.partition(":")
        name = name.strip()
        return make_png(COLORS.get(name, COLORS["green"]), checker=(kind == "edge")), f"{kind} {name}"
    names = ["green", "blue", "sand", "road"]
    name = names[(x + y) % 4]
    return make_png(COLORS[name], checker=True), f"mix {name}"


SAVE_FILE = HERE / "player_save.json"


def load_save():
    try:
        return json.loads(SAVE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_save(d):
    import game_state; game_state.write_whole(SAVE_FILE, json.dumps(d, indent=1))


def make_handler(label):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _handle(self):
            body = read_body(self)
            path_only = self.path.split("?")[0]
            if path_only == "/log" and self.command == "GET":        # for friends without a cable, see report.py
                import report
                try: page = report.page()
                except Exception as e: page = repr(e).encode()
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(page))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(page); return
            try:
                body_txt = body.decode("utf-8")
            except UnicodeDecodeError:
                body_txt = "hex:" + body[:2000].hex()
            rec = {
                "t": time.strftime("%H:%M:%S"),
                "host": label,
                "method": self.command,
                "path": self.path,
                "headers": dict(self.headers),
                "body": body_txt[:20000],
            }
            with lock:
                with open(LOGFILE, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec) + "\n")
                print(f"[{rec['t']}] {label:9} {self.command:6} {self.path}  ({len(body)}B body)", flush=True)

            # diagnostic: rotate catalogv3 variants (responses/genoasvc/variants/catalogv3_*.json), one per request
            if label == "genoasvc" and self.command == "GET" and path_only.endswith("/inventory/catalogv3"):
                vs = sorted((RESP / "genoasvc" / "variants").glob("catalogv3_*.json"))
                if vs:
                    global CAT_N
                    pick = vs[CAT_N % len(vs)]
                    CAT_N += 1
                    payload = pick.read_bytes()
                    try:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(payload)))
                        self.end_headers()
                        self.wfile.write(payload)
                        print(f"           -> catalog variant {pick.name} ({len(payload)}B)", flush=True)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        pass
                    return

            # stateful game logic (inventory counts, crafting/smelting slots, instant crafting): see game_state.py
            if label == "genoasvc":
                try:
                    import game_state
                    res = game_state.handle(self.command, path_only, body_txt)
                except Exception as e:
                    res = None
                    print(f"           !! game_state error: {type(e).__name__}: {e}", flush=True)
                if res is not None:
                    payload = json.dumps(res[1]).encode()
                    try:
                        self.send_response(res[0])
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(payload)))
                        self.end_headers()
                        self.wfile.write(payload)
                        print(f"           -> game_state reply {len(payload)}B", flush=True)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        pass
                    return

            # player save: persist the survival hotbar (PUT) and serve it back on GET inventory/survival
            if label == "genoasvc" and path_only.endswith("/inventory/survival/hotbar") and self.command == "PUT":
                try:
                    hb = json.loads(body_txt)
                    sv = load_save(); sv["hotbar"] = hb; write_save(sv)
                    print(f"           -> hotbar saved ({sum(1 for h in hb if h)} filled slots)", flush=True)
                except Exception as e:
                    print(f"           !! hotbar save failed: {e}", flush=True)
            if label == "genoasvc" and self.command == "GET" and path_only.endswith("/inventory/survival"):
                sv = load_save()
                if "hotbar" in sv:
                    base = json.loads((RESP / "genoasvc" / "GET_api_v1.1_inventory_survival.json").read_text(encoding="utf-8"))
                    base["result"]["hotbar"] = sv["hotbar"]
                    payload = json.dumps(base).encode()
                    try:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(payload)))
                        self.end_headers()
                        self.wfile.write(payload)
                        print("           -> survival inventory with saved hotbar", flush=True)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        pass
                    return

            # MCE_STORE=1: the store button works (needs the APK built with --store)
            if label == "genoasvc" and path_only.endswith("/api/v1.1/features") and __import__("os").environ.get("MCE_STORE") == "1":
                f = json.loads((RESP / "genoasvc" / "GET_api_v1.1_features.json").read_text(encoding="utf-8")); f["result"]["commerce_enabled"] = True; f["result"]["enable_ruby_purchasing"] = False; payload = json.dumps(f).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(payload))); self.end_headers(); self.wfile.write(payload)
                print("           -> features with the store switched on", flush=True); return

            # test map tiles: /tile/<z?>/<x>/<x>_<y>_<z>.png on the genoasvc host
            if label == "genoasvc" and self.command in ("GET", "HEAD"):
                tm = TILE_RE.search(path_only)
                if tm:
                    tx, ty, tz = int(tm.group(3)), int(tm.group(4)), int(tm.group(5))
                    try:
                        png, what = tile_png(tx, ty, tz)
                    except Exception as e:                      # no answer yet: say so instead of a wrong picture, the phone would keep that one
                        print(f"           !! tile x={tx} y={ty}: {type(e).__name__}: {e}", flush=True)
                        self.send_response(503); self.send_header("Retry-After", "30"); self.send_header("Content-Length", "0"); self.end_headers()
                        return
                    try:
                        self.send_response(200)
                        self.send_header("Content-Type", "image/png")
                        self.send_header("Content-Length", str(len(png)))
                        self.end_headers()
                        if self.command != "HEAD":
                            self.wfile.write(png)
                        print(f"           -> tile x={tx} y={ty} z={tz}: {what} ({len(png)}B PNG)", flush=True)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError) as e:
                        print(f"           !! client dropped during tile ({type(e).__name__})", flush=True)
                    return

            # static files (e.g. the genoa resource pack zip): static/<label>/<last path segment>
            if label == "genoasvc" and self.command in ("GET", "HEAD"):
                nm = Path(path_only).name
                if nm == "bisect.mcpack":      # diagnostic: serve bisect_*.mcpack variants in rotation (one per GET; HEAD reports the upcoming one)
                    vs = sorted((HERE / "static" / label).glob("bisect_*.mcpack"))
                    global BISECT_N
                    pick = vs[BISECT_N % len(vs)]
                    if self.command == "GET":
                        BISECT_N += 1
                    print(f"           [bisect] variant {pick.name}", flush=True)
                    if self.command == "GET":
                        (LOGDIR / "bisect_last.txt").write_text(pick.name)
                    nm = pick.name
                sf = HERE / "static" / label / nm
                found = static_file(sf, f"assets/earth/static/{label}/{nm}") if nm else None
                if found:
                    size = found[2]
                    rng = self.headers.get("Range")
                    code, start, end = 200, 0, size - 1
                    if rng and rng.startswith("bytes="):
                        a, _, b = rng[6:].partition("-")
                        start = int(a or 0); end = min(int(b), size - 1) if b else size - 1
                        code = 206
                    try:
                        self.send_response(code)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Accept-Ranges", "bytes")
                        if code == 206:
                            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                        self.send_header("Content-Length", str(end - start + 1))
                        self.end_headers()
                        if self.command != "HEAD":
                            with open(found[0], "rb") as fh:
                                fh.seek(found[1] + start); left = end - start + 1
                                while left > 0 and (part := fh.read(min(left, 1 << 18))): self.wfile.write(part); left -= len(part)
                        print(f"           -> served static {sf.name} ({end - start + 1}B, HTTP {code})", flush=True)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError) as e:
                        print(f"           !! client dropped during static transfer ({type(e).__name__})", flush=True)
                    return

            cand = [RESP / label / f"{self.command}_{safe(path_only)}.json", RESP / label / "default.json"]
            payload = b"{}"
            served = "default {}"
            for c in cand:
                if c.exists():
                    payload = c.read_bytes()
                    served = str(c.relative_to(HERE))
                    break
            else:
                if label == "playfab" and "/v2/" in self.path:      # the store, Xbox side
                    try: import store; payload = json.dumps(store.catalog(self.command, self.path, body_txt, self.headers.get("Host") or "127.0.0.1:8084")).encode()
                    except Exception as e: print(f"           !! store: {type(e).__name__}: {e}", flush=True); payload = b'{"count":0,"results":[]}'
                    served = "store.py"
                elif label == "playfab":
                    payload = playfab_payload(self.path, body_txt)
                    served = "built-in fake PlayFab"
            # {{HOST}} in a canned reply becomes the address the game used to reach us (10.0.2.2, your LAN IP, ...)
            host = (self.headers.get("Host") or "localhost").split(":")[0]
            payload = payload.replace(b"{{HOST}}", host.encode())
            delay = 0
            try:
                delay = float(json.loads((HERE / "delays.json").read_text()).get(label, 0))
            except Exception:
                pass
            if delay:
                print(f"           .. holding the reply for {delay:g}s (delays.json)", flush=True)
                time.sleep(delay)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(payload)
                print(f"           -> replied {len(payload)}B from {served}", flush=True)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError) as e:
                print(f"           !! client was already gone when we tried to reply ({type(e).__name__})", flush=True)

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _handle

    return Handler


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "unknown"
    finally:
        s.close()


if __name__ == "__main__":
    import os
    ready = dict(p.split(":") for p in os.environ.get("EARTH_FDS", "").split(",") if p)       # on the phone our C code opened the doors before Python was up, so the game never finds them closed
    ThreadingHTTPServer.request_queue_size = 64; ThreadingHTTPServer.daemon_threads = True
    for port, label in PORTS.items():
        if str(port) in ready:
            srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(label), bind_and_activate=False); srv.socket.close(); srv.socket = socket.socket(fileno=int(ready[str(port)]))
        else: srv = ThreadingHTTPServer(("0.0.0.0", port), make_handler(label))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    if os.environ.get("EARTH_PHONE"):                             # have the plate list ready before somebody opens it
        def warm():
            try: import buildplates; t = time.time(); buildplates.handle("GET", "/api/v1.1/buildplates"); print(f"plate list ready after {time.time() - t:.1f} s", flush=True)
            except Exception as e: print("plate list:", repr(e), flush=True)
        threading.Thread(target=warm, daemon=True).start()
    print(f"Mock backend up. This PC LAN IP is probably {lan_ip()}", flush=True)
    print(f"Listening on ports {', '.join(map(str, PORTS))}. Logging to {LOGFILE}")
    print("Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
