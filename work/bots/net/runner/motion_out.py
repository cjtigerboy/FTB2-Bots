"""Motion output: what a bot's soldier sends so the other screen moves it the way we do.

The other game moves a remote soldier from its sticks (fields 18 forward, 20 strafe, 19 turn)
between position updates and corrects to each position when it arrives. Whenever the sticks say
one thing and the positions another, the soldier runs ahead and is pulled back, which looks
like lag. This file holds the pad model both sides share and the body rules that keep sticks
and positions in step:

- the body walks the real time that passed since the last pass (no lost time after a late pass),
  in short steps so walls are still checked, never faster than the real speed, and along the
  pad that was already sent: a new pad counts from now on, never for time already gone;
- speed builds up and runs down over a few passes;
- the sticks sent always describe the movement that really happened: a wall slide sends the
  slide's direction, a blocked soldier sends released sticks;
- the turn stick goes back to 0 when the turn ends.

Which way to go is not decided here. The runner hands in the pad it wants, already worked out
against the heading it sends, in one of the pad's eight directions and held for a moment
(docs/net-interface.md, "Smooth sending hooks"); this file never smooths or changes that
direction. Nothing here touches the network or the map: the runner passes in a move callback.
"""

import math

# Ground speed in units/s by stick direction, measured from Clayton's soldier (10 units = 1 m)
FORWARD = 58.0
SIDEWAYS = 38.0
BACK = 40.0
FORWARD_DIAGONAL = 62.0
STANCE_SCALE = {"stand": 1.0, "crouch": 0.5, "prone": 0.2}
RUN = 127                   # a stick axis pushed all the way
WALK = 64                   # half way: about 83 % of the speed
PUSH_FLOOR = 0.65           # partial stick: speed = full speed x (0.65 + 0.35 x push)
TURN_DEG_PER_UNIT = 5.2     # field 19: deg/s of heading per unit
TURN_MAX = 37

# Build-up and run-down of speed. The real client slides about 4 units after a run; its stream does
# not tell the build-up apart from none at all (the fit is flat from 0 to 0.4 s), and a long
# build-up makes the other screen run ahead at every start. So: a few passes, 2 units at most.
ACCEL_S = 0.08              # s from rest to full speed
DECEL_S = 0.08              # s from full speed to rest
SUB_STEP_S = 0.1            # longest single step handed to the move callback (wall checks)
MAX_CATCH_UP_S = 0.5        # a stall longer than this is not walked in full
# a slide is sent as run, walk or released sticks, whichever is nearest to its real speed
SLOW_SHARE = 0.42           # under this share of the direction's speed: sticks released, positions only
RUN_SHARE = 0.91            # at or over this share: run; between the two: walk
KEEP_DEG = 15.0             # a change of line over this keeps only the speed along the new line


def direction_speed(fwd, side):
    """Full-stick ground speed (units/s, standing) for a stick direction."""
    if fwd > 0 and side:
        return FORWARD_DIAGONAL
    if fwd > 0:
        return FORWARD
    if fwd < 0:
        return BACK
    return SIDEWAYS


def stick_speed(fwd, side, stance="stand"):
    """Ground speed (units/s) the pad model gives for a stick pair and stance; 0 with both released."""
    if not fwd and not side:
        return 0.0
    push = min(1.0, max(abs(fwd), abs(side)) / float(RUN))
    return direction_speed(fwd, side) * STANCE_SCALE.get(stance, 1.0) * (PUSH_FLOOR + (1.0 - PUSH_FLOOR) * push)


def pad_direction(fwd, side, yaw):
    """Unit vector (x, z) in game axes a stick pair points along for a soldier facing `yaw` (brain
    radians: 0 = +x, game z is the brain's y; positive side = left). None with both released."""
    if not fwd and not side:
        return None
    fx, fy = math.cos(yaw), math.sin(yaw)
    dx = fwd * fx - side * fy
    dz = fwd * fy + side * fx
    k = math.hypot(dx, dz)
    return dx / k, dz / k


def stick_velocity(fwd, side, yaw, stance="stand"):
    """Velocity (vx, vz) in game units/s a soldier facing `yaw` gets from a stick pair: the other
    screen's movement between position updates."""
    d = pad_direction(fwd, side, yaw)
    if d is None:
        return 0.0, 0.0
    v = stick_speed(fwd, side, stance)
    return d[0] * v, d[1] * v


