"""FTB426 footstep discipline (brain/footsteps.py)."""
import unittest
from types import SimpleNamespace as NS

from brain import footsteps as F
from brain.interface import Intent, ObjectiveKind, RoundPhase, Stance, Team, Vec3
from brain.perception import Suspect
from brain.personas import PERSONAS
from brain.states.base import Desire


class _Per:
    def __init__(self):
        self.contacts, self.suspects, self.hit = {}, [], -100.0

    def under_fire(self, now, window=1.5):
        return now - self.hit < window


def bot(persona='sniper', pid=3, pos=Vec3(0, 0, 0), team=Team.SEAL):
    me = NS(alive=True, pos=pos, player_id=pid, team=team, carrying=None)
    m = NS(phase=RoundPhase.LIVE, objectives=[], time_left=500.0)
    b = NS(me=me, now=10.0, perception=_Per(), state=NS(name='hunt'), snap=NS(match=m),
           persona=PERSONAS[persona], lives=1, rushing=False,
           map=NS(spawn_points=lambda t: [Vec3(-100, 0, 0)] if t == Team.SEAL else [Vec3(100, 0, 0)]))
    b.late_round = lambda: 0.0 < m.time_left < 120.0
    return b


def walking():
    w = Desire()
    w.move_to = Vec3(50, 0, 0)
    return w


class FootstepTests(unittest.TestCase):
    def test_persona_chances(self):
        self.assertLess(F.quiet_chance(PERSONAS['rusher']), 0.15)
        self.assertGreater(F.quiet_chance(PERSONAS['sneaker']), 0.7)
        self.assertGreater(F.quiet_chance(PERSONAS['sniper']), F.quiet_chance(PERSONAS['tryhard']))

    def quiet_bot(self, **kw):
        for pid in range(1, 200):
            b = bot(pid=pid, **kw)
            if F._life(b)[0]:
                return b
        self.fail('no quiet life')

    def test_runs_with_nobody_near(self):
        b = self.quiet_bot()
        self.assertEqual(F.mode(b, walking()), '')

    def test_walks_with_a_suspect_near(self):
        b = self.quiet_bot()
        b.perception.suspects.append(Suspect(Vec3(20, 0, 0), 9.0, 1.0))
        self.assertIn(F.mode(b, walking()), ('walk', 'crouch'))
        out = Intent(move=Vec3(1, 0, 0), stance=Stance.STAND)
        b._foot_next = -1.0
        F.apply(b, walking(), out)
        if out.quiet == 'walk':
            self.assertAlmostEqual(out.move.x, F.WALK_SPEED)
        else:
            self.assertEqual(out.stance, Stance.CROUCH)

    def test_enemy_half_near_a_site(self):
        b = self.quiet_bot(pos=Vec3(60, 0, 0))
        b.snap.match.objectives.append(NS(kind=ObjectiveKind.DELIVER, pos=Vec3(70, 5, 0), for_team=Team.SEAL))
        self.assertIn(F.mode(b, walking()), ('walk', 'crouch'))

    def test_fights_rushes_and_clock_run(self):
        b = self.quiet_bot()
        b.perception.suspects.append(Suspect(Vec3(10, 0, 0), 9.0, 1.0))
        w = walking()
        w.target_id = 7
        self.assertEqual(F.mode(b, w), '')
        b.rushing = True
        self.assertEqual(F.mode(b, walking()), '')
        b.rushing = False
        b.snap.match.objectives.append(NS(kind=ObjectiveKind.DISARM, pos=Vec3(0, 0, 0), for_team=Team.SEAL))
        self.assertEqual(F.mode(b, walking()), '')            # the defuse race
        b.snap.match.objectives.clear()
        b.me.carrying = 'bomb'
        b.snap.match.time_left = 60.0
        self.assertEqual(F.mode(b, walking()), '')            # the late plant

    def test_rushers_seldom(self):
        n = sum(1 for pid in range(400) if F._life(bot('rusher', pid=pid))[0])
        self.assertLess(n, 70)

    def test_stick_is_a_part_push(self):
        self.assertEqual(F.stick((127, -127)), (F.WALK_STICK, -F.WALK_STICK))
        self.assertEqual(F.stick(F.stick((127, 0))), (F.WALK_STICK, 0))
        self.assertEqual(F.stick((0, 0)), (0, 0))


if __name__ == '__main__':
    unittest.main()
