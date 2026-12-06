"""One fixed scorecard per rig run, from the run's logs, streamed (one bot log at a time, line by
line). Same lines every time so runs compare at a glance; per-run numbers are per bot-minute or
shares, with the run length beside them.

  python rig\\quick_audit.py <run dir> [--map MAP_ID] [--commit TEXT] [--out FILE]
  (run from work\\bots\\net; without --map the map is the one most of the bots' "map:" notes name)

Card lines: run, commit, map and mode, minutes, rounds; joins and drops; returns to life outside
a round start; bullet Hits with the mesh line blocked (and explosive Hits apart); kills per
minute, Hits per round fired, first Hit to death; bunched share, longest stall, fail-safe stages
with the top two places; stick changes, blips, reversals and pulls per moving bot-minute, net
route speed; bomb: first pickup per round, plants with the planter's spot, defuses; time within
30 m of the bases; tick p95; the three worst moments (longest stall, worst thrash stretch,
first blocked-line Hit).
"""
import collections
import glob
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..', 'nav'))
from ftb2proto.capture import read_capture  # noqa: E402
from ftb2proto.messages import parse_messages  # noqa: E402

# body state on the wire -> eye height (units): the runner's own table (bot_runner.EYE x 10 by
# soldier_wire.STATE_STANCE). Until FTB218b crouch and prone read 11.0 and 3.0 here, and a prone
# bot's line 0.1 above a stall counter was "blocked" for the card alone. 37 and 38 are the moving
# states (crouched walk, crawl): without them a crouch-walking shooter read as standing (FTB218c)
EYE = {1: 10.5, 2: 16.0, 3: 3.5, 37: 10.5, 38: 3.5}
CHEST = 12.0


def stance_state(old, record):
    """The stance state after a body state record (field 36). The record also carries actions
    (a hit reaction 25, a use 39, a death 11): those leave the stance as it was, as the runner
    reads them (FTB218d: a crouched bot that had just been hit read as standing here, and its
    line over a roof edge was "blocked" for the card alone)."""
    s = bytes(record)[0]
    return s if s in EYE else old
EXPLOSIVE = {121, 122, 123, 125, 126, 129, 137, 143, 145, 151, 152, 153, 158, 164, 168, 171, 172, 180}
LAG_S = 0.15                           # a victim position older than this is "lag" for the wall check
BETWEEN_S = 0.5                        # two victim updates this close place him at the moment of a Hit (FTB218)
ROUND_GAP_S = 20.0
BUNCH_M, BUNCH_N = 6.0, 3
BASE_M = 30.0
STALL_M = 3.0
HIT_NOTE = re.compile(r'^hit (\d+) at ([\d.]+) m')



def blocked_detail(mesh, bot, th, victim, eye, hh, p0, t0, p1, t1, p):
    """One card line for a blocked-line Hit: the points, and the surface each line stops at
    (FTB218b: a flagged Hit explains itself, no second pass over the raw logs)."""
    def stop(q):
        try:
            r = mesh._cast(eye, q, False, getattr(mesh, 'sight_skip', None))
            if r is None:
                return 'clear'
            k, tri = r
            return 'stops at (%.1f, %.1f, %.1f), surface %02x, %d %% of the way' % (
                eye[0] + (q[0] - eye[0]) * k, eye[1] + (q[1] - eye[1]) * k, eye[2] + (q[2] - eye[2]) * k,
                (mesh.mat[tri] >> 8) & 0xFF, round(100 * k))
        except Exception:
            return 'not traced'
    out = ['bot %s %s eye (%.1f, %.1f, %.1f), soldier %s last seen %.2f s before at (%.1f, %.1f, %.1f), height %.1f' % (
        (bot, hhmm(th)) + tuple(eye) + (victim, th - t0) + tuple(p0) + (hh,))]
    out.append('head line %s' % stop((p0[0], p0[1] + hh, p0[2])))
    out.append('chest line %s' % stop((p0[0], p0[1] + hh * 0.7, p0[2])))
    if p1 is None:
        out.append('no later update of him')
    elif p is None:
        out.append('next update %.2f s after the Hit: too far apart to place him' % (t1 - th))
    else:
        out.append('at the moment of the Hit (%.1f, %.1f, %.1f): head %s; chest %s' % (
            tuple(p) + (stop((p[0], p[1] + hh, p[2])), stop((p[0], p[1] + hh * 0.7, p[2])))))
    return '; '.join(out)

