"""FTB418 buddy pairs (switch buddy_pairs): the walkers of a team pair up two by two. The second
of a pair takes his buddy's lane for the life (when the lane has room), keeps pace with him (the
one ahead eases off when the other falls 15 m behind), and while they travel together he watches
the side his buddy does not: his look runs off the way they go, to his own side of the pair.

Walkers are bots whose role (FTB127) is not a sitting role or a bomb duty. Pairs are dealt by
player id among the team's living walkers, so they change only when someone dies or changes
role. Spacing (brain._spaced) is unchanged: buddies still keep their few metres apart."""
import math
import weakref

from .interface import RoundPhase, Team, wrap_angle
from .tactics import state_of, tactic_rng

SWITCH = 'buddy_pairs'
WITH_M = 20.0          # closer than this the pair counts as together
LAG_M = 15.0           # the one ahead eases off when the other is this far behind
EASE = 0.7             # ... to this share of speed
SIT = ('defender', 'sniper', 'camper', 'carrier', 'planter', 'defuser', 'escort')
OFF_DEG = (50.0, 80.0)
STALE_S = 1.0          # a teammate not seen ticking within this is not paired (an old match's brain)  # the cover look: this far off the way the pair goes

_teams = {}            # team -> {player_id: (weakref to the brain, its clock when last seen)}


class _St:
    def __init__(self):
        self.lives = -1
        self.side = 1.0
        self.off = 0.0
        self.asked = False


def _st(brain):
    st = state_of(brain, 'buddies', _St)
    if st.lives != brain.lives:
        r = tactic_rng(brain, 'buddies')
        st.lives, st.side, st.off, st.asked = brain.lives, r.choice((-1.0, 1.0)), math.radians(r.uniform(*OFF_DEG)), False
    return st


def _walker(brain):
    roles = getattr(brain, 'roles', None)
    role = roles.role if roles is not None else None
    return role not in SIT and not brain.me.carrying


def reset():
    _teams.clear()


def observe(brain):
    me = brain.me
    if me.team == Team.NONE:
        return
    tab = _teams.setdefault(me.team, {})
    if me.alive and brain.snap.match.phase == RoundPhase.LIVE:
        tab[me.player_id] = (weakref.ref(brain), brain.now)
    else:
        tab.pop(me.player_id, None)
    _st(brain)


def buddy(brain):
    """(the buddy's brain, True when this bot leads the pair), or (None, False)."""
    me = brain.me
    tab = _teams.get(me.team)
    if not tab or not _walker(brain):
        return None, False
    walkers = []
    for pid in sorted(tab):
        ref, seen = tab[pid]
        b = ref()
        if b is None or abs(seen - brain.now) > STALE_S or b.me is None or not b.me.alive \
                or b.me.team != me.team or not _walker(b):
            continue                     # (a brain of an earlier match, or one gone quiet)
        walkers.append(b)
    ids = [b.me.player_id for b in walkers]
    if me.player_id not in ids:
        return None, False
    i = ids.index(me.player_id)
    j = i + 1 if i % 2 == 0 else i - 1
    if j >= len(walkers):
        return None, False
    return walkers[j], i % 2 == 0


def _ask_lane(brain, mate):
    st = _st(brain)
    if st.asked or getattr(brain, 'lane_index', None) is None or getattr(mate, 'lane_index', None) is None:
        return
    st.asked = True
    if mate.lane_index != brain.lane_index:
        try:
            from . import lanes
            lanes.switch_for(brain, lane=mate.lane_index, reason='buddy')
        except Exception:
            pass


def _ahead_of(brain, a, b):
    """How much nearer the enemy's side a is than b (metres; >0: a is ahead)."""
    other = Team.MERC if brain.me.team == Team.SEAL else Team.SEAL
    pts = brain.map.spawn_points(other)
    if not pts:
        return 0.0
    return min(b.dist2d(p) for p in pts) - min(a.dist2d(p) for p in pts)


def shape(brain, want):
    if brain.state.name != 'hunt' or want.target_id is not None:
        return
    mate, leads = buddy(brain)
    if mate is None:
        return
    if not leads:
        _ask_lane(brain, mate)
    me = brain.me
    d = me.pos.dist2d(mate.me.pos)
    if d > LAG_M and want.move_to is not None and _ahead_of(brain, me.pos, mate.me.pos) > LAG_M * 0.7:
        want.speed = min(want.speed, EASE)       # wait for him a little
    if not leads and d < WITH_M and want.look_at is None and want.look_yaw is not None:
        st = _st(brain)
        want.look_yaw = wrap_angle(want.look_yaw + st.side * st.off)
