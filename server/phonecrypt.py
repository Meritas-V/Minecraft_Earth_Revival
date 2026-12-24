"""The bit of the Python package "cryptography" that bedrock_server.py needs, for the phone (there is no such package there): P-384 keys in plain Python, AES from the OpenSSL that comes with Python.
Keys are new for every visit and only used between the game and our own server, so the plain Python maths does not have to be safe against timing tricks."""
import ctypes, ctypes.util, hashlib, os
P = 2 ** 384 - 2 ** 128 - 2 ** 96 + 2 ** 32 - 1
B = 0xb3312fa7e23ee7e4988e056be3f82d19181d9c6efe8141120314088f5013875ac656398d8a2ed19d2a85c8edd3ec2aef
N = 0xffffffffffffffffffffffffffffffffffffffffffffffffc7634d81f4372ddf581a0db248b0a77aecec196accc52973
G = (0xaa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b9859f741e082542a385502f25dbf55296c3a545e3872760ab7, 0x3617de4a96262c6f5d9e98bf9292dc29f8f41dbd289a147ce9da3113b5f0b8c00a60b1ce1d7e819d7a431d7c90ea0e5f)
HEAD = bytes.fromhex("3076301006072a8648ce3d020106052b81040022036200") + b"\4"                          # "this is a P-384 key", then x and y
def _double(p):
    x, y, z = p
    if not y or not z: return 0, 1, 0
    d = z * z % P; g = y * y % P; b = x * g % P; a = 3 * (x - d) * (x + d) % P; x3 = (a * a - 8 * b) % P
    return x3, (a * (4 * b - x3) - 8 * g * g) % P, ((y + z) ** 2 - g - d) % P
def _add(p, q):
    if not p[2]: return q
    if not q[2]: return p
    x1, y1, z1 = p; x2, y2, z2 = q; a, b = z1 * z1 % P, z2 * z2 % P; u1, u2, s1, s2 = x1 * b % P, x2 * a % P, y1 * z2 * b % P, y2 * z1 * a % P
    if u1 == u2: return _double(p) if s1 == s2 else (0, 1, 0)
    h, r = u2 - u1, s2 - s1; h2 = h * h % P; h3 = h * h2 % P; v = u1 * h2 % P; x3 = (r * r - h3 - 2 * v) % P
    return x3, (r * (v - x3) - s1 * h3) % P, h * z1 * z2 % P
def mul(k, p):
    r, q = (0, 1, 0), (*p, 1)
    for bit in bin(k)[2:]:
        r = _double(r)
        if bit == "1": r = _add(r, q)
    i = pow(r[2], -1, P); return r[0] * i * i % P, r[1] * i * i * i % P
class Key:
    def __init__(self): self.d = 1 + int.from_bytes(os.urandom(56), "big") % (N - 1); self.q = mul(self.d, G)
    def public(self): return HEAD + self.q[0].to_bytes(48, "big") + self.q[1].to_bytes(48, "big")
    def shared(self, der):
        if len(der) != 120 or der[:24] != HEAD: raise ValueError("not a P-384 key")
        x, y = int.from_bytes(der[24:72], "big"), int.from_bytes(der[72:], "big")
        if (y * y - x * x * x + 3 * x - B) % P: raise ValueError("this point is not on the curve")
        return mul(self.d, (x, y))[0].to_bytes(48, "big")
    def sign(self, msg):
        z = int.from_bytes(hashlib.sha384(msg).digest(), "big")
        while True:
            k = 1 + int.from_bytes(os.urandom(56), "big") % (N - 1); r = mul(k, G)[0] % N; s = pow(k, -1, N) * (z + r * self.d) % N
            if r and s: return r.to_bytes(48, "big") + s.to_bytes(48, "big")
_lib = None
def _ssl():
    global _lib
    if _lib: return _lib
    for n in ("libcrypto_python.so", ctypes.util.find_library("crypto") if not os.environ.get("EARTH_PHONE") else None, "libcrypto.so.3"):
        try: L = ctypes.CDLL(n) if n else None
        except OSError: L = None
        if L: break
    else: raise ImportError("no OpenSSL found")
    for f in ("EVP_CIPHER_CTX_new", "EVP_aes_256_cfb8", "EVP_aes_256_ctr"): getattr(L, f).restype = ctypes.c_void_p; getattr(L, f).argtypes = []
    L.EVP_CipherInit_ex.argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]; L.EVP_CipherUpdate.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_int]
    L.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]; L.EVP_CIPHER_CTX_free.restype = None; _lib = L; return L
class Aes:
    """goes on where the last call stopped, like the encryptor() of the package"""
    def __init__(self, key, iv, encrypt, ctr=False):
        self.L, self.c = _ssl(), None; self.c = self.L.EVP_CIPHER_CTX_new()
        if len(key) != 32 or len(iv) != 16 or not self.c or self.L.EVP_CipherInit_ex(self.c, self.L.EVP_aes_256_ctr() if ctr else self.L.EVP_aes_256_cfb8(), None, key, iv, int(encrypt)) != 1: raise ValueError("AES did not start")
    def update(self, b):
        b = bytes(b); out, n = ctypes.create_string_buffer(len(b) + 32), ctypes.c_int()
        if self.L.EVP_CipherUpdate(self.c, out, ctypes.byref(n), b, len(b)) != 1: raise ValueError("AES failed")
        return out.raw[:n.value]
    def __del__(self):
        if self.c: self.L.EVP_CIPHER_CTX_free(self.c)
