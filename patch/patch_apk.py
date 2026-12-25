#!/usr/bin/env python3
"""
Build a recon APK: same game, but libgenoa.so talks to YOUR mock server.

  python patch_apk.py 192.168.1.50      (your PC's LAN IP)

What it does: finds three hard-coded backend URLs inside libgenoa.so,
overwrites them in place with http://<ip>:<port> (shorter, NUL padded, so
nothing else in the file moves), drops the old signature, then signs +
zipaligns with uber-apk-signer. Output goes to out/.
"""
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORIGINAL = ROOT.parent / "Minecraft+Earth_0.33.0_APKPure.apk"
# base/ holds the original with the Java-side license check forced to "licensed"
LICENSED = ROOT / "base" / "MinecraftEarth_licensed_base.apk"
SRC = LICENSED if LICENSED.exists() else ORIGINAL
OUT = ROOT / "out"
SIGNER = ROOT / "tools" / "uber-apk-signer-1.3.0.jar"
LIB = "lib/arm64-v8a/libgenoa.so"

# (original string in the binary, port on the mock server, keep trailing slash)
TARGETS = [
    (b"https://locator.mceserv.net", 8081, False),
    (b"https://genoasvcdev.azureedge.net/", 8082, True),
    (b"https://meeservices-staging.azurewebsites.net/", 8083, True),
]


# Binary code patches in libgenoa.so: (file offset == vaddr for this lib, expected original 32-bit words, replacement words, note)
CODE_PATCHES = [
    (0x1D2E0E4,
     [0xB940A808, 0x320003E9, 0x1AC12129, 0x6A09011F, 0x1A9F07E0, 0xD65F03C0],
     [0xB4000080,   # cbz  x0, +0x10        if the object is NULL, return false instead of crashing
      0xB940A808,   # ldr  w8, [x0,#0xa8]
      0x1AC12508,   # lsr  w8, w8, w1
      0x12000100,   # and  w0, w8, #1       same result as the old (flags >> bit) & 1
      0xD65F03C0,   # ret
      0xD65F03C0],  # ret
     "hasFlag(obj, bit): make it NULL-safe (startup crash while building the sunset screen)"),
    (0x1D2B798,
     [0xF81E0FF4,0xA9017BF3,0xA9007D1F,0xAA0003F4,0xF9404400,0xAA0803F3,0xB4000120,0x97C771A7,0xF9000660,
      0xB4000060,0xF9404288,0xF9000268,0xA9417BF3,0xF84207F4,0xD65F03C0,0xF900067F,0xA9417BF3,0xF84207F4],
     [0xB4000200,   # cbz x0, null_case      NEW: 'this' is NULL -> return an empty shared_ptr
      0xF81E0FF4,0xA9017BF3,0xA9007D1F,0xAA0003F4,0xF9404400,0xAA0803F3,
      0xB40000C0,   # cbz x0, end            (was +0x24, retargeted to the shifted epilogue)
      0x97C771A6,   # bl  0xf07e50           (same call, one slot lower)
      0xF9000660,
      0xB4000060,   # cbz x0, end
      0xF9404288,0xF9000268,0xA9417BF3,0xF84207F4,0xD65F03C0,
      0xA9007D1F,   # null_case: stp xzr,xzr,[x8]
      0xD65F03C0],  # ret
     "getter at 0x1d2b798 (this->+0x88 weak/shared ptr): make it NULL-safe (2nd startup crash, fault addr 0x88)"),
    (0xF670C0, [0]*7,
     [0xB40000A0,0xF9400008,0xF940A101,0xF84107FE,0xD61F0020,0xF84107FE,0xD65F03C0],
     "code cave: null-checked version of the tail of 0x1282888 (virtual call via vtable+0x140; returns false if the service is NULL)"),
    (0x1282890, [0xF9400008], [0x17F3920C],
     "0x1282888: jump into the code cave above (crash #3, null service at fault addr 0x0)"),
    (0x1E9FC84, [0x394002B7], [0x52800037],
     "onAttemptSignInResult @0x1e9fc38: 'ldrb w23,[x21]' -> 'mov w23,#1' = pretend the silent Xbox sign-in succeeded (skips the sign-in UI) [EXPERIMENT]"),
    (0xF670E0, [0,0,0,0], [0xB4000060,0xB9405800,0xD65F03C0,0xD65F03C0],
     "code cave #2: null-safe getter 'return this->+0x58 (int)'; returns 0 if this is NULL"),
    (0x1D2A4DC, [0xB9405800], [0X17C8F301],
     "crash #4 (BackgroundTask worker, fault addr 0x58): trivial getter at 0x1d2a4dc -> jump to null-safe copy in cave #2"),
    # ---- build #7: full game logging into logcat (tag "Minecraft") ----
    (0x4A17B80, [0x9000DB48,0xF9446908,0x39400100,0xD65F03C0],
     [0x52800020,0xD65F03C0,0xD503201F,0xD503201F],
     "BedrockLog::isLoggingEnabled: always return true (mov w0,#1; ret)"),
    (0x4A17BC0, [0x54000280], [0xD503201F],
     "BedrockLog::log: NOP the priority-filter branch so every priority is logged"),
    (0x4A17BD4, [0x540001E0], [0xD503201F],
     "BedrockLog::log: NOP the area-filter branch so every log area is logged"),
    # ---- build #12 (EXPERIMENT): fake a successful Xbox Live sign-in result ----
    # Result callback @ghidra 0x1bc0338 logs 'signInToXboxLiveAndPlayFab(%s) - %s' and then forwards the result object (x21):
    # +0x10 byte = succeeded flag, +0x20 int = sign-in status (0 = success), +0x28 byte = silent flag.
    # We force succeeded=1, status=0 before anything reads it, so the sign-in state machine goes on to the Genoa sign-in.
    (0xF67160, [0,0,0,0,0],
     [0xAA0003F5,   # mov  x21, x0            (the instruction we replaced at 0x1ac0350)
      0x52800028,   # mov  w8, #1
      0x390042A8,   # strb w8, [x21,#0x10]    succeeded = true
      0xB90022BF,   # str  wzr,[x21,#0x20]    status = 0 (success)
      0x142D6479],  # b    0x1ac0354          back into the callback
     "code cave #4: force the Xbox sign-in result to 'succeeded' (flag +0x10 = 1, status +0x20 = 0)"),
    (0x1AC0350, [0xAA0003F5], [0x17D29B84],
     "Xbox sign-in result callback @0x1bc0338: 'mov x21,x0' -> jump to cave #4 (fake successful Xbox Live sign-in) [EXPERIMENT]"),
    # ---- build #13 (EXPERIMENT): suppress the "Time to Sunset" end-of-service popup ----
    # ECS system handler @ghidra 0x2eb0bc8 (called from 0x2eafb1c): when an entity with the sunset marker exists and nothing is added/removed
    # it builds + pushes 'sunset_shutdown_screen' via wrapper 0x262f500 (call at 0x2eb0c64). The handler keeps no state we need -> return at once.
    (0x2DB0BC8, [0xD103C3FF], [0xD65F03C0],
     "sunset_shutdown_screen pusher @0x2eb0bc8: 'sub sp,sp,#0xf0' -> 'ret' (never show the end-of-service popup) [EXPERIMENT]"),
    # ---- build #9: UI tree walker guard (crash #5, intermittent null root control) ----
    (0xF67140, [0,0,0,0],
     [0xB4000060, 0xD10283FF, 0x1437b81b, 0xD65F03C0],
     "code cave #3: null-safe entry for the VisualTree walker: if node==NULL return, else run the original prologue and continue at 0x1d551b4"),
    (0x1D551B0, [0xD10283FF], [0x17c847e4],
     "VisualTree walker @0x1d551b0 (called by LayoutManager::update on the 'Background screen loading' thread): jump to cave #3 (crash #5: fault addr 0x64, tree root NULL)"),
    # ---- 25 Dec: the journal stayed on 'Updating journal, please wait...' ----
    # 0x26f7c18 says 'still loading' while (challenge data not refreshed) or (journal pages not built) or (another counter). The pages are built, the challenge part never gets ready here.
    # Now only the pages count: ldr x0,[x0,#0xc0] ; ldrb w0,[x0,#8] ; ret  (notes MENUS_NOTES.txt section 19)
    (0x25F7C18, [0xA9BF7BF3, 0x394A2408, 0x350000A8], [0xF9406000, 0x39402000, 0xD65F03C0],
     "journal loading test @0x26f7c18: waits only for the journal itself"),
]


