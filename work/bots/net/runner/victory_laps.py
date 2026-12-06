"""FTB491: victory laps after a round win (switch victory_laps).

In a 2013 lobby the side that won a round did not stand still in the few seconds before the next
round loaded: a couple of them ran around a bit, crouched up and down on the spot (tea-bagging)
and pressed a taunt. Here, when the round ends (GameState phase 4) with this bot's side the
winner, a few of the winning side's live bots (1-3 a round in a room) do the same.

What the game allows, checked first:
* movement after the round-over announcement: yes. Phase 4 lasts until the host's reset, 5.1-5.9 s
  on the rig (FTB267), and players (and FTB254's dancing bots) walk and change stance in it. At
  match over (phase 6) the score screen comes up, so there are no laps then (the match-win taunt
  of FTB241 is as before).
* jump: the FTB2 wire has no jump (no field or action for one), so there is none here.

A lap is movement, stance and a taunt only: no fire, no aim, no lock-on. The run goes to a nav
cell picked 4-9 m away (walkable after mesh_paths took the mesh-blocked cells out, away from walls,
same connected area, not in water) through the bot's own Steer (the normal movement request), and
it all ends standing by BREAK_S after the round end. The taunt goes through the voice box's
taunt_moments (its per-bot gap, the room's 2 s gap and 4 a minute stay as they are).

A win this bot can be sure of: every enemy soldier it knows of is down, or the bomb blew up at the
enemy base, or it was defused at ours. Anything else (time out, a loss, unsure): no laps.
Its random numbers come from a generator of its own (label laps).
"""
import math
import random

LAP_CHANCE = 0.45            # of the bots that could lap (alive, on the winning side)
LAPS_A_ROUND = (1, 3)        # lapping bots a round in a room (bots of one process)
ROUND_WINDOW_S = 3.0         # round ends within this of the first one are the same round
START_DELAY = (0.3, 0.9)     # s after the round end (the win announcement first)
BREAK_S = 4.8                # s from the round end everything is over by (FTB267: reset at 5.1-5.9 s)
RUN_S = (1.0, 1.8)           # one run
RUN_DIST = (40.0, 90.0)      # game units from the bot to the run's end (4-9 m)
RUN_REACH = 8.0              # within this of the end the run is over
MIN_CLEAR = 2                # nav cells (metres) the run's end keeps from walls
MAX_RISE = 15.0              # the run's end on about the bot's own floor
TRIES = 24
SPAM_TOGGLE = (0.22, 0.3)    # s between two stance changes in the crouch spam
SPAM_LEAST = 4               # fewer stance changes than this do not read as tea-bagging
SPAM_FIRST = 0.35            # chance the lap starts with a crouch spam before the run
TAUNT_CHANCE = 0.9           # x taunt_moments' persona factor; the bot must be a taunter at all
TAUNT_DELAY = (0.8, 3.2)     # s after the round end: inside the round break

_room = {}                   # host -> [time of the first lap pick of the round, picks, cap]


def _on(name):
    try:
        from brain import switches
        return switches.on(name)
    except Exception:
        return False


def _note(bot, text):
    try:
        bot.link.note(text)
    except Exception:
        pass


def _hdist(a, b):
    return math.hypot(a[0] - b[0], a[2] - b[2])


def won(bot):
    """True only when this bot's side surely won the round that just ended."""
    own = getattr(bot, "team_mask", 0) & 0xFFFFFFFF
    enemies = [r for r in getattr(bot, "remotes", {}).values()
               if r.seen and r.team_mask and (r.team_mask & 0xFFFFFFFF) != own]
    if enemies and not any(r.life == 1 for r in enemies):
        return True                            # every enemy this bot knows of is down
    demo = getattr(bot, "demo", None)
    if demo is None or getattr(demo, "pos", None) is None:
        return False
    try:
        from runner import objectives as OBJ
        side, sites = demo.side, demo.sites
        ours = _hdist(demo.pos, sites.centre(side))
        theirs = _hdist(demo.pos, sites.centre(1 - side))
    except Exception:
        return False
    if demo.state == OBJ.EXPLODED:
        return theirs < ours                   # our charge took their base
    if demo.state == OBJ.DEFUSED:
        return ours < theirs                   # their charge, defused at our base
    return False


