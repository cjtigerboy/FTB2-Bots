"""Situational roles: every bot can play every role and picks by the situation.

The persona is a lean, not a lock. A bot's role is looked at again on events only (a death,
the bomb changing hands, the clock, being hurt ...), never every tick; the team's table
(role_table.py) keeps the caps. The roles map onto the behaviour states that already exist:

    rusher, flanker, support, sniper, camper    hunt and hold, with the role's lean on where to go
    carrier, planter, defuser, escort, defender the objective state, with the role's task

Switch: situational_roles. With it off no brain has a RoleMind and nothing here runs.
The scoring table is written up in docs\\net-interface.md, "Situational roles".
"""
from dataclasses import dataclass, replace
import math
import random
import zlib
from typing import Optional

from . import objectives, switches
from .interface import GameMode, ObjectiveKind, RoundPhase, Slot, Team, Vec3
from .objectives import COVER_M, Task
from .perception import is_enemy
from .role_table import (BOMB_FREE, BOMB_NONE, BOMB_OURS, BOMB_PLANTED_OURS, BOMB_PLANTED_THEIRS,
                         BOMB_THEIRS, ROLES, caps, table)

FREE_ROLES = ('rusher', 'flanker', 'support', 'defender', 'sniper', 'camper')   # picked by score
DUTY_ROLES = ('carrier', 'planter', 'defuser', 'escort')                        # given by a rule
SITTING = ('defender', 'sniper', 'camper')         # roles that may stay on a spot

# ---- scoring (all of it is in docs\net-interface.md; tune there and here together) ----------
BASE = {'rusher': 0.50, 'flanker': 0.42, 'support': 0.40, 'defender': 0.36, 'sniper': 0.22, 'camper': 0.20}
PERSONA_BIAS = {                  # the lean: shows over a match, loses to the situation
    'rusher': {'rusher': 0.30, 'flanker': 0.12},
    'flanker': {'flanker': 0.30, 'rusher': 0.12},
    'sniper': {'sniper': 0.30, 'camper': 0.15},
    'camper': {'camper': 0.30, 'defender': 0.18},
    'sneaker': {'flanker': 0.24, 'camper': 0.10},
    'noobtuber': {'support': 0.18, 'rusher': 0.10},
    'objective': {'defender': 0.15, 'support': 0.10, 'rusher': 0.08},
    'support': {'support': 0.30, 'defender': 0.12},
    'newbie': {'rusher': 0.12},
    'tryhard': {'rusher': 0.14, 'flanker': 0.14},
}
WEAPON_BIAS = {                   # by the class of the primary weapon
    'sniper': {'sniper': 0.45, 'camper': 0.10, 'rusher': -0.25, 'flanker': -0.15},
    'shotgun': {'rusher': 0.20, 'flanker': 0.10, 'sniper': -0.40},
    'smg': {'rusher': 0.20, 'flanker': 0.10, 'sniper': -0.40},
    'machine_gun': {'support': 0.20, 'defender': 0.15, 'camper': 0.10, 'sniper': -0.30},
    'assault_rifle': {'sniper': -0.25},
    'rifle': {'sniper': -0.05},
    'crossbow': {'flanker': 0.10, 'sniper': -0.30},
}
SIDE_BIAS = {                     # by where the bomb is
    BOMB_THEIRS: {'defender': 0.30, 'rusher': 0.10, 'sniper': 0.05, 'camper': -0.10},
    BOMB_FREE: {'defender': -0.10, 'rusher': 0.05, 'flanker': 0.05},
    BOMB_OURS: {'defender': -0.10, 'rusher': 0.05, 'flanker': 0.05},
}
NEAR_HOME = 0.15                  # defender: this much at the base, fading to nothing at HOME_M
HOME_M = 60.0
AHEAD = {'rusher': 0.06, 'flanker': 0.04}                  # per teammate more than the enemy has (1 or 2)
BEHIND = {'defender': 0.12, 'support': 0.15, 'camper': 0.08, 'rusher': -0.10}   # two or more down
LATE = {'rusher': 0.15, 'sniper': -0.15, 'defender': -0.10}                     # under LATE_S on the clock
HURT = {'support': 0.20, 'defender': 0.10, 'rusher': -0.25, 'flanker': -0.10}   # health under HURT_AT
DRY = {'support': 0.15, 'rusher': -0.15}                                        # ammunition under DRY_AT
NEED = {'rusher': 0.15, 'flanker': 0.06, 'support': 0.04}  # nobody on the team plays it yet
NEED_DEFENDER = 0.15              # ... and nobody defends while the enemy carries the bomb
CROWD = {'rusher': 0.03}          # per teammate already in the role (other roles: CROWD_OTHER)
CROWD_OTHER = 0.06
STUCK_PENALTY = 0.5               # the fail-safe reached stage 3 in this role
STUCK_S = 30.0
JITTER = 0.05                     # one roll per role per life, so a team's picks differ round to round

HURT_AT = 0.4
DRY_AT = 0.25
LATE_S = 120.0
PUSH_S = 60.0                     # the side losing on the clock pushes under this
ADVANTAGE = 3                     # this many more alive than the enemy: nobody holds

