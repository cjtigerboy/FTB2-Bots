"""Round-based Demolition on the real maps, to score the situational roles (brain\\roles.py).

From the folder that holds the brain package (work\\bots):

    python -m brain.sim.roles_sim --map poppy-field --seeds 1 2 3
    python -m brain.sim.roles_sim --map morocco-market --roles off --seconds 600 --json out.jsonl

The sim's world plus what the roles need and it lacks: a round clock (time_left in every
snapshot), rounds without respawn that end by elimination, by the bomb (blown or defused) or
on time, the bomb back at its start each round, and the runner's staged fail-safe for a bot
that wants to move and makes no progress (same stages and times). It exercises the brain only.

Scores per run: rounds and how they ended, pickups, plants and defuses per round, kills per
minute, bunched share (3 or more of a team inside 6 m), share of alive time within 30 m of a
base, longest stay within 3 m outside fights and timed actions, and with the roles on: role
changes per bot-minute, share of time per role, seconds a free bomb had no carrier, seconds a
camper was alive with three or fewer on the team, seconds held while losing on the clock.
"""
import argparse
import json
import math
import random
import re
import time

from .. import roles, skill_mix, switches
from ..catalog import Catalog
from ..identity import make_lobby
from ..interface import GameMode, RoundPhase, Team
from ..role_table import BOMB_FREE, reset as reset_tables
from ..worldmap import load_map
from .. import objectives
from . import maps as grid_maps
from .navgrid import NavGrid
from .world import SimWorld

WATCH_M = 1.0                           # the runner's fail-safe: under this much progress ...
WATCH_STAGES = (1.5, 4.5, 9.0, 25.0)    # ... for this long climbs a stage

MAPS = {'poppy-field': 'Silent Canyon', 'morocco-market': 'Market Day', 'heroin-complex': 'Bad Habit',
        'villa': 'Getaway'}


def demolition_marks(world):
    """Bomb start and the two bases from the map's own Demolition points: {'O', 'A', 'B'}."""
    nav = world.nav
    pts = nav.points('DEM')
    cent = {}
    for side in (0, 1):
        sp = nav.spawns('DEM', side=side)
        if sp:
            cent[side] = (sum(s['x'] for s in sp) / len(sp), sum(s['z'] for s in sp) / len(sp))
    tents = {}
    for p in pts:
        if 'tent' in p['name'].lower() and cent:
            side = min(cent, key=lambda s: math.hypot(p['x'] - cent[s][0], p['z'] - cent[s][1]))
            tents[side] = (p['x'], p['y'], p['z'])
    if len(tents) < 2:
        raise ValueError('no two bases in the Demolition points')
    start = next(((p['x'], p['y'], p['z']) for p in pts if p['name'] == 'StartBomb'), None)
    if start is None:
        start = tuple((tents[0][k] + tents[1][k]) / 2.0 for k in range(3))

    def spot(g):
        return world.nearest_walkable(world.from_game(g))
    return {'O': [spot(start)], 'A': [spot(tents[0])], 'B': [spot(tents[1])]}


