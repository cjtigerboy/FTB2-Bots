# Navigation interface

Per-map navigation data and Python loaders for the bot brain. Code and data live in `work\nav`.

- `work\nav\navmap.py` 2D/multi-floor loader, pathfinding, grid line of sight. Standard library only, relative paths only.
- `work\nav\nav3d.py` 3D walkable heightfield loader (`work\nav\data3d\<map_id>.json`). Standard library only.
- `work\nav\brain_map.py` adapter with the brain's `MapQuery` methods (metres, z up).
- `work\nav\data\<map_id>.json` one file per map, `index.json` lists them (extracted locally via `scripts\extract_game_data.py`).
- `work\nav\tools\` build and check scripts (dev only, need numpy and Pillow).

The data is built from the game's own AI grid for each map (see `nav-formats.md`), so walkable cells, heights, spawns and objectives are the game's, not hand made.

## Maps

The ISO holds 12 multiplayer maps (not 15).

| map_id | ISO folder | code | grids | walkable m2 |
|---|---|---|---|---|
| border-town | BORDER_TOWN_MP | MP60 | 3 | 15233 |
| dam | DAM_MP | MP55 | 4 | 14110 |
| fort | FORT_MP | MP58 | 1 | 14928 |
| heroin-complex | HEROIN_COMPLEX_MP | MP53 | 4 | 26434 |
| chile-neighborhood | MP_CHILE_NEIGHBORHOOD | PM32 | 1 | 11671 |
| morocco-market | MP_MOROCCO_MARKET | PM11 | 3 | 4615 |
| morocco-rockslide | MP_MOROCCO_ROCKSLIDE | PM12 | 1 | 12062 |
| poland-winter | MP_POLAND_WINTER | PM41 | 6 | 21827 |
| poppy-field | POPPY_FIELD_MP | MP52 | 3 | 7975 |
| soviet-base | SOVIET_BASE_MP | MP59 | 3 | 18122 |
| villa | VILLA_MP | MP54 | 3 | 11754 |
| water-rig | WATER_RIG_MP | MP56 | 3 | 18768 |

`NavMap.load()` accepts the map_id, the ISO folder name or the code. The in-game display names and the map id used on the wire are not known yet; the net side can map them to these ids.

Modes per map (keys): `DEM` Demolition, `EXT` Extraction, `FFA` Free For All, `INT` Capture the Flag, `SUP` Suppression, `TAG` Freeze Tag, `TAR` Target, `TOW` Control, plus `DEFAULT`.

## Conventions

- World units are the game's: x and z horizontal, y up, 10 units = 1 metre (`MetersPerUnit = 0.1` in every map).
- Positions are feet positions (y on the ground) unless stated.
- A grid is one floor of a map: 1 m cells with one height each. Maps with bridges, tunnels, upper floors or ship decks have several grids that overlap in x/z.
- A node is an int naming one walkable cell on one grid.

## Quick start

```python
import sys
sys.path.insert(0, r"work\nav")          # or the folder the package puts it in
from navmap import NavMap, list_maps