# OPTIONAL experiments, only applied with --clamp-mode (python patch_apk.py <ip> --debug --clamp-mode)
# gameplay-mode factory @0x2c0bc58: 'ldr w9,[x2,#0xc8]; cmp w9,#3; b.hi <return NULL>'. When the mode record holds a value outside 0..3
# (our server never sets it) the factory returns NULL and InGamePlayScreen dies on its first frame (fault addr 0xfc).
# Experiment: turn the 'b.hi' into 'csel w9,wzr,w9,hi' so an out-of-range mode simply becomes mode 0.
OPTIONAL_PATCHES = [
    (0x2C0BC70, [0x54000428], [0x1A8983E9],
     "gameplay-mode factory @0x2c0bc58: out-of-range mode (>3) is clamped to 0 instead of returning NULL [EXPERIMENT --clamp-mode]"),
]
CLAMP_MODE = "--clamp-mode" in sys.argv

# EXPERIMENT --crack-tick: InGamePlayScreen::vfn97 @ghidra 0x217e33c runs the block-crack tick (0x1770824) only when bit0 of the local player's flags (+0x104)
# is set; otherwise it calls a 'ret' stub (0x1770820) at 0x217e4a4. Point that call at the real tick so cracks advance (b += dt*20*rate) regardless.
CRACK_PATCHES = [
    (0x207E4A4, [0x97D7C8DF], [0x97D7C8E0],
     "InGamePlayScreen::vfn97 @0x217e33c: else-branch 'bl 0x1770820' (ret stub) -> 'bl 0x1770824' (real crack tick) [EXPERIMENT --crack-tick]"),
]
CRACK_TICK = "--crack-tick" in sys.argv

# EXPERIMENT --crack-visible: FUN_0176f820 @ghidra 0x176f820 (called per crack entry by the crack mesh builder 0x1771cac) decides whether a cracking block is 'visible /
# destroyable by the local player'; when it returns 0 the entry is skipped. Force it to return 1 ('mov w0,#1 ; ret').
CRACK_VIS_PATCHES = [
    (0x166F820, [0xD10103FF, 0xF9000BF6], [0x52800020, 0xD65F03C0],
     "crack visibility test FUN_0176f820 @0x176f820: 'sub sp,sp,#0x40...' -> 'mov w0,#1 ; ret' (always draw cracks) [EXPERIMENT --crack-visible]"),
]
CRACK_VIS = "--crack-visible" in sys.argv

# EXPERIMENT --crack-events: the LevelEvent wrapper @ghidra 0x1b3560c forwards every event to the renderer handler FUN_01775254 EXCEPT 3600/3601/3602
# ('sub w8,w8,#0xe10 ; cmp w8,#3 ; b.lo <return>' at 0x1b35708): crack START/STOP/UPDATE are silently dropped there. NOP the 'b.lo' so they reach the handler.
CRACK_EVT_PATCHES = [
    (0x1A3570C, [0x540013C3], [0xD503201F],
     "LevelEvent wrapper @0x1b3560c: 'b.lo <return>' for ids 3600..3602 -> nop, so crack events reach FUN_01775254 [EXPERIMENT --crack-events]"),
]
CRACK_EVT = "--crack-events" in sys.argv

# EXPERIMENT --hand-force: InGamePlayScreen::vfn97 @0x217e33c only calls _renderFirstPerson3DObjects (vslot 0x338 = 0x2180218) and the pass after it (0x340) when the
# screen's gate (vslot 0x320) returns true. Two gate implementations exist: 0x217f9a8 (vtables 1,2,5) and 0x2182a98 (vtables 3,4). Force both to 'mov w0,#1 ; ret'.
# Outcome: first-person hand/tool visible, or a crash inside 0x2180218/0x2180760 (= the pass really runs; the crash dump then names what is missing), or nothing
# (then vfn97 is never reached or exits early at its own checks before 0x217e4b8).
HAND_PATCHES = [
    (0x207F9A8, [0xF81E0FF4, 0xA9017BF3], [0x52800020, 0xD65F03C0],
     "first-person gate A @0x217f9a8: 'str x20,[sp,#-0x20]!...' -> 'mov w0,#1 ; ret' [EXPERIMENT --hand-force]"),
    (0x2082A98, [0xF81E0FF4, 0xA9017BF3], [0x52800020, 0xD65F03C0],
     "first-person gate B @0x2182a98: 'str x20,[sp,#-0x20]!...' -> 'mov w0,#1 ; ret' [EXPERIMENT --hand-force]"),
]
HAND_FORCE = "--hand-force" in sys.argv

