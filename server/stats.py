"""Counts what the player does: "get:cobblestone", "place:dirt", "kill:zombie", "craft:stick", "eat:apple"... The challenges and the journal read these numbers.
Each server program writes only its own file (stats_web.json, stats_plate.json), everybody reads both, so they never overwrite each other.
An entry is [how many, first time, last time]. Things done in an adventure count twice: get:bone and adv_get:bone. "place:*" = every block."""
import json, os, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
WHO = "plate" if "bedrock" in os.path.basename(sys.argv[0] or "") else "web"
_mine, _dirty, _lock, _cache = None, False, threading.RLock(), {}
def _file(who): return os.path.join(HERE, f"stats_{who}.json")
def _read(who):
    try:
        t = os.path.getmtime(_file(who))
        if _cache.get(who, (None,))[0] != t:
            with open(_file(who), encoding="utf-8") as fh: _cache[who] = (t, json.load(fh))
        return _cache[who][1]
    except (OSError, ValueError): return _cache.get(who, (0, {}))[1]
def _own():
    global _mine
    if _mine is None: _mine = dict(_read(WHO))
    return _mine
def add(kind, key, n=1, adventure=False):
    global _dirty
    if n <= 0: return
    with _lock:
        d = _own(); now = int(time.time())
        for k in [f"{kind}:{key}", f"{kind}:*"] + ([f"adv_{kind}:{key}", f"adv_{kind}:*"] if adventure else []):
            e = d.setdefault(k, [0, now, now]); e[0] += int(n); e[2] = now
        _dirty = True
    if WHO == "web": flush()
def flush():
    global _dirty
    with _lock:
        if not _dirty: return
        with open(_file(WHO) + ".tmp", "w", encoding="utf-8") as fh: json.dump(_own(), fh, indent=0)
        os.replace(_file(WHO) + ".tmp", _file(WHO)); _dirty = False
def all():
    """both files added up"""
    out = {}
    with _lock: parts = [dict(_own()) if w == WHO else _read(w) for w in ("web", "plate")]
    for p in parts:
        for k, (n, a, b) in p.items():
            o = out.get(k); out[k] = [n, a, b] if not o else [o[0] + n, min(o[1], a), max(o[2], b)]
    return out
def total(keys, table=None):
    t = table if table is not None else all(); return sum(t[k][0] for k in keys if k in t)
