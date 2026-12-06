"""Going to check where something happened: a shot, a lost target, a dead teammate."""
import math

from ..interface import Stance
from .base import Scanner, State


class InvestigateState(State):
    name = 'investigate'

    def __init__(self):
        self.point = None
        self.started = 0.0
        self.look_until = None
        self.look_base = 0.0
        self.look_dir = 1.0
        self.scan = None

    def enter(self, ctx):
        me, now = ctx.me, ctx.now
        self.scan = Scanner(ctx.rng)
        self.started = now
        self.look_until = None
        lost = ctx.perception.last_lost(now, within=ctx.skill.memory_time)
        suspect = ctx.perception.best_suspect(me, now)
        if lost is not None and (suspect is None or lost.last_seen >= suspect.time):
            self.point = lost.predicted(now, cap=1.5)
        elif suspect is not None:
            self.point = suspect.pos
        else:
            self.point = None
        if self.point is not None:
            # Do not all run to the same noise: with two teammates already there, come in from
            # the side; with three or more, leave it to them.
            crowd = ctx.teammates_near(self.point, 10.0)
            if crowd >= 3:
                self.point = None
                return
            rng = ctx.rng
            side = 10.0 + rng.uniform(0.0, 6.0) if crowd >= 2 else rng.uniform(0.0, 6.0)
            ang = me.pos.yaw_to(self.point) + rng.choice((-1.0, 1.0)) * math.pi / 2.0
            self.point = self.point + (math.cos(ang) * side, math.sin(ang) * side, 0.0)
            self.point = ctx.map.nearest_walkable(self.point)

    def update(self, ctx, want):
        me, now, p = ctx.me, ctx.now, ctx.persona
        if ctx.perception.pick_target(me) is not None:
            return 'engage'
        if self.point is None or now - self.started > 25.0:
            return ctx.default_state()
        if ctx.wants_objective() and ctx.objective_urgent():
            return 'objective'

        # A fresher, louder lead replaces the current one.
        suspect = ctx.perception.best_suspect(me, now)
        if suspect is not None and suspect.time > self.started + 1.0 and self.look_until is None \
                and suspect.pos.dist2d(self.point) > 10.0:
            self.point = ctx.map.nearest_walkable(suspect.pos)
            self.started = now

        d = me.pos.dist2d(self.point)
        careful = d < 14.0 and ctx.rng_life < (p.caution + p.sneak) * 0.7
        if self.look_until is None:
            arrived = d < 2.5 or (d < 9.0 and ctx.map.line_of_sight(me.eye(), self.point + (0.0, 0.0, 1.0))
                                  and d < 5.0 + 6.0 * p.caution)
            if arrived:
                self.look_until = now + ctx.rng.uniform(1.5, 3.5) + ctx.skill.hesitation
                self.look_base = me.yaw
                self.look_dir = ctx.rng.choice((-1.0, 1.0))
            else:
                want.move_to = self.point
                want.speed = 0.6 if careful else 1.0
                want.stance = Stance.CROUCH if careful and p.sneak > 0.3 else Stance.STAND
                # Walk in looking at the spot once it is close, otherwise look where you are going.
                if d < 18.0:
                    want.look_at = self.point + (0.0, 0.0, 1.2)
                else:
                    want.look_yaw = self.scan.yaw(now, ctx.move_heading(), busy=1.3)
                want.note = 'checking'
                return None

        if now >= self.look_until:
            ctx.perception.drop_suspects_near(self.point)
            return ctx.default_state()
        # Sweep the view round the area.
        span = self.look_until - now
        want.look_yaw = self.look_base + self.look_dir * (3.5 - span) * math.radians(70.0)
        want.stance = Stance.CROUCH if careful else Stance.STAND
        want.note = 'looking around'
        return None
