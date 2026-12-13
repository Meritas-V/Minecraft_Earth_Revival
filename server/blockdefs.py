"""One table for every survival block (11-13 Dec). Used by gen_inventory.py (catalog), game_state.py (item names), gen_recipes.py (smelting) and bedrock_server.py (hardness, drops, tool rules).
columns: legacy block ids | catalog name | kind (efficiency category) | vanilla hardness | drop item name or None | minimum pickaxe tier (0 = any tool/hand, 2 wood, 4 stone, 6 iron, 8 diamond) | axe block?
Set MCE_EXTRA_BLOCKS=0 to go back to the 25 original items (catalog + names)."""
import os
EXTRA_ON = os.environ.get("MCE_EXTRA_BLOCKS", "1") != "0"
# (ids, name, kind, hardness, drop, min_pick, axe)
BLOCKS = [
    ((1,), "stone", "stone", 1.5, "cobblestone", 2, False),
    ((4,), "cobblestone", "stone", 2.0, "cobblestone", 2, False),
    ((24,), "sandstone", "stone", 0.8, "sandstone", 2, False),
    ((45,), "brick_block", "stone", 2.0, "brick_block", 2, False),
    ((49,), "obsidian", "stone", 50.0, "obsidian", 8, False),
    ((87,), "netherrack", "stone", 0.4, "netherrack", 2, False),
    ((14,), "gold_ore", "stone", 3.0, "gold_ore", 6, False),
    ((15,), "iron_ore", "stone", 3.0, "iron_ore", 4, False),
    ((16,), "coal_ore", "stone", 3.0, "coal", 2, False),
    ((21,), "lapis_ore", "stone", 3.0, "lapis_ore", 4, False),
    ((56,), "diamond_ore", "stone", 3.0, "diamond", 6, False),
    ((73, 74), "redstone_ore", "stone", 3.0, "redstone_ore", 6, False),
    ((41,), "gold_block", "stone", 3.0, "gold_block", 2, False),
    ((42,), "iron_block", "stone", 5.0, "iron_block", 2, False),
    ((57,), "diamond_block", "stone", 5.0, "diamond_block", 2, False),
    ((133,), "emerald_block", "stone", 5.0, "emerald_block", 2, False),
    ((22,), "lapis_block", "stone", 3.0, "lapis_block", 4, False),
    ((152,), "redstone_block", "stone", 5.0, "redstone_block", 2, False),
    ((173,), "coal_block", "stone", 5.0, "coal_block", 2, False),
    ((61, 62), "furnace", "stone", 3.5, "furnace", 2, False),
    ((2,), "grass", "dirt", 0.6, "dirt", 0, False),
    ((3,), "dirt", "dirt", 0.5, "dirt", 0, False),
    ((12,), "sand", "sand", 0.5, "sand", 0, False),
    ((13,), "gravel", "sand", 0.6, "gravel", 0, False),
    ((82,), "clay", "dirt", 0.6, "clay", 0, False),
    ((79,), "ice", "glass", 0.5, None, 0, False),
    ((5,), "planks", "wood", 2.0, "planks", 0, True),
    ((17, 162), "log", "wood", 2.0, "log", 0, True),
    ((58,), "crafting_table", "wood", 2.5, "crafting_table", 0, True),
    ((18, 161), "leaves", "dirt", 0.2, None, 0, False),
    ((20,), "glass", "glass", 0.3, None, 0, False),
    ((31, 37, 38, 32), "plant", "dirt", 0.0, None, 0, False),
    ((78,), "snow_layer", "dirt", 0.1, None, 0, False),
    ((81,), "cactus", "dirt", 0.4, "cactus", 0, False),
    ((129,), "emerald_ore", "stone", 3.0, None, 6, False),
    ((10, 11), "lava", "stone", -1, None, 0, False),
]
ORIGINAL = {"dirt", "stone", "cobblestone", "planks", "sand", "gravel", "glass", "log", "grass", "crafting_table", "furnace"}
CATALOG_BLOCKS = [b for b in BLOCKS if b[1] not in ("plant", "leaves", "ice", "snow_layer", "emerald_ore", "lava") and (EXTRA_ON or b[1] in ORIGINAL)]
EXTRA_BLOCK_NAMES = [b[1] for b in CATALOG_BLOCKS if b[1] not in ORIGINAL]
EXTRA_ITEM_NAMES = ["gold_ingot"] if EXTRA_ON else []
BY_ID = {i: b for b in BLOCKS for i in b[0]}
def hits_by_hand(name):
    """catalog health (whole number) = taps with a bare hand (about 0.3 s each)"""
    for b in BLOCKS:
        if b[1] == name:
            h = b[3]; return max(2, min(60, round(h * (5.0 if b[5] else 1.5) / 0.3 / 2)))
    return 3
