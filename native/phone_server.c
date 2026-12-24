// The server inside the app: starts Python (patch_apk.py --with-server puts it in) as a program of its own next to the game. phone\earth_boot.py does the rest.
// The doors (ports) are opened here before Python is up: the game's first questions wait a moment instead of being turned away.
#include "earth.h"
extern int open(const char *, int, ...); extern long read(int, void *, size_t); extern int close(int); extern int access(const char *, int);
extern int socket(int, int, int); extern int bind(int, const void *, unsigned); extern int listen(int, int); extern int setsockopt(int, int, int, const void *, unsigned);
extern int fork(void); extern int execve(const char *, char *const *, char *const *); extern int pipe2(int *, int); extern int fcntl(int, int, ...); extern int usleep(unsigned); extern void _exit(int);

static size_t add(char *to, size_t at, size_t room, const char *s) { while (*s && at + 1 < room) to[at++] = *s++; to[at] = 0; return at; }
static size_t addn(char *to, size_t at, size_t room, unsigned v) { char b[12] = {0}; int i = 10; do b[i--] = (char)('0' + v % 10); while (v /= 10); return add(to, at, room, b + i + 1); }

// where libearth.so lies, from the list of files in our memory
static int find_dir(char *out, size_t room) {
    static char buf[4096]; char line[600]; size_t n = 0; long k; int f = open("/proc/self/maps", 0), found = 0; if (f < 0) return 0;
    while (!found && (k = read(f, buf, sizeof buf)) > 0) for (long i = 0; i < k && !found; i++) {
        if (buf[i] != '\n') { if (n + 1 < sizeof line) line[n++] = buf[i]; continue; }
        line[n] = 0; const char *want = "/libearth.so"; size_t w = 12, p = 0;
        if (n > w) { size_t j = 0; while (j < w && line[n - w + j] == want[j]) j++; if (j == w) { while (line[p] != '/') p++; line[n - w] = 0; add(out, 0, room, line + p); found = 1; } }
        n = 0;
    }
    close(f); return found;
}
static void start(void) {
    static char lib[400], exe[440], apk[440], app[128], store[24][520]; char *env[25]; int n = 0;
    if (!find_dir(lib, sizeof lib)) { earth_log("server: libearth.so not found in memory"); return; }
    add(exe, add(exe, 0, sizeof exe, lib), sizeof exe, "/libearthpy.so");
    if (access(exe, 1)) { earth_log("server: not in this app (built without --with-server)"); return; }
    size_t k = add(apk, 0, sizeof apk, lib); for (int up = 0; up < 2; up++) { while (k && apk[k - 1] != '/') k--; if (k) k--; }           // .../lib/arm64 -> ...
    add(apk, k, sizeof apk, "/base.apk");
    int f = open("/proc/self/cmdline", 0); long c = f < 0 ? 0 : read(f, app, sizeof app - 1); if (f >= 0) close(f);
    if (c <= 0) return;
    app[c] = 0; for (char *p = app; *p; p++) if (*p == ':') { earth_log("server: this is only a side process"); return; }
    int alive[2]; if (pipe2(alive, 02000000)) return;                                       // 02000000 = O_CLOEXEC. We keep [1] and never write: when the game ends, Python sees the end of [0]
#define ENV(...) do { const char *w[] = {__VA_ARGS__, 0}; size_t a = 0; for (int i = 0; w[i]; i++) a = add(store[n], a, sizeof store[n], w[i]); env[n] = store[n]; n++; } while (0)
    ENV("PATH=/system/bin"); ENV("ANDROID_ROOT=/system"); ENV("ANDROID_DATA=/data"); ENV("ANDROID_ART_ROOT=/apex/com.android.art"); ENV("ANDROID_I18N_ROOT=/apex/com.android.i18n"); ENV("ANDROID_TZDATA_ROOT=/apex/com.android.tzdata");
    ENV("LD_LIBRARY_PATH=", lib); ENV("EARTH_LIB=", lib); ENV("MCE_APK=", apk); ENV("PYTHONPATH=", apk, "/assets/earth/py"); ENV("PYTHONHOME=", lib); ENV("PYTHONSAFEPATH=1"); ENV("PYTHONUTF8=1");
    ENV("EARTH_HOME=/data/data/", app, "/files/earth"); ENV("HOME=/data/data/", app, "/files"); ENV("TMPDIR=/data/data/", app, "/cache"); ENV("EARTH_EXT=/storage/emulated/0/Android/data/", app, "/files");
    ENV("EARTH_PHONE=1"); ENV("MCE_STORE=1"); ENV("MCE_HOST_IP=127.0.0.1"); ENV("MCE_BIND=127.0.0.1"); ENV("MCE_BEDROCK_PORT=19532");      // 19132 could be taken by the game itself
    char *open_end = store[n]; env[n++] = open_end; char *fds = store[n]; env[n++] = fds; env[n] = 0;
    char *argv[] = {exe, "-S", "-m", "earth_boot", 0};
    int pid = fork();
    if (pid) { close(alive[0]); earth_log(pid > 0 ? "server: started as process %d" : "server: could not start (%d)", pid); return; }
    // from here on: the new process. Only plain system calls until Python takes over
    size_t z = add(open_end, 0, 500, "EARTH_ALIVE="); addn(open_end, z, 500, (unsigned)fcntl(alive[0], 0, 900));      // 0 = F_DUPFD: a copy that stays open for Python, away from the game's own numbers
    z = add(fds, 0, 500, "EARTH_FDS=");
    for (unsigned port = 8081; port <= 8084; port++) {
        int s = socket(2, 1, 0), one = 1, ok = 0; unsigned char to[16] = {2, 0, (unsigned char)(port >> 8), (unsigned char)port, 127, 0, 0, 1};
        setsockopt(s, 1, 2, &one, sizeof one);
        for (int t = 0; t < 100 && !ok; t++) { ok = !bind(s, to, 16) && !listen(s, 64); if (!ok) usleep(50000); }                    // the server of the last game may need a moment to go away
        if (!ok) { close(s); continue; }
        int d = fcntl(s, 0, 900); close(s);
        if (port != 8081 && fds[z - 1] != '=') z = add(fds, z, 500, ",");
        z = addn(fds, z, 500, port); z = add(fds, z, 500, ":"); z = addn(fds, z, 500, (unsigned)d);
    }
    execve(exe, argv, env); _exit(127);
}
EARTH_FEATURE(server, 1, start);
