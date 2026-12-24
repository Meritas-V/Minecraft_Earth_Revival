// Proof that our code runs in the game: grass blocks are purple. Off by default. On: adb shell setprop debug.earth.purple_grass 1, then restart the app.
#include "earth.h"
#define PURPLE 0xffb040ffu                                // alpha, red, green, blue; the game's own value is 0xff87cd49

static int seen;
static void first(const char *who) { if (!seen) { seen = 1; earth_log("purple grass: the game asked for the colour (%s)", who); } }
static uint32_t grass_color(void *block) { (void)block; first("getColor"); return PURPLE; }                                        // GrassBlock::getColor
static uint32_t grass_color_pos(void *block, void *region, void *pos) { (void)block; (void)region; (void)pos; first("getColor_pos"); return PURPLE; }   // GrassBlock::getColor_pos

static void start(void) {
    earth_hook(0x03a129bc, 0x5299a920, grass_color, 0);
    earth_hook(0x03a129c8, 0xaa0103e0, grass_color_pos, 0);
}
EARTH_FEATURE(purple_grass, 0, start);
