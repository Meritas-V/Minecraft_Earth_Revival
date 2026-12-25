// Placing a plate: the board may only land close by, and what happens is written down (server\report.py shows it on the page http://127.0.0.1:8081/log).
// The game lets the board land up to 10 m away on a full size plate (025c9cd4), where it is a thin line on the floor. Ours: 2 m.
// Other limit: adb shell setprop debug.earth.place_cm 350   Off: adb shell setprop debug.earth.place_plate 0
#include "earth.h"
extern int open(const char *, int, ...); extern long read(int, void *, size_t); extern long write(int, const void *, size_t); extern int close(int); extern int clock_gettime(int, long *);
#define F(p, o) (*(float *)((char *)(p) + (o)))
#define P(p, o) (*(char **)((char *)(p) + (o)))
static float limit; static int file = -1; static long written; static char app[128];
static double now(void) { long t[2]; clock_gettime(1, t); return (double)t[0] + (double)t[1] * 1e-9; }
#ifdef __aarch64__
static float root(float v) { float r; __asm__("fsqrt %s0, %s1" : "=w"(r) : "w"(v)); return r; }
#else
static float root(float v) { return __builtin_sqrtf(v); }
#endif

// ---- one line of text, on the stack because the game may call us from several threads ----
typedef struct { char s[420]; int n; } Line;
static void text(Line *l, const char *s) { while (*s && l->n < 400) l->s[l->n++] = *s++; }
static void num(Line *l, float f) {                                                     // two digits after the point
    char b[16]; int i = 15, neg = f < 0; b[i] = 0; if (neg) f = -f;
    if (!(f < 1e6f)) { text(l, " broken"); return; }                                    // also catches "not a number"
    unsigned v = (unsigned)(f * 100 + .5f); for (int d = 0; v || d < 3; d++) { if (d == 2) b[--i] = '.'; b[--i] = (char)('0' + v % 10); v /= 10; }
    if (neg) b[--i] = '-';
    b[--i] = ' '; text(l, b + i);
}
static void begin(Line *l) { long t[2]; clock_gettime(0, t); unsigned s = (unsigned)(t[0] % 86400), v[3] = {s / 3600, s / 60 % 60, s % 60}; l->n = 0; for (int i = 0; i < 3; i++) { char c[4] = {(char)('0' + v[i] / 10), (char)('0' + v[i] % 10), i < 2 ? ':' : ' ', 0}; text(l, c); } }
static void end(Line *l) {
    l->s[l->n] = 0; earth_log("place: %s", l->s);
    if (file < 0 && app[0]) {                                                           // the server makes the folder, so on a new phone it may come a little later
        char path[300]; int n = 0; const char *w[] = {"/data/data/", app, "/files/earth/MinecraftEarth_local/server/logs/place_last.txt"};
        for (int k = 0; k < 3; k++) for (const char *s = w[k]; *s && n < 299; s++) path[n++] = *s;
        path[n] = 0; file = open(path, 01 | 0100 | 01000 | 02000000, 0600);
    }
    if (file >= 0 && written < 300000) { l->s[l->n++] = '\n'; long k = write(file, l->s, (size_t)l->n); if (k > 0) written += k; }
}

// ---- where the phone is, once per picture (AndroidAR getViewMatrix) ----
static float cam[3], fwd[3]; static int have_cam;
static float *(*view0)(char *);
static float *view1(char *ar) {
    float *m = view0(ar);
    if (m && m[15] > .5f) { for (int i = 0; i < 3; i++) { cam[i] = -(m[4 * i] * m[12] + m[4 * i + 1] * m[13] + m[4 * i + 2] * m[14]); fwd[i] = -m[4 * i + 2]; } have_cam = 1; }
    return m;
}
static void phone(Line *l) { if (!have_cam) { text(l, "phone unknown"); return; } text(l, "phone at"); for (int i = 0; i < 3; i++) num(l, cam[i]); text(l, " looking"); for (int i = 0; i < 3; i++) num(l, fwd[i]); }

// ---- the board has not landed yet (updateDetached 02d1cbe4) ----
static void (*detached0)(void *, char *, char *, char *, char *, void *);
static void detached1(void *a, char *set, char *camera, char *board, char *planes, void *out) {
    if (*camera && *board && P(set, 8)) {
        float *s = (float *)P(set, 8), was = s[0]; if (s[0] > limit) s[0] = limit;       // the farthest it may land
        static double last; double t = now();
        if (t - last > 1) {
            last = t; Line l; begin(&l); text(&l, "looking for a place, "); phone(&l); text(&l, " | limit"); num(&l, s[0]); if (was != s[0]) { text(&l, " (was"); num(&l, was); text(&l, ")"); }
            float *c = (float *)P(camera, 0x20); int n = 0; text(&l, " | flat surfaces below:");
            for (char *p = P(planes, 0x38), *e = P(planes, 0x40); p && p < e; p += 80) if (!p[0x4c] && F(p, 0x34) < c[1]) { if (n++ < 6) { num(&l, c[1] - F(p, 0x34)); text(&l, "m down"); num(&l, F(p, 0x40)); text(&l, " x"); num(&l, F(p, 0x48)); text(&l, ";"); } }
            if (!n) text(&l, " none");
            end(&l);
        }
    }
    detached0(a, set, camera, board, planes, out);
}
// ---- where the world is drawn (updateWorldTransform 025c8c54) ----
static void (*world0)(void *, char *, char *, char *);
static void world1(void *a, char *world, char *spot, char *placed) {
    world0(a, world, spot, placed);
    if (!*world || !*spot) return;
    static double last; static int was = -1; int is = (*placed != 0) | (P(world, 0x10)[0x10] != 0) << 1 | (P(world, 0x10)[0x11] != 0) << 2; double t = now();
    if (is == was && t - last < 2) return;
    was = is; last = t; Line l; begin(&l); text(&l, is & 1 ? "PLACED, " : "being placed, "); text(&l, is & 2 ? "world shown" : "world hidden"); if (is & 4) text(&l, ", full size");
    float *s = (float *)P(spot, 0x18), *w = (float *)P(world, 0x18); text(&l, " | board at"); for (int i = 0; i < 3; i++) num(&l, s[i]);
    text(&l, " world at height"); num(&l, w[1]); text(&l, " scale"); for (int i = 3; i < 6; i++) num(&l, w[i]);
    text(&l, " | "); phone(&l);
    if (have_cam) { float x = s[0] - cam[0], y = s[1] - cam[1], z = s[2] - cam[2], d = root(x * x + y * y + z * z); text(&l, " | board is"); num(&l, d); text(&l, " m away,"); num(&l, -y); text(&l, " m lower, middle of the screen"); if (d > .01f) num(&l, (x * fwd[0] + y * fwd[1] + z * fwd[2]) / d); text(&l, " (1.00 = exactly)"); }
    end(&l);
}
static void start(void) {
    limit = (float)earth_setting("place_cm", 200) / 100; if (limit < .5f) limit = 2;
    int f = open("/proc/self/cmdline", 0); long c = f < 0 ? 0 : read(f, app, sizeof app - 1); if (f >= 0) close(f); app[c > 0 ? c : 0] = 0;
    earth_hook(0x02d1cbe4, 0xd10403ff, (void *)detached1, (void **)&detached0);
    earth_hook(0x025c8c54, 0x39400028, (void *)world1, (void **)&world0);
    earth_hook_method(0x06313450, 10, 0x01115b04, (void *)view1, (void **)&view0);
}
EARTH_FEATURE(place_plate, 1, start);
