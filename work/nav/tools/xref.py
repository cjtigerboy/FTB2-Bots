"""Find code references (lui+addiu/ori/load pairs) to data addresses in the PRX. Builds a cached JSON index."""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from prx import Prx, BASE  # noqa: E402

CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scratch", "xref.json")


def build(p):
    img = p.img
    n = p.text_end // 4
    words = struct.unpack_from("<%dI" % n, img, 0)
    idx = {}
    regs = {}
    for i, w in enumerate(words):
        op = w >> 26
        rs = (w >> 21) & 31
        rt = (w >> 16) & 31
        imm = w & 0xffff
        if op == 0x0f:  # lui
            regs[rt] = (imm << 16, i)
        elif op in (0x09, 0x0d) or 0x20 <= op <= 0x3f:  # addiu, ori, loads/stores
            if rs in regs and i - regs[rs][1] < 12:
                hi = regs[rs][0]
                t = (hi + (imm - 0x10000 if (imm & 0x8000 and op != 0x0d) else imm)) & 0xffffffff
                if op == 0x0d:
                    t = hi | imm
                idx.setdefault(t + BASE, []).append(i * 4 + BASE)
                if op in (0x09, 0x0d) and rt == rs:
                    del regs[rs]
        if op == 0 and (w & 0x3f) == 8 and rs == 31:  # jr ra: reset state after delay slot
            pass
    return idx


def load():
    if os.path.exists(CACHE):
        with open(CACHE, encoding="utf-8") as fh:
            raw = json.load(fh)
        return {int(k): v for k, v in raw.items()}
    idx = build(Prx())
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, "w", encoding="utf-8") as fh:
        json.dump({str(k): v for k, v in idx.items()}, fh)
    return idx


if __name__ == "__main__":
    idx = load()
    for a in sys.argv[1:]:
        a = int(a, 16)
        for d in range(0, 4):
            if a + d in idx:
                print(hex(a + d), [hex(x) for x in idx[a + d]])
