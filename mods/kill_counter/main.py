"""Example: counts the monsters you beat, remembers it, and gives a golden apple for every tenth."""

def setup(mod):
    @mod.on("mob_death")
    def count(e):
        if not e.by_player: return
        kills = mod.store.setdefault("kills", {})              # mod.store is saved by itself
        kills[e.mob.type] = kills.get(e.mob.type, 0) + 1
        total = sum(kills.values())
        mod.log(f"{e.mob.type} number {kills[e.mob.type]}, {total} in total")
        if total % 10 == 0:
            for player in e.world.players: player.give("golden_apple")