def place_at(p0, t0, p1, t1, th):
    """Where a soldier was at th, on the straight line between his updates (p0, t0) and (p1, t1):
    the card's position for a Hit is his LAST update, up to LAG_S old, and a running man covers
    7 units in that time, three times the width of a stall post (FTB218). None when the two
    updates are too far apart to say."""
    if t1 <= t0 or t1 - t0 > BETWEEN_S or not t0 <= th <= t1:
        return None
    k = (th - t0) / (t1 - t0)
    return tuple(p0[i] + (p1[i] - p0[i]) * k for i in range(3))

def hhmm(t):
    return time.strftime('%H:%M:%S', time.localtime(t))


def map_note(text):
    """(map, mode) a bot's "map:" note names, or None. The note of a guess is not counted: a bot
    that has heard nothing yet logs "map: nothing announced yet, assuming <the fallback>" and may
    load it, before "map: the fallback was wrong, switching to ..." (FTB211)."""
    if 'nothing announced yet' in text:
        return None
    m = re.search(r'\(mission \d+, ([a-z-]+) ([A-Z]+)\)', text)
    return (m.group(1), m.group(2)) if m else None


def pick_map(votes, given=None):
    """The run's map and mode: the one most "map:" notes name (the first seen on a tie); the
    mode of the given map when the caller named the map."""
    if given:
        modes = [(n, mode) for (name, mode), n in votes.items() if name == given]
        return given, (max(modes)[1] if modes else '')
    if not votes:
        return None, ''
    top = max(votes.values())
    return next(k for k, n in votes.items() if n == top)


def bot_files(run):
    """Per bot: its log files oldest first (a rotated .1 holds the older part)."""
    out = collections.OrderedDict()
    for p in sorted(glob.glob(os.path.join(run, 'bot-*.jsonl'))):
        if p.endswith('.notes.jsonl'):
            continue                                 # the package's notes file (read by notes())
        parts = [p + '.1'] if os.path.isfile(p + '.1') else []
        out[os.path.basename(p)[4:6]] = parts + [p]
    return out


