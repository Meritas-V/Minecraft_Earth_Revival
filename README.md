# Minecraft Earth, offline

An experiment in bringing Minecraft Earth (Genoa 0.33.0, Android arm64) back to life without Mojang's servers.
The game is patched to talk to two small Python servers running on your own PC:

- **REST backend** (`server/mock_server.py`, TCP 8081-8084): sign-in, item catalog, inventory, recipes, crafting.
- **AR / Bedrock server** (`server/bedrock_server.py`, UDP 19132): serves the buildplate world over a minimal Bedrock (RakNet) protocol: chunks, block placing and breaking, liquids, held items.

It is a work in progress and a reverse-engineering project, so expect rough edges.

## What works

- Sign-in, 574 items with names, 445 crafting and 88 smelting recipes
- Buildplate AR world: walking around, placing and breaking blocks, water and lava flow
- Inventory and hotbar that stay consistent after crafting and smelting
- Fake Nether and End themed terrain (`BEDROCK_DIM=nether|end` together with `BEDROCK_SG_DIM=0`). Real dimensions crash the client.

## What does not work yet

- Some blocks (for example end stone) cannot be placed: the client never sends the placement request
- Missing textures or descriptions for a few items (music discs, iron nugget, shield, banner pattern)
- Ghost blocks if you spam placements at the edge of the plate
- Mobs, chests, doors, durability, crack animation

## Not included

No game files are in this repository: no APK, no resource packs, no decompiled code. You need your own copy of the
original `Minecraft Earth 0.33.0` APK. `server/recipes_src.json` is a snapshot of recipe data read from that APK.

## Setup

Requirements: Python 3.10+, Java (for APK signing), an arm64 Android phone on the same network as the PC.

1. Put your original APK next to this folder (`Minecraft+Earth_0.33.0_APKPure.apk`, see `patch/patch_apk.py`) and put
   [uber-apk-signer](https://github.com/patrickfav/uber-apk-signer) at `tools/uber-apk-signer-1.3.0.jar`.
2. Build the patched APK with your PC's LAN IP: `build_apk.bat 192.168.x.x`. This rewrites the three backend URLs in
   `libgenoa.so`, applies a few small binary fixes and re-signs the APK. The result lands in `out/`.
   The patcher can use a build of the APK with the Java license check disabled (`base/MinecraftEarth_licensed_base.apk`);
   you have to make that one yourself, it is not part of this repository.
3. Generate the data files: `cd server`, then `python gen_inventory.py` and `python gen_recipes.py`.
4. Start both servers (two terminals): `run_server.bat 192.168.x.x` and `run_bedrock.bat`.
5. Allow TCP 8081-8084 and UDP 19132 through the Windows firewall, install the APK on the phone and open it.

`python give.py wool:14 64` hands you items, `python give.py list wool` searches the item list. Environment variables
at the top of `bedrock_server.py` tune break speed, liquid speed and the test dimensions.

## Disclaimer

Minecraft Earth is a trademark and product of Mojang / Microsoft. This project is unofficial and not affiliated with
them. It contains none of their assets or code.
