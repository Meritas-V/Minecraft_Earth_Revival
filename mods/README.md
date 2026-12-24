# Mods

A mod is a folder in here with two files. It is Python, it runs in the game server, and the phone needs nothing for it.

    mods\my_mod\mod.json      {"name": "My mod", "version": "1.0", "api": 1, "enabled": true}
    mods\my_mod\main.py       has a function setup(mod)

Folder names: only a-z, 0-9 and _. After a change: restart `bedrock_server.py`. The log shows every mod that loaded, or why one did not.
Two examples are included and switched off: `lucky_ores` and `kill_counter` (set `"enabled": true` in their mod.json).
`"needs": ["other_mod"]` in mod.json makes sure the other one is loaded first.

    def setup(mod):
        @mod.on("block_break")
        def no_glass(e):
            if e.block == 20: e.cancel()          # glass cannot be broken any more

## Events

`e.world` is always there. "Can be stopped" means `e.cancel()` works.

| event | what e has | |
|---|---|---|
| block_break | player, pos, block, variant, tool | can be stopped |
| block_place | player, pos, block, variant | can be stopped |
| block_drops | player, pos, block, variant, tool, drops | change `e.drops`, a list of (item, count) |
| player_hurt | player, damage, by, pos | can be stopped, change `e.damage` |
| player_death, player_eat | player, by / player, item, healed | |
| player_join, player_leave | player | |
| mob_spawn | type, pos, placed, returning | can be stopped |
| mob_hurt | mob, damage, by_player | can be stopped, change `e.damage` |
| mob_death | mob, by_player, drops | change `e.drops` |
| plate_open | | the plate is loaded, nobody is in it yet |

## What a mod can use

- `mod.on(event, function)`, `mod.every(seconds, function)`, `mod.after(seconds, function)`, `mod.log(...)`
- `mod.store`: a dict that is saved by itself (numbers, texts, lists, dicts)
- `mod.world`: `players`, `mobs`, `info`, `get(x, y, z)`, `set(x, y, z, block, variant)`, `inside(x, y, z)`, `drop(item, count, x, y, z)`, `spawn(mob, x, y, z)`
- a player: `id`, `pos`, `health`, `give(item, count)`, `heal(n)`, `hurt(n)`
- a mob: `type`, `pos`, `health`, `alive`, `placed`, `hurt(n)`, `remove()`

All item and mob names are in `ITEMS.txt`. Blocks are the classic numbers (1 stone, 2 grass, 3 dirt, 5 planks...).

## Rules that keep a mod working later

- Use only what is listed here. Do not import files of the server: they will move into the app.
- Never assume there is one player. Use `e.player`, or go through `world.players`.
- A function that fails 5 times is switched off until the next start; the game goes on.
- Mods are normal Python programs with full access to the PC. Only use ones you trust.

## Not covered yet

Chests, doors, redstone, explosions, sand falling and water do not send events. A mob placed by hand sends
`mob_spawn`, not `block_place`. New blocks, items, textures and menus need changes in the app itself (`native\`).