class VictoryLaps:
    def __init__(self, name):
        self.rng = random.Random("%s:laps" % name)
        self.reset()

    def reset(self):
        self.segs = []                         # [kind, until] still to play: "run" / "spam"
        self.dest = None
        self.start_t = self.next_t = 0.0
        self.crouch = False

    def active(self):
        return bool(self.segs)

    def round_end(self, bot, now, host=None):
        """The round is over: maybe pick this bot for a victory lap."""
        self.reset()
        if not _on("victory_laps") or not getattr(bot, "alive", False) or getattr(bot, "pos", None) is None:
            return False
        dance = getattr(bot, "dance", None)
        if dance is not None and dance.active():
            return False                       # FTB254's dance has this bot
        if not won(bot):
            return False
        room = _room.get(host)
        if room is None or now - room[0] > ROUND_WINDOW_S:
            room = _room[host] = [now, 0, self.rng.randint(*LAPS_A_ROUND)]
        if room[1] >= room[2] or self.rng.random() >= LAP_CHANCE:
            return False
        room[1] += 1
        self.plan(bot, now)
        self.taunt(bot, now)
        _note(bot, "laps: picked, %s" % " ".join("%s %.1f s" % (k, u - now) for k, u in self.segs))
        return True

    def plan(self, bot, now):
        r = self.rng
        self.start_t = t = now + r.uniform(*START_DELAY)
        ends = now + BREAK_S
        least = SPAM_LEAST * SPAM_TOGGLE[1] + 0.05
        self.dest = self.pick_dest(bot)
        segs = []
        if self.dest is not None:
            if r.random() < SPAM_FIRST and ends - t > 2 * least + RUN_S[0]:
                t += least + r.uniform(0.0, 0.5)
                segs.append(["spam", t])
            t = min(t + r.uniform(*RUN_S), ends - least)
            segs.append(["run", t])
        segs.append(["spam", ends])            # always ends with the crouch spam, then standing
        self.segs = segs

    def pick_dest(self, bot):
        """A walkable, unblocked nav cell 4-9 m away the bot can reach, or None."""
        nav = getattr(bot, "nav", None)
        if nav is None:
            return None
        x, y, z = bot.pos
        mesh = getattr(getattr(bot, "world", None), "mesh", None)
        try:
            home = nav.node_at(x, y, z)
            comp = nav.component(home) if home is not None else None
        except Exception:
            home = comp = None
        for _ in range(TRIES):
            a = self.rng.uniform(0.0, 2.0 * math.pi)
            d = self.rng.uniform(*RUN_DIST)
            try:
                n = nav.node_at(x + d * math.cos(a), y, z + d * math.sin(a))
                if n is None:
                    continue                   # no walkable cell there (or the mesh fills it)
                p = nav.pos(n)
                if abs(p[1] - y) > MAX_RISE or nav.clearance(n) < MIN_CLEAR:
                    continue
                if comp is not None and nav.component(n) != comp:
                    continue
                if mesh is not None and hasattr(mesh, "in_water") and mesh.in_water(p[0], p[1], p[2]):
                    continue
            except Exception:
                continue
            return tuple(p)
        return None

    def taunt(self, bot, now):
        """One of the game's taunt lines inside the break, through taunt_moments."""
        if not _on("taunt_moments"):
            return
        v = getattr(bot, "voice", None)
        if v is None or not hasattr(v, "_taunt"):
            return
        try:
            from runner.voice import TAUNTS
            p = v.pending
            when = now + self.rng.uniform(*TAUNT_DELAY)
            if p is not None and p[1] in TAUNTS:
                if p[0] > when:
                    v.pending = (when,) + tuple(p[1:])   # the win taunt, before the next round cuts it
            else:
                v._taunt(now, TAUNT_CHANCE, (when - now, when - now), priority=3)
        except Exception:
            pass

    def step(self, bot, now):
        """None while there is no lap; else ("move", (dx, dz)) on a run or ("dance", stance, yaw)
        on the spot, the shapes of runner.dance."""
        if not self.segs or now < self.start_t:
            return None
        if not getattr(bot, "alive", False) or not _on("victory_laps"):
            self.reset()
            return None
        yaw = getattr(bot, "target_yaw", 0.0) or 0.0
        while self.segs:
            kind, until = self.segs[0]
            if kind == "run":
                v = None
                if now < until and self.dest is not None:
                    v = bot.steer.direction(bot.pos, self.dest, now, radius=RUN_REACH)
                if v is None:
                    self.segs.pop(0)           # there, or out of time: on to the spam
                    self.next_t = now
                    continue
                self.crouch = False
                return ("move", v)
            # crouch spam: down and up, SPAM_TOGGLE apart; standing when it is over
            if now >= until or (not self.crouch and now + 2 * SPAM_TOGGLE[0] > until):
                if self.crouch:
                    self.crouch = False
                    return ("dance", "stand", yaw)
                self.segs.pop(0)
                continue
            if now >= self.next_t:
                self.crouch = not self.crouch
                self.next_t = now + self.rng.uniform(*SPAM_TOGGLE)
            return ("dance", "crouch" if self.crouch else "stand", yaw)
        _note(bot, "laps: done")
        self.reset()
        return None