# ---- the push dial (Clayton, 2026-11-16 17:35: "bots need to be a tiny bit more aggressive";
# not more accurate: nothing here touches aim or fire). Switch roles_push; PUSH scales all of it.
PUSH = 1.0                        # 0 = none, 1 = a tiny bit more push
PUSH_EVEN = {'rusher': 0.06, 'flanker': 0.04, 'defender': -0.05, 'camper': -0.05, 'sniper': -0.03}
#                                   ... while the team is even or ahead on players alive
PUSH_TRADE = {'rusher': 0.12, 'flanker': 0.06}          # ... for TRADE_PUSH_S after a trade
TRADE_S = 6.0                     # a teammate and an enemy dead within this of each other: a trade
TRADE_PUSH_S = 20.0               # after a trade: the bonus above, hunt's push and heat doubled
TRADE_GAP_S = 25.0                # and no new trade push for this long after one ends (respawn modes
#                                   trade all the time; a push that never ends bunches a lane)
PUSH_CLOCK_S = 20.0               # "losing on the clock" starts this much earlier (60 -> 80 s)
PUSH_HOLD = 0.8                   # a role's holds last this share of their length
PUSH_LEAN = 0.05                  # added to a role's aggression in hunt

MARGIN = 0.15                     # another role must beat the current one by this ...
MARGIN_HARD = 0.05                # ... or this after a hard event
MIN_ROLE_S = 15.0                 # and the current one must have lasted this long ...
MIN_HARD_S = 4.0                  # ... or this after a hard event
SWITCH_GAP_S = 10.0               # outside hard events at most one switch per this

DUTY_SETTLE_S = 1.0               # a change of bomb duty must last this long (two bots trading places)
ESCORT_SWAP_M = 5.0               # the escort changes only for a teammate this much nearer
PLANT_ZONE_M = 25.0               # the carrier is the planter this close to the site
GUARD_M = 14.0                    # guards of our planted bomb stand within this of it
GUARD_NEAR_M = 4.0                # ... and not on top of it
GUARD_APART_M = 7.0               # ... and rather not this close to a teammate
GUARD_S = (15.0, 40.0)            # a guard takes another spot after this long
GUARD_ALONE_S = (8.0, 14.0)       # the last one alive keeps moving between spots
FUSE_S = 30.0
LEAVE_S = 6.0                     # guards clear the blast with this much fuse left
BLAST_M = 26.0
STOPPERS = 2                      # rushers at most going straight for the enemy's carrier
RETAKE_M = 10.0                   # defenders moving on a planted bomb close to this

HARD = ('round_start', 'bomb_planted', 'bomb_done', 'last_alive', 'clock_60', 'advantage',
        'watchdog_3', 'over_cap')

# How a role leans the travel choices the states make from the persona (hunt: where to go and
# whether to sit down on arrival; hold: how long and how low). Fighting stays the persona's.
LEAN_SHARE = 0.75
LEAN = {
    'rusher': dict(key='rusher', aggression=0.95, patience=0.02, chase=0.9, camp_seconds=(1.0, 3.0)),
    'flanker': dict(key='flanker', aggression=0.70, patience=0.12, chase=0.7, camp_seconds=(3.0, 8.0)),
    'support': dict(key='support', aggression=0.40, patience=0.30, chase=0.2),
    'sniper': dict(key='sniper', aggression=0.15, patience=0.90, chase=0.1, camp_seconds=(25.0, 70.0)),
    'camper': dict(key='camper', aggression=0.20, patience=0.85, chase=0.1, camp_seconds=(20.0, 60.0)),
    'defender': dict(aggression=0.30, patience=0.60),
    'carrier': dict(key='objective', aggression=0.55, patience=0.05),
    'planter': dict(key='objective', aggression=0.55, patience=0.05),
    'defuser': dict(key='objective', aggression=0.55, patience=0.05),
    'escort': dict(key='objective', aggression=0.55, patience=0.10),
}
# hunt's destination kinds, weighted by role (1 = as the state weighs it, 0 = never)
HUNT_WEIGHT = {
    'rusher': {'post': 0.0, 'roam': 0.5},
    'flanker': {'post': 0.3},
    'support': {'group': 4.0, 'post': 0.5, 'roam': 0.5},
    'sniper': {'post': 3.0, 'push': 0.3, 'roam': 0.3},
    'camper': {'post': 3.0, 'push': 0.4, 'roam': 0.5},
}
# what a role asks the lanes interface (FTB124, brain\lanes.py) for; the other roles keep their lane.
# Rushers too: they are a third of a team, and pulling them onto the shortest lane bunched it
# (brain\tests\test_bunching.py with roles and lanes on: 12.7 % against 4.1 % without the pull).
LANE_KIND = {'flanker': 'outer', 'sniper': 'long_sight', 'camper': 'long_sight'}
LANE_CAP = 3                      # walkers on one lane before a role stops moving bots onto it

SHUT_POINTS = ('leftdoor',)       # nav points at doors the collision mesh has shut (leftdoor1..5 on
SHUT_M = 4.0                      # Frosty's Revenge and Thin Ice): no role post within this of one

try:
    from . import lanes
except ImportError:               # a tree without the lanes module: roles work without lanes
    lanes = None


def shut_points(world):
    """Where the map's nav points named in SHUT_POINTS are (brain coordinates); [] on a map
    without them or without named points."""
    try:
        return [world.from_game((q['x'], q['y'], q['z'])) for q in world.nav.points(world.mode)
                if str(q.get('name', '')).lower().startswith(SHUT_POINTS)]
    except Exception:
        return []


def lane_cap(size, n_lanes):
    """Walkers one lane takes in a team of `size`: the lanes module's own cap where it has one."""
    f = getattr(lanes, 'cap_for', None)
    return f(size, n_lanes) if f is not None else min(LANE_CAP, getattr(lanes, 'CAP', LANE_CAP))


