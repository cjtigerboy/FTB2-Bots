"""Hand grenades thrown the way the real client throws them (capture play-20261116-022802,
client 102 throwing three M67s at 592.8, 594.0 and 595.5 s):

1. Select: reliable SealState field 8 = grenade item id (121 M67), field 32 = 1.
2. Throw: field 23 toggles, and a GrenadeState object (class 3, "KProjectileObject") is created
   in the thrower's own id block: position, velocity (units/s, y up), state 1, thrower = own seal.
3. Flight: unreliable FieldUpdates with position and velocity about every 0.1 s (gravity about
   98 units/s^2; the grenade bounces and rolls).
4. Detonation about 2.5 s after the throw: one reliable FieldUpdate velocity (0, 0, 0) and
   state 2. Every machine computes its own damage from it. DeleteNetObject about 1 s later.
5. Field 8 goes back to the gun (and 32 to its fire mode).
Captured launch speed about 275 units/s standing. The kill feed weapon for a grenade kill is the
grenade's item id (121), the killer the thrower (captures: 31 = 121 / 168 / 171).
"""
import math

G = 98.0                 # units/s^2
SPEED = {"stand": 275.0, "crouch": 230.0, "prone": 170.0}
FUSE = 2.5               # s from the throw
DELETE_AFTER = 1.0       # s after detonation
WINDUP = (0.55, 0.9)     # s from selecting the grenade to the throw
UPDATE = 0.1             # s between flight updates
MAX_RANGE = 700.0        # units (mp-actions.json throw limit, standing)
FRAG = 121
SMOKE = 122
FLASH = 123
GAS = 125
EXPLOSIVE_IDS = {121, 122, 123, 125, 126, 129, 137, 143, 145, 151, 152, 153, 158, 164, 168, 171, 172, 180}
NO_BLAST = {122, 123, 125}          # smoke, flash and tear gas: no splash damage
# fuses by item (FTB067, docs/sp-data.md section 19): M67 2.5, flash 2.0, smoke 5.0, gas 4.0,
# Stinger 2.5, HE 5.0 s; C4 and satchel 8.5 s
FUSES = {121: 2.5, 122: 5.0, 123: 2.0, 125: 4.0, 126: 5.0, 129: 2.5, 151: 8.5, 152: 8.5}
# placed explosives (claymore, PMN mine, C4, satchel): blast damage and radius in units
# (FTB067); bots do not place them yet but take their damage when a player does
# FTB369: the satchel (152) is 100 x 150 (weapons.json, docs/sp-data.md), not the C4's 40 x 70
PLACED_BLAST = {153: (7.0, 150.0), 158: (5.0, 50.0), 151: (40.0, 70.0), 152: (100.0, 150.0)}
SMOKE_RADIUS_M = 4.0
SMOKE_SECONDS = 20.0                # cloud life (not traced; a typical SOCOM smoke)


def launch_velocity(start, target, speed, lob=False):
    """(vx, vy, vz) that carries a grenade from start to target (game units, y up) at this
    speed; the low arc unless lob; None when out of reach."""
    dx, dy, dz = target[0] - start[0], target[1] - start[1], target[2] - start[2]
    d = math.hypot(dx, dz)
    if d < 1.0:
        return None
    v2 = speed * speed
    disc = v2 * v2 - G * (G * d * d + 2.0 * dy * v2)
    if disc < 0:
        return None
    root = math.sqrt(disc)
    tan_t = (v2 + root) / (G * d) if lob else (v2 - root) / (G * d)
    theta = math.atan(tan_t)
    h = speed * math.cos(theta)
    return (h * dx / d, speed * math.sin(theta), h * dz / d)


ARC_SPARE_S = 0.3        # FTB469: a thrown item lands at least this long before its fuse runs out


def arc_fix_on():
    try:
        from brain import switches
        return switches.on("arc_fix")
    except ImportError:
        return False


TUBE_SPEED = 425.0       # units/s, Clayton's M203 rounds (hunt-20261116-032502)
TUBE_IDS = {164, 168, 171, 172, 180}    # M203 HE / frag, GL-36 frag, ZX25, GS-1 frag


class Grenade:
    def __init__(self, obj, pos, vel, ground_y, t0, item=FRAG, fuse=FUSE, impact=False):
        self.obj = obj
        self.pos = list(pos)
        self.vel = list(vel)
        self.ground_y = ground_y
        self.t0 = t0
        self.t = t0
        self.item = item
        self.fuse_at = t0 + fuse
        self.impact = impact        # launcher rounds burst where they land
        self.bounces = 0
        self.rest = False
        self.detonated = False
        self.deleted = False

    def step(self, now):
        """Integrate to now (small steps); bounce on the ground plane of the target."""
        while self.t < now - 1e-6:
            dt = min(0.02, now - self.t)
            self.t += dt
            if self.rest:
                continue
            self.vel[1] -= G * dt
            for i in range(3):
                self.pos[i] += self.vel[i] * dt
            if self.pos[1] <= self.ground_y and self.vel[1] < 0:
                self.pos[1] = self.ground_y
                self.bounces += 1
                if self.bounces >= 3 or abs(self.vel[1]) < 15.0:
                    self.vel = [0.0, 0.0, 0.0]
                    self.rest = True
                else:
                    self.vel = [self.vel[0] * 0.4, -self.vel[1] * 0.3, self.vel[2] * 0.4]


