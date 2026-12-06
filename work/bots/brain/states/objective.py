"""Playing the mode: carrying, planting, defusing, capturing, guarding."""
import math

from ..interface import Stance, wrap_angle
from .. import fightfeel, lanes, switches
from .base import Scanner, State


class ObjectiveState(State):
    name = 'objective'

    def __init__(self):
        self.task = None
        self.replan_at = 0.0
        self.scan = None
        self.guard_spot = None
        self.guard_face = 0.0
        self.guard_phase = 0.0

    def enter(self, ctx):
        self.scan = Scanner(ctx.rng)
        self.task = None
        self.replan_at = 0.0
        self.guard_spot = None

    def update(self, ctx, want):
        me, now, p = ctx.me, ctx.now, ctx.persona

        if now >= self.replan_at or self.task is None:
            sticky = self.task.obj_id if self.task else None
            new = ctx.plan_objective(sticky)
            if new is None:
                return 'hunt'
            if self.task is None or new.obj_id != self.task.obj_id or new.action != self.task.action:
                self.guard_spot = None
            self.task = new
            self.replan_at = now + ctx.rng.uniform(0.6, 1.4)
        task = self.task

        from .. import objectives as _obj
        target = ctx.perception.pick_target(me)
        if target is not None:
            d = me.pos.dist(target.pos)
            busy = task.action == 'interact' and d > 15.0 and ctx.rng_life < p.objective_focus
            # Carrying the bomb: most players leg it unless the enemy is right on top of them.
            running = bool(me.carrying) and d > 14.0 and ctx.rng_life < 0.5 + 0.5 * p.objective_focus
            # FTB210: the team's grabber, a few steps from the bomb, takes it first
            dash = _obj.grab_dash(task, me, d)
            if not (busy or running or dash):
                return 'engage'
        elif not (task.urgent or _obj.appointed(task, me.team)):
            # (the team's grabber keeps going: investigate would send him straight back, FTB210)
            suspect = ctx.perception.best_suspect(me, now)
            if suspect is not None and now - suspect.time < 3.0 and ctx.perception.under_fire(now):
                return 'investigate'

        if task.action == 'interact':
            want.interact = True
            want.stance = Stance.CROUCH
            want.look_at = task.pos + (0.0, 0.0, 0.5)
            if me.pos.dist2d(task.pos) > task.radius * 0.6:
                want.move_to = task.pos
            want.note = task.note
        elif task.action == 'hold':
            if switches.on("stall_limit") and self.guard_spot is not None and \
                    now - getattr(self, "guard_t", now) > getattr(self, "guard_for", 1e9):
                self.guard_spot = None               # a guard takes another angle every 15-40 s
            if switches.on("bomb_rotate") and self.guard_spot is not None:
                from .. import bomb_rotate
                if bomb_rotate.guard_moved(ctx, task):
                    self.guard_spot = None           # FTB430: rotated to the bomb's lane
            if self.guard_spot is None:
                self.guard_spot = ctx.map.random_point(ctx.rng, near=task.pos, radius=task.radius)
                self.guard_spot = lanes.guard_point(ctx, task, self.guard_spot)   # defenders watch their lane
                self.guard_t = now
                self.guard_for = ctx.rng.uniform(15.0, 40.0) * (1.5 if p.key in ('camper', 'sniper') else 1.0)
                threat = ctx.enemy_spawn_guess()
                self.guard_face = self.guard_spot.yaw_to(threat) if threat is not None else me.yaw
                self.guard_phase = ctx.rng.uniform(0.0, 6.28)
            if me.pos.dist2d(self.guard_spot) > 1.8:
                want.move_to = self.guard_spot
                want.look_yaw = self.scan.yaw(now, ctx.move_heading())
            else:
                self.guard_phase += 0.45 * ctx.dt
                want.look_yaw = wrap_angle(self.guard_face + math.sin(self.guard_phase) * math.radians(45.0))
                want.stance = Stance.CROUCH if (p.key in ('camper', 'sniper') or (not switches.on('crouch_campers_only')
                                                and p.crouch_fight > 0.3)) else Stance.STAND
            want.note = task.note
        elif task.action == 'follow':
            if me.pos.dist2d(task.pos) > task.radius:
                want.move_to = task.pos
            want.look_yaw = self.scan.yaw(now, ctx.move_heading(), busy=1.4)
            want.note = task.note
        else:
            want.move_to = lanes.via(ctx, task)                  # carrier, his hunters: down their lanes
            want.look_yaw = self.scan.yaw(now, ctx.move_heading(), busy=1.2)
            want.note = task.note
            if switches.on("bomb_timing") and task.note in ('deliver', 'disarm'):
                from .. import bomb_timing               # FTB434: late plant, fake lead, ninja defuse
                (bomb_timing.deliver if task.note == 'deliver' else bomb_timing.disarm)(ctx, task, want)

        w = me.weapon
        if w is not None and not me.reloading and w.ammo_reserve > 0 and fightfeel.wants_reload(ctx, w, 0.4) \
                and target is None:
            want.reload = True
        return None
