// Loading, hooking, logging. Runs before the game's own start-up code, because the game's library lists us as something it needs.
#include "earth.h"
#include <stdarg.h>

// the few system functions we use (declared here so no Android NDK is needed)
struct phdr_info { uintptr_t addr; const char *name; const void *phdr; uint16_t phnum; };
extern int dl_iterate_phdr(int (*)(struct phdr_info *, size_t, void *), void *);
extern int mprotect(void *, size_t, int);
extern void *mmap(void *, size_t, int, int, int, long);
extern int munmap(void *, size_t);
extern int open(const char *, int, ...);
extern long read(int, void *, size_t);
extern int close(int);
extern int __android_log_vprint(int, const char *, const char *, va_list);
extern int __system_property_get(const char *, char *);

#define PAGE 0x4000UL                                     // 16 KB: also right on phones with 4 KB pages
#define MB(n) ((intptr_t)(n) << 20)
uintptr_t earth_base;
static uintptr_t game_end;

void earth_log(const char *fmt, ...) { va_list a; va_start(a, fmt); __android_log_vprint(4, "Earth", fmt, a); va_end(a); }

int earth_setting(const char *name, int standard) {
    char key[64] = "debug.earth.", val[96] = {0}; int i = 12, v = 0;
    while (*name && i < 62) key[i++] = *name++;
    key[i] = 0;
    if (__system_property_get(key, val) <= 0 || val[0] < '0' || val[0] > '9') return standard;
    for (i = 0; val[i] >= '0' && val[i] <= '9'; i++) v = v * 10 + (val[i] - '0');
    return v;
}

static int ends_with(const char *s, const char *e) {
    size_t a = 0, b = 0; while (s[a]) a++; while (e[b]) b++;
    if (b > a) return 0;
    for (size_t i = 0; i < b; i++) if (s[a - b + i] != e[i]) return 0;
    return 1;
}
typedef struct { uint32_t type, flags; uint64_t off, vaddr, paddr, filesz, memsz, align; } Phdr;
static int find_game(struct phdr_info *i, size_t n, void *arg) {
    (void)n; (void)arg;
    if (!i->name || !ends_with(i->name, "libgenoa.so")) return 0;
    earth_base = i->addr;
    const Phdr *p = i->phdr;
    for (int k = 0; k < i->phnum; k++) if (p[k].type == 1 && i->addr + p[k].vaddr + p[k].memsz > game_end) game_end = i->addr + p[k].vaddr + p[k].memsz;
    return 1;
}

// ---- small pieces of code near the game, reachable with one branch instruction (at most 128 MB away)
static uint32_t *isl; static uintptr_t isl_end;
static uintptr_t hexnum(const char **s) {
    uintptr_t v = 0;
    for (;; (*s)++) { char c = **s; if (c >= '0' && c <= '9') v = v << 4 | (c - '0'); else if (c >= 'a' && c <= 'f') v = v << 4 | (c - 'a' + 10); else return v; }
}
static int reach(uintptr_t from, uintptr_t to) { intptr_t d = (intptr_t)(to - from); return d > -MB(127) && d < MB(127); }
static int try_page(uintptr_t at, uintptr_t target) {
    if (!reach(target, at) || !reach(target, at + PAGE)) return 0;
    void *p = mmap((void *)at, PAGE, 7, 0x100022, -1, 0);                // private, anonymous, do not replace anything
    if (p == (void *)-1) return 0;
    if (!reach(target, (uintptr_t)p) || ((uintptr_t)p & 3)) { munmap(p, PAGE); return 0; }
    isl = p; isl_end = (uintptr_t)p + PAGE; return 1;
}
static int room_near(uintptr_t target) {
    if (isl && (uintptr_t)isl + 64 <= isl_end && reach(target, (uintptr_t)isl)) return 1;
    int f = open("/proc/self/maps", 0); if (f < 0) return 0;
    static char buf[4096]; char line[64]; int ln = 0; long n; uintptr_t prev = 0; int ok = 0;
    while (!ok && (n = read(f, buf, sizeof buf)) > 0)
        for (long k = 0; k < n && !ok; k++) {
            if (buf[k] != '\n') { if (ln < 63) line[ln++] = buf[k]; continue; }
            line[ln] = 0; ln = 0;
            const char *s = line; uintptr_t a = hexnum(&s); if (*s++ != '-') continue; uintptr_t b = hexnum(&s);
            uintptr_t lo = (prev + PAGE - 1) & ~(PAGE - 1), hi = a & ~(PAGE - 1);
            if (prev && hi > lo && hi - lo >= 2 * PAGE) {                 // a gap: take the end that is nearer to the function
                if (hi <= target) ok = try_page(hi - PAGE, target); else ok = try_page(lo, target);
            }
            prev = b;
        }
    close(f); return ok;
}

static int writable(uintptr_t a, size_t n, int prot) { uintptr_t p = a & ~(PAGE - 1); return mprotect((void *)p, ((a + n + PAGE - 1) & ~(PAGE - 1)) - p, prot) == 0; }
static void flush(uintptr_t a, size_t n) {                // tell the processor that code changed
    for (uintptr_t p = a & ~15UL; p < a + n; p += 16) __asm__ volatile("dc cvau, %0" :: "r"(p));
    __asm__ volatile("dsb ish");
    for (uintptr_t p = a & ~15UL; p < a + n; p += 16) __asm__ volatile("ic ivau, %0" :: "r"(p));
    __asm__ volatile("dsb ish\nisb");
}
static uint32_t branch(uintptr_t from, uintptr_t to) { return 0x14000000u | ((uint32_t)((intptr_t)(to - from) >> 2) & 0x3ffffff); }
static int64_t sx(uint64_t v, int bits) { return (int64_t)(v << (64 - bits)) >> (64 - bits); }
static uint32_t *load(uint32_t *o, int r, uint64_t v) { for (int k = 0; k < 4; k++) *o++ = (k ? 0xf2800000u : 0xd2800000u) | (uint32_t)k << 21 | (uint32_t)(v >> 16 * k & 0xffff) << 5 | r; return o; }

