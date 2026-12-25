// Writes down the game's own list of blocks (with the number the network uses for each) and of items, so the server does not have to guess any number.
// logs\client_lists.txt of the server in the app, and Android/data/<app>/files/client_lists.txt for adb pull.  B <runtime id> <block id> <data> <name>   I <item id> <name>
#include "earth.h"
extern int open(const char *, int, ...); extern long read(int, void *, size_t); extern long write(int, const void *, size_t); extern int close(int); extern int usleep(unsigned); extern int pipe2(int *, int);
extern int pthread_create(long *, const void *, void *(*)(void *), void *); extern int pthread_detach(long);
#define PALETTE 0x066d32f8        // -> the block list (03317dc8); its vector of blocks is at +70 / +78, place in it = runtime id (03aede50)
#define ITEMS   0x066e3e58        // begin and end of the vector of items, filled by 03909148
static char out[16384]; static size_t used; static int file[2], tube[2];

// copy from the game's memory without ever crashing: the system says "bad address" instead
static int peek(void *to, uintptr_t from, size_t n) {
    if (from < 0x10000 || n > 4096) return 0;
    long k = write(tube[1], (const void *)from, n); if (k <= 0) return 0;
    return read(tube[0], to, (size_t)k) == k && (size_t)k == n;
}
static uintptr_t ptr(uintptr_t at) { uintptr_t v = 0; return peek(&v, at, 8) ? v : 0; }
// a C++ text: short ones sit in the object itself
static int text(uintptr_t at, char *to, size_t room) {
    unsigned char s[24]; to[0] = 0; if (!peek(s, at, 24)) return 0;
    size_t n = s[0] >> 1; if (s[0] & 1) { n = *(size_t *)(s + 8); if (!n || n >= room || !peek(to, *(uintptr_t *)(s + 16), n)) return 0; }
    else { if (!n || n > 22) return 0; for (size_t i = 0; i < n; i++) to[i] = (char)s[1 + i]; }
    to[n] = 0; for (size_t i = 0; i < n; i++) if (to[i] < 33 || to[i] > 126) return 0;
    return 1;
}
static void flush(void) { for (int i = 0; i < 2; i++) if (file[i] >= 0 && used) { long k = write(file[i], out, used); (void)k; } used = 0; }
static void put(const char *s) { while (*s) { if (used == sizeof out) flush(); out[used++] = *s++; } }
static void num(int v) { char b[14]; int i = 13; unsigned u = v < 0 ? 0u - (unsigned)v : (unsigned)v; b[i] = 0; do b[--i] = (char)('0' + u % 10); while (u /= 10); if (v < 0) b[--i] = '-'; put(" "); put(b + i); }

static void dump(const char *app, uintptr_t b0, size_t nb, uintptr_t i0, size_t ni) {
    static char path[2][300]; const char *w[2][3] = {{"/data/data/", app, "/files/earth/MinecraftEarth_local/server/logs/client_lists.txt"}, {"/storage/emulated/0/Android/data/", app, "/files/client_lists.txt"}};
    for (int f = 0; f < 2; f++) { size_t n = 0; for (int k = 0; k < 3; k++) for (const char *s = w[f][k]; *s && n < 299; s++) path[f][n++] = *s; path[f][n] = 0; file[f] = open(path[f], 01 | 0100 | 01000 | 02000000, 0644); }      // write, create, empty first
    char name[200]; int blocks = 0, items = 0; used = 0;
    for (size_t i = 0; i < nb; i++) {
        uintptr_t b = ptr(b0 + i * 8), leg = b ? ptr(ptr(b + 0x10)) : 0; unsigned short data = 0, id = 0;
        if (!leg || !text(leg + 0x20, name, sizeof name) || !peek(&id, leg + 0xd4, 2) || !peek(&data, b + 8, 2)) continue;
        put("B"); num((int)i); num(id); num(data); put(" "); put(name); put("\n"); blocks++;
    }
    for (size_t i = 0; i < ni; i++) {
        uintptr_t c = ptr(i0 + i * 8), it = c ? ptr(c) : 0; short id = 0;
        if (!it || !text(it + 0x88, name, sizeof name) || !peek(&id, it + 0x68, 2)) continue;
        put("I"); num(id); put(" "); put(name); put("\n"); items++;
    }
    put("END\n"); flush(); for (int f = 0; f < 2; f++) if (file[f] >= 0) close(file[f]);
    earth_log("lists: %d of %d blocks, %d of %d items written (%s%s)", blocks, (int)nb, items, (int)ni, file[0] >= 0 ? "server " : "", file[1] >= 0 ? "Android/data" : "");
}
static void *watch(void *app) {
    uintptr_t done_b = 0, done_i = 0, was_b = 0; size_t done_n = 0, was_n = 0, done_ni = 0, was_ni = 0;
    for (;;) {
        usleep(3000000);
        uintptr_t p = ptr(AT(PALETTE)), b0 = p ? ptr(p + 0x70) : 0, b1 = p ? ptr(p + 0x78) : 0, i0 = ptr(AT(ITEMS)), i1 = ptr(AT(ITEMS + 8));
        size_t nb = b1 > b0 ? (b1 - b0) / 8 : 0, ni = i1 > i0 ? (i1 - i0) / 8 : 0;
        if (nb < 500 || nb > 60000 || ni < 50 || ni > 20000) continue;
        int calm = b0 == was_b && nb == was_n && ni == was_ni; was_b = b0; was_n = nb; was_ni = ni;               // the same twice in a row: the game is done filling them
        if (!calm || (b0 == done_b && nb == done_n && i0 == done_i && ni == done_ni)) continue;
        dump((const char *)app, b0, nb, i0, ni); done_b = b0; done_n = nb; done_i = i0; done_ni = ni;
    }
    return 0;
}
static void start(void) {
    static char app[128]; int f = open("/proc/self/cmdline", 0); long c = f < 0 ? 0 : read(f, app, sizeof app - 1); if (f >= 0) close(f);
    if (c <= 0) return;
    app[c] = 0; for (char *p = app; *p; p++) if (*p == ':') return;             // a side process
    long t; if (pipe2(tube, 02000000)) return;
    if (!pthread_create(&t, 0, watch, app)) pthread_detach(t);
}
EARTH_FEATURE(lists, 1, start);