def take_lane(brain, role):
    """Move the bot to the lane its new role asks for (lanes.switch_for). It stays where it is
    when the role has no say, when that lane is full (lane_cap), when the team has fewer bots
    than lanes (the lanes keep a thin team on the short lanes), or when it is the last walker of
    its own lane on a team with a walker for every lane (the roles do not undo the spread). True
    when the bot's lane changed; the hunt hook of the lanes module then pushes along the new lane."""
    kind = LANE_KIND.get(role)
    me = brain.me
    if lanes is None or kind is None or me is None or not switches.on('lanes') \
            or me.team not in (Team.SEAL, Team.MERC):
        return False
    other = Team.MERC if me.team == Team.SEAL else Team.SEAL
    try:
        lane, cur = lanes.pick(brain.map, me.team, other, kind), getattr(brain, 'lane_index', None)
        if lane is None or lane == cur:
            return False
        cover, n = lanes.coverage(brain.map, me.team), lanes.count(brain.map, me.team, other)
        # flank lanes (flank_lanes) are extra ways nobody has to walk: the spread counts the
        # main lanes only, so a team of 7 on Thin Ice's 4 + 4 lanes is not "thin"
        fl = lanes.flanks(brain.map, me.team) if hasattr(lanes, 'flanks') else set()
        n -= len(fl)
        walkers = sum(cover.values())
        if cover.get(lane, 0) >= lane_cap(walkers, n):
            return False
        if walkers < n:
            return False                 # a thin team: the lanes keep it on the short lanes
        if cur is not None and cur not in fl and cover.get(cur, 0) <= 1 \
                and sum(1 for k in cover if k not in fl) >= n:
            return False
        return bool(lanes.switch_for(brain, lane=lane, reason='role ' + role))
    except Exception:
        return False


@dataclass
class Situation:
    """What a bot's role is judged on. Distances in metres; None = not applicable."""
    persona: str = ''
    weapon: str = ''                 # class of the primary weapon
    alive_team: int = 1              # this bot included
    alive_enemy: int = 1
    bomb: str = BOMB_NONE
    carrying: bool = False
    clock_left: float = 0.0          # 0 = unknown
    health: float = 1.0
    ammo: float = 1.0
    dist_home: Optional[float] = None    # to the own base
    dist_site: Optional[float] = None    # to the plant site at the enemy base
    base: bool = False               # the team has a base to defend
    push: float = 0.0                # the push dial (0 = off)
    traded: bool = False             # a trade in the last TRADE_PUSH_S

    @property
    def advantage(self):
        return self.alive_team - self.alive_enemy

    @property
    def last_alive(self):
        return self.alive_team <= 1

    @property
    def late(self):
        return 0.0 < self.clock_left < LATE_S


def push_s(sit):
    """Seconds left on the clock under which the losing side pushes (earlier with the dial)."""
    return PUSH_S + PUSH_CLOCK_S * sit.push


def losing_on_clock(sit):
    """The clock runs out against this team: with the bomb free or in our hands and no plant
    under PUSH_S; with the enemy's bomb planted at our base; in a mode without a bomb, not
    ahead on players alive under PUSH_S."""
    if sit.bomb == BOMB_PLANTED_THEIRS:
        return True
    if not 0.0 < sit.clock_left < push_s(sit):
        return False
    if sit.bomb in (BOMB_FREE, BOMB_OURS):
        return True
    return sit.bomb == BOMB_NONE and sit.advantage <= 0


def banned(sit):
    """Roles the hard rules take away in this situation."""
    out = set()
    if sit.last_alive:
        out.update(('defender', 'sniper', 'camper', 'support', 'flanker'))
    if sit.advantage >= ADVANTAGE or losing_on_clock(sit):
        out.update(SITTING)
    if sit.alive_team <= 3 or sit.late:
        out.add('camper')
    if not sit.base:
        out.add('defender')
    return out


def scores(sit, others=None, jitter=None, penalty=()):
    """A score for each role picked by score. others: role -> teammates already in it (this
    bot not counted); jitter: role -> this life's roll; penalty: roles the fail-safe marked."""
    others = others or {}
    out = dict(BASE)

    def add(table_):
        for role, v in table_.items():
            if role in out:
                out[role] += v

    add(PERSONA_BIAS.get(sit.persona, {}))
    add(WEAPON_BIAS.get(sit.weapon, {}))
    add(SIDE_BIAS.get(sit.bomb, {}))
    if sit.dist_home is not None:
        out['defender'] += NEAR_HOME * max(0.0, 1.0 - sit.dist_home / HOME_M)
    adv = sit.advantage
    if adv >= 1:
        for role, v in AHEAD.items():
            out[role] += v * min(adv, 2)
    elif adv <= -2:
        add(BEHIND)
    if sit.late:
        add(LATE)
    if sit.health < HURT_AT:
        add(HURT)
    if sit.ammo < DRY_AT:
        add(DRY)
    for role, v in NEED.items():
        if not others.get(role):
            out[role] += v
    if sit.bomb == BOMB_THEIRS and not others.get('defender'):
        out['defender'] += NEED_DEFENDER
    if sit.push:
        # (a bonus for rushers while a teammate carries the bomb was tried and dropped: on Bad
        # Habit it took the team off the carrier, plants 0.32 a round against 0.56 without it)
        for cond, table_ in ((adv >= 0, PUSH_EVEN), (sit.traded, PUSH_TRADE)):
            if cond:
                for role, v in table_.items():
                    out[role] += v * sit.push
    for role in out:
        out[role] -= CROWD.get(role, CROWD_OTHER) * others.get(role, 0)
        if jitter:
            out[role] += jitter.get(role, 0.0)
        if role in penalty:
            out[role] -= STUCK_PENALTY
    return out


