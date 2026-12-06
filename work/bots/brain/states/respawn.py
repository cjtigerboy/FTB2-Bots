"""Dead, waiting, and the first second after spawning."""
from .. import pace, spawn_rush, switches, variety
from ..interface import RoundPhase, Stance
from .base import Scanner, State


class RespawnState(State):
    name = 'respawn'

    def __init__(self):
        self.ready_at = None
        self.scan = None
        self.base_yaw = 0.0
        self.fidget_until = -1.0

    def enter(self, ctx):
        self.ready_at = None
        self.scan = Scanner(ctx.rng)

    def update(self, ctx, want):
        me, now = ctx.me, ctx.now
        if not me.alive:
            self.ready_at = None
            want.note = 'dead'
            return None

        if self.ready_at is None:
            # Just got a body. People take a beat to find their bearings.
            ctx.on_spawn()
            variety.on_spawn(ctx)                # FTB516-520
            self.base_yaw = me.yaw
            # Staggered departures: rushers leave at once, careful players take a few seconds,
            # so a team does not leave spawn as one pack.
            p = ctx.persona
            stagger = ctx.rng.uniform(0.0, 1.0) * (1.0 - p.aggression) * 6.0
            self.ready_at = now + ctx.rng.uniform(0.25, 0.9) + ctx.skill.hesitation + stagger
            if switches.on('pace_mood'):
                self.ready_at = now + pace.depart(ctx, self.ready_at - now)     # FTB428
            if switches.on('spawn_rush'):
                self.ready_at = now + spawn_rush.depart(ctx, self.ready_at - now)   # FTB437
            self.ready_at = now + variety.depart(ctx, self.ready_at - now)          # FTB516 staggered_start

        want.look_yaw = self.scan.yaw(now, self.base_yaw, busy=1.5)

        if ctx.snap.match.phase != RoundPhase.LIVE:
            # Pre-round: stand around, look about, the odd crouch like a bored player.
            want.note = 'waiting'
            if now > self.fidget_until and ctx.rng.random() < 0.01:
                self.fidget_until = now + ctx.rng.uniform(0.2, 0.5)
            want.stance = Stance.CROUCH if now < self.fidget_until else Stance.STAND
            return None

        if now < self.ready_at and not variety.hurt(ctx):   # FTB516: shot in spawn, go now
            want.note = 'orienting'
            return None
        return ctx.default_state()
