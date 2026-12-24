"""Gets Python for Android from python.org and makes the two things patch_apk.py --with-server puts into the app:
  runtime\\libs\\*.so       Python itself, its modules written in C, OpenSSL, and our small starter (launcher.c)
  runtime\\stdlib.zip      the modules written in Python, already translated (.pyc) so it starts faster
Run once:  python phone\\get_python.py     Needs Python 3.14 on this PC (the .pyc must be from the same version) and: pip install ziglang"""
import hashlib, io, py_compile, subprocess, sys, tarfile, tempfile, urllib.request, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; OUT = HERE / "runtime"; CACHE = HERE / "python-android.tar.gz"
URL = "https://www.python.org/ftp/python/3.14.3/python-3.14.3-aarch64-linux-android.tar.gz"
SHA = "90bc78465ac0fef8493e21da2906434e1e596f5a8d1fc188e3c3611b34850c35"
MODULES = """_bisect _blake2 _bz2 _csv _ctypes _decimal _hashlib _heapq _hmac _json _lzma _md5 _pickle _posixsubprocess _queue _random _sha1 _sha2 _sha3 _socket _ssl _statistics _struct _zoneinfo _zstd array binascii fcntl math mmap resource select unicodedata zlib""".split()
SKIP = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "pydoc_data", "lib-dynload", "__pycache__", "sqlite3", "venv", "unittest", "curses", "dbm", "wsgiref", "xmlrpc", "site-packages", "__phello__", "pathlib/__pycache__"}
def main():
    if sys.version_info[:2] != (3, 14): sys.exit(f"this needs Python 3.14, you have {sys.version.split()[0]}")
    if not CACHE.exists() or hashlib.sha256(CACHE.read_bytes()).hexdigest() != SHA:
        print("downloading", URL); CACHE.write_bytes(urllib.request.urlopen(URL, timeout=300).read())
        if hashlib.sha256(CACHE.read_bytes()).hexdigest() != SHA: sys.exit("the download is not the file it should be")
    libs = OUT / "libs"; libs.mkdir(parents=True, exist_ok=True)
    with tarfile.open(CACHE) as t, tempfile.TemporaryDirectory() as tmp:
        files = {m.name.lstrip("./"): m for m in t.getmembers() if m.isfile() or m.issym()}
        def read(n):
            m = files[n]
            return t.extractfile(m).read()
        for n in ("libpython3.14.so", "libcrypto_python.so", "libssl_python.so"): (libs / n).write_bytes(read("prefix/lib/" + n))
        for m in MODULES: (libs / f"libpy_{m}.so").write_bytes(read(f"prefix/lib/python3.14/lib-dynload/{m}.cpython-314-aarch64-linux-android.so"))
        n = 0
        with zipfile.ZipFile(OUT / "stdlib.zip", "w", zipfile.ZIP_STORED) as z:
            for name in sorted(files):
                rel = name.removeprefix("prefix/lib/python3.14/")
                if rel == name or not rel.endswith(".py") or set(rel.split("/")) & SKIP or rel.split("/")[0].startswith("config-"): continue
                src = Path(tmp) / "x.py"; src.write_bytes(read(name)); dst = Path(tmp) / "x.pyc"
                py_compile.compile(str(src), str(dst), dfile="<python>/" + rel, doraise=True, optimize=0, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
                z.writestr(zipfile.ZipInfo(rel + "c", (2026, 1, 1, 0, 0, 0)), dst.read_bytes()); n += 1
        # our starter, linked against the real libpython; the phone's own C library is only named (empty stand-in)
        c = Path(tmp) / "c.c"; c.write_text("void __libc_init(void){} void exit(int a){(void)a;for(;;);}")
        T = [sys.executable, "-m", "ziglang", "cc", "-target", "aarch64-linux-android"]; W = ["-w", "-fno-sanitize=all", "-nostdlib", "-fno-builtin"]
        subprocess.run([*T, *W, "-shared", "-Wl,-soname,libc.so", "-o", str(Path(tmp) / "libc.so"), str(c)], check=True)
        subprocess.run([*T, *W, "-O2", "-fPIE", "-pie", "-s", "-Wl,-e,_start", "-Wl,--dynamic-linker=/system/bin/linker64", "-Wl,-z,max-page-size=16384", "-Wl,--allow-shlib-undefined", "-o", str(libs / "libearthpy.so"),
                        str(HERE / "launcher.c"), str(HERE / "start.S"), str(Path(tmp) / "libc.so"), str(libs / "libpython3.14.so")], check=True)
    print(f"ready: {len(list(libs.glob('*.so')))} libraries, {sum(p.stat().st_size for p in libs.glob('*.so')) / 1e6:.1f} MB, and {n} Python modules, {(OUT / 'stdlib.zip').stat().st_size / 1e6:.1f} MB")
if __name__ == "__main__": main()
