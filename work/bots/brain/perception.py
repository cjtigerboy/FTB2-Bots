"""What the bot has actually noticed, as opposed to what its client knows.

The snapshot lists every player. A person only reacts to the ones in front of
them, in view, after a beat. This module keeps a record per enemy: when they
came into view, when the bot "sees" them (reaction delay), and where they were
last seen. It also turns gunfire and getting shot into places worth checking.
"""
from dataclasses import dataclass
import math
from typing import Dict, List, Optional

from . import dark_sight, switches
from .interface import EventKind, GameMode, Stance, Team, Vec3, wrap_angle
from . import grass_hide as GRASS


@dataclass
class Contact:
    player_id: int
    first_seen: float
    notice_at: float
    last_seen: float
    pos: Vec3
    vel: Vec3
    stance: Stance
    visible: bool = True
    noticed: bool = False
    lost_at: float = -1.0

    def predicted(self, now, cap=1.0):
        """Best guess of where they are now: last seen position run forward a little."""
        t = max(0.0, min(cap, now - self.last_seen))
        return Vec3(self.pos.x + self.vel.x * t, self.pos.y + self.vel.y * t, self.pos.z)


@dataclass
class Suspect:
    """A place something happened: a shot heard, a teammate dropped, where a shot came from."""
    pos: Vec3
    time: float
    weight: float


def is_enemy(my_team, other_team, mode):
    if mode == GameMode.FREE_FOR_ALL or my_team == Team.NONE or other_team == Team.NONE:
        return True
    return my_team != other_team