class Chooser:
    """The margin and minimum-time rules: no flip-flopping."""

    def __init__(self):
        self.role = None
        self.since = None
        self.last_switch = None

    def consider(self, now, sc, hard=False, must=False):
        """sc: role -> score for the roles open to the bot. The role to switch to, or None."""
        if not sc:
            return None
        best = max(sc, key=lambda r: (sc[r], -ROLES.index(r)))
        cur = self.role
        if best == cur:
            return None
        if cur is None or cur not in sc or must:
            return best
        margin, least = (MARGIN_HARD, MIN_HARD_S) if hard else (MARGIN, MIN_ROLE_S)
        if sc[best] < sc[cur] + margin:
            return None
        if self.since is not None and 0.0 <= now - self.since < least:
            return None
        if not hard and self.last_switch is not None and 0.0 <= now - self.last_switch < SWITCH_GAP_S:
            return None
        return best

    def set(self, now, role):
        if role != self.role:
            if self.role is not None:
                self.last_switch = now
            self.role, self.since = role, now


def lean_of(base, role, push=0.0):
    """The persona as the states should see it for travel choices while the bot plays `role`.
    push: the push dial (a little more aggression in hunt, shorter holds)."""
    t = LEAN.get(role)
    if not t:
        return base
    vals = {}
    for k, v in t.items():
        vals[k] = v * LEAN_SHARE + getattr(base, k) * (1.0 - LEAN_SHARE) if isinstance(v, float) else v
    if push:
        vals['aggression'] = min(1.0, vals.get('aggression', base.aggression) + PUSH_LEAN * push)
        lo, hi = vals.get('camp_seconds', base.camp_seconds)
        k = max(0.5, 1.0 - (1.0 - PUSH_HOLD) * push)
        vals['camp_seconds'] = (lo * k, hi * k)
    return replace(base, **vals)


class _Bomb:
    """The round's bomb objectives as one bot sees them."""

    def __init__(self, snap):
        me, team = snap.me, snap.me.team
        self.state = BOMB_NONE
        self.pickup = self.site = self.home = self.planted = self.holder = None
        if snap.match.mode != GameMode.DEMOLITION:
            return
        for o in snap.match.objectives:
            if o.state == 'done':
                continue
            if o.kind == ObjectiveKind.PICKUP:
                self.pickup = o
            elif o.kind == ObjectiveKind.DISARM:
                self.planted = o
            elif o.kind == ObjectiveKind.DELIVER and o.for_team == team:
                self.site = o
            elif o.kind == ObjectiveKind.DEFEND and o.owner == team:
                self.home = o
        if self.planted is not None:
            self.state = BOMB_PLANTED_THEIRS if self.planted.for_team == team else BOMB_PLANTED_OURS
        elif self.pickup is not None:
            c = self.pickup.carrier
            if me.carrying or (c is not None and c == me.player_id):
                self.state = BOMB_OURS
            elif c is None:
                self.state = BOMB_FREE
            else:
                self.holder = next((p for p in snap.players if p.player_id == c), None)
                mine = self.holder is not None and self.holder.team == team
                self.state = BOMB_OURS if mine else BOMB_THEIRS

    @property
    def pos(self):
        o = self.planted or self.pickup
        return o.pos if o is not None else None


