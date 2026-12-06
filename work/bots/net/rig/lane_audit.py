"""Lane coverage of a run, from the bots' 1 Hz position notes (read only).

  python rig\\lane_audit.py <run dir> [--json] [--out FILE] [--lanes DIR]
  (run from work\\bots\\net; <run dir> holds bot-NN.notes.jsonl or bot-NN.jsonl: a rig run or a
  session folder of the package)

Reads the notes "pos <x> <y> <z> <brain state> <alive|dead> goal <x> <y>" (metres, x = game x / 10,
y = game z / 10, z = height; the manager writes one per spawned bot per second with pos_log on),
the "map:" note, the team from the lobby note and the round starts ("new round", "round reset",
and the first "spawned" note of the map for its first round). The lanes are the stored ones (brain\\data\\lanes, brain\\lane_data.py);
nothing of the nav or the mesh is needed.

Per map and mode played, per team:
* the share of the alive time spent within 30 m of where the bot itself started the round (its
  first position of the round: this also counts spawn places away from the base areas);
* where the alive time went: within 30 m of the own base, of the enemy base, on each lane (within
  LANE_M of one lane only, same floor), on a stretch several lanes share, on no lane;
* traffic by lane: the time on lanes with the shared stretches counted for the lane the bot came
  off (or, before it was on one, the lane it goes onto next) - the number the sims report;
* lanes used per round (a lane counts with LANE_USED_S seconds of the team on it; the last round
  of a run is cut short and left out when there are others);
* seconds from the round start until the first bot of the team passes the middle of each lane
  (median over the rounds where one did, and in how many rounds).
The first line of each block is the share of all alive bot time within 30 m of either base.
A map and mode without stored lanes gets one line saying so.
"""
import argparse
import collections
import glob
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BOTS = os.path.normpath(os.path.join(HERE, '..', '..'))

BASE_M = 30.0          # the base area around the middle of a spawn area
LANE_M = 8.0           # a bot this close to a lane's line is on the lane
FLOOR_M = 4.0          # ... on the same floor
LANE_USED_S = 5.0      # seconds of a team on a lane in a round for the lane to count as used
ROUND_GAP_S = 20.0     # round-start notes of different bots closer than this are one round start
STEP_M = 2.0           # lane lines are filled in to points this close together
SIDES = ('seal', 'terr')
NAMES = {'seal': 'SEALs', 'terr': 'Mercenaries'}
MAP_NOTE = re.compile(r'\(mission \d+, ([a-z0-9-]+) ([A-Z]+)\)')
TEAM_NOTE = re.compile(r"^in the game lobby as '.*' \((SEALs?|Mercenaries|Mercs?)\)")


def lane_data():
    if BOTS not in sys.path:
        sys.path.insert(0, BOTS)
    from brain import lane_data as ld
    return ld


# ----------------------------------------------------------------------- read
def note_files(run):
    """Per bot number: the file its notes are read from (the package's notes file when there is
    one, else the capture log with its rotated part first)."""
    out = collections.OrderedDict()
    for p in sorted(glob.glob(os.path.join(run, 'bot-*.jsonl'))):
        name = os.path.basename(p)
        num = name[4:6]
        if name.endswith('.notes.jsonl'):
            out[num] = [p]
        elif num not in out:
            out[num] = ([p + '.1'] if os.path.isfile(p + '.1') else []) + [p]
    return out


