"""A small bench for the role tests: a few brains on one map, a bomb, two bases, a round clock.

Not the sim: nobody shoots, nothing dies unless the test says so. Bodies move the way the
runner moves them (a move under the stick dead zone is no move).
"""
import math
import random

from brain import objectives, role_table, switches
from brain.brain import BotBrain
from brain.catalog import Catalog
from brain.difficulty import Skill
from brain.interface import (STICK_DEADZONE, GameMode, MatchState, Objective, ObjectiveKind, PlayerView,
                             RoundPhase, SelfState, Slot, Snapshot, Stance, Team, Vec3, WeaponState)
from brain.personas import PERSONAS
from brain.worldmap import OpenField

DT = 0.05
RUN = 5.5
OTHER = {Team.SEAL: Team.MERC, Team.MERC: Team.SEAL}


class switched:
    """with switched(situational_roles=True): ... (the switch values are put back after)."""

    def __init__(self, **values):
        self.values = values

    def __enter__(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS if self.old is None else self.old, **self.values)
        role_table.reset()
        objectives._grab.clear()

    def __exit__(self, *exc):
        switches._values = self.old
        role_table.reset()
        objectives._grab.clear()


class Bot:
    def __init__(self, pid, team, pos, persona, weapon, seed, world):
        self.id, self.team, self.pos, self.yaw = pid, team, pos, 0.0
        self.alive, self.health, self.ammo = True, 1.0, (30, 90)
        self.weapon = weapon
        self.brain = BotBrain(PERSONAS[persona], Skill.from_level(0.5), world, random.Random(seed), Catalog.load())
        self.out = None
        self.lines = []

    @property
    def role(self):
        return self.brain.roles.role if self.brain.roles is not None else None

    @property
    def task(self):
        return getattr(self.brain.state, 'task', None) if self.brain.state.name == 'objective' else None


class Rig:
    def __init__(self, world=None, mode=GameMode.DEMOLITION, time_left=300.0):
        self.world = world or OpenField(200.0, 100.0)
        self.mode = mode
        self.time_left = time_left
        self.t = 0.0
        self.bots = []
        self.sites = {Team.SEAL: Vec3(10.0, 50.0, 0.0), Team.MERC: Vec3(190.0, 50.0, 0.0)}
        self.bomb = {'state': 'idle', 'pos': Vec3(100.0, 50.0, 0.0), 'carrier': None, 'base': None}
        self.reach = 1.5
        self.pickups = True

    def add(self, team, pos, persona='objective', weapon='M4A1', seed=None):
        b = Bot(len(self.bots) + 1, team, pos, persona, weapon, 100 + len(self.bots) if seed is None else seed,
                self.world)
        self.bots.append(b)
        return b

    def team(self, team, alive=True):
        return [b for b in self.bots if b.team == team and (b.alive or not alive)]

    def plant(self, base_team, pos=None):
        """The bomb is planted at base_team's base (its other side planted it)."""
        self.bomb.update(state='planted', pos=pos or self.sites[base_team], carrier=None, base=base_team)

    def objectives(self):
        b, out = self.bomb, []
        if b['state'] in ('idle', 'carried'):
            pos = b['pos']
            if b['carrier'] is not None:
                pos = next(x.pos for x in self.bots if x.id == b['carrier'])
            out.append(Objective('bomb', ObjectiveKind.PICKUP, pos, Team.NONE, b['state'], b['carrier'], self.reach))
            for team, site in self.sites.items():
                out.append(Objective('site_' + team.value, ObjectiveKind.DELIVER, site, team, 'idle', None, 1.0,
                                     for_team=OTHER[team]))
        elif b['state'] == 'planted':
            out.append(Objective('planted', ObjectiveKind.DISARM, b['pos'], b['base'], 'planted', None, 2.5,
                                 for_team=b['base']))
        if self.mode == GameMode.DEMOLITION:
            for team, site in self.sites.items():
                out.append(Objective('guard_' + team.value, ObjectiveKind.DEFEND, site, team, 'idle', None, 2.5,
                                     for_team=team))
        return out

    def snapshot(self, s, objs):
        gun = WeaponState(Slot.PRIMARY, s.weapon, s.ammo[0], s.ammo[1], 30)
        me = SelfState(s.id, s.team, s.alive, s.pos, Vec3(), s.yaw, 0.0, Stance.STAND, s.health, Slot.PRIMARY,
                       {Slot.PRIMARY: gun}, carrying='bomb' if self.bomb['carrier'] == s.id else None)
        others = [PlayerView(o.id, o.team, o.alive, o.pos, visible=False) for o in self.bots if o is not s]
        return Snapshot(self.t, me, others, MatchState(self.mode, RoundPhase.LIVE, self.time_left, False, objs))

    def step(self, seconds=DT, move=True):
        n = max(1, int(round(seconds / DT)))
        for _ in range(n):
            self.t += DT
            self.time_left = max(0.1, self.time_left - DT)
            objs = self.objectives() if self.mode == GameMode.DEMOLITION else []
            for s in self.bots:
                s.out = s.brain.tick(self.snapshot(s, objs))
                if s.brain.roles is not None:
                    s.lines.extend(s.brain.roles.lines())
                if not s.alive:
                    continue
                s.yaw = s.out.yaw
                mv = s.out.move
                k = math.hypot(mv.x, mv.y)
                if move and k > STICK_DEADZONE:
                    s.pos = Vec3(s.pos.x + mv.x / k * RUN * DT, s.pos.y + mv.y / k * RUN * DT, s.pos.z)
                b = self.bomb
                if self.pickups and b['state'] == 'idle' and s.pos.dist2d(b['pos']) <= self.reach:
                    b.update(state='carried', carrier=s.id)

    def kill(self, bot):
        bot.alive = False
        if self.bomb['carrier'] == bot.id:
            self.bomb.update(state='idle', carrier=None, pos=bot.pos)
