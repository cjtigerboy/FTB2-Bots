"""FTB420 score mood (switch score_mood): a team behind on rounds plays a little more
aggressively (holds shorter, hunts toward the fight), a team ahead holds a little more. It is a
lean on where to go and how long to sit, the same dials the roles use; aim and fire are not
touched, and the hold caps (campers and snipers 45 s, others 20 s) still hold.

The rounds are counted by each brain from the game's round ends (match.winner while the round
is over); a match ends after GAME_GAP_S without a round end, and the count starts again."""
from dataclasses import replace

from .interface import RoundPhase
from .tactics import state_of

SWITCH = 'score_mood'
LEAN = 0.10            # aggression up (patience down) by this at full mood
HOLD = 0.20            # holds this much shorter (behind) or longer (ahead) at full mood
GAME_GAP_S = 600.0
CAP = {'camper': 45.0, 'sniper': 45.0}
CAP_OTHER = 20.0


class _St:
    def __init__(self):
        self.us = self.them = 0
        self.phase = None
        self.last_over = None


def observe(brain):
    st = state_of(brain, 'score_mood', _St)
    m, now = brain.snap.match, brain.now
    if st.last_over is not None and now - st.last_over > GAME_GAP_S:
        st.us = st.them = 0
        st.last_over = None
    if m.phase == RoundPhase.OVER and st.phase != RoundPhase.OVER and m.winner is not None:
        if m.winner == brain.me.team:
            st.us += 1
        else:
            st.them += 1
        st.last_over = now
    st.phase = m.phase


def mood(brain):
    """-1 (well ahead) .. 0 (level) .. 1 (well behind): rounds behind, two counts full."""
    st = state_of(brain, 'score_mood', _St)
    return max(-1.0, min(1.0, (st.them - st.us) / 2.0))


def lean(ctx, p):
    k = mood(ctx)
    if k == 0.0:
        return p
    try:
        return replace(p, aggression=max(0.0, min(1.0, p.aggression + LEAN * k)),
                       patience=max(0.0, min(1.0, p.patience - LEAN * k)))
    except (TypeError, ValueError):
        return p


def hold_until(ctx, until):
    k = mood(ctx)
    now = ctx.now
    if k == 0.0 or until <= now:
        return until
    p = ctx.roles.lean if getattr(ctx, 'roles', None) is not None else ctx.persona
    cap = CAP.get(getattr(p, 'key', ''), CAP_OTHER)
    length = (until - now) * (1.0 - HOLD * k)
    return now + min(length, max(until - now, cap) if k < 0 else length)
