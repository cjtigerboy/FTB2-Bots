"""FTB435 voice_calls: the game's preset radio lines at the moments players used them.

The VoiceBox (runner/voice.py) already calls lines on hits, kills and now and then with mates
near. This adds the moments a 2013 lobby actually keyed the radio, all lines from voice.SENDABLE,
all through the box's own per-bot limiter (gap, per minute, per round, same line) and the side's
shared TeamVoice, so a silent persona still never says a word:

* FIRE AT WILL: the first contact of a round on this side (one bot of the side, once a round).
* COVER ME: a reload started in a fight (contact now or in the last few seconds) with a mate near.
* I'VE GOT POINT: a push leg started at the front of the mates near it (nobody nearer the goal).
* CLEAR THE AREA: a fight just won (our kill, contact gone a few seconds) near a bomb site.
* DEFUSE BOMB: the bomb planted at our own base, a defender within reach of the site.

The game has no "enemy spotted" radio line in the PRX table this repo documents
(work/sp/data/voice-lines.json: 3, 6, 23, 49, 50, 54, 56-59, 70-72, 82), so none is sent.

The dice come from a generator of its own (voice._own_rng), so the box's stream is unchanged.
One hook: VoiceCalls.tick(bot, now) beside voice.teammates() in bot_runner.walk.
"""
from collections import namedtuple

from runner import voice as V

FIRST_CONTACT = 0.55        # chances x the persona's team calls x its talk
RELOAD_COVER = 0.30
POINT = 0.22
CLEAR = 0.35
DEFUSE = 0.60
FIGHT_RECENT_S = 4.0        # a reload this soon after contact counts as in the fight
CLEAR_AFTER_S = (3.0, 10.0) # contact gone at least this long, our kill no older than the second
SITE_M = 30.0               # "near the site" for CLEAR THE AREA
DEFUSE_M = 70.0             # a defender this close to his own site calls for the defuse
MATE_M = 15.0

Side = namedtuple('Side', 'round_t contact_t')
_sides = {}                 # side -> Side: the round start a side's first contact was taken in


def _on():
    try:
        from brain import switches
        return switches.on("voice_calls")
    except Exception:                                # pragma: no cover
        return False


def calls_for(bot):
    """The bot's VoiceCalls, made on first use (on its VoiceBox)."""
    vc = getattr(bot, "voice_calls", None)
    if vc is None or vc.box is not bot.voice:
        vc = bot.voice_calls = VoiceCalls(bot.voice)
    return vc


class VoiceCalls:
    def __init__(self, box):
        self.box = box
        self.rng = V._own_rng(box.rng, 'voice_calls')
        self.round_t = None
        self.contact = False
        self.contact_end = None
        self.reloading = False
        self.leg = None
        self.bomb_called = False
        self.clear_done = False

    # ---------------------------------------------------------------- queue
    def _queue(self, now, line, chance, priority=1):
        """VoiceBox._want with this feature's own dice: silent bots, a queued line, the bot's
        limits and the side's limits all say no the same way."""
        b = self.box
        audience = b._mine()
        if b.silent or audience is None or line not in V.SENDABLE:
            return False
        if b.pending is not None and b.pending[3] >= priority:
            return False
        if self.rng.random() >= min(1.0, chance * b.calls * b.talk):
            return False
        play = now + self.rng.uniform(*V.VOICE_DELAY)
        if not b._allows(play, line):
            return False
        if b.team_voice is not None and not b.team_voice.allows(play, line):
            return False
        b.pending = (play, line, audience, priority, now)
        return True

    # ---------------------------------------------------------------- moments
    def new_round(self, round_t):
        self.round_t = round_t
        self.contact, self.contact_end = False, None
        self.leg, self.bomb_called, self.clear_done = None, False, False

    def first_contact(self, now, side):
        """True when this bot is the side's first contact of the round (and maybe calls it)."""
        s = _sides.get(side)
        if s is not None and (s.round_t == self.round_t or (
                s.round_t is not None and self.round_t is not None and s.round_t >= self.round_t - 5.0)):
            return False                              # someone on the side already met them this round
        _sides[side] = Side(self.round_t, now)
        return self._queue(now, V.FIRE_AT_WILL, FIRST_CONTACT, priority=2)

    def tick(self, bot, now):
        if not _on() or not getattr(bot, "alive", False):
            return
        demo = getattr(bot, "demo", None)
        rt = getattr(demo, "round_t0", None)
        if rt != self.round_t:
            self.new_round(rt)
        contact = getattr(bot, "spotted", None) is not None
        side = V._side(self.box.team)
        mates = bot.mates_near(MATE_M) if hasattr(bot, "mates_near") else 0
        if contact and not self.contact:
            self.first_contact(now, side)
            self.clear_done = False
        if not contact and self.contact:
            self.contact_end = now
        self.contact = contact
        # COVER ME: a reload in the fight with a mate near
        trig = getattr(bot, "trigger", None)
        rel = bool(trig is not None and getattr(trig, "reload_until", 0.0))
        if rel and not self.reloading and mates:
            recent = contact or (self.contact_end is not None and now - self.contact_end < FIGHT_RECENT_S)
            if recent:
                self._queue(now, V.COVER_ME, RELOAD_COVER, priority=2)
        self.reloading = rel
        # I'VE GOT POINT: a new push leg with this bot at the front
        st = getattr(getattr(bot, "brain", None), "state", None)
        if st is not None and getattr(st, "name", '') == 'hunt' and getattr(st, "dest_kind", '') == 'push':
            leg = getattr(st, "leg_started", None)
            if leg != self.leg:
                self.leg = leg
                if mates and self._leading(bot, st.dest):
                    self._queue(now, V.GOT_POINT, POINT)
        # CLEAR THE AREA: a won fight near a site
        if not contact and not self.clear_done and self.contact_end is not None:
            gone = now - self.contact_end
            kill_age = now - getattr(self.box, "last_kill_t", -1e9)
            if CLEAR_AFTER_S[0] <= gone and kill_age <= CLEAR_AFTER_S[1] and self._near_site(bot, SITE_M):
                self.clear_done = True
                self._queue(now, V.CLEAR_AREA, CLEAR)
            elif gone > CLEAR_AFTER_S[1]:
                self.clear_done = True
        # DEFUSE BOMB: planted at home
        if demo is not None and not self.bomb_called and getattr(demo, "state", None) == 3 \
                and getattr(demo, "pos", None) is not None:
            try:
                home = demo.sites.base_of(demo.pos) == demo.side
            except Exception:
                home = False
            self.bomb_called = True
            if home and self._near_site(bot, DEFUSE_M, own=True):
                self._queue(now, V.DEFUSE_BOMB, DEFUSE, priority=3)

    # ---------------------------------------------------------------- places
    def _leading(self, bot, dest):
        if dest is None or getattr(bot, "pos", None) is None:
            return False
        mine = bot.vec(*bot.pos).dist2d(dest)
        for r in getattr(bot, "remotes", {}).values():
            if r.life != 1 or not r.team_mask or bot.enemy(r):
                continue
            if bot.vec(r.x, r.y, r.z).dist2d(dest) < mine:
                return False
        return True

    def _near_site(self, bot, metres, own=False):
        demo, pos = getattr(bot, "demo", None), getattr(bot, "pos", None)
        if demo is None or pos is None:
            return False
        r2 = (metres * 10.0) ** 2
        sides = (demo.side,) if own else (0, 1)
        for s in sides:
            try:
                c = demo.sites.centre(s)
            except Exception:
                continue
            if (c[0] - pos[0]) ** 2 + (c[2] - pos[2]) ** 2 <= r2:
                return True
        return False
