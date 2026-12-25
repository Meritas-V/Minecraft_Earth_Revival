#!/usr/bin/env python3
"""Puts the looks of the vanilla mobs into the game's resource pack. The game's code still has every mob of Minecraft 1.14, only their models and pictures were left out.
  python patch\\make_pack.py            makes server\\static\\genoasvc\\genoa-2020.1214.6.mcpack out of ...1214.4.mcpack and tells the server to hand out the new one
  python patch\\make_pack.py --back     the server hands out the original again
The 1.14 pack (Mojang's vanilla resource pack) is downloaded once to tools\\vanilla_1.14.zip. None of this goes to GitHub, only this script does.
Needs: pip install pillow (only for the icons)"""
import collections, io, json, os, re, sys, urllib.request, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; STATIC = ROOT / "server" / "static" / "genoasvc"; VAN = ROOT / "tools" / "vanilla_1.14.zip"
OLD, NEW = "2020.1214.4", "2020.1214.6"; URL = "https://codeload.github.com/ZtechNetwork/MCBVanillaResourcePack/zip/refs/tags/v1.14.0"
ANSWER = ROOT / "server" / "responses" / "genoasvc" / "GET_api_v1.1_resourcepacks_2020.1217.02_default.json"
sys.path[:0] = [str(ROOT / "server"), str(Path(__file__).resolve().parent)]

def loose(t):
    """the game's json may have comments and commas too many"""
    t = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or "", t, flags=re.S); return json.loads(re.sub(r",(\s*[}\]])", r"\1", t), strict=False)
class Pack:
    def __init__(self, z, top):
        self.z, self.top = z, top; self.files = {n[len(top):] for n in z.namelist() if n.startswith(top) and not n.endswith("/")}
        self.of = collections.defaultdict(dict)                                  # kind -> name -> [(file, content)]
        for f in sorted(self.files):
            if not f.endswith(".json") or f.startswith(("ui/", "sounds/", "textures/", "texts/", "persona")): continue
            j = loose(self.read(f).decode("utf-8-sig"))
            if not isinstance(j, dict): continue
            add = lambda kind, n, c: self.of[kind].setdefault(n, []).append((f, c))
            if "minecraft:client_entity" in j: add("entity", j["minecraft:client_entity"]["description"]["identifier"], j)
            for k in ("animations", "animation_controllers", "render_controllers"):
                for n, c in (j.get(k) or {}).items() if isinstance(j.get(k), dict) else (): add(k, n, (j.get("format_version"), c))
            for g in j.get("minecraft:geometry") or []: add("geometry", g["description"]["identifier"], (j.get("format_version"), g))
            for n, c in j.items():
                if n.startswith("geometry."): add("geometry", n.split(":")[0], (j.get("format_version"), {n: c}))
            if "particle_effect" in j: add("particle", j["particle_effect"]["description"]["identifier"], j)
    def read(self, f): return self.z.read(self.top + f)
def ver(t): return tuple(int(x) for x in re.findall(r"\d+", str(t)))[:3]

