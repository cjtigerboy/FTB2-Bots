"""AIMi (island AI grid) reader for SOCOM FTB2.

Chunk header: u32 grid count N, u32 id, u32 id2, then N x u32 offsets of grid structs.
A map with several floors ships several grids (index 0..N-1) that overlap in x/z.

Grid struct (offsets from its start B):
  +0x00 f32[3] bbox min, +0x0C f32[3] bbox max
  +0x18 u32 width (cells in x), +0x1C u32 rows (cells in z)
  +0x20 f32 cell size x, +0x24 f32 cell size z (world units; 10 units = 1 m)
  +0x28 f32 1/cell x, +0x2C f32 1/cell z
  +0x34 char name[]
  +0x88 u32 grid index (low 6 bits of a packed cell reference)
  +0x110 u32 layer pointer array begin, +0x114 end (each entry = chunk offset of a layer)
  +0x124 f32 height step (y = bbox_min.y + step * h)
  +0x150 u32 row table offset; rows are 12 bytes: u16 xmin, u16 xmax (exclusive), u32 first cell, u32 junk
  layer + 0x64: u32 cell array offset (4 bytes per cell)

Cell u32:
  bits 0-9   height index
  bits 10-13 kind (0 = not walkable, 9/10 = void, anything else walkable)
  bit 14, 15 flags
  bits 19-21 unknown (bit 19 always set)
  bits 27-30 openness (0 on non walkable cells, 1..15 on walkable ones)

Packed cell reference (used by mission data): bits 0-5 grid index, bits 6-18 x, bits 19-31 z.
World to cell: ix = trunc((x - bbox_min.x) / cell_x), iz = trunc((z - bbox_min.z) / cell_z).
"""
import struct
import numpy as np


class AiGrid:
    def __init__(self, d, b):
        self.base = b
        self.bmin = struct.unpack_from("<3f", d, b)
        self.bmax = struct.unpack_from("<3f", d, b + 0x0c)
        self.width, self.rows = struct.unpack_from("<2I", d, b + 0x18)
        self.cell_x, self.cell_z = struct.unpack_from("<2f", d, b + 0x20)
        self.name = d[b + 0x34:b + 0x34 + 32].split(b"\0")[0].decode("latin1")
        self.index = struct.unpack_from("<I", d, b + 0x88)[0]
        lb, le = struct.unpack_from("<2I", d, b + 0x110)
        self.layer_offs = list(struct.unpack_from("<%dI" % ((le - lb) // 4), d, lb))
        self.hstep = struct.unpack_from("<f", d, b + 0x124)[0]
        self.rows_off = struct.unpack_from("<I", d, b + 0x150)[0]
        self.rowtab = [struct.unpack_from("<HHI", d, self.rows_off + 12 * r) for r in range(self.rows)]
        self.layers = []
        for lo in self.layer_offs:
            name = d[lo:lo + 32].split(b"\0")[0].decode("latin1")
            cells_off = struct.unpack_from("<I", d, lo + 0x64)[0]
            grid = np.zeros((self.rows, self.width), np.uint32)
            mask = np.zeros((self.rows, self.width), bool)
            for r, (x0, x1, first) in enumerate(self.rowtab):
                if x1 > x0 and x0 < self.width:
                    grid[r, x0:x1] = np.frombuffer(d, "<u4", x1 - x0, cells_off + 4 * first)
                    mask[r, x0:x1] = True
            self.layers.append((name, grid, mask))
        # convenience views of layer 0
        _, self.cells, self.mask = self.layers[0]
        self.kind = ((self.cells >> 10) & 15).astype(np.uint8)
        self.hraw = (self.cells & 0x3ff).astype(np.uint16)
        self.open = ((self.cells >> 27) & 15).astype(np.uint8)
        self.walk = self.mask & (self.open > 0)

    def height(self):
        return self.bmin[1] + self.hstep * self.hraw.astype(np.float32)


class AiMap:
    """All grids of one island."""

    def __init__(self, data):
        d = self.data = data
        self.count, self.id, self.id2 = struct.unpack_from("<3I", d, 0)
        offs = struct.unpack_from("<%dI" % self.count, d, 0x0c)
        self.grids = [AiGrid(d, o) for o in offs]
