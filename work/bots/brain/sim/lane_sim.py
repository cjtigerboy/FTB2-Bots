"""Lane coverage in the headless sim, on the real maps.

From the folder that holds the brain package (work\\bots):

    python -m brain.sim.lane_sim --map morocco-market --mode DEMOLITION --seed 1 --seconds 600
    python -m brain.sim.lane_sim --map poppy-field --lanes off --json

A round-based match (dead until the round ends, five-minute rounds, as Clayton's rooms are set)
with full teams, on the nav and collision mesh of one map. Every simulated second it notes where each living bot is:

* near a base: within BASE_M of the middle of either team's spawn area;
* on a lane: within LANE_M of one of its team's routes (brain/lanes.py) and of no other
  ("shared" when two or more routes run there, "off" when none does), outside the base areas;
* traffic by lane: the same, with a shared stretch counted for the lane the bot came off (or,
  before it has been on one, the lane it goes onto next); each lane's share of that;
* bunched: two or more teammates within 6 m.

Also per round: which lanes each team used (LANE_USED_S seconds on a lane's own stretch), the
time until the first shot, and from the feed the kills, bomb pickups, plants and defuses.
The brain sim exercises the brain only; the runner's movement rules are not in it. The nav the
brains plan on carries the runner's floors, slides, joins and links (lane_data.dress), so nobody plans
a way up a slide here either. steady_steer
is switched off here: it leaves stuck recovery to the runner's fail-safe, and without that the
sim's bots stay stuck at corners (rounds of ten minutes).
"""
import argparse
import datetime
import json
import math
import random
import time

from .. import lane_data, lanes, regulars, switches
from ..catalog import Catalog
from ..identity import make_lobby
from ..interface import GameMode, RoundPhase, Team
from ..worldmap import load_map
from .navgrid import NavGrid
from .world import SimWorld

BASE_M = 30.0
CROWD_NOW = datetime.datetime(2026, 11, 16, 21, 0)     # a fixed evening for the crowd's schedule
LANE_M = 8.0
LANE_USED_S = 5.0
BUNCH_M = 6.0
MARKS = {'StartBomb': 'O', 'seal_tent': 'A', 'terrorist_tent': 'B'}


def demolition_marks(world):
    """The bomb start and the two tents of the map's Demolition mission, as the sim's marks."""
    out = {}
    try:
        for p in world.nav.points('DEM'):
            ch = MARKS.get(p.get('name'))
            if ch:
                out.setdefault(ch, []).append(world.nearest_walkable(world.from_game((p['x'], p['y'], p['z']))))
    except Exception:
        return {}
    return out


class ClockedWorld(SimWorld):
    """SimWorld with a round clock, as the game has: the brains see the time left (the last two
    minutes everyone pushes) and a round that runs out ends without a winner. Without it two
    teams' last defenders wait each other out for the rest of the run."""
    round_s = 300.0
    round_start = 0.0

    def _snapshot(self, p, objectives):
        snap = super()._snapshot(p, objectives)
        if self.phase == RoundPhase.LIVE:
            snap.match.time_left = max(1.0, self.round_s - (self.time - self.round_start))
        return snap

    def step(self):
        was = self.phase
        super().step()
        if self.phase == RoundPhase.LIVE and was != RoundPhase.LIVE:
            self.round_start = self.time
        elif self.phase == RoundPhase.LIVE and self.time - self.round_start >= self.round_s:
            self.round_winner = None
            self.phase, self.phase_until = RoundPhase.OVER, self.time + 3.0


def _lane_of(pos, rs):
    """Index of the one route within LANE_M of pos, 'shared' for several, 'off' for none."""
    near = [i for i, r in enumerate(rs) if any(pos.dist2d(q) < LANE_M for q in r)]
    if not near:
        return 'off'
    return near[0] if len(near) == 1 else 'shared'


SIM_OFF = ('steady_steer',)      # leaves stuck recovery to the runner's fail-safe, which the sim does not have