def add_mob(g, v, ident, out, missing):
    """everything one mob needs that the game's pack does not have"""
    short = ident.split(":")[1]; best = None
    for f, j in v.of["entity"].get(ident, []):
        e = ver(j["minecraft:client_entity"]["description"].get("min_engine_version", "0"))
        if e <= (1, 14, 0) and (best is None or e >= best[0]): best = (e, j)
    if not best: missing.append((short, "no description")); return False
    j = json.loads(json.dumps(best[1])); d = j["minecraft:client_entity"]["description"]; d.pop("min_engine_version", None); base = f"mobs/vanilla/{short}/{short}"
    geo, anim, acon, rcon, part = {}, {}, {}, {}, {}
    def geometry(n):
        if n in g.of["geometry"] or n in geo: return
        if n not in v.of["geometry"]: missing.append((short, n)); return
        fv, c = v.of["geometry"][n][-1][1]; geo[n] = (fv, c)
        for k in c if "description" not in c else ():
            if ":" in k: geometry(k.split(":", 1)[1])
    def animation(n):
        kind, store = ("animation_controllers", acon) if n.startswith("controller.") else ("animations", anim)
        if n in g.of[kind] or n in store: return
        if n not in v.of[kind]: missing.append((short, n)); return
        store[n] = v.of[kind][n][-1][1]
    for n in (d.get("geometry") or {}).values(): geometry(n)
    for n in (d.get("animations") or {}).values(): animation(n)
    for c in d.get("animation_controllers") or []:
        for n in c.values() if isinstance(c, dict) else [c]: animation(n)
    for c in d.get("render_controllers") or []:
        n = c if isinstance(c, str) else next(iter(c))
        if n in g.of["render_controllers"] or n in rcon: continue
        if n not in v.of["render_controllers"]: missing.append((short, n)); continue
        rcon[n] = v.of["render_controllers"][n][-1][1]
    for n in (d.get("particle_effects") or {}).values():
        if n not in g.of["particle"] and n in v.of["particle"]: part[n] = v.of["particle"][n][-1][1]
    for k, t in (d.get("textures") or {}).items():
        have = [e for e in (".png", ".tga") if t + e in g.files]
        if have: continue
        src = next((t + e for e in (".tga", ".png") if t + e in v.files), None)
        if not src: missing.append((short, t)); continue
        out[src] = v.read(src)
    d.pop("spawn_egg", None)
    out[base + ".ent.json"] = json.dumps(j, indent=1).encode()
    by = collections.defaultdict(list)
    for n, (fv, c) in geo.items(): by[str(fv), "description" in c].append(c)
    for i, ((fv, new), l) in enumerate(by.items()):
        body = {"format_version": fv, "minecraft:geometry": l} if new else {"format_version": fv, **{k: c for q in l for k, c in q.items()}}
        out[f"{base}{i or ''}.geo.json"] = json.dumps(body).encode()
    for ext, kind, store in ((".anim", "animations", anim), (".acon", "animation_controllers", acon), (".rcon", "render_controllers", rcon)):
        by = collections.defaultdict(dict)
        for n, (fv, c) in store.items(): by[fv][n] = c
        for i, (fv, c) in enumerate(by.items()): out[f"{base}{i or ''}{ext}.json"] = json.dumps({"format_version": fv, kind: c}).encode()
    for n, c in part.items(): out[f"particles/{n.split(':')[-1]}.fx.json"] = json.dumps(c).encode()
    # what this mob brought along is there for the next one too
    for n in geo: g.of["geometry"][n] = [1]
    for n in anim: g.of["animations"][n] = [1]
    for n in acon: g.of["animation_controllers"][n] = [1]
    for n in rcon: g.of["render_controllers"][n] = [1]
    for n in part: g.of["particle"][n] = [1]
    g.files |= {k for k in out}
    return True

# which picture, which parts to leave out and how to stand for the icon; animations do that in the game
LOOK = {"horse": "textures/entity/horse2/horse_brown", "donkey": "textures/entity/horse2/donkey", "mule": "textures/entity/horse2/mule", "skeleton_horse": "textures/entity/horse2/horse_skeleton", "zombie_horse": "textures/entity/horse2/horse_zombie",
        "elder_guardian": "textures/entity/guardian_elder", "cat": "textures/entity/cat/redtabby"}
POSE, TURN = {}, {}; OVER = {"villager_v2": ["textures/entity/villager2/biomes/biome_plains.png", "textures/entity/villager2/professions/farmer.tga"]}      # clothes over the bare villager
HIDE = {h: ("Saddle", "SaddleB", "SaddleC", "SaddleMouthL", "SaddleMouthR", "SaddleMouthLine", "SaddleMouthLineR", "HeadSaddle", "Bag1", "Bag2", "SaddleFront", "SaddleBack", "SaddleHorn", "BridleL", "BridleR", *(() if h in ("donkey", "mule") else ("MuleEarL", "MuleEarR")), *(("Ear1", "Ear2") if h in ("donkey", "mule") else ()))
        for h in ("horse", "donkey", "mule", "skeleton_horse", "zombie_horse")}; HIDE["llama"] = ("chest1", "chest2")
