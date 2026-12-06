"""Raw view of one record of the WEAP chunk: weapdump.py <vec header offset hex> <index>"""
import struct
import sys

d = open(sys.argv[1], "rb").read()
u = lambda o: struct.unpack_from("<I", d, o)[0]
off = int(sys.argv[2], 16)
b, e = u(off), u(off + 4)
ptrs = [u(o) for o in range(b, e, 4)]
ends = sorted(ptrs) + [b if b > max(ptrs) else max(ptrs) + 0x400]
for idx in sys.argv[3:]:
    p = ptrs[int(idx)]
    end = min(x for x in ends if x > p)
    print("record %s at 0x%x size %d" % (idx, p, end - p))
    for o in range(p, end, 4):
        v = u(o)
        f = struct.unpack_from("<f", d, o)[0]
        s = d[o:o + 4]
        txt = "".join(chr(c) if 32 <= c < 127 else "." for c in s)
        fs = ("%g" % f) if (1e-4 < abs(f) < 1e6) else ""
        print("+%03x  %08x  %-12s %s" % (o - p, v, fs, txt))
