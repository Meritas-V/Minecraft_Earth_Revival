"""Example: every fourth ore or so gives twice as much."""
import random

ORES = {14, 15, 16, 21, 56, 73, 74, 129, 153}      # gold, iron, coal, lapis, diamond, redstone (2), emerald, quartz

def setup(mod):
    @mod.on("block_drops")
    def twice(e):
        if e.block in ORES and random.random() < 0.25:
            e.drops = [(item, count * 2) for item, count in e.drops]
            mod.log("lucky:", e.drops)