def icon(v, short, texture=None):
    """spawn_egg_<number>.png, 256 x 256: the mob's own model from the same corner as the game's mob icons"""
    import mob_icon; from PIL import Image
    l = v.of["entity"]["minecraft:" + short]; d = max((j["minecraft:client_entity"]["description"] for _, j in l), key=lambda q: ver(q.get("min_engine_version", "0")))
    geos = {k: c for f in v.of["geometry"].values() for _, (fv, q) in f for k, c in (q.items() if "description" not in q else [(q["description"]["identifier"], q)])}
    parts = []
    for n, (k, g) in enumerate((d.get("geometry") or {}).items()):
        if n and short not in ("stray",): break
        t = LOOK.get(short) or (d["textures"].get(k) or next(iter(d["textures"].values()))); f = next((t + e for e in (".tga", ".png") if t + e in v.files), None)
        bs, size = mob_icon.bones(geos, g)
        if not (f and bs): continue
        im = Image.open(io.BytesIO(v.read(f))).convert("RGBA")
        for o in OVER.get(short, ()): im.alpha_composite(Image.open(io.BytesIO(v.read(o))).convert("RGBA"))
        parts.append((bs, size, im))
    return mob_icon.picture(parts, POSE.get(short, {}), TURN.get(short, 45), HIDE.get(short, ()), short in ("enderman", "ravager", "phantom", "drowned", "stray"))

# ---- 25 Dec: trees to tap that the game never had. Shape of one of the oaks, other colours: name -> oak, (hue, saturation, brightness) of leaves and of wood, canopy (wider, flatter)
TREES = {"acacia": ("c", (72, .8, .95), (28, .3, 2.0), (1.2, .55)), "jungle": ("b", (112, 1.0, 1.05), (34, .55, 1.7), (1, 1)), "darkoak": ("a", (105, .95, .55), (24, 1, .6), (1, 1))}
def recolour(im, leaf, wood):
    import colorsys; im = im.convert("RGBA"); px = im.load(); seen = {}
    for y in range(im.height):
        for x in range(im.width):
            q = px[x, y]
            if q not in seen:
                h, s, v = colorsys.rgb_to_hsv(*(k / 255 for k in q[:3])); d = h * 360; t = leaf if s > .25 and 60 <= d <= 170 else wood if d < 50 and s > .2 else None      # the cracks are neither
                seen[q] = q if t is None else (*(int(k * 255) for k in colorsys.hsv_to_rgb(t[0] / 360, min(1, s * t[1]), min(1, v * t[2]))), q[3])
            px[x, y] = seen[q]
    return im
def reshape(geo, wide, flat):
    """canopy = everything from the lowest corner that sticks out beyond the trunk"""
    for g in geo.values():
        for b in g["bones"] if isinstance(g, dict) else ():
            p = (b.get("poly_mesh") or {}).get("positions")
            if not p: continue
            low = min(q[1] for q in p); foot = [q for q in p if q[1] == low]; x0, x1, z0, z1 = min(q[0] for q in foot), max(q[0] for q in foot), min(q[2] for q in foot), max(q[2] for q in foot); e = (x1 - x0) * .1
            out = lambda q: q[0] < x0 - e or q[0] > x1 + e or q[2] < z0 - e or q[2] > z1 + e
            base = min(q[1] for q in p if out(q)); cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
            for q in p:
                if q[1] >= base and out(q): q[0], q[2] = cx + (q[0] - cx) * wide, cz + (q[2] - cz) * wide
                if q[1] > base: q[1] = base + (q[1] - base) * flat
