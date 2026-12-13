"""Nether / End test terrain (13 Dec). Legacy ids, same chunk layout as terrain.World (index (x*16+z)*H + y).
Only a boilerplate to see what the Earth client does with other dimensions; not a faithful port of the real generators."""
import terrain
H = terrain.H
AIR, BEDROCK, LAVA, GRAVEL = 0, 7, 11, 13
NETHERRACK, SOULSAND, GLOWSTONE, QUARTZ_ORE, OBSIDIAN, ENDSTONE = 87, 88, 89, 153, 49, 121

def _n(x, z, seed, salt, scale):
    return terrain._vnoise(x / scale, z / scale, seed, salt)

def gen(dim, world, cx, cz):
    blocks = bytearray(16 * 16 * H); data = bytearray(16 * 16 * H)
    s, y0 = world.seed, world.y0
    for x in range(16):
        for z in range(16):
            wx, wz = cx * 16 + x, cz * 16 + z
            col = (x * 16 + z) * H
            if dim == "nether":
                floor = y0 + 6 + int(_n(wx, wz, s, 1, 9.0) * 12)
                ceil = y0 + 36 - int(_n(wx, wz, s, 2, 11.0) * 10)
                lava = y0 + 8
                for y in range(y0, H):
                    if y == y0: b = BEDROCK
                    elif y < floor: b = NETHERRACK
                    elif y >= ceil: b = NETHERRACK
                    elif y <= lava: b = LAVA
                    else: b = AIR
                    if b == NETHERRACK:
                        r = terrain._h(wx * 31 + y, wz, s, 5)
                        if y == floor - 1 and _n(wx, wz, s, 3, 6.0) > 0.62: b = SOULSAND
                        elif y == floor - 1 and _n(wx, wz, s, 4, 5.0) > 0.7: b = GRAVEL
                        elif r < 0.02: b = QUARTZ_ORE
                        elif y == ceil and r > 0.93: b = GLOWSTONE
                    blocks[col + y] = b
                blocks[col + H - 1] = BEDROCK
            else:                                   # end: one island of end stone, a few obsidian pillars
                dx, dz = wx - 0.5, wz - 0.5
                d = (dx * dx + dz * dz) ** 0.5
                top = y0 + 14 + int(_n(wx, wz, s, 6, 7.0) * 3)
                bot = top - max(0, 10 - int(d * 0.35))
                if d < 40:
                    for y in range(max(y0, bot), top):
                        blocks[col + y] = ENDSTONE
    for px, pz in ((6, 6), (-6, 6), (6, -6), (-6, -6)):       # obsidian pillars
        if dim == "end" and cx * 16 <= px < cx * 16 + 16 and cz * 16 <= pz < cz * 16 + 16:
            col = ((px - cx * 16) * 16 + (pz - cz * 16)) * H
            for y in range(world.y0 + 14, world.y0 + 24): blocks[col + y] = OBSIDIAN
    if world.plate:
        px, pz, ps = world.plate
        for x in range(16):
            for z in range(16):
                wx, wz = cx * 16 + x, cz * 16 + z
                if not (px <= wx < px + ps and pz <= wz < pz + ps):
                    col = (x * 16 + z) * H
                    blocks[col:col + H] = bytes(H); data[col:col + H] = bytes(H)
    return blocks, data