# EXPERIMENT --ar-keep: leaving a plate crashes inside ArSession_destroy (libarcore_c.so, dump of 22 Dec 17:09, called from NativeARSession::_destroy @0x1145e54).
# NativeARSession::stop (ArSession_pause) always runs right before it, so the camera is already released. NOP the destroy call: the old AR session is leaked instead.
AR_PATCHES = [
    (0x1045F7C, [0x97FB3831], [0xD503201F],
     "NativeARSession::_destroy @0x1145f7c: 'bl ArSession_destroy' -> nop (crash when leaving a plate) [EXPERIMENT --ar-keep]"),
    # Dump of 22 Dec 17:42: AndroidAR::stop @0x1115860 pauses + destroys the session and at once builds a new NativeARSession, whose ArSession_create aborts in
    # ARCore ("Pure virtual function called!"). So: create ONE session, remember it in 8 unused zero bytes behind .bss (0x67f4f00) and hand it out again every time.
    (0xF67200, [0]*16,
     [0xB002C469,0xF947812A,0xB400008A,0xF900004A,
      0x52800000,0xD65F03C0,0xA9BE7BFD,0xF9000BE2,
      0x97FEB3C4,0x350000A0,0xF9400BE2,0xF940004A,
      0xB002C469,0xF907812A,0xA8C27BFD,0xD65F03C0],
     "code cave #5: ArSession_create wrapper: returns the remembered session if there is one, otherwise creates it and remembers it [EXPERIMENT --ar-keep]"),
    (0x10486EC, [0x97FB2E91], [0x97FC7AC5],
     "NativeARSession::_tryInitialize @0x11486ec: 'bl ArSession_create' -> cave #5 [EXPERIMENT --ar-keep]"),
]
AR_KEEP = "--ar-keep" in sys.argv

# EXPERIMENT --back-to-map: after a plate, HudScreenFactory::vfn10 @0x2627178 opens the map only if xbox_live_user::is_signed_in (0x193718c). Our Xbox login is faked, so it always
# opens the sign-in screen, which waits forever in DetermineSignInDirection. Cave #7 (entry of the map-screen maker 0x262727c) remembers in 4 unused zero bytes behind .bss
# (0x67f4f08) that the map was shown once; cave #6 then picks the map again. The first start still goes through the normal sign-in screen.
MAP_PATCHES = [
    (0xF67240, [0]*6, [0x37000095,0xB002C469,0xB94F0929,0x34000049,0x1456FFE5,0x1456FFEF], "code cave #6: signed in OR map already shown -> map screen, else sign-in screen [EXPERIMENT --back-to-map]"),
    (0xF67260, [0]*5, [0xB002C469,0x5280002A,0xB90F092A,0xD10203FF,0x14570004], "code cave #7: remember that the map screen was made, then carry on in 0x262727c [EXPERIMENT --back-to-map]"),
    (0x25271E0, [0x36000195], [0x17A90018], "HudScreenFactory::vfn10 @0x26271e0 -> cave #6 [EXPERIMENT --back-to-map]"),
    (0x252720C, [0x3707FED5], [0x17A9000D], "HudScreenFactory::vfn10 @0x262720c -> cave #6 [EXPERIMENT --back-to-map]"),
    (0x252727C, [0xD10203FF], [0x17A8FFF9], "map screen maker @0x262727c -> cave #7 [EXPERIMENT --back-to-map]"),
]
BACK_TO_MAP = "--back-to-map" in sys.argv

# EXPERIMENT --all-blocks: InventoryCatalog::findItemById @0x32a63e0 knows only the 245 blocks listed in 0x315ca60. For any other block (chest, furnace, ender chest, hopper, anvil...)
# it returns null, the app then thinks the held block has no use and never sends the tap. Now an unlisted block is looked up in the catalog by its own name (0x32b58f0), aux 0,
# the same call the listed blocks end in (0x31896ec). The code sits on top of the 'throw bad_function_call' path of the same function.
BLOCK_PATCHES = [
    (0x3088efc, [0x321D03E0,0x977990C0,0xB001A7A8,0xF9408D08,0xB001A7C1,0xD001A782,0x91004108], [0xF9400A68,0xF9400108,0x91008101,0xAA1403E0,0x2A1F03E2,0x9404B278,0x17FFFFF7],
     "findItemById @0x3188efc: throw path -> look the block up by name [EXPERIMENT --all-blocks]"),
    (0x3088ed0, [0xB4000100], [0xB4000160], "findItemById @0x3188ed0: unlisted block -> look it up by name instead of null [EXPERIMENT --all-blocks]"),
    # Chest in the hand: block shape 0x16 (chests) is sent to the old entity renderer (ActorBlockRenderer), which shows nothing in the AR view. Draw it as a plain cube like a furnace;
    # the resource pack has chest_inventory_* textures for exactly that.
    (0x164a2ac, [0x54000780], [0xD503201F], "held item mesh @0x174a2ac: do not skip shape 0x16 (chest) [EXPERIMENT --all-blocks]"),
    (0x16473c4, [0x71005B7F], [0x713FFF7F], "ItemInHandRenderer::vfn4 @0x17473c4: chest takes the normal block path [EXPERIMENT --all-blocks]"),
    (0x50ece94, [0xFC4F1C14], [0xFC4F1B8C], "BlockTessellator @0x16de8d8 jump table: shape 0x16 (chest) -> plain cube [EXPERIMENT --all-blocks]"),
    # Furnace crash (23 Dec): right after a furnace block entity is created the game calls its vfn14 @0x39c93ec, which locks the mutex inside the furnace's sound object (+0x350).
    # That object is only made on the first tick (0x39c7a1c), the constructor leaves it null (0x39c6410) -> lock(null + 8). vfn17 @0x39c95d0 (switches the sound off) has the same hole.
    # Both only do sound -> return at once.
    (0x38c93ec, [0xD101C3FF], [0xD65F03C0], "furnace block entity vfn14 @0x39c93ec -> ret (crash on placing a furnace) [EXPERIMENT --all-blocks]"),
    (0x38c95d0, [0xF81E0FF4], [0xD65F03C0], "furnace block entity vfn17 @0x39c95d0 -> ret (same null sound object) [EXPERIMENT --all-blocks]"),
]
ALL_BLOCKS = "--all-blocks" in sys.argv

# EXPERIMENT --arrow-trail: Arrow::normalTick @0x37dc3d8 spawns 4 basic_crit_particle every tick with no condition. Cave #8 skips them when the arrow did not move this tick
# (previous position +0xf0 equals position +0xf90).
ARROW_PATCHES = [
    (0xf67280, [0]*11, [0xF9000BE8,0xF9407A69,0xF947CA6A,0xB940FA6B,0xB94F9A6C,0xEB0A013F,0x54000061,0x6B0C017F,0x54000040,0x149DD479,0x149DD4CA], "code cave #8: arrow did not move -> no trail particles [EXPERIMENT --arrow-trail]"),
    (0x36dc484, [0xF9000BE8], [0x17622B7F], "Arrow::normalTick @0x37dc484 -> cave #8 [EXPERIMENT --arrow-trail]"),
]
ARROW_TRAIL = "--arrow-trail" in sys.argv