// The game's first instruction is replaced, so it has to run somewhere else. Instructions that depend on their own address are rewritten.
static uint32_t *moved(uint32_t *o, uint32_t q, uintptr_t pc) {
    int r = q & 31;
    if ((q & 0x1f000000) == 0x10000000) {                                // adr / adrp
        int64_t i = sx((uint64_t)(q >> 5 & 0x7ffff) << 2 | (q >> 29 & 3), 21);
        return load(o, r, q >> 31 ? (pc & ~0xfffUL) + (i << 12) : pc + i);
    }
    if ((q & 0x7c000000) == 0x14000000) { uintptr_t t = pc + (sx(q & 0x3ffffff, 26) << 2); *o = branch((uintptr_t)o, t) | (q & 0x80000000); return reach((uintptr_t)o, t) ? o + 1 : 0; }   // b / bl
    if ((q & 0x7e000000) == 0x34000000 || (q & 0xff000010) == 0x54000000) {                  // cbz / cbnz / b.cond
        uintptr_t t = pc + (sx(q >> 5 & 0x7ffff, 19) << 2);
        o[0] = (q & ~(0x7ffffu << 5)) | 2u << 5; o[1] = branch((uintptr_t)(o + 1), (uintptr_t)(o + 3)); o[2] = branch((uintptr_t)(o + 2), t); return o + 3;
    }
    if ((q & 0x7e000000) == 0x36000000) {                                // tbz / tbnz
        uintptr_t t = pc + (sx(q >> 5 & 0x3fff, 14) << 2);
        o[0] = (q & ~(0x3fffu << 5)) | 2u << 5; o[1] = branch((uintptr_t)(o + 1), (uintptr_t)(o + 3)); o[2] = branch((uintptr_t)(o + 2), t); return o + 3;
    }
    if ((q & 0x3b000000) == 0x18000000) return 0;                        // ldr from a constant next to the code: does not happen at a function start here
    *o = q; return o + 1;
}

int earth_hook(uintptr_t addr, uint32_t expect, void *ours, void **original) {
    if (!earth_base) return 0;
    uintptr_t t = AT(addr); uint32_t q = *(volatile uint32_t *)t;
    if (q != expect) { earth_log("hook %08lx refused: found %08x, expected %08x", (unsigned long)addr, q, expect); return 0; }
    if (!room_near(t)) { earth_log("hook %08lx: no free memory near the game", (unsigned long)addr); return 0; }
    uint32_t *o = isl, *entry = o;
    o[0] = 0x58000051; o[1] = 0xd61f0220; *(void **)(o + 2) = ours; o += 4;                 // ldr x17, ours; br x17
    uint32_t *orig = o; o = moved(o, q, t);
    if (!o) { earth_log("hook %08lx: first instruction %08x cannot be moved", (unsigned long)addr, q); return 0; }
    *o = branch((uintptr_t)o, t + 4); o++;
    if ((uintptr_t)o & 4) o++;
    flush((uintptr_t)entry, (uintptr_t)o - (uintptr_t)entry); isl = o;
    if (!writable(t, 4, 7)) { earth_log("hook %08lx: the phone does not let us change the game's code", (unsigned long)addr); return 0; }
    if (original) *original = (void *)orig;
    *(volatile uint32_t *)t = branch(t, (uintptr_t)entry); flush(t, 4);
    writable(t, 4, 5);
    earth_log("hook %08lx ok", (unsigned long)addr); return 1;
}

int earth_hook_method(uintptr_t vtable, int slot, uintptr_t expect_addr, void *ours, void **original) {
    if (!earth_base) return 0;
    uintptr_t *p = (uintptr_t *)AT(vtable) + slot;
    if (*p != AT(expect_addr)) { earth_log("method %08lx/%d refused: other content", (unsigned long)vtable, slot); return 0; }
    if (!writable((uintptr_t)p, 8, 3)) { earth_log("method %08lx/%d: not writable", (unsigned long)vtable, slot); return 0; }
    if (original) *original = (void *)*p;
    *p = (uintptr_t)ours; earth_log("method %08lx/%d ok", (unsigned long)vtable, slot); return 1;
}

extern __attribute__((visibility("hidden"))) const EarthFeature __start_earthfeat[], __stop_earthfeat[];
__attribute__((constructor)) static void earth_start(void) {
    dl_iterate_phdr(find_game, 0);
    if (!earth_base) { earth_log("game library not found, doing nothing"); return; }
    if (earth_setting("off", 0)) { earth_log("switched off (debug.earth.off)"); return; }
    earth_log("loaded, game at %lx", (unsigned long)earth_base);
    for (const EarthFeature *f = __start_earthfeat; f < __stop_earthfeat; f++) {
        int on = earth_setting(f->name, f->standard);
        earth_log("feature %s: %s", f->name, on ? "on" : "off");
        if (on) f->start();
    }
}
