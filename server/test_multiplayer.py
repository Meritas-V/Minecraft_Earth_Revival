"""Tests several players on one plate, without a phone: starts a plate server and invented players on this PC, all in copies of this folder.
  python test_multiplayer.py        needs the package cryptography. Your own saves are not touched"""
import json, os, shutil, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); OWN = "--own-crypt" in sys.argv; LOSE = .03 if "--lossy" in sys.argv else 0
T = tempfile.mkdtemp(prefix="earth_mp_"); os.environ["PYTHONDONTWRITEBYTECODE"] = "1"; PORT, DOOR = 19541, 19542
def folder(name, owned, hotbar):
    d = os.path.join(T, name, "MinecraftEarth_local", "server"); os.makedirs(os.path.join(d, "logs"))
    for n in os.listdir(HERE):
        p = os.path.join(HERE, n)
        if n.endswith((".py", ".json")) and ".bak" not in n and not n.startswith(("player_", "stats_", "invite")): shutil.copy(p, d)
    shutil.copytree(os.path.join(HERE, "responses"), os.path.join(d, "responses"), ignore=shutil.ignore_patterns("*.bak*", "variants"))
    if os.path.exists(os.path.join(HERE, "logs", "rid_map.json")): shutil.copy(os.path.join(HERE, "logs", "rid_map.json"), os.path.join(d, "logs"))
    json.dump([{"key": "test", "size": 16, "type": "overworld", "seed": 5, "style": "plains", "gen": 2}], open(os.path.join(d, "plates.json"), "w")); json.dump({"key": "test"}, open(os.path.join(d, "active_plate.json"), "w"))
    sys.path[:0] = [HERE]; import game_state as g
    json.dump({"owned": {**{k: 0 for k in g.ITEM_NAMES}, **owned}, "hotbar": [{"count": n, "id": g.ITEM_ID[k], "instanceId": None} for k, n in hotbar] + [None] * (7 - len(hotbar))}, open(os.path.join(d, "player_save.json"), "w"))
    json.dump({"health": 20, "eaten": 0}, open(os.path.join(d, "player_state.json"), "w")); return d
H = folder("host", {"dirt": 10, "diamond_sword": 1}, [("dirt", 10), ("diamond_sword", 1)]); A = folder("anna", {"cobblestone": 20, "bread": 3}, [("cobblestone", 20), ("bread", 3)]); B = folder("ben", {"planks": 5}, [("planks", 5)])
own = lambda d: json.load(open(os.path.join(d, "player_save.json")))["owned"]
sys.path[:0] = [HERE]
from fake_player import Fake
import guests, itemdefs
env = {**os.environ, "MCE_BIND": "0.0.0.0", "MCE_GUESTS_ONLY": "1", "MCE_BEDROCK_PORT": str(PORT), "MCE_DOOR_PORT": str(DOOR), "BEDROCK_MOBS": "0" if "--no-mobs" in sys.argv else "1", "BEDROCK_OWN_CRYPT": "1" if OWN else "0", "BEDROCK_GUEST_QUIET": "4"}
srv = subprocess.Popen([sys.executable, "bedrock_server.py"], cwd=H, env=env, stdout=open(os.path.join(T, "server.txt"), "w"), stderr=subprocess.STDOUT); n_ok = 0; helpers = []
def ok(what, cond, more=""):
    global n_ok
    if not cond: raise AssertionError(f"{what} {more}")
    n_ok += 1; print(f"  ok  {what}", flush=True)
def knock(d, ip, code, name):
    """the guest's own server program, in his folder"""
    p = subprocess.Popen([sys.executable, "-u", "-c", f"import guests, time\nr = guests.visit('127.0.0.1', {code!r}, {name!r}, port={DOOR}, source=({ip!r}, 0))\nprint(r, flush=True)\nwhile r['ok'] and guests.VISIT: time.sleep(.05)\nprint('over')"], cwd=d, env=env, stdout=subprocess.PIPE, text=True)
    helpers.append(p); return p, eval(p.stdout.readline())