# --big-tappables: UpdateSpawningActiveLocations @0x284a958 gives everything that stands on the map (tappables, crystal places) the size 2.007 in all three directions. Make it 3.19.
TAPPABLE_PATCHES = [
    (0x274a9b0, [0x72A8000D], [0x72A8098D], "map models @0x284a9b0: size x and y 2.0 -> 3.2 [--big-tappables]"),
    (0x274aca0, [0x72A80008], [0x72A80988], "map models @0x284aca0: size z 2.0 -> 3.2 [--big-tappables]"),
]
BIG_TAPPABLES = "--big-tappables" in sys.argv

# Goes with --own-code (native\\map_look.c has buildings of three heights): the map tile mesh 0x27f6d30 also makes a second mesh, only from ground that is exactly as high as the highest one.
# Now everything higher than (highest * highest) counts: 0.0039 lies between the ground (0.0031) and the houses (0.023).
_T = lambda a, ne, lt: (a - 0x100000, [0x1E202108, ne[0], 0xBD40028E, 0x1E2821C0, ne[1]], [0xBD40028E, 0x1E28091F, 0x1E3F21C0, 0xD503201F, lt], f"map tile mesh @{a:#x}: all buildings in the second mesh, not only the highest [--own-code]")
HOUSE_PATCHES = [
    _T(0x27f76f8, (0x54001D6D, 0x54001D01), 0x54001D0B),
    _T(0x27f7880, (0x5400112D, 0x540010C1), 0x540010CB),
    _T(0x27f79f4, (0x5400058D, 0x54000521), 0x5400052B),
]

# DEBUG PROBE --brk=<ghidra addr>[,<addr>...]: overwrite the instruction at that ghidra address with 'brk #0' (hard crash). The app dying proves the instruction is reached.
BRK_ADDRS = [int(a, 16) for arg in sys.argv if arg.startswith("--brk=") for a in arg[6:].split(",") if a]


# With the server inside the app (--with-server) a plate has to open in airplane mode too. Before joining, 0x1dd3440 asks "is there a network?" (0x120f1b8 -> AppPlatform_android::isNetworkEnabled
# @0x1104c94 -> Java) and shows "Couldn't connect to server, please try again later." without even trying. The answer is always yes now.
OFFLINE_PATCHES = [
    (0x1004c94, [0xD10143FF, 0xF90013F6], [0x52800020, 0xD65F03C0], "isNetworkEnabled @0x1104c94: always yes, our server is on the phone itself [--with-server]"),
]

def apply_code_patches(data):
    data = bytearray(data)
    for off, old, new, note in CODE_PATCHES + (OPTIONAL_PATCHES if CLAMP_MODE else []) + (CRACK_PATCHES if CRACK_TICK else []) + (CRACK_VIS_PATCHES if CRACK_VIS else []) + (CRACK_EVT_PATCHES if CRACK_EVT else []) + (HAND_PATCHES if HAND_FORCE else []) + (AR_PATCHES if AR_KEEP else []) + (MAP_PATCHES if BACK_TO_MAP else []) + (BLOCK_PATCHES if ALL_BLOCKS else []) + (ARROW_PATCHES if ARROW_TRAIL else []) + (TAPPABLE_PATCHES if BIG_TAPPABLES else []) + (HOUSE_PATCHES if "--own-code" in sys.argv else []) + (OFFLINE_PATCHES if "--with-server" in sys.argv else []):
        cur = struct.unpack_from("<%dI" % len(old), data, off)
        if list(cur) != old:
            sys.exit(f"code patch at {off:#x} does not match the expected original bytes ({note})")
        struct.pack_into("<%dI" % len(new), data, off, *new)
        print(f"  code patch @ {off:#x}: {note}")
    for ga in BRK_ADDRS:
        off = ga - 0x100000
        old = struct.unpack_from("<I", data, off)[0]
        struct.pack_into("<I", data, off, 0xD4200000)
        print(f"  PROBE brk #0 @ ghidra {ga:#x} (file {off:#x}), original instruction {old:#010x}")
    return bytes(data)


# ---- build #8: PlayFab redirect (PlayFab SDK GetUrl @0x1cbfcb8 builds  "https://" + titleId + ".playfabapi.com" + path) ----
# The literal "https://" (len 8) is replaced by  "http://<ip>:8084/pf/"  held in a zeroed gap of .text, so the game calls
#   http://<ip>:8084/pf/11509.playfabapi.com/Client/LoginWithCustomID   -> served by mock_server.py (label "playfab")
PF_STR_OFF = 0xF67100
PF_SITE = 0x1CBFCE8   # adrp x1,<"https://"> ; add x1,x1,#lo ; mov w2,#8


def _adrp(rd, pc, target):
    imm = ((target & ~0xFFF) - (pc & ~0xFFF)) >> 12
    imm &= (1 << 21) - 1
    return 0x90000000 | ((imm & 3) << 29) | ((imm >> 2) << 5) | rd


def apply_playfab_redirect(data, ip):
    data = bytearray(data)
    old = list(struct.unpack_from("<3I", data, PF_SITE))
    # sanity: our encoder must reproduce the original adrp ("https://" literal page 0x5181000), add #0x4d1, orr w2,wzr,#8
    if _adrp(1, PF_SITE, 0x5181000) != old[0] or old[1] != 0x91000000 | (0x4D1 << 10) | (1 << 5) | 1 or old[2] != 0x321D03E2:   # old[2] = orr w2,wzr,#8
        sys.exit("PlayFab redirect: bytes at %#x are not the expected adrp/add/mov (%s)" % (PF_SITE, [hex(x) for x in old]))
    text = f"http://{ip}:8084/pf/".encode() + b"\x00"
    if any(data[PF_STR_OFF:PF_STR_OFF + len(text) + 4]):
        sys.exit("PlayFab redirect: gap at %#x is not empty" % PF_STR_OFF)
    data[PF_STR_OFF:PF_STR_OFF + len(text)] = text
    new = [_adrp(1, PF_SITE, PF_STR_OFF),
           0x91000000 | ((PF_STR_OFF & 0xFFF) << 10) | (1 << 5) | 1,
           0x52800002 | ((len(text) - 1) << 5)]
    struct.pack_into("<3I", data, PF_SITE, *new)
    print(f"  playfab redirect @ {PF_SITE:#x}: 'https://' -> {text[:-1].decode()}  (string at {PF_STR_OFF:#x})")
    return bytes(data)


