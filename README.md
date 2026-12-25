# Minecraft Earth, offline

An experiment in bringing Minecraft Earth (Genoa 0.33.0, Android arm64) back to life without Mojang's servers.
The game is patched to talk to two small Python servers. They can run on your PC, or **inside the app itself, so the phone needs nothing else**:

- **REST backend** (`server/mock_server.py`, TCP 8081-8084): sign-in, catalog, inventory, crafting, map, tappables, challenges, store, adventures.
- **AR / Bedrock server** (`server/bedrock_server.py`, UDP 19132): the world of a buildplate or adventure over a minimal Bedrock (RakNet) protocol.

It is a work in progress and a reverse-engineering project, so expect rough edges.

## What works

- Sign-in, 643 inventory entries (blocks, items, mobs), 445 crafting and 88 smelting recipes
- Several buildplates of different sizes with 17 terrain styles (forest, desert, mountains, swamp, caverns...), each saved on its own, with a real preview in the list
- Placing and breaking blocks with crack animation, tool speeds and drops that fly to you and land in the hotbar, water and lava flow
- Mobs: the vanilla ones and the Minecraft Earth ones. You can fight them, they fight back (melee, arrows, potions, thrown bones and rotten flesh), and you can capture them into the inventory
- Health, food, suffocation, death screen and going back to the map
- Doors, trapdoors, gates, levers, buttons, pressure plates, redstone dust, torches and lamps
- Chests by tapping: tap with an item to store it, tap with a tool or the hand to look inside, tap again to take everything
- The held item is visible in first person
- Fake Nether and End themed terrain. Real dimensions crash the client
- The map: real ground around you from OpenStreetMap, with roads, water, forests and raised buildings. Areas you have been to work without internet, made-up land everywhere else
- Tappables: trees, mounds, animals and chests around you, with loot and three rarities
- Adventure crystals that open private adventures, daily and endless challenges, a store with generated buildplates, renaming plates
- Journal and activity log, descriptions for the items that had none
- Multiplayer over a phone hotspot or the same Wi-Fi: invite by QR code, up to 3 guests, everybody keeps his own items. Tested with one phone and a simulated guest on a laptop (`server/fake_player.py`, `server/test_multiplayer.py`)
- Mods: small Python scripts for the server, see `mods/README.md`
- Our own C code inside the game (`native/`): store tabs, plate names, lighter previews, building colours, starting the server
- Standalone app: Python and both servers inside the APK

## What does not work yet

- Pistons, hoppers and similar blocks can be placed but do nothing
- Crafting tables on a plate crash the client, so the server refuses them
- Double chests, tool durability
- Boosts and potions, seasons
- Multiplayer between two real phones is untested (see above)

## Not included

No game files are in this repository: no APK, no resource packs, no decompiled code. You need your own copy of the
original `Minecraft Earth 0.33.0` APK and of its resource pack (`server/static/genoasvc/genoa-2020.1214.4.mcpack`). `server/recipes_src.json` is a snapshot of recipe data read from that APK.

## Setup

Requirements: Python 3.10+, Java (for APK signing), an arm64 Android phone on the same network as the PC.

1. Put your original APK next to this folder (`Minecraft+Earth_0.33.0_APKPure.apk`, see `patch/patch_apk.py`) and put
   [uber-apk-signer](https://github.com/patrickfav/uber-apk-signer) at `tools/uber-apk-signer-1.3.0.jar`.
   For `--own-code`: `pip install ziglang` (a C compiler as a Python package), then `python native/build.py`.
2. Optional: `python patch/make_icons.py <your resource pack>` draws the slot icons the original pack does not have (anvil, shield, glass bottle...). Needs Pillow. The next step picks them up. `python patch/make_pack.py` (also Pillow) adds 41 vanilla mobs and three more trees for the map: it downloads the vanilla 1.14 resource pack and makes a new game pack with their models. `--back` undoes it.
3. Build the patched APK with your PC's LAN IP: `build_apk.bat 192.168.x.x --clamp-mode --crack-tick --crack-visible --crack-events --hand-force --ar-keep --back-to-map --all-blocks --arrow-trail --big-tappables --no-timer --store --own-code`
   (every switch is explained in `patch/patch_apk.py`). This rewrites the three backend URLs in
   `libgenoa.so`, applies a few small binary fixes and re-signs the APK. The result lands in `out/`.
   The patcher can use a build of the APK with the Java license check disabled (`base/MinecraftEarth_licensed_base.apk`);
   you have to make that one yourself, it is not part of this repository.
4. Generate the data files: `cd server`, then `python gen_inventory.py` and `python gen_recipes.py`.
5. `pip install cryptography`, then start both servers (two terminals, `set MCE_STORE=1` first for the store): `run_server.bat 192.168.x.x` and `run_bedrock.bat`.
6. Allow TCP 8081-8084 and UDP 19132 through the Windows firewall, install the APK on the phone and open it.

### Everything in the app

Needs Python 3.14 on the PC. Do steps 1, 2 and 4, then:

1. `python phone/get_python.py` (once): gets Python for Android from python.org.
2. `build_apk.bat 127.0.0.1` with the same switches plus `--with-server`.
   Add `--clean` for a build to give to somebody else: a fresh start, none of your own saves, plates or places.

The servers start and stop with the game, saves stay in the app when you install a new version over it, and files in
`Android/data/com.mojang.minecraftearth/files/earth_in` are copied over the server folder at the next start.
`python server/realmap.py <lat> <lon> [km]` saves the map of an area beforehand.

### Small tools

`python plates.py` lists the buildplates, `python plates.py add <key> <size> <style> [seed]` adds one.
`python give.py wool:14 64` hands you items, `python give.py list wool` searches the item list. Environment variables
at the top of `bedrock_server.py` tune break speed, liquid speed and the test dimensions.

## Credits

Map data (c) [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, available under the ODbL, fetched through the Overpass API.

## Disclaimer

Minecraft Earth is a trademark and product of Mojang / Microsoft. This project is unofficial and not affiliated with
them. It contains none of their assets or code.
