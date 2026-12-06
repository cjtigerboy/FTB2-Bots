"""FTB423 drop shots (switch drop_shot): now and then, in a close fight (3 to 15 m), a bot drops
prone in the middle of it, the old SOCOM drop-shot dance, and gets back up after a moment. Once a
fight at most, and only in moderation: about 1 close fight in 10, a little more for players who
like to go prone.

Going down costs the shooter: no fire while the body drops (DOWN_S), so the game's tighter prone
cone pays for itself and the bot gains no accuracy over the fight. Never in water (the runner's
no_prone_in_water rule still lifts it), never reloading."""
from .interface import Stance, Vec3
from .tactics import state_of, tactic_rng

SWITCH = 'drop_shot'
NEAR_M, FAR_M = 3.0, 15.0
BASE, PER_PRONE, MOST = 0.08, 0.3, 0.2    # chance per close fight: BASE + PER_PRONE x prone_fight, at most MOST
START_S = (0.2, 0.8)      # it shoots a beat first
DOWN_S = 0.5              # no fire while going down
STAY_S = (1.2, 2.5)


class _St:
    def __init__(self):
        self.key = None
        self.drop_at = None
        self.up_at = None


def shape(brain, want):
    st = state_of(brain, 'drop_shot', _St)
    if brain.state.name != 'engage' or want.target_id is None:
        st.key = st.drop_at = st.up_at = None
        return
    now, me, eng = brain.now, brain.me, brain.state
    key = (brain.state_since, want.target_id)
    if key != st.key:
        st.key, st.drop_at, st.up_at = key, None, None
        c = brain.perception.contacts.get(want.target_id)
        if c is not None and NEAR_M <= me.pos.dist(c.pos) <= FAR_M and getattr(eng, 'stance', None) != Stance.PRONE:
            rng = tactic_rng(brain, 'drop_shot')
            if rng.random() < min(MOST, BASE + PER_PRONE * brain.persona.prone_fight):
                st.drop_at = now + rng.uniform(*START_S)
                st.up_at = st.drop_at + rng.uniform(*STAY_S)
    if st.drop_at is None or now < st.drop_at or now >= st.up_at or me.reloading:
        return
    want.stance = Stance.PRONE
    want.move_to = None
    want.move_dir = Vec3()
    if now < st.drop_at + DOWN_S:
        want.fire = False
