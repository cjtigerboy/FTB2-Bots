"""A deliberate skill mix across the room (FTB240, switch skill_mix).

Clayton, 2026-11-16: a room like a real 2013 lobby, with a few great players, some average ones
and some bad ones. The plain lobby roll (difficulty.lobby_levels) draws every bot on its own, so a
room of sixteen can have no strong player at all or five of them. With the switch on:

* The room gets a fixed share of each tier (counts): about one bot in six is great, one in eight
  is strong, one in eight is weak, one in six is bad, and the rest are average around the
  room's difficulty. Who is in which tier is drawn.
* The tiers are split across the two sides: the list comes in pairs of close levels, and the
  manager seats bot 1 and 2, 3 and 4, ... on opposite sides (the roster fills the side with fewer
  players). make_lobby splits pairs across its sides itself.
* Each bot gets its own shape inside its tier: aim, reaction and decisions are three sub-levels
  around its level, one of them a strength and one a weakness (PROFILE_M). So one great player
  is a sharp shot who wanders into the open, another reacts late but never makes a bad call.
  - aim: steady wobble, flick error, settle time, turn speed, burst control
  - reaction: reaction time, field of attention, view distance, hearing
  - decisions: memory of lost contacts, mistakes per decision, hesitation, trigger discipline
  Skill.level is the mean of the three (the runner's scope steadiness and grenade reaction read it).
* A persona's skill_bias counts a third (BIAS_SHARE): a newbie is still a little worse and a tryhard
  a little better than the seat's tier, but neither leaves it.

Buffed (FTB349, switch skill_buff; Clayton, 2026-11-18: "bots need to be buffed a bit all around"):
every bot's reaction, aim error, flick error, settle time, turn speed, memory, mistakes and hesitation
come out BUFF (10 %) better than its level gives, after its profile. Every tier moves by the same
share, so the gap between a great and a bad player stays. The best a great bot can get is still a
fast human's (reaction no quicker than REACTION_FLOOR, aim error no less than AIM_FLOOR): no aimbot.

One bad seat fewer (FTB351, switch fewer_bad): "since 1 enemy player will always be pro, remove one
of the dumb bots". Rooms of 10 or more get one bad player fewer; the seat goes to the average tier.

Random numbers come from this module's own generators, seeded from the caller's generator state
(read, not advanced) and a label, so the caller's stream is the same with the switch on or off.
"""
import math
import random
import zlib

from .difficulty import Skill

LABEL = zlib.crc32(b'skill_mix')

# tiers besides great (0.82-0.95) and bad (0.05-0.16): offsets from the room's difficulty
STRONG = (0.15, 0.25)
AVERAGE = (-0.08, 0.08)
WEAK = (-0.24, -0.14)
PROFILE_M = (0.06, 0.16)                 # a bot's strength and weakness, off its level
BIAS_SHARE = 1 / 3.0                     # of a persona's skill_bias (newbie -0.25, tryhard +0.22): the tier rules
LO, HI = 0.03, 0.98
BUFF = 0.10                              # FTB349: share every bot gets better
REACTION_FLOOR = 0.19                    # s: a quick human's median; the buff stops here
AIM_FLOOR = 1.1                          # deg: steady wobble no smaller than this

AIM = ('aim_error_deg', 'flick_error_deg', 'settle_time', 'turn_speed_deg', 'turn_accel_deg', 'burst_control')
REACTION = ('reaction_time', 'fov_deg', 'view_distance', 'hearing_radius')
DECISIONS = ('memory_time', 'mistake_rate', 'hesitation', 'trigger_discipline')
PARTS = ('aim', 'reaction', 'decisions')


def own_rng(rng, salt=0):
    """A generator of this module's own, from the caller's state (the caller is not advanced)."""
    state = rng.getstate() if hasattr(rng, 'getstate') else repr(rng)
    return random.Random(zlib.crc32(repr(state).encode()) ^ LABEL ^ salt)


def _clamp(v):
    return max(LO, min(HI, v))


def _on(name):
    try:
        from . import switches
        return switches.on(name)
    except ImportError:
        return False


def counts(n):
    """{tier: bots} for a room of n: at least one great and one bad player from n = 4 on.
    fewer_bad (FTB351): one bad player fewer from n = 10 on (at least one stays)."""
    if n <= 0:
        return {}
    out = {'great': 0, 'strong': 0, 'weak': 0, 'bad': 0}
    if n >= 4:
        out['great'] = max(1, int(round(n / 6.0)))
        out['bad'] = max(1, int(round(n / 6.0)))
        if n >= 10 and _on("fewer_bad"):
            out['bad'] = max(1, out['bad'] - 1)
    if n >= 6:
        out['strong'] = int(round(n / 8.0))
        out['weak'] = int(round(n / 8.0))
    out['average'] = n - sum(out.values())
    return out


