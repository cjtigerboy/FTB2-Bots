"""Human-like view control.

The bot never snaps. Its view is turned by a rate that builds up, tops out and
eases off, like a thumb on the analog nub. On top of where it means to aim sit
two errors:
  - a flick error, set when it swings onto a new target and bled off as it settles
  - a slow wobble that never fully goes away and grows when either side is moving
    or the bot has just been hit
"""
import math

from .interface import wrap_angle

_RAD = math.pi / 180.0


class AimModel:
    def __init__(self, skill, rng):
        self.skill = skill
        self.rng = rng
        self.yaw = 0.0
        self.pitch = 0.0
        self.yaw_rate = 0.0
        self.pitch_rate = 0.0
        self.wobble_yaw = 0.0
        self.wobble_pitch = 0.0
        self.flick_yaw = 0.0
        self.flick_pitch = 0.0
        self.flinch = 0.0
        self.target_id = None
        self.off_target_deg = 180.0   # how far the bot believes its crosshair is from its aim point
        self._synced = False

    def sync(self, yaw, pitch):
        """Adopt the body's real view angles (at spawn, or if the game moved the view)."""
        self.yaw, self.pitch = yaw, pitch
        self.yaw_rate = self.pitch_rate = 0.0
        self._synced = True

    def hit(self, amount=1.0):
        """Taking damage throws the aim off for a moment."""
        self.flinch = min(2.5, self.flinch + amount)
        kick = self.skill.aim_error_deg * _RAD * 1.5 * amount
        self.wobble_yaw += self.rng.gauss(0.0, kick)
        self.wobble_pitch += self.rng.gauss(0.0, kick * 0.6)

    def update(self, dt, want_yaw, want_pitch, target_id=None, target_ang_speed=0.0, moving=0.0):
        """Advance the view by dt seconds toward (want_yaw, want_pitch).

        target_id        who is being aimed at (None when just looking around)
        target_ang_speed how fast the target crosses the view, radians/second
        moving           0..1, how hard the bot itself is moving
        Returns (yaw, pitch) to use this tick.
        """
        sk, rng = self.skill, self.rng
        if dt <= 0.0:
            return self.yaw, self.pitch

        # New target: the first swing lands off by an amount that grows with the size of the swing.
        if target_id != self.target_id:
            self.target_id = target_id
            if target_id is not None:
                swing = abs(wrap_angle(want_yaw - self.yaw))
                scale = sk.flick_error_deg * _RAD * min(1.0, 0.25 + swing / (math.pi / 2.0))
                self.flick_yaw = rng.gauss(0.0, scale)
                self.flick_pitch = rng.gauss(0.0, scale * 0.45)

        decay = math.exp(-dt * 3.0 / max(0.05, sk.settle_time))
        self.flick_yaw *= decay
        self.flick_pitch *= decay
        self.flinch *= math.exp(-dt / 0.45)

        # Slow wobble (an Ornstein-Uhlenbeck walk): drifts, and is pulled back toward zero.
        sigma = sk.aim_error_deg * _RAD
        if target_id is None:
            sigma *= 0.35
        else:
            sigma *= 1.0 + 0.8 * moving + min(2.0, target_ang_speed / (40.0 * _RAD)) + self.flinch
        tau = 0.35
        pull = math.exp(-dt / tau)
        push = math.sqrt(max(0.0, 1.0 - pull * pull))
        self.wobble_yaw = self.wobble_yaw * pull + rng.gauss(0.0, sigma) * push
        self.wobble_pitch = self.wobble_pitch * pull + rng.gauss(0.0, sigma * 0.6) * push

        aim_yaw = want_yaw + self.wobble_yaw + self.flick_yaw
        aim_pitch = want_pitch + self.wobble_pitch + self.flick_pitch

        d_yaw = wrap_angle(aim_yaw - self.yaw)
        d_pitch = aim_pitch - self.pitch

        # Rate the thumb is asking for: proportional close in, capped far out.
        top = sk.turn_speed_deg * _RAD
        gain = 5.0 + 7.0 * sk.level
        want_yaw_rate = max(-top, min(top, d_yaw * gain))
        want_pitch_rate = max(-top * 0.6, min(top * 0.6, d_pitch * gain))
        step = sk.turn_accel_deg * _RAD * dt
        self.yaw_rate += max(-step, min(step, want_yaw_rate - self.yaw_rate))
        self.pitch_rate += max(-step, min(step, want_pitch_rate - self.pitch_rate))

        self.yaw = wrap_angle(self.yaw + self.yaw_rate * dt)
        self.pitch = max(-1.2, min(1.2, self.pitch + self.pitch_rate * dt))

        left_yaw = wrap_angle(aim_yaw - self.yaw)
        left_pitch = aim_pitch - self.pitch
        self.off_target_deg = math.hypot(left_yaw, left_pitch) / _RAD
        return self.yaw, self.pitch
