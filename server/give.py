#!/usr/bin/env python3
"""Hands items to the player (edits player_save.json -> 'owned'; the backpack list shows owned minus what is in the hotbar).
   python give.py all 64          every item in the catalog gets 64 (heavy: the inventory packet gets big)
   python give.py wool:14 64      one item: key = name or name:aux (wool:14 = red wool)
   python give.py list wool       list the keys that contain 'wool'
Start the game again (or reopen the inventory) afterwards."""
import sys, json
import game_state, itemdefs
a = sys.argv[1:]
if not a: print(__doc__); raise SystemExit
if a[0] == "list":
    print(*[k for k in itemdefs.ALL_KEYS if not a[1:] or a[1] in k], sep="\n"); raise SystemExit
sv = game_state.load(); o = game_state.owned(sv)
n = int(a[1]) if len(a) > 1 else 64
keys = itemdefs.ALL_KEYS if a[0] == "all" else [a[0]]
for k in keys:
    if k not in itemdefs.ITEMS: print("unknown item key:", k, "(try: give.py list", k.split(":")[0] + ")"); raise SystemExit(1)
    o[k] = o.get(k, 0) + n
sv["owned"] = o; game_state.store(sv)
print(f"gave {n} x {len(keys)} item(s)")
