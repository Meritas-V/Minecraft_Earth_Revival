// Store tabs. The game fills a tab when its section scrolls into view (event factory_section_shown, 0300dea8). After a tab change the same section is still in view, so nothing comes and the tab stays empty.
// It also asks for the 3D pictures of the plates only once per visit (flag +0x58a), for the tab that is open at that moment. It never had a second tab with plates.
// So: another tab chosen -> load its sections the way 0300dea8 does, and clear the flag so that the game asks for its pictures too, once for each tab. Log: adb logcat -s Earth
// The scroll position stays when the tab changes, so after scrolling down the new tab is above the screen and looks empty. The scroll box can jump to the top (#jump_to_top_requested, 01e0e3c4),
// the store never asks for it. "#tabs_visible" (0300e770) is free since we have our own tab bar: patch_apk.py ties it to that request, and we answer yes for a few frames after a change.
#include "earth.h"
enum { TABS = 0x498, ROWS = 0x4b0, CHOSEN = 0x524, ASKED = 0x58a };       // places in the store screen's data: 02ffbcac, 03006784, 03007018
static long count(const char *s, int at, long size) { return (long)(*(const uintptr_t *)(s + at + 8) - *(const uintptr_t *)(s + at)) / size; }

static void load(char *s, int tab) {
    long tabs = count(s, ROWS, 0x18); if (tab < 0 || tab >= tabs) return;
    char **sections = *(char ***)(s + ROWS) + tab * 3; int asked = 0;                     // begin, end, room of a list of shared pointers (object, counter)
    for (char **p = (char **)sections[0]; p != (char **)sections[1]; p += 2) {
        char *offers = p[0] ? *(char **)(p[0] + 0x70) : 0;
        if (offers && !*(void **)(p[0] + 0x98)) { GAME(0x01aa9960, void, void *)(offers); asked++; }       // does nothing when they are there or on the way
    }
    earth_log("store: tab %d, asked for %d section(s)", tab, asked);
}

static int to_top;                                                       // frames left in which the list has to jump to the top
static unsigned our_to_top(void *self) { (void)self; if (to_top <= 0) return 0; if (--to_top == 0) earth_log("store: list back to the top"); return 1; }

static unsigned (*tick)(char *s);
static unsigned our_tick(char *s) {
    static char *screen; static int chosen; static long tabs; static uint32_t asked;       // asked = tabs whose pictures were requested during this visit
    int now = *(int *)(s + CHOSEN); long n = count(s, TABS, 0x60);
    unsigned redraw = 0;
    if (s != screen || now < 0) asked = 0;
    if (s != screen || now != chosen || n != tabs) {
        earth_log("store: %ld tabs, %ld filled, chosen %d", n, count(s, ROWS, 0x18), now);
        if (s == screen && now != chosen && now >= 0) { load(s, now); s[ASKED] = now < 32 && asked >> now & 1; redraw = 1; to_top = 10; }
        screen = s; chosen = now; tabs = n;
    }
    redraw |= tick(s); now = *(int *)(s + CHOSEN);
    if (s[ASKED] && now >= 0 && now < 32 && now == chosen) asked |= 1u << now;
    return redraw;
}
static uint64_t (*press)(void *self, void *event);
static uint64_t our_press(void *self, void *event) {
    char *s = *(char **)((char *)self + 8); int before = *(int *)(s + CHOSEN);
    uint64_t r = press(self, event);
    earth_log("store: tab button pressed, chosen %d -> %d", before, *(int *)(s + CHOSEN)); return r;
}
static unsigned (*active)(void *self, const int *index);
static unsigned our_active(void *self, const int *index) {
    static unsigned seen; int i = *index;
    if (i >= 0 && i < 31 && !(seen >> i & 1)) { seen |= 1u << i; earth_log("store: the screen draws tab button %d", i); }
    return active(self, index) & 1;
}
static void start(void) {
    earth_hook(0x03006e44, 0xd10103ff, our_tick, (void **)&tick);
    earth_hook(0x0300d300, 0xd102c3ff, our_press, (void **)&press);
    earth_hook(0x0300e7ec, 0xa9bf7bf3, our_active, (void **)&active);
    earth_hook(0x0300e770, 0xf9400408, our_to_top, 0);
}
EARTH_FEATURE(store_tabs, 1, start);
