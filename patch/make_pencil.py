"""Draws the pencil button for the name line on the plate screen (22x22 dots, 6x enlarged), in the look of the game's own grey X button."""
from PIL import Image
import os, sys
FACE, TOP, LEFT, SIDE, BOTTOM = (204, 204, 204), (232, 232, 232), (221, 221, 221), (176, 177, 181), (165, 167, 172)
PENCIL = {"d": (96, 96, 98), "l": (124, 124, 126), "k": (66, 66, 68), "e": (112, 112, 116)}
ART = ["..........ee.", ".........eeee", "........l.eee", ".......ldd.e.", "......lddd...", ".....lddd....", "....lddd.....", "...lddd......", "..lddd.......", ".k.dd........", ".kk.d........", "kkkk.........", "kk..........."]
def draw():
    im = Image.new("RGBA", (22, 22), (0, 0, 0, 0)); n = 20
    for y in range(n):
        for x in range(n): im.putpixel((x + 2, y + 2), (18, 26, 56, 150))                     # hard shadow
    for y in range(n):
        for x in range(n):
            c = TOP if y < 2 else BOTTOM if y >= n - 2 else LEFT if x < 2 else SIDE if x >= n - 2 else FACE
            if (y < 2 or y >= n - 2) and x >= n - 2: c = tuple(v - 18 for v in c)
            im.putpixel((x, y), c + (255,))
    for y, r in enumerate(ART):
        for x, k in enumerate(r):
            if k in PENCIL: im.putpixel((x + 3, y + 3), PENCIL[k] + (255,))
    return im.resize((132, 132), 0)
if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons_ui", "pen2.png")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True); draw().save(out); print("wrote", out)
