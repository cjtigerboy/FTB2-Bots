"""Roaming the map looking for a fight.

FTB348 (switch plan_ahead; Clayton, 2026-11-18: "faster reasoning or predictive so theyre always
1-2 steps away so they are constantly moving like real players or holding positions"): AHEAD_M
before a destination the bot already knows what comes next. It rolls then whether it will hold
there (the same odds as the rolls on arrival) and, if not, picks its next destination at once and
walks on without slowing into the old one. A bot that will hold walks in and holds. The roll uses
the state's own generator (AHEAD_LABEL), so the brain's stream is unchanged with the switch off.
"""
import math
import random
import zlib

from .. import ammo_aware, door_hold, variety, fightfeel, imitate, lanes, map_knowledge, pace, quiet, rivals, spawn_rush, switches, tactics
from ..interface import Stance, Vec3
from .base import Scanner, State

NO_PATH_S = 2.0          # a destination without a path this long counts as one failure ...
FAILS_TO_DROP = 2        # ... and after this many it is dropped
BAD_DEST_S = 30.0        # a dropped destination is not picked again (within BAD_DEST_M) for this long
BAD_DEST_M = 6.0
STALL_S = (15.0, 40.0)   # nobody idles within STALL_M of one spot longer than this outside a fight
STALL_M = 3.0
AHEAD_M = 4.5            # FTB348: the next step is known this far before a destination
AHEAD_LABEL = zlib.crc32(b'plan_ahead')


