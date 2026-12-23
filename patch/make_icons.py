"""Draws the inventory icons that the game's resource pack does not have (anvil, glass bottle, shield...).
The app shows textures/ui/items/<item name in lower case>_<aux>.png in its slots. Items the original game never offered have no such file, so their slot stays empty.
This draws them from the block and item textures in your own copy of the pack and writes patch/icons/*.png; patch_apk.py then puts them into the APK.
Usage: python make_icons.py [pack]      needs Pillow. Without a path it takes server/static/genoasvc/genoa-*.mcpack."""
import glob, io, json, os, sys, zipfile
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "icons"); SS = 3
ITEMS = {"fishing_rod_0": "fishing_rod_uncast", "clock_0": "clock_item", "horsearmorleather_0": "leather_horse_armor", "golden_apple_1": "apple_golden", "fish_1": "fish_salmon_raw",
         "fish_2": "fish_clownfish_raw", "fish_3": "fish_pufferfish_raw", "pufferfish_0": "fish_pufferfish_raw", "glass_bottle_0": "potion_bottle_empty", "minecartfurnace_0": "minecart_furnace",
         "sign_0": "sign", "campfire_0": "campfire", "banner_pattern_0": "banner_pattern"}
FULL = (0, 0, 0, 16, 16, 16)
def box(top, left, right=None, b=FULL, **k): return dict(top=top, left=left, right=right or left, b=b, **k)
def cube(top, left, right=None): return [box(top, left, right)]
# boxes from back/bottom to front/top: x0 y0 z0 x1 y1 z1 in sixteenths; "left" is the face towards the lower left
BLOCKS = {
    "dispenser_0": cube("furnace_top", "dispenser_front_horizontal", "furnace_side"), "dropper_0": cube("furnace_top", "dropper_front_horizontal", "furnace_side"),
    "ender_chest_0": cube("ender_chest_top", "ender_chest_front", "ender_chest_side"), "prismarine_0": cube("prismarine_rough", "prismarine_rough"),
    "sealantern_0": cube("sea_lantern", "sea_lantern"), "magma_0": cube("magma", "magma"), "red_mushroom_block_0": cube("mushroom_block_inside", "mushroom_block_inside"),
    "enchanting_table_0": [box("enchanting_table_top", "enchanting_table_side", b=(0, 0, 0, 16, 12, 16))],
    "grass_path_0": [box("grass_path_top", "grass_path_side", b=(0, 0, 0, 16, 15, 16))],
    "daylight_detector_0": [box("daylight_detector_top", "daylight_detector_side", b=(0, 0, 0, 16, 6, 16))],
    "stone_slab_2": [box("planks_oak", "planks_oak", b=(0, 0, 0, 16, 8, 16))],
    "anvil_0": [box("anvil_base", "anvil_base", b=(2, 0, 2, 14, 4, 14)), box("anvil_base", "anvil_base", b=(4, 4, 3, 12, 5, 13)),
                box("anvil_base", "anvil_base", b=(6, 5, 4, 10, 10, 12)), box("anvil_top_damaged_0", "anvil_base", b=(3, 10, 0, 13, 16, 16))],
    "end_rod_0": [box("end_rod", "end_rod", b=(6, 0, 6, 10, 1, 10), uv=(2, 2)), box("end_rod", "end_rod", b=(7, 1, 7, 9, 16, 9), uv=(0, 0))],
    "chorus_flower_0": [box("chorus_flower", "chorus_flower", b=(2, 0, 2, 14, 14, 14)), box("chorus_flower", "chorus_flower", b=(2, 14, 2, 14, 16, 14))],
    "cobblestone_wall_10": [box("end_bricks", "end_bricks", b=b) for b in ((4, 0, 0, 12, 16, 4), (5, 0, 4, 11, 13, 12), (4, 0, 12, 12, 16, 16))],
    "cobblestone_wall_11": [box("prismarine_rough", "prismarine_rough", b=b) for b in ((4, 0, 0, 12, 16, 4), (5, 0, 4, 11, 13, 12), (4, 0, 12, 12, 16, 16))],
}
SHADE = {"top": (1.08, 1.06, 1.02), "left": (0.86, 0.85, 0.88), "right": (0.66, 0.68, 0.76)}

