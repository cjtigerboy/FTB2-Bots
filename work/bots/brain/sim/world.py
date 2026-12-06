"""A small headless stand-in for the game, enough to exercise the brain.

Top-down world on a GridMap: bodies that move and turn as the Intent asks,
guns with spread, magazines and reloads, hit and damage rules, grenades and
launchers, respawns, and three kinds of match (kills only, Demolition-style
bomb play, Control-style points). It is not FTB2's rules, only a believable
sandbox with the same inputs and outputs the real game adapter will have.
"""
from dataclasses import dataclass, field
import math
import random
from typing import Dict, List, Optional

from ..catalog import Catalog
from ..interface import (Event, EventKind, GameMode, MatchState, Objective, ObjectiveKind, PlayerView,
                         RoundPhase, SelfState, Slot, Snapshot, Stance, Team, Vec3, WeaponState, wrap_angle,
                         EYE_HEIGHT)
from ..perception import is_enemy

SPEED = {Stance.STAND: 4.6, Stance.CROUCH: 2.3, Stance.PRONE: 0.9}
BODY_HEIGHT = {Stance.STAND: 1.8, Stance.CROUCH: 1.25, Stance.PRONE: 0.55}
SPREAD_BY_STANCE = {Stance.STAND: 1.0, Stance.CROUCH: 0.7, Stance.PRONE: 0.45}
BODY_RADIUS = 0.42
MAX_TURN = math.radians(540.0)     # the body will not turn faster than this, whatever is asked

# rpm, damage per hit, magazine, spare magazines, reload seconds, spread in degrees, pellets
GUNS = {
    'assault_rifle': (700, 22, 30, 4, 2.4, 1.6, 1),
    'rifle':         (240, 45, 8, 6, 2.2, 0.9, 1),
    'sniper':        (45, 95, 5, 5, 3.0, 0.2, 1),
    'machine_gun':   (600, 24, 100, 2, 5.0, 2.4, 1),
    'smg':           (850, 16, 30, 4, 2.0, 2.5, 1),
    'shotgun':       (80, 14, 7, 4, 3.0, 5.0, 8),
    'crossbow':      (60, 80, 5, 3, 2.5, 0.6, 1),
}
EQUIP_SLOTS = (Slot.EQUIP1, Slot.EQUIP2, Slot.EQUIP3)


@dataclass
class SimWeapon:
    slot: Slot
    item: str
    kind: str                      # gun | grenade | launcher | other
    cls: str = ''
    mag: int = 0
    reserve: int = 0
    mag_size: int = 0
    attachments: List[str] = field(default_factory=list)
    quiet: bool = False
    tube: bool = False


@dataclass
class SimPlayer:
    pid: int
    identity: object
    brain: object
    team: Team
    pos: Vec3 = Vec3()
    vel: Vec3 = Vec3()
    yaw: float = 0.0
    pitch: float = 0.0
    stance: Stance = Stance.STAND
    health: float = 1.0
    armor: bool = False
    alive: bool = False
    respawn_at: float = 0.0
    weapons: Dict[Slot, SimWeapon] = field(default_factory=dict)
    slot: Slot = Slot.PRIMARY
    reload_until: float = -1.0
    reloading: bool = False
    switch_until: float = -1.0
    next_shot: float = 0.0
    last_shot: float = -10.0
    trigger_down: bool = False
    bloom: float = 0.0
    tubes: int = 0
    next_tube: float = 0.0
    stance_lock: float = 0.0
    root_until: float = 0.0
    interacting: bool = False
    carrying: Optional[str] = None
    events: List[Event] = field(default_factory=list)
    intent: object = None
    # stats
    kills: int = 0
    deaths: int = 0
    shots: int = 0
    hits: int = 0
    distance: float = 0.0
    max_turn_rate: float = 0.0
    state_time: Dict[str, float] = field(default_factory=dict)
    objective_points: int = 0

    @property
    def name(self):
        return self.identity.name


