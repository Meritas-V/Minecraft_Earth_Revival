// The turning plates in the store and in the plate list. The game builds the whole 3D model of every plate that comes on the screen while it draws one single picture (02e9282c),
// so changing the store tab froze the game. Now one plate per picture: the others wait their turn and pop in one after the other. A plate that waits is simply drawn without blocks.
#include "earth.h"
extern int clock_gettime(int, long *);
static long ms(void) { long t[2]; clock_gettime(1, t); return t[0] * 1000 + t[1] / 1000000; }
enum { READY = 0x20, MODEL = 0x40 };                                      // in the game's GenoaBuildplateRenderer
static void *(*build)(char *r, void *a, void *b, void *c);
static void *our_build(char *r, void *a, void *b, void *c) {
    static char *first; static long last;                                 // first plate that had to wait: when it comes again, a new picture has begun
    if (r[READY] || !*(void **)(r + MODEL)) return build(r, a, b, c);
    long now = ms();
    if (last && r != first && now - last < 60) { if (!first) first = r; return r; }                               // after 60 ms anybody may go, in case the first one has left the screen
    void *x = build(r, a, b, c); first = 0; last = ms();
    if (last - now > 15) earth_log("preview: this plate took %d ms", (int)(last - now));
    return x;
}
static void start(void) { earth_hook(0x02e9282c, 0xd10743ff, our_build, (void **)&build); }
EARTH_FEATURE(plate_preview, 1, start);
