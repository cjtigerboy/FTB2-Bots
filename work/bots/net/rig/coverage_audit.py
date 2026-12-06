"""Map coverage of one or more runs: how much of the ground the bots can walk on they actually
visit, and where the dead zones are (read only).

  python rig\\coverage_audit.py <run dir> [<run dir> ...] [--json] [--out FILE] [--zones N]
  (run from work\\bots\\net; each <run dir> holds bot-NN.notes.jsonl or bot-NN.jsonl)

The positions are the bots' 1 Hz notes "pos <x> <y> <z> <state> alive ..." (brain metres, read
as rig\\lane_audit.py reads them). The ground is the map's nav as the bots plan on it (the
runner's floors, slides, joins and links, then its mesh mask: brain\\lane_data.py dress() and
_Ground), cut to the walkable cells joined to the spawn areas of the mode.

* The ground is cut into TILE_M squares per floor (FLOOR_M bands of height); a tile counts when
  it holds MIN_CELLS walkable cells or more (slivers along walls are left out).
* A tile is visited when an alive bot stood in it: the 1 Hz samples of one bot are joined by
  straight steps of STEP_M when they are no more than JOIN_M apart (a bot runs about 5 m a
  second), each step marks its tile, and the second between two samples is shared out along
  them.
* Per map and mode (all runs given added up), per team and all together: the share of tiles
  visited, the share visited for at least BUSY_S bot-seconds, and how few tiles hold half and
  four fifths of all alive time.
* Dead zones: tiles nobody visited, joined (side by side or corner to corner, the same floor or
  the one next to it, within one BLOCK_M square of a fixed grid, so that a zone is one place and
  not half the map) into areas; the largest are listed with their area, middle (brain metres
  and game units), floor height, and how far they are from the nearest stored lane and from
  each team's base. The share of the ground in dead zones is given too.
* Dead regions, the wider picture: the BLOCK_M squares with REGION_DEAD of their ground
  unvisited, joined side by side; the largest are listed with their unvisited ground and the
  span they cover.
"""
import argparse
import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.normpath(os.path.join(HERE, '..'))
if NET not in sys.path:
    sys.path.insert(0, NET)

from rig import lane_audit as LA  # noqa: E402

TILE_M = 5.0           # side of a coverage tile
FLOOR_M = 2.5          # height band of one floor
MIN_CELLS = 5          # walkable 1 m cells a tile needs to count
STEP_M = 1.0           # samples are joined by steps this long
JOIN_M = 12.0          # ... when no further apart than this (more is a respawn or a teleport)
BUSY_S = 5.0           # bot-seconds in a tile for it to count as played in, not passed through
MIN_ZONE_TILES = 3     # a dead zone this small is not listed
BLOCK_M = 20.0         # a dead zone is cut at the lines of a grid this wide, so it names one place
ZONES = 8              # dead zones listed per map and mode
REGION_DEAD = 0.6      # a BLOCK_M square with this share of its ground unvisited is part of a dead region
REGION_MIN_M2 = 40     # ... when it holds this much ground
REGIONS = 4            # dead regions listed per map and mode
SIDES = LA.SIDES
NAMES = LA.NAMES


# ---------------------------------------------------------------------- ground
def ground(map_id, mode):
    """{tile: walkable cells} of the ground joined to the spawn areas of the mode, the spawn-area
    middles per team (brain metres), and the stored lanes of the mode (point lists, or [])."""
    ld = LA.lane_data()
    from brain.worldmap import load_map
    world = load_map(map_id, mode)
    gr = ld._Ground(world)
    nav = gr.nav
    comps = set()
    homes = {}
    for side in SIDES:
        pts = world.spawn_points(side) or []
        for p in pts:
            n = gr.node((p.x, p.y, p.z) if hasattr(p, 'x') else p)
            if n is not None:
                comps.add(nav.component(n))
        if pts:
            homes[side] = ld._centroid([(p.x, p.y, p.z) if hasattr(p, 'x') else p for p in pts])
    comps.discard(None)
    tiles = collections.Counter()
    for g in nav.grids:
        for o in range(g.size):
            if not g.walk[o]:
                continue
            n = g.base + o
            if nav.component(n) not in comps:
                continue
            x, y, z = gr.metres(n)
            tiles[tile_of(x, y, z)] += 1
    tiles = {k: v for k, v in tiles.items() if v >= MIN_CELLS}
    s = ld.load(map_id, mode)
    lanes = [lane for lane in s['lanes']] if s else []
    return tiles, homes, lanes