def aim_point(rng, start, target, launcher=False):
    """Where a throw or a launcher round is aimed (game units). A hand throw: distance off by up
    to about 15 %, a few degrees to the side. A launcher round (Clayton, 2026-11-16: the airburst
    and grenade launchers were deadly): the range guess is worse and the round lands near the
    target, not on it, with a miss that grows with range (1 sigma per axis about 4 m at 30 m, 6 m at 60 m), so a
    direct kill is occasional and most rounds wound or scare."""
    tx, ty, tz = target
    d = math.hypot(tx - start[0], tz - start[2])
    if not launcher:
        k = 1.0 + rng.gauss(0.0, 0.08)
        a = math.atan2(tz - start[2], tx - start[0]) + math.radians(rng.gauss(0.0, 3.0))
        return (start[0] + math.cos(a) * d * k, ty, start[2] + math.sin(a) * d * k)
    k = 1.0 + rng.gauss(0.0, LAUNCH_RANGE_ERR)
    a = math.atan2(tz - start[2], tx - start[0]) + math.radians(rng.gauss(0.0, LAUNCH_SIDE_DEG))
    x, z = start[0] + math.cos(a) * d * k, start[2] + math.sin(a) * d * k
    sigma = LAUNCH_MISS_BASE + LAUNCH_MISS_PER_UNIT * d     # a round-shaped scatter around the aim
    return (x + rng.gauss(0.0, sigma), ty, z + rng.gauss(0.0, sigma))


LAUNCH_RANGE_ERR = 0.10       # launcher range guess, share of the distance (1 sigma)
LAUNCH_SIDE_DEG = 2.5
LAUNCH_MISS_BASE = 25.0       # scatter per axis, 1 sigma: 2.5 m plus 6 % of the range (30 m: 4.3 m)
LAUNCH_MISS_PER_UNIT = 0.06


class Thrower:
    """One soldier's grenades: selection, windup, the object and its flight, detonation and
    cleanup. send(kind, payload) is given by the bot: kind 'reliable' or 'unreliable'."""

    def __init__(self, bot, count=2, speed=None, impact=False, windup=WINDUP, mode=1,
                 cooldown=(8.0, 15.0), recover=0.6):
        self.bot = bot
        self.count = count
        self.speed = speed            # None: the hand-throw speed for the stance
        self.impact = impact
        self.windup_range = windup
        self.mode = mode
        self.cooldown = cooldown
        self.recover = recover
        self.state = "idle"          # idle, windup, recover
        self.t_state = 0.0
        self.target = None
        self.lob = False
        self.flying = []
        self.next_ok = 0.0
        self.item = FRAG

    @property
    def busy(self):
        return self.state != "idle"

    def abort(self):
        """The thrower died: drop the throw in progress (grenades already flying go on)."""
        self.state = "idle"

    def start(self, now, target, lob=False, item=FRAG, cook=0.0):
        """cook: seconds the pin is out before the throw (a cooked frag bursts on arrival); the
        fuse counts from the pin, so the hold is part of it."""
        if self.busy or self.count <= 0:
            return False
        self.state, self.t_state = "windup", now
        self.windup = self.bot.rng.uniform(*self.windup_range) + max(0.0, cook)
        self.cook = max(0.0, cook)
        self.target, self.lob, self.item = target, lob, item
        self.bot.hold_item(item, self.mode)          # field 8 = grenade (32 = 1) or launcher (17)
        return True

    def tick(self, now):
        b = self.bot
        if self.state == "windup" and now - self.t_state >= self.windup:
            self.throw(now)
            self.state, self.t_state = "recover", now
        elif self.state == "recover" and now - self.t_state >= self.recover:
            b.hold_item(None, None)                  # back to the gun
            self.state = "idle"
        for g in list(self.flying):
            g.step(now)
            if not g.detonated and (now >= g.fuse_at or (g.impact and g.bounces > 0)):
                g.detonated = True
                b.grenade_detonated(g)
            elif not g.detonated and now - getattr(g, "sent_t", -1.0) >= UPDATE and not (g.rest and getattr(g, "sent_rest", False)):
                g.sent_t = now
                g.sent_rest = g.rest
                b.grenade_flight(g)
            if g.detonated and not g.deleted and now >= g.fuse_at + DELETE_AFTER:
                g.deleted = True
                b.grenade_delete(g)
                self.flying.remove(g)

    def throw(self, now):
        b = self.bot
        start = b.hand_position()
        tx, ty, tz = self.target
        rng = b.rng
        d = math.hypot(tx - start[0], tz - start[2])
        aim = aim_point(rng, start, self.target, self.impact)
        speed = self.speed or SPEED.get(b.stance, 275.0)
        vel = launch_velocity(start, aim, speed, self.lob) or launch_velocity(start, aim, speed, True)
        if vel is None:
            return
        if self.lob and not self.impact and arc_fix_on():
            # FTB469: at throw speed the high arc is in the air 4-5 s; a frag (2.5 s) or flash
            # (2.0 s) burst overhead. Too long for what is left of the fuse: the low arc instead.
            left = FUSES.get(self.item, FUSE) - max(0.0, getattr(self, "cook", 0.0))
            if d / max(1.0, math.hypot(vel[0], vel[2])) > left - ARC_SPARE_S:
                low = launch_velocity(start, aim, speed, False)
                if low is not None:
                    vel = low
        obj = b.free_object_id()
        if obj is None:
            return
        fuse = 3.0 if self.impact else FUSES.get(self.item, FUSE)
        if not self.impact and getattr(self, "cook", 0.0):
            # never so long that it bursts in the hand or short of the target
            flight = d / max(1.0, math.hypot(vel[0], vel[2]))
            fuse = max(flight + 0.15, fuse - self.cook)
        g = Grenade(obj, start, vel, ty, now, self.item, fuse=fuse, impact=self.impact)
        self.count -= 1
        self.flying.append(g)
        self.next_ok = now + rng.uniform(*self.cooldown)
        b.grenade_thrown(g)
