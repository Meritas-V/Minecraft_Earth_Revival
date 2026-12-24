// Files and network on the phone: the few things our features need from the outside world.
#include "earth.h"
extern int open(const char *, int, ...); extern long read(int, void *, size_t); extern long write(int, const void *, size_t); extern int close(int);
extern long pwrite(int, const void *, size_t, long); extern void *opendir(const char *); extern void *readdir(void *); extern int closedir(void *);
extern int socket(int, int, int); extern int connect(int, const void *, unsigned); extern int setsockopt(int, int, int, const void *, unsigned);
extern int pthread_create(uintptr_t *, const void *, void *(*)(void *), void *); extern int pthread_detach(uintptr_t);

static size_t add(char *to, size_t at, size_t room, const char *s) { while (*s && at + 1 < room) to[at++] = *s++; to[at] = 0; return at; }

// ---- files. The pack lies in the app's own folder, under a name that can differ
int earth_edit_pack(const char *file, int (*change)(char *, size_t)) {
    static char data[1 << 18]; char dir[256], path[512]; int f = open("/proc/self/cmdline", 0), best = 0;
    if (f < 0) return 0;
    char app[128]; long n = read(f, app, sizeof app - 1); close(f); if (n <= 0) return 0;
    app[n] = 0; for (char *p = app; *p; p++) if (*p == ':') *p = 0;
    size_t k = add(dir, 0, sizeof dir, "/data/data/"); k = add(dir, k, sizeof dir, app); add(dir, k, sizeof dir, "/files/premium_cache/resource_packs/");
    void *d = opendir(dir); if (!d) { earth_log("no packs in %s", dir); return 0; }
    for (char *e; (e = readdir(d));) {
        const char *name = e + 19; if (name[0] == '.') continue;                       // struct dirent: number, offset, length, kind, name
        k = add(path, 0, sizeof path, dir); k = add(path, k, sizeof path, name); k = add(path, k, sizeof path, "/"); add(path, k, sizeof path, file);
        f = open(path, 2); if (f < 0) continue;
        size_t all = 0; while (all < sizeof data && (n = read(f, data + all, sizeof data - all)) > 0) all += (size_t)n;
        int r = all < sizeof data ? change(data, all) : 0;
        if (r == 1 && pwrite(f, data, all, 0) != (long)all) { earth_log("could not write %s", path); r = 0; }
        close(f); if (r && (!best || r == 1)) best = r;
    }
    closedir(d); return best;
}

// ---- network. The server's address is the one patch_apk.py wrote into the game ("http://10.0.0.5:8082/")
#define SERVER 0x0522ad36
static volatile int busy; static char msg[1024]; static size_t msg_len; static unsigned char where[16];
static unsigned number(const char **s) { unsigned v = 0; while (**s >= '0' && **s <= '9') v = v * 10 + (unsigned)(*(*s)++ - '0'); return v; }
static int address(const char *u) {
    for (const char *h = "http://"; *h; h++) if (*u++ != *h) return 0;
    where[0] = 2; for (int i = 0; i < 4; i++) { if (i && *u++ != '.') return 0; where[4 + i] = (unsigned char)number(&u); }
    if (*u++ != ':') return 0;
    unsigned port = number(&u); where[2] = (unsigned char)(port >> 8); where[3] = (unsigned char)port; return port != 0;
}
static void *sender(void *arg) {
    (void)arg; int s = socket(2, 1, 0), ok = 0; long wait[2] = {4, 0}; char back[64] = {0};
    if (s >= 0) {
        setsockopt(s, 1, 20, wait, sizeof wait); setsockopt(s, 1, 21, wait, sizeof wait);
        if (!connect(s, where, sizeof where)) {
            size_t sent = 0; long n; while (sent < msg_len && (n = write(s, msg + sent, msg_len - sent)) > 0) sent += (size_t)n;
            if (sent == msg_len && read(s, back, sizeof back - 1) > 12) ok = back[9] == '2';
        }
        close(s);
    }
    earth_log("server: %s", ok ? "saved" : "NOT saved, it cannot be reached or said no"); busy = 0; return 0;
}
void earth_send(const char *path, const char *a, const char *b) {
    if (busy) { earth_log("server: still sending the last one, this one is lost"); return; }      // only the game's own thread comes here
    busy = 1;
    size_t body = 1, k; for (const char *p = a; *p; p++) body++;
    for (const char *p = b; *p; p++) body++;
    char num[12] = {0}; int i = 10; for (size_t v = body; v; v /= 10) num[i--] = (char)('0' + v % 10);
    k = add(msg, 0, sizeof msg, "POST "); k = add(msg, k, sizeof msg, path);
    k = add(msg, k, sizeof msg, " HTTP/1.1\r\nHost: earth\r\nContent-Type: text/plain\r\nConnection: close\r\nContent-Length: "); k = add(msg, k, sizeof msg, num + i + 1);
    k = add(msg, k, sizeof msg, "\r\n\r\n"); k = add(msg, k, sizeof msg, a); k = add(msg, k, sizeof msg, "|"); msg_len = add(msg, k, sizeof msg, b);
    uintptr_t t;
    if (!address((const char *)AT(SERVER)) || pthread_create(&t, 0, sender, 0)) { earth_log("server: no address"); busy = 0; return; }
    pthread_detach(t);
}