class RoleMind:
    """One bot's role: read the situation, pick on events, serve the hooks in the brain."""

    def __init__(self, brain):
        self.base = brain.persona
        self.lean = brain.persona
        # its own generator, seeded from the bot's without drawing from it
        self.rng = random.Random(zlib.crc32(repr(brain.rng.getstate()).encode()) ^ zlib.crc32(b'roles'))
        self.chooser = Chooser()
        self.sig = None
        self.sit = None
        self.team = None
        self.pid = None
        self.push_point = None        # where a forced push goes (a site, a planted bomb)
        self.push_only = False        # hunt takes nothing but its push
        self.no_hold = False
        self.penalty = {}             # role -> until (this bot's clock)
        self.jitter = {}
        self.pending = []             # events noted from outside (the fail-safe)
        self.mate_died = self.enemy_died = None      # when, on this bot's clock (for trades)
        self.trade_until = -1.0       # the push after a trade lasts until then
        self.lane_wish = None         # a role whose lane is asked once the bot has a lane this life
        self.duty = None              # the settled bomb duty
        self.duty_wait = None         # (a new duty, since) while it settles
        self.guard = None             # (point, until, serial) at our planted bomb
        self.planted_at = None
        self.time_in = {}             # role -> seconds played (for the sims and tests)
        self.changes = 0
        self._lines = []
        self._shut = None             # (the map, its shut door points)

    # ------------------------------------------------------------------- hooks
    @property
    def role(self):
        return self.chooser.role

    def plans(self, brain):
        """True when the role decides this bot's objective job (Demolition, role picked)."""
        return self.chooser.role is not None and brain.snap.match.mode == GameMode.DEMOLITION

    def note(self, event):
        """An event the brain cannot see in its snapshot (the fail-safe's stage 3)."""
        self.pending.append(event)

    def may_hold(self, ctx):
        return not self.no_hold

    @staticmethod
    def _push():
        return PUSH if switches.on('roles_push') else 0.0

    def lines(self):
        """Role change lines since the last call (the runner writes them to the bot's log)."""
        out, self._lines = self._lines, []
        return out

    def hunt_options(self, ctx, options):
        """hunt's destination options [(weight, kind, point)] as the role wants them."""
        role = self.chooser.role
        if role is None:
            return options
        if self.push_point is not None:
            return [(1.0, 'push', ctx.map.random_point(self.rng, near=self.push_point, radius=RETAKE_M))]
        if self._shut is None or self._shut[0] is not ctx.map:
            self._shut = (ctx.map, shut_points(ctx.map))
        shut = self._shut[1]
        if shut:                                 # a post at a shut door: another post, or none
            def clear(pt):
                return all(pt.dist2d(q) > SHUT_M for q in shut)
            posts, kept = None, []
            for w, k, pt in options:
                if k == 'post' and not clear(pt):
                    if posts is None:
                        posts = [q for q in ctx.map.points_of_interest() if clear(q)]
                    if not posts:
                        continue
                    pt = self.rng.choice(posts)
                kept.append((w, k, pt))
            options = kept or options
        if ctx.now < self.trade_until:           # just traded: on toward the fight and the enemy
            k = 1.0 + self._push()
            options = [(w * k if kind in ('push', 'heat') else w, kind, pt) for w, kind, pt in options]
        if self.push_only:
            only = [o for o in options if o[1] in ('push', 'heat')]
            return only or options
        w = HUNT_WEIGHT.get(role)
        if not w:
            return options
        out = [(x * w.get(k, 1.0), k, pt) for x, k, pt in options if x * w.get(k, 1.0) > 0.0]
        return out or options

    # -------------------------------------------------------------------- tick
    def tick(self, brain):
        snap, me, now = brain.snap, brain.me, brain.now
        team = me.team
        if team == Team.NONE or snap.match.mode == GameMode.FREE_FOR_ALL:
            return
        t = table(team)
        if self.pid is not None and (self.pid != me.player_id or self.team != team):
            table(self.team).quit(self.pid)
        self.team, self.pid = team, me.player_id
        if not me.alive or snap.match.phase != RoundPhase.LIVE:
            if self.chooser.role is not None or self.sig is not None:
                t.quit(self.pid)
                self._drop(now)
            return
        t.join(self.pid)
        role = self.chooser.role
        if role is not None:
            self.time_in[role] = self.time_in.get(role, 0.0) + brain.dt

        bomb = _Bomb(snap)
        mates = {p.player_id: p.pos for p in snap.players if p.alive and p.team == team}
        enemies = sum(1 for p in snap.players if p.alive and is_enemy(team, p.team, snap.match.mode))
        bots = {pid: pos for pid, pos in mates.items() if pid in t.members}
        bots[self.pid] = me.pos
        t.prune(bots)
        replaced = role is not None and t.role_of(self.pid) != role      # another bot took the duty over
        duty = self._settled(self._duty(snap, bomb, t, bots, now), bomb.state, now, replaced, t)
        sit = self._read(brain, bomb, len(mates) + 1, enemies)
        zone = sit.carrying and sit.dist_site is not None and sit.dist_site <= PLANT_ZONE_M
        if bomb.state != BOMB_PLANTED_OURS:
            self.planted_at = self.guard = None
        tl = sit.clock_left
        sig = (brain.lives, sit.alive_team, sit.alive_enemy, bomb.state, sit.carrying, duty, zone,
               0 if not tl > 0.0 or tl >= LATE_S else (1 if tl >= push_s(sit) else 2),
               sit.health < HURT_AT, sit.ammo < DRY_AT, sit.weapon, sit.advantage >= ADVANTAGE)
        events = self._events(self.sig, sig) + self.pending
        if 'round_start' in events:
            self.mate_died = self.enemy_died = None
            self.trade_until = -1.0
        died = [e for e in events if e in ('teammate_death', 'enemy_death')]
        if 'teammate_death' in died:
            self.mate_died = now
        if 'enemy_death' in died:
            self.enemy_died = now
        if died and sit.push and None not in (self.mate_died, self.enemy_died) \
                and (self.trade_until < 0.0 or now >= self.trade_until + TRADE_GAP_S) \
                and abs(self.mate_died - self.enemy_died) <= TRADE_S:
            self.trade_until = now + TRADE_PUSH_S                # one down on each side: a trade
            sit = replace(sit, traded=True)
            events.append('trade')
        if replaced or (role is not None and t.over(self.pid, caps(sit.alive_team, sit.bomb, sit.base))):
            events.append('over_cap')
        self.sig, self.sit, self.pending = sig, sit, []
        if events:
            self._decide(brain, t, sit, bomb, duty, events)
        self._ask_lane(brain)

    def _ask_lane(self, brain):
        """The lane of the role picked last (take_lane), once the bot has a lane of its own. The
        role of a new life is picked on its first live tick, before the respawn state hands the
        bot its lane (lanes.claim_for): the wish waits a tick or two for it."""
        role = self.lane_wish
        if role is None:
            return
        if lanes is None or not switches.on('lanes') or LANE_KIND.get(role) is None:
            self.lane_wish = None
        elif getattr(brain, 'lane_index', None) is not None:
            self.lane_wish = None
            take_lane(brain, role)

    def _settled(self, raw, state, now, replaced, t):
        """The bomb duty to act on: a change counts at once when the bomb itself changed, when
        this bot was replaced, or when the bomb has no carrier; else only after it lasted
        DUTY_SETTLE_S (two bots about as far from the bomb trade places)."""
        if raw == self.duty or self.sig is None or self.sig[3] != state or replaced \
                or (raw == 'grab' and not t.holders('carrier')):
            self.duty, self.duty_wait = raw, None
        else:
            w = self.duty_wait
            if w is None or w[0] != raw or now < w[1]:
                self.duty_wait = (raw, now)
            elif now - w[1] >= DUTY_SETTLE_S:
                self.duty, self.duty_wait = raw, None
        return self.duty

    def _drop(self, now):
        self.chooser = Chooser()
        self.duty = self.duty_wait = None
        self.sig = self.sit = None
        self.lean = self.base
        self.push_point, self.push_only, self.no_hold = None, False, False
        self.lane_wish = None
        self.guard = self.planted_at = None
        self.mate_died = self.enemy_died = None
        self.trade_until = -1.0

    def _duty(self, snap, bomb, t, bots, now):
        """What the bomb's rules ask of this bot: grab, cover, escort, defuser or None."""
        me, team = snap.me, snap.me.team
        if bomb.state == BOMB_FREE:
            duty = objectives.grab_role(snap, bomb.pos, team) if switches.on('single_grabber') else None
            if duty == 'grab':
                t.gap.pop(self.pid, None)
                return duty
            stood_down = objectives._table(team)['banned']
            if t.unclaimed(self.pid, now, bots, bomb.pos, stood_down):
                return 'grab'
            if self.pid in stood_down:
                return duty
            return 'cover' if self._escort(duty == 'cover', t, bots, bomb.pos, t.holders('carrier')) else None
        t.gap.pop(self.pid, None)
        if bomb.state == BOMB_OURS and not me.carrying and bomb.holder is not None:
            mine = objectives.escort_mine(snap, bomb.holder, team)
            return 'escort' if self._escort(mine, t, bots, bomb.holder.pos, (bomb.holder.player_id,)) else None
        if bomb.state == BOMB_PLANTED_THEIRS:
            return t.defuse_duty(self.pid, bots, bomb.pos)
        return None

    def _escort(self, mine, t, bots, pos, skip=()):
        """The one escort keeps the job until a teammate is ESCORT_SWAP_M nearer to what he
        escorts (two bots about as far from it do not hand the job back and forth). mine: the
        nearest-teammate rule (FTB131) names this bot. skip: the carrier."""
        cur = next((p for p in t.holders('escort') if p in bots and p not in skip), None)
        if cur is None:
            return mine
        me = bots[self.pid].dist2d(pos)
        if cur != self.pid:
            return mine and me + ESCORT_SWAP_M < bots[cur].dist2d(pos)
        if mine:
            return True
        near = min((bots[p].dist2d(pos) for p in bots if p != self.pid and p not in skip), default=None)
        return near is None or near + ESCORT_SWAP_M >= me

    def _read(self, brain, bomb, alive_team, alive_enemy):
        me, snap = brain.me, brain.snap
        w = me.weapons.get(Slot.PRIMARY)
        cur = me.weapon or w
        ammo = 1.0
        if cur is not None and cur.mag_size > 0:
            ammo = min(1.0, (cur.ammo_in_mag + cur.ammo_reserve) / (cur.mag_size * 3.0))
        return Situation(
            persona=self.base.key,
            weapon=brain.weapon_meta(w.item).get('cls', '') if w is not None else '',
            alive_team=alive_team, alive_enemy=alive_enemy, bomb=bomb.state, carrying=bool(me.carrying),
            clock_left=getattr(snap.match, 'time_left', 0.0) or 0.0, health=me.health, ammo=ammo,
            dist_home=me.pos.dist2d(bomb.home.pos) if bomb.home is not None else None,
            dist_site=me.pos.dist2d(bomb.site.pos) if bomb.site is not None else None,
            base=bomb.home is not None, push=self._push(), traded=brain.now < self.trade_until)

    @staticmethod
    def _events(old, new):
        if old is None or old[0] != new[0]:
            return ['round_start']
        out = []
        if new[1] != old[1]:
            out.append('teammate_death' if new[1] < old[1] else 'numbers')
            if new[1] <= 1 < old[1]:
                out.append('last_alive')
        if new[2] != old[2]:
            out.append('enemy_death' if new[2] < old[2] else 'numbers')
        if new[3] != old[3] or new[4] != old[4]:
            out.append({BOMB_FREE: 'bomb_free', BOMB_OURS: 'bomb_pickup', BOMB_THEIRS: 'bomb_pickup',
                        BOMB_PLANTED_OURS: 'bomb_planted', BOMB_PLANTED_THEIRS: 'bomb_planted'}.get(
                            new[3], 'bomb_done'))
        if new[5] != old[5] or new[6] != old[6]:
            out.append('bomb_duty')
        if new[7] != old[7]:
            out.append('clock_60' if new[7] == 2 else 'clock_120')
        if new[8] and not old[8]:
            out.append('low_health')
        if new[9] and not old[9]:
            out.append('low_ammo')
        if new[10] != old[10]:
            out.append('weapon')
        if new[11] != old[11]:
            out.append('advantage')
        return out

    # ------------------------------------------------------------------ choice
    def rule(self, sit, bomb, duty):
        """The hard rules: (role, reason, push point) when one names this bot's role, else None."""
        if sit.carrying:
            close = sit.dist_site is not None and sit.dist_site <= PLANT_ZONE_M
            return ('planter' if close else 'carrier'), 'has the bomb', None
        if sit.bomb == BOMB_FREE and (duty == 'grab' or sit.last_alive):
            return 'carrier', 'last alive, the bomb is free' if sit.last_alive else 'nearest to the bomb', None
        if sit.bomb == BOMB_PLANTED_THEIRS:
            if duty == 'defuser':
                return 'defuser', 'nearest to the planted bomb', None
            if duty == 'escort':
                return 'escort', 'covers the defuser', None
            return 'rusher', 'bomb planted at our base', bomb.pos
        if sit.bomb == BOMB_PLANTED_OURS:
            return 'defender', 'guards our planted bomb', None
        if sit.last_alive:
            return 'rusher', 'last alive', None
        if losing_on_clock(sit):
            if duty in ('cover', 'escort'):
                return 'escort', 'losing on the clock, with the bomb', None
            return 'rusher', 'losing on the clock', bomb.site.pos if bomb.site is not None else None
        if duty == 'cover':
            return 'escort', 'covers the bomb', None
        if duty == 'escort':
            return 'escort', 'covers the carrier', None
        return None

    def _decide(self, brain, t, sit, bomb, duty, events):
        now = brain.now
        if 'round_start' in events:
            self.jitter = {r: self.rng.uniform(-JITTER, JITTER) for r in FREE_ROLES}
            self.penalty = {}
        if 'watchdog_3' in events and self.chooser.role is not None:
            self.penalty[self.chooser.role] = now + STUCK_S
        self.penalty = {r: u for r, u in self.penalty.items() if now <= u}
        cur = self.chooser.role
        cap = caps(sit.alive_team, sit.bomb, sit.base)
        others = t.counts()
        mine = t.role_of(self.pid)
        if mine is not None:
            others[mine] -= 1
        sc = scores(sit, others, self.jitter, self.penalty)
        ban = banned(sit)
        open_ = {r: s for r, s in sc.items() if r not in ban and t.room(self.pid, r, cap)}
        ruled = self.rule(sit, bomb, duty)
        losing = losing_on_clock(sit)
        self.no_hold = sit.last_alive or sit.advantage >= ADVANTAGE or losing or sit.carrying
        if ruled is not None:
            new, why, push = ruled
            self.push_point = push
        else:
            hard = any(e in HARD for e in events)
            must = cur is None or cur in DUTY_ROLES or cur not in open_ or 'over_cap' in events
            new = self.chooser.consider(now, open_, hard, must) or cur
            why, self.push_point = events[0], None
        self.push_only = ruled is not None and new == 'rusher' and self.push_point is None and not sit.last_alive
        self.no_hold = self.no_hold or new in DUTY_ROLES
        if new != cur:
            top = sorted(open_.items(), key=lambda kv: -kv[1])[:2]
            self._lines.append('role %s t=%.1f %s -> %s: %s (%s)' % (
                self.pid, now, cur or 'none', new, why if ruled is not None else 'on ' + why,
                ', '.join('%s %.2f' % kv for kv in top)))
            self.chooser.set(now, new)
            self.lean = lean_of(self.base, new, sit.push)
            self.last_push = sit.push     # FTB350: a persona swap (the pro) rebuilds the lean with it
            self.changes += 1 if cur is not None else 0
            self.lane_wish = new          # asked in tick: the first role of a life comes before the lane claim
            hunt = brain.states.get('hunt')
            if hunt is not None and cur is not None:
                hunt.dest = None                 # a new role is a reason for a new destination
            job = brain.states.get('objective')
            if job is not None:
                job.replan_at = 0.0              # and for a fresh look at the objective job
        if t.role_of(self.pid) != new:
            if new in ('carrier', 'defuser', 'escort'):
                t.take_over(self.pid, new)
            else:
                t.take(self.pid, new)
        hold = brain.states.get('hold')
        if hold is not None and brain.state is hold and (self.no_hold or (new != cur and new not in SITTING)):
            hold.until = now                     # up and moving on the next tick
        if 'trade' in events and ruled is None:
            if hold is not None and brain.state is hold and sit.advantage >= 0:
                hold.until = now                 # a trade with the numbers even or ours: up and on

    # ---------------------------------------------------------------- the task
    def plan(self, brain, sticky=None):
        """The objective job of this bot's role in Demolition, or None (it hunts). A teammate down
        beside the bot (the runner offers that job to one bot, FTB201) comes before any job that
        is not urgent, as in objectives.plan; the carrier keeps walking."""
        from . import tactics
        job = tactics.job(brain, self._job(brain, sticky))     # FTB419 retake stack, FTB424 body block
        snap, me = brain.snap, brain.me
        if not me.carrying and (job is None or not job.urgent):
            down = [o for o in snap.match.objectives if o.kind == ObjectiveKind.REVIVE and o.state != 'done'
                    and o.for_team in (me.team, Team.NONE)]
            if down:
                o = min(down, key=lambda q: me.pos.dist2d(q.pos))
                at = me.pos.dist2d(o.pos) <= o.radius
                return Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, True, 'revive')
        return job

    def _job(self, brain, sticky=None):
        snap, me, role = brain.snap, brain.me, self.chooser.role
        if me.carrying:
            job = objectives.plan(snap, self.base, brain.rng, sticky)        # to the site and plant
            if job is None or job.note != 'deliver':
                # the older plan lets a patient carrier guard his own tent with the bomb in hand
                # (the far site scores under the near guard spot): the carrier never camps
                sites = [o for o in snap.match.objectives if o.kind == ObjectiveKind.DELIVER
                         and o.state != 'done' and o.for_team in (me.team, Team.NONE)]
                if sites:
                    o = min(sites, key=lambda q: me.pos.dist2d(q.pos))
                    at = me.pos.dist2d(o.pos) <= o.radius
                    job = Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, True, 'deliver')
            return job
        bomb = _Bomb(snap)
        st = bomb.state
        if role == 'carrier' and st == BOMB_FREE:
            o = bomb.pickup
            at = me.pos.dist2d(o.pos) <= o.radius
            return Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, False, 'grab')
        if role == 'escort':
            if st == BOMB_FREE:
                return Task('hold', bomb.pickup.pos, bomb.pickup.obj_id, COVER_M, False, 'cover the bomb')
            if st == BOMB_OURS and bomb.holder is not None:
                return Task('follow', bomb.holder.pos, bomb.pickup.obj_id, 6.0, False, 'escort')
            if st == BOMB_PLANTED_THEIRS:
                who = table(me.team).defuser
                mate = next((p for p in snap.players if p.player_id == who and p.alive), None)
                if mate is not None:
                    return Task('follow', mate.pos, bomb.planted.obj_id, 6.0, True, 'escort the defuser')
                return Task('hold', bomb.planted.pos, bomb.planted.obj_id, RETAKE_M, True, 'cover the defuse')
        if role == 'defuser' and st == BOMB_PLANTED_THEIRS:
            o = bomb.planted
            at = me.pos.dist2d(o.pos) <= o.radius
            return Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, True, 'disarm')
        if role == 'defender':
            if st == BOMB_PLANTED_OURS:
                return self._guard(brain, bomb.planted)
            if bomb.home is not None:
                o = bomb.home
                return Task('hold', o.pos, o.obj_id, o.radius + 8.0, False, 'defend')
        if role == 'rusher':
            if st == BOMB_PLANTED_THEIRS:
                o = bomb.planted
                return Task('hold', o.pos, o.obj_id, RETAKE_M, True, 'retake the bomb')
            if st == BOMB_THEIRS and bomb.pickup is not None:
                # the STOPPERS nearest go for the enemy's carrier; the other rushers hunt
                at, d = bomb.pickup.pos, me.pos.dist2d(bomb.pickup.pos)
                nearer = sum(1 for p in snap.players if p.alive and p.team == me.team and p.pos.dist2d(at) < d)
                if nearer < STOPPERS:
                    return Task('goto', at, bomb.pickup.obj_id, 4.0, True, 'stop carrier')
        return None

    def _guard(self, brain, planted):
        """Our bomb is planted: a spot within GUARD_M with sight of it, out of the line from the
        enemy's side when there is one; another spot every GUARD_S; clear of the blast at the end."""
        now, rng, bomb = brain.now, self.rng, planted.pos
        if self.planted_at is None or now < self.planted_at:
            self.planted_at = now
        if now - self.planted_at > FUSE_S - LEAVE_S:
            away = bomb.yaw_to(brain.me.pos)
            far = Vec3(bomb.x + BLAST_M * 1.2 * math.cos(away), bomb.y + BLAST_M * 1.2 * math.sin(away), bomb.z)
            return Task('hold', brain.map.nearest_walkable(far), planted.obj_id + '#clear', 4.0, False,
                        'clear the blast')
        g = self.guard
        if g is None or now >= g[1] or now < g[1] - GUARD_S[1]:
            alone = self.sit is not None and self.sit.last_alive
            lo, hi = GUARD_ALONE_S if alone else GUARD_S
            serial = (g[2] + 1) if g is not None else 0
            self.guard = g = (self._guard_point(brain, bomb, rng), now + rng.uniform(lo, hi), serial)
        return Task('hold', g[0], '%s#%d' % (planted.obj_id, g[2]), 2.0, False, 'guard the bomb')

    @staticmethod
    def _guard_point(brain, bomb, rng):
        world = brain.map
        threat = getattr(brain, '_enemy_home', None)       # the bot's own guess, if it has made one
        if threat is None:
            other = Team.MERC if brain.me.team == Team.SEAL else Team.SEAL
            pts = world.spawn_points(other)
            threat = rng.choice(pts) if pts else None
        seen = Vec3(bomb.x, bomb.y, bomb.z + 0.5)
        best, best_score = None, -1e9
        for _ in range(10):
            p = world.random_point(rng, near=bomb, radius=GUARD_M)
            if p is None or p.dist2d(bomb) < GUARD_NEAR_M:
                continue
            eye = Vec3(p.x, p.y, p.z + 1.5)
            if not world.line_of_sight(eye, seen):
                continue
            covered = threat is not None and not world.line_of_sight(eye, Vec3(threat.x, threat.y, threat.z + 1.5))
            score = (2.0 if covered else 0.0) + rng.random() - 1.5 * brain.teammates_near(p, GUARD_APART_M)
            if score > best_score:
                best, best_score = p, score
        return best if best is not None else world.random_point(rng, near=bomb, radius=GUARD_M * 0.6)


def attach(brain):
    """A RoleMind for this brain, or None while the situational_roles switch is off."""
    return RoleMind(brain) if switches.on('situational_roles') else None
