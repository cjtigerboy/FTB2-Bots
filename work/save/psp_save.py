"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

PSP savedata cipher and hashes for hash mode 5 (a save written with a game key), pure Python.

A save file is a 16-byte header followed by the data XORed with a key stream. The stream comes from
the header, the game key and console savedata keys. PARAM.SFO keeps a hash of the file in
SAVEDATA_FILE_LIST (13-byte name, then 16 bytes) and hashes of itself in SAVEDATA_PARAMS.

Console savedata keys are NOT bundled in this repository. Supply your own 16-byte hex keys via
environment variables (PSP_SAVE_KEY16, PSP_SAVE_KEY18, PSP_SAVE_KEY100, PSP_SAVE_HASH19BC,
PSP_SAVE_KEY19CC, PSP_SAVE_KEY19DC, PSP_SAVE_KEY03) or via work/save/psp_keys.json (see
work/save/psp_keys.example.json; override path with PSP_SAVE_KEYS_FILE or keys=...).
"""
import json
import os
import struct

DEFAULT_KEYS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "psp_keys.json")
KEY_NAMES = ("KEY16", "KEY18", "KEY100", "HASH19BC", "KEY19CC", "KEY19DC", "KEY03")
EXPANDED_KEYS = {"KEY16", "KEY18", "KEY100", "KEY03"}


# --- AES-128 (tables built at import) ---
def _tables():
    sbox = [0] * 256
    p = q = 1
    while True:
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= q << 1; q ^= q << 2; q ^= q << 4; q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ ((q << 1 | q >> 7) & 0xFF) ^ ((q << 2 | q >> 6) & 0xFF) ^ ((q << 3 | q >> 5) & 0xFF) ^ ((q << 4 | q >> 4) & 0xFF)
        sbox[p] = x ^ 0x63
        if p == 1:
            break
    sbox[0] = 0x63
    inv = [0] * 256
    for i, v in enumerate(sbox):
        inv[v] = i
    return sbox, inv


SBOX, INV = _tables()


def _xt(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xt(a)
        b >>= 1
    return r


M2 = [_mul(i, 2) for i in range(256)]; M3 = [_mul(i, 3) for i in range(256)]
M9 = [_mul(i, 9) for i in range(256)]; M11 = [_mul(i, 11) for i in range(256)]
M13 = [_mul(i, 13) for i in range(256)]; M14 = [_mul(i, 14) for i in range(256)]


def expand(key):
    w = list(key)
    rcon = 1
    for i in range(16, 176, 4):
        t = w[i - 4:i]
        if i % 16 == 0:
            t = [SBOX[t[1]] ^ rcon, SBOX[t[2]], SBOX[t[3]], SBOX[t[0]]]
            rcon = _xt(rcon)
        w += [w[i - 16 + j] ^ t[j] for j in range(4)]
    return [w[i:i + 16] for i in range(0, 176, 16)]


def enc_block(rk, b):
    s = [b[i] ^ rk[0][i] for i in range(16)]
    for r in range(1, 11):
        s = [SBOX[s[(i + 4 * (i % 4)) % 16]] for i in range(16)]
        if r < 10:
            t = []
            for c in range(0, 16, 4):
                a0, a1, a2, a3 = s[c:c + 4]
                t += [M2[a0] ^ M3[a1] ^ a2 ^ a3, a0 ^ M2[a1] ^ M3[a2] ^ a3,
                      a0 ^ a1 ^ M2[a2] ^ M3[a3], M3[a0] ^ a1 ^ a2 ^ M2[a3]]
            s = t
        s = [s[i] ^ rk[r][i] for i in range(16)]
    return bytes(s)


def dec_block(rk, b):
    s = [b[i] ^ rk[10][i] for i in range(16)]
    for r in range(9, -1, -1):
        s = [INV[s[(i - 4 * (i % 4)) % 16]] for i in range(16)]
        s = [s[i] ^ rk[r][i] for i in range(16)]
        if r > 0:
            t = []
            for c in range(0, 16, 4):
                a0, a1, a2, a3 = s[c:c + 4]
                t += [M14[a0] ^ M11[a1] ^ M13[a2] ^ M9[a3], M9[a0] ^ M14[a1] ^ M11[a2] ^ M13[a3],
                      M13[a0] ^ M9[a1] ^ M14[a2] ^ M11[a3], M11[a0] ^ M13[a1] ^ M9[a2] ^ M14[a3]]
            s = t
    return bytes(s)


# NIST FIPS-197 Appendix B test vector
assert enc_block(expand(bytes(range(16))), bytes.fromhex("00112233445566778899aabbccddeeff")).hex() == "69c4e0d86a7b0430d8cdb78070b4c55a"
assert dec_block(expand(bytes(range(16))), bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")).hex() == "00112233445566778899aabbccddeeff"


def _parse_hex16(val, label):
    try:
        raw = bytes.fromhex(str(val).strip())
    except ValueError as exc:
        raise RuntimeError("%s must be 32 hex characters (16 bytes)" % label) from exc
    if len(raw) != 16:
        raise RuntimeError("%s must be 32 hex characters (16 bytes), got %d bytes" % (label, len(raw)))
    return raw


def load_keys(path=None):
    """Load PSP savedata console keys from env vars or a user-supplied JSON file."""
    cfg = {}
    keys_path = path or os.environ.get("PSP_SAVE_KEYS_FILE") or DEFAULT_KEYS_FILE
    if keys_path and os.path.exists(keys_path):
        with open(keys_path, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise RuntimeError("PSP key file must be a JSON object: %s" % keys_path)
        cfg.update(data)
    out = {}
    missing = []
    for name in KEY_NAMES:
        raw_val = os.environ.get("PSP_SAVE_" + name) or cfg.get(name) or cfg.get(name.lower())
        if not raw_val:
            missing.append(name)
            continue
        raw = _parse_hex16(raw_val, name)
        out[name] = expand(raw) if name in EXPANDED_KEYS else raw
    if missing:
        raise RuntimeError(
            "Missing PSP savedata console keys (%s). Copy work/save/psp_keys.example.json to "
            "work/save/psp_keys.json and fill in your own keys, or set PSP_SAVE_<KEY> env vars."
            % ", ".join(missing)
        )
    return out


def _resolve_keys(keys):
    if keys is None:
        return load_keys()
    return keys


def xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def _stream(header, gamekey, nblocks, keys):
    seed = xor(dec_block(keys["KEY18"], xor(xor(header, gamekey), keys["KEY19DC"])), keys["KEY19CC"])[:12]
    prev = bytes(16)
    out = bytearray()
    for i in range(1, nblocks + 1):
        ctr = seed + struct.pack("<I", i)
        out += xor(dec_block(keys["KEY100"], ctr), prev)
        prev = ctr
    return bytes(out)


def decrypt(blob, gamekey, keys=None):
    k = _resolve_keys(keys)
    header, body = blob[:16], blob[16:]
    n = (len(body) + 15) // 16
    return xor(body, _stream(header, gamekey, n, k))


def encrypt(plain, gamekey, rnd, keys=None):
    """rnd: 16 random bytes (the PSP takes them from its generator). Returns header + body."""
    k = _resolve_keys(keys)
    header = xor(enc_block(keys["KEY18"], xor(rnd, k["KEY19CC"])), k["KEY19DC"])
    return header + xor(plain, _stream(header, gamekey, (len(plain) + 15) // 16, k))


def _dbl(b):
    v = int.from_bytes(b, "big") << 1
    if v >> 128:
        v = (v & ((1 << 128) - 1)) ^ 0x87
    return v.to_bytes(16, "big")


def file_hash(blob, gamekey, keys=None):
    """Hash stored in PARAM.SFO SAVEDATA_FILE_LIST for a mode 5 file."""
    k = _resolve_keys(keys)
    data = blob + bytes(-len(blob) % 16)
    res = bytes(16)
    for i in range(0, len(data) - 16, 16):
        res = enc_block(k["KEY16"], xor(data[i:i + 16], res))
    k1 = _dbl(enc_block(k["KEY16"], bytes(16)))
    res = enc_block(k["KEY16"], xor(xor(data[-16:], k1), res))
    res = xor(res, k["HASH19BC"])
    return enc_block(k["KEY16"], xor(res, gamekey))


def _cmac(data, rk):
    data = data + bytes(-len(data) % 16)
    res = bytes(16)
    for i in range(0, len(data) - 16, 16):
        res = enc_block(rk, xor(data[i:i + 16], res))
    k1 = _dbl(enc_block(rk, bytes(16)))
    return enc_block(rk, xor(xor(data[-16:], k1), res))


def sfo_hashes(sfo, params_off, keys=None):
    """Fill the SAVEDATA_PARAMS block the way the emulator writes it for a mode 5 save."""
    k = _resolve_keys(keys)
    s = bytearray(sfo)
    s[params_off:params_off + 128] = bytes(128)
    s[params_off + 0x20:params_off + 0x30] = b"\x01" * 16    # console-bound hash: not computable off a PSP
    s[params_off] = 0x41
    s[params_off + 0x70:params_off + 0x80] = xor(_cmac(bytes(s), k["KEY16"]), k["HASH19BC"])
    s[params_off + 0x10:params_off + 0x20] = _cmac(bytes(s), k["KEY03"])
    return bytes(s)
