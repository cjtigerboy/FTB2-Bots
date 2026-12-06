"""AIMm (per game mode AI data) reader for SOCOM FTB2.

Layout (little endian). A "vec" is 4 x u32: begin offset, end offset, capacity end, byte size.
  0x00 u32 H   offset of the mission struct
  0x18 vec     links between grids, 12 bytes: u32 packed cell A, u32 packed cell B, u32 (runtime junk)
  0x28 vec     grid references, 32 bytes: u32 id, u32 0, f32[3] bbox min, f32[3] bbox max
  H+0x00 u32   N, number of per-grid structs
  H+0x04 vec   float triples (pairs of points, meaning unknown, kept raw)
  H+0x14 u32[N] offsets P of the per-grid structs
  P+0x00       4 x (u32 packed cell, u32 0x55), meaning unknown
  P+0x20 vec   named points, 28 bytes: u32 packed cell, f32 world y, char name[20]
  P+0x50 vec   zones, 32 bytes: u32 packed cell, u16 a, u16 b, u32, u32, char name[8], u16, u16, u32
  P+0x64 vec   spawn records, 12 bytes: u32 packed cell, u16 flags, u8 group, u8 slot, u32 (runtime junk)
Packed cell: bits 0-5 grid index, bits 6-18 x cell, bits 19-31 z cell.
Spawn flags: bits 0-2 facing (45 degree steps), bit 4 alternate set, bit 5 side.
"""
import struct
from collections import namedtuple

Named = namedtuple("Named", "name grid ix iz y")
Zone = namedtuple("Zone", "name grid ix iz a b raw")
Spawn = namedtuple("Spawn", "grid ix iz facing alt side group slot flags")
Link = namedtuple("Link", "grid_a ix_a iz_a grid_b ix_b iz_b")


def unpack_cell(pc):
    return pc & 0x3f, (pc >> 6) & 0x1fff, pc >> 19


def _vec(d, o):
    b, e, c, s = struct.unpack_from("<4I", d, o)
    if not (0 < b <= e <= len(d) and e - b == s):
        return 0, 0
    return b, e


def _cstr(b):
    return b.split(b"\0")[0].decode("latin1")


class AiMission:
    def __init__(self, data):
        d = self.data = data
        H = self.H = struct.unpack_from("<I", d, 0)[0]
        self.links = []
        b, e = _vec(d, 0x18)
        for o in range(b, e, 12):
            pa, pb = struct.unpack_from("<2I", d, o)
            self.links.append(Link(*(unpack_cell(pa) + unpack_cell(pb))))
        self.grid_refs = []
        b, e = _vec(d, 0x28)
        for o in range(b, e, 32):
            self.grid_refs.append((struct.unpack_from("<I", d, o)[0], struct.unpack_from("<6f", d, o + 8)))
        n = struct.unpack_from("<I", d, H)[0]
        b, e = _vec(d, H + 4)
        self.points_raw = [struct.unpack_from("<3f", d, o) for o in range(b, e, 12)]
        self.P = list(struct.unpack_from("<%dI" % n, d, H + 0x14))
        self.named, self.zones, self.spawns = [], [], []
        for P in self.P:
            b, e = _vec(d, P + 0x20)
            for o in range(b, e, 28):
                pc, y = struct.unpack_from("<If", d, o)
                self.named.append(Named(_cstr(d[o + 8:o + 28]), *unpack_cell(pc), y))
            b, e = _vec(d, P + 0x50)
            for o in range(b, e, 32):
                pc, a, bb = struct.unpack_from("<IHH", d, o)
                self.zones.append(Zone(_cstr(d[o + 16:o + 24]), *unpack_cell(pc), a, bb, d[o:o + 32].hex()))
            b, e = _vec(d, P + 0x64)
            for o in range(b, e, 12):
                pc, fl, grp, slot = struct.unpack_from("<IHBB", d, o)
                self.spawns.append(Spawn(*unpack_cell(pc), fl & 7, (fl >> 4) & 1, (fl >> 5) & 1, grp, slot, fl))