class SimWorld:
    def __init__(self, grid, bots, mode=GameMode.SUPPRESSION, seed=1, catalog=None, tick=0.05,
                 respawn=True, respawn_delay=None, warmup=2.0):
        self.grid = grid
        self.mode = GameMode(mode)
        self.rng = random.Random(seed)
        self.catalog = catalog or Catalog.load()
        self.dt = tick
        self.respawn = respawn
        # Objective modes get a longer wait so a team that wins a fight has time to use it.
        objective_mode = self.mode in (GameMode.DEMOLITION, GameMode.CONTROL)
        self.respawn_delay = respawn_delay if respawn_delay is not None else (12.0 if objective_mode else 5.0)
        self.time = 0.0
        self.phase = RoundPhase.WARMUP
        self.phase_until = warmup
        self.scores: Dict[str, int] = {}
        self.feed: List[str] = []
        self.chat_log = []            # (time, name, text, team only)
        self.taunts = 0
        self.explosions = []          # (time, pos, owner pid, radius, damage)
        self.round_winner = None
        self.players: List[SimPlayer] = []
        for i, ident in enumerate(bots):
            p = SimPlayer(pid=i + 1, identity=ident, brain=ident.make_brain(grid, self.catalog), team=ident.team)
            self.players.append(p)
            self._spawn(p)
        self._setup_mode()

    # ------------------------------------------------------------------ setup
    def _build_weapons(self, p):
        cat, lo = self.catalog, p.identity.loadout
        p.weapons = {}
        p.armor = 'BODY_ARMOR' in lo.equipment
        p.medkits = 5 if 'MEDKIT' in [str(e).upper() for e in lo.equipment] else 0   # FTB401
        p.heal_until = None
        extra = 2 if 'double_ammo' in lo.equipment else 1

        def gun(slot, item, attachments):
            meta = cat.meta(item)
            cls = meta.get('cls', 'assault_rifle')
            rpm, dmg, mag, mags, reload_s, spread, pellets = GUNS.get(cls, GUNS['assault_rifle'])
            tags = [t for a in attachments for t in cat.meta(a).get('tags', ())] + list(meta.get('tags', ()))
            return SimWeapon(slot, item, 'gun', cls, mag, mag * mags * extra, mag,
                             [a for a in attachments if not a.startswith('EMPTY')],
                             quiet='quiet' in tags, tube='tube' in tags)

        p.weapons[Slot.PRIMARY] = gun(Slot.PRIMARY, lo.primary, lo.primary_attachments)
        if lo.secondary:
            p.weapons[Slot.SECONDARY] = gun(Slot.SECONDARY, lo.secondary, [lo.secondary_attachment])
        for slot, item in zip(EQUIP_SLOTS, lo.equipment):
            meta = cat.meta(item)
            cls = meta.get('cls')
            if cls == 'grenade':
                kind = 'grenade' if 'explosive' in meta.get('tags', ()) else 'other'
                p.weapons[slot] = SimWeapon(slot, item, kind, cls, 2, 0, 2)
            elif cls == 'launcher':
                p.weapons[slot] = SimWeapon(slot, item, 'launcher', cls, 1, 0, 1)
        p.tubes = 3 if p.weapons[Slot.PRIMARY].tube else 0

    def _spawn(self, p):
        pts = self.grid.spawn_points(p.team)
        if p.team == Team.NONE or not pts:
            spot = self.grid.random_point(self.rng)
        else:
            spot = self.grid.random_point(self.rng, near=self.rng.choice(pts), radius=3.0)
        p.pos, p.vel = spot, Vec3()
        p.yaw = self.rng.uniform(-math.pi, math.pi)
        p.pitch = 0.0
        p.stance = Stance.STAND
        p.health, p.alive = 1.0, True
        p.slot = Slot.PRIMARY
        p.reloading = False
        p.bloom = 0.0
        p.carrying = None
        self._build_weapons(p)
        p.events.append(Event(EventKind.SPAWNED, self.time, spot))

    def _setup_mode(self):
        g = self.grid
        self.bomb = None
        self.points = []
        if self.mode == GameMode.DEMOLITION:
            home = (g.marks.get('O') or [g.random_point(self.rng)])[0]
            self.sites = {Team.SEAL: (g.marks.get('A') or g.spawn_points(Team.SEAL))[0],
                          Team.MERC: (g.marks.get('B') or g.spawn_points(Team.MERC))[0]}
            self.bomb = {'home': home, 'pos': home, 'state': 'idle', 'carrier': None, 'site': None,
                         'explode_at': 0.0, 'reset_at': None, 'progress': {}}
        elif self.mode == GameMode.CONTROL:
            for ch in '123456789':
                for pos in g.marks.get(ch, []):
                    self.points.append({'id': 'point' + ch, 'pos': pos, 'owner': Team.NONE, 'progress': {}})
            self.next_point_score = 5.0

    # ------------------------------------------------------------------- step
    def run(self, seconds):
        steps = int(round(seconds / self.dt))
        for _ in range(steps):
            self.step()

    def step(self):
        self.time += self.dt
        now = self.time
        if self.phase != RoundPhase.LIVE and now >= self.phase_until:
            if self.phase == RoundPhase.OVER:
                for p in self.players:
                    self._spawn(p)
                self.phase, self.phase_until = RoundPhase.WARMUP, now + 2.0
            else:
                self.phase = RoundPhase.LIVE

        for p in self.players:
            if not p.alive and self.respawn and now >= p.respawn_at and self.phase != RoundPhase.OVER:
                self._spawn(p)

        objectives = self._objectives()
        intents = []
        for p in self.players:
            snap = self._snapshot(p, objectives)
            p.events = []
            intents.append(p.brain.tick(snap))
        for p, intent in zip(self.players, intents):
            p.intent = intent
            if intent.chat:
                self.chat_log.append((self.time, p.name, intent.chat, intent.chat_team))
                self.feed.append('        <%s>%s %s' % (p.name, ' (team)' if intent.chat_team else '', intent.chat))
            if intent.taunt:
                self.taunts += 1
            p.state_time[intent.state] = p.state_time.get(intent.state, 0.0) + self.dt
            if p.alive:
                self._apply(p, intent)

        due = [e for e in self.explosions if e[0] <= now]
        self.explosions = [e for e in self.explosions if e[0] > now]
        for e in due:
            self._explode(*e[1:])

        self._update_mode()
        if not self.respawn and self.phase == RoundPhase.LIVE:
            self._check_round_over()

    # --------------------------------------------------------------- snapshot
    def _snapshot(self, p, objectives) -> Snapshot:
        weapons = {s: WeaponState(s, w.item, w.mag, w.reserve, w.mag_size, list(w.attachments))
                   for s, w in p.weapons.items()}
        me = SelfState(p.pid, p.team, p.alive, p.pos, p.vel, p.yaw, p.pitch, p.stance,
                       max(0.0, p.health), p.slot, weapons, p.reloading, p.carrying)
        me.medkits = getattr(p, "medkits", 0)
        others = [PlayerView(o.pid, o.team, o.alive, o.pos, o.vel, o.yaw, o.stance,
                             self.time - o.last_shot < 0.25, o.name)
                  for o in self.players if o is not p]
        match = MatchState(self.mode, self.phase, 0.0, self.respawn, objectives, dict(self.scores),
                           self.round_winner if self.phase == RoundPhase.OVER else None)
        return Snapshot(self.time, me, others, match, p.events)

    def _objectives(self) -> List[Objective]:
        out = []
        if self.bomb is not None:
            b = self.bomb
            other = {Team.SEAL: Team.MERC, Team.MERC: Team.SEAL}
            if b['state'] in ('idle', 'carried'):
                pos = b['pos']
                if b['carrier'] is not None:
                    pos = self._player(b['carrier']).pos
                out.append(Objective('bomb', ObjectiveKind.PICKUP, pos, Team.NONE, b['state'], b['carrier'], 1.6))
                for team, site in self.sites.items():
                    out.append(Objective('site_' + team.value, ObjectiveKind.DELIVER, site, team, 'idle',
                                         None, 3.0, for_team=other[team]))
            elif b['state'] == 'planted':
                out.append(Objective('planted', ObjectiveKind.DISARM, b['pos'], b['site'], 'planted', None, 2.5,
                                     for_team=b['site']))
            for team, site in self.sites.items():
                out.append(Objective('guard_' + team.value, ObjectiveKind.DEFEND, site, team, 'idle', None, 4.0,
                                     for_team=team))
        for pt in self.points:
            out.append(Objective(pt['id'], ObjectiveKind.CONTROL_POINT, pt['pos'], pt['owner'], 'idle', None, 4.0))
        return out

    def _player(self, pid) -> SimPlayer:
        return self.players[pid - 1]

    # ------------------------------------------------------------------ apply
    def _apply(self, p, it):
        now, dt = self.time, self.dt

        # view
        d_yaw = wrap_angle(it.yaw - p.yaw)
        p.max_turn_rate = max(p.max_turn_rate, abs(d_yaw) / dt)
        limit = MAX_TURN * dt
        p.yaw = wrap_angle(p.yaw + max(-limit, min(limit, d_yaw)))
        p.pitch = max(-1.2, min(1.2, it.pitch))

        # stance
        if it.stance != p.stance and now >= p.stance_lock:
            prone = Stance.PRONE in (it.stance, p.stance)
            p.stance = it.stance
            p.stance_lock = now + (0.8 if prone else 0.3)
            if prone:
                p.root_until = now + 0.6

        # medkit (FTB401): a short use while the brain keeps asking, cancelled by a hit
        if getattr(it, "heal", False) and getattr(p, "medkits", 0) > 0 and p.health < 1.0:
            if p.heal_until is None:
                p.heal_until = now + 2.9
            elif now >= p.heal_until:
                p.health, p.heal_until = 1.0, None
                p.medkits -= 1
                p.heals = getattr(p, "heals", 0) + 1
        else:
            p.heal_until = None

        # weapon switching and reloading
        if it.switch_to is not None and it.switch_to in p.weapons and it.switch_to != p.slot:
            p.slot = it.switch_to
            p.switch_until = now + 0.6
            p.reloading = False
        w = p.weapons.get(p.slot)
        if p.reloading and now >= p.reload_until:
            take = min(w.mag_size - w.mag, w.reserve)
            w.mag += take
            w.reserve -= take
            p.reloading = False
        if it.reload and w is not None and w.kind == 'gun' and not p.reloading \
                and w.mag < w.mag_size and w.reserve > 0 and now >= p.switch_until:
            p.reloading = True
            p.reload_until = now + GUNS.get(w.cls, GUNS['assault_rifle'])[4]

        # movement
        mv = it.move
        n = math.hypot(mv.x, mv.y)
        if n > 1.0:
            mv = Vec3(mv.x / n, mv.y / n, 0.0)
        old = p.pos
        if now >= p.root_until and n > 0.01:
            speed = SPEED[p.stance]
            nx = Vec3(old.x + mv.x * speed * dt, old.y, 0.0)
            if self.grid.walkable(nx, 0.35):
                old_x = nx
            else:
                old_x = old
            ny = Vec3(old_x.x, old_x.y + mv.y * speed * dt, 0.0)
            p.pos = ny if self.grid.walkable(ny, 0.35) else old_x
            height = getattr(self.grid, 'height', None)
            if height is not None:                     # real maps have floors (navgrid)
                p.pos = Vec3(p.pos.x, p.pos.y, height(p.pos))
        p.vel = Vec3((p.pos.x - old.x) / dt, (p.pos.y - old.y) / dt, 0.0)
        p.distance += p.pos.dist2d(old)

        p.interacting = bool(it.interact)
        p.bloom = max(0.0, p.bloom - dt * 1.8)

        # trigger
        live = self.phase == RoundPhase.LIVE
        if live and it.alt_fire and w is not None and w.tube and p.slot == Slot.PRIMARY \
                and p.tubes > 0 and now >= p.next_tube and now >= p.switch_until:
            p.tubes -= 1
            p.next_tube = now + 2.5
            self._launch(p, radius=5.5, damage=1.3)
        if live and it.fire and w is not None and now >= p.switch_until and not p.reloading:
            if w.kind == 'gun':
                automatic = self.catalog.meta(w.item).get('automatic', True)
                if w.mag > 0 and now >= p.next_shot and (automatic or not p.trigger_down):
                    self._shoot(p, w, it.aim)
            elif not p.trigger_down and w.mag > 0:
                w.mag -= 1
                if w.kind == 'grenade':
                    reach = max(4.0, min(self.grid.ray(p.pos, p.yaw, 24.0) - 1.0, 22.0))
                    spot = Vec3(p.pos.x + math.cos(p.yaw) * reach, p.pos.y + math.sin(p.yaw) * reach, 0.0)
                    self.explosions.append((now + 2.5, spot, p.pid, 6.0, 1.1))
                elif w.kind == 'launcher':
                    self._launch(p, radius=7.0, damage=1.6)
        p.trigger_down = bool(it.fire)

    # ---------------------------------------------------------------- weapons
    def _hear(self, shooter, pos, reach):
        for o in self.players:
            if o is not shooter and o.alive and o.pos.dist(pos) <= reach:
                o.events.append(Event(EventKind.SHOT_HEARD, self.time, pos, shooter.pid))

    def _trace(self, p, yaw, pitch, max_dist=220.0, fat=0.0):
        """First enemy along a ray, or None. Returns (victim, distance, height_on_body, wall_distance)."""
        wall = self.grid.ray(p.pos, yaw, max_dist)
        dx, dy = math.cos(yaw), math.sin(yaw)
        eye_z = EYE_HEIGHT[p.stance]
        best = None
        for o in self.players:
            if o is p or not o.alive or not is_enemy(p.team, o.team, self.mode):
                continue
            rx, ry = o.pos.x - p.pos.x, o.pos.y - p.pos.y
            along = rx * dx + ry * dy
            if along <= 0.2 or along >= wall:
                continue
            if abs(rx * dy - ry * dx) > BODY_RADIUS + fat:
                continue
            z = eye_z + math.tan(pitch) * along
            if -0.1 - fat <= z <= BODY_HEIGHT[o.stance] + 0.1 + fat and (best is None or along < best[1]):
                best = (o, along, z)
        if best is None:
            return None, wall, 0.0, wall
        return best[0], best[1], best[2], wall

    def _shoot(self, p, w, scoped):
        now = self.time
        rpm, dmg, _mag, _mags, _reload, spread, pellets = GUNS.get(w.cls, GUNS['assault_rifle'])
        meta = self.catalog.meta(w.item)
        moving = min(1.0, p.vel.length2d() / SPEED[Stance.STAND])
        cone = math.radians(spread) * SPREAD_BY_STANCE[p.stance] * (1.0 + 0.7 * moving) * (1.0 + p.bloom)
        if w.cls == 'sniper' and not scoped:
            cone *= 8.0
        w.mag -= 1
        p.shots += 1
        p.next_shot = now + 60.0 / rpm
        p.last_shot = now
        p.bloom = min(2.0, p.bloom + (0.22 if pellets == 1 else 0.6))
        self._hear(p, p.pos, 18.0 if w.quiet else 90.0)
        landed = False
        for _ in range(pellets):
            yaw = p.yaw + self.rng.gauss(0.0, cone * 0.5)
            pitch = p.pitch + self.rng.gauss(0.0, cone * 0.5)
            victim, dist, z, _wall = self._trace(p, yaw, pitch)
            if victim is None:
                continue
            landed = True
            amount = dmg / 100.0
            far = meta.get('max_range', 60.0)
            if dist > far:
                amount *= max(0.4, 1.0 - 0.6 * (dist - far) / far)
            if z > BODY_HEIGHT[victim.stance] - 0.3:
                amount *= 2.0
            self._damage(victim, p, amount, w.item)
            told = getattr(p.brain, 'on_hit_landed', None)      # as the runner does after a Hit (FTB154)
            if told is not None:
                told(victim.pid, 0, dist, now)
        if landed:
            p.hits += 1

    def _launch(self, p, radius, damage):
        victim, dist, _z, wall = self._trace(p, p.yaw, 0.0, 120.0, fat=0.5)
        reach = dist if victim is not None else max(0.5, wall - 0.5)
        spot = Vec3(p.pos.x + math.cos(p.yaw) * reach, p.pos.y + math.sin(p.yaw) * reach, 0.0)
        self._hear(p, p.pos, 90.0)
        self._explode(spot, p.pid, radius, damage)

    def _explode(self, pos, owner_pid, radius, damage):
        owner = self._player(owner_pid)
        for o in self.players:
            if o.alive and o.pos.dist(pos) <= 100.0:
                o.events.append(Event(EventKind.SHOT_HEARD, self.time, pos, owner_pid))
        for o in list(self.players):
            if not o.alive:
                continue
            if o is not owner and not is_enemy(owner.team, o.team, self.mode):
                continue
            d = o.pos.dist2d(pos)
            if d < radius and self.grid.line_of_sight(pos + (0.0, 0.0, 1.0), o.pos + (0.0, 0.0, 1.0)):
                self._damage(o, owner, damage * (1.0 - d / radius), 'explosive')

    def _damage(self, victim, attacker, amount, weapon):
        if not victim.alive:
            return
        if victim.armor:
            amount *= 0.75
        victim.health -= amount
        victim.heal_until = None
        victim.events.append(Event(EventKind.DAMAGE_TAKEN, self.time, attacker.pos, attacker.pid))
        if victim.health > 0.0:
            return
        victim.alive = False
        victim.deaths += 1
        victim.respawn_at = self.time + self.respawn_delay
        victim.vel = Vec3()
        victim.events.append(Event(EventKind.KILLED, self.time, victim.pos, attacker.pid, weapon))
        if attacker is not victim:
            attacker.kills += 1
            attacker.events.append(Event(EventKind.KILL, self.time, victim.pos, victim.pid))
            if self.mode in (GameMode.SUPPRESSION, GameMode.FREE_FOR_ALL):
                key = attacker.name if self.mode == GameMode.FREE_FOR_ALL else attacker.team.value
                self.scores[key] = self.scores.get(key, 0) + 1
        for o in self.players:
            if o is not victim and o.alive and not is_enemy(victim.team, o.team, self.mode):
                o.events.append(Event(EventKind.TEAMMATE_DOWN, self.time, victim.pos, victim.pid))
        m, s = divmod(int(self.time), 60)
        self.feed.append('[%02d:%02d] %s  [%s]  %s' % (m, s, attacker.name, self.catalog.display(weapon)
                                                       if weapon != 'explosive' else 'explosive', victim.name))
        if self.bomb is not None and self.bomb['carrier'] == victim.pid:
            self.bomb.update(carrier=None, state='idle', pos=victim.pos)
            victim.carrying = None

    # ------------------------------------------------------------------ modes
    def _score(self, team, points, who=None):
        self.scores[team.value] = self.scores.get(team.value, 0) + points
        if who is not None:
            who.objective_points += points

    def _update_mode(self):
        now, dt = self.time, self.dt
        if self.phase != RoundPhase.LIVE:
            return
        b = self.bomb
        if b is not None:
            if b['reset_at'] is not None:
                if now >= b['reset_at']:
                    b.update(pos=b['home'], state='idle', carrier=None, site=None, reset_at=None, progress={})
                return
            if b['state'] == 'idle':
                for p in self.players:
                    if p.alive and p.team in self.sites and p.pos.dist2d(b['pos']) < 1.6:
                        b.update(state='carried', carrier=p.pid)
                        p.carrying = 'bomb'
                        self.feed.append('        %s picked up the bomb' % p.name)
                        break
            elif b['state'] == 'carried':
                p = self._player(b['carrier'])
                target = Team.MERC if p.team == Team.SEAL else Team.SEAL
                at_site = p.pos.dist2d(self.sites[target]) <= 3.0
                prog = b['progress']
                prog[p.pid] = prog.get(p.pid, 0.0) + dt if (at_site and p.interacting) else 0.0
                if prog[p.pid] >= 3.0:
                    b.update(state='planted', carrier=None, site=target, pos=p.pos, explode_at=now + 20.0,
                             progress={})
                    p.carrying = None
                    self._score(p.team, 2, p)
                    self.feed.append('        %s planted the bomb' % p.name)
            elif b['state'] == 'planted':
                prog = b['progress']
                for p in self.players:
                    if p.alive and p.team == b['site'] and p.interacting and p.pos.dist2d(b['pos']) <= 2.5:
                        prog[p.pid] = prog.get(p.pid, 0.0) + dt
                        if prog[p.pid] >= 4.0:
                            self._score(p.team, 5, p)
                            self.feed.append('        %s defused the bomb' % p.name)
                            b.update(state='done', reset_at=now + 3.0)
                            return
                    else:
                        prog[p.pid] = 0.0
                if now >= b['explode_at']:
                    attackers = Team.MERC if b['site'] == Team.SEAL else Team.SEAL
                    self._score(attackers, 8)
                    self.feed.append('        the %s base was destroyed' % b['site'].value)
                    b.update(state='done', reset_at=now + 3.0)
        if self.points:
            for pt in self.points:
                near = [p for p in self.players if p.alive and p.pos.dist2d(pt['pos']) <= 4.0]
                teams = {p.team for p in near}
                prog = pt['progress']
                if len(teams) == 1:
                    team = next(iter(teams))
                    if team != pt['owner'] and any(p.interacting for p in near):
                        prog[team] = prog.get(team, 0.0) + dt
                        if prog[team] >= 3.0:
                            pt['owner'] = team
                            pt['progress'] = {}
                            taker = next(p for p in near if p.interacting)
                            self._score(team, 4, taker)
                            self.feed.append('        %s secured %s' % (taker.name, pt['id']))
                    continue
                pt['progress'] = {}
            if now >= self.next_point_score:
                self.next_point_score = now + 5.0
                for pt in self.points:
                    if pt['owner'] != Team.NONE:
                        self._score(pt['owner'], 1)

    def _check_round_over(self):
        alive = [p for p in self.players if p.alive]
        if self.mode == GameMode.FREE_FOR_ALL:
            over = len(alive) <= 1
            winner = alive[0].name if alive else None
        else:
            teams = {p.team for p in alive}
            over = len(teams) <= 1
            winner = next(iter(teams)).value if teams else None
        if over:
            if winner:
                self.scores['rounds_' + winner] = self.scores.get('rounds_' + winner, 0) + 1
            self.round_winner = next(iter(teams)) if self.mode != GameMode.FREE_FOR_ALL and teams else None
            self.phase, self.phase_until = RoundPhase.OVER, self.time + 3.0

    # ---------------------------------------------------------------- reports
    def scoreboard(self) -> str:
        lines = ['%-17s %-5s %-10s %5s %3s %3s %5s %5s' % ('name', 'team', 'persona', 'skill', 'K', 'D', 'acc%', 'obj')]
        for p in sorted(self.players, key=lambda q: (-q.kills, q.deaths)):
            acc = 100.0 * p.hits / p.shots if p.shots else 0.0
            lines.append('%-17s %-5s %-10s %5.2f %3d %3d %5.1f %5d' % (
                p.name, p.team.value, p.identity.persona.key, p.identity.skill.level,
                p.kills, p.deaths, acc, p.objective_points))
        return '\n'.join(lines)

    def state_share(self) -> Dict[str, float]:
        total: Dict[str, float] = {}
        for p in self.players:
            for k, v in p.state_time.items():
                total[k] = total.get(k, 0.0) + v
        whole = sum(total.values()) or 1.0
        return {k: v / whole for k, v in sorted(total.items(), key=lambda kv: -kv[1])}
