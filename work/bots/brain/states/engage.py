"""The gunfight: aiming, trigger control, movement, reloads, and losing the target."""
import math

from .. import ammo_aware, cover_kit, fightfeel, mistakes, nerve, one_target, rivals, switches
from ..interface import RoundPhase, Slot, Stance, Vec3
from .base import State

AIM_HEIGHT = {Stance.STAND: 1.25, Stance.CROUCH: 0.85, Stance.PRONE: 0.25}


class EngageState(State):
    name = 'engage'

    def __init__(self):
        self.target_id = None
        self.stance = Stance.STAND
        self.strafe_dir = 1.0
        self.strafe_flip_at = 0.0
        self.strafe_started = 0.0
        self.burst_until = -1.0
        self.pause_until = -1.0
        self.tap_next = -1.0
        self.lost_since = None
        self.linger = 0.0
        self.spray_lost = False
        self.chase_lost = False
        self.retreating = False
        self.retreat_point = None
        self.dry_until = None
        self.push = False
        self.throw_at = None
        self.throw_slot = None
        self.throw_done_at = None
        self.rush_until = -1.0
        self.waste = False

    def enter(self, ctx):
        rng = ctx.rng
        self.target_id = None
        self.lost_since = None
        self.retreating = False
        self.retreat_point = None
        self.dry_until = None
        self.burst_until = self.pause_until = self.tap_next = -1.0
        self.strafe_dir = rng.choice((-1.0, 1.0))
        self.strafe_flip_at = ctx.now + rng.uniform(0.4, 1.4)
        self.push = rng.random() < fightfeel.press_start(ctx.persona.aggression) and not nerve.alone(ctx)   # FTB436
        self.throw_at = self.throw_slot = self.throw_done_at = None
        self.contact_t = ctx.now
        self.change_after = fightfeel.press_stall(rng.uniform(9.0, 12.0))
        self.reposition = None
        self.reposition_until = -1.0
        self.rush_until = -1.0
        self.waste = False

    # ---------------------------------------------------------------- helpers
    def _choose_stance(self, ctx, dist):
        p, rng = ctx.persona, ctx.rng
        roll = rng.random()
        if dist > 25.0 and roll < p.prone_fight:
            return Stance.PRONE
        if roll < p.prone_fight + p.crouch_fight:
            return Stance.CROUCH
        return Stance.STAND

    def _other_gun(self, me):
        other = Slot.SECONDARY if me.current_slot == Slot.PRIMARY else Slot.PRIMARY
        w = me.weapons.get(other)
        return other if w is not None and (w.ammo_in_mag > 0 or w.ammo_reserve > 0) else None

    def _flank_spot(self, ctx, threat):
        """A walkable spot 8-14 m to one side of the line to the threat."""
        me, rng = ctx.me, ctx.rng
        bearing = me.pos.yaw_to(threat) + rng.choice((-1.0, 1.0)) * math.radians(rng.uniform(55.0, 90.0))
        r = rng.uniform(8.0, 14.0)
        spot = Vec3(me.pos.x + math.cos(bearing) * r, me.pos.y + math.sin(bearing) * r, me.pos.z)
        return ctx.map.nearest_walkable(ctx.map.random_point(rng, near=spot, radius=3.0))

    def _find_cover(self, ctx, threat_eye):
        """A nearby spot the threat cannot see, or home if none turns up."""
        me, rng = ctx.me, ctx.rng
        best = None
        for _ in range(8):
            cand = ctx.map.random_point(rng, near=me.pos, radius=14.0)
            if not ctx.map.line_of_sight(threat_eye, cand + (0.0, 0.0, 1.0)):
                if best is None or me.pos.dist2d(cand) < me.pos.dist2d(best):
                    best = cand
        if best is None:
            homes = ctx.map.spawn_points(me.team)
            best = min(homes, key=me.pos.dist2d) if homes else None
        return best

    # ----------------------------------------------------------------- update
    def update(self, ctx, want):
        me, now, p, sk, rng = ctx.me, ctx.now, ctx.persona, ctx.skill, ctx.rng
        c = ctx.perception.pick_target(me, self.target_id)
        c = one_target.pick(ctx, c)          # FTB536: plan against the man the gun is on
        if c is None:
            return self._lost(ctx, want)

        self.lost_since = None
        d = max(0.5, me.pos.dist(c.pos))
        runs_it_in = ctx.rng_life < 0.5 + 0.5 * p.objective_focus
        if me.carrying and d > 14.0 and runs_it_in and not ctx.perception.under_fire(now, 0.5):
            return 'objective'      # got the bomb and nobody close: stop trading shots and run it in
        if c.player_id != self.target_id:
            self.target_id = c.player_id
            self.stance = self._choose_stance(ctx, d)
            ctx.remember_heat(c.pos)
            self.contact_t = now
            rush = mistakes.rush(ctx, d, c.player_id)             # FTB334: now and then a run straight at him
            if rush > 0.0 and not nerve.alone(ctx):               # FTB436: the last man makes no blind run
                self.rush_until = now + rush
        # A fight that goes nowhere: 9-12 s without taking a hit (and the target still up), so
        # change something: push in (aggressive or short gun) or move to a new angle.
        if now - self.contact_t > self.change_after and now - ctx.perception.last_hit_time > self.change_after:
            self.contact_t = now
            self.change_after = fightfeel.press_stall(rng.uniform(9.0, 12.0))
            short = (ctx.weapon_meta(me.weapon.item) if me.weapon is not None else {}).get('cls') in ('smg', 'shotgun')
            if short or rng.random() < fightfeel.press_push(0.15 + 0.35 * p.aggression) or ctx.late_round():
                self.push = True
            else:
                self.reposition = self._flank_spot(ctx, c.pos)
                self.reposition_until = now + rng.uniform(2.5, 4.0)

        if not self.push and me.health >= 0.5 and fightfeel.press_on_hits(ctx, c.player_id, p.aggression, now):
            self.push = True                 # press: our Hits are landing on him, go in

        cover_kit.react_spot(self, ctx, c.pos)                    # FTB402: shot at, dive to cover

        aim_point = Vec3(c.pos.x, c.pos.y, c.pos.z + AIM_HEIGHT[c.stance])
        want.look_at = aim_point
        want.target_id = c.player_id
        bearing = me.pos.yaw_to(c.pos)
        side = Vec3(-math.sin(bearing), math.cos(bearing), 0.0)
        rel = c.vel - me.vel
        want.target_ang_speed = abs(rel.x * side.x + rel.y * side.y) / d
        want.stance = self.stance
        want.lock = d < 55.0

        w = me.weapon
        meta = ctx.weapon_meta(w.item) if w is not None else {}
        cls = meta.get('cls', 'assault_rifle')
        reach = meta.get('max_range', 60.0)
        ideal = meta.get('ideal_range', 30.0)
        want.aim = d > 22.0 and (cls in ('sniper', 'rifle') or d > 38.0)

        # -------------------------------------------------- weapon handling
        if me.current_slot not in (Slot.PRIMARY, Slot.SECONDARY) and self.throw_at is None:
            want.switch_to = Slot.PRIMARY
        elif w is not None and w.ammo_in_mag <= 0 and not me.reloading:
            if self.dry_until is None:
                # Weaker players keep squeezing an empty gun for a moment before it sinks in.
                self.dry_until = now + sk.hesitation * rng.uniform(0.4, 1.4)
            if now >= self.dry_until:
                other = self._other_gun(me)
                ow = me.weapons.get(other) if other else None
                quick_swap = ow is not None and ow.ammo_in_mag > 0 and d < 18.0 and rng.random() < sk.level + 0.2
                if w.ammo_reserve <= 0 or quick_swap:
                    if other is not None:
                        want.switch_to = other
                        self.dry_until = None
                else:
                    want.reload = True
        else:
            self.dry_until = None
            if me.current_slot == Slot.SECONDARY and d > reach * 1.1:
                pw = me.weapons.get(Slot.PRIMARY)
                if pw is not None and pw.ammo_in_mag > 0:
                    want.switch_to = Slot.PRIMARY

        # -------------------------------------------------------- movement
        lo, hi = p.ideal_range
        lo = (lo + ideal * 0.5) / 2.0
        hi = min((hi + ideal * 1.3) / 2.0, reach)
        caution = p.caution * (rivals.caution(ctx, c.player_id) if switches.on('rivalries') else 1.0)  # FTB488
        if not self.retreating and me.health < 0.4 and ctx.rng_fight < caution:
            self.retreating = True
            self.retreat_point = cover_kit.retreat_spot(ctx, Vec3(c.pos.x, c.pos.y, c.pos.z + 1.5), self._find_cover)
        elif not self.retreating and cover_kit.wants_break(self, ctx):    # FTB401: hurt, break off to heal
            self.retreating = True
            eye = Vec3(c.pos.x, c.pos.y, c.pos.z + 1.5)
            self.retreat_point = cover_kit.break_spot(ctx, eye) or self._find_cover(ctx, eye)
        if not self.retreating and nerve.breaks(ctx):                 # FTB436: a Hit sends him to cover close by
            spot = self._find_cover(ctx, Vec3(c.pos.x, c.pos.y, c.pos.z + 1.5))
            if spot is not None and me.pos.dist2d(spot) < nerve.BREAK_M:
                self.retreating, self.retreat_point = True, spot
        if self.retreating and self.retreat_point is not None and me.pos.dist2d(self.retreat_point) > 1.5:
            want.move_to = self.retreat_point
            want.stance = Stance.STAND
            want.note = 'backing off'
        elif now < self.rush_until and d > 4.0:
            want.move_to = c.pos                     # FTB334: out into the open, straight at him
            want.stance = Stance.STAND
            want.note = 'ran out'
        elif self.reposition is not None and now < self.reposition_until and me.pos.dist2d(self.reposition) > 1.5:
            want.move_to = self.reposition
            want.stance = Stance.STAND
            want.note = 'new angle'
        elif cover_kit.reload_move(self, ctx, want, c.pos, d):        # FTB400: reload behind cover or crouched
            pass
        elif self.stance == Stance.PRONE:
            want.note = 'prone'
        else:
            if now >= self.strafe_flip_at or (now - self.strafe_started > 0.4 and me.vel.length2d() < 0.3
                                               and p.strafe > 0.2):
                self.strafe_dir = -self.strafe_dir
                self.strafe_started = now
                self.strafe_flip_at = now + rng.uniform(0.35, 1.5) / (0.5 + p.strafe)
            forward = Vec3(math.cos(bearing), math.sin(bearing), 0.0)
            along = 0.0
            if d > hi and (self.push or d > reach):
                along = 1.0
            elif d < lo * 0.6 and p.aggression < 0.55:
                along = -0.8
            elif d > hi * 0.8 and self.push:
                along = 0.4
            sideways = p.strafe * self.strafe_dir
            if d > 20.0 and not self.push:
                # at range a player stops juking and settles his aim (short taps, steady)
                sideways *= 0.3
            if me.reloading:
                sideways = max(0.6, p.strafe) * self.strafe_dir
                along = min(along, -0.3 * p.caution)
            if along >= 1.0 and d > 18.0:
                want.move_to = c.pos          # long way to go: use a real path
                want.stance = Stance.STAND
            else:
                mv = Vec3(forward.x * along + side.x * sideways, forward.y * along + side.y * sideways, 0.0)
                n = mv.length2d()
                want.move_dir = mv.scale(1.0 / n) if n > 1.0 else mv
            want.note = 'fighting'

        # ------------------------------------------------------------- fire
        live = ctx.snap.match.phase == RoundPhase.LIVE
        loaded = w is not None and w.ammo_in_mag > 0 and not me.reloading
        tol = 8.0 + (1.8 - 8.0) * sk.trigger_discipline + math.degrees(math.atan(0.4 / d))
        on_target = ctx.aim.target_id == c.player_id and ctx.aim.off_target_deg < tol
        in_reach = d <= reach * 1.25 or rng.random() < p.spray * 0.05

        if live and self.dry_until is not None and now < self.dry_until:
            want.fire = on_target            # click, click
        elif live and loaded and on_target and in_reach:
            if meta.get('automatic', True):
                if now >= self.pause_until:
                    if now >= self.burst_until:
                        length = rng.uniform(0.3, 0.8) + (1.0 - sk.burst_control) * rng.uniform(0.4, 1.8)
                        if d < 10.0:
                            length += 0.6
                        self.burst_until = now + length
                        self.pause_until = self.burst_until + rng.uniform(0.1, 0.4) * (0.4 + sk.burst_control)
                    want.fire = now < self.burst_until
            elif now >= self.tap_next:
                want.fire = True
                gap = rng.uniform(0.8, 1.5) if cls == 'sniper' else rng.uniform(0.18, 0.42)
                self.tap_next = now + gap / (0.7 + 0.5 * sk.level)

        # Grenade launcher: the noobtuber's first answer to everything.
        if live and ctx.tubes_left > 0 and now >= ctx.tube_ready_at and 12.0 < d < 70.0 \
                and w is not None and ctx.has_tube(w) and ctx.aim.off_target_deg < tol * 3.0 \
                and rng.random() < p.tube_love * ctx.dt * 4.0:
            want.alt_fire = True
            ctx.tubes_left -= 1
            ctx.tube_ready_at = now + rng.uniform(2.5, 4.5)
        if switches.on("ammo_aware"):            # FTB457: a bot low on rounds does not open a fight at range
            ammo_aware.engage(ctx, self, want, d)
        return None

    # ------------------------------------------------------------ target lost
    def _lost(self, ctx, want):
        me, now, p, rng = ctx.me, ctx.now, ctx.persona, ctx.rng
        last = ctx.perception.contacts.get(self.target_id) if self.target_id is not None else None

        if self.lost_since is None:
            self.lost_since = now
            self.linger = fightfeel.press_linger(rng.uniform(0.5, 1.5) * (0.6 + p.patience) + ctx.skill.hesitation)
            self.spray_lost = rng.random() < p.spray
            self.chase_lost = rng.random() < fightfeel.press_chase(p.chase)
            self.throw_at = None
            self.rush_until = -1.0
            self.waste = mistakes.waste_reload(ctx, me.weapon)    # FTB334: a half-full magazine changed at once
            if last is not None and ctx.nades_left > 0 and rng.random() < p.nade_love * 0.5:
                slot = ctx.grenade_slot()
                d = me.pos.dist(last.pos)
                if slot is not None and 9.0 < d < 32.0:
                    self.throw_slot = slot
                    self.throw_at = now + rng.uniform(0.5, 0.9)
                    self.throw_done_at = self.throw_at + 0.7
                    self.linger = max(self.linger, self.throw_done_at - now + 0.2)

        if last is None or not last.noticed:
            # Target is down (or gone for good). Hold the view a beat, then move on.
            if now - self.lost_since < min(self.linger, 0.45):
                want.stance = self.stance
                want.note = 'confirming'
                return None
            return self._after(ctx)

        guess = last.predicted(now, cap=0.8)
        want.look_at = Vec3(guess.x, guess.y, guess.z + 1.1)
        want.stance = self.stance
        want.note = 'lost him'

        if self.throw_at is not None:
            # Lob a grenade at where he went.
            if now < self.throw_at:
                want.switch_to = self.throw_slot
            elif now < self.throw_at + 0.15 and me.current_slot == self.throw_slot:
                want.fire = True
                if now + ctx.dt >= self.throw_at + 0.15:
                    ctx.nades_left -= 1
            elif now >= self.throw_done_at - 0.3:
                want.switch_to = Slot.PRIMARY
            want.note = 'grenade'
        elif self.spray_lost and now - self.lost_since < 0.5:
            w = me.weapon
            want.fire = w is not None and w.ammo_in_mag > 0 and not me.reloading \
                and ctx.snap.match.phase == RoundPhase.LIVE

        if now - self.lost_since < self.linger:
            w = me.weapon
            if w is not None and not me.reloading and w.ammo_reserve > 0 \
                    and ((self.waste and w.ammo_in_mag < w.mag_size) or fightfeel.wants_reload(ctx, w, 0.35, self.lost_since)) and self.throw_at is None:
                want.reload = True
            return None
        if me.current_slot not in (Slot.PRIMARY, Slot.SECONDARY):
            want.switch_to = Slot.PRIMARY
        if self.chase_lost and not self.retreating:
            return 'investigate'
        return self._after(ctx)

    def _after(self, ctx):
        if fightfeel.press_hold(ctx.persona.patience) > ctx.rng.random() and not ctx.wants_objective():
            return 'hold'
        return ctx.default_state()