def tile_of(x, y, z):
    return (int(math.floor(x / TILE_M)), int(math.floor(y / TILE_M)), int(math.floor(z / FLOOR_M)))


def snap(tiles, x, y, z):
    """The counted tile a position stands in: its own floor band, else the band above or below."""
    k = tile_of(x, y, z)
    if k in tiles:
        return k
    for dz in (-1, 1):
        j = (k[0], k[1], k[2] + dz)
        if j in tiles:
            return j
    return None


# ---------------------------------------------------------------------- score
def visits(tiles, samples):
    """{side: {tile: bot-seconds}} from alive samples (t, bot, side, x, y, z)."""
    out = {side: collections.Counter() for side in SIDES}
    by_bot = collections.defaultdict(list)
    for s in samples:
        by_bot[(s[1], s[2])].append(s)
    for (_, side), ss in by_bot.items():
        ss.sort()
        acc = out.setdefault(side, collections.Counter())
        for a, b in zip(ss, ss[1:]):
            dt = b[0] - a[0]
            d = math.hypot(b[3] - a[3], b[4] - a[4])
            if dt <= 0 or dt > 2.5 or d > JOIN_M:
                k = snap(tiles, a[3], a[4], a[5])
                if k is not None:
                    acc[k] += 1.0
                continue
            n = max(1, int(math.ceil(d / STEP_M)))
            share = dt / float(n)
            for i in range(n):
                f = (i + 0.5) / n
                k = snap(tiles, a[3] + (b[3] - a[3]) * f, a[4] + (b[4] - a[4]) * f, a[5] + (b[5] - a[5]) * f)
                if k is not None:
                    acc[k] += share
        if ss:
            k = snap(tiles, ss[-1][3], ss[-1][4], ss[-1][5])
            if k is not None:
                acc[k] += 1.0
    return out


def held_by(time, share):
    """The fewest tiles that hold `share` of all the time, as a share of the tiles visited."""
    vals = sorted(time.values(), reverse=True)
    total = sum(vals)
    if not total:
        return 0.0
    acc, n = 0.0, 0
    for v in vals:
        acc += v
        n += 1
        if acc >= share * total:
            break
    return n / float(len(vals))