class RoundWorld(SimWorld):
    def __init__(self, grid, bots, seed=1, catalog=None, round_len=240.0):
        self.round_len = round_len
        self.round_t0 = 0.0
        self.rounds = []                 # (how it ended, seconds)
        self._was = None
        self.marks_ = {}                 # pid -> [since, pos, stage]
        self.watchdog = [0, 0, 0, 0]
        super().__init__(grid, bots, GameMode.DEMOLITION, seed=seed, catalog=catalog, respawn=False)

    def _snapshot(self, p, objs):
        snap = super()._snapshot(p, objs)
        if self.phase == RoundPhase.LIVE:
            snap.match.time_left = max(0.1, self.round_len - (self.time - self.round_t0))
        return snap

    def _check_round_over(self):
        if self.bomb['state'] == 'planted':
            return                       # the bomb decides this round
        before = self.phase
        super()._check_round_over()
        if before == RoundPhase.LIVE and self.phase == RoundPhase.OVER:
            self.rounds.append(('elimination', self.time - self.round_t0))

    def _end(self, how, winner=None):
        self.rounds.append((how, self.time - self.round_t0))
        self.round_winner = winner
        self.phase, self.phase_until = RoundPhase.OVER, self.time + 3.0

    def step(self):
        super().step()
        if self.phase == RoundPhase.LIVE and self._was != RoundPhase.LIVE:
            self.round_t0 = self.time
            self.bomb.update(pos=self.bomb['home'], state='idle', carrier=None, site=None, reset_at=None,
                             progress={})
        elif self.phase == RoundPhase.LIVE:
            if self.bomb['state'] == 'done':
                last = self.feed[-1] if self.feed else ''
                self._end('defused' if 'defused' in last else 'blown')
            elif self.time - self.round_t0 >= self.round_len:
                self._end('time')
        self._was = self.phase
        if self.phase == RoundPhase.LIVE:
            self._fail_safe()
        else:
            self.marks_.clear()

    def _fail_safe(self):
        """The runner's watchdog: step back and plan again, another goal, goal unreachable, brain
        reset. Fights and timed actions are left alone."""
        for p in self.players:
            it = p.intent
            moving = p.alive and it is not None and it.move.length2d() > 0.3 \
                and not (it.fire or it.interact or it.state == 'engage')
            m = self.marks_.get(p.pid)
            if not moving or m is None or p.pos.dist2d(m[1]) >= WATCH_M:
                if moving:
                    self.marks_[p.pid] = [self.time, p.pos, 0]
                else:
                    self.marks_.pop(p.pid, None)
                continue
            if m[2] >= len(WATCH_STAGES) or self.time - m[0] < WATCH_STAGES[m[2]]:
                continue
            m[2] += 1
            self.watchdog[m[2] - 1] += 1
            if m[2] == 1:
                p.brain.nav.clear()
            elif m[2] == 2:
                p.brain.forget_destination()
            elif m[2] == 3:
                p.brain.forget_destination(unreachable=True)
            else:
                p.brain = p.identity.make_brain(self.grid, self.catalog)
                self.marks_.pop(p.pid, None)


class Score:
    def __init__(self, world):
        self.w = world
        self.alive_s = self.bunched = self.near_base = 0.0
        self.anchor = {}                 # pid -> (pos, since)
        self.longest = 0.0
        self.over_40 = 0
        self.stays = []                  # (seconds, role, state, note) of the stays over 40 s
        self.sat = {}                    # pid -> since, while sitting with the clock against the team
        self.no_carrier = self.camper_small = self.held_losing = 0.0
        self.free_s = 0.0
        self.role_s = {}
        self.bunched_as = {}             # role or state -> seconds bunched
        self.sites = list(world.sites.values())

    def sample(self, dt):
        w = self.w
        if w.phase != RoundPhase.LIVE:
            self.anchor.clear()
            return
        alive = [p for p in w.players if p.alive]
        for team in (Team.SEAL, Team.MERC):
            mine = [p for p in alive if p.team == team]
            minds = [(p, p.brain.roles) for p in mine if getattr(p.brain, 'roles', None) is not None]
            if minds and w.bomb['state'] == 'idle':
                self.free_s += dt
                if not any(m.role == 'carrier' for _, m in minds):
                    self.no_carrier += dt
            for p, m in minds:
                if m.role is None:
                    continue
                self.role_s[m.role] = self.role_s.get(m.role, 0.0) + dt
                if m.role == 'camper' and len(mine) <= 3:
                    self.camper_small += dt
                task = getattr(p.brain.state, 'task', None)
                sitting = p.intent is not None and (p.intent.state == 'hold' or (
                    p.intent.state == 'objective' and task is not None and task.note == 'defend'))
                if sitting and m.sit is not None and roles.losing_on_clock(m.sit):
                    if w.time - self.sat.setdefault(p.pid, w.time) > 1.0:    # getting up takes a tick
                        self.held_losing += dt
                else:
                    self.sat.pop(p.pid, None)
        for p in alive:
            self.alive_s += dt
            mates = sum(1 for q in alive if q is not p and q.team == p.team and q.pos.dist2d(p.pos) < 6.0)
            self.bunched += dt * (mates >= 2)
            if mates >= 2:
                m = getattr(p.brain, 'roles', None)
                key = (m.role if m is not None and m.role else p.intent.state) + ':' + p.intent.note
                self.bunched_as[key] = self.bunched_as.get(key, 0.0) + dt
            self.near_base += dt * any(p.pos.dist2d(s) < 30.0 for s in self.sites)
            busy = p.intent is not None and (p.intent.state == 'engage' or p.intent.interact)
            a = self.anchor.get(p.pid)
            if a is None or busy or p.pos.dist2d(a[0]) > 3.0:
                if a is not None and w.time - a[1] > 40.0:
                    self.over_40 += 1
                    self.stays.append((round(w.time - a[1], 1),) + a[2])
                self.anchor[p.pid] = (p.pos, w.time, None)
            else:
                self.longest = max(self.longest, w.time - a[1])
                m = getattr(p.brain, 'roles', None)
                self.anchor[p.pid] = (a[0], a[1], (m.role if m is not None else '', p.intent.state, p.intent.note))
        for p in w.players:
            if not p.alive:
                self.anchor.pop(p.pid, None)


