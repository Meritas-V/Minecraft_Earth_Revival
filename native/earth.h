// Our own code inside Minecraft Earth 0.33.0 (arm64). See notes\OWN_CODE_NOTES.txt.
// Addresses are the ones from Recompiled\clean (Ghidra: file address + 0x100000).
#pragma once
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif

extern uintptr_t earth_base;                              // where the game's library sits in memory; 0 = not found
#define AT(addr) (earth_base + ((uintptr_t)(addr) - 0x100000))
// call a function of the game:  GAME(0x03565e54, void, void *)(actor);
#define GAME(addr, ret, ...) ((ret (*)(__VA_ARGS__))AT(addr))

void earth_log(const char *fmt, ...);                     // adb logcat -s Earth
int  earth_setting(const char *name, int standard);       // adb shell setprop debug.earth.<name> <number>, read at start

// Send two texts to our server (POST, body "a|b"), on a thread of its own so the game does not wait.
void earth_send(const char *path, const char *a, const char *b);
// Let change() edit a file of the downloaded resource pack before the game reads it. It gets the content and returns 1 = changed (same length!), 2 = fine already, 0 = no.
// Returns the best answer, 0 when there is no such file.
int  earth_edit_pack(const char *file, int (*change)(char *data, size_t n));

// Our function runs instead of the game's. *original (may be null) = call this to still do what the game did.
// expect = the first instruction the game has there (from the disassembly), so a wrong address is refused. Returns 1 when it worked.
int earth_hook(uintptr_t addr, uint32_t expect, void *ours, void **original);
// Same for a virtual method: changes one entry of a class's method table, other classes keep theirs.
int earth_hook_method(uintptr_t vtable, int slot, uintptr_t expect_addr, void *ours, void **original);

// Every feature file has one of these at the end; it runs once when the game starts.
typedef struct { const char *name; int standard; void (*start)(void); } EarthFeature;
#define EARTH_FEATURE(id, on, fn) __attribute__((used, retain, section("earthfeat"))) static const EarthFeature feature_##id = { #id, on, fn }

#ifdef __cplusplus
}
#endif