def run(map_id, mode='DEMOLITION', seed=1, seconds=600.0, seals=8, mercs=8, lanes_on=None, difficulty=0.45,
        off=SIM_OFF):
    switches.on('lanes')
    for name in off:
        switches._values[name] = False
    if lanes_on is not None:
        switches._values['lanes'] = bool(lanes_on)
    lanes.reset()
    # a match's team tables start empty: the role table and the grab table outlived the last run
    # in this process, so a second run of one seed played another match (seen with FTB349/351)
    from .. import objectives, role_table
    role_table.reset()
    objectives._grab.clear()
    mode = GameMode(mode)
    cat = Catalog.load()
    world = load_map(map_id, mode.value)
    lane_data.dress(world.nav)                               # floors, slides, joins, links: as the bots plan
    marks = demolition_marks(world) if mode == GameMode.DEMOLITION else {}
    # the regulars' crowd (FTB310) from the seed too: in the project tree each process drew a
    # fresh crowd, and a bot whose name a regular had took the regular's persona and kit, so one
    # seed gave another match now and then (seeds 7 and 9: about 1 run in 8)
    regulars.reset(rng=random.Random('lane-sim crowd:%s' % seed), now=CROWD_NOW)
    bots = make_lobby(random.Random(seed), seals, mercs, 'DAM_MP', mode, difficulty, cat)
    w = ClockedWorld(NavGrid(world, marks), bots, mode, seed=seed, catalog=cat, respawn=False)
    other = {Team.SEAL: Team.MERC, Team.MERC: Team.SEAL}
    rs = {t: lanes.routes(world, t, other[t]) for t in other}
    base = {t: lanes._centroid(world.spawn_points(t)) for t in other}

    n = near_base = bunched = 0
    per_base = {t: 0 for t in other}                         # samples near own base
    lane_n = {t: {} for t in other}                          # lane -> samples outside the bases
    traffic = {t: {} for t in other}                         # lane -> samples, shared stretches shared out
    track = {}                                               # player id -> [last lane, waiting samples, round]
    rounds, cur = [], None
    shots0 = 0
    steps, per_s = 0, int(round(1.0 / w.dt))
    started = time.time()
    while w.time < seconds:
        was = w.phase
        w.step()
        steps += 1
        if w.phase == RoundPhase.LIVE and was != RoundPhase.LIVE:
            cur = {'start': w.time, 'first_shot': None, 'on': {t: {} for t in other}}
            rounds.append(cur)
            shots0 = sum(p.shots for p in w.players)
        if cur is not None and cur['first_shot'] is None and sum(p.shots for p in w.players) > shots0:
            cur['first_shot'] = w.time - cur['start']
        if steps % per_s or w.phase != RoundPhase.LIVE:
            continue
        alive = [p for p in w.players if p.alive]
        for p in alive:
            n += 1
            mates = sum(1 for q in alive if q is not p and q.team == p.team
                        and math.hypot(q.pos.x - p.pos.x, q.pos.y - p.pos.y) < BUNCH_M)
            bunched += mates >= 2
            at_base = [t for t in other if p.pos.dist2d(base[t]) < BASE_M]
            if at_base:
                near_base += 1
                per_base[p.team] += p.team in at_base
                continue
            k = _lane_of(p.pos, rs[p.team])
            lane_n[p.team][k] = lane_n[p.team].get(k, 0) + 1
            if cur is not None and isinstance(k, int):
                cur['on'][p.team][k] = cur['on'][p.team].get(k, 0) + 1
            # traffic: a stretch two lanes share counts for the lane the bot came off, or (before
            # it has been on one) the lane it goes onto next
            tr = track.setdefault(p.pid, [None, 0, cur])
            if tr[2] is not cur:
                tr[0], tr[1], tr[2] = None, 0, cur
            if isinstance(k, int):
                traffic[p.team][k] = traffic[p.team].get(k, 0) + 1 + tr[1]
                tr[0], tr[1] = k, 0
            elif k == 'shared':
                if tr[0] is None:
                    tr[1] += 1
                else:
                    traffic[p.team][tr[0]] = traffic[p.team].get(tr[0], 0) + 1

    feed = '\n'.join(w.feed)
    kills = sum(p.kills for p in w.players)
    out = {
        'map': map_id, 'mode': mode.value, 'seed': seed, 'seconds': seconds, 'bots': '%dv%d' % (seals, mercs),
        'lanes': switches.on('lanes'),
        'routes': {t.value: len(rs[t]) for t in other},
        'near_bases': near_base / max(1, n),
        'near_own_base': sum(per_base.values()) / max(1, n),
        'bunched': bunched / max(1, n),
        'rounds': len(rounds),
        'first_shot_s': sorted(r['first_shot'] for r in rounds if r['first_shot'] is not None),
        'kills_per_min': kills * 60.0 / seconds,
        'kills_per_alive_min': kills * 60.0 / max(1, n),       # per bot-minute alive in a live round
        'pickups': feed.count('picked up the bomb'), 'plants': feed.count('planted the bomb'),
        'defuses': feed.count('defused the bomb'),
        'lane_share': {}, 'lanes_used': {}, 'state_share': {k: round(v, 3) for k, v in w.state_share().items()},
        'wall_s': round(time.time() - started, 1),
    }
    out['traffic'] = {}
    for t in other:
        tot = float(sum(lane_n[t].values())) or 1.0
        out['lane_share'][t.value] = {str(k): round(v / tot, 3) for k, v in sorted(lane_n[t].items(), key=str)}
        tot = float(sum(traffic[t].values())) or 1.0
        out['traffic'][t.value] = [round(traffic[t].get(i, 0) / tot, 3) for i in range(len(rs[t]))]
        full = [r for r in rounds if r is not rounds[-1]] or rounds        # the last round is cut short
        used = [sum(1 for k, v in r['on'][t].items() if v >= LANE_USED_S) for r in full]
        out['lanes_used'][t.value] = used
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m brain.sim.lane_sim', description='Lane coverage in the sim.')
    ap.add_argument('--map', default='morocco-market')
    ap.add_argument('--mode', default='DEMOLITION', choices=['SUPPRESSION', 'DEMOLITION'])
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--seconds', type=float, default=600.0)
    ap.add_argument('--seals', type=int, default=8)
    ap.add_argument('--mercs', type=int, default=8)
    ap.add_argument('--lanes', choices=['on', 'off'], default=None, help='override the lanes switch')
    ap.add_argument('--off', action='append', default=[], help='a switch to turn off for this run (may repeat)')
    ap.add_argument('--json', action='store_true', help='one JSON line instead of the table')
    a = ap.parse_args(argv)
    r = run(a.map, a.mode, a.seed, a.seconds, a.seals, a.mercs, None if a.lanes is None else a.lanes == 'on',
            off=SIM_OFF + tuple(a.off))
    if a.json:
        print(json.dumps(r, sort_keys=True))
        return 0
    print('%s %s seed %d, %s, %.0f s, lanes %s' % (r['map'], r['mode'], r['seed'], r['bots'], r['seconds'],
                                                 'on' if r['lanes'] else 'off'))
    print('near bases %.1f %%   bunched %.1f %%   rounds %d   kills/min %.2f   pickups %d plants %d defuses %d'
          % (r['near_bases'] * 100, r['bunched'] * 100, r['rounds'], r['kills_per_min'], r['pickups'],
             r['plants'], r['defuses']))
    first = r['first_shot_s']
    print('first shot of a round: median %.0f s' % first[len(first) // 2] if first else 'no shots')
    for t, share in r['lane_share'].items():
        print('%s: %d lanes, traffic by lane %s, lanes used per round %s, time outside the bases %s'
              % (t, r['routes'][t], ' / '.join('%.0f %%' % (v * 100) for v in r['traffic'][t]),
                 r['lanes_used'][t], share))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
