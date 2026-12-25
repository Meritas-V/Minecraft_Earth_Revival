"""Places and breaks every block above number 255 with an invented player, without a phone, in a copy of this folder.   python test_blocks.py        needs the package cryptography"""
import json, os, shutil, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); T = tempfile.mkdtemp(prefix="earth_blocks_"); os.environ["PYTHONDONTWRITEBYTECODE"] = "1"; PORT = 19543; sys.path[:0] = [HERE]
import game_state as g, itemdefs, newblocks, terrain
from fake_player import Fake
D = os.path.join(T, "MinecraftEarth_local", "server"); os.makedirs(os.path.join(D, "logs"))
for n in os.listdir(HERE):
    if n.endswith((".py", ".json")) and ".bak" not in n and not n.startswith(("player_", "stats_", "invite")): shutil.copy(os.path.join(HERE, n), D)
shutil.copytree(os.path.join(HERE, "responses"), os.path.join(D, "responses"), ignore=shutil.ignore_patterns("*.bak*", "variants"))
json.dump([{"key": "test", "size": 16, "type": "overworld", "seed": 5, "style": "plains", "gen": 2}], open(os.path.join(D, "plates.json"), "w")); json.dump({"key": "test"}, open(os.path.join(D, "active_plate.json"), "w"))
json.dump({"health": 20, "eaten": 0}, open(os.path.join(D, "player_state.json"), "w")); SAVE = os.path.join(D, "player_save.json")
def hand(key): json.dump({"owned": {**{k: 0 for k in g.ITEM_NAMES}, key: 3}, "hotbar": [{"count": 3, "id": g.ITEM_ID[key], "instanceId": None}] + [None] * 6}, open(SAVE, "w"))
hand("dirt"); env = {**os.environ, "MCE_BIND": "127.0.0.1", "MCE_BEDROCK_PORT": str(PORT), "BEDROCK_MOBS": "0"}
srv = subprocess.Popen([sys.executable, "bedrock_server.py"], cwd=D, env=env, stdout=open(os.path.join(T, "server.txt"), "w"), stderr=subprocess.STDOUT); bad = []
try:
    time.sleep(1.5); p = Fake("Tester", "127.0.0.1", PORT).join(); w = terrain.World(5, (-8, -8, 16), next(int(l.split("=")[1].split('"')[3]) for l in open(os.path.join(HERE, "bedrock_server.py"), encoding="utf-8") if l.startswith("PLATE_Y = ")), False, None); w.style = "plains"; R = newblocks.rids()
    def top(x, z):
        y = terrain.H - 1
        while w.get_block(x, y, z) in (0, 31, 37, 38, 175, 8, 9): y -= 1
        return y
    spots = [(x, top(x, z), z) for x in range(-7, 7) for z in range(-7, 7) if w.get_block(x, top(x, z), z) == 2 and w.get_block(x, top(x, z) + 1, z) == 0]; p.move(0, 45, 0, 30)
    keys = [k for k, v in itemdefs.ITEMS.items() if (v["id"] or 0) > 255 and v["type"] == "Block"]; stay = {}
    for i, k in enumerate(keys):
        n, aux = itemdefs.split(k); bid = itemdefs.BLOCK_ID[n]; x, y, z = spots[i % len(spots)]; c = (x, y + 1, z); hand(k); p.blocks.clear(); p.items.clear(); p.move(0, 45, 0, 30)
        p.equip(255 - bid, 0, 3, aux); p.touch(0, x, y, z, 1, held=255 - bid, rid=1, n=3, aux=aux)
        try: p.wait(lambda: c in p.blocks, 3, "block")
        except Exception: bad.append((k, "not placed")); continue
        want = [r for q, r in R.items() if q.startswith(f"{bid}:")]
        if p.blocks[c] not in want: bad.append((k, "wrong number", p.blocks[c]))
        if aux and bid in (386, 387, 388, 417, 421, 467) and p.blocks[c] != R[f"{bid}:{aux}"]: bad.append((k, "wrong variant", p.blocks[c], R[f"{bid}:{aux}"]))
        time.sleep(.15)
        if json.load(open(SAVE))["owned"][k] != 2: bad.append((k, "not taken from the hotbar"))
        if i >= len(keys) - 12: stay[c] = p.blocks[c]; continue
        p.blocks.clear(); t = time.time()
        while c not in p.blocks and time.time() - t < 14: p.touch(2, *c, held=279 if itemdefs.BLOCK[bid]["kind"] == "W" else 278, rid=1); time.sleep(.22)
        if p.blocks.get(c) != 176: bad.append((k, "does not break", p.blocks.get(c))); continue
        try: p.wait(lambda: p.items, 2, "item")
        except Exception: bad.append((k, "no item")); continue
        if list(p.items.values())[-1] != 255 - bid: bad.append((k, "wrong item", p.items))
    p.move(0, 45, 0); time.sleep(6); p.leave(); time.sleep(1); q = Fake("Tester", "127.0.0.1", PORT).join(); time.sleep(3)
    for c, r in stay.items():
        if q.blocks.get(c) != r: bad.append(("after coming back", c, r, q.blocks.get(c)))
    txt = open(os.path.join(T, "server.txt")).read(); bad += [l for l in txt.split("\n") if "Traceback" in l or "rror" in l or "failed" in l][:5]
    print(len(keys), "blocks tried,", len(stay), "left standing and seen again;", "ALL FINE" if not bad else f"{len(bad)} problems"); [print("  ", b) for b in bad]
finally: srv.kill(); srv.wait(); shutil.rmtree(T, ignore_errors=True); os._exit(1 if bad else 0)
