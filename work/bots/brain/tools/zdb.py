"""Read-only reader for FTB2 .ZDB containers and the ZRDR trees inside them.

Layout (worked out from the retail files, little endian):

  ZDB header
    0x00 u32 header size (0xC8)      0x04 u32 section entry size (0x58)
    0x10 u32 data base offset        0xC4 u32 entry count
    0xC8 char[64] database name
  Section entries start at 0x108, 0x58 bytes each:
    +0x00 char[4] tag   +0x04 u32 version   +0x08 u32 offset (from data base)
    +0x0C u32 size      +0x10 u32 hash      +0x18 char[64] source name

  ZRDR section: a tree of 8-byte nodes.
    u8 type, u8 pad, u16 count, u32 value
      type 1 = int (value is the int, signed)
      type 2 = float
      type 3 = string (value = offset of a NUL-terminated string, from section start)
      type 4 = list (count children at offset `value`, from section start)
    The first 8 bytes of the section are the root: same layout as a list node
    (count + offset) with extra flag bits in the type byte.

Nothing here ever writes to the game files.
"""
import struct


def sections(data):
    """Return [(tag, version, file_offset, size, source_name)] for a ZDB blob."""
    base = struct.unpack_from('<I', data, 0x10)[0]
    count = struct.unpack_from('<I', data, 0xC4)[0]
    out = []
    off = 0x108
    for _ in range(count):
        if off + 0x58 > len(data):
            break
        tag = data[off:off + 4]
        if not tag.strip(b'\0'):
            break
        version, rel, size, _hash = struct.unpack_from('<IIII', data, off + 4)
        name = data[off + 0x18:off + 0x58].split(b'\0')[0].decode('latin1')
        out.append((tag.decode('latin1'), version, base + rel, size, name))
        off += 0x58
    return out


def parse_zrdr(data, start):
    """Parse the ZRDR tree that starts at file offset `start` into nested lists."""

    def cstr(rel):
        end = data.index(b'\0', start + rel)
        return data[start + rel:end].decode('latin1')

    def node(rel, depth=0):
        if depth > 64:
            raise ValueError('ZRDR tree too deep')
        kind, _pad, count, value = struct.unpack_from('<BBHI', data, start + rel)
        if kind == 4:
            return [node(value + 8 * i, depth + 1) for i in range(count)]
        if kind == 3:
            return cstr(value)
        if kind == 1:
            return struct.unpack('<i', struct.pack('<I', value))[0]
        if kind == 2:
            return round(struct.unpack('<f', struct.pack('<I', value))[0], 5)
        raise ValueError('unknown ZRDR node type %d at 0x%x' % (kind, start + rel))

    # The section header is laid out like a list node but carries flag bits in
    # its type byte, so read its count and offset directly.
    _kind, _pad, count, value = struct.unpack_from('<BBHI', data, start)
    return [node(value + 8 * i, 1) for i in range(count)]


def zrdr_trees(path):
    """All ZRDR trees in a ZDB file, in file order."""
    with open(path, 'rb') as fh:
        data = fh.read()
    return [parse_zrdr(data, off) for tag, _v, off, _s, _n in sections(data) if tag == 'ZRDR']


def find_key(tree, key):
    """Depth-first search for `key`; returns the element that follows it."""
    if isinstance(tree, list):
        for i, item in enumerate(tree):
            if item == key and i + 1 < len(tree):
                return tree[i + 1]
            hit = find_key(item, key)
            if hit is not None:
                return hit
    return None


def pairs(lst):
    """Turn [key, value, key, value, ...] into a dict (values keep their list form)."""
    out = {}
    i = 0
    while i + 1 < len(lst):
        if isinstance(lst[i], str):
            out[lst[i]] = lst[i + 1]
            i += 2
        else:
            i += 1
    return out


def ascii_strings(data, min_len=2):
    """Printable ASCII runs in a blob (used for the localization database)."""
    import re
    return [m.group().decode('ascii') for m in re.finditer(rb'[\x20-\x7e]{%d,}' % min_len, data)]
