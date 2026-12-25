// The crystal screen has room for four crystals, the legendary one is number five and was never drawn. The game itself knows all of them (02a4f4c4: 6 = five tiers + the tutorial one).
// Only the screen's file says "4 next to each other", so we make it five smaller ones there. Same length everywhere, see earth_edit_pack.
#include "earth.h"

static char *find(char *p, char *end, const char *s) {
    for (; p < end; p++) { size_t i = 0; while (s[i] && p + i < end && p[i] == s[i]) i++; if (!s[i]) return p; }
    return 0;
}
static const char *const CHANGE[][2] = {
    { "\"grid_dimensions\": [ 4, 1 ]", "\"grid_dimensions\": [ 5, 1 ]" },
    { "\"size\": [ 352, 88 ]", "\"size\": [ 350, 70 ]" },
    { "\"$genoa_item_size\": [ \"88px\"", "\"$genoa_item_size\": [ \"70px\"" },
    { "\"$item_renderer_size\": [ 105, 105 ]", "\"$item_renderer_size\": [ 84, 84 ]  " },
    { "\"size\": [ 78, 78 ]", "\"size\": [ 62, 62 ]" },
};
enum { N = sizeof CHANGE / sizeof *CHANGE };
static int five(char *data, size_t n) {                                   // all of them or nothing
    char *at[N], *end = data + n;
    if (find(data, end, CHANGE[0][1])) return 2;
    for (int i = 0; i < N; i++) if (!(at[i] = find(data, end, CHANGE[i][0]))) return 0;
    for (int i = 0; i < N; i++) for (size_t k = 0; CHANGE[i][1][k]; k++) at[i][k] = CHANGE[i][1][k];
    return 1;
}
static void start(void) {
    int r = earth_edit_pack("ui/genoa_adventure_crystals.json", five);
    earth_log("crystals: %s", r == 1 ? "made room for the legendary one" : r == 2 ? "five places" : "screen file not found, still four places");
}
EARTH_FEATURE(crystal_bar, 1, start);
