#!/usr/bin/env python3
"""Compile our code to ..\\patch\\own\\libearth.so. Needs: pip install ziglang   (a C/C++ compiler as a Python package, no Android NDK)
Every .c / .cpp file in this folder is included."""
import subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "patch" / "own" / "libearth.so"
SYSTEM = {"liblog.so": ["__android_log_vprint"], "libdl.so": ["dl_iterate_phdr"],                       # empty stand-ins, the phone has the real ones
          "libc.so": ["mprotect", "mmap", "munmap", "open", "read", "close", "__system_property_get", "write", "pwrite", "opendir", "readdir", "closedir", "socket", "connect", "setsockopt", "pthread_create", "pthread_detach", "clock_gettime", "access", "bind", "listen", "fork", "execve", "pipe2", "fcntl", "usleep", "_exit"]}
T = [sys.executable, "-m", "ziglang", "cc", "-target", "aarch64-linux-android"]
def run(*a): subprocess.run([*T, *map(str, a)], check=True)
OUT.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as t:
    libs = []
    for so, names in SYSTEM.items():
        c = Path(t) / (so + ".c"); c.write_text("".join(f"void {n}(void){{}}\n" for n in names)); p = Path(t) / so
        run("-shared", "-nostdlib", "-fno-builtin", "-w", f"-Wl,-soname,{so}", "-o", p, c); libs.append(p)
    src = sorted(HERE.glob("*.c")) + sorted(HERE.glob("*.cpp"))
    run("-O2", "-Wall", "-Wextra", "-fPIC", "-shared", "-nostdlib", "-fno-exceptions", "-fno-rtti", "-fvisibility=hidden", "-fno-builtin", "-Wl,-z,defs", "-Wl,--no-gc-sections", "-fno-sanitize=all", "-Wno-unused-command-line-argument",
        "-Wl,-soname,libearth.so", "-Wl,-z,max-page-size=16384", "-s", "-o", OUT, *src, *libs)
print("built", OUT, OUT.stat().st_size, "bytes from", ", ".join(p.name for p in src))
