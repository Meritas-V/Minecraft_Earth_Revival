// Names for buildplates, and renaming them in the game. Mojang never finished this: "#buildplate_name" always says "This Is A Buildplate", its place on the plate screen is switched off
// (gps_buildplates.json), and the finished "Edit Name" window only writes the new name into a log. We switch the place on, show the real name and send a new one to our server.
// The name comes from the server behind a '|' in the plate's eTag, a text that the game only compares and never reads.
#include "earth.h"

typedef struct { union { struct { uint64_t cap, len; char *ptr; } l; unsigned char raw[24]; }; } Str;       // the game's std::string
typedef struct { unsigned char has, pad[31]; Str tmpl, etag; unsigned char rest[0x78 - 0x50]; } Plate;       // copy of one plate, made by 0265ea58
_Static_assert(offsetof(Plate, tmpl) == 0x20 && offsetof(Plate, etag) == 0x38 && sizeof(Plate) == 0x78, "layout");

static int is_long(const Str *s) { return s->raw[0] & 1; }
static const char *text(const Str *s, size_t *n) { if (is_long(s)) { *n = s->l.len; return s->l.ptr; } *n = s->raw[0] >> 1; return (const char *)s->raw + 1; }
static void drop(Str *s) { if (is_long(s)) GAME(0x00fe9c00, void, void *)(s->l.ptr); }                       // operator delete

static int name_place;                                                   // 1 = the plate screen has its name line (see switch_on_name_line)
static Str (*size_text)(void *self, const int *index);
static Str label(void *self, const int *index) {
    Str size = size_text(self, index);
    if (name_place) return size;                                          // the name has its own place on the screen
    void *list = *(void **)(*(char **)((char *)self + 8) + 0x490);
    Plate p = GAME(0x0265ea58, Plate, void *, int)(list, *index);
    if (!p.has) return size;
    size_t n, m, k = 0; const char *e = text(&p.etag, &n), *s = text(&size, &m);
    while (k < n && e[k] != '|') k++;
    if (k + 1 < n && n - k - 1 <= 60 && m <= 40) {
        const char *name = e + k + 1; size_t a = n - k - 1, all = a + 2 + m;
        Str r = {0}; char *o;
        if (all <= 22) { r.raw[0] = (unsigned char)(all << 1); o = (char *)r.raw + 1; }
        else { size_t room = (all + 16) & ~(size_t)15; o = GAME(0x01006040, char *, size_t)(room); r.l.cap = room | 1; r.l.len = all; r.l.ptr = o; }   // operator new
        for (size_t i = 0; i < a; i++) *o++ = name[i];
        *o++ = ' '; *o++ = ' ';
        for (size_t i = 0; i < m; i++) *o++ = s[i];
        *o = 0; drop(&size); size = r;
    }
    drop(&p.tmpl); drop(&p.etag);
    return size;
}

// ---- the name line
static Str make(const char *s, size_t n) {
    Str r = {0}; char *o;
    if (n <= 22) { r.raw[0] = (unsigned char)(n << 1); o = (char *)r.raw + 1; }
    else { size_t room = (n + 16) & ~(size_t)15; o = GAME(0x01006040, char *, size_t)(room); r.l.cap = room | 1; r.l.len = n; r.l.ptr = o; }
    for (size_t i = 0; i < n; i++) o[i] = s[i];
    o[n] = 0; return r;
}
enum { KEY = 160, NAME = 80, MANY = 32 };
static struct { char key[KEY], name[NAME]; } renamed[MANY]; static int renames;    // names given since the start; the game asks for the plate list only now and then
static size_t copy(char *to, size_t room, const char *s, size_t n) { if (n >= room) n = room - 1; for (size_t i = 0; i < n; i++) to[i] = s[i]; to[n] = 0; return n; }
static size_t length(const char *s) { size_t n = 0; while (s[n]) n++; return n; }
static int same(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }

static void *plates_of(char *screen) { return *(void **)(screen + 0x490); }
static size_t name_of(char *screen, int index, char *key, char *name) {              // key = the eTag up to '|', it says which plate it is
    key[0] = name[0] = 0;
    if (index < 0) return 0;
    Plate p = GAME(0x0265ea58, Plate, void *, int)(plates_of(screen), index);
    if (!p.has) return 0;
    size_t n, k = 0, l = 0; const char *e = text(&p.etag, &n);
    while (k < n && e[k] != '|') k++;
    if (k < KEY) { copy(key, KEY, e, k); if (k < n) l = copy(name, NAME, e + k + 1, n - k - 1); }
    drop(&p.tmpl); drop(&p.etag);
    for (int i = 0; i < renames; i++) if (same(renamed[i].key, key)) l = copy(name, NAME, renamed[i].name, length(renamed[i].name));
    return l;
}
// The game's function for "#buildplate_name" is not told which screen it belongs to (it only had a fixed text), so we note the screen when it is made (03019ba8 registers all these texts).
static char *plate_screen;
static uint64_t (*make_screen)(char *screen, void *b, void *c, void *d);
static uint64_t our_make_screen(char *screen, void *b, void *c, void *d) { plate_screen = screen; return make_screen(screen, b, c, d); }
static Str name_text(void *self, const int *index) {
    (void)self; char key[KEY], name[NAME]; size_t n = plate_screen && plates_of(plate_screen) ? name_of(plate_screen, *index, key, name) : 0;
    return make(name, n);
}

