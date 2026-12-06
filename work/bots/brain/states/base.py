"""Shared pieces for the behaviour states."""
from dataclasses import dataclass
from typing import Optional

from ..interface import Slot, Stance, Vec3


@dataclass
class Desire:
    """What a state wants this tick. The brain turns it into an Intent."""
    move_to: Optional[Vec3] = None     # walk there along a path
    move_dir: Optional[Vec3] = None    # or push straight this way (world space, length 0..1)
    speed: float = 1.0                 # share of top speed when following a path
    look_at: Optional[Vec3] = None     # a point to look at
    look_yaw: Optional[float] = None   # or a bearing to face
    target_id: Optional[int] = None    # player being aimed at
    target_ang_speed: float = 0.0
    fire: bool = False
    alt_fire: bool = False
    aim: bool = False
    lock: bool = False
    reload: bool = False
    stance: Stance = Stance.STAND
    switch_to: Optional[Slot] = None
    interact: bool = False
    heal: bool = False                 # FTB401: use the medkit this tick
    note: str = ''


class State:
    name = 'state'

    def enter(self, ctx):
        """Called when the bot switches into this state."""

    def update(self, ctx, want: Desire) -> Optional[str]:
        """Fill in `want`. Return another state's name to switch to it, else None."""
        return None

    def exit(self, ctx):
        """Called when the bot leaves this state."""


class Scanner:
    """Looks around the way people do while moving: mostly ahead, with glances off to the side."""

    def __init__(self, rng):
        self.rng = rng
        self.next_glance = 0.0
        self.glance_until = -1.0
        self.offset = 0.0

    def yaw(self, now, base_yaw, busy=1.0):
        """Bearing to look along. `busy` > 1 glances more often (nervous), < 1 less."""
        if now >= self.next_glance:
            self.offset = self.rng.choice((-1.0, 1.0)) * self.rng.uniform(0.5, 1.5)
            self.glance_until = now + self.rng.uniform(0.35, 0.9)
            self.next_glance = self.glance_until + self.rng.uniform(1.5, 4.5) / max(0.2, busy)
        return base_yaw + (self.offset if now < self.glance_until else 0.0)