_LINE = re.compile(r'role \S+ t=[\d.]+ (\S+) -> (\S+): (on )?')


def _by_choice(line):
    """A role change between two roles picked by score, on an event (not a rule naming a duty)."""
    m = _LINE.match(line)
    return bool(m and m.group(3) and m.group(1) in roles.FREE_ROLES and m.group(2) in roles.FREE_ROLES)


def run(map_id, seed, seconds=600.0, seals=8, mercs=8, roles_on=True, round_len=240.0, difficulty=0.45,
        bots=None, keep=False):
    """One scored match. map_id: a real map's nav id, or one of the sim's own grid maps.
    bots: a ready lobby instead of a drawn one. keep: also return the world under 'world'."""
    switches.on('situational_roles')         # reads switches.json or FTB2_SWITCHES once (e.g. lanes on)
    old = switches._values
    switches._values = dict(old, situational_roles=bool(roles_on))
    lanes_on = roles.lanes is not None and bool(switches._values.get('lanes'))
    if roles.lanes is not None:
        roles.lanes.reset()
    try:
        reset_tables()
        objectives._grab.clear()
        cat = Catalog.load()
        if map_id in grid_maps.MAPS:
            grid = grid_maps.load(map_id)
        else:
            world = load_map(map_id, 'DEMOLITION')
            grid = NavGrid(world, demolition_marks(world))
        if bots is None:
            bots = make_lobby(random.Random(seed), seals, mercs, 'DAM_MP', GameMode.DEMOLITION, difficulty, cat)
        w = RoundWorld(grid, bots, seed=seed, catalog=cat, round_len=round_len)
        score = Score(w)
        lines = []
        k = 0
        while w.time < seconds:
            w.step()
            k += 1
            if k % 4 == 0:
                score.sample(w.dt * 4)
            for p in w.players:
                m = getattr(p.brain, 'roles', None)
                if m is not None:
                    lines.extend(m.lines())
    finally:
        switches._values = old
    feed = '\n'.join(w.feed)
    n = max(1, len(w.rounds))
    minutes = seconds / 60.0
    bot_min = max(1e-6, score.alive_s / 60.0)
    changes = sum(1 for ln in lines if ' none -> ' not in ln)
    chosen = sum(1 for ln in lines if _by_choice(ln))
    how = {}
    for h, _ in w.rounds:
        how[h] = how.get(h, 0) + 1
    whole = sum(score.role_s.values()) or 1.0
    played = [len([r for r, s in p.brain.roles.time_in.items() if s > 1.0]) for p in w.players
              if getattr(p.brain, 'roles', None) is not None]
    out = {
        'map': map_id, 'seed': seed, 'roles': bool(roles_on), 'lanes': lanes_on, 'minutes': round(minutes, 1),
        'rounds': len(w.rounds), 'ends': how,
        'by_objective': round((how.get('blown', 0) + how.get('defused', 0)) / float(n), 2),
        'pickups_per_round': round(feed.count('picked up the bomb') / float(n), 2),
        'plants_per_round': round(feed.count('planted the bomb') / float(n), 2),
        'defuses_per_round': round(feed.count('defused the bomb') / float(n), 2),
        'kills_per_min': round(sum(p.kills for p in w.players) / minutes, 2),
        'kills_per_bot_min': round(sum(p.kills for p in w.players) / bot_min, 3),     # per alive bot-minute
        'push': roles.RoleMind._push() if roles_on else 0.0,
        'bunched': round(score.bunched / max(1e-6, score.alive_s), 3),
        'near_base': round(score.near_base / max(1e-6, score.alive_s), 3),
        'longest_stay_s': round(score.longest, 1), 'stays_over_40s': score.over_40,
        'stays': sorted(score.stays, reverse=True)[:6],
        'fail_safe': list(w.watchdog),
        'bunched_as': {k: round(v) for k, v in sorted(score.bunched_as.items(), key=lambda kv: -kv[1])[:6]},
        'state_share': {k: round(v, 3) for k, v in w.state_share().items()},
        'role_changes_per_bot_min': round(changes / bot_min, 2),
        'chosen_changes_per_bot_min': round(chosen / bot_min, 2),
        'role_share': {k: round(v / whole, 3) for k, v in sorted(score.role_s.items(), key=lambda kv: -kv[1])},
        'roles_played_min': min(played) if played else 0,
        'no_carrier_s': round(score.no_carrier, 1), 'bomb_free_s': round(score.free_s, 1),
        'camper_at_3_or_fewer_s': round(score.camper_small, 1),
        'held_while_losing_s': round(score.held_losing, 1),
        'lines': lines,
    }
    out.update(_skill_card(w))
    if keep:
        out['world'] = w
    return out