nav = NavMap.load("fort")
spawns = nav.spawns("DEM", side=0, group=0)       # SEAL round start spawns
bomb = nav.point("DEM", "StartBomb")
a = (spawns[0]["x"], spawns[0]["y"], spawns[0]["z"])
b = (bomb["x"], bomb["y"], bomb["z"])
path = nav.find_path(a, b)                        # [(x, y, z), ...] or None
if nav.line_of_sight(a, b): ...
```

For the brain (metres, x east, y north, z up):

```python
from brain_map import BrainMap
world = BrainMap(NavMap.load("fort"), mode="DEM", vec3=Vec3)   # Vec3 from brain\interface.py
```

`BrainMap` has `line_of_sight`, `find_path`, `nearest_walkable`, `random_point`, `spawn_points`, `points_of_interest`. Its `line_of_sight` uses the collision mesh in `work\nav\los` when that map's data file is present (see `nav-los.md`), else the grid estimate below; `world.los_source` says which (`"mesh"` / `"grid"`), `BrainMap(..., mesh=False)` forces the grid. Axis mapping: brain.x = game.x / 10, brain.y = game.z / 10, brain.z = game.y / 10. Whether game +z is north or south on the in-game compass is not checked yet; flip in `to_game` / `from_game` if needed.

## NavMap

| Call | Returns |
|---|---|
| `list_maps()` | list of dicts from index.json |
| `NavMap.load(map_id)` | a NavMap |
| `nav.find_path(start, goal, smooth=True, use_ladders=True, allow_drops=True)` | waypoints `[(x, y, z)]` from start to goal, or None. Ends snap to the nearest walkable cell |
| `nav.find_path_nodes(a, b, ...)` | same on nodes, one node per cell |
| `nav.smooth(nodes)` | corner nodes only |
| `nav.path_length(points)` | length in units |
| `nav.line_of_sight(a, b, eye_a=15, eye_b=15)` | grid estimate, True / False. Pass `eye_a=None` when a and b are already eye points. For precise sight use `work\nav\los\losmesh.py` (`nav-los.md`) |
| `nav.node_at(x, y, z)` | node under a position (closest floor in height) or None |
| `nav.nearest_node(x, y, z, max_radius=40)` | closest walkable node or None |
| `nav.pos(node)` | (x, y, z) cell centre |
| `nav.cell(node)` | (grid, x cell, z cell) in the game's own numbering |
| `nav.node_from_cell(grid, ix, iz)` | node for a game cell reference |
| `nav.is_walkable(x, y, z)` / `nav.height_at(x, z, near_y)` | bool / ground y |
| `nav.neighbors(node)` | `[(node, cost)]` |
| `nav.is_climb(a, b)` | True when that step is a ladder style climb |
| `nav.component(node)` / `nav.reachable(a, b)` | connected area id / bool |
| `nav.random_node(rng, grid=None, min_clearance=0)` | random walkable node |
| `nav.random_node_near(x, y, z, radius, rng)` | random node near a position |
| `nav.clearance(node)` | metres to the nearest blocked cell (0..15) |
| `nav.openness(node)` | the game's own 1..15 value for the cell |
| `nav.kind(node)` | game cell kind (1 plain, 6 and 7 stairs or steep, 3 and 12 seen on some maps, meaning not known) |
| `nav.modes()` / `nav.game_type(mode)` | mode keys / game type string |
| `nav.spawns(mode, side=None, group=None, alt=None)` | list of dicts |
| `nav.points(mode)` / `nav.point(mode, name)` | named objective points |
| `nav.zones(mode)` | named zones |
| `nav.link_points()` | positions where floors connect |

Eye heights: `EYE_STAND = 15`, `EYE_CROUCH = 10`, `EYE_PRONE = 3` units (estimates).

### Spawns

Each spawn dict: `x, y, z` (world), `grid, ix, iz` (game cell), `facing` 0..7, `face_dx, face_dz` (unit vector the spawn looks along), `side`, `alt`, `group`, `slot`, `on_walkable`.

- `side`: 0 = SEAL base end, 1 = Mercenary ("terr") base end. Checked on all 12 maps against the base tents.
- `group`: 0 = round start base spawns. Groups 1 and 2 sit elsewhere on the map (likely respawn sets). FFA and Target use all groups.
- `slot`: 0..15, one per player.
- `alt`: a second set one cell over. What picks it is not known.
- `facing` vector is inferred (it points into open ground on 3561 spawns); 0 = -z, 2 = +x, 4 = +z, 6 = -x.

### Objective points and zones

Names as stored by the game: `seal_tent`, `terrorist_tent`, `StartBomb` (DEM); `hostageStart`, `hostage2Start`, `hostage3Start` and zones `Safety`, `Safety2` (EXT); `start_FlagS`, `start_FlagT`, `end_FlagS`, `end_FlagT` and zones `end_Flag` (INT); `target01`..`target09` (TAR); `CtrlPoint1`..`CtrlPoint5` (TOW). Some maps add door points (`leftdoor1`...).

Zones carry a corner cell and two sizes `a`, `b` in cells. Which corner and the axis order are not confirmed.

## How it behaves

- Paths use 8-way moves on 1 m cells with no corner cutting, a 1.2 m step limit (2.5 m on stair cells), steep runs (ship ladders, steep stairs) as climbs, and hops between floors where the game links them. Cells next to walls cost a little more, so paths keep off walls.
- Drops off ledges up to 3 m are one way. `allow_drops=False` turns them off.
- `use_ladders=False` avoids climbs and vertical links.
- Typical timings: load about 10 ms per map, a path 3 to 22 ms, a sight test about 0.03 ms.
- Self test: `python work\nav\tools\selftest.py`. All 12 maps pass: every spawn and objective is reachable.

## Limits

- `NavMap.line_of_sight` is approximate. It uses grid heights, treats unpainted cells and walls as solid, and knows nothing about windows, railings or ceilings. The brain no longer uses it when the collision mesh data is present (`nav-los.md`).
- The grid is the area the game's designers marked for AI. Players can stand in a few places outside it; bots will not go there.
- Real ladders that have no steep run in the grid are not modelled beyond the game's links.
- Precise sight tests from the island collision mesh (ISLE chunk): `work\nav\los`, documented in `nav-los.md`.