# ---- 24 Dec: the store asks two catalog servers (--store points both at mock_server.py, port 8084) ----
# PlayFab catalog: buildTitleUrl @ ghidra 022cec8c glues "https://" + title + ".playfabapi.com/" -> takes our "http://<ip>:8084/pf/" from the gap above instead.
# Xbox catalog: "https://xforge.xboxlive.com/" (28 characters, the code copies exactly 28) -> "http://<ip>:8084/x/", filled up to 28.
STORE = "--store" in sys.argv
STORE_SITE, STORE_XF = 0x21CECA0, 0x511A756


def apply_store_redirect(data, ip):
    if not STORE:
        return data
    data = bytearray(data); old = struct.unpack_from("<2I", data, STORE_SITE)
    if old != (_adrp(0, STORE_SITE, 0x5181000), 0x91000000 | (0x4D1 << 10)) or not data[PF_STR_OFF:].startswith(f"http://{ip}:8084/pf/".encode()[:7]):
        sys.exit("store redirect: bytes at %#x are not the expected adrp/add (%s)" % (STORE_SITE, [hex(x) for x in old]))
    struct.pack_into("<2I", data, STORE_SITE, _adrp(0, STORE_SITE, PF_STR_OFF), 0x91000000 | ((PF_STR_OFF & 0xFFF) << 10))
    xf, new = b"https://xforge.xboxlive.com/\0", f"http://{ip}:8084/".encode(); pad = 28 - len(new)
    if data[STORE_XF:STORE_XF + 29] != xf or data.count(xf) != 1 or pad < 0:
        sys.exit("store redirect: the Xbox catalog address is not where it should be, or the IP is too long")
    data[STORE_XF:STORE_XF + 28] = new + (b"x" * (pad - 1) + b"/" if pad else b"")
    print("  store: both catalog servers -> port 8084 [EXPERIMENT --store]")
    return bytes(data)


# ---- build #10: register the sunset screens in genoa_base/ui/_ui_defs.json ----
# The APK ships ui/sunset_overlay_screen.json and ui/sunset_shutdown_screen.json (and lists them in contents.json) but
# _ui_defs.json does not load them, so createUIScene() finds no definition -> NULL root control -> crashes (#5, #6).
UI_DEFS = "assets/resource_packs/genoa_base/ui/_ui_defs.json"


# Missing slot icons (anvil, glass bottle, shield...): make_icons.py draws them into patch/icons, here they become files of the app's own base pack.
# The game looks a texture up in every pack it has loaded, and the downloaded pack simply does not contain these.
BASE_PACK = "assets/resource_packs/genoa_base/"
ICONS = sorted((Path(__file__).resolve().parent / "icons").glob("*.png"))
UI_ICONS = sorted((Path(__file__).resolve().parent / "icons_ui").glob("*.png"))                 # our own menu pictures -> textures/ui (make_pencil.py)


def patch_contents(data):
    """the base pack lists its files in contents.json"""
    c = json.loads(data.decode("utf-8-sig")); have = {e["path"] for e in c["content"]}
    c["content"] += [{"path": f"textures/ui/items/{p.name}"} for p in ICONS if f"textures/ui/items/{p.name}" not in have]
    c["content"] += [{"path": f"textures/ui/{p.name}"} for p in UI_ICONS if f"textures/ui/{p.name}" not in have]
    return json.dumps(c, indent=4).encode("utf-8")


# --no-timer: crystals have no time limit on our server, so the texts say so. The ring around the clock stays full, because the end date is far away.
NO_TIMER = "--no-timer" in sys.argv
TIMER_TEXT = {"adventure.crystals.duration": "No time limit", "adventure.tool_tip.time_remaining_description": "No rush! This Adventure stays until you die in it or start another one.",
              "adventure.crystals.modal.alreadyActive.body": "You already have an active Adventure. Do you want to leave it for good and start a new one?"}
def patch_lang(data):
    out, n = [], 0
    for ln in data.split(b"\n"):
        k = ln.split(b"=", 1)[0].decode("utf-8", "replace")
        if k in TIMER_TEXT: ln = (k + "=" + TIMER_TEXT[k]).encode() + (b"\r" if ln.endswith(b"\r") else b""); n += 1
        out.append(ln)
    if n != len(TIMER_TEXT): sys.exit(f"--no-timer: {n} of {len(TIMER_TEXT)} texts found")
    return b"\n".join(out)


ITEM_TEXTS = Path(__file__).resolve().parent / "item_texts.txt"
def add_item_texts(data):
    """our own item descriptions out of item_texts.txt, for the items the game has none for -> data, how many"""
    have = dict(l.split(b"=", 1) for l in data.replace(b"\r", b"").split(b"\n") if l.startswith(b"item.description.") and b"=" in l)
    name = lambda k: ("item.description." + k.strip().replace(":", ".")).encode(); new = {}
    for no, l in enumerate(ITEM_TEXTS.read_text(encoding="utf-8-sig").split("\n"), 1):
        l = l.strip()
        if not l or l.startswith("#"): continue
        p = [x.strip() for x in l.split("|", 2)]
        if len(p) != 3: sys.exit(f"item_texts.txt line {no}: needs  item | name | text")
        if p[2]: new[name(p[0])] = p[2]
    out = {}
    for k, t in new.items():
        v = t.encode()
        if t.startswith("@"): v = have.get(name(t[1:])) or new.get(name(t[1:]), "").encode()
        if v: out[k] = v
    lines = [l for l in data.split(b"\n") if l.split(b"=", 1)[0] not in out]; end = b"\r\n" if b"\r\n" in data else b"\n"
    return b"\n".join(lines).rstrip() + end + b"".join(k + b"=" + v + end for k, v in out.items()), len(out)


def patch_ui_defs(data):
    txt = data.decode("utf-8")
    anchor = '    "ui/store_common.json",'
    if anchor not in txt or "sunset_shutdown_screen" in txt:
        sys.exit("_ui_defs.json is not in the expected shape")
    txt = txt.replace(anchor, '    "ui/sunset_overlay_screen.json",\r\n    "ui/sunset_shutdown_screen.json",\r\n' + anchor, 1) if "\r\n" in txt else \
          txt.replace(anchor, '    "ui/sunset_overlay_screen.json",\n    "ui/sunset_shutdown_screen.json",\n' + anchor, 1)
    print("  ui defs: registered sunset_overlay_screen + sunset_shutdown_screen in", UI_DEFS)
    return txt.encode("utf-8")