def sticks_for(vx, vz, yaw, stance="stand"):
    """The stick pair that describes a real velocity (game units/s) for a soldier facing `yaw`:
    the nearest of the pad's eight directions, pushed to run or walk. (0, 0) when the movement
    is nearer to standing than to a walk: it is carried by the position updates alone."""
    speed = math.hypot(vx, vz)
    if speed < 1e-6:
        return 0, 0
    fx, fy = math.cos(yaw), math.sin(yaw)
    f = vx * fx + vz * fy                    # along the facing
    s = -vx * fy + vz * fx                   # toward the left (positive field 20)
    octant = int(round(math.atan2(s, f) / (math.pi / 4.0))) % 8
    uf, us = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))[octant]
    share = speed / (direction_speed(uf, us) * STANCE_SCALE.get(stance, 1.0))
    if share < SLOW_SHARE:
        return 0, 0
    top = RUN if share >= RUN_SHARE else WALK
    return uf * top, us * top


def _angle(a, b):
    """Degrees between two unit vectors."""
    return math.degrees(math.acos(max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1]))))


def turn_stick(rate):
    """Field 19 for a heading turn rate in rad/s (brain yaw, counter-clockwise positive)."""
    return max(-TURN_MAX, min(TURN_MAX, int(round(math.degrees(rate) / TURN_DEG_PER_UNIT))))


class PadModel:
    """The other screen's side of the pad model: a soldier moved from the sticks it was sent.
    advance() returns the movement over dt. By default speed is there at once and gone at once,
    the strictest reading (any build-up on our side then shows as drift); pass accel_s / decel_s
    to try a model with build-up and run-down."""

    def __init__(self, accel_s=0.0, decel_s=0.0):
        self.accel_s = accel_s
        self.decel_s = decel_s
        self.gain = 0.0
        self.dir = None
        self.speed = 0.0

    def advance(self, dt, fwd, side, yaw, stance="stand"):
        dx = dz = 0.0
        while dt > 1e-9:
            h = min(dt, 0.02)
            dt -= h
            g0 = self.gain
            if fwd or side:
                self.dir = pad_direction(fwd, side, yaw)
                self.speed = stick_speed(fwd, side, stance)
                self.gain = min(1.0, g0 + h / self.accel_s) if self.accel_s > 0 else 1.0
                if self.accel_s <= 0:
                    g0 = 1.0
            else:
                if g0 <= 0.0 or self.decel_s <= 0:
                    self.gain = 0.0
                    continue
                self.gain = max(0.0, g0 - h / self.decel_s)
            d = self.speed * 0.5 * (g0 + self.gain) * h
            dx += self.dir[0] * d
            dz += self.dir[1] * d
        return dx, dz