class Perception:
    def __init__(self, skill, rng, map_query):
        self.skill = skill
        self.rng = rng
        self.map = map_query
        self.contacts: Dict[int, Contact] = {}
        self.suspects: List[Suspect] = []
        self.alert_until = -1.0
        self.last_hit_time = -100.0
        self.last_hit_from: Optional[Vec3] = None

    def reset(self):
        self.contacts.clear()
        self.suspects.clear()
        self.alert_until = -1.0

    # ------------------------------------------------------------------ update
    def update(self, snap):
        me, now, sk = snap.me, snap.time, self.skill
        mode = snap.match.mode
        alert = now < self.alert_until
        eye = me.eye()
        half_fov = math.radians(sk.fov_deg) / 2.0
        teams = {p.player_id: p.team for p in snap.players}

        for p in snap.players:
            if not is_enemy(me.team, p.team, mode):
                continue
            c = self.contacts.get(p.player_id)
            if not p.alive:
                self.contacts.pop(p.player_id, None)
                continue
            seen, edge = self._can_see(me, eye, p, half_fov, c is not None and c.noticed)
            if seen:
                if c is None:
                    c = Contact(p.player_id, now, now + sk.sample_reaction(self.rng, alert, edge),
                                now, p.pos, p.vel, p.stance)
                    if switches.on("dark_sight"):      # FTB433: night and snow (brain/dark_sight.py)
                        c.notice_at += dark_sight.extra_notice(self, me.pos.dist(p.pos), p)
                    self.contacts[p.player_id] = c
                elif not c.visible and not c.noticed:
                    # came back into view before ever being noticed: start the clock again, a bit sooner
                    c.first_seen = now
                    c.notice_at = now + sk.sample_reaction(self.rng, True, edge) * 0.8
                c.visible = True
                c.last_seen = now
                c.pos, c.vel, c.stance = p.pos, p.vel, p.stance
                if not c.noticed and now >= c.notice_at:
                    c.noticed = True
                    self.alert_until = now + 8.0
            elif c is not None:
                if c.visible:
                    c.visible = False
                    c.lost_at = now
                if not c.noticed and now - c.last_seen > 0.4:
                    # A glimpse that never registered. Sharper players still clock "something moved there".
                    if self.rng.random() < sk.level * 0.6:
                        self._add_suspect(c.pos, now, 0.5)
                    del self.contacts[p.player_id]
                elif c.noticed and now - c.last_seen > sk.memory_time:
                    del self.contacts[p.player_id]

        for ev in snap.events:
            if ev.kind == EventKind.SHOT_HEARD and ev.pos is not None:
                if ev.source_id is not None and not is_enemy(me.team, teams.get(ev.source_id, Team.NONE), mode) \
                        and ev.source_id in teams:
                    continue
                d = me.pos.dist(ev.pos)
                if d <= sk.hearing_radius:
                    blur = 1.5 + d * (0.22 - 0.14 * sk.level)
                    self._add_suspect(self._blur(ev.pos, blur), now, 1.0 - 0.5 * d / sk.hearing_radius)
                    self.alert_until = max(self.alert_until, now + 5.0)
            elif ev.kind == EventKind.DAMAGE_TAKEN:
                self.last_hit_time = now
                self.alert_until = now + 8.0
                src = ev.pos
                if src is not None:
                    self.last_hit_from = src
                    c = self.contacts.get(ev.source_id) if ev.source_id is not None else None
                    if c is None or not c.noticed:
                        # The hit marker tells you roughly which way, not exactly where.
                        self._add_suspect(self._blur(src, 2.0 + me.pos.dist(src) * 0.12), now, 2.0)
            elif ev.kind == EventKind.TEAMMATE_DOWN and ev.pos is not None:
                if me.pos.dist(ev.pos) < sk.hearing_radius * 1.2:
                    self._add_suspect(self._blur(ev.pos, 3.0), now, 0.7)

        keep = sk.memory_time * 1.5
        self.suspects = [s for s in self.suspects if now - s.time < keep]

    def _can_see(self, me, eye, p, half_fov, tracking):
        d = me.pos.dist(p.pos)
        reach = self.skill.view_distance
        if p.stance == Stance.PRONE and not p.firing and not tracking:
            reach *= 0.55
            if GRASS.hidden(self.map, p):                       # FTB506: prone in tall grass
                reach = min(reach, GRASS.NEAR_M)
        elif p.stance == Stance.CROUCH and not tracking:
            reach *= 0.85
        if switches.on("dark_sight"):
            reach *= dark_sight.reach_scale(self.map, d, p, tracking)    # FTB433 (brain/dark_sight.py)
        if d > reach:
            return False, 1.0
        off = abs(wrap_angle(me.pos.yaw_to(p.pos) - me.yaw))
        if off > half_fov and d > 3.5:
            return False, 1.0
        clear = p.visible if p.visible is not None else self.map.line_of_sight(eye, p.eye())
        return bool(clear), min(1.0, off / half_fov)

    def _blur(self, pos, sigma):
        return Vec3(pos.x + self.rng.gauss(0.0, sigma), pos.y + self.rng.gauss(0.0, sigma), pos.z)

    def _add_suspect(self, pos, now, weight):
        for s in self.suspects:
            if s.pos.dist2d(pos) < 6.0:
                s.pos, s.time, s.weight = pos, now, max(s.weight, weight)
                return
        self.suspects.append(Suspect(pos, now, weight))
        if len(self.suspects) > 8:
            self.suspects.sort(key=lambda s: s.time)
            del self.suspects[0]

    # ----------------------------------------------------------------- queries
    def visible_enemies(self) -> List[Contact]:
        return [c for c in self.contacts.values() if c.noticed and c.visible]

    def pick_target(self, me, current_id=None) -> Optional[Contact]:
        """Closest noticed, visible enemy, with a strong pull to stay on the current one."""
        best, best_score = None, 1e9
        for c in self.visible_enemies():
            score = me.pos.dist(c.pos)
            if c.player_id == current_id:
                score *= 0.6
            off = abs(wrap_angle(me.pos.yaw_to(c.pos) - me.yaw))
            score *= 1.0 + 0.3 * off
            if score < best_score:
                best, best_score = c, score
        return best

    def last_lost(self, now, within=None) -> Optional[Contact]:
        """Most recently lost enemy the bot had noticed."""
        best = None
        for c in self.contacts.values():
            if c.noticed and not c.visible:
                if within is not None and now - c.last_seen > within:
                    continue
                if best is None or c.last_seen > best.last_seen:
                    best = c
        return best

    def best_suspect(self, me, now) -> Optional[Suspect]:
        best, best_score = None, 0.0
        for s in self.suspects:
            age = now - s.time
            score = s.weight / (1.0 + age * 0.35) / (1.0 + me.pos.dist(s.pos) / 40.0)
            if score > best_score:
                best, best_score = s, score
        return best

    def drop_suspects_near(self, pos, radius=7.0):
        self.suspects = [s for s in self.suspects if s.pos.dist2d(pos) > radius]

    def under_fire(self, now, window=1.5):
        return now - self.last_hit_time < window