def block(k):
    n = int(round(BLOCK_M / TILE_M))
    return (k[0] // n, k[1] // n)


def zones(tiles, seen, homes, lanes, limit=ZONES):
    """Areas of tiles nobody visited, largest first."""
    dead = {k for k in tiles if k not in seen}
    left, out = set(dead), []
    while left:
        k = left.pop()
        group, stack = [k], [k]
        while stack:
            a = stack.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        j = (a[0] + dx, a[1] + dy, a[2] + dz)
                        if j in left and block(j) == block(k):
                            left.discard(j)
                            group.append(j)
                            stack.append(j)
        if len(group) < MIN_ZONE_TILES:
            continue
        cells = sum(tiles[j] for j in group)
        cx = sum((j[0] + 0.5) * TILE_M * tiles[j] for j in group) / cells
        cy = sum((j[1] + 0.5) * TILE_M * tiles[j] for j in group) / cells
        cz = sum((j[2] + 0.5) * FLOOR_M * tiles[j] for j in group) / cells
        xs = [j[0] for j in group]
        ys = [j[1] for j in group]
        lane_d = None
        for lane in lanes:
            for p in lane:
                d = math.hypot(p[0] - cx, p[1] - cy)
                if lane_d is None or d < lane_d:
                    lane_d = d
        out.append({
            'tiles': len(group), 'area_m2': cells,
            'middle': [round(cx, 1), round(cy, 1), round(cz, 1)],
            'middle_game': [round(cx * 10), round(cz * 10), round(cy * 10)],
            'span': [round(min(xs) * TILE_M), round(max(xs) * TILE_M + TILE_M),
                     round(min(ys) * TILE_M), round(max(ys) * TILE_M + TILE_M)],
            'lane_m': None if lane_d is None else round(lane_d),
            'base_m': {side: round(math.hypot(h[0] - cx, h[1] - cy)) for side, h in homes.items()},
        })
    out.sort(key=lambda z: -z['area_m2'])
    return out[:limit]


def regions(tiles, seen, homes, limit=REGIONS):
    """Groups of neighbouring BLOCK_M squares whose ground is mostly unvisited, largest first."""
    ground, dead = collections.Counter(), collections.Counter()
    for k, cells in tiles.items():
        b = block(k)
        ground[b] += cells
        if k not in seen:
            dead[b] += cells
    bad = {b for b, g in ground.items() if g >= REGION_MIN_M2 and dead[b] >= REGION_DEAD * g}
    out = []
    while bad:
        b = bad.pop()
        group, stack = [b], [b]
        while stack:
            a = stack.pop()
            for j in ((a[0] + 1, a[1]), (a[0] - 1, a[1]), (a[0], a[1] + 1), (a[0], a[1] - 1)):
                if j in bad:
                    bad.discard(j)
                    group.append(j)
                    stack.append(j)
        area = sum(dead[j] for j in group)
        cx = sum((j[0] + 0.5) * BLOCK_M * dead[j] for j in group) / float(area)
        cy = sum((j[1] + 0.5) * BLOCK_M * dead[j] for j in group) / float(area)
        out.append({'area_m2': area, 'blocks': len(group),
                    'span': [round(min(j[0] for j in group) * BLOCK_M), round((max(j[0] for j in group) + 1) * BLOCK_M),
                             round(min(j[1] for j in group) * BLOCK_M), round((max(j[1] for j in group) + 1) * BLOCK_M)],
                    'middle': [round(cx), round(cy)], 'middle_game': [round(cx * 10), round(cy * 10)],
                    'base_m': {side: round(math.hypot(h[0] - cx, h[1] - cy)) for side, h in homes.items()}})
    out.sort(key=lambda r: -r['area_m2'])
    return out[:limit]


def score(tiles, samples, homes, lanes, limit=ZONES):
    v = visits(tiles, samples)
    total = collections.Counter()
    for side in SIDES:
        total.update(v[side])
    n = float(len(tiles)) or 1.0
    area = sum(tiles.values())

    def shares(time):
        seen = {k for k, s in time.items() if s > 0 and k in tiles}
        busy = {k for k in seen if time[k] >= BUSY_S}
        return {'visited': len(seen) / n, 'busy': len(busy) / n,
                'visited_area': sum(tiles[k] for k in seen) / float(area or 1),
                'half_in': held_by(time, 0.5), 'most_in': held_by(time, 0.8),
                'bot_s': round(sum(time.values()), 1)}

    out = {'tiles': len(tiles), 'area_m2': area, 'all': shares(total),
           'teams': {side: shares(v[side]) for side in SIDES}}
    out['zones'] = zones(tiles, {k for k, s in total.items() if s > 0}, homes, lanes, limit)
    out['regions'] = regions(tiles, {k for k, s in total.items() if s > 0}, homes)
    out['zoned_area'] = sum(z['area_m2'] for z in zones(tiles, {k for k, s in total.items() if s > 0},
                                                         homes, lanes, limit=10 ** 6)) / float(area or 1)
    return out


def audit(runs, limit=ZONES, load=ground):
    """[{map, mode, runs, ...score}] over the given runs, one entry per map and mode played."""
    merged = collections.OrderedDict()
    for run in runs:
        for key, d in LA.read_run(run).items():
            m = merged.setdefault(key, {'samples': [], 'runs': []})
            tag = os.path.basename(os.path.normpath(run))
            m['samples'].extend((t, '%s/%s' % (tag, bot), side, x, y, z) for t, bot, side, x, y, z in d['samples'])
            m['runs'].append(tag)
    out = []
    for (map_id, mode), m in merged.items():
        tiles, homes, lanes = load(map_id, mode)
        r = score(tiles, m['samples'], homes, lanes, limit)
        r.update({'map': map_id, 'mode': mode, 'runs': m['runs']})
        out.append(r)
    return out


# ---------------------------------------------------------------------- card
def pct(v):
    return '%.0f %%' % (100.0 * v)


def card(results, title=''):
    lines = ['coverage audit: %s' % title]
    if not results:
        lines.append('- no "map:" and "pos" notes in the folder(s) (pos_log off?)')
    for r in results:
        a = r['all']
        lines.append('%s %s: %d runs, %.0f alive bot-seconds; ground %d m2 in %d tiles of %.0f m' % (
            r['map'], r['mode'], len(r['runs']), a['bot_s'], r['area_m2'], r['tiles'], TILE_M))
        lines.append('- visited %s of the tiles (%s of the area), %s for %.0f bot-seconds or more; '
                     'half the time in %s of the visited tiles, four fifths in %s' % (
                         pct(a['visited']), pct(a['visited_area']), pct(a['busy']), BUSY_S,
                         pct(a['half_in']), pct(a['most_in'])))
        lines.append('- by team: ' + '; '.join('%s visited %s, %s for %.0f s or more' % (
            NAMES[s], pct(r['teams'][s]['visited']), pct(r['teams'][s]['busy']), BUSY_S) for s in SIDES))
        lines.append('- never visited: %s of the area in areas of %d tiles or more' % (
            pct(r['zoned_area']), MIN_ZONE_TILES))
        if r['regions']:
            lines.append('- dead regions (%.0f m squares with %s of their ground unvisited, joined):' % (BLOCK_M, pct(REGION_DEAD)))
            for g in r['regions']:
                lines.append('  %5d m2 unvisited, x %d..%d y %d..%d m (game x %d..%d, z %d..%d); SEAL base %s m, Mercenary base %s m' % (
                    g['area_m2'], g['span'][0], g['span'][1], g['span'][2], g['span'][3],
                    g['span'][0] * 10, g['span'][1] * 10, g['span'][2] * 10, g['span'][3] * 10,
                    g['base_m'].get('seal', '-'), g['base_m'].get('terr', '-')))
        lines.append('- the largest dead zones:')
        for z in r['zones']:
            lines.append('  %4d m2 around (%.0f, %.0f) m, game (%d, %d, %d), x %d..%d y %d..%d m; '
                         'nearest lane %s m; SEAL base %s m, Mercenary base %s m' % (
                             z['area_m2'], z['middle'][0], z['middle'][1], z['middle_game'][0],
                             z['middle_game'][1], z['middle_game'][2], z['span'][0], z['span'][1],
                             z['span'][2], z['span'][3], '-' if z['lane_m'] is None else z['lane_m'],
                             z['base_m'].get('seal', '-'), z['base_m'].get('terr', '-')))
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description='Map coverage of runs from their 1 Hz position notes.')
    ap.add_argument('runs', nargs='+', help='run or session folders (one map and mode are added up over all)')
    ap.add_argument('--json', action='store_true', help='the numbers as one JSON line')
    ap.add_argument('--out', help='also write the output to this file')
    ap.add_argument('--zones', type=int, default=ZONES, help='dead zones listed per map and mode')
    a = ap.parse_args(argv)
    results = audit(a.runs, a.zones)
    title = ', '.join(os.path.basename(os.path.normpath(r)) for r in a.runs)
    text = json.dumps(results, sort_keys=True) if a.json else '\n'.join(card(results, title))
    print(text)
    if a.out:
        with open(a.out, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(text + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
