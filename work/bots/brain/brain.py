"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

BotBrain: one bot's mind. Snapshot in, Intent out.

    brain = BotBrain(persona, skill, map_query, rng)
    intent = brain.tick(snapshot)        # call at a steady rate, 10-30 times a second

Each tick: update what the bot has noticed, let the current behaviour state
say what it wants, then turn that into smooth movement and view angles.
"""
import math
import random
from typing import Optional

from .aim import AimModel
from .chat import Chatter
from .interface import STICK_DEADZONE, EventKind, GameMode, Intent, RoundPhase, Slot, Team, Vec3, wrap_angle
from .navigation import PathFollower
from . import cover_kit, door_hold, fightfeel, footsteps, objectives, pace, quiet, rivals, sound_turn, spawn_rush, switches, tactics
from .perception import Perception, is_enemy
from .states.base import Desire
from .states.engage import EngageState
from .states.hold import HoldState
from .states.hunt import HuntState
from .states.investigate import InvestigateState
from .states.objective import ObjectiveState
from .states.respawn import RespawnState

_UNSET = object()


class BotBrain:
    def __init__(self, persona, skill, map_query, rng=None, catalog=None):
        self.persona = persona
        self.skill = skill
        self.map = map_query
        self.rng = rng or random.Random()
        self.catalog = catalog

        self.perception = Perception(skill, self.rng, map_query)
        self.nav = PathFollower(map_query, self.rng)
        self.aim = AimModel(skill, self.rng)
        self.states = {s.name: s for s in (RespawnState(), HuntState(), HoldState(), InvestigateState(),
                                           EngageState(), ObjectiveState())}
        self.state = self.states['respawn']
        self.chat = Chatter(persona, skill, random.Random(self.rng.getrandbits(32)))

        # per-tick view of the world (set in tick)
        self.snap = None
        self.me = None
        self.now = 0.0
        self.dt = 0.05

        # memory
        self.heat = []                  # places fights happened lately
        self.rng_life = self.rng.random()    # one roll per life, for "is this bot the type to..." choices
        self.rng_fight = self.rng.random()   # one roll per fight
        self.tubes_left = 0
        self.tube_ready_at = 0.0
        self.nades_left = 0
        self.freeze_until = -1.0
        self.move = Vec3()
        self.state_since = 0.0
        self._last_time = None
        self._entered = False
        self._plan = _UNSET
        self._enemy_home = None
        self._was_alive = False
        self._phase = None
        self.round_live_at = None    # when this bot saw the round go live (FTB499 reads it)
        self._taunt_at = None
        self.lives = 0
        from . import roles
        self.roles = roles.attach(self)      # situational roles; None while the switch is off

    # ------------------------------------------------------------------- tick
    def tick(self, snap) -> Intent:
        now = snap.time
        self.dt = 0.05 if self._last_time is None else max(0.0, min(0.25, now - self._last_time))
        self._last_time = now
        self.snap, self.me, self.now = snap, snap.me, now
        self._plan = _UNSET
        me = snap.me

        if not self._entered:
            self.state.enter(self)
            self._entered = True
            self.state_since = now

        from . import switches
        if switches.on("dead_forget"):             # FTB456: no enemy news while dead (brain/dead_forget.py)
            from . import dead_forget
            dead_forget.observe(self, snap)
        self._chat_events(snap)
        for ev in snap.events:
            if ev.kind == EventKind.DAMAGE_TAKEN:
                self.aim.hit(1.0)
            elif ev.kind == EventKind.TEAMMATE_DOWN and ev.pos is not None:
                self.remember_heat(ev.pos)
            elif ev.kind == EventKind.KILLED and ev.pos is not None:
                self.remember_heat(ev.pos)

        # A fresh body: after a death, or when the game puts everyone back at spawn for a new round.
        respawned = any(ev.kind == EventKind.SPAWNED for ev in snap.events)
        if not me.alive or not self._was_alive or respawned:
            if self.state.name != 'respawn' or respawned:
                self._switch('respawn')
        elif abs(wrap_angle(me.yaw - self.aim.yaw)) > math.radians(90.0):
            # The game turned the body without telling us (teleport, cutscene): take its view as the truth.
            self.aim.sync(me.yaw, me.pitch)
        self._was_alive = me.alive

        if me.alive:
            self.perception.update(snap)
        if self.roles is not None:
            self.roles.tick(self)
        quiet.observe(self)                   # where the team has been (brain/quiet.py, roam_quiet)
        tactics.observe(self)                 # FTB416-425 team tactics (brain/tactics.py)
        if switches.on('rivalries'):
            rivals.observe(self)              # FTB488: the player who keeps killing us (brain/rivals.py)
        if switches.on("door_hold"):          # FTB458: where enemies came through this match
            door_hold.observe(self)

        want = Desire()
        for _ in range(4):
            nxt = self.state.update(self, want)
            if not nxt or nxt == self.state.name:
                break
            self._switch(nxt)
            want = Desire()
        cover_kit.heal_wish(self, want)       # FTB401: hurt and quiet: medkit

        tactics.shape(self, want)
        out = self._to_intent(want)
        line = self.chat.poll(now, can_type=not me.alive or snap.match.phase != RoundPhase.LIVE)
        if line is not None:
            out.chat, out.chat_team = line
        if self._taunt_at is not None and now >= self._taunt_at:
            out.taunt = me.alive and snap.match.phase == RoundPhase.LIVE
            self._taunt_at = None
        return out

    def _chat_events(self, snap):
        """Feed the chat side: joining, round start and end, kills and deaths."""
        me, now, match = snap.me, snap.time, snap.match
        if self._phase is None:
            self.chat.on_join(now)
        if match.phase != self._phase:
            if match.phase == RoundPhase.LIVE and self._phase is not None:
                self.round_live_at = now
                self.chat.on_round_start(now)
            elif match.phase == RoundPhase.OVER:
                won = None if match.winner is None else match.winner == me.team
                self.chat.on_round_end(now, won)
            self._phase = match.phase
        for ev in snap.events:
            if ev.kind == EventKind.KILL:
                if self.chat.on_kill(now):
                    self._taunt_at = now + self.rng.uniform(0.4, 1.2)
            elif ev.kind == EventKind.KILLED:
                cls = 'explosive' if ev.info == 'explosive' else self.weapon_meta(ev.info).get('cls', '')
                killer = next((p for p in snap.players if p.player_id == ev.source_id), None)
                dist = me.pos.dist(killer.pos) if killer is not None else 0.0
                self.chat.on_death(now, cls, dist)

    def _switch(self, name):
        prev = self.state.name
        self.state.exit(self)
        self.state = self.states[name]
        self.state.enter(self)
        self.state_since = self.now
        if name == 'engage':
            self.rng_fight = self.rng.random()
        # People do not change their mind instantly, and sometimes they dither.
        if prev != 'respawn' and name != 'respawn' and self.rng.random() < self.skill.mistake_rate:
            self.freeze_until = self.now + self.skill.hesitation * self.rng.uniform(0.6, 2.0)

    # ----------------------------------------------------------------- output
    def _to_intent(self, want) -> Intent:
        me, now, dt = self.me, self.now, self.dt
        out = Intent(state=self.state.name, note=want.note, stance=want.stance)
        if not me.alive:
            self.move = Vec3()
            out.yaw, out.pitch, out.stance = self.aim.yaw, self.aim.pitch, me.stance
            return out

        if want.move_dir is not None:
            mv = want.move_dir
        elif want.move_to is not None:
            self.nav.set_goal(want.move_to, me.pos, now)
            mv = self.nav.steer(me.pos, now).scale(max(0.0, min(1.0, want.speed)))
        else:
            mv = Vec3()
        mv = self._spaced(mv, want)
        if now < self.freeze_until:
            mv = Vec3()
        blend = 1.0 - math.exp(-dt / 0.12) if dt > 0 else 1.0
        self.move = Vec3(self.move.x + (mv.x - self.move.x) * blend,
                         self.move.y + (mv.y - self.move.y) * blend, 0.0)
        n = self.move.length2d()
        out.move = self.move.scale(1.0 / n) if n > 1.0 else (self.move if n > 0.02 else Vec3())

        eye = me.eye()
        heard = sound_turn.look(self, want)          # FTB406: a glance toward a heard shot or footsteps
        if heard is not None:
            yaw, pitch = eye.yaw_to(heard), 0.0
        elif want.look_at is not None:
            yaw, pitch = eye.yaw_to(want.look_at), eye.pitch_to(want.look_at)
        elif want.look_yaw is not None:
            yaw, pitch = want.look_yaw, 0.0
        else:
            yaw, pitch = self.move_heading(), 0.0
        if not self.aim._synced:
            self.aim.sync(me.yaw, me.pitch)
        out.yaw, out.pitch = self.aim.update(dt, yaw, pitch, want.target_id, want.target_ang_speed,
                                             min(1.0, n))

        live = self.snap.match.phase == RoundPhase.LIVE
        out.fire = bool(want.fire and live)
        out.alt_fire = bool(want.alt_fire and live)
        out.aim = want.aim
        out.lock_target = want.target_id if want.lock else None
        out.reload = bool(want.reload and not me.reloading)
        out.switch_to = want.switch_to if want.switch_to != me.current_slot else None
        out.interact = want.interact
        out.heal = bool(want.heal and me.health < 1.0)
        if switches.on('footsteps'):
            footsteps.apply(self, want, out)     # FTB426: walk, do not run, near the enemy
        return out

    SPACE = 10.0         # metres kept from teammates when not fighting
    SPACE_FIGHT = 8.5    # in a fight people still spread, a little closer
    EASE_S = 1.0         # unfreeze: the one behind eases off at most this long...
    EASE_REST_S = 3.0    # ...then walks on at least this long before easing again

    def _spaced(self, mv, want):
        """Teammates keep their distance (Clayton's lobbies did not move as a pack): a push away
        from every teammate inside SPACE, stronger the closer he is; the one behind in the same
        direction eases off; someone standing on top of a teammate drifts apart slowly."""
        me, mode = self.me, self.snap.match.mode
        fighting = want.target_id is not None or want.fire
        radius = self.SPACE_FIGHT if fighting else self.SPACE
        sx = sy = 0.0
        behind = False
        speed = mv.length2d()
        for p in self.snap.players:
            if not p.alive or is_enemy(me.team, p.team, mode) or p.player_id == me.player_id:
                continue
            dx, dy = me.pos.x - p.pos.x, me.pos.y - p.pos.y
            d = math.hypot(dx, dy)
            if d >= radius or d < 1e-3:
                continue
            k = (radius - d) / radius
            sx += dx / d * k
            sy += dy / d * k
            if speed > 0.1 and p.player_id < me.player_id and d < 6.0:
                # he is ahead of me on the same heading: let him go first
                if (-dx * mv.x - dy * mv.y) / (d * speed) > 0.7:
                    behind = True
        if sx == 0.0 and sy == 0.0:
            return mv
        from . import switches
        unfreeze = switches.on("unfreeze")
        if behind and unfreeze:
            # easing off lasts EASE_S, then EASE_REST_S of walking on (run 1: bots behind a
            # standing teammate eased off for good)
            t, t0 = self.now, getattr(self, "_ease_t", None)
            if t0 is None or t < t0 or t - t0 > self.EASE_S + self.EASE_REST_S:
                self._ease_t = t0 = t
            if t - t0 > self.EASE_S:
                behind = False
        if speed > 0.1:
            nx, ny = mv.x / speed + sx * 2.0, mv.y / speed + sy * 2.0
            n = math.hypot(nx, ny) or 1.0
            s = speed * (0.3 if behind else 1.0)
            if behind and unfreeze:
                s = max(s, min(speed, STICK_DEADZONE + 0.15))     # slower, never a stop on the wire
            return Vec3(nx / n * s, ny / n * s, 0.0)
        if math.hypot(sx, sy) > 0.35 and not fighting:
            n = math.hypot(sx, sy)
            return Vec3(sx / n * 0.5, sy / n * 0.5, 0.0)
        return mv

    def lane(self):
        """-1, 0 or 1: which side of the straight line this bot takes this life (teammates differ
        by their ids, the same bot changes lane from life to life)."""
        return (self.me.player_id + self.lives) % 3 - 1

    def on_hit_landed(self, target_id, part, dist_m, now):
        """Called by the runner after each Hit it claims (gunfight feel, FTB125)."""
        fightfeel.hit_landed(self, target_id, part, dist_m, now)

    # --------------------------------------------- services the states rely on
    def on_spawn(self):
        self.lives += 1
        me = self.me
        self.perception.reset()
        from . import switches
        if switches.on("dead_forget"):             # FTB456: back with only its own old leads
            from . import dead_forget
            dead_forget.restore(self)
        self.nav.clear()
        self.aim.sync(me.yaw, me.pitch)
        self.move = Vec3()
        self.rng_life = self.rng.random()
        self.freeze_until = -1.0
        self._enemy_home = None
        self.tubes_left = 3 if any(self.has_tube(w) for w in me.weapons.values()) else 0
        self.tube_ready_at = self.now + self.rng.uniform(1.0, 4.0)
        self.nades_left = sum(max(1, w.ammo_in_mag) for s, w in me.weapons.items()
                              if s not in (Slot.PRIMARY, Slot.SECONDARY) and self._is_grenade(w.item))
        from . import lanes
        lanes.claim_for(self)          # this life's route across the map (brain/lanes.py)
        if switches.on('pace_mood'):
            pace.roll(self)            # FTB428: this round's pace (rush, normal, slow)
        if switches.on('spawn_rush'):
            spawn_rush.roll(self)      # FTB437: sprint to an early spot this round?

    def late_round(self):
        """The last two minutes of a timed round: everyone pushes."""
        tl = getattr(self.snap.match, 'time_left', 0.0) if self.snap is not None else 0.0
        return 0.0 < tl < 120.0

    def default_state(self):
        return 'objective' if self.wants_objective() and self.has_objective_task() else 'hunt'

    def forget_destination(self, unreachable=False):
        """The body is stuck on the way (runner watchdog): drop the current travel goal so the
        state picks another one next tick; unreachable=True also keeps it out of the next picks."""
        st = self.state
        if unreachable and getattr(st, 'dest', None) is not None and hasattr(st, 'bad'):
            st.bad.append((st.dest, self.snap.time + 30.0 if self.snap is not None else 30.0))
        for attr in ('dest', 'guard_spot', 'reposition'):
            if st is not None and getattr(st, attr, None) is not None:
                setattr(st, attr, None)
        if hasattr(self, 'nav') and hasattr(self.nav, 'clear'):
            self.nav.clear()
        if unreachable and self.roles is not None:
            self.roles.note('watchdog_3')

    def move_on(self):
        """FTB289 idle_watch: the body stood still with no purpose (runner/idle_watch.py): drop
        the goal and start the state this bot would pick now (the same one entered afresh picks a
        new goal), with no dither pause on top."""
        self.forget_destination()
        name = self.default_state()
        if name not in self.states:
            return
        self._switch(name)
        self.freeze_until = self.now

    def plan_objective(self, sticky=None):
        if self._plan is _UNSET or sticky is not None:
            if self.roles is not None and self.roles.plans(self):
                self._plan = self.roles.plan(self, sticky)
                return self._plan
            self._plan = objectives.plan(self.snap, self.persona, self.rng, sticky)
        return self._plan

    def has_objective_task(self):
        return self.plan_objective() is not None

    def objective_urgent(self):
        task = self.plan_objective()
        return task is not None and (task.urgent or objectives.appointed(task, self.me.team))

    def wants_objective(self):
        if not self.snap.match.objectives:
            return False
        if self.roles is not None and self.roles.plans(self):
            return self.plan_objective() is not None
        if self.me.carrying:
            return True
        focus = self.persona.objective_focus
        # FTB210: the team's grab table learns who plays the objective this life, before the plan
        objectives.set_keen(self.me.team, self.me.player_id, self.rng_life < focus)
        task = self.plan_objective()
        if objectives.appointed(task, self.me.team):
            return True                              # the team's grabber goes for the bomb
        if task is not None and task.note == 'revive':
            return True                              # FTB201: a mate is down beside us
        if self.objective_urgent():
            focus = min(1.0, focus + 0.35)
        return self.rng_life < focus

    def enemy_spawn_guess(self) -> Optional[Vec3]:
        if self._enemy_home is None:
            me = self.me
            if self.snap.match.mode == GameMode.FREE_FOR_ALL or me.team == Team.NONE:
                return None
            other = Team.MERC if me.team == Team.SEAL else Team.SEAL
            pts = self.map.spawn_points(other)
            if not pts:
                return None
            self._enemy_home = self.rng.choice(pts)
        return self._enemy_home

    def mates_alive(self):
        """Teammates still alive (not counting this bot)."""
        me, mode = self.me, self.snap.match.mode
        return sum(1 for p in self.snap.players if p.alive and p.player_id != me.player_id
                   and not is_enemy(me.team, p.team, mode))

    def last_alive(self):
        """The last bot alive on its team: it does not hold or camp (Clayton's Goon-96, 13:14)."""
        from . import switches
        return switches.on('last_alive') and self.snap is not None and self.snap.match.mode != GameMode.FREE_FOR_ALL \
            and self.mates_alive() == 0

    def nearest_teammate(self):
        me, mode = self.me, self.snap.match.mode
        mates = [p for p in self.snap.players if p.alive and not is_enemy(me.team, p.team, mode)]
        return min(mates, key=lambda p: me.pos.dist2d(p.pos)) if mates else None

    def teammates_near(self, pos, radius):
        """Alive teammates within radius (m, on the ground) of pos."""
        me, mode = self.me, self.snap.match.mode
        return sum(1 for p in self.snap.players if p.alive and not is_enemy(me.team, p.team, mode)
                   and p.pos.dist2d(pos) < radius)

    def move_heading(self):
        if self.move.length2d() > 0.15:
            return math.atan2(self.move.y, self.move.x)
        return self.aim.yaw

    def remember_heat(self, pos):
        self.heat.append(pos)
        if len(self.heat) > 5:
            del self.heat[0]

    def weapon_meta(self, item) -> dict:
        return self.catalog.meta(item) if self.catalog is not None else {}

    def has_tube(self, weapon_state) -> bool:
        if self.catalog is None:
            return False
        return any('tube' in self.catalog.meta(a).get('tags', ()) for a in weapon_state.attachments)

    def _is_grenade(self, item) -> bool:
        if self.catalog is None:
            return False
        m = self.catalog.meta(item)
        return m.get('cls') == 'grenade' and 'explosive' in m.get('tags', ())

    def grenade_slot(self) -> Optional[Slot]:
        for slot, w in self.me.weapons.items():
            if slot not in (Slot.PRIMARY, Slot.SECONDARY) and w.ammo_in_mag > 0 and self._is_grenade(w.item):
                return slot
        return None