def notes(files):
    """(time, text) of every note, on the clock all bots share (epoch of the log + its seconds)."""
    for p in files:
        ep = 0.0
        with open(p, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                if '"start"' in line and '"epoch"' in line:
                    try:
                        ep = float(json.loads(line)['epoch'])
                    except (ValueError, KeyError, TypeError):
                        pass
                    continue
                if '"note"' not in line:
                    continue
                try:
                    e = json.loads(line)
                    yield ep + float(e['t']), e.get('text', '')
                except (ValueError, KeyError, TypeError):
                    continue


def read_run(run):
    """{(map id, mode): {'samples': [(t, bot, side, x, y, z)], 'starts': [t, ...]}}: alive
    position samples and raw round-start times, per map and mode played (maps without a sample
    are left out)."""
    out = collections.OrderedDict()
    teams = {}
    try:
        with open(os.path.join(run, 'status.json'), encoding='utf-8') as fh:
            for b in json.load(fh).get('bots') or []:
                if b.get('team') in SIDES:
                    teams['%02d' % int(b.get('number', 0))] = b['team']
    except (OSError, ValueError, TypeError):
        pass
    for bot, files in note_files(run).items():
        key, side = None, teams.get(bot)
        for t, x in notes(files):
            if x.startswith('pos '):
                f = x.split()
                if key is None or side is None or len(f) < 6 or f[5] != 'alive':
                    continue
                try:
                    out[key]['samples'].append((t, bot, side, float(f[1]), float(f[2]), float(f[3])))
                except ValueError:
                    pass
            elif x.startswith('map: '):
                m = MAP_NOTE.search(x)
                if m:
                    key = (m.group(1), m.group(2))
                    out.setdefault(key, {'samples': [], 'starts': [], 'first': []})
            elif x.startswith('in the game lobby as '):
                m = TEAM_NOTE.match(x)
                if m:
                    side = 'seal' if m.group(1).startswith('SEAL') else 'terr'
            elif key is not None and (x.startswith('new round') or x.startswith('round reset')):
                out[key]['starts'].append(t)
            elif key is not None and x.startswith('spawned '):
                out[key]['first'].append(t)
    for key in [k for k, d in out.items() if not d['samples']]:
        del out[key]
    for d in out.values():
        if d['first']:                      # the first round of a map has no round note
            d['starts'].append(min(d.pop('first')))
    return out


def round_starts(times):
    out = []
    for t in sorted(times):
        if not out or t - out[-1] > ROUND_GAP_S:
            out.append(t)
    return out


# ---------------------------------------------------------------------- lanes
class Lane:
    """One stored lane as a filled-in line: points (x, y, z, metres along the lane)."""

    def __init__(self, points):
        self.pts = []
        along = 0.0
        for a, b in zip(points, points[1:]):
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            n = max(1, int(math.ceil(d / STEP_M)))
            for k in range(n):
                f = k / float(n)
                self.pts.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f,
                                 a[2] + (b[2] - a[2]) * f, along + d * f))
            along += d
        last = points[-1]
        self.pts.append((last[0], last[1], last[2], along))
        self.length = along
        self.cells = collections.defaultdict(list)
        for p in self.pts:
            self.cells[(int(p[0] // LANE_M), int(p[1] // LANE_M))].append(p)

    def along(self, x, y, z):
        """Metres along the lane of its nearest point within LANE_M on the same floor, or None."""
        cx, cy = int(x // LANE_M), int(y // LANE_M)
        best, bd = None, LANE_M
        for ix in (cx - 1, cx, cx + 1):
            for iy in (cy - 1, cy, cy + 1):
                for p in self.cells.get((ix, iy), ()):
                    d = math.hypot(p[0] - x, p[1] - y)
                    if d < bd and abs(p[2] - z) < FLOOR_M:
                        best, bd = p[3], d
        return best


def where(lanes, x, y, z):
    """(lane index, 'shared' or 'off'; {lane index: metres along it}) for a position."""
    on = {}
    for i, lane in enumerate(lanes):
        a = lane.along(x, y, z)
        if a is not None:
            on[i] = a
    if not on:
        return 'off', on
    return (next(iter(on)) if len(on) == 1 else 'shared'), on


# ---------------------------------------------------------------------- score
def score(lane_set, samples, starts):
    """The numbers of one map and mode. lane_set: lane_data.load()'s answer or None (then only
    the sample count); samples: (t, bot, side, x, y, z) of alive bots; starts: round starts."""
    out = {'samples': len(samples), 'rounds': len(starts), 'lanes': 0, 'near_bases': None, 'teams': {}}
    if not lane_set:
        return out
    lanes = [Lane(p) for p in lane_set['lanes']]
    base = {'seal': lane_set['seal'], 'terr': lane_set['terr']}
    out['lanes'] = len(lanes)
    out['lane_m'] = [round(l.length) for l in lanes]
    n_all = near_all = 0
    last_round = len(starts) - 1
    for side in SIDES:
        other = 'terr' if side == 'seal' else 'seal'
        mine = sorted(s for s in samples if s[2] == side)
        time_in = collections.Counter()          # own base, enemy base, lane index, shared, off
        traffic = collections.Counter()
        used = collections.defaultdict(collections.Counter)     # round -> lane -> samples
        first_mid = collections.defaultdict(dict)                # lane -> round -> seconds
        track = {}                                               # bot -> [last lane, waiting, round]
        began, near_start = {}, 0                                # (bot, round) -> first position
        for t, bot, _, x, y, z in mine:
            n_all += 1
            r = -1
            for k, s in enumerate(starts):
                if s <= t:
                    r = k
            bx, by = began.setdefault((bot, r), (x, y))
            near_start += math.hypot(x - bx, y - by) < BASE_M
            if math.hypot(x - base[side][0], y - base[side][1]) < BASE_M:
                time_in['own base'] += 1
                near_all += 1
                continue
            if math.hypot(x - base[other][0], y - base[other][1]) < BASE_M:
                time_in['enemy base'] += 1
                near_all += 1
                continue
            k, on = where(lanes, x, y, z)
            time_in[k] += 1
            for i, a in on.items():
                # the SEALs walk a lane from its start, the Mercenaries from its end
                gone = a if side == 'seal' else lanes[i].length - a
                if r >= 0 and gone >= lanes[i].length * 0.5 and r not in first_mid[i]:
                    first_mid[i][r] = t - starts[r]
            if isinstance(k, int) and r >= 0:
                used[r][k] += 1
            tr = track.setdefault(bot, [None, 0, r])
            if tr[2] != r:
                tr[0], tr[1], tr[2] = None, 0, r
            if isinstance(k, int):
                traffic[k] += 1 + tr[1]
                tr[0], tr[1] = k, 0
            elif k == 'shared':
                if tr[0] is None:
                    tr[1] += 1
                else:
                    traffic[tr[0]] += 1
        n = float(len(mine)) or 1.0
        tot = float(sum(traffic.values())) or 1.0
        full = [r for r in range(len(starts)) if r != last_round] or list(range(len(starts)))
        mids = []
        for i in range(len(lanes)):
            v = sorted(first_mid[i].values())
            mids.append({'rounds': len(v), 'median_s': round(v[len(v) // 2], 1) if v else None})
        out['teams'][side] = {
            'samples': len(mine),
            'near_start': near_start / n,
            'own_base': time_in['own base'] / n, 'enemy_base': time_in['enemy base'] / n,
            'on_lane': [time_in[i] / n for i in range(len(lanes))],
            'shared': time_in['shared'] / n, 'no_lane': time_in['off'] / n,
            'traffic': [traffic[i] / tot for i in range(len(lanes))],
            'lanes_used': [sum(1 for v in used[r].values() if v >= LANE_USED_S) for r in full],
            'first_past_middle': mids,
        }
    out['near_bases'] = near_all / float(n_all) if n_all else None
    return out


def audit(run, data_dir=None):
    ld = lane_data()
    out = []
    for (map_id, mode), d in read_run(run).items():
        r = score(ld.load(map_id, mode, data_dir), d['samples'], round_starts(d['starts']))
        r['map'], r['mode'] = map_id, mode
        out.append(r)
    return out


# ----------------------------------------------------------------------- card
def pct(v):
    return '%.1f %%' % (100.0 * v)


def card(results, run=''):
    lines = ['lane audit: %s' % run]
    if not results:
        lines.append('- no "map:" and "pos" notes in this folder (pos_log off?)')
    for r in results:
        lines.append('%s %s: %d alive bot-seconds, %d rounds, %d stored lanes%s' % (
            r['map'], r['mode'], r['samples'], r['rounds'], r['lanes'],
            ' (%s m)' % ', '.join('%d' % v for v in r['lane_m']) if r['lanes'] else ''))
        if not r['lanes']:
            lines.append('- no stored lanes for this map and mode')
            continue
        lines.append('- within %d m of either base: %s of alive bot time' % (
            BASE_M, pct(r['near_bases']) if r['near_bases'] is not None else '-'))
        for side in SIDES:
            t = r['teams'][side]
            if not t['samples']:
                lines.append('- %s: no samples' % NAMES[side])
                continue
            lines.append('- %s (%d s): within %d m of its own start %s; own base %s, enemy base %s, lanes %s, '
                         'shared stretches %s, no lane %s' % (
                NAMES[side], t['samples'], BASE_M, pct(t['near_start']), pct(t['own_base']), pct(t['enemy_base']),
                ' / '.join(pct(v) for v in t['on_lane']), pct(t['shared']), pct(t['no_lane'])))
            lines.append('  traffic by lane %s; lanes used per round %s; first past the middle %s' % (
                ' / '.join('%.0f %%' % (100.0 * v) for v in t['traffic']),
                ' '.join('%d' % v for v in t['lanes_used']) or '-',
                ' / '.join('%s s (%d rounds)' % (m['median_s'], m['rounds']) if m['rounds'] else 'never'
                           for m in t['first_past_middle'])))
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description='Lane coverage of a run from its 1 Hz position notes.')
    ap.add_argument('run', help='a run or session folder with bot-NN.notes.jsonl or bot-NN.jsonl')
    ap.add_argument('--json', action='store_true', help='the numbers as one JSON line')
    ap.add_argument('--out', help='also write the output to this file')
    ap.add_argument('--lanes', help='a folder of lane files (default: brain\\data\\lanes)')
    a = ap.parse_args(argv)
    results = audit(a.run, a.lanes)
    text = json.dumps(results, sort_keys=True) if a.json else '\n'.join(
        card(results, os.path.basename(os.path.normpath(a.run))))
    print(text)
    if a.out:
        with open(a.out, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(text + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