// ---- the Edit Name window: 0301dd78 opens it, what you type lands in screen+0x990 (0301e080), 0301df98 runs when a button is pressed
enum { TITLE = 0x720, TYPED = 0x990 };
static char editing[KEY], old_name[NAME];
static uint64_t (*open_window)(void *self, void **event);
static uint64_t our_open_window(void *self, void **event) {
    char *screen = *(char **)((char *)self + 8), *bag = (char *)*event + 8; int index = -1;                       // which plate: "#collection_index" in the event
    if (GAME(0x01008bf0, unsigned, void *)(bag) & 1) index = GAME(0x00ffd8e0, int, void *, int)(GAME(0x00ff4840, void *, void *, const char *)(bag, "#collection_index"), -1);
    size_t n = name_of(screen, index, editing, old_name), t;
    text((Str *)(screen + TITLE), &t);
    if (!t) { earth_log("names: setting up the Edit Name window"); GAME(0x03018e7c, void, void *)(screen); }
    uint64_t r = open_window(self, event);
    GAME(0x0110a018, void *, void *, const char *, size_t)(screen + TYPED, old_name, n);
    earth_log("names: edit plate %d '%s'", index, old_name);
    return r;
}
static void (*window_button)(void *self, const int *which);
static void our_window_button(void *self, const int *which) {
    int w = *which; char *screen = *(char **)((char *)self + 8); window_button(self, which);
    if (w != 0 || !editing[0]) return;                                    // 0 = done, 1 = cancel
    size_t n, k = 0; const char *t = text((Str *)(screen + TYPED), &n); char name[NAME];
    for (size_t i = 0; i < n && k < NAME - 1; i++) { unsigned char c = (unsigned char)t[i]; if (c == '|' || c < 32 || (c == ' ' && !k)) continue; name[k++] = (char)c; }
    while (k && (name[k - 1] == ' ' || (n >= NAME && (name[k - 1] & 0x80)))) k--;
    name[k] = 0;
    if (!k || same(name, old_name)) { earth_log("names: nothing changed"); return; }
    int i = 0; while (i < renames && !same(renamed[i].key, editing)) i++;
    if (i == MANY) i = 0;
    if (i == renames) renames++;
    copy(renamed[i].key, KEY, editing, length(editing)); copy(renamed[i].name, NAME, name, k);
    earth_log("names: '%s' is now '%s'", old_name, name);
    earth_send("/api/v1.1/mod/plate-name", editing, name);
}

// The line is switched off by one word in the pack that the phone downloaded. Same length, so it is changed in place, before the game reads the file.
static int swap(char *from, char *end, const char *old, const char *new) {
    size_t n = 0; while (old[n]) n++;
    for (char *p = from; p + n <= end; p++) { size_t i = 0; while (i < n && p[i] == old[i]) i++; if (i == n) { for (i = 0; i < n; i++) p[i] = new[i]; return 1; } }
    return 0;
}
static int name_line(char *data, size_t n) {                              // 0 = other file, 1 = changed, 2 = was done before
    char *at = 0, *end = data + n; const char *mark = "\"name_pad\"";
    for (char *p = data; p + 10 < end && !at; p++) { int i = 0; while (mark[i] && p[i] == mark[i]) i++; if (!mark[i]) at = p; }
    if (!at) return 0;
    char *near = at + 60 < end ? at + 60 : end, *line = at + 3500 < end ? at + 3500 : end;
    int pencil = swap(at, line, "\"textures/ui/edit\"", "\"textures/ui/pen2\"");                              // our own pencil button (patch\\make_pencil.py, added to the app by patch_apk.py)
    if (swap(at, near, "\"ignored\": false,", "\"ignored\": false,")) return pencil ? 1 : 2;
    if (!swap(at, near, "\"ignored\": true, ", "\"ignored\": false,")) return 0;
    swap(at, end, "\"font_scale_factor\": 1.2", "\"font_scale_factor\": 0.8");                               // room for longer names
    swap(at, end, "\"binding_condition\": \"visible\",", "\"binding_condition\": \"always\", ");              // show a new name at once
    return 1;
}
static void switch_on_name_line(void) {
    int r = earth_edit_pack("ui/gps_buildplates.json", name_line); name_place = r > 0;
    earth_log("names: line on the plate screen %s", r == 1 ? "switched on" : r == 2 ? "is on" : "not found, names stay next to the size");
}

static void start(void) {
    switch_on_name_line();
    earth_hook(0x0301f4d0, 0xd102c3ff, label, (void **)&size_text);
    if (!name_place) return;
    if (!earth_hook(0x03019ba8, 0xd10683ff, our_make_screen, (void **)&make_screen)) return;
    earth_hook(0x0301efc0, 0xd001110a, name_text, 0);
    earth_hook(0x0301dd78, 0xd10343ff, our_open_window, (void **)&open_window);
    earth_hook(0x0301df98, 0xd100c3ff, our_window_button, (void **)&window_button);
}
EARTH_FEATURE(plate_names, 1, start);