try:
    time.sleep(1.5); code = "ab" * 8; json.dump({"code": code, "t": 0}, open(os.path.join(H, "invite.json"), "w"))
    _, r = knock(A, "127.0.0.2", code, "Anna"); ok("nobody gets in while the host is away", not r["ok"], r)
    stranger = Fake("Stranger", "127.0.0.1", PORT, "127.0.0.9")
    host = Fake("Host", "127.0.0.1", PORT, lose=LOSE).join(); ok("host is on the plate", len(host.chunks) == 49 and host.hp == 20, (len(host.chunks), host.hp)); host.move(0, 40, 0); time.sleep(.2)
    _, r = knock(A, "127.0.0.2", "wrong", "Anna"); ok("wrong invite code is refused", not r["ok"], r)
    # the whole way as the game does it: the host opens a plate, the QR code is read out of the answer, the guest's app asks its own server to join
    web = lambda d, m, p, b="", **e: json.loads(subprocess.run([sys.executable, "-c", f"import json, game_state as g, guests, time\nr = g.handle({m!r}, {p!r}, {b!r})\nprint('ANSWER' + json.dumps([r[0], r[1]['result'], guests.VISIT.get('ip')]))"], cwd=d, env={**env, **e}, capture_output=True, text=True).stdout.split("ANSWER")[1])
    pl = web(H, "GET", "/api/v1.1/buildplates")[1][0]["id"]; q = web(H, "POST", f"/api/v1.1/multiplayer/buildplate/{pl}/instances", MCE_INVITE_IP="127.0.0.1")[1]["gameplayMetadata"]["playerJoinCode"]; ok("the QR code holds address and code", guests.read_text(q)[0] == ["127.0.0.1"] and len(guests.read_text(q)[1]) == 16, q)
    j = web(A, "POST", "/api/v1.1/multiplayer/join/instances", json.dumps({"id": q, "minHotbarStreamVersion": 0}), MCE_DOOR_SOURCE="127.0.0.4"); ok("scanning it gives the guest's game the host's address", j[0] == 200 and j[1]["ipV4Address"] == "127.0.0.1" and j[1]["port"] == PORT and j[1]["gameplayMetadata"]["worldId"] == pl, j)
    ok("any other QR code is refused", web(A, "POST", "/api/v1.1/multiplayer/join/instances", '{"id": "https://example.com"}')[0] == 404)
    code = guests.read_text(q)[1]; pa, r = knock(A, "127.0.0.2", code, "Anna"); ok("right invite code opens the door", r["ok"] and r["port"] == PORT and r["plate"]["port"] == PORT, r)
    anna = Fake("Anna", "127.0.0.1", PORT, "127.0.0.2", lose=LOSE).join(); ok("guest is on the plate", len(anna.chunks) == 49)
    see = lambda a, n: next((p for p in a.players.values() if p["name"] == n), None)
    host.wait(lambda: see(host, "Anna"), why="Anna"); anna.wait(lambda: see(anna, "Host"), why="the host"); ok("they see each other", True); ok("and nobody sees himself", len(host.players) == len(anna.players) == 1)
    [f.wait(lambda: f.inventory, why="inventory") for f in (host, anna)]; hb = lambda f: [h["count"] for h in f.inventory["hotbar"]]; ok("everybody has his own hotbar", hb(host)[:2] == [10, 1] and hb(anna)[:2] == [20, 3], (hb(host), hb(anna)))
    anna.move(3.5, 41, 2.5, 90); host.wait(lambda: abs(see(host, "Anna")["pos"][0] - 3.5) < .01 and abs(see(host, "Anna").get("look", (0, 0))[1] - 90) < .01, why="Anna's step"); ok("walking arrives at the other one", True)
    anna.equip(4, 0, 20); host.wait(lambda: see(host, "Anna")["held"] == 4, why="Anna's hand"); anna.swing(); host.wait(lambda: see(host, "Anna")["swings"] == 1, why="a swing"); ok("hand and swing too", see(anna, "Host")["swings"] == 0)
    pose = lambda k: bytes([k, 1, 0]) + b"".join(__import__("struct").pack("<f", v) for v in range(16)); anna.send(pose(0x83)); host.wait(lambda: host.packets.get(0x83), why="where the plate stands"); ok("the plate's place in the room is passed on", not anna.packets.get(0x83))
    # building: find the ground under a cell by asking the world itself
    import plates, terrain, worldgen2                                                                               # same seed, same land
    w = terrain.World(5, (-8, -8, 16), next(int(l.split("=")[1].split('"')[3]) for l in open(os.path.join(HERE, "bedrock_server.py"), encoding="utf-8") if l.startswith("PLATE_Y = ")), False, None); w.style = "plains"
    def top(x, z):
        y = terrain.H - 1
        while w.get_block(x, y, z) in (0, 31, 37, 38, 175, 8, 9): y -= 1
        return y
    spots = [(x, z) for x in range(-6, 6) for z in range(-6, 6) if w.get_block(x, top(x, z), z) == 2 and w.get_block(x, top(x, z) + 1, z) == 0]; (x, z), (x2, z2) = spots[0], spots[-1]; y, y2 = top(x, z), top(x2, z2)
    changed = lambda f, c: c in f.blocks or any(e[0] == "chunk" and e[1:] == (c[0] >> 4, c[2] >> 4) for e in f.log[f.mark:])
    for f in (host, anna): f.mark = len(f.log)
    anna.touch(0, x, y, z, 1, held=4, rid=1, n=20); host.wait(lambda: changed(host, (x, y + 1, z)), why="Anna's block"); anna.wait(lambda: changed(anna, (x, y + 1, z)), why="her own block"); ok("a block Anna places appears for both", True)
    anna.wait(lambda: hb(anna)[0] == 19, why="one block less"); time.sleep(.3); ok("it comes out of her hotbar, not the host's", hb(host)[0] == 10 and own(H)["dirt"] == 10, hb(host))
    host.wait(lambda: own(A)["cobblestone"] == 19, why="Anna's save at home"); ok("her own save at home knows it already", True)
    for f in (host, anna): f.mark = len(f.log); f.blocks.clear()
    t = time.time(); inv = own(H)["dirt"]
    while not changed(anna, (x2, y2, z2)) and time.time() - t < 12: host.touch(2, x2, y2, z2, held=276, rid=1); time.sleep(.25)
    ok("a block the host breaks disappears for both", changed(anna, (x2, y2, z2)) and changed(host, (x2, y2, z2))); ok("both see the item lying there", anna.wait(lambda: anna.items, why="item") and host.wait(lambda: host.items, why="item"))
    keep = [True]
    import threading
    def breathe():
        while keep[0]:
            for f in list(alive): f.move(*f.pos)
            time.sleep(.3)
    alive = [host, anna]; threading.Thread(target=breathe, daemon=True).start()
    host.wait(lambda: own(H)["dirt"] == inv + 1, why="the dirt"); time.sleep(.4); ok("it goes to the one who broke it", own(A)["dirt"] == 0 and not anna.items and not host.items, (own(A)["dirt"], anna.items))
    pb, r = knock(B, "127.0.0.3", code, "Ben"); ben = Fake("Ben", "127.0.0.1", PORT, "127.0.0.3", lose=LOSE).join(); alive.append(ben)
    for f in (host, anna): f.wait(lambda: see(f, "Ben"), why="Ben")
    ok("a third one comes later and everybody sees everybody", {p["name"] for p in ben.players.values()} == {"Host", "Anna"}); ok("he sees what Anna holds", see(ben, "Anna")["held"] == 4)
    if env["BEDROCK_MOBS"] == "1":
        host.wait(lambda: host.mobs, 15, "mobs"); time.sleep(.5); ok("late guest sees the same mobs", set(ben.mobs) == set(host.mobs) == set(anna.mobs), (len(ben.mobs), len(host.mobs)))
        e, m = next((e, m) for e, m in host.mobs.items() if "zombie" not in m[0]); had = sum(own(A).values()); anna.hit_mob(e, 2258, capture=True)
        for f in (host, ben, anna): f.wait(lambda: e not in f.mobs, why="caught mob")
        host.wait(lambda: sum(v for k, v in own(A).items() if k.startswith("spawn_egg")) == 1, why="the mob in Anna's save"); ok("Anna catches a mob: gone for all, in her save only", not any(v for k, v in own(H).items() if k.startswith("spawn_egg")))
    ben.stop = True; alive.remove(ben)                                                                              # battery empty
    host.wait(lambda: not see(host, "Ben"), 10, "Ben is gone"); ok("a phone that dies disappears after a while", see(host, "Anna"))
    pb.wait(12); ok("his things are at home", own(B)["planks"] == 5)
    alive.remove(anna); anna.leave(); host.wait(lambda: not host.players, why="Anna is gone"); pa.wait(8); ok("a guest leaves, the host plays on", not host.gone)
    st = json.load(open(os.path.join(A, "stats_web.json"))); ok("what she did counts for her", st["place:cobblestone"][0] == 1 and not os.path.exists(os.path.join(H, "stats_plate.json")) or "place:cobblestone" not in json.load(open(os.path.join(H, "stats_plate.json"))), st)
    pa, r = knock(A, "127.0.0.2", code, "Anna"); anna = Fake("Anna", "127.0.0.1", PORT, "127.0.0.2", lose=LOSE).join(); anna.wait(lambda: anna.inventory, why="inventory"); ok("and she can come back", hb(anna)[0] == 19, hb(anna)); alive.append(anna)
    alive.remove(host); host.leave(); anna.wait(lambda: anna.gone, 6, "the end"); ok("when the host leaves the visit is over for all", True); pa.wait(8)
    ok("no guest files are left behind", not os.listdir(os.path.join(H, "guests"))); ok("strangers never got an answer", not stranger.raw)
    for f in (host, anna, ben): ok(f"{f.name}: nothing broken in the encryption, all packets understood", not f.bad and not [e for e in f.log if e[0].isupper()], (f.bad, [e for e in f.log if e[0].isupper()][:3]))
    txt = open(os.path.join(T, "server.txt")).read(); bad = [l for l in txt.split("\n") if "rror" in l or "failed" in l or "Traceback" in l]; ok("the server had no errors", not bad, bad[:5]); print(f"\nall {n_ok} checks passed")
except BaseException as ex:
    print("\nFAILED:", repr(ex)); print("".join(open(os.path.join(T, "server.txt")).readlines()[-25:])[-5000:]); print("everything is in", T); T = None; sys.exitcode = 1
finally:
    keep = [False]; srv.kill(); srv.wait(); [p.kill() for p in helpers]
    if T: shutil.rmtree(T, ignore_errors=True)
    os._exit(getattr(sys, "exitcode", 0))
