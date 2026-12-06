"""ZRDR tree reader. The chunk starts with the root node itself (a list; bit 7 of its type is a flag).

Node (8 bytes): u16 type, u16 count, u32 value. 1 int, 2 float, 3 string offset, 4 list.
to_text() prints the tree back in the game's source style: KEY ( values ).
"""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "nav", "tools"))
from zdb import Zdb  # noqa: E402


def parse(data):
    def node(off):
        typ, cnt, val = struct.unpack_from("<HHI", data, off)
        typ &= 0x7F
        if typ == 1:
            return struct.unpack_from("<i", data, off + 4)[0]
        if typ == 2:
            return round(struct.unpack_from("<f", data, off + 4)[0], 6)
        if typ == 3:
            end = data.index(b"\0", val)
            return data[val:end].decode("latin1")
        if typ == 4:
            return [node(val + 8 * i) for i in range(cnt)]
        return ("?", typ, cnt, val)

    return node(0)


def to_text(v, depth=0):
    """Compact text: scalars on one line, nested lists indented."""
    pad = "  " * depth
    if not isinstance(v, list):
        return pad + fmt(v)
    if all(not isinstance(c, list) for c in v):
        return pad + "( " + " ".join(fmt(c) for c in v) + " )"
    out = []
    i = 0
    while i < len(v):
        c = v[i]
        if isinstance(c, str) and i + 1 < len(v) and isinstance(v[i + 1], list):
            nxt = v[i + 1]
            if all(not isinstance(x, list) for x in nxt):
                out.append(pad + "  " + c + " ( " + " ".join(fmt(x) for x in nxt) + " )")
            else:
                out.append(pad + "  " + c)
                out.append(to_text(nxt, depth + 1))
            i += 2
        else:
            out.append(to_text(c, depth + 1))
            i += 1
    return pad + "(\n" + "\n".join(out) + "\n" + pad + ")"


def fmt(x):
    if isinstance(x, float):
        return "%g" % x
    return str(x)


def chunks(path, tag="ZRDR", name=""):
    z = Zdb(path)
    for e in z.find(tag):
        if name.lower() in e.name.lower():
            yield e, z.data(e)


if __name__ == "__main__":
    tag = sys.argv[2] if len(sys.argv) > 2 else "ZRDR"
    name = sys.argv[3] if len(sys.argv) > 3 else ""
    for e, d in chunks(sys.argv[1], tag, name):
        print(";; %s %s" % (e.tag, e.name))
        print(to_text(parse(d)))