def tier_level(tier, centre, rng):
    if tier == 'great':
        return rng.uniform(0.82, 0.95)
    if tier == 'bad':
        return rng.uniform(0.05, 0.16)
    lo, hi = {'strong': STRONG, 'weak': WEAK, 'average': AVERAGE}[tier]
    return _clamp(centre + rng.uniform(lo, hi))


def levels(rng, count, centre=0.45):
    """Levels for a room of `count`, in pairs of close levels (seat i and i + 1 on opposite sides).
    rng: the caller's generator, read only."""
    r = own_rng(rng, count)
    tiers = []
    for tier, n in counts(count).items():
        tiers += [tier] * n
    out = sorted((tier_level(t, centre, r) for t in tiers), reverse=True)
    pairs = [out[i:i + 2] for i in range(0, len(out), 2)]
    r.shuffle(pairs)                       # the first bots in are not all the best ones
    flat = []
    for p in pairs:
        r.shuffle(p)
        flat += p
    return flat


def split(levels_, teams, rng):
    """make_lobby's sides: levels reordered so each side gets one of every pair of close levels.
    teams: the side of each seat, in seat order. rng: the caller's generator, read only."""
    r = own_rng(rng, 7 * len(levels_) + 1)
    ranked = sorted(levels_, reverse=True)
    seats = {}
    for i, t in enumerate(teams):
        seats.setdefault(t, []).append(i)
    for v in seats.values():
        r.shuffle(v)
    sides = sorted(seats, key=lambda t: getattr(t, 'value', str(t)))
    out = [None] * len(teams)
    for k, lvl in enumerate(ranked):
        open_ = [t for t in sides if seats[t]]
        # snake order (A B B A A B ...), so neither side gets the better half of every pair
        t = open_[(k + k // 2) % len(open_)] if len(open_) > 1 else open_[0]
        out[seats[t].pop()] = lvl
    return out


def with_bias(level, bias):
    """A seat's level with its persona's lean on it. At full strength the lean would move a great
    newbie into the middle of the room, so only BIAS_SHARE of it counts."""
    return max(0.02, min(0.99, level + BIAS_SHARE * bias))


def profile(level, rng):
    """{part: level} around `level`: one part a strength, one a weakness, one at the level."""
    parts = list(PARTS)
    rng.shuffle(parts)
    up, down = rng.uniform(*PROFILE_M), rng.uniform(*PROFILE_M)
    return {parts[0]: _clamp(level + up), parts[1]: _clamp(level - down), parts[2]: _clamp(level)}


def skill(level, rng):
    """A Skill whose aim, reaction and decisions each come from their own sub-level.
    rng: the caller's generator, read only."""
    r = own_rng(rng, int(level * 1000) + 3)
    prof = profile(level, r)
    by_part = {p: Skill.from_level(v, r) for p, v in prof.items()}
    base = by_part['aim']
    fields = {}
    for part, names in (('aim', AIM), ('reaction', REACTION), ('decisions', DECISIONS)):
        for name in names:
            fields[name] = getattr(by_part[part], name)
    out = Skill(level=sum(prof.values()) / 3.0, **{k: getattr(base, k) for k in base.__dataclass_fields__
                                                   if k not in fields and k != 'level'}, **fields)
    out.parts = prof
    if _on("skill_buff"):
        buff(out)
    return out


def buff(sk, share=BUFF):
    """FTB349: `sk` about `share` better in every part, in place; floors keep it human."""
    better = 1.0 - share
    sk.reaction_time = max(REACTION_FLOOR, min(sk.reaction_time, sk.reaction_time * better))
    sk.aim_error_deg = max(AIM_FLOOR, min(sk.aim_error_deg, sk.aim_error_deg * better))
    sk.flick_error_deg *= better
    sk.settle_time *= better
    sk.turn_speed_deg *= 1.0 + share
    sk.turn_accel_deg *= 1.0 + share
    sk.memory_time *= 1.0 + share
    sk.mistake_rate *= better
    sk.hesitation *= better
    sk.trigger_discipline = min(0.95, sk.trigger_discipline * (1.0 + share))
    sk.burst_control = min(0.95, sk.burst_control * (1.0 + share))
    sk.buffed = share
    return sk


def describe(sk):
    """'aim 0.81 reaction 0.62 decisions 0.70' for a bot card or a log line."""
    parts = getattr(sk, 'parts', None)
    if not parts:
        return 'level %.2f' % sk.level
    return ' '.join('%s %.2f' % (p, parts[p]) for p in PARTS)


def spread(values):
    """Standard deviation (for the sim scorecard)."""
    if len(values) < 2:
        return 0.0
    m = sum(values) / float(len(values))
    return math.sqrt(sum((v - m) ** 2 for v in values) / (len(values) - 1))
