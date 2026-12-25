"""Gives you 2 of each of the 41 vanilla mobs, once. To get them again: delete store.json in this folder (or raise ROUND)."""
ROUND = 1
MOBS = [14, 16, 19, 20, 21, 23, 24, 25, 26, 27, 29, 31, 36, 38, 39, 40, 41, 42, 43, 44, 46, 47, 48, 49, 50, 52, 54, 55, 57, 58, 59, 74, 75, 104, 105, 108, 110, 112, 113, 114, 115]

def setup(mod):
    @mod.on("player_join")
    def hand_out(e):
        done = mod.store.get("given", {})
        if done.get(str(e.player.id)) == ROUND: return
        done[str(e.player.id)] = ROUND; mod.store["given"] = done
        for n in MOBS: e.player.give(f"spawn_egg:{n}", 2)
        mod.log("gave 2 of each new mob")
