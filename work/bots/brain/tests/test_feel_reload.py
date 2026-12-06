"""cover_reload (FTB125): a reload threshold per bot, reloads a moment after the target is
lost, top-ups only after a quiet spell, and never a reload with an enemy in view and rounds
left."""
import random
import statistics
import unittest

from brain import fightfeel, switches
from brain.identity import make_lobby
from brain.interface import GameMode, Slot, WeaponState
from brain.perception import Contact
from brain.interface import Stance, Vec3
from brain.personas import PERSONAS
from brain.sim import maps
from brain.sim.world import SimWorld

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


class _Perception:
    def __init__(self):
        self.contacts = {}
        self.last_hit_time = -100.0


class _Ctx:
    """The little of a brain that wants_reload reads."""

    def __init__(self, persona='objective', seed=1):
        self.persona = PERSONAS[persona]
        self.rng = random.Random(seed)
        self.perception = _Perception()
        self.now = 100.0


def gun(rounds, size=30):
    return WeaponState(Slot.PRIMARY, 'M4A1', rounds, 90, size)


class ReloadRuleTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, cover_reload=True)

    def tearDown(self):
        switches._values = None

    def test_off_keeps_each_states_own_threshold(self):
        switches._values = dict(switches.DEFAULTS)
        ctx = _Ctx()
        state = ctx.rng.getstate()
        self.assertTrue(fightfeel.wants_reload(ctx, gun(10), 0.35, 99.0))
        self.assertFalse(fightfeel.wants_reload(ctx, gun(11), 0.35, 99.0))
        self.assertTrue(fightfeel.wants_reload(ctx, gun(14), 0.5))
        self.assertFalse(fightfeel.wants_reload(ctx, gun(15), 0.5))
        self.assertTrue(fightfeel.wants_reload(ctx, gun(20), 0.7))
        self.assertEqual(ctx.rng.getstate(), state)

    def test_threshold_by_persona_and_spread(self):
        def shares(persona):
            return [fightfeel.reload_threshold(persona, random.Random(s)) for s in range(200)]

        new, hard, rest = shares('newbie'), shares(PERSONAS['tryhard']), shares('rusher')
        self.assertTrue(all(0.10 <= x <= 0.20 for x in new))
        self.assertTrue(all(0.35 <= x <= 0.45 for x in hard))
        self.assertTrue(all(0.20 <= x <= 0.40 for x in rest))
        self.assertGreater(statistics.pstdev(rest), 0.04)             # not everyone at the same count
        rng = random.Random(9)
        self.assertEqual(fightfeel.reload_threshold('rusher', rng), fightfeel.reload_threshold('rusher', rng))

    def test_lost_target_reload_waits_a_moment_and_needs_a_low_magazine(self):
        ctx = _Ctx(seed=3)
        share = fightfeel.reload_threshold(ctx.persona, ctx.rng)
        low, high = gun(int(30 * share) - 1), gun(int(30 * share) + 2)
        lost = 100.0
        ctx.now = lost + 0.19
        self.assertFalse(fightfeel.wants_reload(ctx, low, 0.35, lost))      # never inside 0.2 s
        ctx.now = lost + 0.81
        self.assertTrue(fightfeel.wants_reload(ctx, low, 0.35, lost))       # always by 0.8 s
        self.assertFalse(fightfeel.wants_reload(ctx, high, 0.35, lost))     # above its own threshold: no
        # a new loss draws a new moment
        ctx.now = 200.0 + 0.19
        self.assertFalse(fightfeel.wants_reload(ctx, low, 0.35, 200.0))

    def test_bots_do_not_reload_in_step(self):
        """Thirty bots lose sight at the same instant with the same magazine: the ones that
        reload do not all start together, and not all of them reload."""
        starts, reloaders = [], 0
        for seed in range(30):
            ctx = _Ctx(seed=seed)
            t = None
            for step in range(100):
                ctx.now = 100.0 + step * 0.01
                if fightfeel.wants_reload(ctx, gun(8), 0.35, 100.0):
                    t = ctx.now - 100.0
                    break
            if t is not None:
                reloaders += 1
                starts.append(t)
        self.assertTrue(10 < reloaders < 30, reloaders)        # 8 of 30 rounds: under some thresholds only
        self.assertGreaterEqual(min(starts), 0.2)
        self.assertLessEqual(max(starts), 0.8)
        self.assertGreater(max(starts) - min(starts), 0.3)
        self.assertGreater(len({round(x, 1) for x in starts}), 4)

    def test_top_up_waits_for_quiet(self):
        ctx = _Ctx(seed=5)
        h = fightfeel._reloads(ctx)
        self.assertTrue(3.0 <= h.quiet_s <= 6.0 and 0.50 <= h.top_up <= 0.65)
        half = gun(int(30 * h.top_up) - 1)                       # under the top-up share, over the threshold
        self.assertGreater(half.ammo_in_mag, 30 * h.share)
        ctx.perception.contacts[7] = Contact(7, 90.0, 90.0, ctx.now - 1.0, Vec3(), Vec3(), Stance.STAND, False, True)
        self.assertFalse(fightfeel.wants_reload(ctx, half, 0.5))        # he was in view a second ago
        ctx.perception.contacts[7].last_seen = ctx.now - h.quiet_s - 0.1
        self.assertTrue(fightfeel.wants_reload(ctx, half, 0.5))
        ctx.perception.last_hit_time = ctx.now - 0.5                    # just hit: not quiet
        self.assertFalse(fightfeel.wants_reload(ctx, half, 0.5))
        self.assertTrue(fightfeel.wants_reload(ctx, gun(int(30 * h.share)), 0.5))   # at the threshold: at once
        self.assertFalse(fightfeel.wants_reload(ctx, gun(29), 0.5))


def watched_match(seed, on, seconds=150.0):
    """A sim match; counts reload wishes, and those made with a noticed enemy in view and
    rounds left in the gun."""
    switches._values = dict(switches.DEFAULTS, cover_reload=on)
    mode = GameMode.SUPPRESSION
    bots = make_lobby(random.Random(seed), 6, 6, 'DAM_MP', mode)
    world = SimWorld(maps.load('compound'), bots, mode, seed=seed)
    seen = {'reloads': 0, 'in_view': 0}
    for p in world.players:
        brain = p.brain

        def to_intent(want, brain=brain, inner=brain._to_intent):
            out = inner(want)
            w = brain.me.weapon
            if out.reload and brain.me.alive:
                seen['reloads'] += 1
                if brain.perception.visible_enemies() and w is not None and w.ammo_in_mag > 0:
                    seen['in_view'] += 1
            return out

        brain._to_intent = to_intent
    world.run(seconds)
    return seen, world


class ReloadInPlayTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_no_reload_with_an_enemy_in_view_and_rounds_left(self):
        total = 0
        for seed in (1, 2, 3):
            seen, world = watched_match(seed, True)
            self.assertEqual(seen['in_view'], 0, 'seed %d' % seed)
            total += seen['reloads']
            self.assertGreater(sum(p.kills for p in world.players), 4)       # the match still plays
        self.assertGreater(total, 20)                                        # and bots do reload


if __name__ == '__main__':
    unittest.main()
