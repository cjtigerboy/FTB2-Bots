# Line of sight from the collision mesh

Precise sight tests for the 12 multiplayer maps, using the game's own collision polygons from each island's `ISLE` chunk. Code and data live in `work\nav\los`.

- `work\nav\los\losmesh.py` runtime (standard library only, relative paths only).
- `work\nav\los\data\<map_id>.json` one file per map (3.9 MB for all 12).
- `work\nav\los\tools\` dev tools: `isle.py` (ISLE reader), `build_los.py` (builds the data from the unpacked ISO, read only), `check_los.py` (validation), `render_los.py` (preview images, needs Pillow).
- `work\nav\los\preview\<map_id>.png` top views: walkable ground grey, walls red, railings and fences orange, sample sight lines (green both agree, blue only the mesh sees, magenta only the old grid estimate sees).

The brain gets it with no changes: `brain_map.BrainMap.line_of_sight` uses the mesh when the data file is there and falls back to the grid estimate otherwise (`BrainMap.los_source` is `"mesh"` or `"grid"`; `BrainMap(..., mesh=False)` forces the grid).

## Use

```python
import sys
sys.path.insert(0, r"work\nav\los")
from losmesh import LosMesh, EYE_STAND, EYE_CROUCH, EYE_PRONE

mesh = LosMesh.load("poppy-field")
mesh.visible(eye_a, eye_b)                         # two points in the air, world units
mesh.visible_from_feet(feet_a, feet_b, EYE_STAND, EYE_PRONE)
mesh.first_hit(a, b)                               # (t, (x, y, z), material) or None
mesh.ground_y(x, z, near_y)                        # floor under a point, or None
```

| Call | Returns |
|---|---|
| `LosMesh.load(map_id)` | mesh (cached per process) |
| `LosMesh.available(map_id)` | True when the data file exists |
| `visible(a, b, fences_block=False)` | True when no solid surface lies between a and b. Railings and fences count as see-through unless `fences_block` |
| `visible_from_feet(a, b, eye_a, eye_b)` | same, from feet positions plus eye heights |
| `first_hit(a, b)` | first surface of any kind along a to b |
| `ground_y(x, z, near_y, reach=20, depth=200)` | highest surface under (x, z) at or below near_y + reach |

Eye heights (units, 10 = 1 m), matching the brain's `EYE_HEIGHT`: stand 16, crouch 10.5, prone 3.5. World units as in `nav-interface.md`: x and z flat, y up.

Typical speed: 0.01 to 0.02 ms per test on average, 0.08 ms at the 99th percentile, 0.26 ms worst seen (prone, across the whole map). Load 6 to 22 ms. Memory about 1.6 MB for the largest map.

## How it works

- Every collision polygon of the island, placed in the world by its node matrix, is cut into triangles (8,400 to 15,400 per map).
- A 2 m column grid over x/z lists the triangles in each column, with the lowest and highest point of those triangles inside the column. A sight line walks the columns it crosses and skips any column it passes entirely above or below, so open ground costs almost nothing.
- Triangle test: Moller-Trumbore on the segment, ends excluded.

## Validation (`python work\nav\los\tools\check_los.py`)

Ground: for every second walkable cell of the game's AI grid, the mesh floor under it was compared with the grid height. Pairs: 300 random eye-to-eye pairs up to 60 m (standing) per map, mesh against the old grid estimate. Stances: pairs within 40 m at stand / crouch / prone eye height. No test was asymmetric (a sees b always equals b sees a), and a lower eye never saw more than a standing one except once in 1,000.

| map | floor within 0.5 m % | no floor % | ms / test | both see / both blocked / only mesh sees / only grid sees | stand / crouch / prone sees % (within 40 m) |
|---|---|---|---|---|---|
| border-town | 98.9 | 0.4 | 0.009 | 105/90/24/31 | 70/68/54 |
| dam | 98.2 | 0.7 | 0.009 | 43/128/15/9 | 48/38/28 |
| fort | 96.7 | 0.3 | 0.012 | 47/57/7/17 | 51/49/43 |
| heroin-complex | 96.9 | 0.8 | 0.010 | 66/93/21/7 | 70/66/61 |
| chile-neighborhood | 99.5 | 0.0 | 0.009 | 30/96/8/31 | 33/31/30 |
| morocco-market | 98.7 | 1.2 | 0.010 | 120/105/2/8 | 63/62/62 |
| morocco-rockslide | 98.4 | 0.4 | 0.010 | 79/89/5/8 | 56/53/47 |
| poland-winter | 98.1 | 0.7 | 0.014 | 47/105/12/33 | 34/32/25 |
| poppy-field | 98.7 | 0.4 | 0.011 | 62/173/28/14 | 39/37/26 |
| soviet-base | 98.6 | 0.1 | 0.007 | 94/41/1/32 | 77/74/73 |
| villa | 98.4 | 0.2 | 0.015 | 32/121/1/107 | 19/17/15 |
| water-rig | 98.6 | 0.2 | 0.014 | 18/65/1/38 | 22/20/20 |

The floor match (97 to 99.5 % within half a metre) confirms the decoding and the world placement. Where the two disagree:

- Only the mesh sees: lines over rocks, crates and other ground clutter the grid had marked as not walkable and treated as infinitely tall walls (the problem the hunt test on Poppy Field ran into).
- Only the grid sees: thin walls between two walkable cells, interior walls of houses (Villa), decks and ceilings on multi floor maps (Water Rig, Soviet Base). The grid estimate missed these; the mesh has them.
- Round start teammates see each other on 97 to 100 % of spawn pairs on 10 maps; Morocco Market (62 %) and Water Rig (88 %) have spawns split by stalls and containers.

## ISLE format (what was worked out)

All offsets inside the `ISLE` chunk of `ISLAND_x.ZDB` are offsets from the chunk start; values little endian.

| Class id at +0 | Object |
|---|---|
| `0x0090b05c` | scene node |
| `0x0090a13c` | sector node (a 28 x 28 grid of 10 m cells on Fort; identity matrix) |
| `0x009077ac` | shared shape (local copy of a small prop, referenced by instance nodes) |
| `0x0090df64` | collision polygon |
| `0x00945ea4`, `0x0090c640` | render meshes (PSP GE display lists) |
| `0x00907554` | texture |

Node, sector and shared shape layout:

| Offset | Field |
|---|---|
| +0x04 | name hash |
| +0x10 | 4x4 float matrix, row vectors (p' = p * M, translation in the last row) |
| +0x50 | vec of child nodes (rare; composed with the parent's matrix) |
| +0x60 | vec of collision polygon pointers |
| +0x7c | 0xffffffff (used to find nodes) |
| +0x88 | shared shape pointer or 0 |
| +0x94 | flags, low byte 1 plain, 2 shape instance, 6 shared shape, 9 sector |
| +0xb4, +0xc0 | bbox min, max (3 floats each) |

A vec is (begin, end, capacity, 0). Polygons already carry their own copy of a shared shape's faces, so shapes only matter when a node has none (none of the 12 maps needs it).

Polygon: +0x04 u32, +0x08 u32 (both unknown), +0x0c material, +0x10 shape bits (low byte 0x28 or 0x29, rest unknown), +0x14 vertex pointer. Vertices are 4 floats (x, y, z, 0) in the node's local space. No vertex count field was found: vertices run until the next object or a row whose 4th float is not 0, with the 4th vertex allowed up to 2.5 m off the plane (terrain quads are not flat) and any further ones on the plane. 3 to 6 vertices seen; fan triangulated.

Material word (inferred from geometry, not from game code):

- bit 0: 1 floor-like, 0 wall-like (0x0f / 0x0e, 0x13 / 0x12 pairs).
- bits 8-15: a surface type (common values 0x2c, 0x30, 0x74, 0x08, 0x5c, 0x00, 0x54, 0x68, 0xb0); likely the sound / impact set.
- bit 22 (0x00400000): low barriers 1 to 2 m tall standing on the ground: railings, chain-link and wire fences. Treated as see-through. Bit 20 shows up only together with it.
- bits 23-31: groups per map (0x04, 0x0c, 0x84, 0x2c, 0x14, 0x64, 0xcc...), meaning not known; all treated as solid.
- surface type 0x08 is plain collision with no surface of its own: map edges, rail and post boxes, window sills, and tall boxes around some props. The boxes around the market stalls of Market Day (15 groups, 170 triangles, floor to 9.6 m, each around a stall whose counter, posts and roof are in the mesh as well) stop bodies but not bullets (player report, 2026-11-16). `los/open.json` lists such boxes; `sight(a, b)` passes through them, `visible` and `first_hit` do not (FTB217). `tools/find_wraps.py` lists candidates on every map (2 on Surge, 1 on Bad Habit, not confirmed in play).

- surface type 0x3c is a water surface, with its bed (0x40) up to a metre under it: the river on Rockslide, the creek on Silent Canyon, the sea on Getaway and Tripwire (one triangle under the whole rig), the river on Bad Habit. `water_y(x, z)` gives the surface over a point and `in_water(x, y, z)` says whether feet stand in it (FTB223: no bot goes prone there). For casts the water surface is a surface like any other.

## Limits

- Bushes, tall grass and tree canopies have no collision, so the mesh sees through them. The game's own AI hides targets in them with `grassStealthAddition`, `brushStealthAddition` and `forestStealthAddition` (strings in SOCOMPSP.PRX next to an AI cell kind list: nogo, road, brush, forest, climb, stairs, trans, noalt, steep, grass, water, door, window, switch, ladder, breach, oneway, toggle). Using those AI grid marks for concealment would make bots lose players hiding in brush the way the game's AI does; not done here.
- Doors, crates and other mission objects placed by the mode files are not in the island mesh. Closed doors do not block sight.
- Railings and fences as see-through is a reading of the geometry (bit 22), not confirmed in game. `visible(..., fences_block=True)` treats them as solid.
- Shoot-through (bullet penetration) is not modelled; the data does not obviously mark it.
- Quads that are not flat are split along their first diagonal; the game may split them the other way (a few cm on terrain).

FTB220 (switch fast_cast): LosMesh.tylo / tyhi hold every triangle's height span and the cast tests it against the line's height in the column before the intersection arithmetic. Same answers, about half the time per line, a third across the Market Day square. LosMesh.height_test(False) gives the cast as it was.
