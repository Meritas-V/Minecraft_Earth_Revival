"""Mods: small Python programs in MinecraftEarth_local\\mods\\<name>\\ that change the game from the server side.
A mod only touches the objects in this file, never the server itself. That way the same mod keeps working when the server moves into the app
and when more than one player is on a plate. How to write one: mods\\README.md."""
import importlib.util, json, os, re, sys, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
MODS_DIR = os.environ.get("MCE_MODS", os.path.join(os.path.dirname(HERE), "mods"))
API = 1                                            # goes up when something in here changes in a way old mods notice
MAX_ERRORS = 5                                     # a function that fails this often is switched off until the next start
SLOW = 0.05                                        # seconds; a mod that takes longer holds up the whole game -> warning
# before = asked first, e.cancel() stops it.  The rest just tells that it happened.
EVENTS = {"block_break": "before", "block_place": "before", "player_hurt": "before", "mob_hurt": "before", "mob_spawn": "before",
          "block_drops": "", "mob_death": "", "player_join": "", "player_leave": "", "player_death": "", "player_eat": "", "plate_open": ""}

class Event:
    def __init__(self, name, **kw): self.name, self.cancelled = name, False; self.__dict__.update(kw)
    def cancel(self):
        if EVENTS[self.name] != "before": raise ValueError(f"{self.name} cannot be cancelled, it already happened")
        self.cancelled = True

class Player:
    def __init__(self, host, id): self._h, self.id = host, id
    pos = property(lambda s: s._h["player_pos"](s.id), doc="(x, y, z) of the eyes, None while unknown")
    health = property(lambda s: s._h["player_health"](s.id), doc="0..20")
    def give(self, item, count=1): self._h["check_item"](item); return self._h["give"](self.id, item, int(count))
    def heal(self, amount): self._h["set_health"](self.id, self.health + float(amount))
    def hurt(self, amount): self._h["hurt"](self.id, float(amount))

class Mob:
    def __init__(self, host, id, m): self._h, self.id, self._m = host, id, m
    type = property(lambda s: s._h["mob_name"](s._m["aux"]), doc="'minecraft:zombie', 'genoa:mud_pig'...")
    pos = property(lambda s: (s._m["x"], s._m["y"], s._m["z"]))
    health = property(lambda s: s._m["hp"], lambda s, v: s._m.__setitem__("hp", v))
    alive = property(lambda s: not s._m["dead"] and s._h["mob_lives"](s.id, s._m))
    placed = property(lambda s: s._m["own"], doc="True = a player put it there")
    def hurt(self, amount):
        if self.alive: self._h["mob_hurt"](self.id, self._m, float(amount))
    def remove(self):
        if self.alive: self._h["mob_remove"](self.id)

class World:
    def __init__(self, host): self._h = host
    info = property(lambda s: s._h["world_info"](), doc="dict: key, kind (overworld/nether/end), style, size, seed, adventure (None or its name)")
    players = property(lambda s: [Player(s._h, i) for i in s._h["players"]()])
    mobs = property(lambda s: [Mob(s._h, i, m) for i, m in s._h["mobs"]() if not m["dead"]])
    def inside(self, x, y, z): return self._h["inside"](x, y, z)
    def get(self, x, y, z): return self._h["get"](x, y, z)                     # -> (block number, variant)
    def set(self, x, y, z, block, variant=0):
        if not self.inside(x, y, z): return False
        self._h["set"](x, y, z, int(block), int(variant)); return True
    def drop(self, item, count, x, y, z): self._h["check_item"](item); self._h["drop"](item, int(count), (x, y, z))
    def spawn(self, mob, x, y, z):
        i = self._h["spawn"](mob, x, y, z); return next((m for m in self.mobs if m.id == i), None)

class Mod:
    """what a mod gets handed in setup(mod)"""
    def __init__(self, loader, id, info, path):
        self._l, self.id, self.info, self.path, self.world = loader, id, info, path, loader.world
        self._store_file = os.path.join(loader.save_dir, id + ".json"); self._saved = "{}"
        try:
            with open(self._store_file, encoding="utf-8") as fh: self.store = json.load(fh)
        except (OSError, ValueError): self.store = {}
        self._saved = json.dumps(self.store, sort_keys=True)
    def log(self, *a): self._l.log(f"   [{self.id}]", *a)
    def on(self, event, fn=None):
        """mod.on("mob_death", function)   or   @mod.on("mob_death") above the function"""
        if event not in EVENTS: raise ValueError(f"no event called {event!r}; there are: {', '.join(EVENTS)}")
        if fn is None: return lambda f: self.on(event, f)
        self._l.handlers.setdefault(event, []).append([self, fn, 0]); return fn
    def every(self, seconds, fn=None):
        """calls fn() again and again while a plate is open"""
        if fn is None: return lambda f: self.every(seconds, f)
        self._l.timers.append([self, fn, 0, max(0.05, float(seconds)), 0.0]); return fn
    def after(self, seconds, fn): self._l.once.append([time.time() + float(seconds), self, fn]); return fn
    def _save(self):
        t = json.dumps(self.store, sort_keys=True)
        if t == self._saved: return
        os.makedirs(os.path.dirname(self._store_file), exist_ok=True)
        with open(self._store_file + ".tmp", "w", encoding="utf-8") as fh: fh.write(json.dumps(self.store, indent=1))
        os.replace(self._store_file + ".tmp", self._store_file); self._saved = t

