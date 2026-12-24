"""Makes the pictures (3D previews) of all plates and store offers now, on the PC, so the phone finds them ready. Called by patch_apk.py --with-server."""
import os, sys, time
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server")); sys.path.insert(0, os.getcwd())
import buildplates, store
t = time.time(); buildplates.handle("GET", "/api/v1.1/buildplates"); n = 0
d = store.load() if hasattr(store, "load") else None
for i, o in (d or {}).get("offers", {}).items(): store.info(d, {"id": i}); n += 1
print(f"  previews: {len(os.listdir('previews'))} kept, {n} of them from the store, {time.time() - t:.0f} s")
