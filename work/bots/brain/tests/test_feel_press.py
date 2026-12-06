"""press (FTB125): the aggression dial. One number moves decisions the fight state already
makes: pushing in from the start, changing a stalled fight sooner and more often by pushing,
waiting less where a target was lost, going after him more often, settling into a hold less
often, and going in when the bot's own Hits are landing."""
import random
import unittest

from brain import fightfeel, switches
from brain.identity import make_lobby
from brain.interface import GameMode
from brain.personas import PERSONAS
from brain.sim import maps
from brain.sim.world import SimWorld

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


class _Ctx:
    def __init__(self, seed=1):
        self.rng = random.Random(seed)


class PressDialTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, press=True)

    def tearDown(self):
        switches._values = None

    def test_lands_off_and_off_is_today(self):
        self.assertIs(switches.SHIPPED['press'], True)  # FTB257: on
        switches._values = dict(switches.DEFAULTS)
        for x in (0.0, 0.02, 0.15, 0.5, 0.95, 1.0):
            for f in (fightfeel.press_start, fightfeel.press_push, fightfeel.press_chase, fightfeel.press_hold):
                self.assertEqual(f(x), x)
        for x in (0.45, 1.3, 9.0, 12.0):
            self.assertEqual(fightfeel.press_stall(x), x)
            self.assertEqual(fightfeel.press_linger(x), x)
        ctx = _Ctx()
        state = ctx.rng.getstate()
        for t in (10.0, 10.5, 11.0):
            fightfeel.hit_landed(ctx, 7, 2, 20.0, t)
        self.assertFalse(fightfeel.press_on_hits(ctx, 7, 0.9, 11.0))
        self.assertEqual(ctx.rng.getstate(), state)

    def test_on_moves_each_decision_a_little_toward_the_fight(self):
        k = fightfeel.PRESS
        self.assertTrue(0.0 < k <= 0.5, k)                      # a tiny bit
        for x in (0.02, 0.15, 0.5, 0.9):
            self.assertTrue(x < fightfeel.press_start(x) <= x + 0.1)
            self.assertTrue(x < fightfeel.press_chase(x) <= x + 0.2)
            self.assertTrue(0.8 * x <= fightfeel.press_hold(x) < x)
            self.assertTrue(x < fightfeel.press_push(x) <= x + 0.2)
        for secs in (9.0, 12.0):
            self.assertTrue(0.85 * secs <= fightfeel.press_stall(secs) < secs)
        for secs in (0.45, 1.0, 2.4):
            self.assertTrue(0.8 * secs <= fightfeel.press_linger(secs) < secs)
        self.assertLessEqual(fightfeel.press_start(1.0), 1.0)
        self.assertLessEqual(fightfeel.press_chase(1.0), 1.0)

    def test_goes_in_on_its_own_hits_only_and_once_per_target(self):
        went = asked = 0
        for seed in range(400):
            ctx = _Ctx(seed)
            state = ctx.rng.getstate()
            fightfeel.hit_landed(ctx, 7, 2, 20.0, 10.0)
            self.assertFalse(fightfeel.press_on_hits(ctx, 7, 0.9, 10.1))        # one Hit is not enough
            fightfeel.hit_landed(ctx, 7, 2, 20.0, 10.4)
            self.assertFalse(fightfeel.press_on_hits(ctx, 8, 0.9, 10.5))        # another enemy: nothing landed on him
            first = fightfeel.press_on_hits(ctx, 7, 0.9, 10.5)
            asked += 1
            went += first
            fightfeel.hit_landed(ctx, 7, 2, 20.0, 10.8)
            self.assertFalse(fightfeel.press_on_hits(ctx, 7, 0.9, 10.9))        # asked once for this target
            self.assertEqual(ctx.rng.getstate(), state)                         # its own generator
        expect = fightfeel.PRESS * fightfeel.PRESS_HIT_PUSH * (0.5 + 0.9)
        self.assertAlmostEqual(went / asked, expect, delta=0.07)
        # old Hits do not count
        ctx = _Ctx(3)
        fightfeel.hit_landed(ctx, 7, 2, 20.0, 10.0)
        fightfeel.hit_landed(ctx, 7, 2, 20.0, 10.2)
        self.assertEqual(fightfeel.hits_on(ctx, 7, 14.0, fightfeel.PRESS_HITS_S), 0)
        self.assertFalse(fightfeel.press_on_hits(ctx, 7, 0.9, 14.0))

    def test_careful_bots_go_in_less_than_bold_ones(self):
        def rate(aggression):
            n = 0
            for seed in range(600):
                ctx = _Ctx(seed)
                fightfeel.hit_landed(ctx, 7, 2, 20.0, 10.0)
                fightfeel.hit_landed(ctx, 7, 2, 20.0, 10.4)
                n += fightfeel.press_on_hits(ctx, 7, aggression, 10.5)
            return n / 600.0

        self.assertGreater(rate(PERSONAS['rusher'].aggression), rate(PERSONAS['sniper'].aggression) + 0.1)


def match(seed, on, seconds=150.0):
    """A sim match; counts fights, fights the bot pushed in, and lost targets it went after."""
    switches._values = dict(switches.DEFAULTS, press=on)
    mode = GameMode.SUPPRESSION
    bots = make_lobby(random.Random(seed), 6, 6, 'DAM_MP', mode)
    world = SimWorld(maps.load('compound'), bots, mode, seed=seed)
    seen = {'fights': 0, 'pushed': 0, 'chased': 0, 'told': 0}
    was, pushed = {}, {}
    for p in world.players:
        inner = p.brain.on_hit_landed

        def told(*a, inner=inner):
            seen['told'] += 1
            return inner(*a)

        p.brain.on_hit_landed = told
    while world.time < seconds:
        world.step()
        for p in world.players:
            name = p.brain.state.name if p.alive else None
            if name == 'engage':
                if was.get(p.pid) != 'engage':
                    seen['fights'] += 1
                    pushed[p.pid] = False
                if getattr(p.brain.state, 'push', False) and not pushed[p.pid]:
                    pushed[p.pid] = True
                    seen['pushed'] += 1
            elif was.get(p.pid) == 'engage' and name == 'investigate':
                seen['chased'] += 1
            was[p.pid] = name
    return seen, world


class PressInPlayTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_the_sim_tells_the_brain_of_its_hits_and_the_match_plays(self):
        """Three short matches are far too few to show a dial this small (push share moves by
        0.1 between seeds by itself); the sizes are measured on 36 ten-minute matches
        (brain\\tests\\feel_sim.py, docs\\net-interface.md 2m). Here: the sim reports Hits as
        the runner will, bots still fight, push and chase, and somebody is killed."""
        for seed in (1, 2):
            for flag in (False, True):
                seen, world = match(seed, flag)
                self.assertGreater(seen['told'], 20)
                self.assertGreater(seen['fights'], 20)
                self.assertGreater(seen['pushed'], 5)
                self.assertGreater(seen['chased'], 5)
                self.assertGreater(sum(p.kills for p in world.players), 4)


if __name__ == '__main__':
    unittest.main()
