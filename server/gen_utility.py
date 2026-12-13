# Writes responses/genoasvc/GET_api_v1.1_player_utilityBlocks.json
# Shape decoded from the decompile (PlayerUtilityBlocks / CraftingTable / SmeltingFurnace):
#   result = {"crafting": {<blockId>: CraftingTable}, "smelting": {<blockId>: SmeltingFurnace}}   (objects keyed by id)
#   slot keys: sessionId, recipeId, output{itemId,quantity}|null, escrow[{itemId,quantity}], completed, available, total,
#              nextCompletionUtc, totalCompletionUtc, state ("Empty","Active","Paused","Locked","Completed"),
#              boostState{rates}|null, unlockPrice{cost,discount}|null, streamVersion
#   furnace extra: fuel|null, burning|null, hasSufficientFuel, heatAppliedToCurrentItem
import json, uuid
from pathlib import Path
NS = uuid.UUID("6d1c0a52-1b7e-4c63-9a41-7f3d0c2e5b10")
bid = lambda n: str(uuid.uuid5(NS, "utility:" + n))

def slot():
    return {"sessionId": None, "recipeId": None, "output": None, "escrow": [],
            "completed": 0, "available": 0, "total": 0,
            "nextCompletionUtc": None, "totalCompletionUtc": None,
            "state": "Empty", "boostState": None, "unlockPrice": None, "streamVersion": 0}

def furnace():
    d = slot()
    d.update({"fuel": None, "burning": None, "hasSufficientFuel": False, "heatAppliedToCurrentItem": 0})
    return d

crafting = {bid("crafting_table_1"): slot(), bid("crafting_table_2"): slot()}
smelting = {bid("furnace_1"): furnace()}
env = {"result": {"crafting": crafting, "smelting": smelting},
       "expiration": None, "continuationToken": None, "updates": {}}
out = Path(__file__).parent / "responses" / "genoasvc" / "GET_api_v1.1_player_utilityBlocks.json"
out.write_text(json.dumps(env, indent=1), encoding="utf-8")
print("wrote", out.name, len(crafting), "crafting,", len(smelting), "smelting")
