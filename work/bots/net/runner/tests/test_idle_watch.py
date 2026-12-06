"""FTB289 (switch idle_watch): a bot standing still with no purpose moves on within a few seconds.

Player report, 2026-11-17: real players never stall; they stop only on purpose (camp, hide,
hold an angle). Rig, 6e26445, 7 maps: 56 s standing in hunt at Market Day (866, 898), 34 s in
hunt push, 22 s in engage "lost him", 23 s in investigate "checking".
"""
import random
import types
import unittest

from runner import bot_runner  # noqa: F401  (puts the brain on the path)
from runner import idle_watch as IW
from brain.brain import BotBrain
from brain.catalog import Catalog
from brain.difficulty import Skill
from brain.interface import RoundPhase
from brain.personas import PERSONAS
from brain.tests.roles_rig import switched
from brain.worldmap import OpenField


class FakeBrain:
    def __init__(self):
        self.me = types.SimpleNamespace(alive=True)
        self.snap = types.SimpleNamespace(match=types.SimpleNamespace(phase=RoundPhase.LIVE))
        self.moved_on = 0
        self.forgot = []

    def move_on(self):
        self.moved_on += 1

    def forget_destination(self, unreachable=False):
        self.forgot.append(unreachable)


class FakeBot:
    def __init__(self, state='hunt', note=''):
        self.brain = FakeBrain()
        self.pos = (100.0, 0.0, 100.0)
        self.last_state = (state, note)
        self.notes, self.stats = [], []
        self.link = types.SimpleNamespace(note=self.notes.append)
        self.want = False

    def stat(self, k):
        self.stats.append(k)

    def wants_to_move(self, now=None):
        return self.want


def stand(bot, seconds, start=0.0, dt=0.05):
    t = start
    while t < start + seconds:
        IW.check(bot, t)
        t += dt
    return t


class IdleWatchTests(unittest.TestCase):
    def test_purposeless_standing_moves_on_after_idle_s(self):
        with switched(idle_watch=True):
            b = FakeBot('hunt', '')
            stand(b, IW.IDLE_S - 0.2)
            self.assertEqual(b.brain.moved_on, 0)
            stand(b, 0.4, start=IW.IDLE_S - 0.2)
            self.assertEqual(b.brain.moved_on, 1)
            self.assertEqual(b.stats, ['idle_move_on'])
            self.assertIn('idle_watch: ', b.notes[0])
            self.assertIn('hunt', b.notes[0])

    def test_twice_at_one_spot_keeps_the_goal_out(self):
        with switched(idle_watch=True):
            b = FakeBot('engage', 'lost him')
            stand(b, 2 * IW.IDLE_S + 0.2)
            self.assertEqual(b.brain.moved_on, 2)
            self.assertEqual(b.brain.forgot, [True])

    def test_purposes_never_move_on(self):
        cases = [('hold', 'watching', {}), ('objective', 'guard the bomb', {}), ('objective', 'defend', {}),
                 ('engage', 'fighting', {}), ('engage', 'prone', {}), ('hunt', '', {'raised': True}),
                 ('hunt', '', {'spotted': 7}), ('hunt', '', {'want': True}),
                 ('hunt', '', {'demo': types.SimpleNamespace(last_goal=types.SimpleNamespace(busy=True))}),
                 ('hunt', '', {'reviver': types.SimpleNamespace(at=(5, 1.0))})]
        with switched(idle_watch=True):
            for state, note, attrs in cases:
                b = FakeBot(state, note)
                for k, v in attrs.items():
                    setattr(b, k, v)
                stand(b, 30.0)
                self.assertEqual(b.brain.moved_on, 0, (state, note, attrs))

    def test_not_live_or_dead_never_moves_on(self):
        with switched(idle_watch=True):
            b = FakeBot()
            b.brain.snap.match.phase = RoundPhase.PRE_ROUND if hasattr(RoundPhase, 'PRE_ROUND') else None
            stand(b, 10.0)
            self.assertEqual(b.brain.moved_on, 0)
            b = FakeBot()
            b.brain.me.alive = False
            stand(b, 10.0)
            self.assertEqual(b.brain.moved_on, 0)

    def test_a_look_around_may_last_look_s(self):
        with switched(idle_watch=True):
            b = FakeBot('investigate', 'looking around')
            stand(b, IW.LOOK_S - 0.2)
            self.assertEqual(b.brain.moved_on, 0)
            stand(b, 0.4, start=IW.LOOK_S - 0.2)
            self.assertEqual(b.brain.moved_on, 1)

    def test_walking_resets_the_spell(self):
        with switched(idle_watch=True):
            b = FakeBot()
            t = 0.0
            while t < 20.0:
                IW.check(b, t)
                b.pos = (b.pos[0] + 0.3, 0.0, b.pos[2])      # 6 m/s: walking
                t += 0.05
            self.assertEqual(b.brain.moved_on, 0)

    def test_switch_off(self):
        with switched(idle_watch=False):
            b = FakeBot()
            stand(b, 20.0)
            self.assertEqual(b.brain.moved_on, 0)

    def test_brain_move_on_starts_the_default_state_afresh(self):
        br = BotBrain(PERSONAS['rusher'], Skill.from_level(0.5), OpenField(), random.Random(3), Catalog.load())
        br.now = 12.0
        br.snap = None
        br.state = br.states['investigate']
        br.default_state = lambda: 'hunt'
        br.move_on()
        self.assertEqual(br.state.name, 'hunt')
        self.assertEqual(br.freeze_until, 12.0)
        self.assertEqual(br.state_since, 12.0)


if __name__ == "__main__":
    unittest.main()