class HuntState(State):
    name = 'hunt'

    def __init__(self):
        self.dest = None
        self.dest_kind = ''
        self.sneaking = False
        self.scan = None
        self.leg_started = 0.0
        self.recheck_at = 0.0
        self.nopath_since = None
        self.fails = 0
        self.bad = []            # (point, until): destinations that proved unreachable
        self.anchor = None       # (point, since, limit) for the stall rule
        self.ahead = None        # FTB348: 'hold' or 'go', rolled AHEAD_M before the destination
        self.leg_len = 0.0
        self.ahead_rng = None

    def enter(self, ctx):
        self.scan = Scanner(ctx.rng)
        self.dest = None
        self.ahead = None
        self.recheck_at = ctx.now + ctx.rng.uniform(4.0, 9.0)

    def _pick_destination(self, ctx):
        me, rng, p = ctx.me, ctx.rng, ctx.persona
        roles = getattr(ctx, 'roles', None)
        if roles is not None:
            p = roles.lean                       # the role's lean on where to go (brain/roles.py)
        p = tactics.lean(ctx, p)                 # FTB420 score mood
        options = []   # (weight, kind, point)

        late = ctx.late_round()
        enemy_home = ctx.enemy_spawn_guess()
        if enemy_home is not None:
            options.append(((0.4 + 2.2 * p.aggression) * (3.0 if late else 1.0) * imitate.push_factor(ctx), 'push',
                            self._lane_point(ctx, enemy_home)))

        pois = ctx.map.points_of_interest()
        if pois and not late:
            options.append((0.6 + 2.0 * p.patience, 'post', rng.choice(pois)))

        if ctx.heat:
            options.append(((1.2 + p.chase) * (2.0 if late else 1.0), 'heat',
                            self._near(ctx, rng.choice(ctx.heat), 8.0)))

        mate = ctx.nearest_teammate()
        if mate is not None:
            options.append((0.3 + 1.5 * (1.0 - p.aggression) * (1.0 - p.patience), 'group',
                            self._near(ctx, mate.pos, 6.0)))

        options.append((1.0, 'roam', ctx.map.random_point(rng)))
        q = quiet.option(ctx, p)                  # ground the team has not been to (roam_quiet)
        if q is not None:
            options.append(q)
        if p.key == 'flanker':
            options.append((2.5, 'flank', self._flank_point(ctx, enemy_home)))
        if switches.on('rivalries'):
            r = rivals.option(ctx, p)             # FTB488: where the player who keeps killing us was
            if r is not None:
                options.append(r)

        if switches.on("map_knowledge"):
            options += map_knowledge.options(ctx)     # FTB431: the map's classic spots (brain/map_knowledge.py)
        if switches.on("pace_mood"):
            options = pace.weigh(ctx, options)   # FTB428: this round's pace
        if roles is not None:
            options = roles.hunt_options(ctx, options)
        if switches.on("ammo_aware"):            # FTB457: low on rounds: fewer long pushes, back to the team
            options = ammo_aware.hunt_options(ctx, options)
        if switches.on("door_hold"):             # FTB458: a choke the enemy used this match
            door = door_hold.option(ctx, p)
            if door is not None:
                options.append(door)
        options = variety.weigh(ctx, self, options)   # FTB517-520: group less, a new opening, the home spot
        weights = [w for w, _, _ in options]
        self.bad = [(b, u) for b, u in self.bad if u > ctx.now]
        for spread in range(3):                  # FTB517/518: a pick on top of a teammate's is drawn again
            for _ in range(4):
                _, kind, point = rng.choices(options, weights=weights)[0]
                if not any(point.dist2d(b) < BAD_DEST_M for b, _ in self.bad):
                    break
            if not (kind == 'rival' and rivals.free(ctx, point)) and not (kind == 'door' and switches.on("door_hold")):
                point = lanes.shape(ctx, kind, point, self.bad)  # a bot with a lane travels on it (brain/lanes.py); FTB488 a near rival pick and FTB458 a door spot stay as they are
            if kind in ('rival', 'door', 'heat') or not variety.crowded(ctx, point):
                break
        self.fails = 0
        self.nopath_since = None
        self.dest = ctx.map.nearest_walkable(point)
        self.dest_kind = kind
        self.sneaking = rng.random() < p.sneak
        self.leg_started = ctx.now
        self.ahead = None
        self.leg_len = me.pos.dist2d(self.dest) if self.dest is not None else 0.0
        rush = spawn_rush.take(ctx) if switches.on("spawn_rush") else None
        if rush is not None:                     # FTB437: the round-start sprint (after the usual draws)
            self.dest, self.dest_kind, self.sneaking = rush, 'rush', False
            self.leg_len = me.pos.dist2d(rush)
        variety.claim(ctx, self.dest)            # FTB517/519: the team sees the call; next life avoids it

    def _ahead(self, ctx, now, p):
        """FTB348: AHEAD_M before the destination, roll the hold now; if the bot will not hold,
        its next destination is picked at once and it walks on. True: hold here now."""
        me = ctx.me
        if self.leg_len < AHEAD_M * 1.5 or now - self.leg_started > 45.0:
            return False                         # short legs and run-out legs go the old way
        d = me.pos.dist2d(self.dest)
        if self.ahead is None:
            if d > AHEAD_M:
                return False
            if self.ahead_rng is None:
                self.ahead_rng = random.Random(AHEAD_LABEL ^ (int(getattr(me, 'player_id', 0)) * 7919))
            r = self.ahead_rng
            late, last = ctx.late_round(), ctx.last_alive()
            stays = False
            if not late and not last:
                if self.dest_kind == 'post' and r.random() < 0.3 + 0.7 * p.patience:
                    stays = True
                elif r.random() < p.patience * 0.5:
                    stays = True
            self.ahead = 'hold' if stays else 'go'
        if self.ahead == 'go':
            self._pick_destination(ctx)          # the next step, before this one ends
            return False
        if ctx.nav.arrived(me.pos, 2.5 if self.dest_kind == 'post' else 2.0):
            self.ahead = None
            return True
        return False

    def _path_lost(self, ctx, now):
        """Keep the destination when the follower loses its path (it plans again from where the
        bot stands); only a destination that stays without a path NO_PATH_S twice is dropped and
        kept out of the next picks for a while. Live (Clayton's session, 12:50): a new
        destination every 2.4 s after each refused step: the back-and-forth he saw."""
        if ctx.nav.goal is None or ctx.nav.has_path():
            self.nopath_since = None
            return False
        if self.nopath_since is None:
            self.nopath_since = now
            return False
        if now - self.nopath_since < NO_PATH_S:
            return False
        self.fails += 1
        self.nopath_since = None
        if self.fails < FAILS_TO_DROP:
            return False
        if self.dest is not None:
            self.bad.append((self.dest, now + BAD_DEST_S))
        return True

    def _stalled(self, ctx, now):
        p = ctx.me.pos
        a = self.anchor
        if a is None or p.dist2d(a[0]) > STALL_M:
            self.anchor = (p, now, ctx.rng.uniform(*STALL_S))
            return False
        if now - a[1] > a[2]:
            self.anchor = None
            return True
        return False

    def _lane_point(self, ctx, target):
        """Push toward the target along this bot's lane: the middle, or 25-35 m out to one side
        of the straight line, so a team arrives from three directions instead of one file."""
        me, rng = ctx.me, ctx.rng
        lane = ctx.lane()
        if lane == 0:
            return self._near(ctx, target, 14.0)
        ang = me.pos.yaw_to(target) + lane * math.pi / 2.0
        r = rng.uniform(25.0, 35.0)
        mid = Vec3((me.pos.x + target.x) / 2.0 + math.cos(ang) * r,
                   (me.pos.y + target.y) / 2.0 + math.sin(ang) * r, target.z)
        return self._near(ctx, mid, 8.0)

    def _near(self, ctx, point, radius):
        return ctx.map.random_point(ctx.rng, near=point, radius=radius)

    def _flank_point(self, ctx, enemy_home):
        """A point well off the straight line between here and the enemy."""
        me, rng = ctx.me, ctx.rng
        if enemy_home is None:
            return ctx.map.random_point(rng)
        mid = Vec3((me.pos.x + enemy_home.x) / 2.0, (me.pos.y + enemy_home.y) / 2.0, me.pos.z)
        ang = me.pos.yaw_to(enemy_home) + rng.choice((-1.0, 1.0)) * math.pi / 2.0
        reach = max(12.0, me.pos.dist2d(enemy_home) * 0.45)
        side = Vec3(mid.x + math.cos(ang) * reach, mid.y + math.sin(ang) * reach, mid.z)
        return ctx.map.random_point(rng, near=side, radius=8.0)

    def update(self, ctx, want):
        me, now, p = ctx.me, ctx.now, ctx.persona
        if getattr(ctx, 'roles', None) is not None:
            p = ctx.roles.lean                   # sitting down on arrival goes by the role

        if ctx.perception.pick_target(me) is not None:
            return 'engage'
        if ctx.wants_objective() and ctx.has_objective_task():
            return 'objective'
        nxt = tactics.leave_hunt(ctx)            # FTB417 a trade
        if nxt:
            return nxt
        suspect = ctx.perception.best_suspect(me, now)
        if suspect is not None and now - suspect.time < 6.0 and lanes.answers(ctx, suspect.pos):
            return 'investigate'             # (a bot with a lane leaves far noises to the lane they are on)
        if switches.on("bomb_rotate"):
            from .. import bomb_rotate
            bomb_rotate.steer(ctx, self)         # FTB430: the defence moves with the bomb
        if switches.on("bomb_timing"):
            from .. import bomb_timing
            bomb_timing.fake_push(ctx, self)     # FTB434: a decoy's loud run down another lane

        if switches.on("spawn_rush"):
            spawn_rush.check(ctx, self)          # FTB437: the rush ends on arrival or after a while
        lost = self._path_lost(ctx, now) if switches.on("keep_destination") else \
            (ctx.nav.goal is not None and not ctx.nav.has_path() and now - self.leg_started > 2.0)
        if switches.on("stall_limit") and self._stalled(ctx, now):
            lost = True                          # idling near one spot too long: move on
        door = self.dest_kind == 'door' and switches.on("door_hold")      # FTB458
        if door and not lost and door_hold.arrived(ctx, self):
            return 'hold'
        if switches.on("plan_ahead") and not lost and self.dest is not None and not door:
            to_hold = self._ahead(ctx, now, p)
            if to_hold:
                return 'hold'
        if self.dest is None or ctx.nav.arrived(me.pos, 2.0) or now - self.leg_started > 45.0 or lost:
            late = ctx.late_round()
            if switches.on("plan_ahead") and self.ahead is not None:
                self.ahead = None                # rolled on the way in: no second roll at the door
                self._pick_destination(ctx)
            elif self.dest is not None and self.dest_kind == 'post' and ctx.nav.arrived(me.pos, 2.5) \
                    and not late and not ctx.last_alive() \
                    and ctx.rng.random() < imitate.hold_odds(ctx, 0.3 + 0.7 * p.patience):
                return 'hold'                    # (FTB499: odds blended with the player's own, switch imitate_decisions)
            elif self.dest is not None and ctx.nav.arrived(me.pos, 2.0) and not late and not ctx.last_alive() \
                    and ctx.rng.random() < imitate.hold_odds(ctx, p.patience * 0.5):
                return 'hold'
            else:
                self._pick_destination(ctx)
        if variety.trail_wait(ctx, self):        # FTB521: let the teammate in front get ahead
            want.stance = Stance.STAND
            want.look_yaw = self.scan.yaw(now, ctx.move_heading(), busy=0.7 + ctx.skill.level)
            want.note = 'spacing'
            return None
        want.move_to = self.dest
        sneak = self.sneaking and not lanes.in_base(ctx)     # a bot with a lane does not creep out of its base
        want.speed = 0.6 if sneak and not ctx.late_round() else 1.0
        want.stance = Stance.CROUCH if sneak else Stance.STAND
        heading = ctx.move_heading()
        want.look_yaw = self.scan.yaw(now, heading, busy=0.7 + ctx.skill.level)
        if switches.on("map_knowledge"):
            map_knowledge.look(ctx, want)            # FTB431: hold the look on a classic spot coming into view
        want.note = self.dest_kind

        w = me.weapon
        if w is not None and not me.reloading and w.ammo_reserve > 0 and fightfeel.wants_reload(ctx, w, 0.5):
            want.reload = True
        return None