class MotionOut:
    """One soldier's body: walks the pad the runner wants and says which sticks to send.

        out = MotionOut()
        out.reset(now)                                   # spawn, respawn, round start, death
        out.step(now, fwd, side, yaw, stance, move)      # every pass while alive
        fwd, side = out.sticks                           # fields 18 and 20 to send
        turn = out.turn(now, yaw)                        # field 19, with every heading send

    fwd, side: the pad the runner wants (-127..127) against yaw, the heading it sends. move(dx, dz)
    tries a step of dx, dz game units from the soldier's place and returns the step that happened
    as (dx, dz): the same pair when free, another pair after a wall slide, None when blocked. The
    callback owns the position; MotionOut never sees the map.
    """

    def __init__(self, accel_s=ACCEL_S, decel_s=DECEL_S, sub_step_s=SUB_STEP_S, max_catch_up_s=MAX_CATCH_UP_S):
        self.accel_s = accel_s
        self.decel_s = decel_s
        self.sub_step_s = sub_step_s
        self.max_catch_up_s = max_catch_up_s
        self.stats = {"passes": 0, "late_passes": 0, "dropped_s": 0.0, "blocked": 0, "slides": 0}
        self.reset(None)

    def reset(self, now):
        """Standing still at a new place (spawn, respawn, round start, death)."""
        self.last = now
        self.pad = (0, 0)           # the pad the body is walking on: what the other screen was last told
        self.gain = 0.0             # 0..1 share of the pad's speed reached so far
        self.run_dir = None         # unit vector the body is moving along (kept while it runs down)
        self.run_speed = 0.0        # full speed of the pad it runs on
        self.vel = (0.0, 0.0)       # real velocity over the last pass, game units/s
        self.sticks = (0, 0)        # what to send in fields 18 and 20
        self.blocked = False
        self._turn_yaw = None
        self._turn_t = None
        self._turn = 0

    # -- body ------------------------------------------------------------------
    def step(self, now, fwd, side, yaw, stance, move):
        """Walk from the last pass to `now`, then take the new pad. Returns the time walked (s)."""
        if self.last is None:
            self.last = now
        dt = now - self.last
        self.last = now
        moved_x = moved_z = 0.0
        hit = False
        if dt > 0.0:
            self.stats["passes"] += 1
            if dt > self.sub_step_s:
                self.stats["late_passes"] += 1
            if dt > self.max_catch_up_s:
                self.stats["dropped_s"] += dt - self.max_catch_up_s
                dt = self.max_catch_up_s
            # the time that passed is walked on the pad the other screen already has
            left = dt
            while left > 1e-9:
                h = min(left, self.sub_step_s)
                left -= h
                dist = self._speed_step(h)
                if dist <= 0.0 or self.run_dir is None:
                    continue
                got = move(self.run_dir[0] * dist, self.run_dir[1] * dist)
                if got is None:
                    hit = True
                    self.gain = 0.0             # stopped by the wall: the next push starts from rest
                    continue
                g = math.hypot(got[0], got[1])
                if g > dist > 0.0:              # never further than the real speed allows for this slice
                    got = (got[0] * dist / g, got[1] * dist / g)
                moved_x += got[0]
                moved_z += got[1]
                if got[0] * self.run_dir[0] + got[1] * self.run_dir[1] < dist * 0.98:
                    hit = True
            self.vel = (moved_x / dt, moved_z / dt)
        self.blocked = hit and math.hypot(moved_x, moved_z) < 1e-6
        if self.blocked:
            self.stats["blocked"] += 1
        elif hit:
            self.stats["slides"] += 1
        # from now on: the new pad
        same = self._take(fwd, side, yaw, stance)
        self._fit_sticks(yaw, stance, hit and same)
        return max(0.0, dt)

    def _speed_step(self, h):
        """Distance for a slice of h seconds: speed builds up toward the pad's over accel_s and
        runs down along the last line over decel_s after a release."""
        g0 = self.gain
        if self.pad != (0, 0):
            self.gain = min(1.0, g0 + h / self.accel_s) if self.accel_s > 0 else 1.0
        elif g0 <= 0.0:
            return 0.0
        else:
            self.gain = max(0.0, g0 - h / self.decel_s) if self.decel_s > 0 else 0.0
        return self.run_speed * 0.5 * (g0 + self.gain) * h

    def _take(self, fwd, side, yaw, stance):
        """The pad for the time to come, as given. Returns True when the line stays the same."""
        new = pad_direction(fwd, side, yaw)
        same = (new is None) == (self.pad == (0, 0))
        if new is not None:
            if self.run_dir is not None and self.gain > 0.0:
                swing = _angle(self.run_dir, new)
                if swing > KEEP_DEG:
                    same = False
                    self.gain *= max(0.0, math.cos(math.radians(swing)))
            self.run_dir = new
            self.run_speed = stick_speed(fwd, side, stance)
        self.pad = (fwd, side)
        return same

    # -- sticks ----------------------------------------------------------------
    def _fit_sticks(self, yaw, stance, slid):
        """Fields 18/20: the pad while the body really follows it; the pair that describes the
        real movement after a slide; released sticks when blocked or too slow to describe."""
        if self.pad == (0, 0) or self.blocked:
            self.sticks = (0, 0)               # released: the run-down goes out as positions
        elif slid:
            self.sticks = sticks_for(self.vel[0], self.vel[1], yaw, stance)
        else:
            self.sticks = self.pad

    def turn(self, now, yaw):
        """Field 19 for the heading change since the last call; 0 once the heading stands still."""
        if self._turn_yaw is None or self._turn_t is None or now <= self._turn_t:
            self._turn_yaw, self._turn_t = yaw, now
            return self._turn
        d = (yaw - self._turn_yaw + math.pi) % (2.0 * math.pi) - math.pi
        self._turn = turn_stick(d / (now - self._turn_t))
        self._turn_yaw, self._turn_t = yaw, now
        return self._turn

    def moving(self):
        """True while the body is under way (pad held, or running down)."""
        return self.gain > 0.0 or self.pad != (0, 0)
