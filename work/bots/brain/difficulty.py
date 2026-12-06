"""Skill: how sharp a bot is, as one 0..1 level turned into human-scale numbers.

Level 0 plays like someone who just unwrapped the game, 1 like a clan regular.
Every bot also gets its own small offsets so two bots at the same level never
feel identical.
"""
from dataclasses import dataclass
import math

LEVELS = {
    'recruit': 0.15,
    'regular': 0.40,
    'veteran': 0.68,
    'elite': 0.90,
}


def _lerp(a, b, t):
    return a + (b - a) * t


@dataclass
class Skill:
    level: float
    reaction_time: float      # median seconds from "enemy on screen" to "I see him"
    aim_error_deg: float      # steady-state wobble around the target
    flick_error_deg: float    # extra miss right after swinging onto a target
    settle_time: float        # seconds for the flick error to bleed off
    turn_speed_deg: float     # top turn rate, degrees per second
    turn_accel_deg: float     # how fast the turn rate builds
    fov_deg: float            # width of what the bot actually pays attention to
    view_distance: float      # metres
    hearing_radius: float     # metres for gunfire
    memory_time: float        # seconds a lost contact is remembered
    trigger_discipline: float  # 0 sprays as soon as roughly on target, 1 waits for the shot
    burst_control: float      # 0 holds the trigger down, 1 fires clean bursts
    mistake_rate: float       # chance per decision of a human slip (hesitate, look wrong way)
    hesitation: float         # seconds of dithering added to decisions

    @staticmethod
    def from_level(level, rng=None):
        """Build a Skill for a 0..1 level (or a name from LEVELS)."""
        if isinstance(level, str):
            level = LEVELS[level]
        t = max(0.0, min(1.0, float(level)))

        def j(spread=0.10):
            return 1.0 + (rng.uniform(-spread, spread) if rng else 0.0)

        return Skill(
            level=t,
            reaction_time=_lerp(0.62, 0.21, t) * j(0.12),
            aim_error_deg=_lerp(5.5, 1.2, t) * j(0.15),
            flick_error_deg=_lerp(14.0, 3.0, t) * j(0.15),
            settle_time=_lerp(0.95, 0.28, t) * j(),
            turn_speed_deg=_lerp(150.0, 300.0, t) * j(),
            turn_accel_deg=_lerp(500.0, 1400.0, t) * j(),
            fov_deg=_lerp(85.0, 120.0, t) * j(0.05),
            view_distance=_lerp(70.0, 140.0, t),
            hearing_radius=_lerp(28.0, 60.0, t) * j(),
            memory_time=_lerp(4.0, 11.0, t) * j(),
            trigger_discipline=_lerp(0.15, 0.9, t) * j(),
            burst_control=_lerp(0.1, 0.9, t) * j(),
            mistake_rate=_lerp(0.14, 0.015, t) * j(0.25),
            hesitation=_lerp(0.55, 0.08, t) * j(0.25),
        )

    def sample_reaction(self, rng, alert=False, periphery=0.0):
        """One reaction delay in seconds.

        Log-normal, so most are near the median with the odd slow one, the way
        people are. `alert` (already in a fight) is quicker; `periphery` 0..1
        (target near the edge of view) is slower.
        """
        median = self.reaction_time * (0.75 if alert else 1.0) * (1.0 + 0.9 * periphery)
        value = median * math.exp(rng.gauss(0.0, 0.28))
        return max(0.10, min(2.5, value))


def lobby_levels(rng, count, centre=0.45, spread=0.22):
    """Skill levels for a whole lobby: mostly average, a couple of sharks, a couple of new kids."""
    out = []
    for _ in range(count):
        roll = rng.random()
        if roll < 0.12:
            lvl = rng.uniform(0.78, 0.97)      # the guy who tops the board every round
        elif roll < 0.27:
            lvl = rng.uniform(0.05, 0.22)      # first week with the game
        else:
            lvl = rng.gauss(centre, spread * 0.6)
        out.append(max(0.03, min(0.98, lvl)))
    from . import skill_mix, switches
    if switches.on("skill_mix"):
        return skill_mix.levels(rng, count, centre)   # FTB240: a few great, some average, some bad
    return out