class Loader:
    def __init__(self, log=print, folder=MODS_DIR, save_dir=os.path.join(HERE, "saves", "mods")):
        self.log, self.folder, self.save_dir = log, folder, save_dir
        self.mods, self.handlers, self.timers, self.once, self.host, self.world = {}, {}, [], [], {}, None
        self._next = self._saved = 0.0; self._depth = 0
    # ---- loading
    def start(self, **host):
        self.host = host; self.world = World(host)
        names = sorted(d for d in os.listdir(self.folder) if os.path.isfile(os.path.join(self.folder, d, "mod.json"))) if os.path.isdir(self.folder) else []
        infos = {}
        for d in names:
            try:
                with open(os.path.join(self.folder, d, "mod.json"), encoding="utf-8") as fh: i = json.load(fh)
                if not re.fullmatch(r"[a-z0-9_]+", d): raise ValueError("folder name: only a-z, 0-9 and _")
                if i.get("api", 1) > API: raise ValueError(f"needs mod API {i['api']}, this server has {API}")
                if i.get("enabled", True): infos[d] = i
                else: self.log(f"   MOD {d}: switched off in its mod.json")
            except (OSError, ValueError, AttributeError) as e: self.log(f"   MOD {d} not loaded: {e}")
        waiting = list(infos)
        while waiting:                                                                    # a mod comes after the ones it needs
            ready = [d for d in waiting if all(n in self.mods for n in infos[d].get("needs", []))]
            if not ready:
                for d in waiting: self.log(f"   MOD {d} not loaded: it needs {', '.join(n for n in infos[d].get('needs', []) if n not in self.mods)}")
                break
            for d in ready: waiting.remove(d); self._load(d, infos[d])
        if self.mods: self.log(f"   MODS: {len(self.mods)} loaded ({', '.join(self.mods)})")
    def _load(self, d, info):
        path = os.path.join(self.folder, d); m = Mod(self, d, info, path); keep = {k: list(v) for k, v in self.handlers.items()}, list(self.timers), list(self.once)
        try:
            spec = importlib.util.spec_from_file_location(f"mce_mod_{d}", os.path.join(path, info.get("main", "main.py")))
            code = importlib.util.module_from_spec(spec); sys.modules[spec.name] = code; spec.loader.exec_module(code); code.setup(m)
            self.mods[d] = m; self.log(f"   MOD {d}: {info.get('name', d)} {info.get('version', '')}".rstrip())
        except Exception:
            self.handlers, self.timers, self.once = keep                                  # nothing of a half-loaded mod stays
            self.log(f"   MOD {d} not loaded:\n" + traceback.format_exc())
    # ---- running
    def _run(self, h, *a):
        mod, fn = h[0], h[1]; t = time.time()
        try: fn(*a)
        except Exception:
            h[2] += 1; self.log(f"   MOD {mod.id}: error in {getattr(fn, '__name__', fn)}\n" + traceback.format_exc())
            if h[2] >= MAX_ERRORS: self.log(f"   MOD {mod.id}: {getattr(fn, '__name__', fn)} failed {h[2]} times, switched off until the next start")
        t = time.time() - t
        if t > SLOW: self.log(f"   MOD {mod.id}: {getattr(fn, '__name__', fn)} took {t * 1000:.0f} ms, that holds up the game")
    def fire(self, name, **kw):
        """-> the event; the server looks at .cancelled and at the values a mod may have changed"""
        e = Event(name, world=self.world, **kw); hs = self.handlers.get(name)
        if not hs: return e
        if self._depth >= 4: self.log(f"   MODS: {name} caused itself over and over, stopped"); return e     # a mod breaking a block inside block_break...
        self._depth += 1
        try:
            for h in list(hs):
                if h[2] < MAX_ERRORS: self._run(h, e)
                if e.cancelled: break
        finally: self._depth -= 1
        return e
    def player(self, id=1): return Player(self.host, id)
    def mob(self, id, m): return Mob(self.host, id, m)
    def tick(self):
        now = time.time()
        if now < self._next or not self.mods: return
        self._next = now + 0.05
        for o in [o for o in self.once if o[0] <= now]: self.once.remove(o); self._run([o[1], o[2], 0])
        for t in self.timers:
            if t[2] < MAX_ERRORS and now >= t[4]: t[4] = now + t[3]; self._run(t)
        if now - self._saved > 5: self._saved = now; self.save()
    def save(self):
        for m in self.mods.values():
            try: m._save()
            except (OSError, TypeError, ValueError) as e: self.log(f"   MOD {m.id}: store not saved: {e!r}")
