// Buildings on the map that look like buildings. The game takes colours and heights of the ground from map/biome_palette.json in the pack the phone downloaded:
// roofs are grass green there and houses only 3.5 m high. We put our own text in, filled up with spaces to the same length.
// server\\realmap.py uses the rows like this: buildings = house, base_background = big building, restricted_areas = church or tower (heights in pixels of 2.7 m).
#include "earth.h"
static const char look[] =
    "{\"biomes\":[{\"athletic_fields\":{\"base_color\":[0.325,0.6,0.1,1.0],\"wall_color\":[0.137,0.418,0.097,1.0],\"variance\":0.1},\"base_background\":{\"base_color\":["
    "0.28,0.28,0.3,1],\"wall_color\":[0.5,0.24,0.17,1],\"variance\":0.1},\"buildings\":{\"base_color\":[0.45,0.17,0.11,1],\"wall_color\":[0.6,0.5,0.38,1],\"variance\":"
    "0.1},\"footpaths\":{\"base_color\":[0.313,0.3,0.309,1.0],\"variance\":0.1},\"forests\":{\"base_color\":[0.2,0.4,0.1,1.0],\"wall_color\":[0.137,0.418,0.097,1.0],\"v"
    "ariance\":0.1},\"highway_major\":{\"base_color\":[0.133,0.125,0.125,1.0],\"variance\":0.0},\"highway_minor\":{\"base_color\":[0.133,0.125,0.125,1.0],\"variance\":0"
    ".0},\"highway_service\":{\"base_color\":[0.2,0.184,0.188,1.0],\"variance\":0.0},\"mountains\":{\"base_color\":[0.4,0.4,0.4,1.0],\"variance\":0.1},\"name\":\"plains\","
    "\"beaches\":{\"base_color\":[0.949,0.8,0.568,1.0],\"variance\":0.1},\"open_private_areas\":{\"base_color\":[0.3,0.5,0.1,1.0],\"wall_color\":[0.137,0.418,0.097,1.0"
    "],\"variance\":0.1},\"open_public_areas\":{\"base_color\":[0.2,0.5,0.1,1.0],\"wall_color\":[0.137,0.418,0.097,1.0],\"variance\":0.1},\"pedestrian_walkways\":{\"bas"
    "e_color\":[0.7,0.6,0.2,1.0],\"variance\":0.1},\"pier\":{\"base_color\":[0.6,0.4,0.25,1.0],\"variance\":0.1},\"restricted_areas\":{\"base_color\":[0.14,0.17,0.22,1]"
    ",\"wall_color\":[0.58,0.55,0.5,1],\"variance\":0.1},\"water\":{\"base_color\":[0.1,0.4,0.6,1.0],\"variance\":0.1}}],\"structures\":[{\"height\":8.0,\"name\":\"restrict"
    "ed_areas\"},{\"height\":0.2,\"name\":\"highway_major\"},{\"height\":0.2,\"name\":\"highway_minor\"},{\"height\":0.2,\"name\":\"highway_service\"},{\"height\":0.2,\"name\":\"p"
    "edestrian_walkways\"},{\"height\":0.4,\"name\":\"mountains\"},{\"height\":0.2,\"name\":\"beaches\"},{\"height\":0.2,\"name\":\"pier\"},{\"height\":0.2,\"name\":\"footpaths\"},"
    "{\"height\":0.0,\"name\":\"water\"},{\"height\":0.4,\"name\":\"athletic_fields\"},{\"height\":0.4,\"name\":\"open_private_areas\"},{\"height\":0.4,\"name\":\"open_public_are"
    "as\"},{\"height\":0.4,\"name\":\"forests\"},{\"height\":3.0,\"name\":\"buildings\"},{\"height\":5.0,\"name\":\"base_background\"}],\"version\":\"0.0.0\"}";
static int new_look(char *data, size_t n) {
    size_t k = sizeof look - 1, i; int known = 0; const char *mark = "\"pedestrian_walkways\"";
    for (char *p = data; p + 22 < data + n && !known; p++) { for (i = 0; mark[i] && p[i] == mark[i]; i++) {} known = !mark[i]; }
    if (!known || k > n) return 0;
    for (i = 0; i < k && data[i] == look[i]; i++) {}
    if (i == k) return 2;
    for (i = 0; i < n; i++) data[i] = i < k ? look[i] : ' ';
    return 1;
}
static void start(void) { int r = earth_edit_pack("map/biome_palette.json", new_look); earth_log("map look: %s", r == 1 ? "changed" : r == 2 ? "was there" : "no pack yet, next start"); }
EARTH_FEATURE(map_look, 1, start);