def add_trees(g, out):
    from PIL import Image; top = "tappables/tree_oak/"; meta = loose(g.read("tappables/tappable_metadata.json").decode("utf-8-sig"))
    for new, (oak, leaf, wood, (wide, flat)) in TREES.items():
        old, name = f"tree_oak_{oak}", f"tree_{new}_a"; swap = lambda t: t.replace(old, name).replace(top, f"tappables/tree_{new}/")
        for f in sorted(g.files):
            if not f.startswith(top) or old not in f: continue
            b = g.read(f)
            if f.endswith(".png"): o = io.BytesIO(); recolour(Image.open(io.BytesIO(b)), leaf, wood).save(o, "PNG"); b = o.getvalue()
            else:
                t = swap(b if isinstance(b, str) else b.decode("utf-8-sig"))
                if ".geo." in f and (wide, flat) != (1, 1): j = json.loads(t); reshape(j, wide, flat); t = json.dumps(j)
                b = t.encode()
            out[swap(f)] = b
        i = f"genoa:{old}_tappable_map"; meta["vignettes"][swap(i)] = [swap(v) for v in meta["vignettes"][i]]; meta["tags"]["Tree_Oak"].append(swap(i))
    out["tappables/tappable_metadata.json"] = json.dumps(meta, indent=1).encode(); print("new trees to tap:", ", ".join(TREES))

def fits(name, b):
    """The game cannot copy a file whose size is an exact multiple of 8192 bytes: installing the pack fails and it is downloaded again at every start. Such files get a few bytes more."""
    if not b or len(b) % 4096: return b
    if name.endswith(".png"):                                      # a small text block in front of the end mark, any program skips it
        import struct, zlib
        k = b.rindex(b"IEND") - 4; c = b"tEXtComment\0size"; return b[:k] + struct.pack(">I", len(c) - 4) + c + struct.pack(">I", zlib.crc32(c)) + b[k:]
    return b + (b"\n" if name.endswith((".json", ".lang", ".txt", ".material")) else b"\0")
def answer(version):
    a = json.loads(ANSWER.read_text(encoding="utf-8")); r = a["result"][0]; r["resourcePackVersion"] = version; r["parsedResourcePackVersion"] = [int(x) for x in version.split(".")]; r["relativePath"] = f"genoa-{version}.mcpack"
    ANSWER.write_text(json.dumps(a, indent=1), encoding="utf-8"); print("the server now hands out pack", version)
def main():
    if "--back" in sys.argv: return answer(OLD)
    if not VAN.exists():
        print("downloading the 1.14 pack..."); urllib.request.urlretrieve(URL, str(VAN) + ".part"); os.replace(str(VAN) + ".part", VAN)
    import mobs
    zg = zipfile.ZipFile(STATIC / f"genoa-{OLD}.mcpack"); zv = zipfile.ZipFile(VAN); g, v = Pack(zg, "genoa/"), Pack(zv, zv.namelist()[0].split("/")[0] + "/")
    out, missing, done = {}, [], []
    for aux, row in sorted((a, ("minecraft:" + v[0],)) for a, v in mobs.VANILLA.items()):
        if row[0] in g.of["entity"]: continue
        if add_mob(g, v, row[0], out, missing):
            done.append(row[0].split(":")[1]); ic = f"textures/ui/items/spawn_egg_{aux}.png"
            if ic not in g.files:
                b = icon(v, done[-1])
                if b: out[ic] = b
                else: missing.append((done[-1], "icon"))
    print(len(done), "mobs added:", ", ".join(done)); print("not found:", missing or "nothing")
    add_trees(g, out)
    man = json.loads(g.read("manifest.json")); man["header"]["version"] = [int(x) for x in NEW.split(".")]; out["manifest.json"] = json.dumps(man).encode()
    con = json.loads(g.read("contents.json")); have = {c["path"] for c in con["content"]}; con["content"] += [{"path": p} for p in sorted(out) if p not in have]; out["contents.json"] = json.dumps(con, indent=1).encode()
    part = STATIC / "new_pack.tmp"
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
        for i in zg.infolist():
            if i.filename[len("genoa/"):] not in out: z.writestr(i, fits(i.filename, zg.read(i)))
        for n, b in sorted(out.items()): z.writestr("genoa/" + n, fits(n, b))
    os.replace(part, STATIC / f"genoa-{NEW}.mcpack"); print(f"genoa-{NEW}.mcpack: {len(out) - 2} new files, {(STATIC / f'genoa-{NEW}.mcpack').stat().st_size >> 20} MB"); answer(NEW)
if __name__ == "__main__": main()
