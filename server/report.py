"""The page  http://127.0.0.1:8081/log  on the phone: everything about the last tries to open a plate as one text, for friends without a cable.
Nothing about the place on the map, the account or the name goes in: lines that could hold it are left out."""
import os, re, subprocess, time
HERE = os.path.dirname(os.path.abspath(__file__)); LOGS = os.path.join(HERE, "logs")
PROPS = ("ro.product.manufacturer", "ro.product.model", "ro.build.version.release", "ro.soc.manufacturer", "ro.soc.model", "ro.board.platform", "ro.hardware.egl", "ro.hardware.vulkan", "ro.opengles.version")
PRIVATE = re.compile(r"latitud|longitud|\blat\b|\blon\b|\blng\b|coordinat|location|gps|\btile|geo|nickname|displayname|username|login|token|ticket|serial|android_?id|deviceid|account|email|skin|joins|left the plate|guest", re.I)
def run(*a, secs=6):
    try: return subprocess.run(a, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=secs).stdout.decode("utf-8", "replace")
    except Exception as e: return f"({a[0]}: {e!r})"
NOISE = re.compile(r"Stalled the main thread|Converted texture|Couldn't find a material variant|InsetsController|BLASTBuffer|ImeTracker|Crete Controller|\):\s*$")
def clean(lines):
    out, was, n = [], None, 0
    for l in lines:
        l = l.rstrip()[:400]
        if not l.strip() or PRIVATE.search(l) or NOISE.search(l): continue
        k = re.sub(r"^\[ *[\d.]+\]", "", l)                      # the same line again and again: once, with a count
        if k == was: n += 1; continue
        if n: out.append(f"   (the same {n} more times)")
        out.append(l); was, n = k, 0
    if n: out.append(f"   (the same {n} more times)")
    return out
def part(title, name, head=0, tail=0, drop=None):
    try:
        with open(os.path.join(LOGS, name), encoding="utf-8", errors="replace") as f: ls = clean(l for l in f if not (drop and drop.search(l)))
    except OSError: return f"\n===== {title}: no such file ({name}) =====\n"
    n = len(ls)
    if n > head + tail: ls = ls[:head] + [f"   ... {n - head - tail} lines left out ..."] + (ls[-tail:] if tail else [])
    return f"\n===== {title} ({name}, {n} lines) =====\n" + "\n".join(ls) + "\n"
def packs():
    """the downloaded pack has all pictures of the blocks. Not installed = plates and the grey board stay invisible"""
    import json
    d = os.path.join(os.environ.get("HOME", ""), "premium_cache", "resource_packs"); ls = []
    try:
        for n in sorted(os.listdir(d)):
            try:
                with open(os.path.join(d, n, "manifest.json"), encoding="utf-8") as f: v = ".".join(map(str, json.load(f)["header"]["version"]))
            except (OSError, ValueError, KeyError): v = "no readable manifest"
            ls.append(f"{v}, {sum(len(f) for _, _, f in os.walk(os.path.join(d, n)))} files")
    except OSError as e: ls = [f"folder not there ({e.strerror})"]
    try:
        with open(os.path.join(HERE, "responses", "genoasvc", "GET_api_v1.1_resourcepacks_2020.1217.02_default.json"), encoding="utf-8") as f: want = json.load(f)["result"][0]["resourcePackVersion"]
    except (OSError, ValueError, KeyError): want = "?"
    return f"\nblock pictures (resource pack): the server has {want}, installed on this phone: {' | '.join(ls) or 'NONE'}\n"
def text():
    out = "Minecraft Earth report, " + time.strftime("%Y-%m-%d %H:%M:%S") + " phone time, " + time.strftime("%H:%M:%S", time.gmtime()) + " world time (used in 'placing')\n"
    if os.environ.get("EARTH_PHONE"): out += "\n".join(f"{p[3:]}: {run('/system/bin/getprop', p, secs=2).strip()}" for p in PROPS) + "\n"
    out += packs()
    moves = re.compile(r"game packet 0x(13|89|8c)\b|ACK from client|checksum OK|client key|Deprecat|modes\.C|>> send packet 0x(3a|6f|12|89)\b")
    for when, end in (("this start", "_last"), ("the start before", "_last_before")):
        out += part("placing, " + when, "place_last.txt" if end == "_last" else "place_before.txt", 40, 260)
        out += part("plate server, " + when, f"plate{end}.txt", 120, 160, moves)
        out += part("phone, " + when, f"phone{end}.txt", 30, 30)
    if os.environ.get("EARTH_PHONE"):
        ls = clean(l for l in run("/system/bin/logcat", "-d", "-v", "time", "-t", "6000").splitlines() if re.search(r"Minecraft|Earth|mce|GL|Adreno|mali|shader|ARCore|native|DEBUG|FATAL", l, re.I))
        bad = [l for l in ls if re.search(r"copying pack|copy dir|import|resource.?pack|shader|compile|link|GL_|EGL|OpenGL|renderer|texture|material|out of memory|fatal", l, re.I)]
        out += f"\n===== the game's own messages about drawing ({len(bad)}) =====\n" + "\n".join(bad[:60] + (["..."] if len(bad) > 200 else []) + bad[60:][-140:]) + "\n"
        out += f"\n===== the game's own messages, newest ({len(ls)}) =====\n" + "\n".join(ls[-350:]) + "\n"
    return out
PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Minecraft Earth log</title>
<style>body{font:16px sans-serif;margin:16px;background:#1d1f21;color:#eee}button,a.b{display:block;width:100%;box-sizing:border-box;margin:10px 0;padding:16px;font-size:18px;text-align:center;background:#3c8527;color:#fff;border:0;border-radius:6px;text-decoration:none}textarea{width:100%;height:55vh;box-sizing:border-box;font:11px monospace;background:#111;color:#ccc}</style>
<h2>Minecraft Earth log</h2><p>Copy it or save it as a file, then send it to the friend you got the app from. It has your phone's model in it, but no name and no place on the map.</p>
<button onclick="var t=document.getElementById('t');t.focus();t.select();t.setSelectionRange(0,t.value.length);document.execCommand('copy');this.textContent='Copied'">Copy everything</button>
<a class=b id=s download="earth_log.txt">Save as a file</a><textarea id=t readonly>%s</textarea>
<script>document.getElementById('s').href=URL.createObjectURL(new Blob([document.getElementById('t').value],{type:'text/plain'}))</script>"""
def page():
    import html
    return (PAGE.replace("%s", html.escape(text()), 1)).encode("utf-8", "replace")
if __name__ == "__main__": print(text())
