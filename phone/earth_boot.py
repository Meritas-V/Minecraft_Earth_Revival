"""Runs the server inside the app. Started by native\\phone_server.c as  libearthpy.so -S -m earth_boot  and reads itself straight out of the .apk.
  no word    the keeper: puts the server's files in place, starts the two programs, starts one again if it stops, ends everything when the game is gone
  web        mock_server.py          plate      bedrock_server.py
Folders on the phone (H = /data/data/com.mojang.minecraftearth/files/earth, looks like the one on the PC):
  H/MinecraftEarth_local/server      code from the .apk and all saves       H/Recompiled/data     packets.json
  /sdcard/Android/data/com.mojang.minecraftearth/files/earth_in     anything in here is copied over the server folder at the start (new code, saves), then the folder gets a new name
  .../files/earth_saves.zip          a copy of all saves, made at every start"""
import sys
LIB, APK, HOME, EXT = (__import__("posix").environ.get(k, b"").decode() for k in (b"EARTH_LIB", b"MCE_APK", b"EARTH_HOME", b"EARTH_EXT"))
class Finder:
    """Python's modules written in C lie next to the starter as libpy_<name>.so"""
    @staticmethod
    def find_spec(name, path=None, target=None):
        import _frozen_importlib_external as e, _frozen_importlib as f, posix
        if "." in name: return None
        p = f"{LIB}/libpy_{name}.so"
        try: posix.stat(p)
        except OSError: return None
        return f.spec_from_loader(name, e.ExtensionFileLoader(name, p), origin=p)
sys.meta_path.insert(0, Finder)
import os, time
SERVER = HOME + "/MinecraftEarth_local/server"
STATE = ("player_save.json", "player_state.json", "plates.json", "active_plate.json", "adventure.json", "challenges.json", "stats_web.json", "stats_plate.json", "store.json", "tappables.json", "journal.json", "activity.jsonl", "logs/rid_map.json")
STATE_DIRS = ("saves", "mapdata")
def say(*a): print(time.strftime("%H:%M:%S"), "[phone]", *a, flush=True)
def is_state(rel): return rel in STATE or rel.split("/")[0] in STATE_DIRS
def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "wb") as f: f.write(data)
    os.replace(path + ".new", path)
def install():
    import zipfile
    t = time.time(); mark, now = HOME + "/version.txt", "%d %d" % (os.stat(APK).st_mtime_ns, os.stat(APK).st_size)
    try: old = open(mark).read()
    except OSError: old = ""
    if old != now:
        n = kept = 0
        with zipfile.ZipFile(APK) as z:
            for i in z.infolist():
                if i.filename.startswith("assets/earth/files/"): rel = i.filename[19:]
                else: continue
                dst = f"{HOME}/{rel}"; s = rel.removeprefix("MinecraftEarth_local/server/")
                if s != rel and is_state(s) and os.path.exists(dst): kept += 1; continue           # what was played on the phone stays
                put(dst, z.read(i)); n += 1
        put(mark, now.encode()); say(f"new version of the app: {n} files put in place, {kept} saves kept, {time.time() - t:.1f} s")
    if EXT and os.path.isdir(EXT + "/earth_in"):
        n = 0
        for d, _, fs in os.walk(EXT + "/earth_in"):
            for f in fs:
                p = os.path.join(d, f)
                with open(p, "rb") as h: put(os.path.join(SERVER, os.path.relpath(p, EXT + "/earth_in")), h.read())
                n += 1
        try: os.rename(EXT + "/earth_in", EXT + "/earth_in_done_" + time.strftime("%m%d_%H%M%S"))
        except OSError as e: say("earth_in cannot be renamed:", e)
        say(f"earth_in: {n} files copied")
    for d in ("logs", "saves"): os.makedirs(SERVER + "/" + d, exist_ok=True)
def keep_copy():
    """all saves as one file in a folder that can be reached with a cable"""
    if not EXT: return
    import zipfile
    try:
        os.makedirs(EXT, exist_ok=True)
        with zipfile.ZipFile(EXT + "/earth_saves.tmp", "w", zipfile.ZIP_DEFLATED) as z:
            for d, _, fs in os.walk(SERVER):
                for f in fs:
                    p = os.path.join(d, f); rel = os.path.relpath(p, SERVER)
                    if is_state(rel) and not rel.startswith("mapdata") and not rel.endswith((".tmp", ".new")): z.write(p, rel)
        os.replace(EXT + "/earth_saves.tmp", EXT + "/earth_saves.zip")
    except OSError as e: say("no copy of the saves:", e)
