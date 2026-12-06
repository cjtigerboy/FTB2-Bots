"""ZRDR chunk parser (binary key/value tree used for mission and world settings).

Header: u16 0x84, u16 1, u32 tree offset, u32 ?, u32 string-offset-table start (0x40),
        u32 strings start, ...
Tree node (8 bytes): u16 type, u16 count, u32 value
  type 1 int, 2 float, 3 string (value = offset into chunk), 4 list (count children at value)
The root node sits at the tree offset.
Lists are mostly flat [key, value, key, value, ...]; as_dict() folds those.
"""
import struct
import sys


def parse(data):
    tree = struct.unpack_from("<I", data, 4)[0]

    def node(off):
        typ, cnt, val = struct.unpack_from("<HHI", data, off)
        if typ == 1:
            return struct.unpack_from("<i", data, off + 4)[0]
        if typ == 2:
            return struct.unpack_from("<f", data, off + 4)[0]
        if typ == 3:
            end = data.index(b"\0", val)
            return data[val:end].decode("latin1")
        if typ == 4:
            return [node(val + 8 * i) for i in range(cnt)]
        return ("?", typ, cnt, val)

    return node(tree)


def as_dict(lst):
    """Fold a flat [key, value, ...] list into a dict (values that are lists stay lists)."""
    out = {}
    i = 0
    while i + 1 < len(lst):
        k = lst[i]
        if not isinstance(k, str):
            i += 1
            continue
        out.setdefault(k, lst[i + 1])
        i += 2
    return out


def find(lst, key):
    """Value following the first occurrence of key at this level, else None."""
    for i, v in enumerate(lst[:-1]):
        if v == key:
            return lst[i + 1]
    return None


def dump(v, depth=0, out=sys.stdout):
    pad = "  " * depth
    if isinstance(v, list):
        out.write(pad + "[\n")
        for c in v:
            dump(c, depth + 1, out)
        out.write(pad + "]\n")
    else:
        out.write(pad + repr(v) + "\n")


if __name__ == "__main__":
    sys.path.insert(0, __file__.rsplit("\\", 1)[0])
    from zdb import Zdb
    z = Zdb(sys.argv[1])
    for e in z.find("ZRDR"):
        dump(parse(z.data(e)))
