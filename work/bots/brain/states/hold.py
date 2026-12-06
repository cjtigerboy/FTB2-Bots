"""Sitting on a spot and watching a sightline (camping, overwatch)."""
import math

from ..interface import Stance, wrap_angle
from .. import door_hold, fightfeel, lanes, pace, switches, tactics
from .base import State



CAMPERS = ('camper', 'sniper')   # the only personas that crouch or go prone when not fighting

class HoldState(State):
    name = 'hold'

    def __init__(self):
        self.until = 0.0
        self.face = 0.0
        self.stance = Stance.CROUCH
        self.sweep_phase = 0.0
        self.sweep_speed = 0.5
        self.spot = None

    def enter(self, ctx):
        p, rng, me = ctx.persona, ctx.rng, ctx.me
        roles = getattr(ctx, 'roles', None)
        if roles is not None:
            p = roles.lean                       # how long and how low goes by the role
        lo, hi = p.camp_seconds
        # nobody camps a spot for long without contact (Clayton, 2026-11-16: bots sat and camped
        # too much): 10-20 s, campers and snipers 30-45 s; nobody camps late in a round
        cap = (30.0, 45.0) if p.key in CAMPERS or not switches.on("short_holds") else (10.0, 20.0)
        self.until = ctx.now + min(rng.uniform(lo, hi), rng.uniform(*cap))
        self.until = tactics.hold_until(ctx, self.until)     # FTB420 score mood
        if switches.on("pace_mood"):
            self.until = ctx.now + pace.hold_for(ctx, self.until - ctx.now, cap[1])   # FTB428
        if ctx.late_round() or ctx.last_alive() or (roles is not None and not roles.may_hold(ctx)) \
                or lanes.off_lane(ctx):
            self.until = ctx.now                 # nobody camps late, the last man alive never does,
                                                 # and nobody camps on another bot's lane
        self.spot = me.pos
        threat = ctx.enemy_spawn_guess()
        if ctx.heat and rng.random() < 0.6:
            threat = ctx.heat[-1]
        self.face = me.pos.yaw_to(threat) if threat is not None else me.yaw
        roll = rng.random()
        if p.key in CAMPERS or not switches.on("crouch_campers_only"):
            self.stance = Stance.PRONE if roll < p.prone_fight * 1.5 else \
                (Stance.CROUCH if roll < 0.85 else Stance.STAND)
        else:
            self.stance = Stance.STAND          # outside a fight only campers crouch
        self.sweep_phase = rng.uniform(0.0, 6.28)
        self.sweep_speed = rng.uniform(0.25, 0.6)
        if switches.on("door_hold"):             # FTB458: a door hold: crouched on the choke, 15-40 s
            door_hold.shape_hold(ctx, self)

    def update(self, ctx, want):
        me, now, p = ctx.me, ctx.now, ctx.persona
        if ctx.perception.pick_target(me) is not None:
            return 'engage'
        if ctx.wants_objective() and ctx.objective_urgent():
            return 'objective'
        nxt = tactics.leave_hold(ctx)            # FTB417 a trade, FTB421 a sniper moving on
        if nxt:
            return nxt
        if switches.on("door_hold") and door_hold.should_leave(ctx, self):
            return 'hunt'                        # FTB458: the last one alive does not sit on a door

        suspect = ctx.perception.best_suspect(me, now)
        if suspect is not None and now - suspect.time < 4.0:
            if ctx.perception.under_fire(now) or ctx.rng.random() < p.aggression * ctx.dt * 0.8:
                return 'investigate'
            # Stay put but swing the view toward the noise.
            self.face = me.pos.yaw_to(suspect.pos)

        if now >= self.until:
            return 'hunt'

        self.sweep_phase += self.sweep_speed * ctx.dt
        arc = math.radians(38.0)
        want.look_yaw = wrap_angle(self.face + math.sin(self.sweep_phase) * arc)
        want.stance = self.stance
        want.aim = p.key == 'sniper'
        if self.spot is not None and me.pos.dist2d(self.spot) > 1.5:
            want.move_to = self.spot
        w = me.weapon
        if w is not None and not me.reloading and w.ammo_reserve > 0 and fightfeel.wants_reload(ctx, w, 0.7):
            want.reload = True
        want.note = 'watching'
        return None
