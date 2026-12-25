"""The classic vanilla recipes that are NOT among the 608 files in the APK (stick, chest, crafting table, tools, armor, redstone parts, storage blocks ...).
Line format:  result[:aux][*count] = ingredient[:aux][*qty] + ...      (an ingredient without :aux accepts every variant)
A line is only used when no APK recipe already makes that result item (see gen_recipes.py). A trailing '#' comment is allowed."""

EXTRA = """
planks*4 = log:0
planks:1*4 = log:1
planks:2*4 = log:2
planks:3*4 = log:3
planks:4*4 = log2:0
planks:5*4 = log2:1
stick*4 = planks*2
crafting_table = planks*4
chest = planks*8
torch*4 = coal + stick
ladder*3 = stick*7
fence*3 = planks:0*4 + stick*2
fence:1*3 = planks:1*4 + stick*2
fence:2*3 = planks:2*4 + stick*2
fence:3*3 = planks:3*4 + stick*2
fence:4*3 = planks:4*4 + stick*2
fence:5*3 = planks:5*4 + stick*2
trapdoor*2 = planks:0*6
wooden_button = planks:0
wooden_pressure_plate = planks:0*2
wooden_slab*6 = planks:0*3
wooden_slab:1*6 = planks:1*3
wooden_slab:2*6 = planks:2*3
wooden_slab:3*6 = planks:3*3
wooden_slab:4*6 = planks:4*3
wooden_slab:5*6 = planks:5*3
oak_stairs*4 = planks:0*6
spruce_stairs*4 = planks:1*6
birch_stairs*4 = planks:2*6
jungle_stairs*4 = planks:3*6
acacia_stairs*4 = planks:4*6
dark_oak_stairs*4 = planks:5*6
bowl*4 = planks*3
bucket = iron_ingot*3
shears = iron_ingot*2
flint_and_steel = iron_ingot + flint
compass = iron_ingot*4 + redstone
clock = gold_ingot*4 + redstone
fishing_rod = stick*3 + string*2
paper*3 = reeds*3
book = paper*3 + leather
bookshelf = planks*6 + book*3
sugar = reeds
bread = wheat*3
cookie*8 = wheat*2 + dye:3
mushroom_stew = bowl + brown_mushroom + red_mushroom
golden_apple = apple + gold_ingot*8
golden_carrot = carrot + gold_nugget*8
speckled_melon = melon + gold_nugget*8
pumpkin_pie = pumpkin + sugar + egg
pumpkin_seeds*4 = pumpkin
melon_seeds = melon
rabbit_stew = cooked_rabbit + carrot + baked_potato + brown_mushroom + bowl
gold_nugget*9 = gold_ingot
iron_nugget*9 = iron_ingot
gold_ingot = gold_nugget*9
iron_ingot = iron_nugget*9
iron_ingot*9 = iron_block
gold_ingot*9 = gold_block
diamond*9 = diamond_block
emerald*9 = emerald_block
coal*9 = coal_block
redstone*9 = redstone_block
dye:4*9 = lapis_block
gold_block = gold_ingot*9
iron_block = iron_ingot*9
diamond_block = diamond*9
emerald_block = emerald*9
coal_block = coal:0*9
redstone_block = redstone*9
lapis_block = dye:4*9
hay_block = wheat*9
slime = slime_ball*9
slime_ball*9 = slime
dye:15*3 = bone
glass_pane*16 = glass*6
iron_bars*16 = iron_ingot*6
sandstone = sand:0*4
red_sandstone = sand:1*4
stonebrick*4 = stone:0*4
stone_slab:0*6 = stone:0*3
stone_slab:1*6 = sandstone:0*3
stone_slab:3*6 = cobblestone*3
stone_slab:4*6 = brick_block*3
stone_slab:5*6 = stonebrick:0*3
stone_slab:6*6 = nether_brick*3
stone_slab:7*6 = quartz_block:0*3
stone_stairs*4 = cobblestone*6
stone_brick_stairs*4 = stonebrick:0*6
nether_brick_stairs*4 = nether_brick*6
quartz_stairs*4 = quartz_block:0*6
sandstone_stairs*4 = sandstone:0*6
red_sandstone_stairs*4 = red_sandstone:0*6
purpur_stairs*4 = purpur_block*6
cobblestone_wall*6 = cobblestone*6
cobblestone_wall:1*6 = mossy_cobblestone*6
brick_block = brick*4
nether_brick = netherbrick*4
quartz_block = quartz*4
clay = clay_ball*4
snow = snowball*4
glowstone = glowstone_dust*4
sea_lantern = prismarine_shard*4 + prismarine_crystals*5
prismarine = prismarine_shard*4
purpur_block*4 = chorus_fruit_popped*4
end_rod*4 = blaze_rod + chorus_fruit_popped
magma = magma_cream*4
nether_wart_block = nether_wart*9
red_nether_brick = netherbrick*2 + nether_wart*2
bone_block = dye:15*9
observer = cobblestone*6 + redstone*2 + quartz
beacon = glass*5 + netherStar + obsidian*3
flower_pot = brick*3
frame = stick*8 + leather
painting = stick*8 + wool
sign*3 = planks*6 + stick
glass_bottle*3 = glass*3
bed = wool:0*3 + planks*3
lead*2 = string*4 + slime_ball
minecart = iron_ingot*5
piston = planks*3 + cobblestone*4 + iron_ingot + redstone
hopper = iron_ingot*5 + chest
repeater = redstone_torch*2 + redstone + stone:0*3
lever = stick + cobblestone
stone_button = stone:0
stone_pressure_plate = stone:0*2
heavy_weighted_pressure_plate = iron_ingot*2
light_weighted_pressure_plate = gold_ingot*2
tripwire_hook*2 = iron_ingot + stick + planks
redstone_torch = redstone + stick
redstone_lamp = redstone*4 + glowstone
noteblock = planks*8 + redstone
daylight_detector = glass*3 + quartz*3 + wooden_slab*3
tnt = gunpowder*5 + sand*4
rail*16 = iron_ingot*6 + stick
golden_rail*6 = gold_ingot*6 + stick + redstone
iron_trapdoor = iron_ingot*4
carpet:0*3 = wool:0*2
wool:0*1 = wool + dye:15
wool:1*1 = wool + dye:14
wool:2*1 = wool + dye:13
wool:3*1 = wool + dye:12
wool:4*1 = wool + dye:11
wool:5*1 = wool + dye:10
wool:6*1 = wool + dye:9
wool:7*1 = wool + dye:8
wool:8*1 = wool + dye:7
wool:9*1 = wool + dye:6
wool:10*1 = wool + dye:5
wool:11*1 = wool + dye:4
wool:12*1 = wool + dye:3
wool:13*1 = wool + dye:2
wool:14*1 = wool + dye:1
wool:15*1 = wool + dye:0
cake = sugar*2 + egg + wheat*3 + bucket
stripped_oak_log = log:0
spruce_trapdoor*2 = planks:1*6
spruce_button = planks:1
spruce_pressure_plate = planks:1*2
stripped_spruce_log = log:1
birch_trapdoor*2 = planks:2*6
birch_button = planks:2
birch_pressure_plate = planks:2*2
stripped_birch_log = log:2
jungle_trapdoor*2 = planks:3*6
jungle_button = planks:3
jungle_pressure_plate = planks:3*2
stripped_jungle_log = log:3
acacia_trapdoor*2 = planks:4*6
acacia_button = planks:4
acacia_pressure_plate = planks:4*2
stripped_acacia_log = log2:0
dark_oak_trapdoor*2 = planks:5*6
dark_oak_button = planks:5
dark_oak_pressure_plate = planks:5*2
stripped_dark_oak_log = log2:1
stone_slab3:0*6 = end_bricks*3
stone_slab3:1*6 = red_sandstone:3*3
stone_slab3:2*6 = stone:6*3
stone_slab3:3*6 = stone:5*3
stone_slab3:4*6 = stone:3*3
stone_slab3:5*6 = stone:4*3
stone_slab3:6*6 = stone:1*3
stone_slab3:7*6 = stone:2*3
stone_slab4:0*6 = stonebrick:1*3
stone_slab4:1*6 = quartz_block:3*3
stone_slab4:2*6 = stone:0*3
stone_slab4:3*6 = sandstone:2*3
stone_slab4:4*6 = red_sandstone:2*3
carved_pumpkin = pumpkin
grindstone = stick*2 + stone_slab4:2 + planks*2
stonecutter_block = iron_ingot + stone*3
loom = string*2 + planks*2
rainbow_carpet*3 = rainbow_wool*2
"""