def epoch_of(files):
    for p in files[::-1] + files:
        with open(p, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                if '"start"' in line:
                    try:
                        return json.loads(line)['epoch']
                    except ValueError:
                        break
    return None


def notes(files, ep):
    """Notes, from the package's bot-NN.notes.jsonl when there is one (the full set; the capped
    capture log keeps only its own part), else from the capture log itself."""
    base = files[-1]
    side = base[:-len('.jsonl')] + '.notes.jsonl'
    if os.path.isfile(side):
        files = [side]
    for p in files:
        with open(p, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                if '"note"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                yield ep + e['t'], e.get('text', '')


def frames(files, ep):
    """(time, direction, message) for every message, reliable re-sends of our own blocks once."""
    for p in files:
        seen = set()
        for _, dg in read_capture(p):
            if dg.frame is None:
                continue
            blocks = dg.frame.blocks or []
            pls = [b.payload for b in blocks] if blocks else [dg.frame.payload]
            seqs = [getattr(b, 'seq', None) for b in blocks] if blocks else [None]
            for pl, sq in zip(pls, seqs):
                if dg.direction == 'send' and sq is not None:
                    if (dg.frame.channel, sq) in seen:
                        continue
                    seen.add((dg.frame.channel, sq))
                try:
                    ms = parse_messages(pl)
                except Exception:
                    continue
                for m in ms:
                    yield ep + dg.t, dg.direction, m


def octant(s):
    return math.atan2(s[1], s[0])


def main(argv):
    run = argv[0]
    opt = {}
    for k in ('--map', '--commit', '--out', '--victim'):
        if k in argv:
            opt[k] = argv[argv.index(k) + 1]
    stats = {}
    try:
        stats = json.load(open(os.path.join(run, 'stats.json'), encoding='utf-8'))
    except (OSError, ValueError):
        pass
    bots = bot_files(run)
    map_id, mode = opt.get('--map'), ''
    map_votes = collections.Counter()         # (map, mode) -> notes that name it (FTB211)
    tracks = {}            # bot -> [(t, x, z, alive, y)]
    starts = []
    per = {}
    first = collections.defaultdict(list)    # round start -> pickup times
    bomb_events = []
    hits = dict(total=0, blocked=0, lag=0, moved=0, explosive=0, explosive_blocked=0, first=None, detail=[])
    human = int(opt['--victim']) if '--victim' in opt else None     # a player's soldier (the host's: 4)
    on_human = dict(total=0, blocked=0)
    human_track = []
    watch = collections.Counter()
    watch_at = collections.Counter()
    stick = dict(changes=0, blips=0, reversals=0, pulls=0, moving_s=0.0, worst=(0, None, None))
    speeds = []
    ticks = []
    tick_windows = []      # longest tick of every bot's 30 s stats window (FTB172)
    joins = drops = 0
    kills = 0
    rounds_fired = rounds_hit = 0
    victims = collections.defaultdict(list)
    deaths = collections.defaultdict(list)
    revives = []
    stood = {}                                # FTB202: bot -> times it stood up after a revive
    rv = collections.Counter()                # FTB202: revive notes by kind
    rv_down = []                              # seconds down before each revive
    own_starts = {}                           # bot -> its own round-start notes
    claims = []                               # FTB163: the points each claimed Hit was checked between
    mesh = None
    for b, files in bots.items():
        ep = epoch_of(files) or 0.0
        last_stats = None
        for t, x in notes(files, ep):
            if x.startswith('map: '):
                seen = map_note(x)
                if seen:
                    map_votes[seen] += 1
            if x.startswith('new round') or x.startswith('round reset'):
                starts.append(t)
                own_starts.setdefault(b, []).append(t)
            elif x.startswith('host accepted us'):
                joins += 1
            elif x.startswith('revived by soldier'):
                stood.setdefault(b, []).append(t)
                rv['stood'] += 1
                m = re.search(r'after ([\d.]+) s down', x)
                if m:
                    rv_down.append(float(m.group(1)))
            elif x.startswith('revive asked:'):
                rv['pressed'] += 1
            elif x.startswith('revive requested: soldier'):
                rv['asked'] += 1
            elif x.startswith('revive by soldier') and 'not taken' in x:
                rv['not taken'] += 1
            elif x.startswith('left:') and 'manager stopping' not in x:
                drops += 1
            elif x.startswith('watchdog '):
                st = x.split(' ')[1]
                watch[st] += 1
                m = re.search(r'at \((-?\d+), (-?\d+), (-?\d+)\)', x)
                if m:
                    watch_at[(int(m.group(1)) // 50 * 5, int(m.group(3)) // 50 * 5)] += 1
            elif x.startswith('hit ') and '| live' in x:
                try:
                    v = [float(q) for q in x.split('| live', 1)[1].replace('shown', ' ').replace('target', ' ')
                         .replace('head', ' ').replace('chest', ' ').split()]
                    claims.append((t, b, v))
                except ValueError:
                    pass
            elif x.startswith('kill credited'):
                kills += 1
            elif x.startswith('hit by '):
                victims[b].append(t)
            elif x.startswith('killed by'):
                deaths[b].append(t)
            elif x.startswith('stats '):
                last_stats = x
                try:                             # FTB172: each 30 s stats note's longest tick
                    tick_windows.append(json.loads(x[6:]).get('tick_max_ms'))
                except ValueError:
                    pass
        if last_stats:
            try:
                d = json.loads(last_stats[6:])
                rounds_fired += d.get('rounds', 0)
                rounds_hit += d.get('rounds_hit', 0)
                if 'tick_p95_ms' in d:
                    ticks.append(d['tick_p95_ms'])
            except ValueError:
                pass
        per[b] = ep
    starts.sort()
    rstarts = []
    for t in starts:
        if not rstarts or t - rstarts[-1] > ROUND_GAP_S:
            rstarts.append(t)
    map_id, mode = pick_map(map_votes, map_id)
    if map_id:
        try:
            from runner.sight import load_mesh
            mesh = load_mesh(map_id)
        except Exception:
            mesh = None
    recheck_fail = []
    see = getattr(mesh, "sight", None) or getattr(mesh, "visible", None)    # the bullet's rule (FTB217)
    if mesh is not None:
        for t, b, v in claims:
            live, shown, tgt, hh, ch = tuple(v[0:3]), tuple(v[3:6]), v[6:9], v[9], v[10]
            pts = [(tgt[0], tgt[1] + hh, tgt[2]), (tgt[0], tgt[1] + ch, tgt[2])]
            if not (any(see(live, q) for q in pts) and any(see(shown, q) for q in pts)):
                recheck_fail.append((t, b))
    bases = []
    if map_id:
        try:
            from navmap import NavMap
            nav = NavMap.load(map_id)
            bases = [(p['x'], p['z']) for p in nav.points(mode or 'DEM') if 'tent' in p['name'].lower()]
        except Exception:
            bases = []
    first_bomb = True
    for b, files in bots.items():
        ep = per[b]
        me, st, alive, prev_alive, spawned = {}, 2, True, None, False
        remote = {}
        tr = []
        seq = []                      # (t, stick)
        shot_t = -99.0
        bomb_last = None
        sent_hits = set()
        pend = {}                     # victim -> [(t, eye, height, his last position, its time, note)]

        def settle(obj, p1, t1):
            # a blocked Hit is judged where the victim was at that moment (FTB218)
            for th, eye, hh, p0, t0, rec in pend.pop(obj, []):
                p = place_at(p0, t0, p1, t1, th) if p1 is not None else None
                if p is not None and any(see(eye, (p[0], p[1] + z, p[2])) for z in (hh, hh * 0.7)):
                    hits['moved'] += 1
                else:
                    hits['blocked'] += 1
                    if hits['first'] is None or rec[0] < hits['first'][0]:
                        hits['first'] = rec
                    if len(hits['detail']) < 6:
                        hits['detail'].append(blocked_detail(mesh, rec[1], th, obj, eye, hh, p0, t0, p1, t1, p))
        for t, direction, m in frames(files, ep):
            d = m.decoded
            if m.name in ('FieldUpdate', 'ObjectUpdate') and d is not None and getattr(d, 'cls', None) == 0:
                f = dict(d.fields)
                if direction == 'send':
                    for i in (0, 1, 2):
                        if i in f and isinstance(f[i], float):
                            me[i] = f[i]
                    if 36 in f:
                        try:
                            st = stance_state(st, f[36])
                        except Exception:
                            pass
                    if 30 in f and m.name == 'FieldUpdate':      # an ObjectUpdate to a new peer is an introduction
                        alive = f[30] == 1
                        # a return to life after a death, outside a round start (the first
                        # spawn of a match does not count)
                        if alive and prev_alive is False and spawned and                                 not any(-2.0 <= t - s < 3.0 for s in own_starts.get(b, [])) and                                 not any(abs(t - s) <= 2.0 for s in stood.get(b, [])):   # a revive is not a fault
                            revives.append((t, b))
                        spawned = spawned or alive
                        prev_alive = alive
                    if 33 in f:
                        shot_t = t
                    if 18 in f:
                        s = (f[18], f.get(20, 0))
                        if not seq or seq[-1][1] != s:
                            seq.append((t, s, alive and t - shot_t > 2.0))
                    if 0 in f and len(me) >= 3:
                        tr.append((t, me[0], me[2], alive, me[1]))
                else:
                    q = remote.setdefault(d.obj, {})
                    for i in (0, 1, 2):
                        if i in f and isinstance(f[i], float):
                            q[i] = f[i]
                    if 36 in f:
                        try:
                            q['st'] = stance_state(q.get('st', 2), f[36])
                        except Exception:
                            pass
                    q['t'] = t
                    if d.obj in pend and (0 in f or 2 in f) and len(q) >= 4 and 0 in q and 2 in q:
                        settle(d.obj, (q[0], q.get(1, 0.0), q[2]), t)
                    if human is not None and d.obj == human and first_bomb and len(q) >= 4 and 0 in q:
                        human_track.append((t, q[0], q[2]))
            elif m.name in ('FieldUpdate', 'ObjectUpdate') and d is not None and getattr(d, 'cls', None) == 5 \
                    and direction == 'recv' and first_bomb:
                f = dict(d.fields)
                s = f.get(1)
                if s is not None and s != bomb_last:
                    holder = f.get(2)
                    bomb_events.append((t, s, holder, tuple(f[0]) if 0 in f else None))
                    bomb_last = s
            elif m.name == 'Hit' and direction == 'send' and d is not None:
                key = (round(t, 1), d.victim, d.weapon)
                if key in sent_hits:
                    continue                         # the same Hit, sent to every peer
                sent_hits.add(key)
                vic = remote.get(d.victim, {})
                if len(me) < 3 or len(vic) < 3:
                    continue
                explosive = d.weapon in EXPLOSIVE
                a = (me[0], me[1] + EYE.get(st, 16.0), me[2])
                # the runner's rule: a clear line to his head or to his chest is enough
                h = EYE.get(vic.get('st', 2), 16.0)
                vy = vic.get(1, me[1])
                ok = mesh is None or any(see(a, (vic[0], vy + z, vic[2])) for z in (h, h * 0.7))
                if explosive:
                    hits['explosive'] += 1
                    hits['explosive_blocked'] += not ok
                    continue
                hits['total'] += 1
                if human is not None and d.victim == human:
                    on_human['total'] += 1
                    on_human['blocked'] += not ok
                if not ok:
                    if t - vic.get('t', t) > LAG_S:
                        hits['lag'] += 1
                    else:
                        pend.setdefault(d.victim, []).append((
                            t, a, h, (vic[0], vy, vic[2]), vic.get('t', t),
                            (t, b, round(me[0]), round(me[2]), round(math.dist(a, (vic[0], vy + h, vic[2])) / 10.0, 1))))
        for obj in list(pend):
            settle(obj, None, None)                  # no later update: the Hit stays blocked
        first_bomb = False
        tracks[b] = tr
        # sticks while routing
        for (t0, a, r0), (t1, c, r1) in zip(seq, seq[1:]):
            if r0 and a != (0, 0):
                stick['moving_s'] += min(t1 - t0, 3.0)
            if r1 and a != c:
                stick['changes'] += 1
                if a != (0, 0) and c != (0, 0):
                    da = abs(octant(a) - octant(c))
                    if min(da, 2 * math.pi - da) > math.radians(120) and t1 - t0 < 0.8:
                        stick['reversals'] += 1
        for (t0, a, _), (t1, c, r), (t2, e, _) in zip(seq, seq[1:], seq[2:]):
            if r and c == (0, 0) and a != (0, 0) and e != (0, 0) and t2 - t1 < 0.3:
                stick['blips'] += 1
        j = 0
        for i in range(len(seq)):
            while seq[j][0] < seq[i][0] - 10.0:
                j += 1
            n = i - j
            if n > stick['worst'][0]:
                stick['worst'] = (n, b, seq[i][0])
        # pulls (stick pushed, under 20 % of a run over 0.5 s) and net route speed in 3 s windows
        k = 0
        pushed = {}
        for t, s, r in seq:
            pushed[round(t, 2)] = s != (0, 0) and r
        si = 0
        cur = False
        flags = []
        for t, x, z, al, *_ in tr:
            while si < len(seq) and seq[si][0] <= t:
                cur = seq[si][1] != (0, 0) and seq[si][2]
                si += 1
            flags.append(cur and al)
        i = 0
        while i < len(tr):
            jx = i
            while jx + 1 < len(tr) and flags[jx + 1] and tr[jx + 1][0] - tr[i][0] < 3.0:
                jx += 1
            dt = tr[jx][0] - tr[i][0]
            if flags[i] and dt >= 0.5:
                dist = math.hypot(tr[jx][1] - tr[i][1], tr[jx][2] - tr[i][2]) / 10.0
                if dt >= 2.5:
                    speeds.append(dist / dt)
                if dist / dt < 0.2 * 5.8:
                    stick['pulls'] += 1
            i = jx + 1
            k += 1
    # bunched share, near bases, longest stall: 1 s samples over all bots
    t0 = min((tr[0][0] for tr in tracks.values() if tr), default=0.0)
    t1 = max((tr[-1][0] for tr in tracks.values() if tr), default=0.0)
    team = {}
    for row in stats.get('per_bot', []):
        team['%02d' % row['number']] = row.get('team')
    idx = {b: 0 for b in tracks}
    samples = bunched = near_base = 0
    stall_best = (0.0, None, None, None)
    anchor = {}
    near_stalls = set()                       # (bot, stall start) of stalls over 20 s within 30 m of the player
    hi = 0
    t = t0
    while t < t1:
        live = []
        for b, tr in tracks.items():
            i = idx[b]
            while i + 1 < len(tr) and tr[i + 1][0] <= t:
                i += 1
            idx[b] = i
            if tr and tr[i][0] <= t and t - tr[i][0] < 2.0 and tr[i][3]:
                live.append((b, tr[i][1] / 10.0, tr[i][2] / 10.0))
                an = anchor.get(b)
                if an is None or math.hypot(tr[i][1] / 10.0 - an[1], tr[i][2] / 10.0 - an[2]) > STALL_M:
                    anchor[b] = (t, tr[i][1] / 10.0, tr[i][2] / 10.0)
                elif t - an[0] > stall_best[0]:
                    stall_best = (t - an[0], b, an[0], (round(an[1] * 10), round(an[2] * 10)))
                if an is not None and t - an[0] > 20.0 and human_track:
                    while hi + 1 < len(human_track) and human_track[hi + 1][0] <= t:
                        hi += 1
                    hx, hz = human_track[hi][1] / 10.0, human_track[hi][2] / 10.0
                    if math.hypot(hx - an[1], hz - an[2]) <= 30.0:
                        near_stalls.add((b, round(an[0])))
            else:
                anchor.pop(b, None)
        for b, x, z in live:
            samples += 1
            n = sum(1 for b2, x2, z2 in live if b2 != b and team.get(b2) == team.get(b) and
                    math.hypot(x - x2, z - z2) <= BUNCH_M)
            bunched += n >= BUNCH_N - 1
            near_base += any(math.hypot(x * 10 - bx, z * 10 - bz) <= BASE_M * 10 for bx, bz in bases)
        t += 1.0
    # FTB169: time inside cells a body cannot be in (the runner's own cell test)
    solid = dict(samples=0, inside=0, spells=0, longest=(0, None), cells=collections.Counter())
    if map_id and mesh is not None:
        try:
            from navmap import NavMap
            from runner import levels as LV
            snav = NavMap.load(map_id)
            for b, tr in tracks.items():
                run_s, last_t = 0, None
                t = t0
                i = 0
                while t < t1:
                    while i + 1 < len(tr) and tr[i + 1][0] <= t:
                        i += 1
                    if tr and tr[i][0] <= t and t - tr[i][0] < 2.0 and tr[i][3]:
                        x, z = tr[i][1], tr[i][2]
                        y = tr[i][4] if len(tr[i]) > 4 and tr[i][4] is not None else 0.0
                        # FTB172: the bot's own level (where grids overlap, height 0 found another)
                        n = snav.node_at(x, y, z)
                        n = snav.nearest_node(x, y, z) if n is None else n
                        solid['samples'] += 1
                        if n is not None and LV.cell_solid(snav, mesh, n):
                            solid['inside'] += 1
                            cx, cy, cz = snav.pos(n)
                            solid['cells'][(round(cx), round(cz))] += 1
                            run_s += 1
                            if run_s == 1:
                                solid['spells'] += 1
                            if run_s > solid['longest'][0]:
                                solid['longest'] = (run_s, (round(cx), round(cz)))
                        else:
                            run_s = 0
                    t += 1.0
        except Exception:
            solid['samples'] = 0
    # lethality
    spans = []
    for b, hs in victims.items():
        hs.sort()
        for dt in deaths[b]:
            before = [h for h in hs if dt - 3.0 <= h <= dt]
            if before:
                spans.append(dt - before[0])
    spans.sort()
    # bomb per round
    pickups, plants, defuses = [], [], []
    rs = list(rstarts)
    seen_round = set()
    for t, s, holder, pos in bomb_events:
        r = max([x for x in rs if x <= t], default=None)
        if s == 2 and r is not None and r not in seen_round:
            seen_round.add(r)
            pickups.append(round(t - r))
        elif s == 3:
            plants.append((hhmm(t), pos and tuple(round(v) for v in pos)))
        elif s == 4:
            defuses.append(hhmm(t))
    tot = stats.get('totals', {})
    mins = stats.get('minutes') or (t1 - t0) / 60.0
    alive_min = samples / 60.0
    mv = max(stick['moving_s'] / 60.0, 1e-6)
    speeds.sort()
    top = watch_at.most_common(2)
    card = []
    card.append('### Quick audit %s' % os.path.basename(run.rstrip('\\/')))
    card.append('- run %s, commit %s, %s %s, %.1f min, %d round starts' % (
        os.path.basename(run.rstrip('\\/')), opt.get('--commit', '?'), map_id or '?', mode or '?', mins, len(rstarts)))
    card.append('- joins %d, drops %d (bots leaving before the manager stops)' % (joins, drops))
    card.append('- returns to life outside a round start: %d%s' % (
        len(revives), ' (%s)' % ', '.join('bot %s %s' % (b, hhmm(t)) for t, b in revives[:3]) if revives else ''))
    if rv:
        rv_down.sort()
        card.append('- revives: bots stood up %d (down %s s median), presses on a downed mate %d, downed bots asking %d, revives not taken %d' % (
            rv['stood'], ('%.1f' % rv_down[len(rv_down) // 2]) if rv_down else '-', rv['pressed'], rv['asked'], rv['not taken']))
    card.append('- bullet Hits with the mesh line blocked: %d of %d (%.1f %%), plus %d where the victim position was over %.2f s old and %d clear from where he was at the moment of the Hit (between two updates); explosive Hits %d (%d blocked, legitimate)%s' % (
        hits['blocked'], hits['total'], 100.0 * hits['blocked'] / max(1, hits['total']), hits['lag'], LAG_S, hits['moved'],
        hits['explosive'], hits['explosive_blocked'], '' if mesh is not None else ' [no mesh: not checked]'))
    for line in hits['detail']:
        card.append('  blocked-line Hit: ' + line)
    card.append("- claimed Hits failing a re-check of the runner's own points: %d of %d%s" % (
        len(recheck_fail), len(claims), '' if claims else ' (no points logged: build before FTB163)'))
    card.append('- kills %.2f per minute; Hits per round fired %.3f; first Hit to death median %s s (%d deaths)' % (
        (tot.get('kills', kills) or 0) / max(0.1, mins), rounds_hit / max(1, rounds_fired),
        '%.2f' % spans[len(spans) // 2] if spans else '-', len(spans)))
    card.append('- bunched %.1f %% of alive bot time; longest stall %.0f s (bot %s, %s, at %s); fail-safe stages %s; top places %s' % (
        100.0 * bunched / max(1, samples), stall_best[0], stall_best[1], hhmm(stall_best[2]) if stall_best[2] else '-',
        stall_best[3], dict(sorted(watch.items())), ['(%d, %d) x%d' % (k[0] * 10, k[1] * 10, v) for k, v in top]))
    card.append('- sticks while routing, per moving bot-minute: changes %.0f, blips %.1f, reversals %.1f, pulls %.1f; net route speed median %.1f m/s (%.1f moving bot-min)' % (
        stick['changes'] / mv, stick['blips'] / mv, stick['reversals'] / mv, stick['pulls'] / mv,
        speeds[len(speeds) // 2] if speeds else 0.0, mv))
    if human is not None:
        card.append("- his soldier (%d): bullet Hits on him %d (%.2f per minute), with the mesh line blocked %d; bot stalls over 20 s within 30 m of him: %d" % (
            human, on_human['total'], on_human['total'] / max(0.1, mins), on_human['blocked'], len(near_stalls)))
    carried_rounds, planted_rounds = set(), set()
    for t, st_, holder, pos in bomb_events:
        r = max([x for x in rs if x <= t], default=None)
        if st_ == 2:
            carried_rounds.add(r)
        if st_ == 3:
            planted_rounds.add(r)
    # FTB173: first pickup to plant per round, and carries that end without a plant near a base
    first_pick, to_plant, carries, near_end = {}, [], 0, 0
    prev = None
    for t, st_, holder, pos in bomb_events:
        r = max([x for x in rs if x <= t], default=None)
        if st_ == 2 and r not in first_pick:
            first_pick[r] = t
        if st_ == 3 and first_pick.get(r) is not None:
            to_plant.append(round(t - first_pick[r]))
            first_pick[r] = None                 # one per round
        if prev is not None and prev[1] == 2 and st_ != 3:
            carries += 1
            end = pos or prev[3]
            if end is not None and any(math.hypot(end[0] - bx, end[2] - bz) <= 300.0 for bx, bz in bases):
                near_end += 1
        prev = (t, st_, holder, pos)
    card.append('- carries: first pickup to plant %s s; carries ending without a plant %d, %d of them within 30 m of a base' % (
        sorted(to_plant) or '-', carries, near_end))
    card.append('- plants: rounds with the bomb carried %d, planted %d, carried and never planted %d' % (
        len(carried_rounds), len(planted_rounds & carried_rounds), len(carried_rounds - planted_rounds)))
    card.append('- bomb: first pickup per round %s s after the start; plants %s; defuses %s' % (
        pickups or '-', plants or '-', defuses or '-'))
    card.append('- time within %d m of the bases: %.1f %% of alive bot time (%d bases)' % (
        BASE_M, 100.0 * near_base / max(1, samples), len(bases)))
    if solid['samples']:
        card.append('- inside solid cells: %.1f %% of alive 1 Hz samples, %d spells, longest %d s at %s; top cells %s' % (
            100.0 * solid['inside'] / solid['samples'], solid['spells'], solid['longest'][0], solid['longest'][1],
            solid['cells'].most_common(3)))
    card.append('- tick p95: %s ms (median over bots, %d bots reporting)' % (
        sorted(ticks)[len(ticks) // 2] if ticks else 'not logged', len(ticks)))
    tw = sorted(v for v in tick_windows if v is not None)
    if tw:
        card.append('- longest tick per 30 s window: median %.0f ms, worst %.0f ms, %d of %d windows over 100 ms' % (
            tw[len(tw) // 2], tw[-1], sum(1 for v in tw if v > 100.0), len(tw)))
    try:                                         # the manager's fleet loop (PC rig runs only)
        with open(os.path.join(run, 'status.json'), encoding='utf-8') as fh:
            st = json.load(fh)
        ws = [w for w in st.get('samples_all') or [] if w.get('pass_p95_ms') is not None]
        if ws:
            cpu = sorted(w.get('cpu_pct_one_core', 0.0) for w in ws)
            card.append('- fleet loop: pass p95 worst window %.1f ms (median %.1f), CPU of one core median %.0f %%, worst %.0f %%' % (
                max(w['pass_p95_ms'] for w in ws), sorted(w['pass_p95_ms'] for w in ws)[len(ws) // 2],
                cpu[len(cpu) // 2], cpu[-1]))
    except (OSError, ValueError, TypeError):
        pass
    worst = []
    if stall_best[1]:
        worst.append('longest stall: bot %s at %s, %.0f s near %s' % (stall_best[1], hhmm(stall_best[2]), stall_best[0], stall_best[3]))
    if stick['worst'][1]:
        worst.append('worst thrash: bot %s, %d stick changes in the 10 s before %s' % (
            stick['worst'][1], stick['worst'][0], hhmm(stick['worst'][2])))
    if hits['first']:
        h = hits['first']
        worst.append('blocked-line Hit: bot %s at %s from (%d, %d), %.1f m' % (h[1], hhmm(h[0]), h[2], h[3], h[4]))
    card.append('- worst moments: ' + ('; '.join(worst) if worst else 'none'))
    card.append('- sample: %.1f alive bot-minutes' % alive_min)
    text = '\n'.join(card) + '\n'
    if '--out' in opt:
        with open(opt['--out'], 'a', encoding='utf-8') as fh:
            fh.write(text + '\n')
    sys.stdout.write(text)


if __name__ == '__main__':
    main(sys.argv[1:])