def _skill_card(w):
    """How the room's skill shows in the score (FTB240): the spread of kills per bot, the top
    three's share of all kills, and kills minus deaths per bot for the great (level 0.8 and up),
    the bad (0.2 and down) and everyone between."""
    kills = sorted((p.kills for p in w.players), reverse=True)
    total = float(sum(kills)) or 1.0
    by = {'great': [], 'mid': [], 'bad': []}
    for p in w.players:
        lvl = p.identity.skill.level
        by['great' if lvl >= 0.8 else 'bad' if lvl <= 0.2 else 'mid'].append(p.kills - p.deaths)
    return {
        'skill_mix': switches.on('skill_mix'),
        'kill_spread': round(skill_mix.spread(kills), 2),
        'top3_kill_share': round(sum(kills[:3]) / total, 3),
        'net_by_tier': {k: (round(sum(v) / float(len(v)), 2) if v else None) for k, v in by.items()},
        'bots_by_tier': {k: len(v) for k, v in by.items()},
    }


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m brain.sim.roles_sim', description='Roles scorecard sim.')
    ap.add_argument('--map', default='poppy-field', choices=sorted(MAPS))
    ap.add_argument('--seeds', type=int, nargs='+', default=[1])
    ap.add_argument('--seconds', type=float, default=600.0)
    ap.add_argument('--seals', type=int, default=8)
    ap.add_argument('--mercs', type=int, default=8)
    ap.add_argument('--round', type=float, default=240.0, help='round length in seconds')
    ap.add_argument('--roles', default='on', choices=['on', 'off'])
    ap.add_argument('--json', default='', help='append one line per run to this file')
    ap.add_argument('--log', action='store_true', help='print the role change lines')
    args = ap.parse_args(argv)
    for seed in args.seeds:
        t0 = time.time()
        r = run(args.map, seed, args.seconds, args.seals, args.mercs, args.roles == 'on', args.round)
        lines = r.pop('lines')
        if args.log:
            print('\n'.join(lines))
        print(json.dumps(r))
        print('  (%s seed %d: simulated %.0f s in %.0f s)' % (MAPS[args.map], seed, args.seconds, time.time() - t0))
        if args.json:
            with open(args.json, 'a', encoding='utf-8') as fh:
                fh.write(json.dumps(r) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