# ---- build #11: allow cleartext HTTP (PlayFab goes through Java OkHttp, which Android's network policy blocks for http://) ----
# res/xml/network_security_config.xml is compiled binary XML (UTF-8 string pool, no resource map). We append the string
# "cleartextTrafficPermitted" and add the attribute (boolean true) to <base-config>.
NSC = "res/xml/network_security_config.xml"


def patch_nsc(data):
    d = bytearray(data)
    if struct.unpack_from("<H", d, 0)[0] != 0x0003 or struct.unpack_from("<H", d, 8)[0] != 0x0001:
        sys.exit("network_security_config.xml: unexpected binary XML layout")
    pool = 8
    ptype, hdr, psize, scount, stcount, flags, sstart, ystart = struct.unpack_from("<HHIIIIII", d, pool)
    if not (flags & 0x100) or stcount != 0:
        sys.exit("network_security_config.xml: expected a UTF-8 pool without styles")
    offs = list(struct.unpack_from(f"<{scount}I", d, pool + hdr))
    sdata = bytes(d[pool + sstart: pool + psize])

    def get(i):
        o = offs[i]
        n = sdata[o]; o += 1 if not (sdata[o] & 0x80) else 2      # char count (u8 form)
        bl = sdata[o]; o += 1
        return sdata[o:o + bl].decode()
    names = [get(i) for i in range(scount)]
    if "cleartextTrafficPermitted" in names:
        print("  nsc: cleartext attribute already present"); return bytes(d)
    base_idx = names.index("base-config")
    name = b"cleartextTrafficPermitted"
    entry = bytes([len(name), len(name)]) + name + b"\0"
    new_idx = scount
    offs.append(len(sdata))
    sdata2 = sdata + entry
    sdata2 += b"\0" * (-len(sdata2) % 4)
    new_sstart = hdr + 4 * (scount + 1)
    new_pool = struct.pack("<HHIIIIII", ptype, hdr, new_sstart + len(sdata2), scount + 1, 0, flags, new_sstart, 0)
    new_pool += struct.pack(f"<{scount + 1}I", *offs) + sdata2
    out = bytearray(d[:pool]) + new_pool
    pos = pool + psize
    done = False
    while pos < len(d):
        ctype, chdr, csize = struct.unpack_from("<HHI", d, pos)
        chunk = bytearray(d[pos:pos + csize])
        if ctype == 0x0102 and not done:
            ns, nm = struct.unpack_from("<ii", chunk, 16)
            acount = struct.unpack_from("<H", chunk, 28)[0]
            if nm == base_idx and acount == 0:
                attr = struct.pack("<iiiHBBI", -1, new_idx, -1, 8, 0, 0x12, 0xFFFFFFFF)
                chunk += attr
                struct.pack_into("<H", chunk, 28, 1)
                struct.pack_into("<I", chunk, 4, len(chunk))
                done = True
        out += chunk
        pos += csize
    if not done:
        sys.exit("network_security_config.xml: <base-config> not found")
    struct.pack_into("<I", out, 4, len(out))
    print("  nsc: cleartextTrafficPermitted=true added to <base-config>")
    return bytes(out)

# ---- build #14 (optional, `--debug`): make the app debuggable so `adb shell run-as com.mojang.minecraftearth ...` can look inside its private files ----
MANIFEST = "AndroidManifest.xml"


