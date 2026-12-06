# Map file formats (navigation)

What was worked out about the map files, from the unpacked ISO and from SOCOMPSP.PRX. Readers are in `work\nav\tools`. All values little endian. Game: UCUS-98645 v1.00.

## Where the map data is

`PSP_GAME\USRDIR\RUN\<MAP>\` per map:

| File | Holds |
|---|---|
| `ISLAND_x.ZDB` | island: `ISLE` render and collision geometry (not decoded), `AIMi` AI grids |
| `<MAP>.ZDB` | world: `UNIV`, `ZRDR` settings (`MetersPerUnit` 0.1, lighting, fog) |
| `DEM / EXT / FFA / INT / SUP / TAG / TAR / TOW .ZDB` (or `PMxx<mode>.ZDB`) | one per game mode: `MISN`, `ZRDR` mode settings, `AIMm` spawns and objectives |
| `DEFAULT.ZDB` / `PMxx.ZDB` | base mission |
| `VCOMMON_*.ZDB` | shared assets |

## ZDB container (`zdb.py`)

- 0x00 u32 header size (0xC8), 0x04 u32 entry size (0x58), 0x08 u32 version 7, 0x10 u32 data start, 0x14 u32 data size, 0x18 u32 build time.
- 0xC4 u32 entry count, entries from 0xC8: char name[64], char tag[4], u32 kind, u32 offset from data start, u32 size, u32 hash, u32 pad.
- Data is stored raw (no compression).

## ZRDR settings tree (`zrdr.py`)

- 0x04 u32 offset of the root node. Node = u16 type, u16 count, u32 value. Type 1 int, 2 float, 3 string (offset), 4 list (count children at offset).
- Lists are flat key, value, key, value.

## AIMi island AI grids (`aimap.py`)

- 0x00 u32 grid count, 0x04 u32 id, 0x08 u32 id2, 0x0C u32 offset per grid.
- Grid struct at offset B: +0x00 bbox min (3 f32), +0x0C bbox max, +0x18 u32 width (x cells), +0x1C u32 rows (z cells), +0x20 f32 cell size x and z (10 units = 1 m), +0x28 inverse cell sizes, +0x34 name, +0x88 u32 grid index, +0x110 layer pointer array (one layer, "base", on every map), +0x124 f32 height step, +0x150 row table offset.
- Row table: 12 bytes per z row: u16 xmin, u16 xmax (exclusive), u32 index of the row's first cell, u32 junk. Cells are stored only between xmin and xmax.
- Layer +0x64: offset of the cell array, 4 bytes per cell.

Cell bits:

| Bits | Meaning |
|---|---|
| 0-9 | height index; y = bbox_min.y + step * h |
| 10-13 | kind: 0 not walkable, 9 and 10 void (no height), anything else walkable (1 plain, 6 and 7 stairs or steep; 2, 3, 4, 5, 11, 12 also seen) |
| 14, 15 | flags, not understood |
| 19-21 | bit 19 always set, 20-21 a 2 bit region value, not understood |
| 27-30 | 0 on blocked cells, 1..15 on walkable ones, larger in open areas |

World to cell (from the game code at 0x08AE6FE0): `ix = trunc((x - min.x) / cell)`, `iz = trunc((z - min.z) / cell)`.
Packed cell reference: bits 0-5 grid index, bits 6-18 ix, bits 19-31 iz.

Checks: all 251 named objective points carry a y that matches the grid height at their cell; every spawn record lands on a walkable cell or right beside one.

## AIMm mode AI data (`aimission.py`)

A vec is 4 u32: begin, end, capacity end, byte size.

- 0x00 u32 H (mission struct offset). 0x18 vec of links, 12 bytes: packed cell A, packed cell B, junk. 0x28 vec of grid references, 32 bytes: id, 0, bbox.
- H+0x00 u32 N (one struct per grid), H+0x04 vec of float triples (unknown), H+0x14 N offsets P.
- P+0x20 vec named points, 28 bytes: packed cell, f32 y, char name[20].
- P+0x50 vec zones, 32 bytes: packed cell, u16 a, u16 b, 2 u32, char name[8], 2 u16, u32.
- P+0x64 vec spawns, 12 bytes: packed cell, u16 flags, u8 group, u8 slot, u32 junk. Flags: bits 0-2 facing, bit 4 alternate set, bit 5 side (0 SEAL, 1 Mercenary).

Links join two grids at the same x/z. The game switches grid by x/z only, so the two cells can be on different floors. The builder turns each link into a hop to the nearest cell of the other grid at about the same height (within 3 cells and 1.2 m); links that cannot be matched are kept as vertical.

Between the links and H some maps carry extra tables (pointer lists to 0x48 and 0x20 byte records). Not decoded and not needed.

## Code landmarks in SOCOMPSP.PRX (image base 0x08804000)

- Chunk loader vtables near 0x08CDDDA0: `AIMi` load 0x08AEA9A0 (calls 0x08AF1718), `AIMm` load 0x08AEAA00.
- 0x08AE00FC: cell pair test; shows the row table lookup, height bits and kind field.
- 0x08AE6F90: world position to packed cell.

## Not done

- `ISLE` geometry (render and collision mesh).
- The extra tables in AIMm, the float triples, cell bits 14-21.
- Single player maps share the formats; only the 12 multiplayer maps are built.