def tint(c, s): return tuple(min(255, int(c[i] * s[i])) for i in range(3)) + (c[3],)
def put(d, pts, c): d.polygon([(x * SS, y * SS) for x, y in pts], fill=c)
def block(tex, parts):
    im = Image.new("RGBA", (256 * SS, 256 * SS)); d = ImageDraw.Draw(im)
    P = lambda x, y, z: (128 + (x - z) * 103 / 16, 10 + (x + z) * 57 / 16 + (16 - y) * 122 / 16)
    for b in parts:
        x0, y0, z0, x1, y1, z1 = b["b"]; u0, v0 = b.get("uv", (None, None)); T, L, R = (tex(b[k]) for k in ("top", "left", "right"))
        def px(t, u, v):
            c = t.getpixel((u % 16, v % 16)); return c if c[3] > 20 else None
        def face(kind, t, us, vs, uvf, quad):
            for i in us:
                for j in vs:
                    c = px(t, *uvf(i, j))
                    if c: put(d, quad(i, j), tint(c, SHADE[kind]))
        off = u0 is not None
        face("top", T, range(x0, x1), range(z0, z1), (lambda i, j: (u0 + i - x0, v0 + j - z0)) if off else (lambda i, j: (i, j)), lambda i, j: [P(i, y1, j), P(i + 1, y1, j), P(i + 1, y1, j + 1), P(i, y1, j + 1)])
        face("left", L, range(x0, x1), range(y0, y1), (lambda i, j: (u0 + i - x0, v0 + y1 - 1 - j)) if off else (lambda i, j: (i, 15 - j)), lambda i, j: [P(i, j + 1, z1), P(i + 1, j + 1, z1), P(i + 1, j, z1), P(i, j, z1)])
        face("right", R, range(z0, z1), range(y0, y1), (lambda i, j: (u0 + i - z0, v0 + y1 - 1 - j)) if off else (lambda i, j: (15 - i, 15 - j)), lambda i, j: [P(x1, j + 1, i), P(x1, j + 1, i + 1), P(x1, j, i + 1), P(x1, j, i)])
    return im.resize((256, 256), Image.LANCZOS)
def item(t):
    """flat picture turned a little to the left, one pixel thick, like the game's own item icons"""
    x0, y0, x1, y1 = t.getbbox(); w, h = x1 - x0, y1 - y0; s = 190 / max(w + 1, h + 0.28 * w); kx, ky = s * 0.94, s
    im = Image.new("RGBA", (256 * SS, 256 * SS)); d = ImageDraw.Draw(im); tw = w * kx + s * 0.6; th = h * ky + w * kx * 0.28
    ox, oy = (256 - tw) / 2, (256 - th) / 2 + w * kx * 0.28; Q = lambda u, v: (ox + u * kx, oy + v * ky - u * kx * 0.28)
    n = 6
    for k in range(n, -1, -1):
        dx, dy = s * 0.6 * k / n, s * 0.22 * k / n
        for u in range(w):
            for v in range(h):
                c = t.getpixel((x0 + u, y0 + v))
                if c[3] < 20: continue
                if k: c = tint((c[0], c[1], c[2], 255), (0.45, 0.42, 0.5))
                put(d, [(x + dx, y + dy) for x, y in (Q(u, v), Q(u + 1, v), Q(u + 1, v + 1), Q(u, v + 1))], c)
    return im.resize((256, 256), Image.LANCZOS)

def main():
    packs = sys.argv[1:] or glob.glob(os.path.join(HERE, "..", "server", "static", "genoasvc", "genoa-*.mcpack"))
    if not packs: sys.exit("no resource pack found, pass its path")
    z = zipfile.ZipFile(packs[0]); names = z.namelist(); root = next(n for n in names if n.endswith("blocks.json"))[:-len("blocks.json")]; have = set(names)
    def load(p):
        for e in (".png", ".tga"):
            if root + p + e in have: return Image.open(io.BytesIO(z.read(root + p + e))).convert("RGBA")
        raise KeyError(p)
    os.makedirs(OUT, exist_ok=True); done = []
    jobs = [(n, lambda t=t: item(load("textures/items/" + t))) for n, t in ITEMS.items()] + [(n, lambda p=p: block(lambda t: load("textures/blocks/" + t), p)) for n, p in BLOCKS.items()]
    jobs.append(("shield_0", lambda: item(load("textures/entity/shield").crop((1, 1, 13, 23)))))
    for n, f in jobs:
        if f"{root}textures/ui/items/{n}.png" in have: continue
        try: f().save(os.path.join(OUT, n + ".png")); done.append(n)
        except KeyError as e: print("  no texture", e, "for", n)
    print(f"{len(done)} icons in {OUT}")
if __name__ == "__main__": main()