def patch_manifest_debuggable(data):
    d = bytearray(data)
    pos = 8
    resmap = None
    app_idx = None
    while pos < len(d):
        t, h, sz = struct.unpack_from("<HHI", d, pos)
        if t == 0x0180:
            resmap = struct.unpack_from("<%dI" % ((sz - 8) // 4), d, pos + 8)
        pos += sz
    if resmap is None or 0x0101000f not in resmap:
        sys.exit("manifest: no android:debuggable in the resource map")
    dbg_idx = resmap.index(0x0101000f)              # string-pool index of the attribute name 'debuggable'
    # find the string index of 'application'
    ptype, hdr, psize, scount, stcount, flags, sstart, ystart = struct.unpack_from("<HHIIIIII", d, 8)
    offs = struct.unpack_from(f"<{scount}I", d, 8 + hdr)
    utf8 = bool(flags & 0x100)
    def get(i):
        o = 8 + sstart + offs[i]
        if utf8:
            o += 1 if not (d[o] & 0x80) else 2
            bl = d[o]; o += 1
            if bl & 0x80:
                bl = ((bl & 0x7f) << 8) | d[o + 1]; o += 1
            return bytes(d[o:o + bl]).decode("utf8", "replace")
        n = struct.unpack_from("<H", d, o)[0]
        return bytes(d[o + 2:o + 2 + 2 * n]).decode("utf-16le")
    app_idx = next(i for i in range(scount) if get(i) == "application")
    pos = 8 + psize
    while pos < len(d):
        t, h, sz = struct.unpack_from("<HHI", d, pos)
        if t == 0x0102 and struct.unpack_from("<i", d, pos + 20)[0] == app_idx:
            acount = struct.unpack_from("<H", d, pos + 28)[0]
            base = pos + 36
            for k in range(acount):
                a = base + 20 * k
                if struct.unpack_from("<i", d, a + 4)[0] == dbg_idx:
                    struct.pack_into("<I", d, a + 16, 0xFFFFFFFF)
                    print("  manifest: android:debuggable set to true")
                    return bytes(d)
            sys.exit("manifest: <application> has no android:debuggable attribute to flip")
        pos += sz
    sys.exit("manifest: <application> not found")


# ---- 24 Dec: own C/C++ code in the app (native\\*.c -> native\\build.py -> patch\\own\\libearth.so) ----
# libgenoa's own name entry (SONAME, "libgenoa.so") becomes a "needs" entry for "libearth.so", so Android loads our file before the game's first line runs.
OWN_CODE = "--own-code" in sys.argv
OWN_LIB = Path(__file__).resolve().parent / "own" / "libearth.so"
OWN_ENTRY, OWN_NAME = 106217888, 0x6cf9c4


def apply_own_code(data):
    if not OWN_CODE:
        return data
    if not OWN_LIB.exists():
        sys.exit(f"{OWN_LIB} is missing (python native\\build.py makes it)")
    data = bytearray(data)
    if struct.unpack_from("<Q", data, OWN_ENTRY)[0] != 14 or data[OWN_NAME:OWN_NAME + 12] != b"libgenoa.so\0" or data.count(b"libgenoa.so\0") != 1:
        sys.exit("own code: libgenoa.so does not have the expected bytes")
    struct.pack_into("<Q", data, OWN_ENTRY, 1)
    data[OWN_NAME:OWN_NAME + 11] = b"libearth.so"
    print("  own code: the game now loads libearth.so first [EXPERIMENT --own-code]")
    return bytes(data)


# --store: the game's own tab bar asks "are there tabs?" once, before the page is there, and stays hidden. This bar is fixed: same order and names as TABS in server\\store.py.
STORE_UI = BASE_PACK + "ui/genoa_store.json"
STORE_TABS = [("Lands", "tree"), ("Wonky", "creeper_head"), ("Small", "buildplate"), ("Big", "all"), ("Huge", "construction")]
def patch_store_ui(data):
    t = data.decode("utf-8-sig"); old = '"tabs@genoa_store.tab_factory": {}'; mark = '"tab_name_panel": {'
    if t.count(old) != 1 or t.count(mark) != 1:
        sys.exit("store tabs: genoa_store.json is not the expected file")
    coll = {"binding_collection_name": "tab_collection"}
    icon = {"type": "image", "layer": 2, "size": [20, 20], "offset": [0, 4], "anchor_from": "top_middle", "anchor_to": "top_middle", "texture": "$mce_tab_icon"}
    text = {"type": "label", "layer": 2, "offset": [0, -4], "anchor_from": "bottom_middle", "anchor_to": "bottom_middle", "text": "$mce_tab_text", "font_type": "MinecraftSeven", "override_height": 14}
    chosen = {"type": "image", "layer": 1, "size": ["100%", "100%"], "texture": "textures/ui/9_slice/label_simple", "alpha": 0.6,
              "bindings": [{"binding_name": "#tab_active", "binding_name_override": "#visible", "binding_type": "collection", **coll, "binding_condition": "always"}]}
    # the same kind of button as the price buttons
    new = {"mce_tab_content": {"type": "panel", "size": ["100%", "100%"], "controls": [{"chosen": chosen}, {"icon": icon}, {"text": text}]},
           "mce_tab@genoa_common.button": {"size": [f"{100 // len(STORE_TABS)}%", "100%"], "$pressed_button_name": "button.tab_pressed", "$button_content": "genoa_store.mce_tab_content", "$background_style": "color",
                                           "$background_color": [0.36, 0.43, 0.6], "$glow_enabled": False, "$shadow_enabled": False, "sound_name": "inmenu.general.button",
                                           "bindings": [{"binding_type": "collection_details", **coll}]},
           "mce_tab_bar": {"type": "stack_panel", "orientation": "horizontal", "size": ["100% - 24px", 48], "use_new_layout": True, "collection_name": "tab_collection",
                           "controls": [{f"tab_{i}@genoa_store.mce_tab": {"collection_index": i, "$mce_tab_text": n, "$mce_tab_icon": "textures/ui/icons/pixel_icons/" + p}} for i, (n, p) in enumerate(STORE_TABS)]}}
    t = t.replace(old, '"tabs@genoa_store.mce_tab_bar": {}').replace(mark, json.dumps(new, indent=2)[1:-1].strip() + ",\n\n  " + mark)
    sunset = '"sunset_information_buttton@genoa_common.button": {'            # Mojang's goodbye button in the middle of the shop
    if t.count(sunset) != 1:
        sys.exit("store: the sunset button is not where it should be")
    t = t.replace(sunset, sunset + ' "ignored": true,')
    top = '"$jump_to_top_on_update": true'                                     # scroll back up when the tab changes, see native\\store_tabs.c
    if t.count(top) != 1:
        sys.exit("store: the scroll box is not where it should be")
    t = t.replace(top, top + ', "$scroll_view_control_bindings": [{"binding_name": "#gesture_control_enabled"}, {"binding_name": "#tabs_visible", "binding_name_override": "#jump_to_top_requested", "binding_condition": "always"}]')
    split = '"$currency_container_control": "genoa_store.split_currency_container"'      # one ruby total instead of paid + earned
    if t.count(split) != 1:
        sys.exit("store: the ruby box is not where it should be")
    t = t.replace(split, split.replace("split_", "combined_"))
    print("  store: fixed tab bar with", len(STORE_TABS), "tabs")
    return t.encode("utf-8")


def patch_lib(data, ip):
    for old, port, slash in TARGETS:
        new = f"http://{ip}:{port}{'/' if slash else ''}".encode()
        if len(new) > len(old):
            sys.exit(f"replacement {new.decode()} is longer than the original {old.decode()}")
        needle = old + b"\x00"
        if data.count(needle) != 1:
            sys.exit(f"expected exactly one {old.decode()} in {LIB}, found {data.count(needle)}")
        data = data.replace(needle, new + b"\x00" * (len(needle) - len(new)))
        print(f"  {old.decode()}  ->  {new.decode()}")
    return apply_own_code(apply_store_redirect(apply_playfab_redirect(apply_code_patches(data), ip), ip))


# --with-server: the whole server goes into the app and runs there (notes OWN_CODE_NOTES.txt section 10). Use it with the address 127.0.0.1 = "this phone".
# Needs --own-code (native\\phone_server.c starts it) and phone\\runtime (python phone\\get_python.py, once).
WITH_SERVER = "--with-server" in sys.argv
# --clean: for giving the app to somebody else. None of your saves, plates, names, places or saved map: a fresh start with a little survival kit.
CLEAN = "--clean" in sys.argv
PERSONAL = {"player_save.json", "player_state.json", "plates.json", "active_plate.json", "adventure.json", "challenges.json", "stats_web.json", "stats_plate.json", "tappables.json", "journal.json", "activity.jsonl", "invite.json"}
FRESH = {"player_save.json": {"hotbar": [None] * 7, "owned": {"log": 16, "bread": 5, "torch": 16, "wooden_pickaxe": 1, "wooden_axe": 1, "wooden_shovel": 1, "wooden_sword": 1}},
         "plates.json": [{"key": "start1", "size": 16, "type": "overworld", "seed": 4711, "style": "plains", "gen": 2}, {"key": "start2", "size": 24, "type": "overworld", "seed": 815, "style": "forest", "gen": 2}, {"key": "start3", "size": 24, "type": "overworld", "seed": 1909, "style": "mountains", "gen": 2}]}
def personal(rel):
    """rel = path inside server\\. Of the previews only the ones of store offers go along"""
    return rel.as_posix() in PERSONAL or rel.parts[0] in ("saves", "mapdata", "guests") or (rel.parts[0] == "previews" and not rel.name.startswith("offer_")) or rel.name.startswith("phone_log")
ROOT = Path(__file__).resolve().parent.parent
def server_files():
    """-> (name in the apk, file, may be compressed)"""
    rt = ROOT / "phone" / "runtime"
    if not OWN_CODE: sys.exit("--with-server needs --own-code")
    if not (rt / "libs" / "libearthpy.so").exists() or not (rt / "stdlib.zip").exists(): sys.exit("phone\\runtime is missing. Run once:  python phone\\get_python.py")
    subprocess.run([sys.executable, str(ROOT / "phone" / "warm.py")], check=True)
    for p in sorted((rt / "libs").glob("*.so")): yield "lib/arm64-v8a/" + p.name, p.read_bytes(), True
    with zipfile.ZipFile(rt / "stdlib.zip") as z:
        for n in z.namelist(): yield "assets/earth/py/" + n, z.read(n), False                        # Python reads these straight out of the apk, before it can unpack anything
    yield "assets/earth/py/earth_boot.py", (ROOT / "phone" / "earth_boot.py").read_bytes(), False
    skip = lambda rel: any(x in ("__pycache__", "static", "bak_catalog") for x in rel.parts) or ".bak" in rel.name or rel.name.endswith((".tmp", ".tgz", ".new"))
    for top, where in ((ROOT / "server", "MinecraftEarth_local/server/"), (ROOT / "mods", "MinecraftEarth_local/mods/")):
        for p in sorted(top.rglob("*")):
            rel = p.relative_to(top)
            if CLEAN and top.name == "server" and personal(rel): continue
            if CLEAN and top.name == "mods" and rel.parts[0] == "new_mobs": continue          # a pile of eggs, only for trying them out
            if p.is_file() and not skip(rel) and (rel.parts[0] != "logs" or p.name == "rid_map.json"): yield "assets/earth/files/" + where + rel.as_posix(), p.read_bytes(), True
    if CLEAN:
        for n, what in FRESH.items(): yield "assets/earth/files/MinecraftEarth_local/server/" + n, json.dumps(what, indent=1).encode(), True
        print("  clean: none of your own saves, plates and places are in this app")
    names = ROOT.parent / "Recompiled" / "data" / "packets.json"                                      # only nicer names in the log
    if names.exists(): yield "assets/earth/files/Recompiled/data/packets.json", names.read_bytes(), True
    p = ROOT / "server" / "static" / "genoasvc" / json.loads((ROOT / "server" / "responses" / "genoasvc" / "GET_api_v1.1_resourcepacks_2020.1217.02_default.json").read_text(encoding="utf-8"))["result"][0]["relativePath"]      # only the pack the server hands out, each is over 120 MB
    print("  resource pack:", p.name); yield "assets/earth/static/genoasvc/" + p.name, p, False


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: python patch_apk.py <backend-ip> [--debug]   (10.0.2.2 for the Android Studio emulator, your PC's LAN IP for a real phone)")
    ip = sys.argv[1]
    debug = "--debug" in sys.argv[2:]
    if not SRC.exists():
        sys.exit(f"source APK not found: {SRC}")
    OUT.mkdir(exist_ok=True)
    print("Source APK:", SRC.name)
    print("Patching", LIB)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        unsigned = tmp / "build.apk"
        with zipfile.ZipFile(SRC) as zin, zipfile.ZipFile(unsigned, "w") as zout:
            for info in zin.infolist():
                name = info.filename
                if name.startswith("META-INF/") and name.upper().endswith((".MF", ".SF", ".RSA", ".DSA", ".EC")):
                    continue  # old signature, re-signed below
                data = zin.read(name)
                if name == LIB:
                    data = patch_lib(data, ip)
                elif name == UI_DEFS:
                    data = patch_ui_defs(data)
                elif name == BASE_PACK + "contents.json" and (ICONS or UI_ICONS):
                    data = patch_contents(data)
                elif name in (BASE_PACK + "texts/en_US.lang", BASE_PACK + "texts/en_GB.lang"):
                    if NO_TIMER: data = patch_lang(data); print("  no-timer texts in", name.rsplit("/", 1)[1])
                    if ITEM_TEXTS.exists(): data, n = add_item_texts(data); print(f"  {n} item descriptions of ours in", name.rsplit("/", 1)[1])
                elif STORE and name == STORE_UI:
                    data = patch_store_ui(data)
                elif name == NSC:
                    data = patch_nsc(data)
                elif name == MANIFEST and debug:
                    data = patch_manifest_debuggable(data)
                zi = zipfile.ZipInfo(name, info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
                if name == LIB and OWN_CODE:
                    zo = zipfile.ZipInfo(LIB.rsplit("/", 1)[0] + "/libearth.so", info.date_time)
                    zo.compress_type, zo.external_attr = info.compress_type, info.external_attr
                    zout.writestr(zo, OWN_LIB.read_bytes())
            if WITH_SERVER:
                n = size = 0
                for name, what, small in server_files():
                    zi = zipfile.ZipInfo(name, (2020, 12, 18, 0, 55, 0)); zi.compress_type = zipfile.ZIP_DEFLATED if small else zipfile.ZIP_STORED; zi.external_attr = 0o644 << 16
                    if isinstance(what, Path):
                        zi.file_size = what.stat().st_size
                        with zout.open(zi, "w") as to, open(what, "rb") as fr: shutil.copyfileobj(fr, to, 1 << 20)
                        size += zi.file_size
                    else: zout.writestr(zi, what); size += len(what)
                    n += 1
                print(f"  server: {n} files, {size / 1e6:.0f} MB, now part of the app")
                if ip != "127.0.0.1": print("  !! the address is", ip, "- for the server inside the app it has to be 127.0.0.1")
            for p in UI_ICONS:
                zout.writestr(zipfile.ZipInfo(BASE_PACK + "textures/ui/" + p.name, (2020, 12, 18, 0, 55, 0)), p.read_bytes())
            for p in ICONS:
                zout.writestr(zipfile.ZipInfo(BASE_PACK + "textures/ui/items/" + p.name, (2020, 12, 18, 0, 55, 0)), p.read_bytes())
            print(f"  icons: {len(ICONS)} missing slot icons added" if ICONS else "  icons: patch/icons is empty (python patch/make_icons.py draws the missing slot icons)")
        print("Signing + aligning ...")
        subprocess.run(["java", "-jar", str(SIGNER), "-a", str(unsigned), "--out", str(tmp / "signed"), "--allowResign"], check=True)
        signed = sorted((tmp / "signed").glob("*.apk"))
        if not signed:
            sys.exit("signing failed: no signed APK was produced")
        final = OUT / f"MinecraftEarth_{'phone' if WITH_SERVER else ip}{'_owncode' if OWN_CODE else ''}{'_store' if STORE else ''}{'_server' if WITH_SERVER else ''}{'_clean' if CLEAN else ''}.apk"
        shutil.copyfile(signed[-1], final)
    print("\nDone. Install this one:", final)


if __name__ == "__main__":
    main()