# tools / armor: generated (material per tier)
TOOL_MATERIAL = {"wooden": "planks", "stone": "cobblestone", "iron": "iron_ingot", "golden": "gold_ingot", "diamond": "diamond"}
TOOL_SHAPE = {"pickaxe": (3, 2), "axe": (3, 2), "shovel": (1, 2), "hoe": (2, 2), "sword": (2, 1)}        # (material, sticks)
ARMOR_MATERIAL = {"leather": "leather", "iron": "iron_ingot", "golden": "gold_ingot", "diamond": "diamond"}
ARMOR_COUNT = {"helmet": 5, "chestplate": 8, "leggings": 7, "boots": 4}

def _tok(t):
    t = t.strip(); q = 1
    if "*" in t: t, q = t.rsplit("*", 1); q = int(q)
    n, _, a = t.partition(":")
    return n, (int(a) if a != "" else None), q

def load_extra():
    """-> list of dicts like recipes_src.json entries (kind 'shapeless', tags ['crafting_table'])"""
    out = []
    for i, ln in enumerate(EXTRA.strip().splitlines()):
        ln = ln.split("#")[0].strip()
        if not ln: continue
        lhs, rhs = ln.split("=", 1)
        rn, ra, rq = _tok(lhs)
        ing = {}
        for t in rhs.split("+"):
            n, a, q = _tok(t); ing[(n, a)] = ing.get((n, a), 0) + q
        out.append({"id": f"x{i}_{rn}{'' if not ra else '_' + str(ra)}", "tags": ["crafting_table"], "kind": "shapeless",
                    "ingredients": [[n, a, q] for (n, a), q in ing.items()], "result": [rn, ra or 0, rq]})
    for tier, mat in TOOL_MATERIAL.items():
        for tool, (m, s) in TOOL_SHAPE.items():
            ing = [[mat, None, m]] + ([["stick", None, s]] if s else [])
            out.append({"id": f"x_{tier}_{tool}", "tags": ["crafting_table"], "kind": "shapeless", "ingredients": ing, "result": [f"{tier}_{tool}", 0, 1]})
    for tier, mat in ARMOR_MATERIAL.items():
        for part, n in ARMOR_COUNT.items():
            out.append({"id": f"x_{tier}_{part}", "tags": ["crafting_table"], "kind": "shapeless", "ingredients": [[mat, None, n]], "result": [f"{tier}_{part}", 0, 1]})
    return out