def certificates():
    """https needs to know whom to trust: Android's own list, as one file"""
    out = HOME + "/trusted.pem"
    for d in ("/apex/com.android.conscrypt/cacerts", "/system/etc/security/cacerts"):
        try: names = sorted(os.listdir(d))
        except OSError: continue
        if not names: continue
        if os.path.exists(out) and time.time() - os.path.getmtime(out) < 30 * 86400: break
        text = b""
        for n in names:
            with open(d + "/" + n, "rb") as f: t = f.read()
            a, b = t.find(b"-----BEGIN CERTIFICATE-----"), t.find(b"-----END CERTIFICATE-----")
            if 0 <= a < b: text += t[a:b + 25] + b"\n"
        put(out, text); break
    return out if os.path.exists(out) else None
def log_to(name):
    p = f"{SERVER}/logs/{name}"
    try: os.replace(p, p.replace(".txt", "_before.txt"))
    except OSError: pass
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_APPEND, 0o600); os.dup2(fd, 1); os.dup2(fd, 2); os.close(fd)
def run(name):
    """like  python name.py  , but the translated code is kept (Python only does that for imported files)"""
    import marshal, types
    p = f"{SERVER}/{name}.py"; st = os.stat(p); key = b"%d %d %s\n" % (st.st_mtime_ns, st.st_size, sys.version.encode().replace(b"\n", b" ")); c = f"{SERVER}/__pycache__/{name}.main"; code = None
    try:
        with open(c, "rb") as f: code = marshal.load(f) if f.readline() == key else None
    except (OSError, ValueError, EOFError): pass
    if code is None:
        with open(p, "rb") as f: code = compile(f.read(), p, "exec")
        try: put(c, key + marshal.dumps(code))
        except OSError: pass
    m = types.ModuleType("__main__"); m.__file__ = p; m.__builtins__ = __builtins__; sys.modules["__main__"] = m; sys.argv = [p]; sys.path.insert(0, SERVER); os.chdir(SERVER)
    if name == "bedrock_server":
        import signal
        def bye(*_):                                         # the game is gone: last changes on the disk, then out
            try: m.WORLD.flush_edits(); m.MOBS.reset()
            except Exception: pass
            try: sys.modules["stats"].flush()
            except Exception: pass
            os._exit(0)
        signal.signal(signal.SIGTERM, bye)
    exec(code, m.__dict__)
def keeper():
    import select, signal
    os.makedirs(SERVER + "/logs", exist_ok=True)
    try: os.replace(SERVER + "/logs/place_last.txt", SERVER + "/logs/place_before.txt")       # written by native\\place_plate.c
    except OSError: pass
    log_to("phone_last.txt"); t0 = time.time(); say("Python", sys.version.split()[0], "on", os.uname().machine)
    try: install()
    except Exception as e: say("putting the files in place failed:", repr(e))
    env = dict(os.environ); c = certificates()
    if c: env["SSL_CERT_FILE"] = c
    exe = LIB + "/libearthpy.so"; live, fails = {}, {}
    fds = [int(x.split(":")[1]) for x in os.environ.get("EARTH_FDS", "").split(",") if x]
    for f in fds: os.set_inheritable(f, True)
    alive = int(os.environ["EARTH_ALIVE"]); os.set_inheritable(alive, False)
    def start(what):
        pid = os.fork()                                      # os.posix_spawn does not exist in Python for Android
        if not pid:
            try: os.execve(exe, [exe, "-S", "-m", "earth_boot", what], env)
            finally: os._exit(127)
        live[pid] = (what, time.time())
    start("web"); start("plate"); say(f"both programs started after {time.time() - t0:.1f} s"); keep_copy()
    while True:
        if select.select([alive], [], [], 1)[0] and not os.read(alive, 1): break       # the other end is in the game: closed = game gone
        while live:
            try: pid, st = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError: break
            if not pid: break
            what, since = live.pop(pid); fails[what] = fails.get(what, 0) + 1 if time.time() - since < 20 else 0
            say(f"{what} stopped ({os.waitstatus_to_exitcode(st)}), " + ("starting it again" if fails[what] < 5 else "gave up, see its log"))
            if fails[what] < 5: time.sleep(.5); start(what)
    say("the game is gone, saving and stopping")
    for p in live: os.kill(p, signal.SIGTERM)
    end = time.time() + 3
    while live and time.time() < end:
        for p in list(live):
            if os.waitpid(p, os.WNOHANG)[0]: del live[p]
        time.sleep(.05)
    for p in live: os.kill(p, signal.SIGKILL)
if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "web": log_to("web_last.txt"); run("mock_server")
    elif what == "plate": log_to("plate_last.txt"); run("bedrock_server")
    else: keeper()
