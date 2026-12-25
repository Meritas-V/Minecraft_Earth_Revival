"""Draws a mob's model with its texture as a 256 x 256 picture, from the same corner as the game's own mob icons (used by make_pack.py)."""
import io, math
def mat(rx, ry, rz):
    cx, sx, cy, sy, cz, sz = (f(math.radians(a)) for a in (rx, ry, rz) for f in (math.cos, math.sin))
    X = ((1, 0, 0), (0, cx, -sx), (0, sx, cx)); Y = ((cy, 0, sy), (0, 1, 0), (-sy, 0, cy)); Z = ((cz, -sz, 0), (sz, cz, 0), (0, 0, 1))
    m = lambda A, B: tuple(tuple(sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)) for i in range(3)); return m(Z, m(Y, X))
def ap(M, v): return tuple(sum(M[i][k] * v[k] for k in range(3)) for i in range(3))
def bones(geos, name):
    """a model may build on another one ("geometry.a:geometry.b")"""
    for key, g in geos.items():
        if key.split(":")[0] != name: continue
        base, size = bones(geos, key.split(":", 1)[1]) if ":" in key else ({}, (None, None)); out = {k: dict(v) for k, v in base.items()}
        for b in g.get("bones") or []:
            if b.get("reset"): out[b["name"]] = dict(b)
            else: out[b["name"]] = {**out.get(b["name"], {}), **b}
        d = g.get("description", g); return out, (d.get("texturewidth") or d.get("texture_width") or size[0], d.get("textureheight") or d.get("texture_height") or size[1])
    return {}, (None, None)
def picture(parts, pose, turn=45, hide=(), solid=False):
    """parts = [(bones, (texture width, height), PIL picture)], pose = {bone: ((rx, ry, rz), (x, y, z))} -> PNG"""
    from PIL import Image, ImageDraw
    quads = []; V = mat(0, turn, 0); T = mat(-30, 0, 0)
    for bs, (tw, th), tex in parts:
        px = tex.load(); tw, th = tw or 64, th or tex.height * 64 // tex.width; fx, fy = tex.width / tw, tex.height / th
        def chain(n, seen=()):
            l = []
            while n and n in bs and n not in l: l.append(n); n = bs[n].get("parent")
            return l
        for n, b in bs.items():
            up = chain(n)
            if any(u in hide for u in up) or b.get("neverRender"): continue
            for c in b.get("cubes") or []:
                (ox, oy, oz), (w, h, d) = c["origin"], c["size"]; uv = c.get("uv", [0, 0]); inf = c.get("inflate", b.get("inflate", 0)) or 0; mir = c.get("mirror", b.get("mirror", False))
                if not isinstance(uv, list): continue
                u, v = uv; W, H, D = (max(int(math.floor(q)), 0) for q in (w, h, d)); p0 = (ox - inf, oy - inf, oz - inf); s = (w + 2 * inf, h + 2 * inf, d + 2 * inf)
                # face: uv corner, size, function (i, j in 0..1) -> point, brightness. North = -z = the mob's front
                F = [((u + D, v + D), (W, H), lambda i, j: (p0[0] + s[0] * i, p0[1] + s[1] * (1 - j), p0[2]), .86), ((u + D + W + D, v + D), (W, H), lambda i, j: (p0[0] + s[0] * (1 - i), p0[1] + s[1] * (1 - j), p0[2] + s[2]), .86),
                     ((u + D, v), (W, D), lambda i, j: (p0[0] + s[0] * i, p0[1] + s[1], p0[2] + s[2] * (1 - j)), 1.0), ((u + D + W, v), (W, D), lambda i, j: (p0[0] + s[0] * i, p0[1], p0[2] + s[2] * (1 - j)), .5),
                     ((u, v + D), (D, H), lambda i, j: (p0[0], p0[1] + s[1] * (1 - j), p0[2] + s[2] * (1 - i)), .66), ((u + D + W, v + D), (D, H), lambda i, j: (p0[0] + s[0], p0[1] + s[1] * (1 - j), p0[2] + s[2] * i), .66)]
                for (fu, fv), (nu, nv), at, light in F:
                    for a in range(int(nu * fx)):
                        for e in range(int(nv * fy)):
                            aa = nu * fx - 1 - a if mir else a; X, Y = int(fu * fx + aa), int(fv * fy + e)
                            if not (0 <= X < tex.width and 0 <= Y < tex.height): continue
                            r, g, bl, al = px[X, Y]
                            if al < 26 and not (solid and (r or g or bl)): continue
                            q = [at((a + i) / (nu * fx), (e + j) / (nv * fy)) for i, j in ((0, 0), (1, 0), (1, 1), (0, 1))]
                            for z in up:
                                piv = bs[z].get("pivot", (0, 0, 0)); rot, mv = pose.get(z, ((0, 0, 0), (0, 0, 0))); own = (bs[z].get("bind_pose_rotation") if z == n else None) or bs[z].get("rotation") or (0, 0, 0)      # the parts hanging on a bone are drawn as if it was not turned
                                M = mat(-rot[0] - own[0], rot[1] + own[1], -rot[2] - own[2]); q = [tuple(k + piv[t] + mv[t] for t, k in enumerate(ap(M, [o[t] - piv[t] for t in range(3)]))) for o in q]
                            q = [ap(T, ap(V, o)) for o in q]; (x0, y0, _), (x1, y1, _), (x2, y2, _) = q[:3]
                            quads.append((sum(o[2] for o in q) / 4, q, (int(r * light), int(g * light), int(bl * light), al)))
    if not quads: return None
    quads.sort(key=lambda t: -t[0]); xs = [o[0] for _, q, _ in quads for o in q]; ys = [o[1] for _, q, _ in quads for o in q]; S = 3 * 212 / max(max(xs) - min(xs), max(ys) - min(ys)); cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    im = Image.new("RGBA", (768, 768)); dr = ImageDraw.Draw(im)
    for _, q, c in quads: dr.polygon([(384 + (o[0] - cx) * S, 384 - (o[1] - cy) * S) for o in q], fill=(*c[:3], 255), outline=(*c[:3], 255))
    b = io.BytesIO(); im.resize((256, 256), Image.LANCZOS).save(b, "PNG"); return b.getvalue()
