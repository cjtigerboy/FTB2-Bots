"""Dead bots forget (FTB456, switch dead_forget).

A dead player watches the game through his teammates' eyes, but what he sees there is not his to
use: in a real lobby nobody comes back from the dead knowing where every enemy is now. So while a
bot is down or dead it takes in no new enemy news at all (no shots heard, no teammate deaths, no
hits), and on respawn or revive it starts from what it saw itself before it went down: its own
last sightings and the places it had marked, kept as old leads that fade with their age (the
perception's own memory window drops them), never as live contacts.

The runner already stops hearing for a dead bot and the perception does not run then; this
also holds for other feeds (the sim, team callouts). Another feature that hands a bot team
knowledge asks feed_open(brain) first and takes nothing while it says False.

Hooks (brain/brain.py): observe() at the top of BotBrain.tick, restore() in BotBrain.on_spawn
right after the perception is cleared.
"""
from .interface import EventKind
from .perception import Suspect

NEWS = (EventKind.SHOT_HEARD, EventKind.TEAMMATE_DOWN, EventKind.DAMAGE_TAKEN)
SEEN_WEIGHT = 0.8        # a man it saw itself, as a lead on the way back
LEAD_SCALE = 0.6         # its own marked places (suspects), weighed down as old news
KEEP = 4                 # leads carried into the next life, newest first


class _Mind:
    __slots__ = ('dead_since', 'leads')

    def __init__(self):
        self.dead_since = None
        self.leads = []           # (pos, time, weight) it had when it went down


def _mind(brain):
    m = brain.__dict__.get('_dead_forget')
    if m is None:
        m = brain.__dict__['_dead_forget'] = _Mind()
    return m


def feed_open(brain):
    """False while the bot is dead or down: it takes no live team knowledge then."""
    me = getattr(brain, 'me', None)
    return me is None or bool(me.alive)


def observe(brain, snap):
    """Each tick, before the brain reads the events. At the moment of death the bot's own
    memory is put aside; on every later tick while it is dead, enemy news is dropped."""
    m = _mind(brain)
    if snap.me.alive:
        m.dead_since = None
        return
    if m.dead_since is None:
        m.dead_since = snap.time
        m.leads = _own_leads(brain)
        return                         # the tick it went down: it still felt what killed it
    if snap.events:
        snap.events = [ev for ev in snap.events if ev.kind not in NEWS]


def _own_leads(brain):
    per = brain.perception
    out = []
    for c in per.contacts.values():
        if c.noticed:
            out.append((c.pos, c.last_seen, SEEN_WEIGHT))
    for s in per.suspects:
        out.append((s.pos, s.time, s.weight * LEAD_SCALE))
    out.sort(key=lambda t: -t[1])
    return out[:KEEP]


def restore(brain):
    """After on_spawn cleared the perception: the old leads go back in, at their own time, so
    they fade (and drop out) with their age. Nothing live goes in."""
    m = _mind(brain)
    leads, m.leads = m.leads, []
    per, now = brain.perception, brain.now
    keep = per.skill.memory_time * 1.5
    for pos, t, w in leads:
        if now - t < keep and not any(s.pos.dist2d(pos) < 6.0 for s in per.suspects):
            per.suspects.append(Suspect(pos, t, w))
